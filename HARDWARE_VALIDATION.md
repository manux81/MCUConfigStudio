# Hardware validation

**No hardware verification has been performed.** Compilation, linking and host
emulation do not establish that firmware runs on a board.

| Board / profile | GPIO | UART | CAN / CAN FD | SPI | I2C | ADC / DMA | PWM | WKPU | Watchdog | RTC | Flash | FatFs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FRDM-A-S32K344 polling | B | N | N | B (SD-SPI compiled) | N | N | N | N | N | N | N | B (compiled, no card test) |
| Custom S32K344 polling | N | N | N | N | N | N | N | N | N | N | N | N |
| Internal RTD CAN0/CAN1 | N | N | B (Classical polling compiled) | N | N | N | N | N | N | N | N | N |

Legend: N not implemented/config-only, C configuration implemented, G code
generated, B compile/link verified, H hardware verified.

## Required before any H status

- FRDM-A-S32K344 board with OpenSDA and a recorded hardware test report.
- Probe configuration, power/clock measurement and known-good SD card.
- Per-peripheral test firmware generated from this repository, with exact
  commit, RTD version, toolchain versions and observed results.
- No result may be upgraded from B/C to H without that report.
