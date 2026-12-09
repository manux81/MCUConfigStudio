"""Configuration planning model; never writes registers or initializes hardware."""
import json, csv, re, xml.etree.ElementTree as ET
from pathlib import Path
from model import Project, Database, Route, pin_key
from routing import solve
from projectplan import defaults as project_defaults
from devices import PIN_MAP, DEVICES, MAP_SOURCE, EXAMPLE_ROUTES

# Physical positions from NXP's FRDM_A_S32K344_MC_PMSM_FOC_2Sh.mex, pin_labels.
# Unknown positions are deliberately left unlabelled, not assumed to be NC.
MEX_URL='https://github.com/nxp-appcodehub/an-mc-pmsm-foc-2sh-s32k344/blob/main/FRDM_A_S32K344_MC_PMSM_FOC_2Sh.mex'
BASE_MAP={32:'PTA29',143:'PTA16',145:'PTA15',123:'PTA3',124:'PTA2',135:'PTA1',137:'PTA0',33:'PTA30',39:'PTA31',117:'PTB12',116:'PTB13',114:'PTB14',113:'PTB15',112:'PTB16',110:'PTB17',42:'PTB18',43:'PTB19',44:'PTB20',45:'PTB21',73:'PTB26',140:'PTC7',88:'PTC24',121:'PTD2',120:'PTD3',2:'PTA19',3:'PTA20',155:'PTA13',172:'PTA8',8:'PTD0'}
DEMO_ROUTES={'PTA0':'LCU0_OUT4','PTA1':'LCU0_OUT5','PTA2':'LCU0_OUT3','PTA3':'LCU0_OUT2','PTA15':'LPUART6_RX','PTA16':'LPUART6_TX','PTB14':'LPSPI1_SCK','PTB15':'LPSPI1_SIN','PTB16':'LPSPI1_SOUT','PTD2':'LCU0_OUT1','PTD3':'LCU0_OUT0','PTA13':'ADC1_P1','PTA8':'ADC0_P2','PTD0':'ADC0_P1'}

def offline_db():
    d=Database.sample(); rs=dict(d.routes)
    for p,s in DEMO_ROUTES.items():
        r=Route(p+'_'+s); rs[r.name]=r
    for item in EXAMPLE_ROUTES:
        p,s=item.split(':'); r=Route(p+'_'+s); rs[r.name]=r
    for p in PIN_MAP.values():
        if not re.fullmatch(r'PT[A-Z]\d+',p): continue
        n=(ord(p[2])-ord('A'))*32+int(p[3:]); r=Route(p+'_GPIO'+str(n)); rs[r.name]=r
    return Database([r for r in rs.values() if r.pin in PIN_MAP.values()],'Limited offline planning routes: NXP example MEX, reference design table and previous subset; no register data',False)

def family(p):
    if p.startswith('FLEXCAN'): return 'CAN'
    if p.startswith('SARADC'): return 'ADC'
    return re.sub(r'\d+$','',p)

def group(r):
    if re.fullmatch(r'WKPU\[\d+\]',r.signal):return 'WKPU'
    if r.signal.startswith('GPIO') or re.fullmatch(r'GPI\[\d+\]',r.signal): return 'GPIO'
    return r.peripheral

def category(p):
    f=family(p)
    if f in ['CAN','LPUART','LPSPI','LPI2C','EMAC','FLEXIO','I2C','UART','SPI']: return 'Connectivity'
    if f in ['ADC','CMP','ACMP','SAR_ADC','BCTU']: return 'Analog'
    if f in ['EMIOS','LCU','PIT','STM','PWM']: return 'Timers'
    if f in ['GPIO','SIUL','SIUL2','EIRQ','WKPU','JTAG','FXOSC','SXOSC']: return 'System Core'
    return 'Other peripherals'

MODES={'CAN':{'Disabled':(), 'CAN / CAN FD':('RX','TX')},'LPUART':{'Disabled':(), 'Asynchronous':('RX','TX'),'Hardware flow control':('RX','TX','CTS','RTS')},'LPSPI':{'Disabled':(), 'Full-duplex master':('SCK','SIN','SOUT'),'Full-duplex slave':('SCK','SIN','SOUT','PCS0')},'LPI2C':{'Disabled':(), 'I2C master':('SCL','SDA'),'I2C slave':('SCL','SDA')},'ADC':{'Disabled':(), 'Channel selection':()},'GPIO':{'Disabled':(), 'GPIO configuration':()}}
PARAMS={'CAN':{'Nominal bitrate (bit/s)':250000,'CAN FD':False,'Data bitrate (bit/s)':2000000},'LPUART':{'Baud rate':115200,'Data bits':'8','Parity':'None','Stop bits':'1'},'LPSPI':{'Frequency (Hz)':1000000,'CPOL':'0','CPHA':'0','Frame bits':8},'LPI2C':{'Bus speed (Hz)':100000,'Address bits':'7'},'ADC':{'Resolution (bits)':'12','Sample time (cycles)':16},'GPIO':{'Direction':'Input','Pull':'None','Initial level':'Low'}}
CHOICES={'Data bits':['7','8','9'],'Parity':['None','Even','Odd'],'Stop bits':['1','2'],'CPOL':['0','1'],'CPHA':['0','1'],'Address bits':['7','10'],'Resolution (bits)':['8','10','12'],'Direction':['Input','Output'],'Pull':['None','Up','Down'],'Initial level':['Low','High']}
from clockplan import DEFAULT as DEFAULT_CLOCK, evaluate as clocks

class Config(Project):
    def __init__(self,db):
        super().__init__(db); self.modes={}; self.params={}; self.pin_options={}; self.clock=DEFAULT_CLOCK.copy(); self.package_map=getattr(db,'physical',PIN_MAP).copy(); self.device=getattr(db,'device',DEVICES[0]); self.name='Untitled'; self.notes=''; self.keep_current=True; self.routing_message=''; self.dma={}; self.irq={}; self.project_settings=project_defaults()
        import usersettings; self.project_settings['rtd_path']=usersettings.rtd_path()
    def instances(self): return sorted({group(r) for r in self.db.routes.values()})
    def candidates(self,p,s): return sorted([r for r in self.db.routes.values() if group(r)==p and r.logical_signal.split('_',1)[-1]==s],key=lambda r:(0 if (p,s,r.pin) in {('CAN0','RX','PTA6'),('CAN0','TX','PTA7')} else 1,0 if r.pin in self.package_map.values() else 1, 0 if (s in ['TX','SOUT','SCK','PCS0'] and not r.signal.endswith('_I')) or (s in ['RX','SIN'] and not r.signal.endswith('_O')) else 1,pin_key(r.pin),r.name))
    def required_signals(self,per):
        mode=self.modes.get(per,'Disabled');signals=list(MODES.get(family(per),{}).get(mode,()))
        if mode!='Disabled' and family(per)=='LPSPI' and self.params.get(per,{}).get('Chip select')=='Hardware PCS':
            pcs='PCS'+str(self.params.get(per,{}).get('PCS',0))
            if pcs not in signals:signals.append(pcs)
        if mode!='Disabled' and family(per)=='LPUART':
            direction=self.params.get(per,{}).get('Data direction','Receive and transmit')
            if direction=='Receive only':signals=[s for s in signals if s not in ('TX','RTS')]
            elif direction=='Transmit only':signals=[s for s in signals if s not in ('RX','CTS')]
        return signals
    def route_requirements(self, peripherals):
        return {(p,s): self.candidates(p,s) for p in peripherals for s in self.required_signals(p)}
    def optimize_routes(self, keep_current=None):
        keep=self.keep_current if keep_current is None else keep_current
        result=solve(self,self.route_requirements(self.modes),keep)
        self.routing_message=result.reason
        if result.ok:self.assignments=result.assignments
        return result
    def auto_route(self,p):
        result=solve(self,self.route_requirements([p]),True)
        if not result.ok and not self.keep_current:
            result=solve(self,self.route_requirements(self.modes),False)
        self.routing_message=result.reason
        if result.ok:self.assignments=result.assignments
        return self.missing(p)
    def set_mode(self,p,mode):
        self.modes[p]=mode
        self.params.setdefault(p,PARAMS.get(family(p),{}).copy())
        if mode=='Disabled':
            for pin,name in list(self.assignments.items()):
                if pin not in self.locked and group(self.db.routes[name])==p: self.assignments.pop(pin)
            return []
        return self.auto_route(p)
    def missing(self,p):
        return [s for s in self.required_signals(p) if not any(n in {r.name for r in self.candidates(p,s)} for n in self.assignments.values())]
    def save(self,path):
        super().save(path); path=Path(path); data=json.loads(path.read_text()); data.update({'studio':5,'project_settings':{k:v for k,v in self.project_settings.items() if k!='rtd_path'},'dma':self.dma,'irq':self.irq,'device':self.device,'modes':self.modes,'parameters':self.params,'pin_options':self.pin_options,'clock':self.clock,'package_map':self.package_map,'name':self.name,'notes':self.notes,'keep_current':self.keep_current}); path.write_text(json.dumps(data,indent=2)+'\n')
    def load(self,path):
        super().load(path); d=json.loads(Path(path).read_text()); self.device=d.get('device',d.get('target','S32K344-HDQFP172').split('-')[0]);
        from nxpdb import available_devices
        if self.device not in (*DEVICES, *available_devices()): raise ValueError('Unsupported device')
        self.modes=d.get('modes',{}); self.params=d.get('parameters',{}); self.pin_options=d.get('pin_options',{}); self.clock=DEFAULT_CLOCK|d.get('clock',{});
        for k,v in DEFAULT_CLOCK.items():
            if isinstance(v,(int,float)) and (not isinstance(self.clock[k],(int,float)) or self.clock[k]<=0):raise ValueError('Invalid clock parameter '+k)
        from clockplan import warnings
        clock_issues=warnings(self.clock,self.device)
        if any('invalid' in x.lower() or 'divider out of range' in x.lower() or 'divider outside' in x.lower() for x in clock_issues):raise ValueError('; '.join(clock_issues))
        self.package_map=getattr(self.db,'physical',PIN_MAP).copy();
        if hasattr(self.db,'physical'):
            if self.device!=self.db.device:raise ValueError('Wrong device database')
        else:self.merge_map({int(k):v for k,v in d.get('package_map',{}).items()});
        self.name=d.get('name','Untitled'); self.notes=d.get('notes',''); self.keep_current=bool(d.get('keep_current',True)); self.routing_message=''; self.dma=d.get('dma',{}); self.irq=d.get('irq',{}); saved_settings=d.get('project_settings',{}); self.project_settings=project_defaults() | saved_settings
        import boardgen, rtdcan
        if self.project_settings.get('generation_profile') in rtdcan.LEGACY_PROFILES:
            self.project_settings['generation_profile'] = rtdcan.PROFILE
        if (self.project_settings.get('generation_profile') == boardgen.SCAFFOLD
                and not saved_settings.get('_backend_migrated')):
            self.project_settings['generation_profile'] = rtdcan.PROFILE
            self.project_settings['_backend_migrated'] = True
        # The RTD folder belongs to this computer, not to the project: a path
        # left in an older project file is adopted once if it exists here.
        import usersettings
        saved_rtd = str(saved_settings.get('rtd_path') or '').strip()
        if saved_rtd and not usersettings.rtd_path() and Path(saved_rtd).expanduser().exists():
            usersettings.set_rtd_path(saved_rtd)
        self.project_settings['rtd_path'] = usersettings.rtd_path()
        from i2cplan import validate_saved as validate_i2c
        validate_i2c(self)
        from serialplan import validate_saved
        validate_saved(self)
        from middleware import validate_schema
        validate_schema(self.project_settings.get('fatfs',{}))
        from resources import validate
        issues=validate(self)
        if issues:raise ValueError('; '.join(issues))
    def merge_map(self,m):
        if any(not 1<=n<=172 or not p for n,p in m.items()): raise ValueError('Invalid physical pin number or name')
        result=self.package_map.copy()
        if hasattr(self.db,'physical'):
            if any(self.db.physical.get(n)!=p for n,p in m.items()):raise ValueError('Imported map conflicts with official IOMUX')
            return
        for n,p in m.items():
            if n in BASE_MAP and BASE_MAP[n]!=p: raise ValueError(f'Pin {n}: NXP MEX {BASE_MAP[n]}, imported {p}; verify source')
            if p.startswith('PT') and any(k!=n and v==p for k,v in result.items()): raise ValueError('Duplicate pad '+p)
            result[n]=p
        self.package_map=result
    def import_mex_map(self,path):
        root=ET.parse(path).getroot(); package=[x.text for x in root.iter() if x.tag.split('}')[-1]=='package']
        if not any(x==self.device+'_172HDQFP' for x in package): raise ValueError('MEX package does not match selected device')
        m={};
        for x in root.iter():
            n=x.get('pin_num'); p=x.get('pin_signal')
            if n and n.isdigit() and p and re.fullmatch(r'PT[A-Z]\d+',p):
                n=int(n)
                if n in m and m[n]!=p: raise ValueError('Conflicting MEX pin numbers')
                m[n]=p
        self.merge_map(m); return len(m)
    def import_csv_map(self,path):
        with open(path,encoding='utf-8-sig',newline='') as f:
            rows=list(csv.DictReader(f)); m={int(r['number']):r['pin'].strip().upper() for r in rows}
        if len(m)!=len(rows): raise ValueError('Duplicate physical number')
        self.merge_map(m)


def conflicting_peripherals(project):
    """Map each conflicting peripheral to the pads involved in its conflicts."""
    result={}
    for pin in sorted(project.conflict_pins(),key=pin_key):
        r=project.db.routes.get(project.assignments.get(pin))
        if r:result.setdefault(group(r),[]).append(pin)
    return result

def pin_state(project,pin,peripheral=None):
    if not pin: return 'unknown'
    if pin in project.conflict_pins(): return 'conflict'
    if pin in project.assignments: return 'assigned'
    if pin not in project.db.by_pin: return 'reserved'
    if peripheral and any(group(r)==peripheral for r in project.db.by_pin[pin]): return 'candidate'
    return 'free'
