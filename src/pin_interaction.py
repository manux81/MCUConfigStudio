"""Pin context actions. Pure model helpers, independent of Qt."""
from copy import deepcopy
from config import group
import gpio_plan

PAD = 'pad'
SIGNAL = 'signal'

def menu_kind(role, assigned):
    return SIGNAL if role == SIGNAL and assigned else PAD

def route_choices(project, pad):
    """(title, route name, GPIO direction) for the physical pin menu."""
    choices = []
    for route in project.db.by_pin.get(pad, []):
        if group(route)=='GPIO':
            choices.append(('GPIO_Input',route.name,'Input'))
            if gpio_plan.pad_masks(project.device).get(pad,{}).get('mask',0)&(1<<21):choices.append(('GPIO_Output',route.name,'Output'))
        else:
            choices.append((route.signal, route.name, None))
    return sorted(choices, key=lambda c: (c[2] is None, c[0], c[1]))

def assign_choice(project, pad, route_name, direction=None):
    """Apply a route and optional direction atomically, rejecting mux conflicts."""
    old = project.assignments.copy()
    options = deepcopy(project.pin_options)
    try:
        project.assign(pad, route_name)
        if direction is not None:
            gpio_plan.change(project, pad, 'Direction', direction)
        if project.issues():
            raise ValueError('Duplicate signal or input-mux conflict')
    except Exception:
        project.assignments = old
        project.pin_options = options
        raise

def set_pinned(project, pad, pinned):
    """Pin/unpin placement without removing the assigned function."""
    if pad not in project.assignments:
        raise ValueError('No signal assigned to this pin')
    gpio_plan.change(project, pad, 'lock', pinned)
