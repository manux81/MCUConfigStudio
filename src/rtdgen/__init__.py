"""Unified configuration-driven RTD firmware generator for S32K344.

The generator derives every peripheral setting from the saved Studio project,
copies the exact NXP RTD 7.0.1 sources selected by the plan from the user's local
package, and emits RTD configuration structures plus application sources.
"""
from . import assets, common, plan, vendor
from .plan import validate_config
from .vendor import vendor_assets, provenance

PROFILE = 'Unified RTD firmware generator'
DEVICE = 'S32K344'
RTD_VERSION = '7.0.1'


def generate(project, parent):
    from .build import generate as _generate
    return _generate(project, parent)
