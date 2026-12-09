# MCU Configuration Studio

Desktop configurator for **NXP S32K344 and S32K358**, built with Python and PySide6.

Use **Add MCU…** on Home, in the MCU Selector or in the File menu to import
additional S32K3xx HDQFP172 pin/resource data from your local NXP reference
manual. Added MCUs are available for pin configuration; clock/peripheral models
and firmware backends require separate device-specific support. See
[adding an MCU](database/README.md#add-another-mcu).
Categorized components on the left, Mode and Configuration in the center, and a
synchronized physical pinout on the right.

Independent open-source project, MIT licensed (see [LICENSE](LICENSE) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)); not affiliated with NXP. Generated RTD configuration code is not validated or
supported by NXP: use the official NXP tools for production and
functional-safety projects. **Read the [Disclaimer](#disclaimer) before use.**

## Install

Python 3.10+ is required. From this repository, create a virtual environment
once (on macOS use `python3`; inside the activated environment `python` works):

```sh
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt -r requirements-tools.txt
```

In a new terminal, run `source .venv/bin/activate` again before the commands
below.

## First-time setup: NXP material you provide

Two inputs come from NXP and are not in this repository; you obtain them under
NXP's terms:

1. **Device databases** (pin mux, pad masks, DMA, IRQ): generated from your copy
   of the S32K3xx Reference Manual, see [database/README.md](database/README.md):

   ```sh
   python tools/import_nxp.py ~/Downloads/S32K3XXRM.pdf
   ```
2. **NXP RTD 7.0.1** (needed only to generate firmware): sign in at nxp.com,
   search for *S32K3 Real-Time Drivers*, download version 7.0.1 (the
   update-site ZIP) under NXP's license and extract it into any folder. Then,
   in **Project Manager → Project → MCU and Firmware Package → NXP RTD folder**,
   click **Browse…** and select that folder. This is a setting of your computer
   (stored in `~/.s32config/settings.json`), used by every project and never
   written into project files, so projects can be shared as they are.

## Run

```sh
source .venv/bin/activate
python src/app.py
```

On macOS, `bash run.command` does the same and creates the environment and
installs the dependencies on first launch.

## Repository layout

| Folder | Content |
|---|---|
| `src/` | Application: Qt views, planners, code generators (`rtdgen/`), `app.py` entry point |
| `tools/` | Utility scripts: `import_nxp.py` (device databases), `s32config.py` (command line), `version.sh`, `fetch_fatfs.py` |
| `assets/` | Logo, icons and Getting Started illustrations |
| `firmware/` | Firmware templates used by the generators |
| `third_party/` | Bundled FatFs |
| `database/` | Device databases you generate from the NXP reference manual (not committed) |
| `packages/` | Your local NXP RTD installation (not committed) |

## Current capabilities

- MCU/package selection, physical pinout, alternate-function routing and locks.
- GPIO, ADC, CAN, LPSPI and LPUART parameter editors.
- Clock planning, serial baud/divider calculations and resource allocation.
- WKPU wake-up source selection with pinout synchronization.
- Per-peripheral NVIC table, enable switches, priority grouping and subpriorities.
- FatFs / SD-SPI configuration and export of a C/CMake middleware module.
- Save/reopen editable `.s32.json` projects; export routing and initialization plans.
- Security reference information distinguishing HSE, MPU and unsupported TrustZone.
- Home page (recent projects, start from MCU or board), MCU selector
  with peripheral-count filters (`catalog.py`) and board selector (`boards.py`,
  FRDM-A-S32K344 pins from NXP UM12406 Rev. 2.0, applied only on confirmation).
- PLL clock checks against the S32K3 data sheet and a "Resolve with PLL" solver
  for a target core frequency (`clockplan.solve`).

Opening a panel does not automatically configure the MCU. The user chooses modes,
pins and settings. Device-specific availability follows the imported databases.

The Project Manager has no "Generation profile" field. The
backend selector is an internal setting in **Advanced Settings → Generation
backend (internal)** and defaults to `Unified RTD firmware generator`.
It generates the enabled S32K344 peripherals, clock tree and NVIC/DMA settings
from the user's local NXP RTD installation; `Backend RTD CAN0/CAN1` remains
available as the older CAN-only backend. Legacy projects that still select `Generic / CAN scaffold` are
migrated once; an explicit later choice is preserved. An empty RTD installation
path is filled automatically from an already-present local package (verified
package store, archive cache, or common download folders); nothing is downloaded.
The report pane explicitly lists active modules that are configuration-only.

## Generation limits

The opt-in **Unified RTD firmware generator** emits project-derived RTD 7.0.1
configuration and initialization for S32K344 GPIO, CAN0/1, LPSPI0/1 master,
LPUART0..3, LPI2C0/1 master, ADC0/1 software conversions and eMIOS PWM. It copies
the official drivers from the local NXP package. `Clock_Ip_Cfg.c` is emitted by
`clockgen.py` from the project clock plan (FIRC or FXOSC/PLL, NXP wizard
structure with project values). Selected UART/I2C IRQs are connected to real RTD
handlers and initialized with saved NVIC priorities; polling-driver IRQs remain
disabled and are reported as inert. `MX_DMA_Init()` programs DMAMUX request
routing for allocated eDMA channels; TCDs and eDMA channel ISRs are left to the
application. Unsupported modes, out-of-range clocks and orphan IRQs are rejected. The gated `test_rtdgen.py` tests compile/link the generated project
and verify its final interrupt vectors. FatFs disk primitives and board/application
logic remain user responsibilities. See [RTD_INTEGRATION.md](RTD_INTEGRATION.md).

The default C backend implements a bounded Classical CAN pinmux/CTRL1 configuration
and exports a project scaffold. **It does not yet generate a complete, ready-to-run NXP
RTD project.** Clock bring-up, board startup validation, SPI board ports, interrupts
and ISR generation still require implementation/integration. FatFs export requires
an application-supplied board port. No flashing or physical hardware validation is
performed by this application.

The internal RTD CAN backend is deliberately limited to S32K344 CAN0/CAN1,
Classical CAN, polling mailboxes and the default FIRC 48 MHz clock. It copies
Clock_Ip, Siul2_Port_Ip, FlexCAN_Ip, OsIf and SchM sources from the local RTD
7.0.1 package, with a SHA-256 provenance manifest. CAN timing and pin muxing are
derived from the project. Compilation and ELF/HEX/BIN output are verified by a
gated ARM test; physical board operation is not verified. CAN FD, RX FIFO,
interrupts, DMA, message filters, non-CAN drivers and application/BMS logic are
not generated.

The explicit **Custom S32K344 / FIRC polling** profile generates NXP startup/linker
from a local RTD 7.0.1 installation and local polling drivers for selected GPIO,
Classical CAN0/1, LPSPI0/1, LPUART0..3, LPI2C0/1, precision ADC0/1 and eMIOS0 PWM.
It requires the default FIRC clock plan; unsupported modes and DMA/user IRQ settings
are rejected. PWM requires explicit `project_settings.custom_pwm` period/bus data.
FatFs User-defined exports disk primitives to implement. This profile does not port
the BMS application or establish board operation. See the generated README and
`firmware/s32k344_custom/README.txt` for API contracts and limits. Vendor SDK assets
remain local, retain their notices and must not be committed to Git.

## CLI and engineering documentation

The CLI uses the same engine as the GUI:

```sh
python tools/s32config.py validate project.s32config
python tools/s32config.py generate project.s32config --output ./build-project
python tools/s32config.py regenerate project.s32config --directory ./build-project --preview
python tools/s32config.py build project.s32config
python tools/s32config.py packages list
```

To stamp the configurator itself with Git metadata, run:

```sh
tools/version.sh . build-info
```

It writes the git-ignored `version.py` used by `appversion.py`, and optionally
`build-info/build_info.json`. The displayed label comes from the tracked
`VERSION` file, so it can contain spaces and notes such as `v1.0 (sasasas)`;
Git tags remain the commit identifier. The build ID includes the exact
working-tree diff, so dirty local builds cannot be confused with a tagged
release.

Generated projects use this layout: `Core/Inc/`, `Core/Src/`,
`Core/Startup/`, `Drivers/`, `Middlewares/Third_Party/`, `cmake/`, `.vscode/`,
a root linker script, `project.s32config`, `firmware.lock.json` and
`generated_files.json`. Regeneration preserves user
files, merges USER CODE sections and refuses to overwrite modified generated
files. Details and honest verification states are maintained in:

- [ARCHITECTURE.md](ARCHITECTURE.md)
- [FEATURE_MATRIX.md](FEATURE_MATRIX.md)
- [PACKAGE_MANAGER.md](PACKAGE_MANAGER.md)
- [RTD_INTEGRATION.md](RTD_INTEGRATION.md)
- [GENERATOR_SPEC.md](GENERATOR_SPEC.md)
- [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md)
- [ROADMAP.md](ROADMAP.md)

## Working with agents

[AGENTS.md](AGENTS.md) describes the model, entry points, validation commands and
hardware limitations for coding agents. Agents can use the Python model and saved
project files. An MCP server and live GUI-control bridge are not implemented.

## Repository contents and provenance

Source, UI stylesheet, original assets, tests and required middleware sources
are versioned. NXP-derived device databases, NXP RTD packages, virtual
environments, caches, user projects and build outputs are excluded by
`.gitignore`. NXP RTD configuration defaults (`wizard_data`) are read from the
user's local RTD package at generation time (`nxp_wizard.py`).

- Asset provenance: [assets/README.md](assets/README.md).
- FatFs R0.16 provenance and archive checksum: [third_party/fatfs/UPSTREAM.md](third_party/fatfs/UPSTREAM.md).
- Upstream copyright and license notices remain in the FatFs sources.
- Functional reference and acceptance criteria: [FUNCTIONAL-SPEC.md](FUNCTIONAL-SPEC.md).

Hardware references: [NXP S32K3xx datasheet](https://www.nxp.com/docs/en/data-sheet/S32K3xx.pdf)
and S32K3XXRM Rev.11 (2025-07-11). Vendor SDK installations and private reference
manual PDFs are not included in this repository.

## Disclaimer

**Independent project.** MCU Configuration Studio is a personal, independent,
non-commercial open-source project. It is not an official product of, and is
not affiliated with, sponsored, endorsed or supported by NXP Semiconductors
or any employer or company of the author. It does not
represent the views of any of them.

**Not an NXP tool.** The configuration code this tool generates for NXP RTD is
not validated or supported by NXP and may differ from the output of the NXP
configuration tools (S32 Design Studio Config Tools, EB tresos). It is meant
for prototyping and evaluation, for example on systems where S32 Design Studio
is not available. For production and functional-safety projects, configure
RTD with the official NXP tools.

**No warranty, no liability.** The software is provided "AS IS", without
warranty of any kind, express or implied, including fitness for a particular
purpose, accuracy and non-infringement, as stated in the MIT [LICENSE](LICENSE).
In no event shall the author or contributors be liable for any claim, damage or
other liability, including damage to hardware, data loss, injury, product
recalls or financial loss, arising from the use of this software, of the
configurations it produces or of the firmware it generates.

**Not for safety-critical use as is.** Pin, clock, interrupt and DMA settings
and generated firmware are planning and starting-point output. They have not
been validated on hardware and are not qualified for automotive, functional
safety (ISO 26262, IEC 61508), medical or any other safety-critical
application. You are solely responsible for reviewing, testing and validating
everything against the official NXP documentation (reference manual, data sheet,
errata) before using it on real hardware or in a product.

**Third-party material and licenses.** This repository does not contain NXP
software, NXP documentation or data derived from it. NXP Real-Time Drivers,
reference manuals and the device data generated from them are obtained by each
user directly from NXP and remain subject to NXP's license terms, which you must
accept and comply with yourself. Generated projects that include NXP files are
governed by those terms, not by the MIT License. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**Trademarks.** NXP, S32K, S32 Design Studio and S32 Configuration Tools are
trademarks of NXP B.V. All other trademarks belong to their respective owners.
They are used only to identify compatible products; no endorsement is implied.

**No professional advice.** Nothing in this project constitutes legal,
engineering or safety advice.

