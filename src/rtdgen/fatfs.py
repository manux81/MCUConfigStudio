"""Integrate the user-defined FatFs export into the unified RTD project.

The upstream FatFs files still come from :mod:`middleware`.  They are staged in
a fresh directory because ``middleware.emit_user()`` is not reentrant, then the
application-facing files are moved into the generated project's ``Core/Src/``
and ``Core/Inc/`` directories.  No FatFs source is rewritten.
"""
import json
import shutil
import tempfile
from pathlib import Path


MOVE_FILES = (
    # Middleware layout
    ('Middlewares/Third_Party/FatFs/source/ff.c', 'Middlewares/Third_Party/FatFs/source/ff.c'),
    ('Middlewares/Third_Party/FatFs/source/ff.h', 'Middlewares/Third_Party/FatFs/source/ff.h'),
    ('Middlewares/Third_Party/FatFs/source/diskio.h', 'Middlewares/Third_Party/FatFs/source/diskio.h'),
    ('Middlewares/Third_Party/FatFs/source/ffunicode.c', 'Middlewares/Third_Party/FatFs/source/ffunicode.c'),
    ('Core/Src/user_diskio.c', 'Core/Src/user_diskio.c'),
    ('Core/Inc/ffconf.h', 'Core/Inc/ffconf.h'),
    ('Core/Inc/user_diskio.h', 'Core/Inc/user_diskio.h'),
    # Legacy flat layout
    ('src/ff.c', 'Middlewares/Third_Party/FatFs/source/ff.c'),
    ('src/user_diskio.c', 'Core/Src/user_diskio.c'),
    ('src/ffunicode.c', 'Middlewares/Third_Party/FatFs/source/ffunicode.c'),
    ('include/ff.h', 'Middlewares/Third_Party/FatFs/source/ff.h'),
    ('include/diskio.h', 'Middlewares/Third_Party/FatFs/source/diskio.h'),
    ('include/ffconf.h', 'Core/Inc/ffconf.h'),
    ('include/user_diskio.h', 'Core/Inc/user_diskio.h'),
    ('Middlewares/Third_Party/FatFs/UPSTREAM.md', 'docs/FatFs_UPSTREAM.md'),
    ('UPSTREAM.md', 'docs/FatFs_UPSTREAM.md'),
    ('middleware_manifest.json', 'docs/fatfs_manifest.json'),
)


def emit(root, project, settings):
    """Emit FatFs and return the CMake source paths added to the build."""
    import middleware

    root = Path(root)
    if not settings.get('enabled'):
        return []
    staging = Path(tempfile.mkdtemp(prefix='.rtdgen_fatfs_', dir=root))
    try:
        middleware.emit(project, staging)
        sources = []
        for source, target in MOVE_FILES:
            path = staging / source
            if not path.is_file():
                continue
            destination = root / target
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(destination))
            if target.endswith('.c') and (target.startswith('Core/Src/') or target.startswith('Middlewares/')):
                sources.append(target)
        manifest_path = root / 'docs' / 'fatfs_manifest.json'
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text())
            manifest['board_port'] = 'Core/Src/user_diskio.c'
            manifest['hardware_validated'] = False
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        return sorted(sources)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
