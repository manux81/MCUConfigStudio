# Third-party notices

MCU Configuration Studio is released under the MIT License (see `LICENSE`).
The MIT License covers the code and documentation written for this project. It
does not cover the third-party material listed below, which keeps its own terms.

## Included in this repository

### FatFs R0.16 — `third_party/fatfs/`

Copyright (C) 2025, ChaN, all right reserved. Redistributed unmodified (except
`ffconf.h`, which the generator configures) under the FatFs license, reproduced
at the top of `ff.c` and `ff.h`:

> FatFs module is an open source software. Redistribution and use of FatFs in
> source and binary forms, with or without modification, are permitted provided
> that the following condition is met:
> 1. Redistributions of source code must retain the above copyright notice,
>    this condition and the following disclaimer.
>
> This software is provided by the copyright holder and contributors "AS IS"
> and any warranties related to this software are DISCLAIMED. The copyright
> owner or contributors be NOT LIABLE for any damages caused by use of this
> software.

Source and checksum: `third_party/fatfs/UPSTREAM.md`.

## Not included: obtained by each user

### NXP Real-Time Drivers (RTD) for S32K3

The RTD drivers, startup code, linker files and the `wizard_data` configuration
defaults are NXP proprietary software. They are **not** in this repository.
Each user downloads RTD from NXP, accepts NXP's license, and installs it in the
git-ignored `packages/` folder (`python tools/s32config.py packages import-rtd ...`).
The generators copy the required RTD files from that local package into the
user's generated firmware project and record their origin and SHA-256 in
`rtd_manifest.json`. Generated projects that contain RTD files are therefore
subject to NXP's license terms, not to the MIT License.

### NXP device data

Pin multiplexing, DMAMUX and interrupt tables are derived from workbooks that
NXP embeds in the S32K3xx Reference Manual (S32K3XXRM). The derived JSON files
are not distributed; each user generates them from their own copy
(`database/README.md`).

## Trademarks

NXP, S32K, S32 Design Studio and S32 Configuration Tools are trademarks of NXP
B.V. They are used only to identify the supported devices. This project is
independent and is not affiliated with, sponsored or endorsed by NXP.
