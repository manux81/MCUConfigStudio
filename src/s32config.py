#!/usr/bin/env python3
"""Command line front end for MCUConfigStudio.

The CLI uses the same model, validation and generation engine as the GUI:

    s32config validate project.s32config
    s32config generate project.s32config [--output DIR]
    s32config regenerate project.s32config --directory DIR [--preview]
    s32config build project.s32config
    s32config packages list [--json]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import boardgen
import codegen
import customgen
import firmwarepackages as packages
import rtdcan
import rtdgen
import validation
from config import Config
from nxpdb import device_db

import firmwarepackages as _packages
DEFAULT_PACKAGE_ROOT = _packages.default_root()


def load_project(path):
    path = Path(path).expanduser().resolve()
    data = json.loads(path.read_text())
    device = data.get('device', data.get('target', 'S32K344').split('-')[0])
    project = Config(device_db(device))
    project.load(path)
    return project, path


def generate_project(project, output):
    from projectplan import DEFAULT_PROFILE
    profile = project.project_settings.get('generation_profile', DEFAULT_PROFILE)
    if profile == rtdcan.PROFILE:
        return rtdcan.generate(project, output)
    if profile == rtdgen.PROFILE:
        return rtdgen.generate(project, output)
    if profile == customgen.PROFILE:
        return customgen.generate(project, output)
    if profile == boardgen.PROFILE:
        return boardgen.generate(project, output)
    if profile == boardgen.SCAFFOLD:
        return codegen.generate(project, output)
    raise packages.PackageError('Unknown generation profile: ' + str(profile))


def command_validate(args, parser):
    project, path = load_project(args.project)
    issues = validation.validate_project(project, check_vendor=args.vendor)
    if args.json:
        print(json.dumps({'project': str(path), 'issues': validation.as_dicts(issues)}, indent=2))
    else:
        for item in issues:
            print(f'{item.severity.upper():7} {item.code}: {item.message}')
    return 2 if any(item.severity == 'error' for item in issues) else 0


def command_generate(args, parser):
    project, path = load_project(args.project)
    output = Path(args.output).expanduser() if args.output else Path(
        project.project_settings.get('location') or path.parent / (project.name + '_generated'))
    destination, report = generate_project(project, output)
    print(destination)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report.get('metadata_only', []):
            print('Metadata only: ' + item)
        for item in report.get('not_generated', []):
            print('Not generated: ' + item)
    return 0


def command_regenerate(args, parser):
    import generation
    project, path = load_project(args.project)
    target = Path(args.directory).expanduser().resolve()
    if not target.is_dir():
        parser.exit(2, 'Regeneration target must already exist: ' + str(target) + '\n')
    preview_only = args.preview
    with tempfile.TemporaryDirectory(prefix='.s32-regen-', dir=target.parent) as staging:
        source, report = generate_project(project, staging)
        changes = generation.preview(source, target)
        if preview_only:
            for name, action in changes:
                print(action + ': ' + name)
            return 0
        result = generation.regenerate(source, target)
        for name, action in result['changes']:
            print(action + ': ' + name)
        if result['backup']:
            print('Backup: ' + result['backup'])
    return 0


def command_build(args, parser):
    project, path = load_project(args.project)
    directory = Path(args.directory).expanduser() if args.directory else Path(
        project.project_settings.get('location') or path.parent / (project.name + '_generated'))
    if not (directory / 'CMakeLists.txt').is_file():
        parser.exit(2, 'No generated CMake project found at ' + str(directory) + '\n')
    preset = args.preset
    configure = ['cmake', '--preset', preset] if preset else ['cmake', '-S', str(directory), '-B', str(directory / 'build')]
    if not preset and not (directory / 'build' / 'CMakeCache.txt').is_file():
        toolchain = directory / 'cmake' / 'arm-none-eabi.cmake'
        if toolchain.is_file():
            configure.append('-DCMAKE_TOOLCHAIN_FILE=' + str(toolchain))
    build = ['cmake', '--build', '--preset', preset] if preset else ['cmake', '--build', str(directory / 'build')]
    for command in (configure, build):
        print('+ ' + ' '.join(command))
        result = subprocess.run(command, cwd=directory)
        if result.returncode:
            return result.returncode
    return 0


def command_packages(args, parser):
    store = packages.PackageStore(args.package_root)
    progress = (lambda message: None) if args.quiet else print
    action = args.action

    if action == 'list':
        data = {'available': store.list_available(), 'installed': store.list_installed()}
        if args.json:
            print(json.dumps(data, indent=2))
        else:
            print('Available packages:')
            for item in data['available']:
                auth = ' (authenticated browser download)' if item['account_required'] else ''
                print(f"  {item['id']} {item['version']}: {item['name']}{auth}")
            print('Installed packages:')
            for item in data['installed']:
                state = 'OK' if item['verified'] else 'MODIFIED'
                print(f"  {item['id']} {item['version']} [{state}] {item['directory']}")
        return 0
    if action == 'download-fatfs':
        print(store.download_fatfs(progress))
        return 0
    if action == 'import-rtd':
        print(store.import_rtd(args.archive, progress))
        return 0
    if action == 'import-fatfs':
        print(store.import_fatfs(args.archive, progress))
        return 0
    if action == 'remove':
        for item in store.remove(args.id, args.version):
            print('Removed ' + item)
        return 0
    if action == 'verify':
        print(json.dumps(store.verify(args.directory, progress), indent=2))
        return 0
    if action == 'lock':
        project, path = load_project(args.project)
        directory = args.directory or path.parent
        print(json.dumps(store.lock(directory, project.project_settings), indent=2))
        return 0
    if action == 'open-rtd-download':
        print(store.open_rtd_download(open_browser=args.open_browser))
        return 0
    parser.exit(2, 'Unknown package action\n')


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subs = parser.add_subparsers(dest='command', required=True)

    validate = subs.add_parser('validate', help='validate a .s32config project')
    validate.add_argument('project', type=Path)
    validate.add_argument('--vendor', action='store_true', help='also verify the local RTD installation')
    validate.add_argument('--json', action='store_true')
    validate.set_defaults(handler=command_validate)

    generate = subs.add_parser('generate', help='generate a firmware project')
    generate.add_argument('project', type=Path)
    generate.add_argument('--output', type=Path)
    generate.add_argument('--json', action='store_true')
    generate.set_defaults(handler=command_generate)

    regenerate = subs.add_parser('regenerate', help='safely merge regeneration into an existing project')
    regenerate.add_argument('project', type=Path)
    regenerate.add_argument('--directory', type=Path, required=True)
    regenerate.add_argument('--preview', action='store_true')
    regenerate.set_defaults(handler=command_regenerate)

    build = subs.add_parser('build', help='configure and build a generated project')
    build.add_argument('project', type=Path)
    build.add_argument('--directory', type=Path)
    build.add_argument('--preset')
    build.set_defaults(handler=command_build)

    package = subs.add_parser('packages', help='manage local firmware packages')
    package.add_argument('--package-root', type=Path, default=DEFAULT_PACKAGE_ROOT)
    package.add_argument('--quiet', action='store_true')
    package.add_argument('--json', action='store_true')
    package_subs = package.add_subparsers(dest='action', required=True)
    package_subs.add_parser('list')
    package_subs.add_parser('download-fatfs')
    imp = package_subs.add_parser('import-rtd')
    imp.add_argument('archive', type=Path)
    imp = package_subs.add_parser('import-fatfs')
    imp.add_argument('archive', type=Path)
    remove = package_subs.add_parser('remove')
    remove.add_argument('id')
    remove.add_argument('--version')
    verify = package_subs.add_parser('verify')
    verify.add_argument('directory', type=Path)
    lock = package_subs.add_parser('lock')
    lock.add_argument('project', type=Path)
    lock.add_argument('--directory', type=Path)
    browser = package_subs.add_parser('open-rtd-download')
    browser.add_argument('--open-browser', action='store_true')
    package.set_defaults(handler=command_packages)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args, parser) or 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print('error: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
