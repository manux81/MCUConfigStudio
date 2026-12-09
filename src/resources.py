"""Device-specific resource planning; no register programming."""
import paths
import json
from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=2)
def resources(device):
    path=paths.DATABASE/f'{device}-resources.json'
    if not path.is_file():
        # Generated locally from the user's NXP reference manual (database/README.md).
        return {'source':'missing: run tools/import_nxp.py','dma':{'0':{'0':'Disabled'},'1':{'0':'Disabled'}},'irq':{}}
    return json.loads(path.read_text())

def dma_choices(device, channel):
    if not isinstance(channel,int) or not 0<=channel<32: raise ValueError('Invalid eDMA channel')
    return resources(device)['dma'][str(channel//16)]

def set_dma(project,channel,slot,periodic=False):
    choices=dma_choices(project.device,channel)
    if str(slot) not in choices: raise ValueError('Slot unavailable on this DMAMUX')
    if periodic and (channel%16>3 or slot==0): raise ValueError('Periodic triggering requires enabled local channel 0–3')
    if slot==0: project.dma.pop(str(channel),None);return
    project.dma[str(channel)]={'slot':slot,'periodic':bool(periodic)}

def set_irq(project,irq,enabled,priority=0):
    if str(irq) not in resources(project.device)['irq']: raise ValueError('IRQ unavailable')
    # Logical priority only, not shifted register encoding.
    if not isinstance(priority,int) or not 0<=priority<=15: raise ValueError('Priority must be 0–15')
    if enabled:project.irq[str(irq)]={'priority':priority}
    else:project.irq.pop(str(irq),None)

def validate(project):
    problems=[]
    try:priority_layout(project)
    except ValueError as e:problems.append(str(e))
    for ch,d in project.dma.items():
        try:
            choices=dma_choices(project.device,int(ch))
            if str(d['slot']) not in choices or d['slot']==0:raise ValueError('unavailable slot')
            if d.get('periodic') and int(ch)%16>3:raise ValueError('periodic trigger unsupported')
        except (ValueError,KeyError,TypeError) as e:problems.append(f'DMA {ch}: {e}')
    for irq,d in project.irq.items():
        if irq not in resources(project.device)['irq'] or not isinstance(d.get('priority'),int) or not 0<=d['priority']<=15:problems.append(f'IRQ {irq}: invalid allocation')
    return problems

def priority_layout(project):
    """Four implemented NVIC priority bits (NXP startup FEATURE_NVIC_PRIO_BITS).
    PRIGROUP 3..7 provides 4/0, 3/1, 2/2, 1/3 or 0/4 preemption/subpriority bits.
    """
    group=project.project_settings.get('nvic_prigroup',3)
    if type(group) is not int or not 3<=group<=7:raise ValueError('NVIC priority group must be 3–7')
    return 7-group,group-3

def split_priority(project,priority):
    if type(priority) is not int or not 0<=priority<=15:raise ValueError('Logical NVIC priority must be 0–15')
    _,sub_bits=priority_layout(project)
    return priority>>sub_bits,priority&((1<<sub_bits)-1)

def encode_priority(project,preemption,subpriority):
    pre_bits,sub_bits=priority_layout(project)
    if type(preemption) is not int or type(subpriority) is not int or not 0<=preemption<(1<<pre_bits) or not 0<=subpriority<(1<<sub_bits):
        raise ValueError('Priority is outside the selected NVIC grouping')
    return (preemption<<sub_bits)|subpriority
