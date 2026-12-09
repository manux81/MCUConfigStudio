# Firmware Package Manager

`firmwarepackages.py` implements a local, immutable store for embedded software
packages. No installer is executed and no license is
accepted programmatically.

## Catalog

| ID | Version | Source | Authentication |
|---|---|---|---|
| `nxp-rtd-701` | 7.0.1 | NXP S32K3 RTD update site | browser-assisted, user logged in |
| `fatfs-r016` | R0.16 | elm-chan.org official ZIP | SHA-256 pinned, public |

RTD version detection reads NXP's own `Siul2_Dio_Ip.h`. Both
`SIUL2_DIO_IP_SW_*_VERSION_H` and the unsuffixed spelling are accepted, with the
`SW Version` comment as a fallback. This fixes the previous `None.None.None`
message.

## Operations

```bash
s32config packages list --json
s32config packages download-fatfs
s32config packages import-rtd ~/Downloads/SW32K3_S32M27x_RTD_7.0.1.zip
s32config packages import-fatfs ~/Downloads/ff16.zip
s32config packages verify packages/nxp-rtd-701-<fingerprint>
s32config packages remove fatfs-r016
s32config packages open-rtd-download --open-browser
```

Local ZIP imports are hardened against traversal, symlinks, duplicate aliases
and oversized archives. Every installed file is hashed in `package.json`;
`list` reports MODIFIED when hashes no longer match. The FatFs download is
cached under `<store>/cache` and verified before use.

The store is the git-ignored `packages/` folder of this repository (override with
`S32_PACKAGES_ROOT`; the former `~/.s32config/packages` store is still read). An
RTD ZIP or extracted folder dropped directly into `packages/` is also found, but
`import-rtd` is preferred because it records and verifies every file hash. A
folder chosen in **Project Manager → Project → MCU and Firmware Package → NXP
RTD folder** takes precedence over the store. It is a per-computer setting
(`~/.s32config/settings.json`, overridable with `S32_USER_SETTINGS`), never
written into project files; a path left in an older project is adopted once if
it exists. The package is read in place; no import into `packages/` is
required. A missing chosen folder is reported during validation rather than
replaced with another package.

For RTD, an empty project path is filled from an already-present 7.0.1 package:
first a verified store installation, then archives in `<store>/cache`, then
common `~/Downloads`, `~/Desktop` and `~/Documents` locations. Only NXP headers
reporting the supported release are accepted; generation still validates the
exact required source files. This discovery never downloads or runs an installer.

## Project locking

Generated projects contain `firmware.lock.json`:

- `declared_versions`: versions supported by this Studio release.
- `packages`: selected RTD/FatFs version, local directory and integrity mode
  (`verified` for store packages, `external` for a user-provided path).

`s32config packages lock <project.s32config> --directory <generated>` writes a
strict lock for packages installed in the store. Generation itself is offline:
it never downloads anything.

## Licensing

NXP RTD archives, binaries and generated user projects are not committed. Users
must obtain RTD from NXP and accept its license. FatFs notices are preserved in
`third_party/fatfs/UPSTREAM.md` and in every generated middleware module.
