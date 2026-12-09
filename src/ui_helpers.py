"""UI-independent helpers for the workspace."""
import re

SYSTEM_PAGES = ('DMA', 'GPIO', 'NVIC')
CATEGORY_ORDER = ('System Core', 'Analog', 'Timers', 'Connectivity', 'Security', 'Power and Thermal', 'Other peripherals', 'Middleware and Software Packs')

def resource_matches(label, peripheral):
    """Match the module field, not arbitrary mentions in the description.
    Shared DMA slots are retained with all their original labels.
    """
    if not peripheral or peripheral in ('DMA', 'NVIC'):
        return True
    name = re.sub(r'\s+', '', peripheral).upper()
    if re.fullmatch(r'CAN\d+', name):
        name = 'FLEX' + name
    for chunk in label.split(' / '):
        module = re.sub(r'\s+', '', chunk.split('·',1)[0]).upper()
        if module == name or re.fullmatch(re.escape(name)+r'_\d+', module):
            return True
    return False
