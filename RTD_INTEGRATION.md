# Official RTD integration

## What is integrated today

There are two opt-in paths that read the user's local NXP RTD 7.0.1 update site.
Neither downloads a package, executes an installer or vendors NXP driver sources
into Git.

### FRDM / custom polling profiles

The FRDM profile copies:

- `startup_cm7.S`, `Vector_Table.S` and `linker_flash_s32k344.ld` from the
  official `Lpspi_Flexio_Ip_Transfer_S32K344` example;
- `Siul2_Dio_Ip.c`, `SchM_Dio.c` and their BaseNXP/Dio/Rte include trees.

The custom profile reuses the same startup/linker assets and emits a bounded
polling application, not a complete RTD driver stack.

### Internal RTD CAN backend

`rtdcan.py` is an internal backend selected by
`Backend RTD CAN0/CAN1`, the older CAN-only backend. It copies
the exact sources needed for S32K344 Classical CAN0/CAN1. If the project has no
`rtd_path`, `firmwarepackages.discover_rtd()` fills it from an already-present
local RTD 7.0.1 package (verified store, archive cache, or common download
folders). No download or installer execution is involved:

- `Clock_Ip` and its MCU support sources;
- `Siul2_Port_Ip`;
- `FlexCAN_Ip.c` and `FlexCAN_Ip_HwAccess.c`;
- `OsIf` timer sources and the SchM/RTE files for CAN, Port and MCU;
- S32K344 device headers and the S32K344 FlexCAN example startup C sources.

Timer/PBcfg and SIUL2 configuration are generated in `generated/`. Static
FIRC-only clock/OsIf templates in `firmware/s32k344_rtdcan/generated/` are
derived from NXP configuration-tool output and retain their provenance. Dynamic
`FlexCAN_Ip_PBcfg.c/.h` and `Siul2_Port_Ip_Cfg.c/.h` are derived from the
project's `canplan` timing and imported IOMUX assignments on every generation.

Every copied file is recorded in `rtd_manifest.json` with source path, source
SHA-256, emitted SHA-256 and any documented GCC 14 adaptation. The known
adaptations are a Thumb annotation for `_core_loop` and a direct SVC vector
alias.

## RTD CAN scope and rejected settings

The backend is deliberately narrow:

- S32K344 only; CAN0 and/or CAN1; Classical CAN; Normal operation.
- Default FIRC 48 MHz clock plan only. Other clock plans are rejected rather
  than silently mismatched with the static clock template.
- Polling mailboxes only. FIFO, interrupts, DMA, CAN FD, bit-rate switching and
  message filters are rejected.
- CAN RX/TX must be uniquely assigned to valid non-reset pads using imported
  IOMUX data.
- Active modules other than CAN0/CAN1, including GPIO logic, SPI, UART, I2C,
  ADC, PWM, NVIC, DMA and FatFs, are reported as metadata-only. No driver
  initialization for them is emitted.

Generated `main.c` uses the official RTD APIs `Clock_Ip_Init`,
`Siul2_Port_Ip_Init`, `FlexCAN_Ip_Init`, `FlexCAN_Ip_SetStartMode`,
`FlexCAN_Ip_SendBlocking` and `FlexCAN_Ip_ReceiveBlocking`. It contains no BMS
logic and does not configure a transceiver.

## Version detection

`firmwarepackages.detect_rtd_version()` parses real NXP header macros and the
`SW Version` comment. Unsupported or ambiguous releases are rejected with
actionable messages. Generated manifests are not hardcoded to `7.0.1` without
checking the source.

## Unified RTD peripheral generator

The opt-in `Unified RTD firmware generator` backend extends the CAN-only path
with project-derived Cfg/PBcfg and initialization for GPIO, LPSPI0/1 master,
LPUART0..3, LPI2C0/1 master, ADC0/1 software conversions and eMIOS PWM on
S32K344. It copies official RTD 7.0.1 IP drivers from the local installation;
it does not use the custom register-level fallback drivers. Unsupported modes,
out-of-range clock plans and incomplete routes are rejected.

The clock configuration is emitted by `clockgen.emit()`: the NXP wizard
`Clock_Ip_Cfg.c` for S32K344 keeps its exact structure and only the values owned
by the Studio clock model are rewritten (FXOSC frequency/enable, PLL RDIV/MFI and
enable, selectors, dividers, CMU references and configured frequencies). Every
rewrite must match once, otherwise generation stops. PCFS is not configured.
The same emitter is used by the RTD CAN backend, which removes the static
template's FLEXCANA/B divider of 2 that disagreed with the planner's 48 MHz.

`MX_DMA_Init()` writes DMAMUX `CHCFG` routing (ENBL, optional TRIG, SOURCE) for
each allocated eDMA channel. The CHCFG bytes are swapped within each 32-bit word,
so DMAMUX channel n is `CHCFG[(n & ~3) | (3 - (n & 3))]` (channel 0 at base+3).
TCDs and eDMA channel interrupts are application code; enabling an eDMA channel
IRQ in NVIC is rejected with an explanation.

File split: `Core/Src/main.c` holds `MX_*_Init()`: `MX_GPIO_Init()`
configures only GPIO pads, and each `MX_<PPP>_Init()` calls `S32_<PPP>_MspInit(n)`
before the RTD driver init.
`Core/Src/s32k344_hal_msp.c` owns each instance's low-level resources: its pads
(`Siul2_Port_Ip_aPinConfig_<OWNER>` arrays), its DMAMUX request routing and its
NVIC lines; `S32_MspInit()` sets the priority grouping. `S32_<PPP>_MspDeInit()`
disables those IRQs and DMAMUX requests. The RTD CAN backend uses the same split.

Project Manager → *Generate peripheral initialization as a pair of .c/.h files
per peripheral* (off by default) moves each active
`MX_<PPP>_Init()` from `main.c` to `Core/Src/<ppp>.c` (`gpio`, `dma`, `can`,
`adc`, `spi`, `uart`, `i2c`, `pwm`) with its prototype in `Core/Inc/<ppp>.h`;
MSP resources stay in `s32k344_hal_msp.c`. The option can be toggled at any time:
on regeneration `generation.relocate_user_code()` moves each uniquely named
USER CODE section (for example `MX_CAN_Init_0`) into the file that now holds the
function. User code that would have no home in the new file is reported as a
conflict instead of being dropped. UART and
I2C interrupt translation units are compiled, selected vector entries point to
their real RTD handlers, and `MX_NVIC_Init()` applies the saved PRIGROUP and
logical priorities after peripheral initialization. IRQs allocated to polling
CAN, SPI, ADC and PWM drivers remain disabled and are marked `inert` in the
generation report. An IRQ for a disabled or unsupported peripheral is an error;
the user must explicitly remove the allocation.

FatFs supports the user-defined interface; its application disk primitives
still need implementation. The generator does not supply BMS application logic,
FS26 service, transceiver control or a complete AUTOSAR stack.

## Remaining limits

Unrestricted peripheral RTD generation is still unavailable. Driver initialization is
driven by configuration structures normally produced by NXP's configuration
tooling (`PBcfg`, `Clock_Ip_Cfg`, `Port_Cfg`, etc.). Inventing those structures
would create fictitious APIs. The unified backend covers the bounded
SPI/UART/I2C/ADC/PWM subset above; PCFS, eDMA TCDs, additional modes and a
complete BMS application remain outside its implementation.
The generic scaffold still performs no register writes by default, and the
FRDM/custom profiles reject unsupported peripherals rather than emitting fake
drivers. No custom register-level driver is generated where an official RTD
driver is already integrated.
