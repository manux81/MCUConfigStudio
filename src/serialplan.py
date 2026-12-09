"""LPSPI/LPUART parameter planning from S32K3XXRM Rev.11. No MMIO."""
import math
import clockplan
SPI={'Frequency (Hz)':1000000,'Frame bits':8,'First bit':'MSB first','CPOL':'0','CPHA':'0',
     'Chip select':'Software GPIO','PCS':0,'PCS polarity':'Active low','Continuous PCS':False,
     'TX FIFO watermark':0,'RX FIFO watermark':0,'PCSSCK':0,'SCKPCS':0,'SCKSCK':0,'PCSPCS':0}
UART={'Baud rate':115200,'Data bits':'8','Parity':'None','Stop bits':'1','Data direction':'Receive and transmit'}

def kernel(p,per):
    index=int(''.join(c for c in per if c.isdigit()))
    if per.startswith('LPSPI'):fast=index==0
    else:fast=index in ((0,1,8) if p.device=='S32K358' else (0,8))
    source='AIPS_PLAT_CLK' if fast else 'AIPS_SLOW_CLK'
    return source,round(clockplan.evaluate(p.clock,p.device)[source]*1000000)

def solve_spi(hz,target):
    if hz<=0 or target<=0:raise ValueError('SPI clock and target must be positive')
    options=[(hz/(2**pre*(div+2)),pre,div) for pre in range(8) for div in range(511) if hz<=target*2**pre*(div+2)]
    if not options:raise ValueError('No SPI divider can meet this speed limit')
    _,pre,div=max(options,key=lambda x:(x[0],-x[1]));return pre,div//2,div-div//2

def solve_uart(hz,target):
    if hz<=0 or target<=0:raise ValueError('UART clock and target must be positive')
    options=[]
    for osr in range(3,32):
        ideal=hz/((osr+1)*target)
        for sbr in (math.floor(ideal),math.ceil(ideal)):
            if 1<=sbr<=8191:options.append((abs(hz/((osr+1)*sbr)/target-1),-osr,sbr))
    if not options:raise ValueError('No UART OSR/SBR combination can meet the target')
    _,negative_osr,sbr=min(options);return -negative_osr,sbr

def settings(p,per):
    spi=per.startswith('LPSPI');d=(SPI if spi else UART)|p.params.get(per,{})
    if spi and p.modes.get(per)=='Full-duplex slave' and 'Chip select' not in p.params.get(per,{}):d['Chip select']='Hardware PCS'
    _,hz=kernel(p,per)
    try:
        if spi:
            a,b,c=solve_spi(hz,d['Frequency (Hz)']);d.setdefault('PRESCALE',a);d.setdefault('SCKSET',b);d.setdefault('SCKHLD',c)
        else:
            a,b=solve_uart(hz,d['Baud rate']);d.setdefault('OSR',a);d.setdefault('SBR',b)
    except ValueError:
        if spi:d.setdefault('PRESCALE',0);d.setdefault('SCKSET',0);d.setdefault('SCKHLD',0)
        else:d.setdefault('OSR',15);d.setdefault('SBR',1)
    return d

def result(p,per):
    d=settings(p,per);source,hz=kernel(p,per);spi=per.startswith('LPSPI')
    rate=hz/(2**d['PRESCALE']*(d['SCKSET']+d['SCKHLD']+2)) if spi else hz/((d['OSR']+1)*d['SBR'])
    target=d['Frequency (Hz)' if spi else 'Baud rate']
    warnings=[]
    if spi and d['Chip select']=='Hardware PCS':
        signal=per+'_PCS'+str(d['PCS'])
        if not any(p.db.routes[n].logical_signal==signal for n in p.assignments.values()):warnings.append('Route '+signal+' in Pin Settings')
    if not spi and abs(rate/target-1)>.02:warnings.append('Baud rate error exceeds 2%')
    if hz<=0:warnings.append('No kernel clock')
    return {'source':source,'kernel_hz':hz,'rate':rate,'error':100*(rate/target-1),'warnings':warnings}

def validate_saved(p):
    """Reject invalid encoded divisors before Qt editors can clamp them silently."""
    for per,data in p.params.items():
        if not per.startswith(('LPSPI','LPUART')):continue
        bounds=({'Frequency (Hz)':(1,100000000),'Frame bits':(8,4096),'PRESCALE':(0,7),'SCKSET':(0,255),'SCKHLD':(0,255),
                 'PCSSCK':(0,255),'SCKPCS':(0,255),'PCSPCS':(0,255),'SCKSCK':(0,255),'TX FIFO watermark':(0,3),'RX FIFO watermark':(0,3),
                 'PCS':(0,7 if per=='LPSPI0' else 5 if per=='LPSPI1' else 3)} if per.startswith('LPSPI') else
                {'Baud rate':(1,20000000),'OSR':(3,31),'SBR':(1,8191)})
        for key,(lo,hi) in bounds.items():
            if key in data and (type(data[key]) is not int or not lo<=data[key]<=hi):raise ValueError(per+': invalid '+key)
