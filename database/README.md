# Device databases (generated locally, not distributed)

MCU Configuration Studio needs per-device data derived from NXP documents.
Because the source workbooks are NXP material, the public repository does not
include the generated files. Every user builds them from their own copy of the
**S32K3xx Reference Manual (S32K3XXRM)**, available from nxp.com after sign-in
(S32K3 product page, Documentation -> Reference Manual). The PDF embeds the
IOMUX, DMAMUX and interrupt workbooks.

```sh
python3 -m venv .venv                 # once, if not created yet
source .venv/bin/activate
python -m pip install -r requirements-tools.txt
python tools/import_nxp.py /path/to/S32K3XXRM.pdf
```

| File | Content | Source workbook |
|---|---|---|
| `<device>.json` | physical package map and pad mux routes | `<device>_..._IOMUX.xlsx` |
| `<device>-padmask.json` | configurable SIUL2 MSCR bits per pad ("Bits Configurable[31:0]") | `<device>_..._IOMUX.xlsx` |
| `<device>-resources.json` | DMAMUX slots and interrupt map | `S32K3xx_DMAMUX_map.xlsx`, `S32K3xx_interrupt_map.xlsx` |

Rev. 11 and Rev. 12 of the manual produce identical routes, package maps,
pad masks and DMAMUX data; Rev. 12 drops a few non-customer reset-source
interrupt lines from the interrupt map.


The generated JSON files are git-ignored (`/database/*.json`).

## Add another MCU

Choose **File → Add MCU…** or **Add MCU…** in the MCU Selector. Select your
local NXP reference manual PDF, then select a device from its embedded IOMUX
workbooks. The MCU becomes available immediately and after restart, without
changing the current project. Existing databases are never overwritten.

The current importer accepts **S32K3xx with HDQFP172** and the same workbook
schema as the supported S32K344/S32K358 manual. IOMUX, configurable pad bits,
both DMAMUX tables and interrupts must all be present. Other packages,
S32K1xx, or different workbook layouts require a new importer adapter.
Import failure leaves the device uninstalled.

Imported MCUs provide pin configuration and resource tables. Clock and
peripheral planning models are not verified for them, and importing data does
not add a firmware backend. Firmware generation for added MCUs is blocked.
NXP data stays local and must not be committed or redistributed.

The CLI also accepts additional device names:
`python tools/import_nxp.py /path/to/S32K3XXRM.pdf --devices S32K312`.
Unlike the GUI installer, this developer command rebuilds output files.
