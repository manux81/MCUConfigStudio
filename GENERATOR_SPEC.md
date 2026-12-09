# Generator specification

## Mandatory generated layout

```
Project/
  include/                 project headers (main.h, board.h, RTD Cfg headers)
  src/                     project C/ASM (main.c, board.c, RTD Cfg sources, startup)
  Drivers/CMSIS/           official CMSIS where available (placeholder otherwise)
  Drivers/NXP/Startup/     official startup/vector (FRDM/custom/RTD CAN profiles)
  Drivers/NXP/Startup_RTD/ official C startup from the RTD CAN example
  Drivers/RTD/             official RTD sources/headers actually used
  Middlewares/FatFs/       only when enabled; upstream sources + port glue
  cmake/                   reusable toolchain/CMake modules
  .vscode/                 build, flash and debug task templates
  CMakeLists.txt
  CMakePresets.json
  S32K344_FLASH.ld         selected linker script at the project root
  firmware.lock.json       package version/directory lock
  project.s32config        versioned project configuration copy
  generated_files.json     generated-file ownership and hashes
  generation_report.json   backend, limits, validation and provenance
  README.md
```

`Core/`, `Application/`, `Generated/`, `Generate/`, `Startup/`, `Linker/`,
`Inc/` and `Src/` are never created. Legacy copies of the linker under `src/`
or `Drivers/NXP/Startup/` are retained for compatibility, but CMake points to
the root script.

## main.c

Generated `main.c` contains system/clock/GPIO/peripheral/middleware
initialization followed by a foreground loop. Implementations live in separate
files. The RTD CAN backend uses `Clock_Ip_Init`, `Siul2_Port_Ip_Init`,
`FlexCAN_Ip_Init` and `FlexCAN_Ip_SetStartMode`, then exposes polling
send/receive helpers from a USER CODE loop. The FRDM template includes USER CODE
BEGIN/END markers; the regeneration engine recognizes them generically.

## Initialization order

`projectplan.init_order()` derives order from active modules with Clocking and
GPIO first, then DMA/NVIC, then explicit user ordering. The profile validators
reject settings whose initialization cannot be generated. The generic scaffold
does not claim an RTD initialization sequence. The RTD CAN backend follows the
clock → port → CAN sequence from NXP RTD examples and reports every non-CAN
module as metadata-only.

## Build outputs

CMake presets produce `Debug` and `Release` builds with `compile_commands.json`,
ELF, HEX, BIN, MAP and a post-build size report where the selected profile's
template supports it. ARM options (Cortex-M7, FPU, toolchain) come from
`cmake/arm-none-eabi.cmake`. `.vscode/tasks.json` contains explicit
`pyocd`/`openocd` command templates; they are not hardware-verified.

## Safe regeneration

1. Generate a fresh tree in a temporary sibling directory.
2. `generation.preview()` classifies every file as add/update/unchanged/
   merge-user-code/conflict/remove-obsolete.
3. Files absent from the ownership manifest are user files and are preserved.
4. Modified generated files are preserved; USER CODE sections are merged when
   present, otherwise regeneration aborts with a conflict report.
5. Obsolete generated files are removed only when their hash still matches the
   manifest. The previous tree is copied to a sibling backup directory.
6. The ownership manifest and lock file are rewritten deterministically.

Run `s32config regenerate <project.s32config> --directory DIR --preview` to
inspect changes before applying them.
