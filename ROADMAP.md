# Roadmap

Implementation order follows the user's priority list. Items already delivered
in the current milestone are marked `done`; later items remain explicit work.

1. **done** Repository audit, RTD version fix, regression baseline
   (`146 unit tests`, 11 GUI smoke scripts, gated ARM image tests).
2. **done** Firmware package manager: catalog, versions, SHA-256, local ZIP
   import, browser-assisted NXP download, removal, offline lock files.
3. **done/partial** Official RTD integration: startup/vector/linker, Dio/Rte,
   and the internal RTD CAN backend (`Clock_Ip`, `Siul2_Port_Ip`, `FlexCAN_Ip`,
   `OsIf`, SchM) compile from the local RTD package. Full `Spi`, `Uart`, `I2c`,
   `Adc`, `Pwm` Cfg/PBcfg generation still requires authoritative NXP
   configuration structures (see `RTD_INTEGRATION.md`).
4. **done** Device database separation and coverage matrix
   (`FEATURE_MATRIX.md`).
5. **done/partial** Clock engine: the RTD CAN backend emits a fixed FIRC
   `Clock_Ip` config from verified S32K344 templates; non-default clock plans
   remain configuration-only and are rejected by that backend.
6. **done/partial** GPIO and pinmux: validated SIUL2 writes in boardgen.
7. **configuration-only** NVIC: ISR/vector integration not generated in generic
   scaffold; polling profiles reject user IRQ assignments.
8. **configuration-only** DMA/DMAMUX: allocator exists; TCD generation missing.
9. **done/partial** Internal RTD Classical CAN0/CAN1 polling backend compiles
   with official RTD sources; CAN FD/FIFO/interrupt/DMA remain configuration-only
   and are rejected by the backend.
10-17. SPI/ADC/UART/I2C/timers/watchdog/RTC/flash: bounded polling subset
    generated in custom profile; official RTD backends pending.
18. **done/partial** FatFs: real upstream sources, user-defined interface and
    SD-SPI port; application disk primitives remain user responsibility.
19. **done** Safe regeneration: ownership manifest, hashes, USER CODE merge,
    user-file preservation, previews, backups, conflict refusal.
20. **done/partial** Build/debug/flash integration: CMake presets and VS Code
    templates; flashing commands require probe verification.
21. **pending** Hardware validation projects and recorded board runs.

## Next milestone

The opt-in unified backend now emits bounded SPI, UART, I2C, ADC and PWM RTD
Cfg/PBcfg and initialization alongside GPIO/CAN; the multi-peripheral project builds
against local RTD 7.0.1 sources. UART/I2C ISR
sources, vector routing and saved NVIC priorities are generated; polling-driver
interrupts remain explicitly inert. This supersedes the pending official-driver
subset in items 3 and 10–17 above, not their unsupported modes.

Since then: project-derived `Clock_Ip_Cfg` (FIRC or FXOSC/PLL, `clockgen.py`),
PLL range checks and a core-frequency solver, DMAMUX routing in `MX_DMA_Init()`,
a Home page, MCU catalog filters and the FRDM-A-S32K344 board
selector. The RTD vector table is now preprocessed so `MCAL_TESTING_ENVIRONMENT`
cannot leave `_core_loop` in the reset vector, and enabled ISRs have no weak
alias (a misnamed ISR fails to link).

Remaining work includes PCFS clock ramping, eDMA TCD/transfer generation and
channel ISRs, interrupt-driven CAN/SPI/ADC/PWM, S32K358 RTD generation,
additional peripheral modes and board-specific middleware ports.
Record board-level runs before promoting any area from compile/link (`B`) to
hardware-verified (`H`).
