"""Shared GPIO presentation and editing rules; no hardware access."""
import paths
from functools import lru_cache
from pathlib import Path
import json
from config import group, family
from model import pin_key

SINGLE = 'Single Mapped Signals'
ALL = 'All Signals'
GROUPS = ('Group By Peripherals', 'Group By Instance', 'Group By Port', 'All Signals')

@lru_cache(maxsize=2)
def pad_masks(device):
    path = paths.DATABASE / (device + '-padmask.json')
    return json.loads(path.read_text()) if path.exists() else {}

def bucket(p, route, grouping):
    per = group(route)
    if grouping == GROUPS[3]: return ALL
    if grouping == GROUPS[2]: return route.pin[:3]
    if per == 'GPIO': return 'GPIO'
    if p.modes.get(per, 'Disabled') == 'Disabled': return SINGLE
    return family(per) if grouping == GROUPS[0] else per

def rows(p, per=None, grouping=GROUPS[0]):
    result = []
    for pad, name in sorted(p.assignments.items(), key=lambda x: pin_key(x[0])):
        route = p.db.routes.get(name)
        if route and (per in (None, 'GPIO') or group(route) == per):
            result.append((pad, route, bucket(p, route, grouping)))
    return result

def is_modified(p, pad):
    return bool(p.pin_options.get(pad) or p.labels.get(pad) or pad in p.locked)

def settings(p, pad):
    route = p.db.routes[p.assignments[pad]]
    per = group(route)
    gpio = per == 'GPIO'
    analog = family(per) == 'ADC'
    opts = p.pin_options.get(pad, {})
    direction = opts.get('Direction', 'Input') if gpio else ('Analog' if analog else 'Alternate')
    if gpio and direction not in ('Input', 'Output'): direction = 'Input'
    mask = pad_masks(p.device).get(pad, {}).get('mask', 0)
    # SRC is bit 14 (RM rev11 p.427). Do not claim fixed speed tiers.
    output = direction == 'Output' or (direction == 'Alternate' and (route.signal.endswith('_O') or route.logical_signal.endswith(('_TX', '_SOUT')) or any(k.startswith('SIUL_MSCR') and v for k,v in route.registers)))
    slew = bool(output and mask & (1 << 14))
    pull = bool(not analog and mask & (1 << 13) and mask & (1 << 11))
    return {'direction':direction, 'gpio':gpio, 'output':gpio and direction=='Output', 'pull_supported':pull, 'slew_supported':slew,
            'input_only':not bool(mask & (1 << 21)),
            'pull':opts.get('Pull','None') if pull else 'n/a', 'level':opts.get('Initial level','Low') if gpio and direction=='Output' else 'n/a',
            'slew':opts.get('Slew rate','Not specified') if slew else 'n/a', 'label':p.labels.get(pad,''), 'locked':pad in p.locked}

def change(p,pad,key,value):
    if pad not in p.assignments: raise ValueError('Select an assigned pin')
    if key == 'lock':
        (p.locked.add if value else p.locked.discard)(pad); return
    if pad in p.locked: raise ValueError('Pin is locked')
    s = settings(p,pad)
    if key == 'label':
        if value: p.labels[pad] = value
        else: p.labels.pop(pad,None)
        return
    allowed = {'Direction': (('Input',) if s['input_only'] else ('Input','Output')) if s['gpio'] else (),
               'Pull': ('None','Up','Down') if s['pull_supported'] else (),
               'Initial level': ('Low','High') if s['output'] else (),
               'Slew rate': ('Not specified','Fastest','Slowest') if s['slew_supported'] else ()}
    if value not in allowed.get(key,()): raise ValueError('Setting unavailable for this pin and function')
    defaults = {'Direction':'Input','Pull':'None','Initial level':'Low','Slew rate':'Not specified'}
    opts = p.pin_options.setdefault(pad,{})
    if value == defaults[key]: opts.pop(key,None)
    else: opts[key] = value
    if key == 'Direction' and value == 'Input':
        opts.pop('Initial level',None);opts.pop('Slew rate',None)
    if not opts: p.pin_options.pop(pad,None)
