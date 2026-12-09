"""Collect exact NXP RTD 7.0.1 assets required by the unified generator.

The local package is never modified or downloaded.  Files are read from the
extracted update site (or its archives) and returned with their origin so the
generation manifest can record provenance and SHA-256 hashes.
"""
import zipfile
from pathlib import Path

import rtdcan

# Direct-IP driver sources that extend the proven RTD CAN backend.
# The LPUART/LPI2C drivers are configured for interrupt transfers, so their ISR
# translation units are always compiled even when no user IRQ is allocated.
EXTRA_SOURCES = {
    'Dio': ['Siul2_Dio_Ip.c'],
    'Adc': ['Adc_Sar_Ip.c'],
    'Spi': ['Lpspi_Ip.c'],
    'Uart': ['Lpuart_Uart_Ip.c', 'Lpuart_Uart_Ip_Irq.c'],
    'I2c': ['Lpi2c_Ip.c', 'Lpi2c_Ip_Irq.c'],
    'Pwm': ['Emios_Pwm_Ip.c'],
    'Mcl': ['Emios_Mcl_Ip.c'],
}

EXTRA_RTE = ['SchM_Dio.c', 'SchM_Adc.c', 'SchM_Spi.c', 'SchM_Uart.c',
             'SchM_I2c.c', 'SchM_Pwm.c', 'SchM_Mcl.c']

EXTRA_HEADER_PREFIXES = {
    'Dio_': ('include',),
    'Adc_': ('include',),
    'Spi_': ('include',),
    'Uart_': ('include',),
    'I2c_': ('include',),
    'Pwm_': ('include',),
    'Mcl_': ('include',),
}

EXTRA_HEADER_TARGETS = {
    'Dio_': 'Drivers/RTD/Dio',
    'Adc_': 'Drivers/RTD/Adc',
    'Spi_': 'Drivers/RTD/Spi',
    'Uart_': 'Drivers/RTD/Uart',
    'I2c_': 'Drivers/RTD/I2c',
    'Pwm_': 'Drivers/RTD/Pwm',
    'Mcl_': 'Drivers/RTD/Mcl',
}

EXPECTED_SOURCES = {
    'Drivers/RTD/' + short + '/src/' + name
    for short, names in EXTRA_SOURCES.items() for name in names
} | {'Drivers/RTD/Rte/src/' + name for name in EXTRA_RTE}


def collect(location):
    """Return ``{target: (bytes, origin)}`` for all required RTD and startup files."""
    assets = rtdcan.vendor_assets(location)

    def accept(name, data, origin):
        parts = rtdcan._rtd_parts(name)
        if not parts:
            return
        module, tail = parts
        for short, names in EXTRA_SOURCES.items():
            if not module.startswith(short + '_TS_'):
                continue
            leaf = tail.rsplit('/', 1)[-1]
            if tail.startswith('src/') and leaf in names:
                target = 'Drivers/RTD/' + short + '/src/' + leaf
                assets.setdefault(target, (data, origin))
        if module.startswith('Rte_TS_') and tail.startswith('src/'):
            leaf = tail.rsplit('/', 1)[-1]
            if leaf in EXTRA_RTE:
                target = 'Drivers/RTD/Rte/src/' + leaf
                assets.setdefault(target, (data, origin))
        for prefix, dirs in EXTRA_HEADER_PREFIXES.items():
            if not module.startswith(prefix):
                continue
            for directory in dirs:
                head = directory + '/'
                if not tail.startswith(head) or not tail.endswith('.h'):
                    continue
                remainder = tail[len(head):]
                # Pre-compile templates contain generator scripts, not C.
                if remainder.startswith('generate_') or '/generate_' in remainder:
                    continue
                target = EXTRA_HEADER_TARGETS[prefix] + '/' + directory + '/' + remainder
                assets.setdefault(target, (data, origin))

    def scan_zip(path, origin_prefix):
        try:
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if info.is_dir() or '/RTD/' not in info.filename:
                        continue
                    accept(info.filename, archive.read(info),
                           origin_prefix + '!' + info.filename)
        except (OSError, zipfile.BadZipFile):
            pass

    base = Path(location).expanduser()
    if base.is_dir():
        for path in base.rglob('*'):
            if not path.is_file():
                continue
            name = str(path).replace('\\', '/')
            if '/RTD/' in name:
                accept(name, path.read_bytes(), str(path))
        for archive in sorted(base.rglob('*')):
            if archive.suffix.lower() != '.zip' and not zipfile.is_zipfile(archive):
                continue
            scan_zip(archive, str(archive))
            if not (EXPECTED_SOURCES - assets.keys()):
                break
    elif zipfile.is_zipfile(base):
        scan_zip(base, str(base))

    missing = sorted(EXPECTED_SOURCES - assets.keys())
    if missing:
        raise ValueError('Local RTD 7.0.1 package lacks required files: ' + ', '.join(missing))
    return assets
