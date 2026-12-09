"""Exact, provenance-tracked copying of local NXP RTD 7.0.1 assets.

Nothing is downloaded, installed or invented.  Every file is read from the RTD
package selected in the project and recorded with its origin and SHA-256.
Generated project configuration lives in ``src/`` and ``include/``; vendor code
and headers live under ``Drivers/RTD/``.
"""
import hashlib
import re
import zipfile
from pathlib import Path

from .common import RTD_VERSION

MODULE = {
    'Mcu': 'Mcu_TS_',
    'Port': 'Port_TS_',
    'Dio': 'Dio_TS_',
    'Can': 'Can_43_FLEXCAN_TS_',
    'Adc': 'Adc_TS_',
    'Spi': 'Spi_TS_',
    'Uart': 'Uart_TS_',
    'I2c': 'I2c_TS_',
    'Pwm': 'Pwm_TS_',
    'Mcl': 'Mcl_TS_',
    'BaseNXP': 'BaseNXP_TS_',
    'Rte': 'Rte_TS_',
    'Platform': 'Platform_TS_',
    'Det': 'Det_TS_',
}

# Module source files needed by the direct-IP generators.  Optional files are
# added from ``source_for()`` according to the derived plan.
BASE_SOURCES = {
    ('Mcu', 'src/Clock_Ip.c'): 'Drivers/RTD/Mcu/src/Clock_Ip.c',
    ('Mcu', 'src/Clock_Ip_Data.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Data.c',
    ('Mcu', 'src/Clock_Ip_Divider.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Divider.c',
    ('Mcu', 'src/Clock_Ip_DividerTrigger.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_DividerTrigger.c',
    ('Mcu', 'src/Clock_Ip_ExtOsc.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_ExtOsc.c',
    ('Mcu', 'src/Clock_Ip_FracDiv.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_FracDiv.c',
    ('Mcu', 'src/Clock_Ip_Frequency.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Frequency.c',
    ('Mcu', 'src/Clock_Ip_Gate.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Gate.c',
    ('Mcu', 'src/Clock_Ip_IntOsc.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_IntOsc.c',
    ('Mcu', 'src/Clock_Ip_Monitor.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Monitor.c',
    ('Mcu', 'src/Clock_Ip_Pll.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Pll.c',
    ('Mcu', 'src/Clock_Ip_ProgFreqSwitch.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_ProgFreqSwitch.c',
    ('Mcu', 'src/Clock_Ip_Selector.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Selector.c',
    ('Mcu', 'src/Clock_Ip_Specific.c'): 'Drivers/RTD/Mcu/src/Clock_Ip_Specific.c',
    ('Port', 'src/Siul2_Port_Ip.c'): 'Drivers/RTD/Port/src/Siul2_Port_Ip.c',
    ('Dio', 'src/Siul2_Dio_Ip.c'): 'Drivers/RTD/Dio/src/Siul2_Dio_Ip.c',
    ('BaseNXP', 'src/OsIf_Timer.c'): 'Drivers/RTD/BaseNXP/src/OsIf_Timer.c',
    ('BaseNXP', 'src/OsIf_Timer_System.c'): 'Drivers/RTD/BaseNXP/src/OsIf_Timer_System.c',
    ('Rte', 'src/SchM_Mcu.c'): 'Drivers/RTD/Rte/src/SchM_Mcu.c',
    ('Rte', 'src/SchM_Port.c'): 'Drivers/RTD/Rte/src/SchM_Port.c',
    ('Rte', 'src/SchM_Dio.c'): 'Drivers/RTD/Rte/src/SchM_Dio.c',
}

PERIPHERAL_SOURCES = {
    'CAN': [
        ('Can', 'src/FlexCAN_Ip.c', 'Drivers/RTD/Can/src/FlexCAN_Ip.c'),
        ('Can', 'src/FlexCAN_Ip_HwAccess.c', 'Drivers/RTD/Can/src/FlexCAN_Ip_HwAccess.c'),
        ('Rte', 'src/SchM_Can_43_FLEXCAN.c', 'Drivers/RTD/Rte/src/SchM_Can_43_FLEXCAN.c'),
    ],
    'ADC': [
        ('Adc', 'src/Adc_Sar_Ip.c', 'Drivers/RTD/Adc/src/Adc_Sar_Ip.c'),
        ('Rte', 'src/SchM_Adc.c', 'Drivers/RTD/Rte/src/SchM_Adc.c'),
    ],
    'SPI': [
        ('Spi', 'src/Lpspi_Ip.c', 'Drivers/RTD/Spi/src/Lpspi_Ip.c'),
        ('Rte', 'src/SchM_Spi.c', 'Drivers/RTD/Rte/src/SchM_Spi.c'),
    ],
    'UART': [
        ('Uart', 'src/Lpuart_Uart_Ip.c', 'Drivers/RTD/Uart/src/Lpuart_Uart_Ip.c'),
        ('Rte', 'src/SchM_Uart.c', 'Drivers/RTD/Rte/src/SchM_Uart.c'),
    ],
    'I2C': [
        ('I2c', 'src/Lpi2c_Ip.c', 'Drivers/RTD/I2c/src/Lpi2c_Ip.c'),
        ('Rte', 'src/SchM_I2c.c', 'Drivers/RTD/Rte/src/SchM_I2c.c'),
    ],
    'PWM': [
        ('Pwm', 'src/Emios_Pwm_Ip.c', 'Drivers/RTD/Pwm/src/Emios_Pwm_Ip.c'),
        ('Mcl', 'src/Emios_Mcl_Ip.c', 'Drivers/RTD/Mcl/src/Emios_Mcl_Ip.c'),
        ('Rte', 'src/SchM_Pwm.c', 'Drivers/RTD/Rte/src/SchM_Pwm.c'),
        ('Rte', 'src/SchM_Mcl.c', 'Drivers/RTD/Rte/src/SchM_Mcl.c'),
    ],
}

IRQ_SOURCES = {
    'CAN': ('Can', 'src/FlexCAN_Ip_Irq.c', 'Drivers/RTD/Can/src/FlexCAN_Ip_Irq.c'),
    'ADC': ('Adc', 'src/Adc_Sar_Ip_Irq.c', 'Drivers/RTD/Adc/src/Adc_Sar_Ip_Irq.c'),
    'SPI': ('Spi', 'src/Lpspi_Ip_Irq.c', 'Drivers/RTD/Spi/src/Lpspi_Ip_Irq.c'),
    'UART': ('Uart', 'src/Lpuart_Uart_Ip_Irq.c', 'Drivers/RTD/Uart/src/Lpuart_Uart_Ip_Irq.c'),
    'I2C': ('I2c', 'src/Lpi2c_Ip_Irq.c', 'Drivers/RTD/I2c/src/Lpi2c_Ip_Irq.c'),
    'PWM': ('Pwm', 'src/Emios_Pwm_Ip_Irq.c', 'Drivers/RTD/Pwm/src/Emios_Pwm_Ip_Irq.c'),
}

BOOT_SOURCES = {
    ('Platform', 'startup/src/m7/startup.c'): 'Drivers/RTD/Platform/src/startup.c',
    ('Platform', 'startup/src/m7/exceptions.c'): 'Drivers/RTD/Platform/src/exceptions.c',
    ('Platform', 'startup/src/system.c'): 'Drivers/RTD/Platform/src/system.c',
    ('Platform', 'startup/src/m7/gcc/startup_cm7.s'): 'Core/Startup/startup.s',
    ('Platform', 'build_files/gcc/linker_flash_s32k344.ld'): 'linker/S32K344.ld',
}

# Wizard-derived files that are fixed for S32K344.  Clock_Ip_Cfg.c and the
# peripheral PBcfg files are emitted dynamically and are never vendored.
FIXED_CONFIG = {
    ('BaseNXP', 'wizard_data/S32K344/Clock_Ip_Cfg.c'): 'Core/Src/Clock_Ip_Cfg.c',
    ('BaseNXP', 'wizard_data/S32K344/Clock_Ip_Cfg.h'): 'Core/Inc/Clock_Ip_Cfg.h',
    ('BaseNXP', 'wizard_data/S32K344/Clock_Ip_Cfg_Defines.h'): 'Core/Inc/Clock_Ip_Cfg_Defines.h',
    ('BaseNXP', 'wizard_data/S32K344/DeviceDefinition.h'): 'Core/Inc/DeviceDefinition.h',
    ('BaseNXP', 'wizard_data/S32K344/OsIf_ArchCfg.h'): 'Core/Inc/OsIf_ArchCfg.h',
    ('BaseNXP', 'wizard_data/S32K344/OsIf_Cfg.h'): 'Core/Inc/OsIf_Cfg.h',
    ('BaseNXP', 'wizard_data/S32K344/Siul2_Port_Ip_Defines.h'): 'Core/Inc/Siul2_Port_Ip_Defines.h',
    ('BaseNXP', 'wizard_data/S32K344/Soc_Ips.h'): 'Core/Inc/Soc_Ips.h',
}

HEADER_RULES = {
    'BaseNXP': (('include/', 'Drivers/RTD/include/'),
                ('header/', 'Drivers/RTD/include/'),
                ('wizard_data/S32K344/', 'Drivers/RTD/include/')),
    'Mcu': (('include/', 'Drivers/RTD/include/'),),
    'Port': (('include/', 'Drivers/RTD/include/'),),
    'Can': (('include/', 'Drivers/RTD/include/'),),
    'Adc': (('include/', 'Drivers/RTD/include/'),),
    'Spi': (('include/', 'Drivers/RTD/include/'),),
    'Uart': (('include/', 'Drivers/RTD/include/'),),
    'I2c': (('include/', 'Drivers/RTD/include/'),),
    'Pwm': (('include/', 'Drivers/RTD/include/'),),
    'Mcl': (('include/', 'Drivers/RTD/include/'),),
    'Platform': (('include/', 'Drivers/RTD/include/'),
                 ('startup/include/', 'Drivers/RTD/include/')),
    'Rte': (('include/', 'Drivers/RTD/include/'),),
    'Det': (('include/', 'Drivers/RTD/include/'),),
}


def required_sources(plan):
    """Return exact vendor source targets needed by a derived plan."""
    targets = dict(BASE_SOURCES)
    targets.update(BOOT_SOURCES)
    targets.update(FIXED_CONFIG)
    kinds = []
    if plan['can']:
        kinds.append('CAN')
    if plan['adc']:
        kinds.append('ADC')
    if plan['spi']:
        kinds.append('SPI')
    if plan['uart']:
        kinds.append('UART')
    if plan['i2c']:
        kinds.append('I2C')
    if plan['pwm']:
        kinds.append('PWM')
    for kind in kinds:
        for module, tail, target in PERIPHERAL_SOURCES[kind]:
            targets[(module, tail)] = target
    if any(item.get('interrupt') or item.get('dma') for item in
           plan['can'] + plan['adc'] + plan['spi'] + plan['uart'] + plan['i2c'] + plan['pwm']):
        for kind in kinds:
            if kind in IRQ_SOURCES:
                module, tail, target = IRQ_SOURCES[kind]
                targets[(module, tail)] = target
        targets[('BaseNXP', 'src/OsIf_Software_Semaphore.c')] = 'Drivers/RTD/BaseNXP/src/OsIf_Software_Semaphore.c'
    return targets


def _parts(name):
    """Return ``(short_module, zip_tail)`` for any RTD archive/path entry."""
    normalized = str(name).replace('\\', '/')
    marker = normalized.rfind('/RTD/')
    relative = normalized[marker + 5:] if marker >= 0 else normalized
    parts = relative.split('/')
    if len(parts) < 2:
        return None
    token = parts[0]
    if '_TS_' not in token:
        return None
    short = token.split('_TS_')[0]
    if short not in MODULE.values():
        for key, value in MODULE.items():
            if token.startswith(value):
                short = key
                break
        else:
            return None
    return short, '/'.join(parts[1:])


def _headers(module, tail, short):
    rules = HEADER_RULES.get(short, ())
    for source, target in rules:
        if tail.startswith(source) and tail.endswith('.h'):
            name = tail[len(source):]
            # Do not vendor pre-compile templates: they contain generator syntax.
            if '/generate_P' in tail:
                continue
            yield 'Drivers/RTD/include/' + name, target
            yield 'include/' + name, target


def vendor_assets(location, plan):
    """Return ``{target: (bytes, origin)}`` for exact files in a local package."""
    import firmwarepackages

    firmwarepackages.check_rtd(location, require_assets=True)
    base = Path(location).expanduser()
    wanted = required_sources(plan)
    assets = {}

    def accept(name, data, origin):
        parsed = _parts(name)
        if not parsed:
            return
        short, tail = parsed
        direct = wanted.get((short, tail))
        if direct:
            assets.setdefault(direct, (data, origin))
        for target, _ in _headers(short, tail, None):
            assets.setdefault(target, (data, origin))

    def scan_zip(path):
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if not info.is_dir():
                    accept(info.filename, archive.read(info), str(path) + '!' + info.filename)

    if base.is_dir():
        for path in base.rglob('*'):
            if path.is_file():
                accept(str(path), path.read_bytes(), str(path))
        if set(wanted.values()) - assets.keys():
            for archive in sorted(base.rglob('*')):
                if archive.suffix.lower() != '.zip' and not zipfile.is_zipfile(archive):
                    continue
                try:
                    scan_zip(archive)
                except (OSError, zipfile.BadZipFile):
                    continue
                if not (set(wanted.values()) - assets.keys()):
                    break
    elif zipfile.is_zipfile(base):
        scan_zip(base)

    missing = sorted(set(wanted.values()) - assets.keys())
    if missing:
        raise ValueError('Local RTD ' + RTD_VERSION + ' package lacks required files: '
                         + ', '.join(missing))
    # Keep pristine NXP wizard headers as provenance before replacing generated copies.
    for header in ('Clock_Ip_Cfg.h', 'Clock_Ip_Cfg_Defines.h', 'OsIf_Cfg.h',
                   'Siul2_Port_Ip_Defines.h'):
        original = assets.get('include/' + header)
        if original:
            assets['Drivers/RTD/wizard/' + header] = original
    # Generator-owned configuration files must not be shadowed by vendored copies.
    for header in ('Clock_Ip_Cfg.h', 'Clock_Ip_Cfg_Defines.h', 'Siul2_Port_Ip_Cfg.h',
                   'Siul2_Port_Ip_Defines.h', 'OsIf_Cfg.h',
                   'FlexCAN_Ip_Cfg.h', 'FlexCAN_Ip_CfgDefines.h', 'FlexCAN_Ip_PBcfg.h',
                   'Adc_Sar_Ip_Cfg.h', 'Adc_Sar_Ip_CfgDefines.h', 'Adc_Sar_Ip_PBcfg.h',
                   'Lpspi_Ip_Cfg.h', 'Lpspi_Ip_CfgDefines.h', 'Lpspi_Ip_PBcfg.h',
                   'Lpuart_Uart_Ip_Cfg.h', 'Lpuart_Uart_Ip_Defines.h',
                   'Lpuart_Uart_Ip_PBcfg.h', 'Lpi2c_Ip_Cfg.h', 'Lpi2c_Ip_CfgDefines.h',
                   'Lpi2c_Ip_PBcfg.h', 'Emios_Pwm_Ip_Cfg.h', 'Emios_Pwm_Ip_CfgDefines.h',
                   'Emios_Pwm_Ip_PBcfg.h', 'Emios_Mcl_Ip_Cfg.h',
                   'Emios_Mcl_Ip_Cfg_Defines.h', 'Emios_Mcl_Ip_PBcfg.h'):
        assets.pop('include/' + header, None)
        assets.pop('Drivers/RTD/include/' + header, None)
    return assets


def adapt_assets(assets):
    """Apply the exact startup adaptations required by GNU 14 for this package."""
    result = dict(assets)
    data, origin = result['Core/Startup/startup.s']
    text = data.decode('utf-8', errors='replace')
    if '_core_loop:' in text and '.type _core_loop' not in text:
        text = text.replace('_core_loop:', '.type _core_loop, %function\n.thumb_func\n_core_loop:', 1)
    text = text.replace('.long SVC_Handler+1', '.long SVC_Handler')
    result['Core/Startup/startup.s'] = (text.encode('utf-8'), origin + ' (GNU 14 startup adaptation)')
    return result


def provenance(assets):
    return {target: {'sha256': hashlib.sha256(data).hexdigest(), 'origin': origin}
            for target, (data, origin) in sorted(assets.items())}


def cmake_sources(assets):
    """Return the generated source list for CMake, in dependency order."""
    def key(target):
        path = Path(target)
        if path.parts[0] == 'src':
            return (0, '')
        order = ('Mcu', 'BaseNXP', 'Rte', 'Port', 'Dio', 'Can', 'Adc', 'Spi',
                 'Uart', 'I2c', 'Pwm', 'Mcl', 'Platform')
        return (1, order.index(path.parts[1]) if len(path.parts) > 1 and path.parts[1] in order else 99)
    generated = ['src/Clock_Ip_Cfg.c', 'src/Siul2_Port_Ip_Cfg.c',
                 'src/FlexCAN_Ip_PBcfg.c', 'src/Adc_Sar_Ip_PBcfg.c',
                 'src/Lpspi_Ip_PBcfg.c', 'src/Lpuart_Uart_Ip_PBcfg.c',
                 'src/Lpi2c_Ip_PBcfg.c', 'src/Emios_Pwm_Ip_PBcfg.c']
    vendor = sorted((target for target in assets if target.startswith('Drivers/RTD/')
                     and target.endswith('.c')), key=key)
    return generated + vendor + ['Drivers/RTD/Platform/src/startup.c',
                                 'Drivers/RTD/Platform/src/exceptions.c',
                                 'Drivers/RTD/Platform/src/nvic.c',
                                 'Drivers/RTD/Platform/src/system.c',
                                 'Core/Src/system_s32k344.c']
