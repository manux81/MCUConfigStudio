"""FlexCAN classical timing planner, RM rev 11 pp. 3101–3103. No hardware init."""
from dataclasses import dataclass
from fractions import Fraction
CAPS={'S32K344':(96,64,64,32,32,32),'S32K358':(96,96,96,64,64,64,64,64)}
def capabilities(device,per):
    n=int(per.removeprefix('CAN')); limits=CAPS.get(device,CAPS['S32K344']);return limits[n], n<(3 if device=='S32K358' else 1)
# Table 508: conservative Classical CAN segment combinations
RANGES={2:(5,10),3:(4,11),4:(5,12),5:(6,13),6:(7,14),7:(8,15),8:(9,16)}
@dataclass(frozen=True)
class Timing:
    prescaler:int; tseg1:int; tseg2:int; sjw:int
    @property
    def tq(self):return 1+self.tseg1+self.tseg2
    @property
    def sample(self):return 100*(1+self.tseg1)/self.tq
    def bitrate(self,clock):return clock/(self.prescaler*self.tq)
    def fields(self):
        prop=max(1,self.tseg1-8); phase=self.tseg1-prop
        return {'PRESDIV':self.prescaler-1,'PROPSEG':prop-1,'PSEG1':phase-1,'PSEG2':self.tseg2-1,'RJW':self.sjw-1}
    def valid(self):
        lo,hi=RANGES.get(self.tseg2,(99,0));return 1<=self.prescaler<=256 and lo<=self.tseg1<=hi and 1<=self.sjw<=min(4,self.tseg2,self.tseg1-max(1,self.tseg1-8))
def solve(clock,rate,sample=87.5):
    if clock<=0 or rate<=0:raise ValueError('Clock and bitrate must be positive')
    solutions=[]
    for t2,(lo,hi) in RANGES.items():
        for t1 in range(lo,hi+1):
            ideal=Fraction(clock,rate*(1+t1+t2))
            for p in {max(1,min(256,int(ideal))),max(1,min(256,int(ideal)+1))}:
                t=Timing(p,t1,t2,min(4,t2,t1-max(1,t1-8)))
                if t.valid():solutions.append(t)
    return min(solutions,key=lambda t:(abs(t.bitrate(clock)-rate)/rate,abs(t.sample-sample),-t.tq,t.prescaler))
def defaults(clock=48000000):
    t=solve(clock,500000)
    return dict(clock_hz=clock,target=500000,sample=87.5,prescaler=t.prescaler,tseg1=t.tseg1,tseg2=t.tseg2,sjw=t.sjw,operation='Normal',protocol='Classical CAN',fifo='Disabled',interrupt=False,dma=False,data_target=2000000,busoff=True,sampling='Single',tx_priority='CAN ID priority',timer_sync=False)

def plan(project,p):
    import clockplan
    clock=round(clockplan.evaluate(project.clock,project.device)['FLEX'+p+'_PE_CLK']*1e6)
    params=project.params.setdefault(p,{})
    if 'CAN plan' not in params:
        params['CAN plan']=defaults(clock if clock>0 else 48000000)
    d=params['CAN plan']
    for key,value in defaults().items():d.setdefault(key,value)
    d['clock_hz']=clock
    return d

def ctrl1(t,settings):
    """Return mask and value for CTRL1 fields supported by the Classical CAN backend."""
    if not t.valid():raise ValueError('Invalid Classical CAN timing')
    f=t.fields();value=(f['PRESDIV']<<24)|(f['RJW']<<22)|(f['PSEG1']<<19)|(f['PSEG2']<<16)|f['PROPSEG']
    if settings['operation']=='Loopback':value|=1<<12
    elif settings['operation']=='Listen only':value|=1<<3
    elif settings['operation']!='Normal':raise ValueError('Invalid operating mode')
    if not settings['busoff']:value|=1<<6
    if settings['sampling']=='Triple':
        if f['PSEG1']+1<2:raise ValueError('Triple sampling requires PSEG1 >= 2 tq')
        value|=1<<7
    elif settings['sampling']!='Single':raise ValueError('Invalid sampling mode')
    if settings['tx_priority']=='Lowest buffer first':value|=1<<4
    elif settings['tx_priority']!='CAN ID priority':raise ValueError('Invalid TX priority')
    if settings['timer_sync']:value|=1<<5
    return 0xFFFF10FF,value
