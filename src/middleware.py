"""User-selected middleware configuration. Never assigns pins or enables peripherals."""
import paths
import json,re,shutil,tempfile
from pathlib import Path
from config import group
import gpio_plan,clockplan,serialplan
ROOT=paths.ROOT
DEFAULTS={'enabled':False,'spi':'','cs':'','run_hz':4000000,'read_only':False,'long_names':False,'interface':'user_defined','minimize':0,'string_functions':0,'use_find':False,'use_mkfs':False,'fast_seek':False,'use_expand':False,'use_chmod':False,'use_label':False,'use_forward':False,'code_page':437,'max_lfn':255,'relative_path':0,'volumes':1,'tiny':False}

def validate_schema(value):
    if not isinstance(value,dict):raise ValueError('FatFs settings must be an object')
    for key,default in DEFAULTS.items():
        if key in value and type(value[key]) is not type(default):raise ValueError('Invalid FatFs setting: '+key)
    if value.get('interface','user_defined') not in ('user_defined','sd_spi'):raise ValueError('Invalid FatFs interface')
    for key,lo,hi in [('minimize',0,3),('string_functions',0,2),('max_lfn',12,255),('relative_path',0,2),('volumes',1,10)]:
        if key in value and not lo<=value[key]<=hi:raise ValueError('Invalid FatFs setting: '+key)
    if 'code_page' in value and value['code_page'] not in (437,720,737,771,775,850,852,855,857,860,861,862,863,864,865,866,869,932,936,949,950):raise ValueError('Invalid FatFs code page')
    if 'run_hz' in value and not 100000<=value['run_hz']<=25000000:raise ValueError('Invalid FatFs transfer speed')

def settings(p):
    saved=p.project_settings.get('fatfs',{})
    return DEFAULTS | ({'interface':'sd_spi'} if saved.get('spi') and 'interface' not in saved else {}) | saved

def spi_instances(p):
    return sorted({group(r) for r in p.db.routes.values() if group(r).startswith('LPSPI')})

def routes(p,instance):
    return {signal:[r.pin for name in p.assignments.values() if (r:=p.db.routes[name]).logical_signal==instance+'_'+signal] for signal in ('SCK','SIN','SOUT')}

def spi_timing(p):
    c=settings(p);source='AIPS_PLAT_CLK' if c['spi']=='LPSPI0' else 'AIPS_SLOW_CLK'
    clock=round(clockplan.evaluate(p.clock,p.device)[source]*1000000)
    def choose(limit):
        try:pre,setup,hold=serialplan.solve_spi(clock,limit)
        except ValueError:return None
        return {'hz':clock/(2**pre*(setup+hold+2)),'prescale':pre,'sckset':setup,'sckhld':hold}
    return {'source':source,'kernel_hz':clock,'initialization':choose(400000),'transfer':choose(c['run_hz'])}

def validate(p):
    c=settings(p)
    if not c['enabled']:return []
    try:validate_schema(c)
    except ValueError as e:return [str(e)]
    if c['interface']=='user_defined':return []
    errors=[];spi=c['spi']
    if spi not in spi_instances(p):errors.append('FatFs: select an SPI controller available on this MCU.')
    else:
        if p.modes.get(spi)!='Full-duplex master':errors.append(f'FatFs: configure {spi} as Full-duplex master in Peripherals.')
        for sig,pads in routes(p,spi).items():
            if len(pads)!=1:errors.append(f'FatFs: route exactly one {spi}_{sig} in Pinout.')
        params=p.params.get(spi,{})
        for key,expected in [('CPOL','0'),('CPHA','0'),('Frame bits',8),('First bit','MSB first'),('Chip select','Software GPIO')]:
            if str(params.get(key,expected))!=str(expected):errors.append(f'FatFs: {spi} requires {key} = {expected}.')
    cs=c['cs'];name=p.assignments.get(cs);r=p.db.routes.get(name)
    if not r or group(r)!='GPIO' or not gpio_plan.settings(p,cs)['output']:
        errors.append('FatFs: select a routed GPIO output for software chip select.')
    elif not gpio_plan.pad_masks(p.device).get(cs,{}).get('mask',0)&(1<<21):errors.append(f'FatFs: {cs} does not support output enable in the device pad mask.')
    elif gpio_plan.settings(p,cs)['level']!='High':errors.append(f'FatFs: set {cs} initial level High (CS inactive).')
    if not isinstance(c['run_hz'],int) or isinstance(c['run_hz'],bool) or not 100000<=c['run_hz']<=25000000:
        errors.append('FatFs: transfer speed must be 100000–25000000 Hz; initialize the card at 100–400 kHz.')
    elif spi in spi_instances(p):
        timing=spi_timing(p)
        if timing['initialization'] is None or timing['transfer'] is None:errors.append('FatFs: the planned SPI clock cannot produce the requested initialization / transfer frequency.')
    return errors

def manifest(p):
    c=settings(p)
    return {'middleware':'FatFs R0.16','enabled':c['enabled'],'filesystem':'FAT12/FAT16/FAT32; exFAT disabled',
            'transport':'User-defined' if c['interface']=='user_defined' else 'SD v2 over SPI','settings':c,'routed_signals':routes(p,c['spi']) if c['spi'] and c['interface']=='sd_spi' else {},
            'sector_bytes':512,'initialization_hz':400000,'single_owner':True,'validation_errors':validate(p),
            'clock_plan':spi_timing(p) if c['interface']=='sd_spi' and c['spi'] in spi_instances(p) and isinstance(c['run_hz'],int) else None,
            'board_port_required':True,'hardware_validated':False}

def emit(p,dest):
    errors=validate(p)
    if errors:raise ValueError('\n'.join(errors))
    c=settings(p)
    if not c['enabled']:raise ValueError('Enable FatFs in Middleware before exporting it.')
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    if c['interface']=='user_defined':return emit_user(p,dest)
    for d in ('Core/Inc','Core/Src','Middlewares/Third_Party/FatFs/source'):
        (dest/d).mkdir(parents=True, exist_ok=True)
    for name in ('ff.c','ff.h','diskio.h'):
        shutil.copyfile(ROOT/'third_party/fatfs'/name,dest/'Middlewares/Third_Party/FatFs/source'/name)
    shutil.copyfile(ROOT/'third_party/fatfs'/'UPSTREAM.md',dest/'Middlewares/Third_Party/FatFs/UPSTREAM.md')
    config=(ROOT/'third_party/fatfs/ffconf.h').read_text()
    overrides={'FF_CODE_PAGE':437,'FF_FS_NORTC':1,'FF_NORTC_YEAR':2026,
               'FF_FS_READONLY':int(c['read_only']),'FF_USE_LFN':int(c['long_names']),
               'FF_MAX_LFN':255,'FF_USE_MKFS':0,'FF_FS_EXFAT':0,'FF_FS_REENTRANT':0}
    for key,value in overrides.items():
        config=re.sub(r'(#define\s+'+key+r'\s+)\d+',lambda m:m[1]+str(value),config)
    (dest/'Core/Inc/ffconf.h').write_text(config)
    if c['long_names']:shutil.copyfile(ROOT/'third_party/fatfs/ffunicode.c',dest/'Middlewares/Third_Party/FatFs/source/ffunicode.c')
    for name in ('sd_spi.c','sd_spi.h'):shutil.copyfile(ROOT/'firmware/sdspi'/name,dest/'Core/Src'/name if name.endswith('.c') else dest/'Core/Inc'/name)
    (dest/'Core/Inc/middleware_config.h').write_text('#ifndef S32_MIDDLEWARE_CONFIG_H\n#define S32_MIDDLEWARE_CONFIG_H\n'
        f'#define S32_SD_SPI_INSTANCE {int(c["spi"].removeprefix("LPSPI"))}u\n'
        f'#define S32_SD_RUN_HZ {c["run_hz"]}u\n#define S32_SD_CS_PAD "{c["cs"]}"\n#endif\n')
    sources='Middlewares/Third_Party/FatFs/source/ff.c Core/Src/sd_spi.c'+(' Middlewares/Third_Party/FatFs/source/ffunicode.c' if c['long_names'] else '')
    (dest/'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.22)\nproject(s32_middleware C)\n'
        f'add_library(s32_middleware STATIC {sources})\n'
        'target_include_directories(s32_middleware PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/Core/Inc ${CMAKE_CURRENT_SOURCE_DIR}/Middlewares/Third_Party/FatFs/source)\n'
        'target_compile_features(s32_middleware PUBLIC c_std_99)\n')
    (dest/'middleware_manifest.json').write_text(json.dumps(manifest(p),indent=2)+'\n')
    (dest/'README.md').write_text('''# Configured FatFs / SD-SPI module

Build this library with CMake or add_subdirectory(). Link s32_middleware into your application.
This module does not replace your board startup, clocks, pin initialization or SPI BSP.

Implement the five SdSpiPort callbacks in sd_spi.h using the selected LPSPI controller and
software GPIO chip select from middleware_config.h / middleware_manifest.json.
transfer must exchange one byte synchronously, return zero on success, and have a timeout.
set_hz must set a clock at or below the requested rate; SPI mode 0, 8-bit, MSB first.
CS must stay asserted across transfer calls until select(0). Hardware auto-CS per byte is unsuitable.
millis must advance during polling; delay_ms must work before initialization. Bind after board init:

    SdSpiPort port = {transfer, select, set_hz, millis, delay_ms};
    if (sd_spi_bind(&port, S32_SD_RUN_HZ) != 0) { /* handle error */ }
    FRESULT result = f_mount(&filesystem, "0:", 1);

Use standard f_open/f_read/f_write/f_sync/f_close. No automatic formatting is enabled.
The configured filesystem supports FAT12/16/32; use a FAT32-formatted SDHC card for FAT32.
SD v1/MMC and exFAT are not supported. A board driver must call sd_spi_removed on removal,
then unmount and remount after reinsertion. No card detect GPIO is assumed.
Single owner only: serialize the entire FatFs operation if used from multiple RTOS tasks.
Long filenames use a static FatFs work buffer when enabled. Timestamps are a fixed date
because no RTC is configured; integrate get_fattime and change FF_FS_NORTC for real timestamps.
Check SD voltage, signal levels, pull-ups, supply decoupling and pin mapping on the actual board.
The module is compiled/tested on the host; this is not an assertion of hardware validation.
''')
    return dest

def export(p,parent):
    if not settings(p)['enabled'] or validate(p):
        raise ValueError('\n'.join(validate(p)) or 'Enable FatFs before exporting.')
    dest=Path(tempfile.mkdtemp(prefix='fatfs_spi_',dir=parent))
    try:return emit(p,dest)
    except Exception:
        shutil.rmtree(dest);raise


FF_OPTIONS={'minimize':'FF_FS_MINIMIZE','string_functions':'FF_USE_STRFUNC','use_find':'FF_USE_FIND',
    'use_mkfs':'FF_USE_MKFS','fast_seek':'FF_USE_FASTSEEK','use_expand':'FF_USE_EXPAND',
    'use_chmod':'FF_USE_CHMOD','use_label':'FF_USE_LABEL','use_forward':'FF_USE_FORWARD',
    'code_page':'FF_CODE_PAGE','max_lfn':'FF_MAX_LFN','relative_path':'FF_FS_RPATH',
    'volumes':'FF_VOLUMES','tiny':'FF_FS_TINY','read_only':'FF_FS_READONLY','long_names':'FF_USE_LFN'}

def emit_user(p,dest):
    c=settings(p)
    for d in ('Core/Inc','Core/Src','Middlewares/Third_Party/FatFs/source'):
        (dest/d).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT/'third_party/fatfs'/'UPSTREAM.md',dest/'Middlewares/Third_Party/FatFs/UPSTREAM.md')
    config=(ROOT/'third_party/fatfs/ffconf.h').read_text()
    overrides={macro:int(c[key]) for key,macro in FF_OPTIONS.items()}
    overrides.update(FF_FS_NORTC=1,FF_NORTC_YEAR=2026)
    for key,value in overrides.items():
        config=re.sub(r'(#define\s+'+key+r'\s+)\d+',lambda m:m[1]+str(value),config)
    (dest/'Core/Inc/ffconf.h').write_text(config)
    for name in ('ff.h','diskio.h'):
        shutil.copyfile(ROOT/'third_party/fatfs'/name,dest/'Middlewares/Third_Party/FatFs/source'/name)
    shutil.copyfile(ROOT/'third_party/fatfs/ff.c',dest/'Middlewares/Third_Party/FatFs/source/ff.c')
    if c['long_names']:shutil.copyfile(ROOT/'third_party/fatfs/ffunicode.c',dest/'Middlewares/Third_Party/FatFs/source/ffunicode.c')
    header='#ifndef S32_USER_DISKIO_H\n#define S32_USER_DISKIO_H\n#include "ff.h"\n#include "diskio.h"\n'
    source='/* User-defined FatFs disk interface. Implement the USER_* primitives using your SPI driver. */\n#include "user_diskio.h"\n'
    functions=[('DSTATUS','initialize','BYTE pdrv','pdrv','STA_NOINIT'),
               ('DSTATUS','status','BYTE pdrv','pdrv','STA_NOINIT'),
               ('DRESULT','read','BYTE pdrv, BYTE *buff, LBA_t sector, UINT count','pdrv,buff,sector,count','RES_NOTRDY'),
               ('DRESULT','write','BYTE pdrv, const BYTE *buff, LBA_t sector, UINT count','pdrv,buff,sector,count','RES_NOTRDY'),
               ('DRESULT','ioctl','BYTE pdrv, BYTE cmd, void *buff','pdrv,cmd,buff','RES_NOTRDY')]
    for ret,name,args,params,failure in functions:
        guard='#if !FF_FS_READONLY\n' if name=='write' else ''
        end='#endif\n' if guard else ''
        header+=guard+f'{ret} USER_{name}({args});\n'+end
        source+=guard+f'\n{ret} USER_{name}({args})\n{{\n'
        source+=''.join(f'    (void){arg};\n' for arg in params.split(','))
        source+=f'    /* TODO: implement {name}. Return success only after the operation succeeds. */\n    return {failure};\n}}\n'
        source+=f'{ret} disk_{name}({args}) {{ return USER_{name}({params}); }}\n'+end
    (dest/'Core/Src/user_diskio.c').write_text(source)
    (dest/'Core/Inc/user_diskio.h').write_text(header+'#endif\n')
    sources='Middlewares/Third_Party/FatFs/source/ff.c Core/Src/user_diskio.c'+(' Middlewares/Third_Party/FatFs/source/ffunicode.c' if c['long_names'] else '')
    (dest/'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.22)\nproject(s32_middleware C)\n'+f'add_library(s32_middleware STATIC {sources})\ntarget_include_directories(s32_middleware PUBLIC ${{CMAKE_CURRENT_SOURCE_DIR}}/Core/Inc ${{CMAKE_CURRENT_SOURCE_DIR}}/Middlewares/Third_Party/FatFs/source)\n')
    (dest/'middleware_manifest.json').write_text(json.dumps(manifest(p),indent=2)+'\n')
    (dest/'README.md').write_text('# FatFs User-defined\n\nImplement USER_initialize, USER_status, USER_read, USER_write and USER_ioctl in Core/Src/user_diskio.c using your SPI/SD driver. FatFs calls the disk_* adapters in the same file. Core/Inc/ffconf.h contains the selected options. No SPI or GPIO is selected automatically.\n\nThe template returns not-ready until implemented. CTRL_SYNC must flush pending writes; GET_SECTOR_COUNT and GET_BLOCK_SIZE are required for formatting. Sector size is 512 bytes. Fixed timestamps; no RTC or RTOS integration is generated. Use the bundled FatFs R0.16 API (LBA_t, FF_*), not the older ff_gen_drv.h glue or _USE_* macros.\n')
    return dest
