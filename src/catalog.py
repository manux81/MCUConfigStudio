"""MCU catalog for the Home page and MCU selector.

Everything listed is derived from the imported NXP device databases in
``database/`` (instance counts, package pads) or from limits already used by the
clock planner.  Nothing here is a marketing or ordering specification.
"""
import re
from functools import lru_cache

import clockplan
from nxpdb import available_devices, device_db

# Families shown as catalog columns / filters, in display order, with the
# pattern that identifies an instance in a routed pad signal name.
FAMILIES = {
    'CAN': r'^CAN(\d+)_', 'LPUART': r'^LPUART(\d+)_', 'LPSPI': r'^LPSPI(\d+)_',
    'LPI2C': r'^LPI2C(\d+)_', 'ADC': r'^ADC(\d+)_', 'eMIOS': r'^eMIOS_(\d+)_',
    'FlexIO': r'^FXIO_()', 'EMAC': r'^EMAC_()', 'GMAC': r'^GMAC(\d+)_',
}


@lru_cache(maxsize=None)
def device_info(device):
    db = device_db(device)
    instances = {name: set() for name in FAMILIES}
    for route in db.routes.values():
        for name, pattern in FAMILIES.items():
            match = re.match(pattern, route.signal)
            if match:
                instances[name].add(match.group(1))
    pads = {route.pin for route in db.routes.values()}
    return {
        'device': device,
        'family': 'S32K3',
        'core': 'Cortex-M7',
        'core_mhz': clockplan.LIMITS.get(device, {}).get('CORE_CLK'),
        'package': 'HDQFP172',
        'package_pins': len(db.physical),
        'gpio_pads': len(pads),
        'routes': len(db.routes),
        'counts': {name: len(values) for name, values in instances.items()},
        'source': db.source,
    }


def devices(query='', minimum=None):
    """Return catalog rows matching a free-text query and minimum instance counts.

    ``minimum`` maps a family (``'CAN'``) to the minimum number of instances.
    """
    query = (query or '').casefold().strip()
    minimum = {key: value for key, value in (minimum or {}).items() if value}
    rows = []
    for device in available_devices():
        info = device_info(device)
        text = ' '.join([info['device'], info['family'], info['package'], info['core'],
                         *(name for name, count in info['counts'].items() if count)]).casefold()
        if query and not all(word in text for word in query.split()):
            continue
        if any(info['counts'].get(name, 0) < count for name, count in minimum.items()):
            continue
        rows.append(info)
    return rows
