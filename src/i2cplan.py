"""LPI2C planning. S32K3XXRM Rev.11 fig.75, tables 454 and 456–458.
Nominal digital timing only; electrical I2C compliance requires board validation.
"""
from functools import lru_cache
import math
import clockplan
DEFAULTS={'Bus speed (Hz)':100000,'Custom timing':False,'Address bits':'7','Slave address':0,
          'General call':False,'RXSTALL':False,'TXDSTALL':False,'ADRSTALL':False,'ACKSTALL':False,
          'FILTSCL':0,'FILTSDA':0,'SCL rise (ns)':0,'SDA rise (ns)':0}
BOUNDS={'Bus speed (Hz)':(1,400000),'Slave address':(0,1023),'PRESCALE':(0,7),'CLKHI':(1,63),'CLKLO':(3,63),
        'SETHOLD':(2,63),'DATAVD':(1,63),'BUSIDLE':(0,4095),'FILTSCL':(0,15),'FILTSDA':(0,15),
        'SCL rise (ns)':(0,10000),'SDA rise (ns)':(0,10000)}
TIMING=('PRESCALE','CLKHI','CLKLO','SETHOLD','DATAVD','BUSIDLE')

def kernel(p):return round(clockplan.evaluate(p.clock,p.device)['AIPS_SLOW_CLK']*1000000)

def latencies(hz,d,pre):
    scale=2**pre
    return (math.floor((2+d['FILTSCL']+d['SCL rise (ns)']*hz/1e9)/scale),
            math.floor((2+d['FILTSDA']+d['SDA rise (ns)']*hz/1e9)/scale))

@lru_cache(maxsize=256)
def solve(hz,target,fscl=0,fsda=0,scl_ns=0,sda_ns=0):
    if hz<=0 or not 1<=target<=400000:raise ValueError('Controller speed must be 1–400000 Hz with a positive kernel clock')
    if fsda<fscl:raise ValueError('FILTSDA must be at least FILTSCL')
    # UM10204 Rev.7, table 11: Standard / Fast minimum timings.
    low_ns,high_ns,hold_ns,setup_ns,data_ns=(4700,4000,4000,4700,250) if target<=100000 else (1300,600,600,600,100)
    d={'FILTSCL':fscl,'FILTSDA':fsda,'SCL rise (ns)':scl_ns,'SDA rise (ns)':sda_ns};best=None
    for pre in range(8):
        scale=2**pre;scl,sda=latencies(hz,d,pre)
        hold=max(2,math.floor(sda/scale)+1,math.ceil(hold_ns*hz/1e9/scale)-1,math.ceil(setup_ns*hz/1e9/scale-scl)-1)
        if hold>63 or (sda+1)*scale*1e9<hz*data_ns:continue
        for low in range(3,64):
            if low*scale<=scl or fsda>low*scale-3 or low-sda-1<1:continue
            if (low+1)*scale*1e9<hz*low_ns or (low+1+sda)*scale*1e9<hz*low_ns:continue
            for high in range(1,min(63,low)+1):
                if (high+1+scl)*scale*1e9<hz*high_ns:continue
                period=scale*(low+high+2+scl)
                if hz>target*period:continue
                rate=hz/period
                score=(rate,-abs((low+1)-(high+1+scl)),-pre)
                if best is None or score>best[0]:best=(score,{'PRESCALE':pre,'CLKHI':high,'CLKLO':low,'SETHOLD':hold,'DATAVD':1,'BUSIDLE':max((low+hold+2)*2,high+2)})
    if best is None:raise ValueError('No nominal LPI2C timing meets this target and filter configuration')
    return dict(best[1])

def settings(p,per):
    d=DEFAULTS|p.params.get(per,{})
    try:auto=solve(kernel(p),d['Bus speed (Hz)'],d['FILTSCL'],d['FILTSDA'],d['SCL rise (ns)'],d['SDA rise (ns)'])
    except ValueError:auto={'PRESCALE':0,'CLKHI':1,'CLKLO':3,'SETHOLD':2,'DATAVD':1,'BUSIDLE':14}
    for key,value in auto.items():
        if not d['Custom timing'] or key not in d:d[key]=value
    return d

def result(p,per):
    d=settings(p,per);hz=kernel(p);scale=2**d['PRESCALE'];scl,sda=latencies(hz,d,d['PRESCALE'])
    period=scale*(d['CLKHI']+d['CLKLO']+2+scl)
    warnings=[]
    if p.modes.get(per)=='I2C slave':
        limit=127 if d['Address bits']=='7' else 1023
        if d['Slave address']>limit:warnings.append('Slave address exceeds selected address width')
        if d['Address bits']=='7' and (d['Slave address']<8 or d['Slave address']>=120):warnings.append('This 7-bit address is reserved by the I2C specification')
    else:
        if hz<=0:warnings.append('No kernel clock')
        if d['CLKLO']*scale<=scl:warnings.append('CLKLO does not satisfy synchronization latency')
        if d['SETHOLD']*scale<=sda:warnings.append('SETHOLD does not satisfy SDA latency')
        if d['DATAVD']>d['CLKLO']-sda-1:warnings.append('DATAVD exceeds CLKLO - SDA_LATENCY - 1')
        if d['FILTSCL']>d['CLKLO']*scale-3 or d['FILTSDA']<d['FILTSCL'] or d['FILTSDA']>d['CLKLO']*scale-3:warnings.append('Invalid digital-filter relationship')
        if d['BUSIDLE']<max((d['CLKLO']+d['SETHOLD']+2)*2,d['CLKHI']+2):warnings.append('BUSIDLE is below the required minimum')
        low_ns,high_ns=(4700,4000) if d['Bus speed (Hz)']<=100000 else (1300,600)
        if hz>0 and (scale*(d['CLKLO']+1)*1e9<hz*low_ns or scale*(d['CLKHI']+1+scl)*1e9<hz*high_ns):warnings.append('Nominal SCL high/low duration is below the selected I2C mode minimum')
        if hz/period>400000:warnings.append('Controller speed exceeds the chip-specific 400 kHz limit')
        if hz/period>d['Bus speed (Hz)']:warnings.append('Nominal speed exceeds the requested speed limit')
    return {'kernel_hz':hz,'rate':hz/period,'high_ns':scale*(d['CLKHI']+1+scl)*1e9/hz if hz else 0,
            'low_ns':scale*(d['CLKLO']+1)*1e9/hz if hz else 0,'warnings':warnings}

def validate_saved(p):
    for per,d in p.params.items():
        if not per.startswith('LPI2C'):continue
        for key,(lo,hi) in BOUNDS.items():
            if key in d and (type(d[key]) is not int or not lo<=d[key]<=hi):raise ValueError(per+': invalid '+key)
        for key in ('Custom timing','General call','RXSTALL','TXDSTALL','ADRSTALL','ACKSTALL'):
            if key in d and type(d[key]) is not bool:raise ValueError(per+': invalid '+key)
        if d.get('Address bits','7') not in ('7','10'):raise ValueError('Invalid I2C address width')
