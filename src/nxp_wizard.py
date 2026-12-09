"""NXP RTD wizard configuration files, read from the user's local RTD package.

The RTD installation ships per-device wizard defaults under
``BaseNXP_TS_*/wizard_data/<device>/`` (and ``wizard_data/OsIf_Cfg.c``).  These
files are NXP proprietary, so MCU Configuration Studio does not redistribute
them: generators read them from the package the user installed and accepted the
NXP license for (``packages/`` or the path selected in Project Manager).
"""
import re
import zipfile
from functools import lru_cache
from pathlib import Path

FILES = (
    'Clock_Ip_Cfg.c', 'Clock_Ip_Cfg.h', 'Clock_Ip_Cfg_Defines.h', 'DeviceDefinition.h',
    'OsIf_ArchCfg.h', 'OsIf_Cfg.c', 'OsIf_Cfg.h', 'Siul2_Port_Ip_Defines.h', 'Soc_Ips.h',
)
_PATTERN = re.compile(r'/RTD/BaseNXP_TS_[^/]+/wizard_data/(?:([^/]+)/)?([^/]+)$')


def _wanted(name, device):
    match = _PATTERN.search('/' + str(name).replace('\\', '/'))
    if not match or match.group(2) not in FILES:
        return None
    folder, leaf = match.groups()
    if folder not in (None, device):
        return None
    return leaf


def _scan_zip(archive, origin, device, found, depth=0):
    for info in archive.infolist():
        if info.is_dir():
            continue
        leaf = _wanted(info.filename, device)
        if leaf and leaf not in found:
            found[leaf] = (archive.read(info), origin + '!' + info.filename)
        elif depth < 1 and info.filename.lower().endswith(('.zip', '.jar')):
            import io
            try:
                _scan_zip(zipfile.ZipFile(io.BytesIO(archive.read(info))),
                          origin + '!' + info.filename, device, found, depth + 1)
            except zipfile.BadZipFile:
                continue


@lru_cache(maxsize=4)
def _load(location, device, stamp):
    base = Path(location).expanduser()
    found = {}
    if base.is_dir():
        for path in base.rglob('*'):
            if not path.is_file():
                continue
            leaf = _wanted(path, device)
            if leaf and leaf not in found:
                found[leaf] = (path.read_bytes(), str(path))
        if set(FILES) - found.keys():
            for path in sorted(base.rglob('*')):
                if path.is_file() and zipfile.is_zipfile(path):
                    try:
                        with zipfile.ZipFile(path) as archive:
                            _scan_zip(archive, str(path), device, found)
                    except (OSError, zipfile.BadZipFile):
                        continue
                if not set(FILES) - found.keys():
                    break
    elif zipfile.is_zipfile(base):
        with zipfile.ZipFile(base) as archive:
            _scan_zip(archive, str(base), device, found)
    return found


def load(location, device='S32K344'):
    """Return ``{file name: (bytes, origin)}`` for every file in :data:`FILES`."""
    if not location:
        raise ValueError('Select your local NXP RTD 7.0.1 package (Project Manager or packages/).')
    base = Path(location).expanduser()
    if not base.exists():
        raise ValueError('NXP RTD package not found: ' + str(location))
    found = _load(str(base.resolve()), device, base.stat().st_mtime_ns)
    missing = sorted(set(FILES) - found.keys())
    if missing:
        raise ValueError('Local RTD package lacks wizard_data/%s files: %s'
                         % (device, ', '.join(missing)))
    return dict(found)


def texts(location, device='S32K344', names=FILES):
    files = load(location, device)
    return {name: files[name][0].decode('utf-8', errors='replace').replace('\r\n', '\n')
            for name in names}
