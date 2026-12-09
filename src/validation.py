"""Centralized configuration validation shared by the GUI, CLI and generators."""
from copy import deepcopy
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    message: str
    source: str = 'project'


def _issues(severity, code, messages, source):
    return [Issue(severity, code, str(message), source) for message in messages or ()]


def validate_project(p, check_vendor=False):
    """Return structured errors, warnings and informational messages.

    This function never mutates the project.  Generation is still the final
    authority: a profile may impose stricter limits than the generic checks.
    """
    import boardgen
    import clockplan
    import codegen
    import customgen
    import middleware
    import resources
    import rtdcan
    import rtdgen
    import serialplan
    import i2cplan

    result = []
    from nxpdb import DEVICES
    if p.device not in DEVICES:
        result.append(Issue('warning', 'IMPORTED_MCU',
                            'Imported MCU: IOMUX, pad masks and resource tables only. '
                            'Clock and peripheral planning models are not verified for this device.', 'device'))
    result += _issues('error', 'PIN_CONFLICT',
                      (f'{pad}: {message}' for pad, message in p.issues()), 'routing')
    result += _issues('error', 'RESOURCE_CONFLICT', resources.validate(p), 'resources')
    result += _issues('error', 'MIDDLEWARE', middleware.validate(p), 'middleware')
    for name, module in (('SERIAL_PARAMETERS', serialplan), ('I2C_PARAMETERS', i2cplan)):
        try:
            module.validate_saved(p)
        except ValueError as error:
            result += _issues('error', name, str(error).splitlines(), name.lower())

    clock = clockplan.DEFAULT | p.clock
    warnings = clockplan.warnings(clock, p.device)
    result += _issues('warning', 'CLOCK', warnings, 'clockplan')

    from projectplan import DEFAULT_PROFILE
    profile = p.project_settings.get('generation_profile', DEFAULT_PROFILE)
    skipped = []
    try:
        probe = deepcopy(p)
        if profile == rtdcan.PROFILE:
            _, skipped = rtdcan.validate(probe, check_vendor=check_vendor)
        elif profile == rtdgen.PROFILE:
            plan = rtdgen.validate_config(probe)
            skipped = plan['metadata_only']
            if check_vendor:
                location = rtdgen.common.ensure_package(probe)
                rtdgen.assets.collect(location)
        elif profile == customgen.PROFILE:
            customgen.validate(probe, check_vendor=check_vendor)
        elif profile == boardgen.PROFILE:
            boardgen.validate(probe, check_vendor=check_vendor)
        elif profile == boardgen.SCAFFOLD:
            _, skipped = codegen.collect(probe)
        else:
            raise ValueError('Unknown generation profile: ' + str(profile))
    except ValueError as error:
        result += _issues('error', 'GENERATION_PROFILE', str(error).splitlines(), profile)

    if skipped:
        result.append(Issue(
            'warning', 'GENERATION_COVERAGE',
            f'{len(skipped)} active modules are configuration-only, not generated C code: '
            + '; '.join(skipped), 'generation'))

    if not any(item.severity == 'error' for item in result):
        result.append(Issue('info', 'VALID', 'No blocking configuration errors detected.', 'validation'))
    return result


def as_dicts(issues: Iterable[Issue]):
    return [{'severity': item.severity, 'code': item.code,
             'message': item.message, 'source': item.source} for item in issues]
