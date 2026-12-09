"""Pin routing model, independent of Qt. No writes to target hardware."""
from dataclasses import dataclass
from pathlib import Path
import re, json, csv, urllib.request, hashlib

ROOT = 'https://raw.githubusercontent.com/zephyrproject-rtos/hal_nxp/master/dts/nxp/s32/pinctrl/'
PACKAGE = 'S32K344_K324_K314_172HDQFP-pinctrl.h'
DEFINE = re.compile(r'^\s*#\s*define\s+(PT[A-Z]\d+_\w+)\s+(NXP_(?:SIUL2|S32)_PINMUX)\s*\(([^)]*)\)', re.M)
DIRECTIVE = re.compile(r'^\s*#\s*(?:include\s+"([^"\n]+)"|undef\s+(PT[A-Z]\d+_\w+)|define\s+(PT[A-Z]\d+_\w+)\s+(NXP_(?:SIUL2|S32)_PINMUX)\s*\(([^)]*)\))', re.M)
PIN = re.compile(r'^(PT[A-Z]\d+)_(.+)$')
PIN_REF = re.compile(r'\bPT[A-Z]\d+\b')

@dataclass(frozen=True)
class Route:
    name: str
    macro: str = ''
    args: tuple = ()
    registers: tuple = ()
    @property
    def pin(self): return PIN.fullmatch(self.name).group(1)
    @property
    def signal(self): return PIN.fullmatch(self.name).group(2)
    @property
    def peripheral(self): return self.signal.split('_')[0]
    @property
    def expression(self): return '; '.join(f'{k} SSS={v}' for k,v in self.registers) if self.registers else (f'{self.macro}({", ".join(map(str,self.args))})' if self.macro else 'Direct or not provided')
    @property
    def logical_signal(self):
        return re.sub(r'_[IO]$', '', self.signal)

class Database:
    def __init__(self, routes, source, complete=False):
        self.routes = {r.name:r for r in routes}; self.source=source; self.complete=complete
        self.by_pin={}
        for r in self.routes.values(): self.by_pin.setdefault(r.pin,[]).append(r)
        for rows in self.by_pin.values(): rows.sort(key=lambda x:x.signal)
    @classmethod
    def from_headers(cls, name, loader, source):
        routes={}; active=set(); hashes={}
        def visit(file):
            if file in active: raise ValueError('Circular include: '+file)
            if Path(file).name != file: raise ValueError('Unsupported include path: '+file)
            active.add(file); raw=loader(file); hashes[file]=hashlib.sha256(raw.encode()).hexdigest()
            # Process quoted includes, defines and undefs in their original order.
            # External Zephyr angle-bracket includes define packing, not routing.
            raw=raw.replace('\\\n','')
            for m in DIRECTIVE.finditer(raw):
                inc, undef, key, macro, args=m.groups()
                if inc: visit(inc)
                elif undef: routes.pop(undef,None)
                elif key:
                    try: values=tuple(int(x.strip(),0) for x in args.split(','))
                    except ValueError: raise ValueError('Non-numeric macro: '+key)
                    routes[key]=Route(key,macro,values)
            active.remove(file)
        visit(name)
        if not routes: raise ValueError('No supported pinmux definitions found')
        return cls(routes.values(), source+' | SHA256: '+json.dumps(hashes,sort_keys=True), '172' in name)
    @classmethod
    def from_file(cls, path):
        path=Path(path)
        return cls.from_headers(path.name,lambda f:(path.parent/f).read_text(),str(path))
    @classmethod
    def sample(cls):
        # Small, documented subset; no numeric routing data guessed.
        pairs={'PTA6':['CAN0_RX','LPUART3_RX','LPUART1_CTS'], 'PTA7':['CAN0_TX','LPUART3_TX_O','LPUART1_RTS'],
               'PTA27':['CAN0_TX'], 'PTA28':['CAN0_RX'], 'PTB0':['CAN0_RX','LPSPI0_PCS0'],
               'PTB1':['CAN0_TX','LPSPI0_SOUT'], 'PTC2':['CAN0_RX'], 'PTC3':['CAN0_TX'],
               'PTC8':['LPSPI0_SCK','LPUART1_RX'], 'PTC9':['LPSPI0_SIN','LPUART1_TX_O'],
               'PTD4':['ADC0_S19'], 'PTE18':['GPIO146'], 'PTE26':['GPIO154']}
        return cls([Route(p+'_'+s) for p,ss in pairs.items() for s in ss], 'Offline subset: NXP FRDM-A-S32K344 UM12406 and hal_nxp CAN0/LPUART routes; no register data',False)

def download_database(cache):
    cache=Path(cache); cache.mkdir(parents=True,exist_ok=True)
    def get(file):
        url=ROOT+file
        with urllib.request.urlopen(url,timeout=20) as response: raw=response.read().decode('utf-8')
        (cache/file).write_text(raw)
        return raw
    return Database.from_headers(PACKAGE,get,ROOT)

def pin_key(p): return (p[:3],int(p[3:]))

class Project:
    def __init__(self,db): self.db=db; self.assignments={}; self.labels={}; self.locked=set()
    def assign(self,pin,name):
        if pin in self.locked: raise ValueError('Pin is locked')
        if name:
            if name not in self.db.routes or self.db.routes[name].pin!=pin: raise ValueError('Route does not belong to pin')
            self.assignments[pin]=name
        else: self.assignments.pop(pin,None)
    def issues(self):
        issues=[]; signals={}; registers={}
        for pin,name in self.assignments.items():
            r=self.db.routes.get(name)
            if r is None or r.pin!=pin: issues.append((pin,'Unknown route')); continue
            sig=r.logical_signal
            if sig in signals: issues.append((pin,f'{sig} already assigned on {signals[sig]}'))
            else: signals[sig]=pin
            for reg,value in r.registers:
                if 'IMCR' in reg:
                    if reg in registers: issues.append((pin,f'{reg} already used on {registers[reg]}'))
                    else: registers[reg]=pin
            # New six-field SIUL2 format; IMCR index 0 is valid when input mux != 0.
            if r.macro=='NXP_SIUL2_PINMUX' and len(r.args)==6:
                _,in_inst,_,_,imcr,inmux=r.args
                if inmux:
                    key=(in_inst,imcr)
                    if key in registers: issues.append((pin,f'IMCR {key} already used on {registers[key]}'))
                    else: registers[key]=pin
        return issues
    def conflict_pins(self):
        """All pads involved in conflicts, including the pad named in each message."""
        pins=set()
        for pin,message in self.issues():
            pins.add(pin); pins.update(PIN_REF.findall(message))
        return pins
    def save(self,path):
        Path(path).write_text(json.dumps({'version':1,'target':getattr(self,'device','S32K344')+'-HDQFP172','source':self.db.source,'assignments':self.assignments,'labels':self.labels,'locked':sorted(self.locked)},indent=2)+'\n')
    def load(self,path):
        d=json.loads(Path(path).read_text()); a=d['assignments']
        targets={'S32K344-HDQFP172','S32K324-HDQFP172','S32K314-HDQFP172','S32K358-HDQFP172'}
        if getattr(self.db,'device',None):targets.add(self.db.device+'-HDQFP172')
        if d.get('version')!=1 or d.get('target') not in targets: raise ValueError('Unsupported project format')
        for pin,name in a.items():
            if name not in self.db.routes or self.db.routes[name].pin!=pin: raise ValueError('Missing route '+name+'; import matching database first')
        self.assignments=a; self.labels=d.get('labels',{}); self.locked=set(d.get('locked',[]))
    def export(self,directory):
        if self.issues(): raise ValueError('Resolve conflicts before exporting')
        directory=Path(directory); directory.mkdir(parents=True,exist_ok=True)
        rows=[]
        for pin,name in sorted(self.assignments.items(),key=lambda x:pin_key(x[0])):
            r=self.db.routes[name]; rows.append((pin,r.signal,self.labels.get(pin,''),r.name,r.expression))
        with (directory/'pinout.csv').open('w',newline='') as f:
            w=csv.writer(f); w.writerow(['pin','signal','label','macro','expression']); w.writerows(rows)
        self.save(directory/'pinout.s32.json')
        # Portable C manifest, not a register initializer or RTD replacement.
        h=['/* Generated pin routing manifest. Metadata only; no hardware initialization. */','#ifndef S32PINSTUDIO_PINOUT_H','#define S32PINSTUDIO_PINOUT_H','typedef struct { const char *pin, *signal, *label, *macro, *expression; } S32PinRoute;',f'#define S32_PIN_ROUTE_COUNT {len(rows)}u', 'static const S32PinRoute s32_pin_routes[] = {']
        for row in rows: h.append('    {'+', '.join(json.dumps(x,ensure_ascii=True) for x in row)+'},')
        if not rows: h.append('    {0, 0, 0, 0, 0},')
        h+=['};','#endif','']; (directory/'pinout_manifest.h').write_text('\n'.join(h))
