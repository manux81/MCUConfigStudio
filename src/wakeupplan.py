"""External WKPU source configuration, using the imported device/package IOMUX."""
import re
from model import pin_key
DEFAULTS={'Edge':'Rising','Filter':False,'Interrupt':False}

def channels(p):
    result={};bonded=set(p.package_map.values())
    for route in p.db.routes.values():
        match=re.fullmatch(r'WKPU\[(\d+)\]',route.signal)
        if match and route.pin in bonded:result.setdefault(int(match[1]),[]).append(route)
    return {k:sorted(v,key=lambda r:pin_key(r.pin)) for k,v in sorted(result.items())}

def selected(p,channel):
    return next((r for r in channels(p).get(channel,[]) if p.assignments.get(r.pin)==r.name),None)

def settings(p,channel):return DEFAULTS|p.params.get('WKPU',{}).get('Channels',{}).get(str(channel),{})

def enable(p,channel,on):
    options=channels(p).get(channel)
    if not options:raise ValueError('WKPU channel is unavailable in this package')
    current=selected(p,channel)
    if on:
        if current:return
        candidates=[r for r in options if r.pin not in p.assignments and r.pin not in p.locked and not p.labels.get(r.pin) and not p.pin_options.get(r.pin)]
        if not candidates:raise ValueError('No free, unmodified pin for WKPU['+str(channel)+']; release a pin explicitly in Pinout')
        p.assign(candidates[0].pin,candidates[0].name)
        p.modes['WKPU']='Wakeup sources'
    elif current:
        p.assign(current.pin,None)
        if not any(selected(p,c) for c in channels(p)):p.modes['WKPU']='Disabled'

def change(p,channel,key,value):
    if key not in DEFAULTS:raise ValueError('Unknown WKPU parameter')
    if key=='Edge' and value not in ('Rising','Falling','Both'):raise ValueError('Invalid wakeup edge')
    if key!='Edge' and type(value) is not bool:raise ValueError('Invalid wakeup switch')
    if not selected(p,channel):raise ValueError('Select the wake-up source first')
    p.params.setdefault('WKPU',{}).setdefault('Channels',{}).setdefault(str(channel),{})[key]=value
