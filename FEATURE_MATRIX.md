# Feature coverage matrix

Verification states: **N** not implemented, **C** configuration implemented,
**G** code generated, **B** compilation verified, **H** hardware verified.
No entry may be marked H without a recorded hardware run on real silicon.

| Area | S32K344 state | Evidence / remaining work |
|---|---|---|
| Device database (IOMUX, pads, IRQ, DMAMUX) | C | `database/S32K344*.json`, imported NXP workbooks; S32K358 data also present |
| Clock model (FIRC/SIRC/FXOSC/SXOSC/PLL, dividers, muxes) | C/G | `clockplan.py` PLL/domain limits and `solve()`; `clockgen.py` emits `Clock_Ip_Cfg` from the plan. FIRC build previously B; PLL builds must be re-run with local RTD (B pending); PCFS not generated |
| Pin conflict detection and routing | C/G | `routing.py`, `model.py`, conflict GUI tests |
| GPIO pins and electrical options | G/B | boardgen emits validated SIUL2 writes; RTD CAN emits SIUL2 pin config from assigned CAN pads |
| CAN Classical timing and CTRL1 | G/B | `codegen.py` scaffold; RTD CAN compiles official `FlexCAN_Ip` with timing from `canplan.solve()` in `test_rtdcan.py` |
| CAN FD, FIFOs, interrupts, DMA | C | planning fields only; RTD CAN rejects them instead of emitting a driver path |
| LPSPI / LPUART / LPI2C planning | C | solvers and validation; customgen emits bounded polling initialization for a subset |
| ADC, BCTU, triggers, DMA acquisition | C | sequencing/validation; customgen supports calibrated 12-bit software polling only |
| eMIOS PWM | C/G | customgen emits explicit counter-bus period/duty configuration |
| NVIC / DMA allocation | C/G | unified RTD backend: `MX_NVIC_Init()` + vector routing for UART/I2C ISRs, `MX_DMA_Init()` DMAMUX routing; eDMA TCDs/channel ISRs not generated; other profiles reject allocations |
| WKPU | C | channel mapping and external pin n+4; no low-power or NMI generation |
| Watchdog / RTC / Flash / CRC / Ethernet / QuadSPI | N/C | planning metadata only where exposed; no driver generation |
| FatFs | G/B | real upstream sources; SD-SPI port in boardgen; user-defined primitives must be supplied by the application |
| Internal RTD CAN backend | G/B | `rtdcan.py`: official RTD Clock/Port/FlexCAN/OsIf/SchM sources, project-derived Cfg/PBcfg, polling-only CAN0/CAN1; gated ARM build verified |
| Package manager | G | SHA-256, versions, local import, lock files, offline metadata; authenticated NXP download is browser-assisted only |
| Generated project layout | G/B | `include/`, `src/`, `Drivers/`, `Middlewares/`, `cmake/`, `.vscode/`, root linker, lock + config root files |
| Safe regeneration | G | ownership manifest, user-file preservation, USER CODE merge, previews, backups, conflict refusal |
| Build/debug/flash integration | G/B | CMake presets and VS Code tasks; flash commands are templates, not hardware-verified |
| MCU/board selection, Home page | C | `catalog.py`, `boards.py` (FRDM-A-S32K344, NXP UM12406 Rev. 2.0), `homeview.py` |
| Hardware validation | N | no board-level tests recorded; FRDM and RTD CAN image builds are compile/link evidence only |

## Explicit blockers

- Full RTD peripheral support requires NXP-generated `PBcfg`/Cfg structures for
  each driver and version. Inventing structures would produce fictitious APIs.
  Until those are derived from official configuration output, peripherals
  beyond the bounded polling subset remain configuration-only.
- CMSIS sources are not bundled in the local RTD update site used for tests;
  `Drivers/CMSIS` remains a documented placeholder in the generic scaffold.
- No SVD, board schematic, probe configuration or hardware results were
  supplied, so `HARDWARE_VALIDATION.md` records all hardware items as pending.
