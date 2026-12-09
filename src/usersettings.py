"""Per-computer settings shared by the GUI, the command line and the generators.

Stored as JSON in ``~/.s32config/settings.json`` (``S32_USER_SETTINGS``
overrides the file, e.g. in tests).  Settings that depend on where things are
installed on this computer, such as the NXP RTD folder, live here and never in
project files, so projects can be shared with other people as they are.
"""
import json
import os
from pathlib import Path

ENV = 'S32_USER_SETTINGS'


def path():
    return Path(os.environ.get(ENV) or Path.home() / '.s32config' / 'settings.json').expanduser()


def load():
    try:
        data = json.loads(path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get(key, default=None):
    return load().get(key, default)


def set(key, value):
    data = load()
    if value in (None, ''):
        data.pop(key, None)
    else:
        data[key] = value
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    temporary.replace(target)


def rtd_path():
    """The NXP RTD folder chosen on this computer ('' when none)."""
    return str(get('rtd_path') or '').strip()


def set_rtd_path(value):
    set('rtd_path', str(value or '').strip())
