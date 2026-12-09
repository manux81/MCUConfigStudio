# FRDM-A-S32K344 — FIRC polling application

Build with `cmake --preset Debug` and `cmake --build --preset Debug`, with
Arm GNU Toolchain on PATH. Output: ELF (symbols), Intel HEX, binary and map.

Open the ELF in S32 Design Studio using the onboard OpenSDA probe connection
compatible with the firmware installed on its K26. Use the board USB-C J11;
UM12406 specifies JP11 1–2 for onboard debug. Reset the target before running.
Do not treat the HEX/binary as debugger firmware. No automatic flashing is performed.

The NXP startup handles the boot header, CM7_0, internal watchdog disable and
RAM/TCM ECC initialization; the NXP demo linker reserves the HSE flash regions.
Files copied from your licensed local RTD retain NXP notices; see generation_report.json
for provenance and hashes. This is a bare-metal application, not a generated RTD driver stack.

The application checks FIRC 48 MHz and sets the configured system divider profile, initializes only selected
GPIO and (when FatFs is enabled) selected LPSPI0..3, then mounts drive 0. It does not
format, create or overwrite files. Add application operations in src/main.c.
Middlewares/FatFs contains the real FatFs and SD SPI block driver and is linked by CMake.
src/board_spi.c supplies all five SD callbacks; src/board.c handles clock, pin mux and SysTick. s32_demo_status is 0 on successful initialization
and mount, negative on board initialization failure, positive for FatFs FRESULT errors.
Read this variable and set breakpoints with the onboard debugger.

Wire a 3.3 V SD SPI module to the pins you selected, including the selected GPIO CS
(initially High), and format the card externally as FAT16/FAT32. No SD pin mapping,
LED, transceiver, external FS26 watchdog configuration or other peripheral is assumed.
Check the board's FS26 watchdog mode for a sustained standalone run.
Unsupported peripherals, custom clocks, NVIC and DMA are rejected before generation.
No physical board execution has been verified by the generator's host/build tests.
Regeneration creates a new folder and never merges application edits.
