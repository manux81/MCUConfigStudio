"""Versioned local firmware packages. Never executes installers or accepts licenses.

The store is intentionally file based: each installation is an immutable directory
containing a ``package.json`` manifest with SHA-256 hashes of every file.  Projects
can lock the selected package versions in ``firmware.lock.json`` for offline use.
"""
import paths
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import urlopen

SCHEMA = 1
CATALOG = {
    'fatfs-r016': {
        'name': 'FatFs', 'version': 'R0.16', 'versions': ('R0.16',),
        'url': 'https://elm-chan.org/fsw/ff/arc/ff16.zip',
        'sha256': '99f7dc1f7e095356e4a9e3dbe29959090d8b948afe2bbc5441e52fdf4b85449e',
        'max_bytes': 8 * 1024 * 1024, 'account_required': False,
        'download': 'direct', 'license': 'upstream FatFs license; preserve notices',
    },
    'nxp-rtd-701': {
        'name': 'NXP S32K3 RTD', 'version': '7.0.1', 'versions': ('7.0.1',),
        'url': 'https://www.nxp.com/webapp/swlicensing/sso/downloadSoftware.sp?catid=SW32K3-STDSW-D',
        'account_required': True, 'download': 'browser',
        'license': 'NXP license; user must accept it and download while authenticated',
    },
}
DEPENDENCIES = {'fatfs-r016': (), 'nxp-rtd-701': ()}
FATFS_FILES = ('ff.c', 'ff.h', 'ffconf.h', 'diskio.h', 'ffunicode.c')
RTD_VERSION_MACROS = re.compile(
    r'^\s*#\s*define\s+SIUL2_DIO_IP_SW_(MAJOR|MINOR|PATCH)_VERSION(?:_H)?\s+\(?\s*(\d+)',
    re.MULTILINE,
)
RTD_VERSION_COMMENT = re.compile(r'^\s*\*\s*SW\s+Version\s*:\s*(\d+)\.(\d+)\.(\d+)', re.MULTILINE)


class PackageError(ValueError):
    """Actionable package manager error."""


def digest(path, progress=lambda message: None):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
            progress('Verifying ' + Path(path).name)
    return h.hexdigest()


def available():
    """Catalog entries exposed to the CLI and GUI."""
    return [{**metadata, 'id': package_id} for package_id, metadata in sorted(CATALOG.items())]


def write_project_lock(directory, project_settings, package_root=None):
    """Write a deterministic project lock without requiring a download.

    Installed packages are recorded with their verified directory; when the
    user points at an external RTD/FatFs tree, the detected version and path
    are recorded with ``mode: external``.  Generation remains fully offline.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    store = PackageStore(package_root) if package_root else None
    packages = {}
    rtd_path = project_settings.get('rtd_path')
    if rtd_path and Path(rtd_path).exists():
        version = detect_rtd_version(rtd_path)
        mode, location = 'external', str(Path(rtd_path).expanduser())
        if store:
            try:
                location = str(store.resolve('nxp-rtd-701', version))
                mode = 'verified'
            except PackageError:
                pass
        packages['nxp-rtd-701'] = {'version': version, 'directory': location, 'mode': mode}
    if project_settings.get('fatfs', {}).get('enabled'):
        mode, location = 'external', str(paths.THIRD_PARTY / 'fatfs')
        if store:
            try:
                location = str(store.resolve('fatfs-r016', 'R0.16'))
                mode = 'verified'
            except PackageError:
                pass
        packages['fatfs-r016'] = {'version': 'R0.16', 'directory': location, 'mode': mode}
    lock = {'schema': SCHEMA, 'generated_by': 'MCUConfigStudio',
            'declared_versions': {key: metadata['version'] for key, metadata in CATALOG.items()},
            'packages': packages, 'offline': True}
    (directory / 'firmware.lock.json').write_text(json.dumps(lock, indent=2, sort_keys=True) + '\n')
    return lock


def _version_from_text(text):
    parts = {name: int(value) for name, value in RTD_VERSION_MACROS.findall(text)}
    if {'MAJOR', 'MINOR', 'PATCH'} <= parts.keys():
        return '.'.join(str(parts[k]) for k in ('MAJOR', 'MINOR', 'PATCH'))
    match = RTD_VERSION_COMMENT.search(text)
    return '.'.join(match.groups()) if match else None


def _header_names(archive):
    try:
        with zipfile.ZipFile(archive) as z:
            return [name for name in z.namelist()
                    if name.endswith('Siul2_Dio_Ip.h') and not name.endswith('/')]
    except (zipfile.BadZipFile, OSError):
        return []


def detect_rtd_version(path):
    """Read the version reported by NXP's own DIO header, directory or update-site ZIP.

    Older S32K3 RTD headers use ``SIUL2_DIO_IP_SW_*_VERSION_H``; the previous
    detector only accepted unsuffixed names and reported ``None.None.None``.
    """
    path = Path(path).expanduser()
    if not path.exists():
        raise PackageError('RTD package path does not exist: ' + str(path))
    versions = set()
    if path.is_dir():
        for header in path.rglob('Siul2_Dio_Ip.h'):
            version = _version_from_text(header.read_text(errors='replace'))
            if version:
                versions.add(version)
        if not versions:  # update-site directory with packaged binaries
            for archive in path.rglob('*'):
                if archive.suffix.lower() != '.zip' and not zipfile.is_zipfile(archive):
                    continue
                for name in _header_names(archive):
                    with zipfile.ZipFile(archive) as z:
                        versions.add(_version_from_text(z.read(name).decode('latin1')))
                    if None in versions:
                        versions.remove(None)
                    if versions:
                        break
                if versions:
                    break
    else:
        for name in _header_names(path):
            with zipfile.ZipFile(path) as z:
                version = _version_from_text(z.read(name).decode('latin1'))
            if version:
                versions.add(version)
    if not versions:
        raise PackageError('No NXP RTD version metadata found. Select the RTD root or its update site.')
    if len(versions) > 1:
        raise PackageError('Conflicting RTD versions found: ' + ', '.join(sorted(versions)))
    return versions.pop()


def check_fatfs(path):
    path = Path(path)
    if any(not (path / name).is_file() for name in (*FATFS_FILES, 'UPSTREAM.md')):
        raise PackageError('Incomplete FatFs package.')
    header = (path / 'ff.h').read_text(errors='replace')
    config = (path / 'ffconf.h').read_text(errors='replace')
    if not re.search(r'#define\s+FF_DEFINED\s+80386\b', header) or not re.search(
            r'#define\s+FFCONF_DEF\s+80386\b', config):
        raise PackageError('This generator requires FatFs R0.16 (revision 80386).')
    return path


def check_rtd(path, require_assets=True):
    version = detect_rtd_version(path)
    if version != CATALOG['nxp-rtd-701']['version']:
        raise PackageError('Unsupported RTD release: expected '
                           + CATALOG['nxp-rtd-701']['version'] + ', found ' + version)
    if require_assets:
        import boardgen
        boardgen.vendor_assets(path, rtd=True)  # validates S32K344 startup/linker and DIO sources
    return Path(path)


_DISCOVERED_RTD = None


# Packages live in the git-ignored ``packages/`` folder of this repository.
# S32_PACKAGES_ROOT overrides it; the former
# per-user store is still read so existing installations keep working.
REPO_PACKAGES = paths.PACKAGES
LEGACY_PACKAGES = Path.home() / '.s32config' / 'packages'


def default_root():
    return Path(os.environ.get('S32_PACKAGES_ROOT', str(REPO_PACKAGES))).expanduser()


def _is_rtd_name(path):
    name = path.name.lower()
    return 'rtd' in name or 's32k3' in name


def resolve_rtd(configured=''):
    """Return the RTD location to use.  Nothing is downloaded or imported.

    1. The folder chosen on this computer (usersettings, Project Manager ›
       NXP RTD folder).  It is returned even when missing, so validation
       reports it instead of silently using another installation.
    2. ``configured``: a path still stored in an older project file, if it
       exists on this computer.
    3. A verified package in the store, then automatic discovery.
    """
    import usersettings
    chosen = usersettings.rtd_path()
    if chosen:
        return str(Path(chosen).expanduser())
    configured = str(configured or '').strip()
    if configured and Path(configured).expanduser().exists():
        return str(Path(configured).expanduser())
    expected = CATALOG['nxp-rtd-701']['version']
    for record in installed(default_root()):
        if record.get('id') == 'nxp-rtd-701' and record.get('version') == expected \
                and record.get('verified'):
            return record['directory']
    return discover_rtd(refresh=True) or configured


def discover_rtd(package_root=None, refresh=False):
    """Find an already-present NXP RTD 7.0.1 package without downloading anything.

    Search order: verified local package store, its archive cache, then common
    user download/document folders. Only a path whose NXP headers report the
    supported release is returned; generation still validates the exact files.
    """
    global _DISCOVERED_RTD
    if _DISCOVERED_RTD is not None and not refresh and package_root is None:
        return _DISCOVERED_RTD

    expected = CATALOG['nxp-rtd-701']['version']
    candidates = []

    def add(path):
        path = Path(path).expanduser()
        if path.exists() and path not in candidates:
            candidates.append(path)

    roots = [Path(package_root).expanduser()] if package_root else [default_root(), LEGACY_PACKAGES]
    for root in roots:
        if not root.is_dir():
            continue
        for record in installed(root):
            if record.get('id') == 'nxp-rtd-701' and record.get('version') == expected:
                add(record['directory'])
        for archive in sorted((root / 'cache').glob('*')) if (root / 'cache').is_dir() else ():
            add(archive)
        # An RTD ZIP or extracted folder simply dropped into the store folder.
        for path in sorted(root.iterdir()):
            if _is_rtd_name(path) and not (path / 'package.json').is_file():
                add(path)

    for base in (Path.home() / 'Downloads', Path.home() / 'Desktop',
                 Path.home() / 'Documents'):
        if not base.is_dir():
            continue
        for pattern in ('*RTD*', '*rtd*', '*S32K3*', '*s32k3*'):
            for path in base.glob(pattern):
                add(path)
                if path.is_dir():
                    for child in path.iterdir():
                        add(child)

    found = None
    for path in candidates:
        try:
            if detect_rtd_version(path) == expected:
                found = str(path)
                break
        except (PackageError, OSError, ValueError):
            continue
    if package_root is None:
        _DISCOVERED_RTD = found
    return found


def extract_zip(archive, destination, progress=lambda message: None):
    """Extract a local SDK without path escapes, symlinks or duplicate file aliases."""
    destination = Path(destination)
    seen = set()
    with zipfile.ZipFile(archive) as z:
        if sum(x.file_size for x in z.infolist()) > 8 * 1024**3:
            raise PackageError('Package expands beyond 8 GiB.')
        for info in z.infolist():
            name = info.filename
            parts = PurePosixPath(name).parts
            mode = (info.external_attr >> 16) & 0o170000
            if (not parts or '\\' in name or name.startswith('/') or '..' in parts
                    or ':' in parts[0] or mode == 0o120000):
                raise PackageError('Unsafe path in package: ' + name)
            normalized = '/'.join(parts).casefold()
            if normalized in seen:
                raise PackageError('Duplicate path in package: ' + name)
            seen.add(normalized)
        for info in z.infolist():
            progress('Importing ' + info.filename)
            path = destination.joinpath(*PurePosixPath(info.filename).parts)
            if info.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as source, path.open('wb') as target:
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
                    progress('Importing ' + info.filename)


def verify(directory, progress=lambda message: None):
    """Verify every hashed file of an installed package."""
    directory = Path(directory)
    try:
        manifest = json.loads((directory / 'package.json').read_text())
    except (OSError, ValueError) as error:
        raise PackageError('Missing or malformed package manifest: ' + str(directory)) from error
    if manifest.get('id') not in CATALOG:
        raise PackageError('Unknown package.')
    for name, expected in manifest.get('files', {}).items():
        parts = PurePosixPath(name).parts
        if not parts or '..' in parts or PurePosixPath(name).is_absolute():
            raise PackageError('Invalid package manifest path: ' + name)
        path = directory.joinpath(*parts)
        if path.is_symlink() or not path.is_file() or digest(path, progress) != expected:
            raise PackageError('Package modified or incomplete: ' + name)
    return manifest


def installed(root):
    result = []
    root = Path(root)
    if not root.exists():
        return result
    for manifest in sorted(root.glob('*/package.json')):
        try:
            data = json.loads(manifest.read_text())
            package_id = data['id']
            if package_id not in CATALOG:
                continue
            data['directory'] = str(manifest.parent)
            data['verified'] = True
            try:
                verify(manifest.parent)
            except (OSError, ValueError, KeyError, TypeError):
                data['verified'] = False
            result.append(data)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return result


class PackageStore:
    def __init__(self, root):
        self.root = Path(root).expanduser()

    def list_available(self):
        return available()

    def list_installed(self):
        return installed(self.root)

    def resolve(self, package_id, version=None, verify_files=True):
        for record in self.list_installed():
            if record['id'] != package_id or (version and record['version'] != version):
                continue
            if verify_files and not record['verified']:
                raise PackageError('Installed ' + package_id + ' is modified or incomplete: '
                                   + record['directory'])
            return Path(record['directory'])
        raise PackageError('Package is not installed: ' + package_id
                           + (' ' + version if version else ''))

    def _install(self, package_id, prepare, progress, version=None):
        metadata = CATALOG[package_id]
        version = version or metadata['version']
        self.root.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.import-', dir=self.root))
        try:
            extra = prepare(stage)
            hashes = {str(p.relative_to(stage)): digest(p, progress)
                      for p in stage.rglob('*') if p.is_file()}
            record = {'schema': SCHEMA, 'id': package_id, 'version': version,
                      'name': metadata['name'], 'official_page': metadata['url'],
                      'installed_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                      'files': hashes, **extra}
            (stage / 'package.json').write_text(json.dumps(record, indent=2) + '\n')
            fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
            dest = self.root / (package_id + '-' + fingerprint)
            if dest.exists():
                self.verify(dest, progress)
                shutil.rmtree(stage)
            else:
                stage.rename(dest)
            return dest
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise

    def download_fatfs(self, progress=lambda message: None):
        metadata = CATALOG['fatfs-r016']
        archive_cache = self.root / 'cache'
        archive_cache.mkdir(parents=True, exist_ok=True)
        cached = archive_cache / 'ff16.zip'

        def read_archive():
            if cached.is_file() and digest(cached, progress) == metadata['sha256']:
                progress('Using cached FatFs archive')
                return
            size = 0
            h = hashlib.sha256()
            temporary = archive_cache / 'ff16.zip.part'
            try:
                with urlopen(metadata['url'], timeout=30) as response, temporary.open('wb') as output:
                    host = urlparse(response.geturl()).hostname or ''
                    if host not in ('elm-chan.org', 'www.elm-chan.org'):
                        raise PackageError('Unexpected FatFs download redirect: ' + host)
                    while chunk := response.read(65536):
                        size += len(chunk)
                        if size > metadata['max_bytes']:
                            raise PackageError('FatFs download exceeds size limit.')
                        output.write(chunk)
                        h.update(chunk)
                        progress(f'Downloading FatFs: {size // 1024} KiB')
                if h.hexdigest() != metadata['sha256']:
                    raise PackageError('FatFs checksum mismatch; no package installed.')
                temporary.replace(cached)
            except URLError as error:
                raise PackageError('FatFs download failed: ' + str(error)) from error
            finally:
                temporary.unlink(missing_ok=True)

        def prepare(stage):
            read_archive()
            with zipfile.ZipFile(cached) as z:
                for name in FATFS_FILES:
                    (stage / name).write_bytes(z.read('source/' + name))
            (stage / 'UPSTREAM.md').write_text(
                'FatFs R0.16\nSource: ' + metadata['url'] + '\nSHA256: ' + metadata['sha256']
                + '\nUpstream copyright/license preserved.\n')
            check_fatfs(stage)
            return {'download_sha256': metadata['sha256'], 'source': 'official download'}

        return self._install('fatfs-r016', prepare, progress)

    def import_fatfs(self, archive, progress=lambda message: None):
        archive = Path(archive).expanduser()
        if not archive.is_file() or not zipfile.is_zipfile(archive):
            raise PackageError('Select the official FatFs R0.16 ZIP.')
        source_hash = digest(archive, progress)

        def prepare(stage):
            with zipfile.ZipFile(archive) as z:
                names = z.namelist()
                prefix = 'source/' if any(n.startswith('source/') for n in names) else ''
                for name in FATFS_FILES:
                    target = prefix + name
                    if target not in names:
                        raise PackageError('FatFs archive is missing ' + name)
                    (stage / name).write_bytes(z.read(target))
            (stage / 'UPSTREAM.md').write_text(
                'FatFs R0.16\nSource: local archive ' + archive.name
                + '\nSHA256: ' + source_hash + '\nUpstream copyright/license preserved.\n')
            check_fatfs(stage)
            return {'archive_sha256': source_hash, 'source': 'local FatFs archive'}

        return self._install('fatfs-r016', prepare, progress)

    def import_rtd(self, archive, progress=lambda message: None, require_assets=True):
        archive = Path(archive).expanduser()
        if not archive.is_file() or not zipfile.is_zipfile(archive):
            raise PackageError('Select the downloaded NXP RTD update-site ZIP.')
        source_hash = digest(archive, progress)

        def prepare(stage):
            extract_zip(archive, stage, progress)
            check_rtd(stage, require_assets=require_assets)
            version = detect_rtd_version(stage)
            return {'source': 'local NXP archive', 'archive_sha256': source_hash,
                    'archive_name': archive.name, 'detected_version': version}

        return self._install('nxp-rtd-701', prepare, progress)

    def open_rtd_download(self, open_browser=False):
        """Browser-assisted authenticated download. No installer is executed."""
        metadata = CATALOG['nxp-rtd-701']
        if not metadata['account_required']:
            raise PackageError('Catalog entry does not require an authenticated browser download.')
        if open_browser:
            import webbrowser
            webbrowser.open_new_tab(metadata['url'])
        return metadata['url']

    def remove(self, package_id, version=None):
        removed = []
        for record in self.list_installed():
            if record['id'] != package_id or (version and record['version'] != version):
                continue
            shutil.rmtree(record['directory'])
            removed.append(record['directory'])
        if not removed:
            raise PackageError('Package is not installed: ' + package_id
                               + (' ' + version if version else ''))
        return removed

    def verify(self, directory, progress=lambda message: None):
        return verify(directory, progress)

    def dependencies(self, package_ids):
        missing = set()
        for package_id in package_ids:
            for dependency in DEPENDENCIES.get(package_id, ()):
                if not any(record['id'] == dependency for record in self.list_installed()):
                    missing.add(dependency)
        return sorted(missing)

    def lock(self, directory, project_settings=None, packages=None):
        """Write a project-specific version lock; no network access is performed."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        settings = project_settings or {}
        requested = dict(packages or {})
        rtd_path = settings.get('rtd_path')
        if rtd_path and 'nxp-rtd-701' not in requested:
            version = detect_rtd_version(rtd_path)
            requested['nxp-rtd-701'] = version
        records = {}
        for package_id in requested:
            version = requested[package_id]
            path = self.resolve(package_id, version if version != '*' else None)
            manifest = self.verify(path)
            records[package_id] = {'version': manifest['version'],
                                   'directory': str(path), 'manifest_sha256': digest(path / 'package.json')}
        missing = self.dependencies(records)
        if missing:
            raise PackageError('Unresolved package dependencies: ' + ', '.join(missing))
        lock = {'schema': SCHEMA, 'generated_by': 'MCUConfigStudio',
                'packages': records, 'notes': 'Paths are local and portable only within this machine.'}
        (directory / 'firmware.lock.json').write_text(json.dumps(lock, indent=2) + '\n')
        return lock

    def load_lock(self, directory):
        path = Path(directory) / 'firmware.lock.json'
        try:
            lock = json.loads(path.read_text())
        except (OSError, ValueError) as error:
            raise PackageError('Missing or malformed firmware.lock.json') from error
        if lock.get('schema') != SCHEMA:
            raise PackageError('Unsupported firmware.lock.json schema: ' + str(lock.get('schema')))
        for package_id, entry in lock.get('packages', {}).items():
            if package_id not in CATALOG:
                raise PackageError('Unknown package in lock: ' + package_id)
            directory = Path(entry['directory'])
            if not directory.is_dir():
                raise PackageError('Locked package is not available offline: ' + str(directory))
            self.verify(directory)
        return lock
