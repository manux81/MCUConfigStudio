"""Opt-in custom S32K344 FIRC polling backend. No hardware execution or SDK vendoring."""
import paths
from copy import deepcopy
from pathlib import Path
import json,re,shutil
import adcplan,boardgen,canplan,clockplan,appfiles,gpio_plan,i2cplan,middleware,resources,serialplan
from config import Config,group
from projectplan import active_modules,export_plan
PROFILE='Custom S32K344 / FIRC polling'
SUPPORTED={'GPIO','CAN0','CAN1','LPSPI0','LPSPI1','LPUART0','LPUART1','LPUART2','LPUART3','LPI2C0','LPI2C1','ADC0','ADC1','eMIOS'}
TEMPLATE=paths.FIRMWARE/'s32k344_custom'

def selected(p):return p.project_settings.get('generation_profile')==PROFILE

def validate(p,check_vendor=True):
    errors=[]
    serialplan.validate_saved(p);i2cplan.validate_saved(p)
    if p.device!='S32K344':errors.append('Custom polling backend supports S32K344 only.')
    if not getattr(p.db,'complete',False):errors.append('Imported NXP IOMUX required.')
    c=clockplan.DEFAULT|p.clock
    if any(c[k]!=v for k,v in clockplan.DEFAULT.items() if k not in ('fxosc','eth_rx','eth_tx')):errors.append('Custom polling backend requires the default FIRC clock plan.')
    errors.extend(f'{pad}: {msg}' for pad,msg in p.issues());errors.extend(resources.validate(p));errors.extend(middleware.validate(p))
    if p.irq or p.dma:errors.append('Custom polling backend does not implement user NVIC/DMA allocations; SysTick is reserved.')
    if not p.project_settings.get('generate_main',True):errors.append('Custom polling backend requires main generation.')
    unsupported=active_modules(p)-SUPPORTED
    if unsupported:errors.append('Unsupported peripherals: '+', '.join(sorted(unsupported)))
    for per in active_modules(p):
        if not p.project_settings.get('init_options',{}).get(per,{}).get('generate',True):errors.append(per+': cannot exclude required initialization.')
        if p.missing(per):errors.append(per+': missing '+', '.join(p.missing(per)))
        if per.startswith('ADC'):
            d=adcplan.plan(p,per)
            if d['dma'] or d['interrupt'] or d['trigger']!='Software' or d['conversion']!='Normal single' or d['resolution']!=12 or d['sampling']!={'Precision':16,'Standard':16,'External':16} or not d['calibrate']:
                errors.append(per+': only calibrated 12-bit software-triggered polling with 16-cycle sampling is supported.')
        if per.startswith('LPSPI'):
            d=serialplan.settings(p,per)
            if d['CPOL'] not in ('0','1') or d['CPHA'] not in ('0','1') or d['Continuous PCS'] or p.modes.get(per)!='Full-duplex master' or d['Chip select']!='Software GPIO' or d['Frame bits']!=8 or d['First bit']!='MSB first':errors.append(per+': requires 8-bit full-duplex master, MSB first, software CS.')
            for key in ('PCSSCK','SCKPCS','SCKSCK','PCSPCS','TX FIFO watermark','RX FIFO watermark'):
                if d[key]!=0:errors.append(per+': custom '+key+' unsupported.')
        if per.startswith('LPUART'):
            d=serialplan.settings(p,per)
            errors.extend(per+': '+message for message in serialplan.result(p,per)['warnings'])
            if d['Data bits']!='8' or d['Parity']!='None' or d['Stop bits']!='1' or d['Data direction']!='Receive and transmit':errors.append(per+': only 8N1 RX/TX supported.')
        if per.startswith('LPI2C'):
            d=i2cplan.settings(p,per)
            if p.modes.get(per)!='I2C master' or d['Address bits']!='7' or d['Slave address'] or d['General call'] or any(d[k] for k in ('RXSTALL','TXDSTALL','ADRSTALL','ACKSTALL')):errors.append(per+': only 7-bit master polling without stall settings supported.')
            errors.extend(per+': '+message for message in i2cplan.result(p,per)['warnings'])
    if middleware.settings(p)['enabled'] and middleware.settings(p)['interface']!='user_defined':errors.append('Select User-defined FatFs for this backend.')
    for pad,name in p.assignments.items():
        r=p.db.routes[name]
        if pad in {'PTA4','PTA5','PTA10','PTC4','PTC5'}:errors.append(pad+': reset/debug pad is reserved.')
        if group(r).startswith('ADC') and not re.fullmatch(r'ADC[01]_P[0-7]',r.logical_signal):errors.append(r.logical_signal+': only external precision ADC inputs are supported.')
    try:pin_writes(p);pwm_config(p)
    except ValueError as e:errors.append(str(e))
    # Reuse CAN planner validation without selecting a board or mutating the source profile.
    if not errors and active_modules(p)&{'CAN0','CAN1'}:
        import codegen
        q=deepcopy(p);q.project_settings['generation_profile']=boardgen.SCAFFOLD
        codegen.collect(q)
    if errors:raise ValueError('\n'.join(errors))
    if check_vendor:boardgen.vendor_assets(p.project_settings.get('rtd_path',''),rtd=True)

def pwm_config(p):
    routes=[p.db.routes[n] for n in p.assignments.values() if group(p.db.routes[n])=='eMIOS']
    plans=p.project_settings.get('custom_pwm',{});result=[];bus_period={}
    for r in routes:
        match=re.fullmatch(r'eMIOS_0_CH\[(\d+)\]_H',r.logical_signal)
        if not match:raise ValueError('PWM backend currently supports eMIOS0 H channels only.')
        channel=int(match[1]);d=plans.get(str(channel))
        if not isinstance(d,dict):raise ValueError(r.logical_signal+': add an explicit custom_pwm period/bus configuration.')
        period=d.get('period_ticks');bus=d.get('bus');duty=d.get('duty_per_mille',0)
        if type(period) is not int or not 4<=period<=65534 or type(bus) is not int or bus not in (0,1) or type(duty) is not int or not 0<=duty<1000:raise ValueError('Invalid PWM period, duty or bus.')
        if bus==1 and not 8<=channel<=15:raise ValueError('Local counter bus requires channels 8–15.')
        if bus in bus_period and bus_period[bus]!=period:raise ValueError('Channels sharing an eMIOS counter must share its period.')
        bus_period[bus]=period;result.append((channel,bus,period,duty))
    return result

def pin_writes(p):
    writes=[];masks=gpio_plan.pad_masks(p.device)
    for pad,name in p.assignments.items():
        r=p.db.routes[name];g=group(r)
        if g=='GPIO':continue # existing GPIO backend initializes levels before enabling outputs
        item=masks[pad];index=item['index'];regs=dict(r.registers);input_=False;output=False
        if g.startswith('ADC'):mux=0
        else:
            input_=r.logical_signal.endswith(('_RX','_CTS','_SIN','_SCL','_SDA'))
            output=r.logical_signal.endswith(('_TX','_RTS','_SOUT','_SCK','_SCL','_SDA')) or g=='eMIOS'
            mux=regs.get('SIUL_MSCR'+str(index),0) if output else 0
        mask=(1<<21)|(1<<19)|(1<<13)|(1<<11)|15
        value=(1<<21 if output else 0)|(1<<19 if input_ else 0)|mux
        pull=p.pin_options.get(pad,{}).get('Pull','None')
        if pull not in ('None','Up','Down'):raise ValueError(pad+': invalid pull')
        if pull!='None':value|=(1<<13)|(1<<11 if pull=='Up' else 0)
        if value&~item['mask']:raise ValueError(pad+': requested mux/electrical setting exceeds NXP pad mask.')
        if set(p.pin_options.get(pad,{}))-{'Pull'}:raise ValueError(pad+': unsupported alternate pin options.')
        writes.append((0x40290240+index*4,mask&item['mask'],value))
        if input_:
            for reg,val in regs.items():
                if reg.startswith('SIUL_IMCR'):writes.append((0x40290A40+(int(reg[9:])-512)*4,15,val))
    return writes

def configuration(p):
    lines=[];adc_masks=[0,0,0];pwm_bus=[0]*24
    def add(s):lines.append(' '+s)
    for addr,mask,value in pin_writes(p):add(f'if(rmw(0x{addr:X}u,0x{mask:X}u,0x{value:X}u))return -10;')
    for pad,name in p.assignments.items():
        r=p.db.routes[name]
        if group(r)=='GPIO':
            index=gpio_plan.pad_masks(p.device)[pad]['index'];kind='outputs' if gpio_plan.settings(p,pad)['output'] else 'inputs'
            add(f'gpio_{kind}[{index//32}]|=1u<<{index%32};')
    for per in sorted(active_modules(p)):
        if per=='GPIO':continue
        add(f'studio_init_stage={10+len(lines)}u; /* {per} */')
        if per.startswith('CAN'):
            n=int(per[3:]);d=canplan.plan(p,per);t=canplan.Timing(*(d[k] for k in ('prescaler','tseg1','tseg2','sjw')));_,timing=canplan.ctrl1(t,d)
            # MUX3 selects FIRC and divide-by-one explicitly, rather than relying on reset state.
            if n==0:
                add('R32(0x402D83C8u)=0x80000000u; R32(0x402D83C0u)=4u;')
                add('if(wait_bits((volatile uint32_t *)0x402D83C4u,0x01010000u,0u,100u))return -11;')
            add(f'if(gate(1,2,1u<<{1+n}))return -12;')
            add(f'if(can_init({n},0x{timing:X}u,{canplan.capabilities(p.device,per)[0]}))return -13; enabled_can|=1u<<{n};')
        elif per.startswith('LPSPI'):
            n=int(per[5:]);d=serialplan.settings(p,per)
            tcr=7|(d['PRESCALE']<<27)|(int(d['CPOL'])<<31)|(int(d['CPHA'])<<30)
            ccr=d['SCKSET']|(d['SCKHLD']<<8)
            add(f'if(gate(1,2,1u<<{22+n}))return -20;')
            add(f'spi[{n}]->CR=LPSPI_CR_RST_MASK; spi[{n}]->CR=0; spi[{n}]->IER=0; spi[{n}]->DER=0;')
            add(f'spi[{n}]->CFGR1=LPSPI_CFGR1_MASTER_MASK|LPSPI_CFGR1_NOSTALL_MASK|LPSPI_CFGR1_PCSPOL(0xFu); spi[{n}]->CFGR0=0; spi[{n}]->FCR=0;')
            add(f'spi[{n}]->CCR=0x01010000u; spi[{n}]->CCR1=0x{ccr:X}u; spi[{n}]->CR=LPSPI_CR_MEN_MASK; spi[{n}]->TCR=0x{tcr:X}u; enabled_spi|=1u<<{n};')
        elif per.startswith('LPUART'):
            n=int(per[6:]);d=serialplan.settings(p,per);baud=d['SBR']|(d['OSR']<<24)|(1<<17 if d['OSR']<7 else 0)
            flow=9 if p.modes[per]=='Hardware flow control' else 0
            add(f'if(gate(1,2,1u<<{10+n}))return -30;')
            add(f'uart[{n}]->GLOBAL=LPUART_GLOBAL_RST_MASK; uart[{n}]->GLOBAL=0; uart[{n}]->CTRL=0; uart[{n}]->BAUD=0x{baud:X}u; uart[{n}]->MODIR={flow}u; uart[{n}]->FIFO=0; uart[{n}]->WATER=0;')
            add(f'uart[{n}]->CTRL=LPUART_CTRL_RE_MASK|LPUART_CTRL_TE_MASK; enabled_uart|=1u<<{n};')
        elif per.startswith('LPI2C'):
            n=int(per[5:]);d=i2cplan.settings(p,per);mccr=d['CLKLO']|(d['CLKHI']<<8)|(d['SETHOLD']<<16)|(d['DATAVD']<<24)
            mcfgr2=d['BUSIDLE']|(d['FILTSCL']<<16)|(d['FILTSDA']<<24)
            add(f'if(gate(1,2,1u<<{20+n}))return -40;')
            add(f'i2c[{n}]->MCR=LPI2C_MCR_RST_MASK; i2c[{n}]->MCR=0; i2c[{n}]->MIER=0; i2c[{n}]->MDER=0; i2c[{n}]->MCFGR0=0; i2c[{n}]->MCFGR1={d["PRESCALE"]}u;')
            add(f'i2c[{n}]->MCFGR2=0x{mcfgr2:X}u; i2c[{n}]->MCFGR3=0; i2c[{n}]->MCCR0=0x{mccr:X}u; i2c[{n}]->MFCR=0; i2c[{n}]->MCR=LPI2C_MCR_MEN_MASK; enabled_i2c|=1u<<{n};')
        elif per.startswith('ADC'):
            n=int(per[3:]);adc_masks[n]=sum(1<<int(sig.rsplit('P',1)[1]) for sig,r in adcplan.sequence(p,per))
            add(f'if(gate(0,1,1u<<{8+n}))return -50; if(adc_init({n}))return -51; enabled_adc|=1u<<{n};')
        elif per=='eMIOS':
            add('if(gate(0,1,1u<<2))return -60; IP_EMIOS_0->MCR=eMIOS_MCR_FRZ_MASK; IP_EMIOS_0->UCDIS=0xFFFFFFu;')
            counters={}
            for ch,bus,period,duty in pwm_config(p):counters[bus]=period
            for bus,period in sorted(counters.items()):
                counter=23 if bus==0 else 8
                add(f'IP_EMIOS_0->CH.UC[{counter}].C=0; IP_EMIOS_0->CH.UC[{counter}].A={period}u; IP_EMIOS_0->CH.UC[{counter}].B=0; IP_EMIOS_0->CH.UC[{counter}].CNT=1;')
                add(f'IP_EMIOS_0->CH.UC[{counter}].C=eMIOS_C_MODE(0x50)|eMIOS_C_BSL(3)|eMIOS_C_UCPREN_MASK; IP_EMIOS_0->UCDIS&=~(1u<<{counter});')
            for ch,bus,period,duty in pwm_config(p):
                pwm_bus[ch]=bus;add(f'pwm_period[{ch}]={period}u; IP_EMIOS_0->CH.UC[{ch}].C=0; IP_EMIOS_0->UCDIS&=~(1u<<{ch}); if(studio_pwm_duty({ch},{duty}))return -61;')
            add('IP_EMIOS_0->MCR|=eMIOS_MCR_GPREN_MASK|eMIOS_MCR_GTBE_MASK;')
    header='#ifndef STUDIO_CONFIG_H\n#define STUDIO_CONFIG_H\n#include <stdint.h>\n'
    header+='static const uint32_t studio_adc_channels[3]={'+','.join(hex(x)+'u' for x in adc_masks)+'};\n'
    header+='static const uint8_t studio_pwm_bus[24]={'+','.join(map(str,pwm_bus))+'};\n#endif\n'
    return '\n'.join(lines),header

def brace_returns(text):
    replacements=[]
    for match in re.finditer(r'\bif\s*\(',text):
        start=match.end();depth=1;end=start
        while end<len(text) and depth:
            if text[end]=='(':depth+=1
            elif text[end]==')':depth-=1
            end+=1
        statement=re.match(r'\s*return\s+[^;]+;',text[end:])
        if statement:
            body=statement[0].strip();replacements.append((end,end+statement.end(),' { '+body+' }'))
    for start,end,body in reversed(replacements):text=text[:start]+body+text[end:]
    return text


def generate(p,parent):
    validate(p)
    # Reuse the NXP startup/linker, FIRC transition, SysTick and tested GPIO emitter.
    # Only this private copy is reduced; the saved user model remains complete.
    base=Config(p.db);base.name=p.name;base.clock=deepcopy(p.clock)
    base.assignments={pad:n for pad,n in p.assignments.items() if group(p.db.routes[n])=='GPIO'}
    base.labels={pad:v for pad,v in p.labels.items() if pad in base.assignments}
    base.pin_options={pad:deepcopy(v) for pad,v in p.pin_options.items() if pad in base.assignments}
    base.project_settings=deepcopy(p.project_settings);base.project_settings['generation_profile']=boardgen.PROFILE;base.project_settings['fatfs']={'enabled':False}
    dest,report=boardgen.generate(base,parent)
    try:
        init,header=configuration(p)
        (dest/'Core/Inc/studio_config.h').write_text(header)
        for name in ('studio_hal.h','studio_hal.c'):
            text=(TEMPLATE/name).read_text().replace('@CUSTOM_INIT@',init)
            if name.endswith('.c'):text=brace_returns(text)
            (dest/('Core/Inc' if name.endswith('.h') else 'Core/Src')/name).write_text(text)
        (dest/'Core/Inc/s32k344_it.h').write_text(appfiles.it_h())
        (dest/'Core/Inc/s32k344_hal_msp.h').write_text(appfiles.hal_msp_h())
        (dest/'Core/Inc/s32_assert.h').write_text(appfiles.assert_h())
        core_hz = round(clockplan.evaluate(p.clock, p.device)['CORE_CLK'] * 1e6)
        middleware_enabled = bool(middleware.settings(p)['enabled'])
        constants = []
        masks = gpio_plan.pad_masks(p.device)
        for pad, label in sorted(p.labels.items()):
            if pad not in masks or not label:
                continue
            port, _half, bit = appfiles.pad_parts(masks[pad]['index'])
            constants.append((label + '_GPIO_Port', port))
            constants.append((label + '_Pin', str(bit) + 'U'))
        (dest/'Core/Inc/mxconstants.h').write_text(appfiles.mxconstants_h(constants))
        (dest/'Core/Inc/s32k344_hal_conf.h').write_text(
            appfiles.hal_conf_h(core_hz, sorted(active_modules(p)), middleware_enabled))
        (dest/'Core/Src/s32k344_it.c').write_text(
            appfiles.it_c(exclude={'SysTick_Handler'}))
        (dest/'Core/Src/s32k344_hal_msp.c').write_text(appfiles.hal_msp_c())
        (dest/'Core/Src/system_s32k344.c').write_text(
            appfiles.system_c(core_hz, system_init=False))
        # Expose named GPIO pad indices and ADC acquisition order without inventing board wiring.
        names=[]
        for pad,name in p.assignments.items():
            label=p.labels.get(pad)
            if label:names.append('#define STUDIO_PAD_'+re.sub(r'\W','_',label).upper()+' '+str(gpio_plan.pad_masks(p.device)[pad]['index'])+'u')
        (dest/'Core/Inc/studio_signals.h').write_text('#ifndef STUDIO_SIGNALS_H\n#define STUDIO_SIGNALS_H\n'+ '\n'.join(names)+'\n#endif\n')
        main='''/* Custom S32K344 FIRC polling entry point. */
#include "main.h"
#include "studio_hal.h"

volatile int s32_demo_status;

void MX_SystemClock_Config(void)
{
 /* USER CODE BEGIN MX_SystemClock_Config_0 */
 /* USER CODE END MX_SystemClock_Config_0 */
 s32_demo_status = studio_init();
 /* USER CODE BEGIN MX_SystemClock_Config_1 */
 /* USER CODE END MX_SystemClock_Config_1 */
}

void MX_GPIO_Init(void)
{
 /* USER CODE BEGIN MX_GPIO_Init_0 */
 /* USER CODE END MX_GPIO_Init_0 */
 /* studio_init() owns pad mux and GPIO setup. */
 /* USER CODE BEGIN MX_GPIO_Init_1 */
 /* USER CODE END MX_GPIO_Init_1 */
}

void MX_CAN_Init(void)
{
 /* USER CODE BEGIN MX_CAN_Init_0 */
 /* USER CODE END MX_CAN_Init_0 */
 /* studio_init() owns CAN setup. */
 /* USER CODE BEGIN MX_CAN_Init_1 */
 /* USER CODE END MX_CAN_Init_1 */
}

void MX_FatFs_Init(void)
{
 /* USER CODE BEGIN MX_FatFs_Init_0 */
 /* USER CODE END MX_FatFs_Init_0 */
 /* FatFs mount, when enabled, belongs to the user application. */
 /* USER CODE BEGIN MX_FatFs_Init_1 */
 /* USER CODE END MX_FatFs_Init_1 */
}

void S32CFG_Init(void)
{
 S32_MspInit();
 SystemCoreClockUpdate();
 MX_SystemClock_Config();
 MX_GPIO_Init();
 MX_CAN_Init();
 MX_FatFs_Init();
}

int main(void)
{
 S32CFG_Init();
 for(;;) {
  if(s32_demo_status==0)studio_application_poll();
  else __asm volatile("wfi");
 }
}
'''
        (dest/'Core/Src/main.c').write_text(main)
        (dest/'Core/Src/application.c').write_text(
            '#include "studio_hal.h"\n#include "studio_signals.h"\n\n'
            '/* USER CODE BEGIN 0 */\n/* USER CODE END 0 */\n\n'
            '/* Add application logic here. Keep this foreground service nonblocking. */\n'
            'void studio_application_poll(void)\n{\n'
            ' /* USER CODE BEGIN studio_application_poll */\n'
            ' /* USER CODE END studio_application_poll */\n}\n')
        (dest/'cmake').mkdir()
        shutil.move(str(dest/'arm-none-eabi.cmake'),dest/'cmake/arm-none-eabi.cmake')
        (dest/'arm-none-eabi.cmake').write_text('include("${CMAKE_CURRENT_LIST_DIR}/cmake/arm-none-eabi.cmake")\n')
        for relative in ('Core/Src/board.c','Core/Inc/board.h'):
            path=dest/relative;path.write_text(path.read_text().replace('FRDM-A-S32K344 FIRC polling','Custom S32K344 FIRC polling').replace('FRDM FIRC polling','custom FIRC polling'))
        cmake=(dest/'CMakeLists.txt').read_text().replace('Core/Src/main.c','Core/Src/main.c\n    Core/Src/application.c\n    Core/Src/studio_hal.c').replace('Core/Src/s32k344_msp.c','Core/Src/s32k344_hal_msp.c')
        cmake=re.sub(r'\s*Drivers/RTD/(?:Dio|Rte)/src/\w+\.c','',cmake)
        # This profile uses NXP startup/linker and device headers, but none of the
        # RTD driver sources copied by the FRDM base are compiled or needed.
        if (dest/'Drivers/RTD').exists():
            shutil.rmtree(dest/'Drivers/RTD')
            manifest_path=dest/'rtd_manifest.json'
            manifest=json.loads(manifest_path.read_text())
            manifest['files']=[f for f in manifest.get('files',[]) if not f['path'].startswith('Drivers/RTD/')]
            manifest['drivers']=[]
            manifest_path.write_text(json.dumps(manifest,indent=2)+'\n')
        if middleware.settings(p)['enabled']:
            module=middleware.emit(p,dest/'Middlewares/FatFs')
            if middleware.settings(p).get('interface')=='user_defined':
                for name in ('user_diskio.c',):
                    srcp=module/'Core/Src'/name
                    if srcp.exists(): shutil.move(str(srcp),dest/'Core/Src'/name)
                for name in ('user_diskio.h','ffconf.h'):
                    srcp=module/'Core/Inc'/name
                    if srcp.exists(): shutil.move(str(srcp),dest/'Core/Inc'/name)
                for name in ('ff.c','ff.h','diskio.h','ffunicode.c'):
                    srcp=module/'Middlewares/Third_Party/FatFs/source'/name
                    tgt=dest/'Middlewares/Third_Party/FatFs/source'/name
                    if srcp.exists():
                        tgt.parent.mkdir(parents=True, exist_ok=True); shutil.move(str(srcp),tgt)
                srcs='../../Middlewares/Third_Party/FatFs/source/ff.c ../../Core/Src/user_diskio.c'+(' ../../Middlewares/Third_Party/FatFs/source/ffunicode.c' if middleware.settings(p)['long_names'] else '')
                (module/'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.22)\nproject(s32_middleware C)\nadd_library(s32_middleware STATIC '+srcs+')\ntarget_include_directories(s32_middleware PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Inc ${CMAKE_CURRENT_SOURCE_DIR}/../../Middlewares/Third_Party/FatFs/source)\n')
            cmake+='\nadd_subdirectory(Middlewares/FatFs)\ntarget_link_libraries(${PROJECT_NAME} PRIVATE s32_middleware)\n'
        cmake+='\ntarget_compile_options(${PROJECT_NAME} PRIVATE -Werror)\n'
        (dest/'CMakeLists.txt').write_text(cmake)
        for f in (dest/'docs').glob('*.s32.json'):f.unlink()
        p.save(dest/'docs/custom.s32.json');p.export(dest);export_plan(p,dest)
        report.update(backend=PROFILE,metadata_only=[],initialized_peripherals=sorted(active_modules(p)),application='Foreground polling API; implement studio_application_poll in your application.',debugger='Use the SWD/JTAG probe selected for the custom board.',
            not_generated=['BMS application port','External SD disk primitives (User-defined)','DMA/user IRQ/RTC/watchdog/flash services','PLL and external oscillator transitions','Physical hardware validation'],hardware_validated=False)
        report['vendor_assets']=[f for f in report.get('vendor_assets',[]) if not f['path'].startswith('Drivers/RTD/')]
        report.setdefault('rtd',{})['drivers']=[]
        report['rtd']['usage']='NXP startup/linker and device register headers; local polling drivers'
        report['middleware']=middleware.manifest(p) if middleware.settings(p)['enabled'] else None
        (dest/'generation_report.json').write_text(json.dumps(report,indent=2)+'\n')
        (dest/'README.md').write_text((TEMPLATE/'README.txt').read_text())
        import generation
        generation.finalize(dest,p,report)
        return dest,report
    except Exception:
        shutil.rmtree(dest);raise
