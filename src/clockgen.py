"""RTD ``Clock_Ip`` configuration generated from the Studio clock plan.

Do not replace this module with hand-written RTD structures: the layout must stay NXP's wizard output.

The NXP wizard output for S32K344 (``wizard_data/S32K344/Clock_Ip_Cfg.c`` in the
user's local RTD package, read by :mod:`nxp_wizard`; it is NXP proprietary and
not part of this repository) is the structural template: every array, element order, count and field layout stays
exactly as NXP emitted it.  Only the *values* that the Studio clock model owns
are rewritten (oscillator enables and frequency, PLL RDIV/MFI and enable,
selector inputs, divider values, external clock frequencies, CMU references and
the configured-frequency table used by RTD for wait states).

Every rewrite must match exactly once; a template that does not have the
expected shape is an error, never a silent partial substitution.

Not hardware-verified: compile the result against the local RTD package and
compare with S32 Configuration Tools output before running PLL configurations
on a board.  Progressive clock frequency switching (PCFS) is not configured
(``pcfsCount`` stays 0, as in the NXP template).
"""
import re
import clockplan

TEMPLATE_FILES = ('Clock_Ip_Cfg.c', 'Clock_Ip_Cfg_Defines.h')
SUPPORTED = ('S32K344',)

# GUI clock names that differ from the RTD Clock_Ip names.
SOURCE_NAMES = {'EMAC_EXT_RX': 'EMAC_MII_RX_CLK', 'EMAC_EXT_TX': 'EMAC_MII_RMII_TX_CLK'}
# clockplan.muxes() index -> RTD selector/divider name (S32K344).
MUX_NAMES = {1: 'STMA_CLK', 2: 'STMB_CLK', 3: 'FLEXCANA_CLK', 4: 'FLEXCANB_CLK',
             5: 'CLKOUT_STANDBY_CLK', 6: 'CLKOUT_RUN_CLK', 7: 'EMAC_RX_CLK',
             8: 'EMAC_TX_CLK', 9: 'EMAC_TS_CLK', 10: 'QSPI_SFCK_CLK', 11: 'TRACE_CLK'}
SYSTEM_NAMES = {'core_div': 'CORE_CLK', 'platform_div': 'AIPS_PLAT_CLK',
                'slow_div': 'AIPS_SLOW_CLK', 'hse_div': 'HSE_CLK', 'dcm_div': 'DCM_CLK',
                'lbist_div': 'LBIST_CLK', 'qspi_mem_div': 'QSPI_MEM_CLK'}


def _hz(mhz):
    return int(round(mhz * 1_000_000))


def _block(text, array):
    """Return (start, end) of ``static const ... <array>[...] = { ... };``."""
    start = text.index(array + '[')
    end = text.index('\n};', start)
    return start, end


def _sub(text, array, pattern, value, what):
    try:
        start, end = _block(text, array)
    except ValueError:
        raise ValueError('Clock_Ip template: array %s not found' % array) from None
    body = text[start:end]
    new, count = re.subn(pattern, lambda m: m.group(1) + value, body)
    if count != 1:
        raise ValueError('Clock_Ip template: %s matched %d times in %s' % (what, count, array))
    return text[:start] + new + text[end:]


def _named(name, comment):
    # "{\n    NAME,   /* comment */\n    <value>" -> capture up to the value.
    return (r'(\{\s*\n\s*' + re.escape(name) + r',\s*/\*[^*]*' + re.escape(comment)
            + r'[^*]*\*/\s*\n\s*)[A-Za-z0-9_]+')


def _field(name, field):
    # Field of the struct that starts with NAME (fields are "<value>, /* field */").
    return (r'(\{\s*\n\s*' + re.escape(name) + r',[^{}]*?\n\s*)[A-Za-z0-9_]+(?=,\s*/\*\s*'
            + re.escape(field) + r')')


def selectors(clock, device='S32K344'):
    """Return ``{RTD selector: RTD source}`` for the plan."""
    c = clockplan.DEFAULT | clock
    result = {'SCS_CLK': 'PLL_PHI0_CLK' if c['source'] == 'PLL' else 'FIRC_CLK',
              'RTC_CLK': c['rtc_src']}
    for index, _, sources, _ in clockplan.muxes(device):
        if index in MUX_NAMES:
            source = c['mux%d_src' % index]
            if source not in sources:
                raise ValueError('MUX %d: %s is not a valid input' % (index, source))
            result[MUX_NAMES[index]] = SOURCE_NAMES.get(source, source)
    return result


def dividers(clock, device='S32K344'):
    """Return ``{RTD divider: value}`` for the plan (value is the divide ratio)."""
    c = clockplan.DEFAULT | clock
    result = {'PLL_POSTDIV_CLK': c['pll_odiv'], 'PLL_PHI0_CLK': c['pll_post'],
              'PLL_PHI1_CLK': c['pll_phi1_div']}
    result.update({name: c[key] for key, name in SYSTEM_NAMES.items()})
    for index, _, _, _ in clockplan.muxes(device):
        if index in MUX_NAMES:
            result[MUX_NAMES[index]] = c['mux%d_div' % index]
    return {name: int(value) for name, value in result.items()}


def validate(clock, device='S32K344'):
    """Return the merged plan or raise ValueError if it cannot be emitted."""
    if device not in SUPPORTED:
        raise ValueError('Clock_Ip generation is available for %s only' % ', '.join(SUPPORTED))
    c = clockplan.DEFAULT | clock
    problems = clockplan.warnings(c, device)
    for key in ('pll_pre', 'pll_mult', 'pll_odiv', 'pll_post', 'pll_phi1_div',
                *SYSTEM_NAMES, *('mux%d_div' % i for i in MUX_NAMES)):
        if float(c[key]) != int(c[key]):
            problems.append('%s must be an integer' % key)
    if problems:
        raise ValueError('Invalid clock plan: ' + '; '.join(problems))
    return c


def summary(clock, device='S32K344'):
    """Frequencies (Hz) the generated configuration declares to RTD."""
    c = validate(clock, device)
    r = clockplan.evaluate(c, device)
    return {name: _hz(r[name]) for name in ('FIRC_CLK', 'FXOSC_CLK', 'CORE_CLK',
                                            'AIPS_PLAT_CLK', 'AIPS_SLOW_CLK',
                                            'FLEXCAN0_PE_CLK', 'PLL_PHI0_CLK')}


def templates(location=None, device='S32K344'):
    """NXP wizard Clock_Ip templates from the local RTD package."""
    import firmwarepackages
    import nxp_wizard
    return nxp_wizard.texts(firmwarepackages.resolve_rtd(location), device, TEMPLATE_FILES)


def emit(clock, device='S32K344', template=None, location=None):
    """Return ``{'Clock_Ip_Cfg.c': text, 'Clock_Ip_Cfg_Defines.h': text}``.

    ``template`` maps the two NXP wizard file names to their text; when omitted
    they are read from the RTD package at ``location`` (or the discovered one).
    """
    c = validate(clock, device)
    template = template or templates(location, device)
    r = clockplan.evaluate(c, device)
    pll = clockplan.uses_pll(c, device)
    fxosc_on = clockplan.uses(c, 'FXOSC_CLK', device)
    sxosc_on = clockplan.uses(c, 'SXOSC_CLK', device)
    text = template['Clock_Ip_Cfg.c']
    defines = template['Clock_Ip_Cfg_Defines.h']

    xosc = 'Clock_Ip_XoscConfigurations_0'
    text = _sub(text, xosc, _field('FXOSC_CLK', 'frequency'), '%dU' % _hz(c['fxosc']), 'FXOSC frequency')
    text = _sub(text, xosc, _field('FXOSC_CLK', 'enable'), '1U' if fxosc_on else '0U', 'FXOSC enable')
    text = _sub(text, xosc, _field('SXOSC_CLK', 'enable'), '1U' if sxosc_on else '0U', 'SXOSC enable')

    plls = 'Clock_Ip_PllConfigurations_0'
    text = _sub(text, plls, _field('PLL_CLK', 'enable'), '1U' if pll else '0U', 'PLL enable')
    text = _sub(text, plls, _field('PLL_CLK', 'inputReference'), 'FXOSC_CLK', 'PLL reference')
    text = _sub(text, plls, _field('PLL_CLK', 'predivider'), '%dU' % int(c['pll_pre']), 'PLL RDIV')
    text = _sub(text, plls, _field('PLL_CLK', 'mulFactorDiv'), '%dU' % int(c['pll_mult']), 'PLL MFI')

    for name, source in selectors(c, device).items():
        text = _sub(text, 'Clock_Ip_SelectorConfigurations_0',
                    _named(name, 'selector'), source, name + ' selector')
    for name, value in dividers(c, device).items():
        text = _sub(text, 'Clock_Ip_DividerConfigurations_0',
                    _named(name, 'name'), '%dU' % value, name + ' divider')
    # External EMAC clocks are declared only when a selector consumes them.
    for gui, ext, rtd in (('eth_rx', 'EMAC_EXT_RX', 'EMAC_MII_RX_CLK'),
                          ('eth_tx', 'EMAC_EXT_TX', 'EMAC_MII_RMII_TX_CLK')):
        hz = _hz(c[gui]) if clockplan.uses(c, ext, device) else 0
        text = _sub(text, 'Clock_Ip_ExtClkConfigurations_0', _named(rtd, 'name'),
                    '%dU' % hz, rtd + ' frequency')

    cmu = 'Clock_Ip_CmuConfigurations_0'
    for name, hz in (('FXOSC_CLK', _hz(c['fxosc'])), ('CORE_CLK', _hz(r['CORE_CLK'])),
                     ('AIPS_PLAT_CLK', _hz(r['AIPS_PLAT_CLK']))):
        text = _sub(text, cmu, r'(\{\s*\n\s*' + re.escape(name) + r',[^{}]*?\),[^{}]*?\n\s*)\d+U(?=,)',
                    '%dU' % hz, name + ' CMU reference')

    freqs = 'Clock_Ip_ConfiguredFrequencyConfigurations_0'
    for name in ('FIRC_CLK', 'FXOSC_CLK', 'CORE_CLK', 'AIPS_PLAT_CLK', 'AIPS_SLOW_CLK'):
        hz = _hz(c['fxosc']) if name == 'FXOSC_CLK' else _hz(r[name])
        text = _sub(text, freqs, r'(\{\s*\n\s*' + re.escape(name) + r',\s*\n\s*)\d+U',
                    '%dU' % hz, name + ' configured frequency')

    defines, count = re.subn(r'(#define CLOCK_IP_DEFAULT_FXOSC_FREQUENCY\s+)\d+U',
                             lambda m: m.group(1) + '%dU' % _hz(c['fxosc']), defines)
    if count != 1:
        raise ValueError('Clock_Ip_Cfg_Defines.h: FXOSC default frequency not found')
    header = ('/* Generated by MCU Configuration Studio from the project clock plan:\n'
              ' * SYSCLK %s, CORE %d Hz, AIPS_PLAT %d Hz, AIPS_SLOW %d Hz, PLL %s.\n'
              ' * Structure: NXP RTD wizard output for S32K344.  Not hardware-verified. */\n'
              % ('PLL_PHI0' if c['source'] == 'PLL' else 'FIRC', _hz(r['CORE_CLK']),
                 _hz(r['AIPS_PLAT_CLK']), _hz(r['AIPS_SLOW_CLK']),
                 'enabled' if pll else 'disabled'))
    return {'Clock_Ip_Cfg.c': header + text, 'Clock_Ip_Cfg_Defines.h': defines}
