"""Build the device databases from your own NXP S32K3xx Reference Manual PDF.

The S32K3XXRM PDF (from nxp.com, after sign-in) embeds the IOMUX, DMAMUX and
interrupt workbooks.  This script derives every file in ``database/``:

    <device>.json            physical package map and pad mux routes (IOMUX)
    <device>-padmask.json    configurable SIUL2 MSCR bits per pad   (IOMUX)
    <device>-resources.json  DMAMUX slots and interrupt map         (DMAMUX, IRQ)

    python tools/import_nxp.py /path/to/S32K3XXRM.pdf [--output database] [--devices S32K344 S32K358]

Requires ``openpyxl`` plus ``pypdf`` or PyMuPDF (``pip install pypdf openpyxl``).
The generated files are derived from NXP material and are not distributed with
MCU Configuration Studio.
"""
import argparse
import hashlib
import io
import json
import re
import sys
from pathlib import Path

DEVICES = ('S32K344', 'S32K358')
PACKAGE = 'HDQFP172'
PINS = 172


def validate_device(device):
    if not re.fullmatch(r'S32K3\d{2}', device):
        raise ValueError('Only S32K3xx devices are supported by this importer.')
    return device


def available_devices(pdf):
    """List devices actually present in the user's manual, without guessing."""
    return sorted({m.group(1) for name in attachments(Path(pdf).expanduser())
                   if (m := re.fullmatch(r'(S32K3\d{2})_.*IOMUX\.xlsx', name))})


def attachments(pdf):
    """Return ``{name: bytes}`` for the files embedded in the reference manual."""
    try:
        import pypdf
        reader = pypdf.PdfReader(str(pdf))
        return {str(item.name): item.content for item in reader.attachment_list}
    except ImportError:
        import fitz  # PyMuPDF
        document = fitz.open(str(pdf))
        return {name: document.embfile_get(name) for name in document.embfile_names()}


def revision(pdf):
    try:
        import pypdf
        text = ''.join((page.extract_text() or '') for page in pypdf.PdfReader(str(pdf)).pages[:2])
    except Exception:
        return 'unknown revision'
    match = re.search(r'Rev\.\s*(\d+),\s*(\d{4}-\d{2}-\d{2})', text)
    return 'rev %s (%s)' % match.groups() if match else 'unknown revision'


def _workbook(raw):
    import openpyxl
    return openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)


def _iomux_name(files, device):
    names = [name for name in files if name.startswith(device + '_') and name.endswith('IOMUX.xlsx')]
    if len(names) != 1:
        raise ValueError('%s: IOMUX workbook not found in the PDF attachments' % device)
    return names[0]


def routes(raw, device, source):
    """Package map and pad routes from the IOMUX workbook."""
    wb = _workbook(raw)
    physical = {}
    rows = list(wb[device + '_Pinout'].values)
    headers = list(rows[1])
    # Column order differs between RM revisions and devices: look columns up by name.
    pin_col = headers.index(device + '_172hdqfp')
    pad_col = headers.index('Pin Name')
    for r in rows[2:]:
        if isinstance(r[pin_col], int) and 1 <= r[pin_col] <= PINS and r[pad_col]:
            key, pad = str(r[pin_col]), str(r[pad_col]).strip()
            if key in physical and physical[key] != pad:
                raise ValueError('Conflicting physical pin ' + key)
            physical[key] = pad
    if len(physical) != PINS:
        raise ValueError('Incomplete %s package' % device)
    pads = set(physical.values())
    found = {}
    pad = mscr = None
    for r in list(wb[device + '_IO Signal Table'].values)[2:]:
        port, cr, sss, signal, module, desc, direction = r[:7]
        if port:
            pad = str(port).strip()
            mscr = str(cr) if cr and 'MSCR' in str(cr) else None
        if pad not in pads or not re.fullmatch(r'PT[A-Z]\d+', pad) or not signal:
            continue
        signal = str(signal).strip()
        if not re.fullmatch(r'[A-Za-z0-9_\[\]]+', signal):
            continue
        if signal.startswith('GPIO['):
            signal = signal.replace('[', '').replace(']', '')
        key = pad + '_' + signal
        record = found.setdefault(key, {'name': key, 'registers': []})
        if sss and re.fullmatch(r'[01_]+', str(sss)):
            register = (str(cr) if cr and ('IMCR' in str(cr) or 'MSCR' in str(cr))
                        else mscr if direction in ('O', 'I/O') else None)
            if register:
                item = [register, int(str(sss).replace('_', ''), 2)]
                if item not in record['registers']:
                    record['registers'].append(item)
    # Direct analog inputs are listed on the pinout sheet only.
    direct = headers.index('Direct Signals')
    for r in rows[2:]:
        if (not isinstance(r[pin_col], int) or not r[pad_col]
                or not re.fullmatch(r'PT[A-Z]\d+', str(r[pad_col]))):
            continue
        for sig in str(r[direct] or '').split('/'):
            if re.fullmatch(r'ADC\d+_[PS]\d+', sig):
                key = str(r[pad_col]) + '_' + sig
                found.setdefault(key, {'name': key, 'registers': []})
    # The IMCR table cross-checks/adds input routes, including bidirectional signals.
    signal = register = None
    for r in list(wb[device + '_Input Muxing'].values)[1:]:
        if r[1]:
            signal, register = str(r[1]), str(r[3])
        sss, src, pad = r[4:7]
        if (src != 'IO_PAD' or pad not in pads or not re.fullmatch(r'PT[A-Z]\d+', str(pad))
                or not re.fullmatch(r'[A-Za-z0-9_\[\]]+', signal)):
            continue
        if not re.fullmatch(r'[01_]+', str(sss)) or 'IMCR' not in register:
            continue
        key = pad + '_' + signal
        record = found.setdefault(key, {'name': key, 'registers': []})
        item = [register, int(str(sss).replace('_', ''), 2)]
        if item not in record['registers']:
            record['registers'].append(item)
    return {'device': device, 'package': PACKAGE, 'source': source, 'physical': physical,
            'routes': sorted(found.values(), key=lambda item: item['name'])}


def padmask(raw, device):
    """``{pad: {index: MSCR number, mask: configurable MSCR bits}}``.

    From the IO Signal Table column "Bits Configurable[31:0]": the SIUL2 MSCR
    bits implemented on each pad (pull, slew rate, drive, input filter, OBE...).
    """
    rows = list(_workbook(raw)[device + '_IO Signal Table'].values)
    column = list(rows[1]).index('Bits Configurable[31:0]')
    result = {}
    for r in rows[2:]:
        port, cr = r[0], r[1]
        if not port or not cr:
            continue
        port = str(port).strip()
        match = re.fullmatch(r'SIUL_MSCR(\d+)', str(cr).strip())
        if not match or not re.fullmatch(r'PT[A-Z]\d+', port):
            continue
        bits = str(r[column]).strip().strip("'")
        if not re.fullmatch(r'[01]{32}', bits):
            raise ValueError('%s %s: unexpected configurable-bits value %r' % (device, port, bits))
        item = {'index': int(match.group(1)), 'mask': int(bits, 2)}
        if port in result and result[port] != item:
            raise ValueError('%s %s: conflicting MSCR rows' % (device, port))
        result[port] = item
    return dict(sorted(result.items()))


def resources(files, device):
    """DMAMUX request slots and interrupt map."""
    names = ['S32K3xx_DMAMUX_map.xlsx', 'S32K3xx_interrupt_map.xlsx']
    raw = [files[name] for name in names]
    dmamux, interrupts = (_workbook(item) for item in raw)
    data = {'source': {name: hashlib.sha256(item).hexdigest() for name, item in zip(names, raw)},
            'dma': {}, 'irq': {}}
    for index in range(2):
        rows = list(dmamux['DMAMUX%d' % index].values)
        column = rows[0].index(device)
        slots = {}
        for r in rows[1:]:
            if r[column] != 'YES' or not isinstance(r[0], int) or not 0 <= r[0] <= 63:
                continue
            record = slots.setdefault(str(r[0]), [])
            label = ' · '.join(str(x) for x in r[1:3] if x)
            if label not in record:
                record.append(label)
        data['dma'][str(index)] = {key: ' / '.join(value) for key, value in slots.items()}
    rows = list(interrupts['Interrupts'].values)
    column = rows[0].index(device)
    for r in rows[1:]:
        if r[column] != 'YES' or not isinstance(r[2], int) or r[6] == 'Reserved' or r[7] == 'Reserved':
            continue
        record = data['irq'].setdefault(str(r[2]), [])
        label = ' · '.join(str(x) for x in r[6:8] if x)
        if label not in record:
            record.append(label)
    return data


def extract(pdf, output, devices=DEVICES):
    for device in devices:
        validate_device(device)
    pdf, output = Path(pdf).expanduser(), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    files = attachments(pdf)
    rev = revision(pdf)
    written = []
    for device in devices:
        name = _iomux_name(files, device)
        raw = files[name]
        source = '%s | S32K3XXRM %s | SHA256 %s' % (name, rev, hashlib.sha256(raw).hexdigest())
        outputs = {
            device + '.json': routes(raw, device, source),
            device + '-padmask.json': padmask(raw, device),
            device + '-resources.json': resources(files, device),
        }
        for filename, data in outputs.items():
            text = (json.dumps(data, indent=2) if filename.endswith('-resources.json')
                    else json.dumps(data, separators=(',', ':')))
            (output / filename).write_text(text)
            written.append(output / filename)
        print('%s: %d pins, %d routes, %d pads, %d IRQs  (%s)'
              % (device, len(outputs[device + '.json']['physical']),
                 len(outputs[device + '.json']['routes']), len(outputs[device + '-padmask.json']),
                 len(outputs[device + '-resources.json']['irq']), rev))
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('pdf', type=Path, help='S32K3XXRM reference manual PDF')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'database')
    parser.add_argument('--devices', nargs='+', default=list(DEVICES), type=validate_device)
    args = parser.parse_args(argv)
    extract(args.pdf, args.output, args.devices)
    return 0


if __name__ == '__main__':
    sys.exit(main())
