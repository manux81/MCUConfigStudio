"""Project finalization and safe in-place regeneration.

Generators produce a fresh directory.  This module adds the conventional
project metadata (root linker, lock file, VS Code integration, ownership
manifest) and can merge a newly generated tree into an existing project
without deleting user application files or unmodified user code sections.
"""
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

MANIFEST = 'generated_files.json'
USER_BEGIN = re.compile(r'/\*\s*USER CODE BEGIN ([^*]+)\s*\*/')
USER_END = re.compile(r'/\*\s*USER CODE END ([^*]+)\s*\*/')
SKIP_DIRS = {'build', '.git', '__pycache__', '.venv'}
METADATA = {MANIFEST, 'firmware.lock.json', 'generation_report.json',
            'project.s32config', 'rtd_manifest.json'}

# Application layout used by all generators.
CORE_INC = 'Core/Inc'
CORE_SRC = 'Core/Src'
DRIVERS = 'Drivers'
MIDDLEWARES = 'Middlewares'

# One-time renames from the previous application file set.  USER CODE is
# carried into the new file; the old generated file is removed only when it can
# be migrated safely.
RENAMED_FILES = {
    'Core/Inc/s32k344_msp.h': 'Core/Inc/s32k344_hal_msp.h',
    'Core/Src/s32k344_msp.c': 'Core/Src/s32k344_hal_msp.c',
}


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as source:
        while chunk := source.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _files(root):
    root = Path(root)
    return sorted(path.relative_to(root).as_posix() for path in root.rglob('*')
                  if path.is_file() and not set(path.relative_to(root).parts) & SKIP_DIRS)


def _linker_name(project):
    return project.device + '_FLASH.ld'


def place_linker(dest, project, report=None):
    """Place the selected linker script at the project root, keeping legacy copies."""
    dest = Path(dest)
    name = _linker_name(project)
    root_linker = dest / name
    candidates = [dest / CORE_SRC / name, dest / 'src' / name,
                  dest / 'Drivers' / 'NXP' / 'Startup' / name, dest / 'linker' / name]
    source = next((path for path in candidates if path.is_file()), None)
    if source and not root_linker.exists():
        shutil.copy2(source, root_linker)
    if root_linker.exists():
        for cmake in dest.rglob('CMakeLists.txt'):
            text = cmake.read_text(errors='replace')
            for old in ('${CMAKE_CURRENT_SOURCE_DIR}/../../src/' + name,
                        '${CMAKE_CURRENT_SOURCE_DIR}/../../Core/Src/' + name,
                        '${CMAKE_CURRENT_SOURCE_DIR}/Drivers/NXP/Startup/' + name,
                        '${CMAKE_CURRENT_SOURCE_DIR}/linker/' + name):
                updated = text.replace(old, '${CMAKE_SOURCE_DIR}/' + name)
                if updated != text:
                    text = updated
            if text != cmake.read_text(errors='replace'):
                cmake.write_text(text)
        if report is not None:
            report.setdefault('structure', {})['linker'] = name
    return root_linker if root_linker.exists() else None


def write_vscode(dest, name):
    """Editor build/debug/flash integration. Commands are explicit and unverified templates."""
    vscode = Path(dest) / '.vscode'
    vscode.mkdir(parents=True, exist_ok=True)
    elf = '${workspaceFolder}/build/' + re.sub(r'\W', '_', name) + '.elf'
    (vscode / 'settings.json').write_text(json.dumps({
        'cmake.sourceDirectory': '${workspaceFolder}',
        'cmake.buildDirectory': '${workspaceFolder}/build',
        'cmake.configureOnOpen': False,
        'files.associations': {'*.ld': 'c', '*.S': 'asm'},
    }, indent=2) + '\n')
    (vscode / 'tasks.json').write_text(json.dumps({
        'version': '2.0.0',
        'tasks': [
            {'label': 'CMake configure', 'type': 'shell',
             'command': 'cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug', 'group': 'build'},
            {'label': 'CMake build', 'type': 'shell', 'command': 'cmake --build build',
             'group': {'kind': 'build', 'isDefault': True}},
            {'label': 'Flash (pyocd, if installed)', 'type': 'shell',
             'command': 'pyocd flash --target s32k344 ' + elf, 'problemMatcher': []},
            {'label': 'Flash (OpenOCD, if configured)', 'type': 'shell',
             'command': 'openocd -f interface/cmsis-dap.cfg -f target/s32k344.cfg '
                        '-c "program ' + elf + ' verify reset exit"', 'problemMatcher': []},
        ],
    }, indent=2) + '\n')
    (vscode / 'launch.json').write_text(json.dumps({
        'version': '0.2.0',
        'configurations': [{
            'name': 'S32K344 Cortex-Debug (pyocd)', 'type': 'cortex-debug',
            'request': 'launch', 'servertype': 'pyocd', 'device': 'S32K344',
            'executable': elf, 'cwd': '${workspaceFolder}', 'runToEntryPoint': 'main',
        }],
    }, indent=2) + '\n')


def write_manifest(dest):
    dest = Path(dest)
    files = {}
    for relative in _files(dest):
        if relative == MANIFEST:
            continue
        category = 'vendor' if relative.startswith(('Drivers/', 'Middlewares/')) else 'generated'
        files[relative] = {'sha256': sha256(dest / relative), 'owner': category}
    manifest = {'schema': 1, 'files': files,
                'notice': 'Only files listed here may be replaced or removed by regeneration.'}
    (dest / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    return manifest


def write_project_config(dest, project):
    dest = Path(dest)
    target = dest / 'project.s32config'
    if not target.exists():
        project.save(target)
    return target


NOTICE = ('/* MCU Configuration Studio: independent tool, not validated or supported by\n'
          ' * NXP. This output may differ from the NXP configuration tools (S32 Design\n'
          ' * Studio Config Tools, EB tresos); use the official NXP tools for production\n'
          ' * and functional-safety projects. Review and test before use on hardware. */\n')


def add_notice(dest):
    """Prefix the notice to every C/H/assembly file this tool wrote.

    Only files whose first line is our own "Generated ..." comment are touched;
    NXP sources and templates copied from the user's RTD keep their headers.
    """
    dest = Path(dest)
    for folder in ('Core', 'generated'):
        root = dest / folder
        if not root.is_dir():
            continue
        for path in root.rglob('*'):
            if path.suffix.lower() not in ('.c', '.h', '.s') or not path.is_file():
                continue
            text = path.read_text(errors='replace')
            if text.startswith('/* Generated') and not text.startswith(NOTICE):
                path.write_text(NOTICE + text)


def finalize(dest, project, report=None, rtd_path=None):
    """Apply the mandatory project layout to a generated tree."""
    dest = Path(dest)
    place_linker(dest, project, report)
    write_vscode(dest, project.name)
    write_project_config(dest, project)
    if rtd_path and project.project_settings.get('rtd_path') in ('', None):
        project.project_settings['rtd_path'] = str(rtd_path)
    try:
        import firmwarepackages
        firmwarepackages.write_project_lock(dest, project.project_settings)
    except (OSError, ValueError, KeyError):
        pass  # lock is metadata; never invalidate an otherwise valid generation
    manifest = write_manifest(dest)
    if report is not None:
        report['regeneration'] = {'manifest': MANIFEST,
                                  'owned_files': len(manifest['files']),
                                  'user_code_sections': True}
    return dest


def user_sections(text):
    """Return {name: body} for USER CODE BEGIN/END pairs."""
    result = {}
    starts = {}
    for match in USER_BEGIN.finditer(text):
        starts.setdefault(match.group(1).strip(), []).append(match.end())
    for match in USER_END.finditer(text):
        name = match.group(1).strip()
        if starts.get(name):
            start = starts[name].pop(0)
            result[name] = text[start:match.start()]
    return result


def merge_user_code(existing, generated, moved=()):
    """Carry USER CODE from ``existing`` into ``generated``.

    Every section of ``existing`` must exist in ``generated``, otherwise None is
    returned (user code would be lost).  Names in ``moved`` are exempt: they were
    relocated to another generated file by :func:`relocate_user_code`.
    """
    old = user_sections(existing)
    new = user_sections(generated)
    if not new:
        return None
    # Without existing USER CODE markers we cannot safely preserve external edits.
    if not old:
        return None
    for name, body in old.items():
        if name in moved and name not in new:
            continue
        pattern = re.compile(
            r'(/\*\s*USER CODE BEGIN ' + re.escape(name) + r'\s*\*/).*?(/\*\s*USER CODE END '
            + re.escape(name) + r'\s*\*/)', re.DOTALL)
        generated, count = pattern.subn(lambda m: m.group(1) + body + m.group(2), generated, count=1)
        if not count:
            return None
    return generated


def relocate_user_code(old_texts, new_texts):
    """Move USER CODE sections whose function moved to another generated file.

    ``old_texts``/``new_texts`` map relative paths to file text.  A section of an
    old file that no longer exists in the same new file is copied into the one
    new file that declares it (for example ``MX_CAN_Init_0`` moving between
    ``Core/Src/main.c`` and ``Core/Src/can.c`` when the per-peripheral file
    option changes).  Ambiguous names (``0``, ``Includes``...) are never moved.
    Returns ``(updated_new_texts, {old_path: set(moved names)})``.
    """
    owners = {}
    for path, text in new_texts.items():
        for name in user_sections(text):
            owners.setdefault(name, []).append(path)
    updated = dict(new_texts)
    moved = {}
    for path, text in old_texts.items():
        same = user_sections(new_texts.get(path, ''))
        for name, body in user_sections(text).items():
            if name in same or len(owners.get(name, ())) != 1:
                continue
            target = owners[name][0]
            pattern = re.compile(r'(/\*\s*USER CODE BEGIN ' + re.escape(name) + r'\s*\*/).*?'
                                 r'(/\*\s*USER CODE END ' + re.escape(name) + r'\s*\*/)', re.DOTALL)
            updated[target] = pattern.sub(lambda m: m.group(1) + body + m.group(2),
                                          updated[target], count=1)
            moved.setdefault(path, set()).add(name)
    return updated, moved


def _relocate_tree(old_root, new_root):
    """Apply :func:`relocate_user_code` from ``old_root`` into ``new_root`` files."""
    def texts(root):
        result = {}
        for relative in _files(root):
            if relative.endswith(('.c', '.h')):
                try:
                    result[relative] = (Path(root) / relative).read_text(errors='replace')
                except OSError:
                    pass
        return result
    new_texts = texts(new_root)
    updated, moved = relocate_user_code(texts(old_root), new_texts)
    for relative, text in updated.items():
        if text != new_texts[relative]:
            (Path(new_root) / relative).write_text(text)
    return moved


def migrate_renamed_files(source, target):
    """Carry USER CODE from legacy generated files into their new names."""
    migrated = []
    for old_name, new_name in RENAMED_FILES.items():
        old = target / old_name
        new_source = source / new_name
        new = target / new_name
        if not old.is_file() or not new_source.is_file() or new.exists():
            continue
        try:
            existing_text = old.read_text(errors='replace')
            generated_text = new_source.read_text(errors='replace')
        except OSError:
            continue
        old_sections = user_sections(existing_text)
        new_sections = user_sections(generated_text)
        if not new_sections:
            # A plain generated header can be renamed verbatim only when the
            # old file also has no USER CODE to preserve.
            updated = generated_text if not old_sections else None
        else:
            updated = merge_user_code(existing_text, generated_text)
        if updated is None:
            continue
        new.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(updated)
        old.unlink()
        migrated.append(new_name)
    return migrated


def preview(source, target, moved=None):
    """Describe changes without writing anything."""
    moved = moved or {}
    source, target = Path(source), Path(target)
    old_manifest = json.loads((target / MANIFEST).read_text()) if (target / MANIFEST).is_file() else {'files': {}}
    changes = []
    for relative in _files(source):
        generated = source / relative
        current = target / relative
        entry = old_manifest['files'].get(relative)
        if not current.exists():
            changes.append((relative, 'add'))
        elif relative in METADATA:
            changes.append((relative, 'update' if sha256(generated) != sha256(current) else 'unchanged'))
        elif entry and sha256(current) == entry['sha256']:
            # The manifest hash of a file written by an earlier merge includes the
            # user's USER CODE, so "unchanged since generation" does not mean "no
            # user code": carry the sections forward instead of overwriting them.
            if sha256(generated) == sha256(current):
                changes.append((relative, 'unchanged'))
                continue
            merged = merge_user_code(current.read_text(errors='replace'),
                                     generated.read_text(errors='replace'),
                                     moved.get(relative, ()))
            if merged is not None:
                changes.append((relative, 'merge-user-code'
                                if merged != generated.read_text(errors='replace') else 'update'))
            elif any(body.strip() for name, body in
                     user_sections(current.read_text(errors='replace')).items()
                     if name not in moved.get(relative, ())):
                # User code with no home in the new file: never drop it silently.
                changes.append((relative, 'conflict'))
            else:
                changes.append((relative, 'update'))
        elif merge_user_code(current.read_text(errors='replace'),
                             generated.read_text(errors='replace'),
                             moved.get(relative, ())) is not None:
            changes.append((relative, 'merge-user-code'))
        else:
            changes.append((relative, 'conflict'))
    for relative, entry in old_manifest['files'].items():
        if relative not in _files(source) and (target / relative).is_file() and sha256(target / relative) == entry['sha256']:
            changes.append((relative, 'remove-obsolete'))
    return changes


def regenerate(source, target):
    """Atomically-ish merge a generated tree into an existing project.

    User-owned files are never removed.  Modified generated files are kept and
    reported as conflicts unless they contain USER CODE sections that can be
    merged safely.  The previous tree is retained as a sibling backup.
    """
    source, target = Path(source), Path(target)
    if not target.exists():
        changes = preview(source, target)
        shutil.move(str(source), str(target))
        return {'changes': changes, 'backup': None}
    backup = target.with_name(target.name + '_backup_' + hashlib.sha256(str(target).encode()).hexdigest()[:8])
    if backup.exists():
        shutil.rmtree(backup)
    shutil.copytree(target, backup)
    staging = Path(tempfile.mkdtemp(prefix='.regen-', dir=target.parent))
    try:
        shutil.copytree(target, staging, dirs_exist_ok=True)
        migrated = migrate_renamed_files(source, staging)
        moved = _relocate_tree(staging, source)
        changes = preview(source, staging, moved)
        conflicts = [name for name, action in changes if action == 'conflict']
        if conflicts:
            raise ValueError('Refusing to overwrite externally modified generated files: '
                             + ', '.join(conflicts))
        old_manifest = json.loads((target / MANIFEST).read_text()) if (target / MANIFEST).is_file() else {'files': {}}
        for relative, action in changes:
            generated = source / relative
            current = staging / relative
            if action == 'unchanged':
                continue
            if action == 'remove-obsolete':
                current.unlink()
                continue
            current.parent.mkdir(parents=True, exist_ok=True)
            if action == 'merge-user-code':
                current.write_text(merge_user_code(current.read_text(errors='replace'),
                                                    generated.read_text(errors='replace'),
                                                    moved.get(relative, ())))
            else:
                shutil.copy2(generated, current)
        # User files and modified generated files are not part of the new manifest.
        for relative, entry in old_manifest['files'].items():
            path = staging / relative
            if path.is_file() and sha256(path) != entry['sha256'] and relative not in _files(source):
                continue
        write_manifest(staging)
        shutil.rmtree(target)
        staging.rename(target)
        return {'changes': changes, 'backup': str(backup), 'renamed': migrated}
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
