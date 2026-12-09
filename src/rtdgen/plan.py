"""Configuration derivation for the unified RTD generator.

Every value here comes from the saved project model, an existing validated
planner, or the imported NXP IOMUX database.  No project-specific constants are
used; the reference project used by the tests is only one input to these rules.
"""
import re
from copy import deepcopy

from .common import clock_plan, pin_plan


def _params(project, name, defaults):
    data = project.params.setdefault(name, {})
    for key, value in defaults.items():
        data.setdefault(key, deepcopy(value))
    return data


def _number(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _instances(project, prefix):
    from config import group
    names = set()
    for name, mode in project.modes.items():
        if mode != 'Disabled' and name.startswith(prefix) and group_from_name(project, name) == prefix:
            names.add(name)
    for route_name in project.assignments.values():
        route = project.db.routes.get(route_name)
        if route and group(route) == prefix:
            names.add(route.peripheral if prefix == 'eMIOS' else group(route))
    return sorted(names)


def group_from_name(project, name):
    return re.sub(r'\d+$', '', name)


def _signals(project, instance):
    from config import group
    result = {}
    for pad, route_name in sorted(project.assignments.items()):
        route = project.db.routes.get(route_name)
        if not route or group(route) != instance:
            continue
        result.setdefault(route.logical_signal.split('_', 1)[-1], []).append(pad)
    return result


def _can(project, clock):
    import canplan
    result = []
    for instance in _instances(project, 'CAN'):
        params = _params(project, instance, {
            'Nominal bitrate (bit/s)': 500000, 'CAN FD': False,
            'Data bitrate (bit/s)': 2000000, 'Operation': 'Normal',
            'RX FIFO': False, 'Interrupt': False, 'Bus-off recovery': True,
            'Sampling': 'Single', 'TX priority': 'CAN ID priority',
        })
        plan = dict(params)
        # The CAN plan is the authoritative GUI/RTD setting; the imported
        # "Nominal bitrate" parameter is informational planning metadata.
        plan.update(canplan.plan(project, instance))
        for key,expected in {'protocol':'Classical CAN','operation':'Normal','fifo':'Disabled',
                             'interrupt':False,'dma':False,'sampling':'Single',
                             'tx_priority':'CAN ID priority','timer_sync':False,'busoff':True}.items():
            if plan[key]!=expected:raise ValueError(instance+': unsupported CAN setting '+key+'; polling backend requires '+str(expected))
        target = _number(plan['target'], 500000)
        sample = float(plan.get('sample', 87.5))
        timing = canplan.solve(clock['flexcan_pe_hz'], target, sample)
        solved = {'clock_hz': clock['flexcan_pe_hz'], 'target': target,
                  'sample': timing.sample, 'prescaler': timing.prescaler,
                  'tseg1': timing.tseg1, 'tseg2': timing.tseg2, 'sjw': timing.sjw}
        plan.update(solved)
        project.params[instance]['CAN plan'].update(solved)
        plan.update({
            'instance': instance,
            'index': int(instance.removeprefix('CAN')),
            'clock_hz': clock['flexcan_pe_hz'],
            'data_target': _number(plan['Data bitrate (bit/s)'], 2000000),
            'segments': timing.fields(),
            'actual': timing.bitrate(clock['flexcan_pe_hz']),
            'pins': _signals(project, instance),
        })
        if not timing.valid() or target<=0 or abs(timing.bitrate(clock['flexcan_pe_hz'])/target-1)>0.005:
            raise ValueError(instance + ': invalid Classical CAN timing')
        result.append(plan)
    return result


def _spi(project):
    import clockplan, serialplan
    result = []
    for instance in _instances(project, 'LPSPI'):
        _params(project, instance, serialplan.SPI)
        settings = serialplan.settings(project, instance)
        mode = project.modes.get(instance, 'Full-duplex master')
        if mode!='Full-duplex master':
            raise ValueError(instance + ': unsupported LPSPI mode ' + mode)
        if settings['Frame bits']!=8 or settings['Chip select']!='Software GPIO':
            raise ValueError(instance+': polling SPI requires 8-bit frames and software GPIO chip select')
        for key in ('Continuous PCS','TX FIFO watermark','RX FIFO watermark','PCSSCK','SCKPCS','SCKSCK','PCSPCS'):
            if settings[key]:raise ValueError(instance+': unsupported SPI setting '+key)
        if settings['CPOL'] not in ('0','1') or settings['CPHA'] not in ('0','1') or settings['First bit'] not in ('MSB first','LSB first'):
            raise ValueError(instance+': invalid SPI frame format')
        target = _number(settings['Frequency (Hz)'], 1000000)
        source, kernel_hz = serialplan.kernel(project, instance)
        prescale, sckset, sckhld = serialplan.solve_spi(kernel_hz, target)
        project.params[instance].update(PRESCALE=prescale, SCKSET=sckset, SCKHLD=sckhld)
        settings = serialplan.settings(project, instance)
        rate = serialplan.result(project, instance)
        if rate['warnings']:
            raise ValueError(instance + ': ' + '; '.join(rate['warnings']))
        result.append({
            'instance': instance, 'index': int(instance.removeprefix('LPSPI')),
            'mode': mode, 'master': mode.endswith('master'),
            'target': target,
            'rate': round(rate['rate']), 'kernel_hz': kernel_hz,
            'source': source,
            'prescale': prescale, 'sckset': sckset,
            'sckhld': sckhld, 'frame_bits': _number(settings['Frame bits'], 8),
            'cpol': _number(settings['CPOL'], 0), 'cpha': _number(settings['CPHA'], 0),
            'first_bit': settings['First bit'], 'chip_select': settings['Chip select'],
            'pcs': _number(settings['PCS'], 0), 'pcs_polarity': settings['PCS polarity'],
            'pins': _signals(project, instance),
        })
    return result


def _uart(project):
    import serialplan
    result = []
    for instance in _instances(project, 'LPUART'):
        params = _params(project, instance, serialplan.UART)
        settings = serialplan.settings(project, instance)
        mode = project.modes.get(instance, 'Asynchronous')
        if mode not in ('Asynchronous', 'Hardware flow control'):
            raise ValueError(instance + ': unsupported LPUART mode ' + mode)
        # Keep saved dividers only while they still meet the saved baud rate.
        # A baud edit makes them stale, so derive fresh ones instead of rejecting
        # a valid target because of the previous configuration.
        _, kernel_hz = serialplan.kernel(project, instance)
        target = _number(settings['Baud rate'], 115200)
        osr, sbr = _number(settings.get('OSR'), -1), _number(settings.get('SBR'), -1)
        stale = not (3 <= osr <= 31 and 1 <= sbr <= 8191)
        if not stale:
            stale = abs(kernel_hz / ((osr + 1) * sbr) / target - 1) > 0.02
        if stale:
            osr, sbr = serialplan.solve_uart(kernel_hz, target)
            project.params[instance].update(OSR=osr, SBR=sbr)
            settings = serialplan.settings(project, instance)
        rate = serialplan.result(project, instance)
        if rate['warnings']:
            raise ValueError(instance + ': ' + '; '.join(rate['warnings']))
        if settings['Stop bits'] not in ('1','2') or settings['Data direction'] not in ('Receive and transmit','Receive only','Transmit only'):
            raise ValueError(instance+': invalid UART stop bits or direction')
        parity = settings['Parity']
        if parity not in ('None', 'Even', 'Odd'):
            raise ValueError(instance + ': unsupported parity ' + str(parity))
        bits = _number(settings['Data bits'], 8)
        if bits not in (7, 8, 9):
            raise ValueError(instance + ': unsupported data width ' + str(bits))
        result.append({
            'instance': instance, 'index': int(instance.removeprefix('LPUART')),
            'mode': mode, 'target': _number(settings['Baud rate'], 115200),
            'rate': round(rate['rate']), 'kernel_hz': rate['kernel_hz'],
            'source': rate['source'], 'osr': settings['OSR'], 'sbr': settings['SBR'],
            'data_bits': bits, 'parity': parity,
            'stop_bits': _number(settings['Stop bits'], 1),
            'direction': settings['Data direction'],
            'flow': mode == 'Hardware flow control',
            'pins': _signals(project, instance),
        })
    return result


def _i2c(project):
    import i2cplan
    result = []
    for instance in _instances(project, 'LPI2C'):
        params = _params(project, instance, i2cplan.DEFAULTS)
        settings = i2cplan.settings(project, instance)
        mode = project.modes.get(instance, 'I2C master')
        if mode!='I2C master':
            raise ValueError(instance + ': unsupported LPI2C mode ' + mode)
        for key in ('General call','RXSTALL','TXDSTALL','ADRSTALL','ACKSTALL'):
            if settings[key]:raise ValueError(instance+': unsupported I2C setting '+key)
        rate = i2cplan.result(project, instance)
        if rate['warnings']:
            raise ValueError(instance + ': ' + '; '.join(rate['warnings']))
        result.append({
            'instance': instance, 'index': int(instance.removeprefix('LPI2C')),
            'mode': mode, 'master': mode == 'I2C master',
            'target': _number(settings['Bus speed (Hz)'], 100000),
            'rate': round(rate['rate']), 'kernel_hz': rate['kernel_hz'],
            'timing': {key: settings[key] for key in i2cplan.TIMING},
            'address_bits': _number(settings['Address bits'], 7),
            'slave_address': _number(settings['Slave address'], 0),
            'general_call': bool(settings['General call']),
            'filters': {'sda':settings['FILTSDA'],'scl':settings['FILTSCL']},
            'pins': _signals(project, instance),
        })
    return result


def _adc(project):
    import adcplan
    result = []
    for instance in _instances(project, 'ADC'):
        params = _params(project, instance, {
            'Resolution (bits)': 12, 'Sample time (cycles)': 16,
            'Conversion': 'Normal single', 'Trigger': 'Software',
        })
        plan = adcplan.plan(project, instance)
        sequence = adcplan.sequence(project, instance)
        warnings = adcplan.warnings(project, instance)
        if plan['dma'] or plan['interrupt'] or plan['conversion']!='Normal single' or plan['trigger']!='Software':
            raise ValueError(instance + ': ' + '; '.join(warnings + ['mode is not supported by the RTD SAR ADC path']))
        if plan['resolution'] not in (8,10,12,14):raise ValueError(instance+': invalid ADC resolution')
        sampling=[plan['sampling'][kind] for kind in ('Precision','Standard','External')]
        if any(type(n) is not int or not 8<=n<=255 for n in sampling):raise ValueError(instance+': ADC sample cycles must be 8–255')
        channels = []
        if not sequence:raise ValueError(instance+': select at least one ADC input')
        for order, (signal, route) in enumerate(sequence):
            match=re.fullmatch(r'ADC\d+_P([0-7])',signal)
            if not match:raise ValueError(instance+': this ADC backend currently supports precision P0..P7 inputs only')
            channel = int(match.group(1))
            channels.append({
                'signal': signal, 'channel': channel, 'pad': route.pin,
                'index': order, 'label': project.labels.get(route.pin, ''),
            })
        result.append({
            'instance': instance, 'index': int(instance.removeprefix('ADC')),
            'channels': channels, 'resolution': plan['resolution'],
            'sample_cycles': sampling,
            'conversion': plan['conversion'], 'trigger': plan['trigger'],
            'calibrate': bool(plan['calibrate']),
        })
    return result


def _pwm(project, clock):
    import clockplan
    channels = []
    pattern = re.compile(r'^eMIOS_(\d+)_CH\[(\d+)\]_H$')
    for pad, route_name in sorted(project.assignments.items()):
        route = project.db.routes.get(route_name)
        if not route or not route.peripheral.startswith('eMIOS'):
            continue
        match = pattern.fullmatch(route.logical_signal)
        if not match:
            raise ValueError(pad + ': unsupported eMIOS signal ' + route.logical_signal)
        instance, channel = int(match.group(1)), int(match.group(2))
        params = _params(project, route.logical_signal, {
            'Frequency (Hz)': 1000, 'Duty cycle (%)': 50, 'Polarity': 'Normal',
            'Prescaler': 1,
        })
        frequency = _number(params['Frequency (Hz)'], 1000)
        duty = _number(params['Duty cycle (%)'], 50)
        prescaler = _number(params['Prescaler'], 1)
        if not 1 <= frequency <= 1000000 or not 0 <= duty <= 100 or prescaler not in (1, 2, 4, 8, 16, 32, 64, 128):
            raise ValueError(route.logical_signal + ': invalid PWM frequency, duty or prescaler')
        if params['Polarity'] not in ('Normal', 'Inverted'):
            raise ValueError(route.logical_signal + ': invalid PWM polarity')
        source_hz = round(clockplan.evaluate(project.clock, project.device)['AIPS_PLAT_CLK'] * 1_000_000)
        period = round(source_hz / (prescaler * frequency))
        if not 2 <= period <= 0xFFFF:
            raise ValueError(route.logical_signal + ': PWM period is outside the 16-bit counter range')
        channels.append({
            'pad': pad, 'instance': instance, 'channel': channel,
            'frequency': frequency, 'duty': duty, 'polarity': params['Polarity'],
            'prescaler': prescaler, 'source_hz': source_hz, 'period': period,
            'compare': round(period * duty / 100), 'label': project.labels.get(pad, ''),
        })
    for instance in {c['instance'] for c in channels}:
        shared={(c['period'],c['prescaler']) for c in channels if c['instance']==instance}
        if len(shared)!=1:raise ValueError('eMIOS instance '+str(instance)+': channels sharing a counter must share period and prescaler')
    return sorted(channels, key=lambda item: (item['instance'], item['channel']))


# Imported interrupt labels are descriptive, so the owner is derived from the
# leading "Peripheral instance ·" component of the NXP interrupt map.
_IRQ_OWNERS = (
    (re.compile(r'^FlexCAN(\d+)_(\d+)$'), 'CAN'),
    (re.compile(r'^LPUART\s*(\d+)$'), 'UART'),
    (re.compile(r'^LPI2C\s*(\d+)$'), 'I2C'),
    (re.compile(r'^LPSPI\s*(\d+)$'), 'SPI'),
    (re.compile(r'^ADC\s*(\d+)$'), 'ADC'),
    (re.compile(r'^eMIOS\s*(\d+)$'), 'PWM'),
)
_PREFIX = {'UART': 'LPUART', 'I2C': 'LPI2C', 'SPI': 'LPSPI', 'ADC': 'ADC'}
# CAN, ADC, SPI and eMIOS are still initialised in polling mode in this release.
# No driver source enables their peripheral interrupt, so the generation report
# marks them as inert and their NVIC lines remain disabled.
_INERT = {'CAN', 'ADC', 'SPI', 'PWM'}


def _irq_target(label):
    """Return owner/handler data for an imported interrupt label.

    The CMSIS handler names differ from the database labels (for example
    ``FlexCAN1_0`` is served by ``CAN1_ORED_IRQHandler``).  ``None`` means the
    interrupt has no RTD ISR that this generator can wire.
    """
    first = (label or '').split('·', 1)[0].strip()
    for pattern, kind in _IRQ_OWNERS:
        match = pattern.match(first)
        if not match:
            continue
        if kind == 'CAN':
            index, line = int(match.group(1)), int(match.group(2))
            handler = {
                0: 'CAN%d_ORED_IRQHandler' % index,
                1: 'CAN%d_ORED_0_31_MB_IRQHandler' % index,
                2: 'CAN%d_ORED_32_63_MB_IRQHandler' % index,
                3: 'CAN%d_ORED_64_95_MB_IRQHandler' % index,
            }.get(line)
            return {'kind': kind, 'field': str(index),
                    'module': 'CAN' + str(index), 'handler': handler}
        index = int(match.group(1))
        prefix = _PREFIX.get(kind, kind)
        handler = None
        if kind == 'UART':
            handler = 'LPUART_UART_IP_%d_IRQHandler' % index
        elif kind == 'I2C':
            handler = 'LPI2C%d_Master_Slave_IRQHandler' % index
        elif kind == 'SPI':
            handler = 'Lpspi_Ip_LPSPI_%d_IRQHandler' % index
        elif kind == 'ADC':
            handler = 'Adc_Sar_%d_Isr' % index
        return {'kind': kind, 'field': str(index),
                'module': prefix + str(index), 'handler': handler}
    return None


def _nvic(project, plan):
    """Derive the NVIC enable/priority list from ``project.irq``."""
    import resources
    table = resources.resources(project.device)['irq']
    active = set()
    for section in ('can', 'adc', 'spi', 'uart', 'i2c'):
        active.update(item['instance'] for item in plan[section])
    emios = {str(channel['instance']) for channel in plan['pwm']}
    group = project.project_settings.get('nvic_prigroup', 3)
    irqs = []
    orphans = []
    for text, settings in sorted(project.irq.items(), key=lambda item: int(item[0])):
        number = int(text)
        labels = table.get(text, [])
        label = ' / '.join(labels) or 'unknown interrupt'
        target = _irq_target(labels[0] if labels else '')
        dma = re.match(r'^DMA TCD (\d+)\b', labels[0] if labels else '')
        if dma:
            raise ValueError('IRQ %d (%s): eDMA channel interrupts need an application ISR '
                             'and TCD completion handling, which are not generated; disable it '
                             'in NVIC Settings and poll the channel or add the ISR in user code'
                             % (number, label))
        if target is None:
            orphans.append('%d (%s)' % (number, label))
            continue
        enabled = (target['field'] in emios if target['kind'] == 'PWM'
                   else target['module'] in active)
        if not enabled:
            orphans.append('%d (%s)' % (number, label))
            continue
        priority = settings['priority']
        preemption, subpriority = resources.split_priority(project, priority)
        irqs.append({
            'number': number,
            'name': labels[0] if labels else 'IRQ ' + text,
            'label': label,
            'module': target['module'],
            'kind': target['kind'],
            'priority': priority,
            'preemption': preemption,
            'subpriority': subpriority,
            'handler': target['handler'],
            'inert': target['kind'] in _INERT,
        })
    if orphans:
        raise ValueError('IRQ allocations are not attributable to an enabled '
                         'peripheral: ' + '; '.join(orphans))
    return {'prigroup': group, 'irqs': irqs}


def _dma(project):
    """DMAMUX routing derived from ``project.dma`` (S32K344: 2 x 16 channels).

    DMAMUX CHCFG registers are byte-swapped within each 32-bit word: channel 0 of
    a DMAMUX is at base + 0x3, i.e. ``CHCFG[3]`` in the NXP header (NXP community
    thread "S32K344 bare-metal DMA initialization", confirmed by NXP support).
    Only the request routing is generated; TCDs are owned by the application.
    """
    import resources
    channels = []
    for text, settings in sorted(project.dma.items(), key=lambda item: int(item[0])):
        channel = int(text)
        slot = int(settings['slot'])
        choices = resources.dma_choices(project.device, channel)
        if str(slot) not in choices or slot == 0:
            raise ValueError('DMA channel %d: request slot %d is unavailable' % (channel, slot))
        local = channel % 16
        periodic = bool(settings.get('periodic'))
        if periodic and local > 3:
            raise ValueError('DMA channel %d: periodic trigger needs DMAMUX channel 0-3' % channel)
        channels.append({
            'channel': channel, 'mux': channel // 16, 'local': local,
            'register': (local & ~3) | (3 - (local & 3)),
            'slot': slot, 'periodic': periodic, 'source': choices[str(slot)],
        })
    used = {}
    for item in channels:
        key = (item['mux'], item['slot'])
        if key in used:
            raise ValueError('DMA channels %d and %d both route %s; a DMAMUX request can be '
                             'routed to only one channel' % (used[key], item['channel'], item['source']))
        used[key] = item['channel']
    return channels


def validate_config(project):
    """Return a complete generation plan or raise a precise validation error."""
    from config import group
    import middleware

    import resources,serialplan,i2cplan
    project=deepcopy(project)
    if project.issues():raise ValueError('; '.join(pad+': '+message for pad,message in project.issues()))
    if resources.validate(project):raise ValueError('; '.join(resources.validate(project)))
    serialplan.validate_saved(project);i2cplan.validate_saved(project)
    if not project.project_settings.get('generate_main',True):raise ValueError('Unified RTD backend requires main generation')
    if project.device != 'S32K344':
        raise ValueError('Unified RTD generator currently supports S32K344 only')
    clock = clock_plan(project)
    pins = pin_plan(project)
    modules = sorted(projectplan_modules(project))
    unsupported = sorted(set(modules) - {
        'CAN0', 'CAN1', 'ADC0', 'ADC1', 'GPIO', 'LPI2C0', 'LPI2C1',
        'LPSPI0', 'LPSPI1', 'LPUART0', 'LPUART1', 'LPUART2', 'LPUART3', 'eMIOS',
    })
    for instance in modules:
        if not project.project_settings.get('init_options',{}).get(instance,{}).get('generate',True):
            raise ValueError(instance+': exclusion of required initialization is unsupported')
        if project.missing(instance):raise ValueError(instance+': missing routed signals '+', '.join(project.missing(instance)))
    if unsupported:
        raise ValueError('No RTD implementation for enabled modules: ' + ', '.join(unsupported))
    fatfs = middleware.settings(project)
    fatfs_errors = middleware.validate(project)
    if fatfs_errors:
        raise ValueError('\n'.join(fatfs_errors))
    if fatfs['enabled'] and fatfs['interface']!='user_defined':raise ValueError('Unified RTD backend requires User-defined FatFs')
    plan = {
        'device': project.device, 'project': project.name, 'profile': None,
        'clock': clock, 'pins': pins, 'modules': modules, 'metadata_only': [],
        'can': _can(project, clock), 'spi': _spi(project), 'uart': _uart(project),
        'i2c': _i2c(project), 'adc': _adc(project), 'pwm': _pwm(project, clock),
        'fatfs': fatfs,
    }
    plan['separate_files'] = bool(project.project_settings.get('separate_files', False))
    plan['dma'] = _dma(project)
    plan['nvic'] = _nvic(project, plan)
    return plan


def projectplan_modules(project):
    from projectplan import active_modules
    return active_modules(project)
