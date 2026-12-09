"""Project Manager metadata only. No SDK is copied, no commands executed."""
import json
from pathlib import Path

DEFAULT_PROFILE = 'Unified RTD firmware generator'  # rtdgen.PROFILE
DEFAULTS = dict(generation_profile=DEFAULT_PROFILE, _backend_migrated=True, location='', toolchain='CMake / ARM GCC', toolchain_path='', rtd_path='', rtd_version='', heap='0x200', stack='0x400', structure='Separate application / generated', generate_main=True, library_policy='Reference local RTD', separate_files=False, backup=True, keep_user_code=True, init_order=[], init_options={})

def defaults():
    return {**DEFAULTS, 'init_order':[], 'init_options':{}}

def active_modules(p):
    from config import group
    modules={per for per,mode in p.modes.items() if mode!='Disabled'}
    modules.update(group(p.db.routes[n]) for n in p.assignments.values())
    return modules

def system_modules(p):
    modules=active_modules(p)|{'Clocking','Cortex-M7'}
    if p.assignments: modules.add('GPIO')
    if p.dma: modules.add('DMA')
    if p.irq: modules.add('NVIC')
    return modules

def init_order(p):
    active=active_modules(p)-{'GPIO','DMA','NVIC','Clocking','Cortex-M7'}
    prefix=['Clocking','GPIO']+(['DMA'] if p.dma else [])+(['NVIC'] if p.irq else [])
    old=p.project_settings.get('init_order',[])
    ordered=list(dict.fromkeys(x for x in old if x in active))
    return prefix+ordered+sorted(active-set(ordered))

def move(p,name,delta):
    order=init_order(p); fixed={'Clocking','GPIO','DMA','NVIC'}
    if name not in order or name in fixed:return False
    i=order.index(name); j=i+delta
    if j<0 or j>=len(order) or order[j] in fixed:return False
    order[i],order[j]=order[j],order[i];p.project_settings['init_order']=order;return True

def export_plan(p,directory):
    dest=Path(directory)/'initialization_plan.json'
    import middleware
    data={'middleware':middleware.manifest(p),'notice':'Planning only. No RTD initialization, linker or startup code generated. Initialization order requires hardware validation.', 'device':p.device,'project':p.name,'settings':p.project_settings,'initialization_order':[{'module':m,'generate':bool(p.project_settings['init_options'].get(m,{}).get('generate',True))} for m in init_order(p)]}
    dest.write_text(json.dumps(data,indent=2)+'\n');return dest
