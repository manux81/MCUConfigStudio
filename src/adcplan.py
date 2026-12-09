"""ADC SAR acquisition planning. Not a validated RTD configuration generator."""
from copy import deepcopy
import re

DEFAULT = {'resolution':12,'conversion':'Normal single','trigger':'Software',
           'sampling':{'Precision':16,'Standard':16,'External':16},
           'calibrate':True,'dma':False,'dma_policy':'One buffer',
           'buffer_scans':1,'cache_policy':'Unspecified','interrupt':False,
           'interrupt_priority':None,'channels':[]}


def plan(project, peripheral):
    data = project.params.setdefault(peripheral, {})
    if 'ADC plan' not in data:
        data['ADC plan']=deepcopy(DEFAULT)
        try:
            resolution=int(data.get('Resolution (bits)',12))
            if resolution in (8,10,12,14): data['ADC plan']['resolution']=resolution
        except (TypeError,ValueError): pass
    d=data['ADC plan']
    for k,v in DEFAULT.items(): d.setdefault(k,deepcopy(v))
    return d


def routes(project, peripheral):
    from config import group
    return sorted([r for r in project.db.routes.values() if group(r)==peripheral and re.fullmatch(r"ADC\d+_[PS]\d+",r.logical_signal)],key=lambda r:(r.logical_signal,r.pin))


def sequence(project, peripheral):
    from config import group
    d=plan(project,peripheral)
    active={project.db.routes[n].logical_signal:n for n in project.assignments.values() if n in project.db.routes and group(project.db.routes[n])==peripheral and re.fullmatch(r"ADC\d+_[PS]\d+",project.db.routes[n].logical_signal)}
    d['channels']=[s for s in dict.fromkeys(d['channels']) if s in active]
    d['channels'].extend(s for s in sorted(active) if s not in d['channels'])
    return [(s,project.db.routes[active[s]]) for s in d['channels']]


def set_channel(project, peripheral, signal, route_name):
    from config import group
    old=project.assignments.copy()
    try:
        if route_name:
            r=project.db.routes[route_name]
            if group(r)!=peripheral or r.logical_signal!=signal: raise ValueError('Route does not match the selected ADC channel')
            if r.pin in project.assignments and project.assignments[r.pin]!=route_name: raise ValueError(f'{r.pin} is occupied; release it first')
        for pin,n in list(old.items()):
            r=project.db.routes[n]
            if group(r)==peripheral and r.logical_signal==signal and n!=route_name: project.assign(pin,None)
        if route_name:
            r=project.db.routes[route_name]
            if project.assignments.get(r.pin)!=route_name: project.assign(r.pin,route_name)
        if project.issues(): raise ValueError('Pin routing conflict')
    except Exception:
        project.assignments=old;raise
    if route_name: project.modes[peripheral]='Channel selection'
    sequence(project,peripheral)


def move(project, peripheral, signal, delta):
    sequence(project,peripheral); arr=plan(project,peripheral)['channels']; i=arr.index(signal); j=i+delta
    if 0<=j<len(arr): arr[i],arr[j]=arr[j],arr[i]


def warnings(project, peripheral):
    d=plan(project,peripheral); seq=sequence(project,peripheral); w=[]
    if not seq: w.append('No analog channels routed.')
    if d['conversion']=='BCTU list' and d['trigger']=='Software': w.append('Specify and verify a BCTU trigger route (e.g. PIT via TRGMUX).')
    if d['dma']:
        if d['conversion']!='BCTU list': w.append('Direct ADC DMA path needs device/RTD verification; reference example uses BCTU.')
        if d['cache_policy']=='Unspecified': w.append('Specify DMA buffer coherency policy before generating code.')
        w.append('eDMA request source, channel, transfer size and TCD require RTD validation.')
    if d['interrupt']: w.append('IRQ source and priority require device/RTD validation.')
    return w
