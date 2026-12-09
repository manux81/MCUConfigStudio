"""Version information for the configurator.

``tools/version.sh`` writes ``src/version.py`` (git-ignored) from the current Git
checkout.  The fallback keeps a fresh checkout runnable without that step.
"""
from __future__ import annotations

APP_NAME = 'MCU Configuration Studio'

_FALLBACK = {
    'version': 'dev',
    'tag': 'dev',
    'branch': 'unknown',
    'commit': 'unknown',
    'sha': '',
    'build_id': None,
    'dirty': False,
}


def _generated():
    try:
        import version as generated
    except ImportError:
        return {}
    return {
        'version': getattr(generated, 'VERSION', _FALLBACK['version']),
        'tag': getattr(generated, 'GIT_TAG', _FALLBACK['tag']),
        'branch': getattr(generated, 'GIT_BRANCH', _FALLBACK['branch']),
        'commit': getattr(generated, 'GIT_COMMIT', _FALLBACK['commit']),
        'sha': getattr(generated, 'GIT_SHA', _FALLBACK['sha']),
        'build_id': getattr(generated, 'BUILD_ID', _FALLBACK['build_id']),
        'dirty': getattr(generated, 'DIRTY', _FALLBACK['dirty']),
    }


INFO = dict(_FALLBACK, **_generated())


def display():
    """Short version label shown in the window title.

    The dirty marker belongs to the version number, before any parenthetical
    note: ``v1.0 (name)`` becomes ``v1.0-dirty (name)``.
    """
    value = str(INFO['version'])
    if INFO['dirty'] and '-dirty' not in value:
        version, separator, note = value.partition(' (')
        if separator:
            return version + '-dirty' + separator + note
        return value + '-dirty'
    return value


def title():
    """Window title with the exact commit that produced the build."""
    commit = str(INFO['commit'])
    if commit and commit != 'unknown':
        return f"{APP_NAME} {display()} [{commit}]"
    return f"{APP_NAME} {display()}"


def details():
    """Multi-line version details shown in the About dialog."""
    build = f"0x{INFO['build_id']:08x}" if INFO['build_id'] is not None else 'not generated'
    return (f"Version: {display()}\n"
            f"Branch: {INFO['branch']}\n"
            f"Commit: {INFO['sha'] or INFO['commit']}\n"
            f"Build ID: {build}\n"
            f"Working tree: {'dirty' if INFO['dirty'] else 'clean'}")
