"""Install locally derived MCU data without touching the current project."""
import json
from pathlib import Path
import tempfile

import paths
import nxpimport


def install(pdf, device, destination=None):
    nxpimport.validate_device(device)
    destination = Path(destination) if destination is not None else paths.DATABASE
    names = [device + suffix for suffix in ('.json', '-padmask.json', '-resources.json')]
    if any((destination / name).exists() for name in names):
        raise ValueError('MCU data already exists for '+device+'. Existing databases will not be overwritten.')
    # Parse every required workbook before publishing any database file.
    with tempfile.TemporaryDirectory(prefix='s32-mcu-') as directory:
        stage = Path(directory)
        try:
            nxpimport.extract(pdf, stage, (device,))
        except (KeyError, IndexError, ValueError) as error:
            raise ValueError('Cannot import '+device+': compatible NXP IOMUX, HDQFP172, pad masks, '
                             'DMAMUX and interrupt tables are required. '+str(error)) from error
        data = json.loads((stage / names[0]).read_text())
        masks = json.loads((stage / names[1]).read_text())
        resources = json.loads((stage / names[2]).read_text())
        if (len(data.get('physical', {})) != 172 or not data.get('routes') or not masks
                or not resources.get('irq') or any(not resources.get('dma', {}).get(str(i)) for i in range(2))):
            raise ValueError('Incomplete MCU data; nothing was installed.')
        destination.mkdir(parents=True, exist_ok=True)
        created = []
        try:
            # Publish routing last, so discovery cannot observe a partial device.
            for name in (names[1], names[2], names[0]):
                target = destination / name
                with target.open('x') as output:
                    created.append(target)
                    output.write((stage / name).read_text())
        except Exception:
            for target in created:
                target.unlink(missing_ok=True)
            raise
    return device
