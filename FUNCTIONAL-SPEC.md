# MCU Configuration Studio — Functional reference and acceptance criteria

Hardware semantics follow NXP S32K3XXRM Rev 11 (2025-07-11), the S32K3 data sheet
and the selected RTD version. This document lists the target behavior of each
workflow area and the acceptance tests required before a feature is declared done.

| Area | Target behavior | v0.6 status |
|---|---|---|
| MCU selection | MCU catalog, filters, package and peripheral columns | Basic two-device selector; full catalog and package filters pending |
| Board selection | Board selection, board defaults | Pending |
| Project navigation | Home/project navigation and four project views | Four existing tabs; home and breadcrumbs pending |
| Pinout | Categorized components, modes, immediately synchronized physical pinout | Existing; routing warnings enhanced; GUI test pending |
| Signal placement | Alternate functions, conflict resolution, keep placement and pinning | Bounded global rerouter implemented; drag/drop and pin icons pending |
| System view | System view with component status | Pending (logical pad table is not equivalent) |
| Configuration | Per-component parameters, constants, GPIO, DMA, NVIC | Existing ADC/CAN editors; shared validated DMA/NVIC and other peripherals pending |
| Clock tree | Interactive clock graph, constraints, automatic resolution | Existing partial frequency planner; complete per-device graph and solver pending |
| Project settings | Project and code generation options | Metadata only; RTD generation pending |
| Code generation | Initialization generation, preserved user code, custom templates | Pending |
| End to end | Configuration, generation, build and MCU migration | Pending |
| Signal rules | Consistent signal blocks, dependencies, reassignment and fixed GPIO | Partial transactional route solver; full NXP-specific dependencies pending |

## Acceptance tests before declaring a workflow complete

1. Launch app on macOS ARM64; verify startup and device switching with Qt event loop.
2. Start a new project from a real MCU/package or supported board. Never show an unverified package as fully supported.
3. Select CAN mode, verify RX/TX turn green immediately; configure bitrate and verify real clock dependency and encoded timing limits.
4. Select three ADC channels, verify all three physical pins update; configure trigger and DMA using actual device source mapping; reject unavailable routes.
5. Enable conflicting peripheral; preserve current placement when checked; when unchecked, relocate only eligible signals; leave original routes intact on failure. Never silently move labeled, locked, electrical-customized or manually configured GPIO pads.
6. Save/reopen and compare all project settings, route locks and placement policy.
7. Exercise all actual MCU-specific clock muxes and dividers; verify inactive branches, hardware constraints, clock gates, CAN and ADC frequencies and impossible-request handling.
8. Generate RTD configuration for a declared RTD version; compile with supported toolchain, preserve user code and verify on FRDM hardware.
9. Review GUI at normal and high-DPI sizes; pin labels, menus and inspector must remain readable and synchronized. Do not mark GUI done without a real run.

## Design decisions in v0.6

- Keep Current Signals Placement defaults to ON; this prevents accidental PCB rerouting. Explicitly uncheck to permit relocation.
- The solver searches only modeled required signals, stops after a bounded number of attempts, preserves manually assigned unrelated routes and labeled/locked/electrically customized pads. Does not implement all NXP signal dependency constraints.
- No new MCU database or RTD generation is claimed. Two imported device/package databases from v0.5 are retained.
- Unit tests are not a substitute for Qt execution or hardware validation.
