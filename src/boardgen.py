"""Opt-in S32K344 bare-metal polling backend. Vendor startup is never vendored."""
import paths
import hashlib,json,re,shutil,tempfile,zipfile
from pathlib import Path
import clockplan,appfiles,gpio_plan,middleware,resources,serialplan
from config import group
from projectplan import active_modules,export_plan
PROFILE='FRDM-A-S32K344 / FIRC polling'
SCAFFOLD='Generic / CAN scaffold'
EXAMPLE='Lpspi_Flexio_Ip_Transfer_S32K344'
ASSETS={'startup_cm7.s':'startup_cm7.S','Vector_Table.s':'Vector_Table.S','linker_flash_s32k344.ld':'S32K344_FLASH.ld'}
RTD_DRIVERS=('Dio','Rte')
RTD_SOURCES={
    'Drivers/RTD/Dio/src/Siul2_Dio_Ip.c': 'Dio_TS_*/src/Siul2_Dio_Ip.c',
    'Drivers/RTD/Rte/src/SchM_Dio.c': 'Rte_TS_*/src/SchM_Dio.c',
}
RTD_DIRS={
    'Drivers/RTD/BaseNXP/include': 'BaseNXP_TS_*/include/',
    'Drivers/RTD/BaseNXP/header': 'BaseNXP_TS_*/header/',
    'Drivers/RTD/Dio/include': 'Dio_TS_*/include/',
    'Drivers/RTD/Rte/include': 'Rte_TS_*/include/',
}

def selected(p):return p.project_settings.get('generation_profile',SCAFFOLD)==PROFILE

def _rtd_match(name, pattern):
    from fnmatch import fnmatch
    return fnmatch(name, '*/RTD/' + pattern) or fnmatch(name, 'RTD/' + pattern) or fnmatch(name, pattern)


def vendor_assets(location, rtd=True):
    """Read the exact S32K344 demo assets and optionally required RTD drivers from a local RTD package."""
    base = Path(location).expanduser() if location else None
    if not base or not base.exists():
        raise ValueError('Select your local NXP RTD installation in Project Manager (required for NXP startup, linker and RTD drivers).')
    found = {}
    rtd = {}

    def accept(name, data, origin):
        leaf = Path(name).name
        if EXAMPLE in name and leaf in ASSETS:
            found.setdefault(leaf, (data, origin))
        for target, pattern in RTD_SOURCES.items():
            if _rtd_match(name, pattern):
                rtd.setdefault(target, (data, origin))
        for target_dir, pattern in RTD_DIRS.items():
            pat = pattern[:-1] if pattern.endswith('/') else pattern
            if _rtd_match(name, pat) or ('/RTD/' in name and pat.split('/')[-1] in name):
                # match files under directory pattern
                pass
        for target_dir, pattern in RTD_DIRS.items():
            # normalize: pattern like BaseNXP_TS_*/include/
            base_pat = pattern.rstrip('/')
            idx = name.find('/RTD/')
            rel = name[idx + 5:] if idx >= 0 else name
            if not rel.startswith(base_pat.split('*')[0]):
                continue
            # rel should look like BaseNXP_TS_.../include/foo.h
            parts = rel.split('/')
            want = base_pat.split('/')
            if len(parts) < len(want) + 1:
                continue
            ok = True
            for i, w in enumerate(want):
                from fnmatch import fnmatch
                if not fnmatch(parts[i], w):
                    ok = False
                    break
            if ok:
                tail = '/'.join(parts[len(want):])
                if tail:
                    rtd.setdefault(target_dir + '/' + tail, (data, origin))

    def scan_zip(zf, origin_prefix):
        for name in zf.namelist():
            if name.endswith('/'):
                continue
            if (EXAMPLE in name and Path(name).name in ASSETS) or '/RTD/' in name:
                accept(name, zf.read(name), origin_prefix + '!' + name)

    if base.is_dir():
        for leaf in ASSETS:
            for path in base.rglob(leaf):
                if EXAMPLE in str(path):
                    accept(str(path), path.read_bytes(), str(path))
        # Also scan extracted RTD dirs
        for path in base.rglob('*'):
            if path.is_file() and '/RTD/' in str(path).replace('\\', '/'):
                accept(str(path).replace('\\', '/'), path.read_bytes(), str(path))
        if len(found) != len(ASSETS) or not any(k.startswith('Drivers/RTD/Dio/src/') for k in rtd):
            for path in sorted(base.rglob('*')):
                if path.is_file() and (path.suffix == '.zip' or path.parent.name == 'binary' or zipfile.is_zipfile(path)):
                    try:
                        with zipfile.ZipFile(path) as z:
                            scan_zip(z, str(path))
                    except zipfile.BadZipFile:
                        pass
                    if len(found) == len(ASSETS) and any(k.startswith('Drivers/RTD/Dio/src/') for k in rtd):
                        break
    elif zipfile.is_zipfile(base):
        with zipfile.ZipFile(base) as z:
            scan_zip(z, str(base))

    if len(found) != len(ASSETS):
        raise ValueError('Local RTD package lacks the S32K344 Lpspi_Flexio demo startup/vector/linker files. Select the extracted RTD root or its update-site folder.')
    if rtd:
        missing = [t for t in RTD_SOURCES if t not in rtd]
        if missing:
            raise ValueError('Local RTD package lacks required RTD files: ' + ', '.join(missing))
    found['__rtd__'] = rtd if rtd else {}
    return found

def validate(p,check_vendor=True):
    if p.device!='S32K344':raise ValueError('The FRDM profile supports S32K344 only.')
    if not getattr(p.db,'complete',False):raise ValueError('Official IOMUX database required.')
    errors=[f'{pad}: {msg}' for pad,msg in p.issues()]+resources.validate(p)+middleware.validate(p)
    c=clockplan.DEFAULT|p.clock
    if c['source']!='FIRC' or c['firc']!=48 or any(c[k]!=clockplan.DEFAULT[k] for _,k,_ in clockplan.SYSTEM):
        errors.append('FRDM polling profile requires the FIRC 48 MHz clock profile (system dividers 1/2/4/2/2/2/2). PLL startup is not supported.')
    if any(c[k]!=v for k,v in clockplan.DEFAULT.items() if re.fullmatch(r'mux\d+_(src|div)',k)):
        errors.append('FRDM polling profile cannot apply modified peripheral clock muxes.')
    cfg=middleware.settings(p);spi=cfg['spi'] if cfg['enabled'] else ''
    if cfg['enabled'] and cfg['interface']=='user_defined':errors.append('FRDM polling profile requires its legacy SD-SPI port; use the generic scaffold for User-defined FatFs.')
    unsupported=active_modules(p)-{'GPIO',spi}
    if unsupported:errors.append('FRDM polling backend has no initialization for: '+', '.join(sorted(unsupported)))
    if p.irq or p.dma:errors.append('User NVIC/DMA configuration is not supported by the polling backend (SysTick is reserved for its timebase).')
    if not p.project_settings.get('generate_main',True):errors.append('The FRDM profile requires main() generation.')
    for module,opt in p.project_settings.get('init_options',{}).items():
        if module in active_modules(p) and not opt.get('generate',True):errors.append(module+': cannot exclude initialization in the FRDM profile.')
    for pad,name in p.assignments.items():
        r=p.db.routes[name]
        if pad in {'PTA4','PTA5','PTA10','PTC4','PTC5'}:errors.append(pad+': reset/debug pad is not supported by the FRDM polling backend.')
        if group(r) not in {'GPIO',spi}:errors.append(pad+': unsupported route '+r.logical_signal)
        opts=p.pin_options.get(pad,{})
        if opts.get('Initial level','Low') not in ('Low','High'):errors.append(pad+': unsupported initial level')
        if set(opts)-{'Direction','Pull','Initial level','Slew rate'}:errors.append(pad+': unsupported pin options')
        if opts.get('Direction','Input' if group(r)=='GPIO' else 'Alternate') not in (('Input','Output') if group(r)=='GPIO' else ('Alternate',)):
            errors.append(pad+': unsupported pin direction')
    if spi:
        for key,default in serialplan.SPI.items():
            if key!='Frequency (Hz)' and p.params.get(spi,{}).get(key,default)!=default:
                errors.append(f'{spi}: custom {key} is not supported by the SD polling port.')
        if set(p.params.get(spi,{}))-set(serialplan.SPI):errors.append(spi+': unsupported SPI parameters')
    if spi and spi not in {'LPSPI0','LPSPI1','LPSPI2','LPSPI3'}:errors.append('FRDM polling SD port currently supports LPSPI0..3.')
    if errors:raise ValueError('\n'.join(errors))
    writes(p) # Verify all selected pad masks/muxes before creating output.
    return vendor_assets(p.project_settings.get('rtd_path',''), rtd=True) if check_vendor else {}

def writes(p):
    result=[];masks=gpio_plan.pad_masks(p.device)
    for pad, name in sorted(p.assignments.items()):
        r = p.db.routes[name]
        s = gpio_plan.settings(p, pad)
        item = masks[pad]
        idx = item['index']
        regs = dict(r.registers)
        gpio = group(r) == 'GPIO'
        output = s['output'] if gpio else r.logical_signal.endswith(('_SCK', '_SOUT'))
        mask = ((1 << 21) | (1 << 19) | (1 << 13) | (1 << 11) | 15) & item['mask']
        mux = 0 if gpio else regs.get('SIUL_MSCR' + str(idx), 0)
        if mux & ~15:
            raise ValueError(pad + ': invalid output mux')
        value = (1 << 21 if output else 1 << 19) | mux
        pull = p.pin_options.get(pad, {}).get('Pull', 'None')
        if pull not in ('None', 'Up', 'Down'):
            raise ValueError(pad + ': unsupported pull')
        if pull != 'None':
            value |= 1 << 13
            value |= (1 << 11) if pull == 'Up' else 0
        slew = p.pin_options.get(pad, {}).get('Slew rate', 'Not specified')
        if slew != 'Not specified':
            if not output or slew not in ('Fastest', 'Slowest') or not item['mask'] & (1 << 14):
                raise ValueError(pad + ': unsupported slew')
            mask |= 1 << 14
            if slew == 'Slowest':
                value |= 1 << 14
        if value & ~item['mask']:
            raise ValueError(pad + ': unsupported pad configuration')
        if gpio and output:
            result.append(('byte', 0x40291300 + (idx ^ 3), 1, int(s['level'] == 'High')))
        for key, v in regs.items():
            if key.startswith('SIUL_IMCR'):
                i = int(key[9:])
                if not 512 <= i < 1024 or not 0 <= v <= 15:
                    raise ValueError(pad + ': invalid input mux')
                result.append(('word', 0x40290a40 + (i - 512) * 4, 15, v))
        result.append(('word', 0x40290240 + idx * 4, mask, value))
    return result

def generate(p,parent):
    from codegen import project_name,ARM_TOOLCHAIN,PRESETS
    assets=validate(p);base=project_name(p);parent=Path(parent);parent.mkdir(parents=True,exist_ok=True)
    dest=Path(tempfile.mkdtemp(prefix=base+'_generated_',dir=parent))
    try:
        for folder in ('Core/Inc', 'Core/Src', 'Core/Startup', 'docs', 'Drivers/NXP/Startup', 'generated/RTD'):
            (dest / folder).mkdir(parents=True)
        provenance = []
        rtd = assets.pop('__rtd__', {})
        for leaf, (data, origin) in assets.items():
            target = 'Drivers/NXP/Startup/' + ASSETS[leaf]
            # GCC 14 requires the branch target's Thumb type; NXP's sample omits it.
            emitted = data
            if leaf == 'startup_cm7.s':
                emitted = data.replace(b'_core_loop:', b'.type _core_loop, %function\n.thumb_func\n_core_loop:')
            if leaf == 'Vector_Table.s':
                emitted = data.replace(b'SVC_Handler+1', b'SVC_Handler')
            (dest / target).write_bytes(emitted)
            provenance.append({
                'path': target,
                'source': origin,
                'source_sha256': hashlib.sha256(data).hexdigest(),
                'sha256': hashlib.sha256(emitted).hexdigest(),
                'adaptation': (
                    'Thumb function annotation for GCC 14' if leaf == 'startup_cm7.s' else
                    'SVC vector uses the Thumb alias directly'
                ) if emitted != data else None,
            })
        for target, (data, origin) in sorted(rtd.items()):
            out = dest / target
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            provenance.append({
                'path': target,
                'source': origin,
                'source_sha256': hashlib.sha256(data).hexdigest(),
                'sha256': hashlib.sha256(data).hexdigest(),
                'adaptation': None,
            })
        template = paths.FIRMWARE / 's32k344'
        for name in ('DeviceDefinition.h','OsIf_ArchCfg.h','OsIf_Cfg.h','Siul2_Dio_Ip_Cfg.h','system.h'):
            shutil.copy2(template / 'generated' / name, dest / 'generated/RTD' / name)
        # Soc_Ips.h is NXP proprietary: taken from the user's RTD wizard_data.
        import nxp_wizard
        (dest / 'generated/RTD/Soc_Ips.h').write_bytes(
            nxp_wizard.load(p.project_settings.get('rtd_path', ''))['Soc_Ips.h'][0])
        cfg = middleware.settings(p)
        spi = int(cfg['spi'][-1]) if cfg['enabled'] else 0
        cs = gpio_plan.pad_masks(p.device)[cfg['cs']]['index'] if cfg['enabled'] else 0
        repl = {
            '@PIN_INIT@': '',
            '@SPI_BASE@': hex(0x40358000 + 0x4000 * spi),
            '@SPI_GATE@': str(22 + spi),
            '@KERNEL_HZ@': str(24000000 if spi == 0 else 12000000),
            '@CS_ADDR@': hex(0x40291300 + (cs ^ 3)),
            '@FATFS@': str(int(cfg['enabled'])),
        }
        lines = []
        for kind, addr, mask, value in writes(p):
            if kind == 'byte':
                lines.append(f'\tREG8(0x{addr:08X}u) = {value}u;')
            else:
                lines.append(
                    f'\tif (reg32_masked_write(0x{addr:08X}u, 0x{mask:08X}u, 0x{value:08X}u) != 0)\n'
                    f'\t\treturn -3;'
                )
        repl['@PIN_INIT@'] = '\n'.join(lines)
        templates = ['runtime.c', 'board.h', 'board.c', 'main.c']
        if cfg['enabled']:
            templates += ['board_spi.h', 'board_spi.c']
        for name in templates:
            text = (template / name).read_text()
            for k, v in repl.items():
                text = text.replace(k, v)
            out = dest / ('Core/Inc' if name.endswith('.h') else 'Core/Src') / name
            out.write_text(text)
        # Application support files for the FRDM profile.
        core_hz = round(clockplan.evaluate(p.clock, p.device)['CORE_CLK'] * 1e6)
        fatfs_enabled = bool(cfg['enabled'])
        (dest/'Core/Inc/main.h').write_text(
            '#ifndef S32CFG_MAIN_H\n#define S32CFG_MAIN_H\n'
            '#include "board.h"\n#include "mxconstants.h"\n#include "s32_assert.h"\n'
            '#include "s32k344_hal_conf.h"\n#include "s32k344_it.h"\n'
            '#include "s32k344_hal_msp.h"\n'
            'extern uint32_t SystemCoreClock;\nvoid SystemCoreClockUpdate(void);\n'
            'void Error_Handler(void);\nvoid MX_SystemClock_Config(void);\n'
            'void MX_GPIO_Init(void);\nvoid MX_CAN_Init(void);\n'
            'void MX_FatFs_Init(void);\nvoid S32CFG_Init(void);\n#endif\n')
        (dest/'Core/Inc/s32k344_it.h').write_text(appfiles.it_h())
        (dest/'Core/Inc/s32k344_hal_msp.h').write_text(appfiles.hal_msp_h())
        (dest/'Core/Inc/s32_assert.h').write_text(appfiles.assert_h())
        constants = []
        masks = gpio_plan.pad_masks(p.device)
        for pad, label in sorted(p.labels.items()):
            if pad not in masks or not label:
                continue
            port, _half, bit = appfiles.pad_parts(masks[pad]['index'])
            constants.append((label + '_GPIO_Port', port))
            constants.append((label + '_Pin', str(bit) + 'U'))
        (dest/'Core/Inc/mxconstants.h').write_text(appfiles.mxconstants_h(constants))
        modules = ['GPIO'] + (['LPSPI' + cfg['spi'][-1]] if fatfs_enabled else [])
        (dest/'Core/Inc/s32k344_hal_conf.h').write_text(
            appfiles.hal_conf_h(core_hz, modules, fatfs_enabled))
        # runtime.c owns SysTick for board_millis(); do not define it twice.
        (dest/'Core/Src/s32k344_it.c').write_text(
            appfiles.it_c(exclude={'SysTick_Handler'}))
        (dest/'Core/Src/s32k344_hal_msp.c').write_text(appfiles.hal_msp_c())
        (dest/'Core/Src/system_s32k344.c').write_text(
            appfiles.system_c(core_hz, system_init=False))
        vectors = assets['Vector_Table.s'][0].decode()
        symbols = set(re.findall(r'^\.long\s+([A-Za-z_]\w*)', vectors, re.M))
        symbols -= {'__Stack_dtcm_start', 'Reset_Handler', '_core_loop', 'SysTick_Handler'}
        aliases = '\n'.join(
            f'.weak {sym}\n.thumb_set {sym}, Default_Handler'
            for sym in sorted(symbols)
        )
        (dest / 'Core/Src/s32k344_it_handlers.S').write_text(
            '.syntax unified\n'
            '.thumb\n'
            '.text\n'
            '.thumb_func\n'
            '.global Default_Handler\n'
            'Default_Handler:\n'
            '\tcpsid i\n'
            '\tb .\n' +
            aliases + '\n'
        )
        cmake = (template / 'CMakeLists.txt').read_text().replace('@BASE@', base)
        # The template already compiles the RTD DIO/RTE sources and their headers.
        if cfg['enabled']:
            cmake = cmake.replace(
                'Core/Src/board.c',
                'Core/Src/board.c\n    Core/Src/board_spi.c',
            )
            middleware.emit(p, dest / 'Middlewares/FatFs')
            with (dest / 'Middlewares/FatFs/README.md').open('a') as f:
                f.write('\nThe complete FRDM project already implements and binds these callbacks in ../../Core/Src/board_spi.c. See its top-level README for startup and debug instructions.\n')
            mf = dest / 'Middlewares/FatFs/middleware_manifest.json'
            m = json.loads(mf.read_text())
            m['board_port_required'] = False
            m['board_port'] = 'Core/Src/board_spi.c'
            mf.write_text(json.dumps(m, indent=2) + '\n')
            cmake += '\nadd_subdirectory(Middlewares/FatFs)\ntarget_link_libraries(${PROJECT_NAME} PRIVATE s32_middleware)\n'
        (dest / 'CMakeLists.txt').write_text(cmake)
        (dest / 'arm-none-eabi.cmake').write_text(ARM_TOOLCHAIN)
        (dest/'CMakePresets.json').write_text(PRESETS.replace('@BASE@',base))
        p.export(dest);export_plan(p,dest);p.save(dest/'docs'/f'{base}.s32.json')
        rtd_manifest = {'release': '7.0.1', 'drivers': list(RTD_DRIVERS), 'files': provenance}
        (dest / 'rtd_manifest.json').write_text(json.dumps(rtd_manifest, indent=2) + '\n')
        report = {'device': p.device, 'backend': PROFILE, 'safe_scaffold': False, 'hardware_validated': False, 'metadata_only': [],
                  'vendor_assets': provenance, 'middleware': middleware.manifest(p) if cfg['enabled'] else None,
                  'rtd': {'release': '7.0.1', 'drivers': list(RTD_DRIVERS), 'generated_config': 'generated/RTD'},
                  'not_generated': ['PLL clock transitions', 'CAN/UART/I2C/ADC/WKPU/DMA drivers', 'FS26 external watchdog service', 'production validation'],
                  'debugger': 'Onboard OpenSDA; load ELF using its installed debug firmware and compatible S32DS probe connection'}
        if cfg['enabled']:report['middleware'].update(board_port_required=False,board_port='Core/Src/board_spi.c')
        (dest/'generation_report.json').write_text(json.dumps(report,indent=2)+'\n')
        (dest/'README.md').write_text((template/'README.md').read_text())
        import generation
        generation.finalize(dest,p,report)
        return dest,report
    except Exception:
        shutil.rmtree(dest);raise
