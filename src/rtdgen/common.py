"""Shared validation, import and SIUL2 pin configuration for the unified RTD generator."""
from pathlib import Path
import re

DEVICE = 'S32K344'
RTD_VERSION = '7.0.1'
PROFILE = 'Unified RTD firmware generator'
RESET_PADS = {'PTA4', 'PTA5', 'PTA10', 'PTC4', 'PTC5'}


def ensure_package(project):
    """Use the configured local RTD package, or discover one already on disk."""
    import firmwarepackages
    found = firmwarepackages.resolve_rtd(project.project_settings.get('rtd_path'))
    if found:
        project.project_settings['rtd_path'] = found
    return found


def clock_plan(project):
    """Validate the wizard clock plan instead of silently substituting FIRC.

    The generated Clock_Ip configuration is the NXP wizard-derived FIRC/48 MHz
    template.  A different GUI clock plan is therefore an explicit generation
    error; this avoids emitting firmware whose clock tree disagrees with the GUI.
    """
    import clockplan
    import clockgen
    clock = clockgen.validate(project.clock, project.device)
    evaluated = clockplan.evaluate(clock, project.device)
    return {'source': clock['source'], 'hz': round(evaluated['SYSTEM_MUX'] * 1_000_000),
            'core_hz': round(evaluated['CORE_CLK'] * 1_000_000),
            'aips_plat_hz': round(evaluated['AIPS_PLAT_CLK'] * 1_000_000),
            'aips_slow_hz': round(evaluated['AIPS_SLOW_CLK'] * 1_000_000),
            'flexcan_pe_hz': round(evaluated['FLEXCAN0_PE_CLK'] * 1_000_000)}


def pad_masks(project):
    import gpio_plan
    masks = gpio_plan.pad_masks(project.device)
    if not masks:
        raise ValueError('Missing official NXP pad mask database for ' + project.device)
    return masks


def _pull(pull):
    return {'None': 'PORT_INTERNAL_PULL_NOT_ENABLED',
            'Up': 'PORT_INTERNAL_PULL_UP_ENABLED',
            'Down': 'PORT_INTERNAL_PULL_DOWN_ENABLED'}[pull]


def _slew(value):
    return {'Not specified': 'PORT_SLEW_RATE_NOT_AVAILABLE',
            'Fastest': 'PORT_SLEW_RATE_FASTEST',
            'Slowest': 'PORT_SLEW_RATE_SLOWEST'}[value]


def pin_plan(project):
    """Derive every SIUL2 pad setting from the imported IOMUX and GUI options."""
    from config import group
    from gpio_plan import settings as gpio_settings

    masks = pad_masks(project)
    entries = []
    outputs = []
    inputs = []
    labels = {}
    for pad, route_name in sorted(project.assignments.items()):
        route = project.db.routes[route_name]
        family = group(route)
        if pad in RESET_PADS:
            raise ValueError(pad + ': reset/debug pad cannot be configured automatically')
        item = masks.get(pad)
        if not item:
            raise ValueError(pad + ': missing NXP pad mask')
        index = item['index']
        registers = dict(route.registers)
        opts = project.pin_options.get(pad, {})
        pull = opts.get('Pull', 'None')
        if pull not in ('None', 'Up', 'Down'):
            raise ValueError(pad + ': invalid pull setting')
        if pull != 'None' and not item['mask'] & ((1 << 13) | (1 << 11)):
            raise ValueError(pad + ': pull resistor is unavailable on this pad')
        slew = opts.get('Slew rate', 'Not specified')
        if slew not in ('Not specified', 'Fastest', 'Slowest'):
            raise ValueError(pad + ': invalid slew setting')
        if slew != 'Not specified' and not item['mask'] & (1 << 14):
            raise ValueError(pad + ': slew rate control is unavailable on this pad')
        signal = route.logical_signal
        analog = family.startswith('ADC')
        gpio = family == 'GPIO'
        if analog:
            mux = 0
            input_buffer = 'PORT_INPUT_BUFFER_DISABLED'
            output_buffer = 'PORT_OUTPUT_BUFFER_DISABLED'
            input_signal = None
            imcr = None
            direction = 'analog'
        elif gpio:
            config = gpio_settings(project, pad)
            output = config['output']
            mux = 0
            input_buffer = 'PORT_INPUT_BUFFER_ENABLED' if not output else 'PORT_INPUT_BUFFER_DISABLED'
            output_buffer = 'PORT_OUTPUT_BUFFER_ENABLED' if output else 'PORT_OUTPUT_BUFFER_DISABLED'
            input_signal = None
            imcr = None
            direction = 'output' if output else 'input'
            level = config['level'] if output else None
            if output:
                outputs.append({'pad': pad, 'index': index, 'level': level})
            else:
                inputs.append({'pad': pad, 'index': index})
        else:
            if opts.get('Direction', 'Alternate') != 'Alternate':
                raise ValueError(pad + ': alternate function requires Direction=Alternate')
            input_match = [(key, value) for key, value in registers.items()
                           if re.fullmatch(r'SIUL2?_IMCR\d+', key)]
            output_keys = {'SIUL_MSCR' + str(index), 'SIUL2_MSCR' + str(index)}
            output_match = [(key, value) for key, value in registers.items() if key in output_keys]
            # Bidirectional I2CSDA is represented by both an output mux and an input mux.
            is_input = bool(input_match) or signal.endswith(('_RX', '_SIN', '_SDA', '_CTS'))
            is_output = bool(output_match) or signal.endswith(('_TX', '_SOUT', '_SCK', '_SCL', '_RTS')) or family == 'eMIOS'
            if not is_input and not is_output:
                raise ValueError(pad + ': imported route has no SIUL2 input/output mux')
            if is_input:
                if len(input_match) != 1:
                    raise ValueError(pad + ': ambiguous input mux for ' + signal)
                register, value = input_match[0]
                input_signal = int(re.fullmatch(r'SIUL2?_IMCR(\d+)', register).group(1))
                if not 512 <= input_signal < 1024 or not 0 <= value <= 15:
                    raise ValueError(pad + ': invalid input mux')
                input_mux = value
                imcr = input_signal
            else:
                input_signal = None
                input_mux = None
                imcr = None
            if is_output:
                if len(output_match) != 1:
                    raise ValueError(pad + ': ambiguous output mux for ' + signal)
                mux = output_match[0][1]
                if not 0 <= mux <= 15:
                    raise ValueError(pad + ': invalid output mux')
                output_buffer = 'PORT_OUTPUT_BUFFER_ENABLED'
            else:
                mux = 0
                output_buffer = 'PORT_OUTPUT_BUFFER_DISABLED'
            input_buffer = 'PORT_INPUT_BUFFER_ENABLED' if is_input else 'PORT_INPUT_BUFFER_DISABLED'
            direction = 'alternate'
        input_values = ['PORT_INPUT_MUX_NO_INIT'] * 16
        registers_out = ['0U'] * 16
        if input_signal is not None:
            input_values[0] = 'PORT_INPUT_MUX_ALT' + str(input_mux)
            registers_out[0] = str(input_signal) + 'U'
        mux_value = ('PORT_MUX_AS_GPIO' if analog or gpio or (direction == 'alternate' and not output_buffer.endswith('ENABLED'))
                     else 'PORT_MUX_ALT' + str(mux))
        owner = family
        if family == 'eMIOS':
            match = re.match(r'eMIOS_(\d+)_', signal)
            owner = 'eMIOS' + match.group(1) if match else family
        entries.append({
            'pad': pad, 'index': index, 'signal': signal, 'family': family, 'owner': owner,
            'direction': direction, 'mux': mux_value, 'pull': _pull(pull),
            'slew': _slew(slew), 'input_buffer': input_buffer,
            'output_buffer': output_buffer, 'input_mux': input_values,
            'input_reg': registers_out,
        })
        if project.labels.get(pad):
            labels[project.labels[pad]] = index
    return {'entries': entries, 'outputs': outputs, 'inputs': inputs, 'labels': labels}


def owners(plan):
    """Pin-configuration owners in emission order: GPIO first, then peripherals."""
    found = sorted({pin.get('owner', pin['family']) for pin in plan['entries']})
    return (['GPIO'] if 'GPIO' in found else []) + [name for name in found if name != 'GPIO']


def port_config(plan):
    """Emit the NXP Siul2_Port_Ip configuration, one pin array per owner.

    GPIO pads are configured in MX_GPIO_Init() and each peripheral's pads in its
    S32_<PPP>_MspInit(): GPIO pads in
    ``Siul2_Port_Ip_aPinConfig_GPIO`` and, for example, CAN0 pads in
    ``Siul2_Port_Ip_aPinConfig_CAN0`` used by ``S32_CAN_MspInit()``.
    """
    arrays = {}
    for pin in plan['entries']:
        inputs = ', '.join(pin['input_mux'])
        registers = ', '.join(pin['input_reg'])
        arrays.setdefault(pin.get('owner', pin['family']), []).append(
            '  /* ' + pin['pad'] + ' ' + pin['signal'] + ' */\n'
            '  { .base = IP_SIUL2, .pinPortIdx = ' + str(pin['index']) + 'U, .pullConfig = '
            + pin['pull'] + ',\n'
            '    .mux = ' + pin['mux'] + ', .safeMode = PORT_SAFE_MODE_DISABLED,\n'
            '    .slewRateCtrlSel = ' + pin['slew'] + ',\n'
            '    .driveStrength = PORT_DRIVE_STRENTGTH_NOT_AVAILABLE,\n'
            '    .inputFilter = PORT_INPUT_FILTER_NOT_AVAILABLE,\n'
            '    .pullKeep = PORT_PULL_KEEP_DISABLED, .invert = PORT_INVERT_DISABLED,\n'
            '    .outputBuffer = ' + pin['output_buffer'] + ', .inputBuffer = ' + pin['input_buffer'] + ',\n'
            '    .adcInterleaves = { MUX_MODE_NOT_AVAILABLE, MUX_MODE_NOT_AVAILABLE },\n'
            '    .inputMux = { ' + inputs + ' }, .inputMuxReg = { ' + registers + ' },\n'
            '    .initValue = PORT_PIN_LEVEL_NOTCHANGED_U8 }')
    order = owners(plan)
    source = ('/* NXP RTD SIUL2 Port configuration generated from the imported IOMUX.\n'
              ' * One array per owner: GPIO for MX_GPIO_Init(), peripherals for their\n'
              ' * S32_<PPP>_MspInit() in s32k344_hal_msp.c. */\n'
              '#include "Siul2_Port_Ip_Cfg.h"\n#include "Siul2_Port_Ip.h"\n'
              '#define PORT_START_SEC_CONFIG_DATA_UNSPECIFIED\n#include "Port_MemMap.h"\n'
              + ''.join('const Siul2_Port_Ip_PinSettingsConfig Siul2_Port_Ip_aPinConfig_%s'
                        '[SIUL2_PORT_IP_PINS_%s] = {\n%s\n};\n'
                        % (owner, owner.upper(), ',\n'.join(arrays[owner])) for owner in order)
              + '#define PORT_STOP_SEC_CONFIG_DATA_UNSPECIFIED\n#include "Port_MemMap.h"\n')
    declarations = ''.join('#define SIUL2_PORT_IP_PINS_%s (%dU)\n'
                           'extern const Siul2_Port_Ip_PinSettingsConfig '
                           'Siul2_Port_Ip_aPinConfig_%s[SIUL2_PORT_IP_PINS_%s];\n'
                           % (owner.upper(), len(arrays[owner]), owner, owner.upper())
                           for owner in order)
    header = ('/* NXP RTD SIUL2 Port configuration generated from the imported IOMUX. */\n'
              '#ifndef SIUL2_PORT_IP_CFG_H\n#define SIUL2_PORT_IP_CFG_H\n'
              '#include "S32K344_SIUL2.h"\n#include "Siul2_Port_Ip_Types.h"\n'
              '#define SIUL2_PORT_IP_VENDOR_ID_CFG_H 43\n'
              '#define SIUL2_PORT_IP_AR_RELEASE_MAJOR_VERSION_CFG_H 4\n'
              '#define SIUL2_PORT_IP_AR_RELEASE_MINOR_VERSION_CFG_H 9\n'
              '#define SIUL2_PORT_IP_AR_RELEASE_REVISION_VERSION_CFG_H 0\n'
              '#define SIUL2_PORT_IP_SW_MAJOR_VERSION_CFG_H 7\n'
              '#define SIUL2_PORT_IP_SW_MINOR_VERSION_CFG_H 0\n'
              '#define SIUL2_PORT_IP_SW_PATCH_VERSION_CFG_H 1\n'
              '#define SIUL2_MSCR_SSS_MASK (0xFU)\n#define SIUL2_MSCR_SSS_SHIFT (0U)\n'
              '#define SIUL2_MSCR_SSS_WIDTH (4U)\n'
              '#define SIUL2_MSCR_SSS(x) (((uint32)(((uint32)(x)) << SIUL2_MSCR_SSS_SHIFT)) & SIUL2_MSCR_SSS_MASK)\n'
              '#define SIUL2_MSCR_SRE_MASK (0x4000U)\n#define SIUL2_MSCR_SRE_SHIFT (14U)\n'
              '#define SIUL2_MSCR_SRE_WIDTH (1U)\n'
              '#define SIUL2_MSCR_SRE(x) (((uint32)(((uint32)(x)) << SIUL2_MSCR_SRE_SHIFT)) & SIUL2_MSCR_SRE_MASK)\n'
              + declarations + '#endif\n')
    port_halves = '\n'.join(
        '#define PT%s_L_HALF ((Siul2_Dio_Ip_GpioType *)(&(IP_SIUL2->PGPDO%d)))\n'
        '#define PT%s_H_HALF ((Siul2_Dio_Ip_GpioType *)(&(IP_SIUL2->PGPDO%d)))'
        % (port, 2 * index, port, 2 * index + 1)
        for index, port in enumerate('ABCDEFG'))
    dio_header = ('/* NXP RTD SIUL2 DIO configuration generated for the routed pads. */\n'
                  '#ifndef SIUL2_DIO_IP_CFG_H\n#define SIUL2_DIO_IP_CFG_H\n'
                  '#include "Std_Types.h"\n#include "S32K344_SIUL2.h"\n'
                  '#define SIUL2_DIO_IP_VENDOR_ID_CFG_H 43\n'
                  '#define SIUL2_DIO_IP_AR_RELEASE_MAJOR_VERSION_CFG_H 4\n'
                  '#define SIUL2_DIO_IP_AR_RELEASE_MINOR_VERSION_CFG_H 9\n'
                  '#define SIUL2_DIO_IP_AR_RELEASE_REVISION_VERSION_CFG_H 0\n'
                  '#define SIUL2_DIO_IP_SW_MAJOR_VERSION_CFG_H 7\n'
                  '#define SIUL2_DIO_IP_SW_MINOR_VERSION_CFG_H 0\n'
                  '#define SIUL2_DIO_IP_SW_PATCH_VERSION_CFG_H 1\n'
                  '#define SIUL2_DIO_IP_SIUL2_BASE_ADDRS IP_SIUL2_BASE_ADDRS\n'
                  '#define DIO_VIRTWRAPPER_SUPPORT STD_OFF\n'
                  '#define SIUL2_DIO_IP_DEV_ERROR_DETECT STD_OFF\n'
                  '#define DIO_NUM_SIUL2_INSTANCES_U8 1U\n'
                  '#define DIO_NUM_PORTS_U16 10U\n'
                  + port_halves + '\n#endif\n')
    return {'Siul2_Port_Ip_Cfg.c': source, 'Siul2_Port_Ip_Cfg.h': header,
            'Siul2_Dio_Ip_Cfg.h': dio_header}
