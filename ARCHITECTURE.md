# Architecture

MCUConfigStudio is a native Python/PySide6 desktop configurator. The GUI is a thin
client of the same engine used by `s32config.py`:

```
app.py / projectview.py / middlewareview.py  ─┐
s32config.py (CLI)                           ├─> Config (config.py)
                                             │    ├─ routing/model/database
                                             │    ├─ clockplan, serialplan, i2cplan, canplan, adcplan
                                             │    ├─ resources (DMA/NVIC allocation), wakeupplan, gpio_plan
                                             │    └─ project_settings
                                             │
                                             ├─> validation.validate_project()   (structured diagnostics)
                                             ├─> firmwarepackages.PackageStore   (local packages + lock files)
                                             └─> codegen / boardgen / customgen / rtdcan (generation profiles)
                                                       └─> generation.finalize()  (layout + manifest + lock + VS Code)
```

The device-specific data lives in `database/*.json`, `nxpdb.py` and
`devices.py`; generator logic must not embed device tables. `firmware/`
contains small C templates plus wizard-derived RTD configuration templates with
provenance. No NXP driver sources, FatFs sources, firmware binaries or SDK
packages are vendored in Git.

## Generation profiles

New projects default to `Unified RTD firmware generator`. Legacy projects
that still select the generic scaffold are migrated once on load; a later
explicit backend choice is preserved.

- `Generic / CAN scaffold` (`codegen.py`): safe, metadata-heavy Classical CAN
  scaffold. It does not initialize hardware unless the generated C application
  explicitly calls `S32_ConfigureCan()` with a measured PE clock.
- `FRDM-A-S32K344 / FIRC polling` (`boardgen.py`): opt-in. Copies NXP startup,
  vector table and linker plus RTD Dio/Rte sources from the user's local RTD
  installation; FIRC-only; selected GPIO and LPSPI0..3 SD-SPI FatFs.
- `Custom S32K344 / FIRC polling` (`customgen.py`): opt-in. Reuses NXP
  startup/linker and generates explicit polling initialization for a bounded
  peripheral set. It is **not** a full RTD driver stack.
- `Backend RTD CAN0/CAN1` (`rtdcan.py`): older CAN-only backend, opt-in.
  Copies official RTD Clock/Port/FlexCAN/OsIf/SchM sources from the user's local
  RTD package, generates FIRC/PBcfg configuration from the project, and builds a
  Classical CAN polling skeleton. All non-CAN modules stay configuration-only.

All profiles share `generation.py`: root linker script, `project.s32config`,
`firmware.lock.json`, `.vscode/`, `generated_files.json` ownership manifest and
safe in-place regeneration via `s32config regenerate`.

## State boundaries

`Config.save/load` persists the GUI model. Generated projects receive a copy as
`project.s32config` at the root. Generated and user files intentionally share
`src/` and `include/`; ownership is tracked by hashes in `generated_files.json`.
Unknown files, and generated files modified outside Studio, are never silently
overwritten or removed. USER CODE BEGIN/END blocks are merged when present.

