"""Generate an S32K3 project around a bounded CAN pinmux/CTRL1 backend.
The project skeleton (main, startup .s, linker .ld, include/, cmake/, Drivers/)
is a safe scaffold: no clock, watchdog, RAM/ECC, IRQ, DMA or bus initialization
and no register writes unless explicitly enabled with a measured PE clock.
Sources: S32K3XXRM rev11 pp.303, 309, 426–428, 440, 3126–3137, 3155–3160, 3201;
IOMUX tables: per-pad writable bits and SSS. Not an NXP RTD project.
"""
import paths
import json,re,shutil,tempfile
from pathlib import Path
from dataclasses import dataclass
import canplan,resources,clockplan,appfiles,gpio_plan
from config import group
from projectplan import export_plan,init_order,active_modules

@dataclass(frozen=True)
class Write:
    addr:int; mask:int; value:int

SIUL=0x40290000

def pin_writes(p,route,masks):
    pad=route.pin; sig=route.logical_signal; item=masks.get(pad)
    if not item:raise ValueError(f'{pad}: missing pad writable-bit mask')
    if not re.fullmatch(r'CAN\d+_(RX|TX)',sig):raise ValueError(f'{sig}: not supported by CAN code backend')
    # No automatic use of reset/debug signals. Routing over these pins requires explicit hardware design.
    if pad in {'PTA4','PTA5','PTA10','PTC4','PTC5'}:raise ValueError(f'{pad}: reset/debug pad, generator refuses automatic configuration')
    rx=sig.endswith('_RX'); idx=item['index']; regs=dict(route.registers); mscr=f'SIUL_MSCR{idx}'
    mux=0 if rx else regs.get(mscr)
    if mux is None or mux&~15:raise ValueError(f'{sig}: missing or invalid output mux')
    opts=p.pin_options.get(pad,{})
    if opts.get('Direction','Alternate')!='Alternate':raise ValueError(f'{pad}: CAN requires Alternate direction')
    pull=opts.get('Pull','None')
    if pull not in ('None','Up','Down'):raise ValueError(f'{pad}: invalid pull setting')
    mask=(1<<21)|(1<<19)|(1<<13)|(1<<11)|(item['mask']&15)
    value=(1<<19 if rx else 1<<21)|mux
    if pull!='None':value|=1<<13;value|=(1<<11) if pull=='Up' else 0
    slew=opts.get('Slew rate','Not specified')
    if slew!='Not specified':
        if rx or slew not in ('Fastest','Slowest') or not item['mask'] & (1<<14):raise ValueError(f'{pad}: unsupported CAN slew rate setting')
        mask|=1<<14
        if slew=='Slowest':value|=1<<14
    if value & ~item['mask']:raise ValueError(f'{pad}: requested configuration has unsupported bits')
    mask &= item['mask'];addr=SIUL+0x240+idx*4
    writes=[]
    if rx:
        im=[(int(k.removeprefix('SIUL_IMCR')),v) for k,v in regs.items() if re.fullmatch(r'SIUL_IMCR\d+',k)]
        if len(im)!=1 or not 512<=im[0][0]<1024 or not 0<=im[0][1]<=15:raise ValueError(f'{sig}: missing or ambiguous IMCR')
        writes.append(Write(SIUL+0xA40+(im[0][0]-512)*4,15,im[0][1]))
    writes.append(Write(addr,mask,value));return writes

def collect(p):
    from nxpdb import DEVICES
    if p.device not in DEVICES:
        raise ValueError('Imported MCU: pin configuration only; no verified firmware backend for '+p.device)
    import middleware,boardgen,customgen,rtdcan,rtdgen
    if customgen.selected(p):
        customgen.validate(p)
        return [],[]
    if boardgen.selected(p):
        boardgen.validate(p)
        return [],[]
    if p.project_settings.get('generation_profile',boardgen.SCAFFOLD)==rtdgen.PROFILE:
        return [],[]
    if p.project_settings.get('generation_profile',boardgen.SCAFFOLD) not in (boardgen.SCAFFOLD,rtdcan.PROFILE):raise ValueError('Unknown generation profile')
    if middleware.settings(p)['enabled']:
        errors=middleware.validate(p)
        if errors:raise ValueError('\n'.join(errors))
    if not getattr(p.db,'complete',False) or not hasattr(p.db,'physical'):raise ValueError('Official IOMUX database required')
    errs=[f'{pin}: {msg}' for pin,msg in p.issues()]+resources.validate(p)
    if errs:raise ValueError('\n'.join(errs))
    masks=json.loads((paths.DATABASE/f'{p.device}-padmask.json').read_text())
    all_active=active_modules(p);all_can=[x for x in init_order(p) if x in all_active and re.fullmatch(r'CAN\d+',x)];out=[];skipped=[]
    for per in sorted(all_active-set(all_can)):skipped.append(f'{per}: no C backend; metadata only')
    if p.dma:skipped.append('DMA: no C backend; metadata only')
    if p.irq:skipped.append('NVIC: no C backend; metadata only')
    for per in all_can:
        if not p.project_settings.get('init_options',{}).get(per,{}).get('generate',True):skipped.append(per+': generation disabled');continue
        if p.modes.get(per,'Disabled')=='Disabled':raise ValueError(f'{per}: activate peripheral before generation')
        d=canplan.plan(p,per);t=canplan.Timing(*(d[k] for k in ('prescaler','tseg1','tseg2','sjw')))
        if d['protocol']!='Classical CAN' or d['fifo']!='Disabled' or d['dma'] or d['interrupt']:
            raise ValueError(f'{per}: backend supports Classical CAN without FIFO/interrupt/DMA; disable unsupported settings or exclude this module in Advanced Settings')
        if not t.valid() or d['clock_hz']<=0 or abs(t.bitrate(d['clock_hz'])/d['target']-1)>0.005:raise ValueError(f'{per}: resolve bit timing before generation (target tolerance 0.5%)')
        mask,val=canplan.ctrl1(t,d);routes={}
        for n in p.assignments.values():
            r=p.db.routes[n]
            if group(r)==per:routes[r.logical_signal]=r
        if set(routes)!={per+'_RX',per+'_TX'}:raise ValueError(f'{per}: exactly one RX and TX required')
        writes=pin_writes(p,routes[per+'_RX'],masks)+pin_writes(p,routes[per+'_TX'],masks)
        index=int(per[3:]);base=0x40304000+0x4000*index
        out.append(dict(name=per,base=base,clock=d['clock_hz'],bitrate=t.bitrate(d['clock_hz']),sample=t.sample,mask=mask,value=val,enh=canplan.capabilities(p.device,per)[1],writes=writes))
    if not out and not middleware.settings(p)['enabled']:raise ValueError('Activate at least one supported Classical CAN controller to generate C code')
    return out,skipped

HEADER='''/* Generated configuration API. No startup, clocks, RAM/ECC, or bus activation. */
#ifndef S32_GENERATED_H
#define S32_GENERATED_H
#include <stdint.h>
#include <stddef.h>
typedef uint32_t (*S32_Read32)(void *ctx, uintptr_t address);
typedef void (*S32_Write32)(void *ctx, uintptr_t address, uint32_t value);
typedef struct { void *context; S32_Read32 read32; S32_Write32 write32; } S32_RegIo;
typedef enum { S32_CFG_OK=0, S32_CFG_ARGUMENT=-1, S32_CFG_CLOCK=-2, S32_CFG_MODE=-3, S32_CFG_READBACK=-4 } S32_ConfigStatus;
typedef struct { const char *name; uintptr_t base; uint32_t pe_hz; uint32_t ctrl1_mask; uint32_t ctrl1_value; } S32_CanInfo;
extern const S32_CanInfo s32_can_info[];
extern const size_t s32_can_count;
/* Caller owns pins and controller, establishes clocks, disables transceiver, and enters Freeze.
 * measured_pe_hz must describe the actual configured PE clock (not just a desired clock).
 * Call before starting CAN; function leaves Freeze mode unchanged.
 * Does not initialize message RAM, IRQ, DMA, filters, transceiver, or any other peripheral.
 * On a readback failure, some writes may already have happened; keep bus disabled. */
S32_ConfigStatus S32_ConfigureCan(const S32_RegIo *io, size_t index, uint32_t measured_pe_hz);
/* Optional physical MMIO adapter; use only on the intended device after board validation. */
S32_RegIo S32_Mmio(void);
#endif
'''
RUNTIME='''
static uint32_t mmio_read(void *ctx, uintptr_t a) { (void)ctx; return *(volatile uint32_t *)a; }
static void mmio_write(void *ctx, uintptr_t a, uint32_t v) { (void)ctx; *(volatile uint32_t *)a=v; }
S32_RegIo S32_Mmio(void) { S32_RegIo io={0, mmio_read, mmio_write}; return io; }
static int masked_write(const S32_RegIo *io, uintptr_t a, uint32_t mask, uint32_t val) {
    uint32_t old=io->read32(io->context,a);
    io->write32(io->context,a,(old & ~mask) | (val & mask));
    return (io->read32(io->context,a) & mask)==(val & mask);
}
S32_ConfigStatus S32_ConfigureCan(const S32_RegIo *io, size_t i, uint32_t measured_pe_hz) {
    if (!io || !io->read32 || !io->write32 || i>=s32_can_count) return S32_CFG_ARGUMENT;
    const S32_CanInfo *c=&s32_can_info[i];
    if (measured_pe_hz!=c->pe_hz) return S32_CFG_CLOCK;
    /* MCR: must be enabled, FRZACK asserted, classical, no legacy FIFO or DMA. */
    uint32_t mcr=io->read32(io->context,c->base);
    if (!(mcr & (1u<<24)) || (mcr & ((1u<<31)|(1u<<29)|(1u<<15)|(1u<<11)))) return S32_CFG_MODE;
    /* CTRL2.BTE and CBT.BTF must both be zero for CTRL1 timing. */
    if ((io->read32(io->context,c->base+0x34u)&(1u<<13)) ||
        (io->read32(io->context,c->base+0x50u)&(1u<<31))) return S32_CFG_MODE;
    if (plans[i].enhanced && (io->read32(io->context,c->base+0xC0Cu)&(1u<<31))) return S32_CFG_MODE;
    for (size_t j=0;j<plans[i].count;++j) {
        const RegWrite *w=&plans[i].writes[j];
        if (!masked_write(io,w->addr,w->mask,w->value)) return S32_CFG_READBACK;
    }
    if (!masked_write(io,c->base+4u,c->ctrl1_mask,c->ctrl1_value)) return S32_CFG_READBACK;
    return S32_CFG_OK;
}
'''

def u(v):return f'0x{v:08X}u'

# Physical memories used only by the scaffold linker script. They are documented
# estimates (S32K3xx data sheet), not a validated RTD memory map.
MEMORY={'S32K344':(0x400000,0x80000),'S32K358':(0x800000,0x120000)}

def project_name(p):
    return re.sub(r'[^A-Za-z0-9_-]+','_',p.name).strip('_')[:60] or 'S32Project'

def ld_size(n):
    for unit,div in (('M',1<<20),('K',1<<10)):
        if n%div==0:return f'{n//div}{unit}'
    return str(n)

TOP_CMAKE='''cmake_minimum_required(VERSION 3.22)

# Generated once by MCU Configuration Studio; safe to edit. Re-generation always
# creates a new folder, so user changes here are never overwritten.
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE "Debug")
endif()

set(CMAKE_PROJECT_NAME @BASE@)
project(${CMAKE_PROJECT_NAME} C ASM)
enable_language(C ASM)
set(CMAKE_EXPORT_COMPILE_COMMANDS TRUE)
message("Build type: " ${CMAKE_BUILD_TYPE})

# Safe by default: generated register writes are compiled out until a measured
# clock is supplied and the board has been validated independently.
option(S32_APPLY_CONFIGURATION "Enable generated CAN register writes (UNSAFE until board validation)" OFF)
set(S32_MEASURED_PE_HZ "" CACHE STRING "Measured FlexCAN PE clock in Hz (required with S32_APPLY_CONFIGURATION)")

add_executable(${CMAKE_PROJECT_NAME})
add_subdirectory(cmake/s32configstudio)
target_link_libraries(${CMAKE_PROJECT_NAME} PRIVATE s32configstudio)
'''

SUB_CMAKE='''cmake_minimum_required(VERSION 3.22)
# Generated build description for the safe scaffold and the CAN backend.
enable_language(C ASM)

set(MX_Defines_Syms
    @DEVICE@
)

set(MX_Include_Dirs
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Inc
)

set(MX_Application_Src
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/main.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/s32k344_it.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/s32k344_hal_msp.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/system_@DEVICE_LOWER@.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/s32_generated.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/syscalls.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/sysmem.c
    ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Startup/@STARTUP@
)

add_library(s32configstudio INTERFACE)
target_include_directories(s32configstudio INTERFACE ${MX_Include_Dirs})
target_compile_definitions(s32configstudio INTERFACE ${MX_Defines_Syms})
target_sources(${CMAKE_PROJECT_NAME} PRIVATE ${MX_Application_Src})
target_link_libraries(${CMAKE_PROJECT_NAME} PRIVATE s32configstudio)

if(S32_APPLY_CONFIGURATION)
    if(NOT S32_MEASURED_PE_HZ MATCHES "^[0-9]+$")
        message(FATAL_ERROR "Set -DS32_MEASURED_PE_HZ=<measured Hz> before enabling S32_APPLY_CONFIGURATION")
    endif()
    target_compile_definitions(${CMAKE_PROJECT_NAME} PRIVATE S32_APPLY_CONFIGURATION S32_MEASURED_PE_HZ=${S32_MEASURED_PE_HZ})
endif()

target_link_options(${CMAKE_PROJECT_NAME} PRIVATE
    -nostartfiles -nostdlib -Wl,--gc-sections
    -Wl,-T,${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/@LINKER@
)
set_target_properties(${CMAKE_PROJECT_NAME} PROPERTIES
    OUTPUT_NAME "@BASE@"
    ADDITIONAL_CLEAN_FILES ${CMAKE_PROJECT_NAME}.map
)
'''

ARM_TOOLCHAIN='''set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_C_COMPILER arm-none-eabi-gcc)
set(CMAKE_ASM_COMPILER arm-none-eabi-gcc)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
set(CMAKE_C_FLAGS_INIT "-mcpu=cortex-m7 -mthumb -ffreestanding -fno-builtin")
set(CMAKE_ASM_FLAGS_INIT "-mcpu=cortex-m7 -mthumb")
'''

PRESETS='''{
    "version": 3,
    "configurePresets": [
        {
            "name": "default",
            "hidden": true,
            "generator": "Ninja",
            "binaryDir": "${sourceDir}/build/${presetName}",
            "toolchainFile": "${sourceDir}/arm-none-eabi.cmake",
            "cacheVariables": {}
        },
        {
            "name": "Debug",
            "inherits": "default",
            "cacheVariables": { "CMAKE_BUILD_TYPE": "Debug" }
        },
        {
            "name": "Release",
            "inherits": "default",
            "cacheVariables": { "CMAKE_BUILD_TYPE": "Release" }
        }
    ],
    "buildPresets": [
        { "name": "Debug", "configurePreset": "Debug" },
        { "name": "Release", "configurePreset": "Release" }
    ]
}
'''

MAIN_H='''/* Generated application header. Safe scaffold: no hardware initialization. */
#ifndef S32_MAIN_H
#define S32_MAIN_H
#include <stdint.h>
#include "mxconstants.h"
#include "s32_assert.h"
#include "s32k344_hal_conf.h"
#include "s32k344_it.h"
#include "s32k344_hal_msp.h"
/* Planned CORE_CLK value from the clock graph; not measured and not programmed. */
extern uint32_t SystemCoreClock;
void SystemInit(void);
void SystemCoreClockUpdate(void);
void Error_Handler(void);
void MX_SystemClock_Config(void);
void MX_GPIO_Init(void);
void MX_CAN_Init(void);
void MX_FatFs_Init(void);
void S32CFG_Init(void);
#endif
'''

MAIN_C='''/* Generated safe scaffold, not production firmware.
 * No clock, PLL, watchdog, RAM/ECC, pin or transceiver initialization is done.
 * Generated CAN register writes are compiled out unless S32_APPLY_CONFIGURATION
 * is enabled AND S32_MEASURED_PE_HZ is supplied by the integrator. */
#include "main.h"
#include "s32_generated.h"

/* Planned FlexCAN PE clocks from the clock graph (Hz): @CLOCKS@
 * These are estimates. Replace them with measured clocks before enabling writes. */
void Error_Handler(void)
{
    /* USER CODE BEGIN Error_Handler_Debug */
    __asm volatile("cpsid i" ::: "memory");
    while (1) {
    }
    /* USER CODE END Error_Handler_Debug */
}

void MX_SystemClock_Config(void)
{
    /* USER CODE BEGIN MX_SystemClock_Config_0 */
    /* USER CODE END MX_SystemClock_Config_0 */
    /* The generated startup already calls SystemInit(); this scaffold programs no clock. */
    /* USER CODE BEGIN MX_SystemClock_Config_1 */
    /* USER CODE END MX_SystemClock_Config_1 */
}

void MX_GPIO_Init(void)
{
    /* USER CODE BEGIN MX_GPIO_Init_0 */
    /* USER CODE END MX_GPIO_Init_0 */
    /* Pads are untouched in the safe scaffold. */
    /* USER CODE BEGIN MX_GPIO_Init_1 */
    /* USER CODE END MX_GPIO_Init_1 */
}

void MX_CAN_Init(void)
{
    /* USER CODE BEGIN MX_CAN_Init_0 */
    /* USER CODE END MX_CAN_Init_0 */
#ifdef S32_APPLY_CONFIGURATION
#ifndef S32_MEASURED_PE_HZ
#error "Set -DS32_MEASURED_PE_HZ=<measured Hz> before enabling S32_APPLY_CONFIGURATION"
#endif
    S32_RegIo io = S32_Mmio();
    for (size_t i = 0; i < s32_can_count; ++i) {
        (void)S32_ConfigureCan(&io, i, (uint32_t)S32_MEASURED_PE_HZ);
    }
#endif
    /* USER CODE BEGIN MX_CAN_Init_1 */
    /* USER CODE END MX_CAN_Init_1 */
}

void MX_FatFs_Init(void)
{
    /* USER CODE BEGIN MX_FatFs_Init_0 */
    /* USER CODE END MX_FatFs_Init_0 */
    /* FatFs sources may be linked, but this scaffold never mounts a volume. */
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
    /* USER CODE BEGIN WHILE */
    for (;;) { /* safe halt: no peripherals enabled by this scaffold */ }
    /* USER CODE END WHILE */
}
'''

SYSTEM_C = ('#include "main.h"\n'
            '/* Planned CORE_CLK from the clock graph, in Hz. Not measured and not programmed. */\n'
            + appfiles.system_c('@CORE_HZ@u', system_init=True))

STARTUP_S='''/* Generated safe scaffold for @DEVICE@ (Cortex-M7).
 * Only sets the stack, copies .data, clears .bss, calls SystemInit() (empty)
 * and main(). No hardware register is touched. Replace with the NXP RTD
 * startup system for production, including watchdog, clocks and RAM/ECC init. */
    .syntax unified
    .cpu cortex-m7
    .fpu fpv5-d16
    .thumb

    .section .isr_vector,"a",%progbits
    .align 2
    .global __isr_vector
    .type __isr_vector, %object
__isr_vector:
    .word __StackTop
    .word Reset_Handler
    .word NMI_Handler
    .word HardFault_Handler
    .word MemManage_Handler
    .word BusFault_Handler
    .word UsageFault_Handler
    .word 0
    .word 0
    .word 0
    .word 0
    .word SVC_Handler
    .word DebugMon_Handler
    .word 0
    .word PendSV_Handler
    .word SysTick_Handler
    .rept 256
    .word Default_Handler
    .endr
    .size __isr_vector, . - __isr_vector

    .section .text.Reset_Handler,"ax",%progbits
    .global Reset_Handler
    .type Reset_Handler, %function
Reset_Handler:
    ldr r0, =__StackTop
    mov sp, r0
    ldr r1, =__si_data
    ldr r2, =__ei_data
    ldr r3, =__si_data_load
1:
    cmp r1, r2
    bcs 2f
    ldr r4, [r3]
    str r4, [r1]
    adds r1, r1, #4
    adds r3, r3, #4
    b 1b
2:
    ldr r1, =__si_bss
    ldr r2, =__ei_bss
    movs r3, #0
3:
    cmp r1, r2
    bcs 4f
    str r3, [r1]
    adds r1, r1, #4
    b 3b
4:
    bl SystemInit
    bl main
SafeHalt:
    b SafeHalt
    .size Reset_Handler, . - Reset_Handler

    .section .text.Default_Handler,"ax",%progbits
    .global Default_Handler
    .type Default_Handler, %function
Default_Handler:
    b Default_Handler
    .size Default_Handler, . - Default_Handler

    .macro DEFAULT name
    .weak \\name
    .thumb_set \\name, Default_Handler
    .endm
    DEFAULT NMI_Handler
    DEFAULT HardFault_Handler
    DEFAULT MemManage_Handler
    DEFAULT BusFault_Handler
    DEFAULT UsageFault_Handler
    DEFAULT SVC_Handler
    DEFAULT DebugMon_Handler
    DEFAULT PendSV_Handler
    DEFAULT SysTick_Handler
'''

LINKER_LD='''/* Generated scaffold linker script for @DEVICE@.
 * FLASH/RAM sizes and the RAM origin are documented estimates: verify them,
 * TCM/AIPS mapping, ECC and stack placement against the selected RTD version
 * before using this on hardware. */
ENTRY(Reset_Handler)
MEMORY
{
  FLASH (rx)  : ORIGIN = 0x00000000, LENGTH = @FLASH@
  RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = @RAM@
}
__StackTop = ORIGIN(RAM) + LENGTH(RAM);
_Min_Stack_Size = 0x800;
SECTIONS
{
  .isr_vector : { . = ALIGN(4); KEEP(*(.isr_vector)) . = ALIGN(4); } > FLASH
  .text : { . = ALIGN(4); *(.text .text*) *(.rodata .rodata*) KEEP(*(.init)) KEEP(*(.fini)) . = ALIGN(4); } > FLASH
  __si_data_load = LOADADDR(.data);
  .data : { . = ALIGN(4); __si_data = .; *(.data .data*) . = ALIGN(4); __ei_data = .; } > RAM AT > FLASH
  .bss (NOLOAD) : { . = ALIGN(4); __si_bss = .; *(.bss .bss*) *(COMMON) . = ALIGN(4); __ei_bss = .; } > RAM
  _end_ = .;
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) }
}
ASSERT(_end_ <= __StackTop - _Min_Stack_Size, "RAM overflow in generated scaffold")
'''

SYSCALLS_C='''/* Minimal stubs. The scaffold links with -nostdlib; no libc is required. */
#include <stdint.h>
void _exit(int status) { (void)status; for (;;) {} }
int _write(int fd, const void *buf, unsigned int len) { (void)fd; (void)buf; return (int)len; }
int _read(int fd, void *buf, unsigned int len) { (void)fd; (void)buf; (void)len; return 0; }
int _close(int fd) { (void)fd; return -1; }
int _fstat(int fd, void *st) { (void)fd; (void)st; return 0; }
int _isatty(int fd) { (void)fd; return 0; }
int _lseek(int fd, int off, int whence) { (void)fd; (void)off; (void)whence; return -1; }
int _kill(int pid, int sig) { (void)pid; (void)sig; return -1; }
int _getpid(void) { return 1; }
'''

SYSMEM_C='''/* No dynamic allocation in the safe scaffold: _sbrk always fails. */
#include <stdint.h>
void *_sbrk(intptr_t increment) { (void)increment; return (void *)0; }
'''

DRIVERS_README='''# Drivers (intentionally empty)

This generated scaffold does **not** bundle NXP RTD, CMSIS device headers or
HAL sources: they are device/version specific and licensed separately.
Obtain the exact RTD/CMSIS pack for @DEVICE@ from NXP and place it here, then
replace the scaffold startup/linker with the RTD equivalents for production.
The directories below are placeholders for that integration.
'''

DOCS_README='''# Project configuration

`@BASE@.s32.json` is the full editable Studio project configuration (modes,
parameters, clocks, pin options, locks and routing). Open it again in MCU Configuration Studio to regenerate
or inspect the exact decisions behind this output.
'''

GENERATED_README='''# Generated S32K3 project — safe scaffold

| Path | Content |
|---|---|
| `src/main.c` | Application entry point. Writes no register unless `S32_APPLY_CONFIGURATION` is enabled. |
| `src/system_@DEVICE_LOWER@.c` | `SystemCoreClock` value and empty `SystemInit()`. No hardware setup. |
| `src/@STARTUP@` | Cortex-M7 vector table, stack, `.data`/`.bss`, then `main()`. No hardware setup. |
| `src/@LINKER@` | Scaffold FLASH/RAM layout. Verify against the RTD memory map. |
| `src/s32_generated.c`, `include/s32_generated.h` | Bounded Classical CAN pinmux + CTRL1 backend. |
| `include/main.h` | Minimal application header. |
| `cmake/s32configstudio/CMakeLists.txt` | Generated sources, includes, defines and link options. |
| `docs/@BASE@.s32.json` | Full, editable Studio project configuration. |
| `pinout.csv`, `pinout.s32.json`, `pinout_manifest.h`, `initialization_plan.json` | Exported routing metadata. |
| `generation_report.json` | Controllers, writes, skipped modules and explicit limitations. |
| `Drivers/` | Placeholders: supply the NXP RTD/CMSIS pack yourself. |

## Safety scope

This is **not** production firmware and **not** an NXP RTD project. By default
`main()` only halts: no clock/PLL, watchdog, RAM/ECC, transceiver, IRQ, DMA or
FlexCAN message RAM is initialized. The generated CAN backend writes only the
selected RX/TX SIUL2 pins and Classical CAN CTRL1 fields, and only when the
caller supplies the **measured** PE clock. Never enable writes on a live bus or
on hardware controlling contactors without independent board validation.

## Build (ARM toolchain)

```sh
arm-none-eabi-gcc --version          # toolchain must be on PATH
cmake --preset Debug
cmake --build --preset Debug
# or, without presets:
cmake -S . -B build-arm -DCMAKE_TOOLCHAIN_FILE=arm-none-eabi.cmake
cmake --build build-arm
```

## Enabling the generated CAN configuration (after validation)

```sh
cmake -S . -B build-arm -DCMAKE_TOOLCHAIN_FILE=arm-none-eabi.cmake \\
  -DS32_APPLY_CONFIGURATION=ON -DS32_MEASURED_PE_HZ=48000000
cmake --build build-arm
```

Ensure FlexCAN is enabled in Freeze mode, Classical mode, FIFO/DMA off, with
CTRL2.BTE and CBT.BTF clear, and keep the transceiver disabled until the board
is ready. Do not mix these register writes with an active RTD driver. The
function checks state, clock and readback; it does not release Freeze.

All unsupported modules are exported as metadata only: see
`generation_report.json`. New output folders are always created; existing
application files are never modified.
'''

def generate(p,parent):
    import middleware,boardgen,customgen
    if customgen.selected(p):return customgen.generate(p,parent)
    if boardgen.selected(p):return boardgen.generate(p,parent)
    plans,skipped=collect(p); parent=Path(parent);parent.mkdir(parents=True,exist_ok=True)
    base=project_name(p);device=p.device;lower=device.lower()
    startup=f'startup_{device}.s';linker=f'{device}_FLASH.ld';system=f'system_{lower}.c'
    flash,ram=MEMORY.get(device,MEMORY['S32K344'])
    core_hz=round(clockplan.evaluate(p.clock,device)['CORE_CLK']*1e6)
    clocks=', '.join(f'{c["name"]}={c["clock"]}' for c in plans)
    token={'@BASE@':base,'@DEVICE@':device,'@DEVICE_LOWER@':lower,'@STARTUP@':startup,
           '@LINKER@':linker,'@FLASH@':ld_size(flash),'@RAM@':ld_size(ram),
           '@CORE_HZ@':str(core_hz),'@CLOCKS@':clocks}
    dest=Path(tempfile.mkdtemp(prefix=base+'_generated_',dir=parent))
    def put(rel,text):
        for k,v in token.items():text=text.replace(k,v)
        (dest/rel).write_text(text)
    try:
        for d in ('Core/Inc','Core/Src','Core/Startup','cmake/s32configstudio','docs','Drivers/CMSIS/Include',
                  f'Drivers/CMSIS/Device/NXP/{device}/Include','Drivers/RTD'):
            (dest/d).mkdir(parents=True,exist_ok=True)
        put('Core/Inc/s32_generated.h',HEADER)
        src=['#include "s32_generated.h"','typedef struct { uintptr_t addr; uint32_t mask, value; } RegWrite;','typedef struct { const RegWrite *writes; size_t count; unsigned enhanced; } CanPlan;']
        for i,c in enumerate(plans):
            src.append(f'static const RegWrite pins_{i}[] = {{')
            src.extend(f'    {{{u(w.addr)}, {u(w.mask)}, {u(w.value)}}},' for w in c['writes']);src.append('};')
        src.append('const S32_CanInfo s32_can_info[] = {')
        src.extend(f'    {{"{c["name"]}", {u(c["base"])}, {c["clock"]}u, {u(c["mask"])}, {u(c["value"])}}},' for c in plans)
        if not plans:src.append('    {0,0,0,0,0},')
        src.extend(['};',f'const size_t s32_can_count={len(plans)}u;','static const CanPlan plans[] = {'])
        src.extend(f'    {{pins_{i}, sizeof(pins_{i})/sizeof(pins_{i}[0]), {int(c["enh"])}u}},' for i,c in enumerate(plans))
        if not plans:src.append('    {0,0,0},')
        src.extend(['};',RUNTIME]);put('Core/Src/s32_generated.c','\n'.join(src)+'\n')
        put('Core/Inc/main.h',MAIN_H);put('Core/Src/main.c',MAIN_C);put(f'Core/Src/{system}',SYSTEM_C)
        put(f'Core/Startup/{startup}',STARTUP_S);put(f'Core/Src/{linker}',LINKER_LD)
        put('Core/Src/syscalls.c',SYSCALLS_C);put('Core/Src/sysmem.c',SYSMEM_C)
        put('Core/Inc/s32k344_it.h',appfiles.it_h())
        put('Core/Inc/s32k344_hal_msp.h',appfiles.hal_msp_h())
        put('Core/Inc/s32_assert.h',appfiles.assert_h())
        constants=[]
        masks=gpio_plan.pad_masks(device)
        for pad,label in sorted(p.labels.items()):
            if pad not in masks or not label:continue
            port,_half,bit=appfiles.pad_parts(masks[pad]['index'])
            constants.append((label+'_GPIO_Port',port))
            constants.append((label+'_Pin',str(bit)+'U'))
        put('Core/Inc/mxconstants.h',appfiles.mxconstants_h(constants))
        put('Core/Inc/s32k344_hal_conf.h',appfiles.hal_conf_h('@CORE_HZ@u',[c['name'] for c in plans],middleware.settings(p)['enabled']))
        put('Core/Src/s32k344_it.c',appfiles.it_c())
        put('Core/Src/s32k344_hal_msp.c',appfiles.hal_msp_c())
        put('CMakeLists.txt',TOP_CMAKE);put('cmake/s32configstudio/CMakeLists.txt',SUB_CMAKE)
        put('arm-none-eabi.cmake',ARM_TOOLCHAIN);put('CMakePresets.json',PRESETS)
        put('Drivers/README.md',DRIVERS_README);put('docs/README.md',DOCS_README)
        p.export(dest);export_plan(p,dest);p.save(dest/'docs'/f'{base}.s32.json')
        report={'device':device,'backend':'Classical CAN pinmux and CTRL1 only','controllers':[{**{k:v for k,v in c.items() if k!='writes'},'writes':[w.__dict__ for w in c['writes']]} for c in plans],'metadata_only':skipped,'clock_warnings':clockplan.warnings(p.clock,device),'safe_scaffold':True,'structure':{'sources':'Core/Src','includes':'Core/Inc','startup':f'Core/Startup/{startup}','linker':f'Core/Src/{linker}','project_config':f'docs/{base}.s32.json'},'not_generated':['clock startup','FlexCAN RAM/ECC and message buffers','IRQ/DMA','transceiver','RTD/CMSIS drivers','watchdog and board bring-up','hardware-validated startup/linker']}
        (dest/'generation_report.json').write_text(json.dumps(report,indent=2)+'\n')
        put('README.md',GENERATED_README)
        if middleware.settings(p)['enabled']:
            module=dest/'Middlewares/FatFs'
            module.mkdir(parents=True, exist_ok=True)
            middleware.emit(p,module)
            c=middleware.settings(p)
            # Move middleware files into the project layout.
            for name in ('user_diskio.c','sd_spi.c'):
                srcp=module/'Core/Src'/name
                tgt=dest/'Core/Src'/name
                if srcp.exists():
                    tgt.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(srcp),tgt)
            for name in ('user_diskio.h','ffconf.h','sd_spi.h','middleware_config.h'):
                srcp=module/'Core/Inc'/name
                tgt=dest/'Core/Inc'/name
                if srcp.exists():
                    tgt.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(srcp),tgt)
            fatfs_src=dest/'Middlewares/Third_Party/FatFs/source'
            fatfs_src.mkdir(parents=True, exist_ok=True)
            for name in ('ff.c','ff.h','diskio.h','ffunicode.c'):
                srcp=module/'Middlewares/Third_Party/FatFs/source'/name
                tgt=fatfs_src/name
                if srcp.exists():
                    shutil.move(str(srcp),tgt)
            # Clean up empty module staging dirs.
            for sub in ('Core/Src','Core/Inc','Core','Middlewares/Third_Party/FatFs/source','Middlewares/Third_Party/FatFs','Middlewares/Third_Party','Middlewares'):
                d=module/sub
                if d.exists() and d.is_dir():
                    try: d.rmdir()
                    except OSError: pass
            if c['interface']=='user_defined':
                srcs='../../Middlewares/Third_Party/FatFs/source/ff.c ../../Core/Src/user_diskio.c'+(' ../../Middlewares/Third_Party/FatFs/source/ffunicode.c' if c['long_names'] else '')
            else:
                srcs='../../Middlewares/Third_Party/FatFs/source/ff.c ../../Core/Src/sd_spi.c'+(' ../../Middlewares/Third_Party/FatFs/source/ffunicode.c' if c['long_names'] else '')
            (module/'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.22)\nproject(s32_middleware C)\nadd_library(s32_middleware STATIC '+srcs+')\ntarget_include_directories(s32_middleware PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Inc ${CMAKE_CURRENT_SOURCE_DIR}/../../Middlewares/Third_Party/FatFs/source)\n')
            with (dest/'CMakeLists.txt').open('a') as f:f.write('\nadd_subdirectory(Middlewares/FatFs)\ntarget_link_libraries(${CMAKE_PROJECT_NAME} PRIVATE s32_middleware)\n')
            report['middleware']=middleware.manifest(p)
            report['not_generated'].append('FatFs disk primitives / board SPI implementation')
            (dest/'generation_report.json').write_text(json.dumps(report,indent=2)+'\n')
            with (dest/'README.md').open('a') as f:f.write('\n## FatFs\nMiddlewares/FatFs contains real sources and is linked in CMake. This scaffold does not call it. For User-defined, complete Core/Src/user_diskio.c; Core/Inc/ffconf.h contains selected options. Legacy SD-SPI projects require SdSpiPort callbacks.\n')
    except Exception:
        shutil.rmtree(dest);raise
    import generation
    generation.finalize(dest,p,report)
    return dest,report


if __name__=='__main__':
    import argparse
    from config import Config
    from nxpdb import device_db
    parser=argparse.ArgumentParser(description='Generate the bounded Classical CAN C library and project metadata')
    parser.add_argument('project',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();data=json.loads(args.project.read_text());p=Config(device_db(data.get('device',data.get('target','S32K344').split('-')[0])));p.load(args.project)
    try:
        dest,report=generate(p,args.output)
        print(dest)
        for x in report['metadata_only']:print('Metadata only:',x)
    except ValueError as e:parser.exit(2,str(e)+'\n')
