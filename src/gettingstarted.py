"""Getting Started guide: the steps that make MCU Configuration Studio operational.

Pure data and environment checks (no Qt), shown by ``welcomeview.WelcomeDialog``
at startup unless the user turned it off.  Each step can carry a ``check`` that
reports whether that step is already done on this machine.
"""
import paths
import glob
import html
import os
import re
import shlex
import shutil
from pathlib import Path

ROOT = paths.ROOT
IMAGES = ROOT / 'assets' / 'welcome'
SETTING = 'showGettingStarted'
ENV = 'S32_STUDIO_WELCOME'          # 1 = always show, 0 = never show

# GUI apps started from Finder/Dock get a minimal PATH; look where the usual
# installers put the tools too.
EXTRA_PATHS = ('/opt/homebrew/bin', '/usr/local/bin',
               *sorted(glob.glob('/Applications/ArmGNUToolchain/*/arm-none-eabi/bin')))


def which(name):
    path = os.pathsep.join([os.environ.get('PATH', ''), *EXTRA_PATHS])
    return shutil.which(name, path=path)


def check_database():
    try:
        import nxpdb
        found = []
        for device in nxpdb.available_devices():
            try:
                nxpdb.device_db(device)
                found.append(device)
            except Exception:
                pass
    except Exception:
        found = []
    if found:
        return True, 'Installed: ' + ', '.join(found)
    return False, 'Not installed yet'


def check_rtd():
    """The RTD folder chosen on this computer, or one found automatically."""
    import usersettings
    chosen = usersettings.rtd_path()
    if chosen:
        if Path(chosen).expanduser().exists():
            return True, 'Selected: ' + Path(chosen).expanduser().name
        return False, 'Folder not found, select it again: ' + chosen
    try:
        import firmwarepackages
        location = firmwarepackages.resolve_rtd('')
    except Exception:
        location = None
    if location and Path(str(location)).exists():
        return True, 'Found automatically: ' + Path(str(location)).name
    return False, 'No RTD folder selected yet'


def check_toolchain():
    missing = [tool for tool in ('arm-none-eabi-gcc', 'cmake') if not which(tool)]
    if not missing:
        return True, 'arm-none-eabi-gcc and cmake found'
    return False, 'Missing: ' + ', '.join(missing)


def check_flasher():
    home = Path.home()
    candidates = [which('pyocd'), *(str(p) for p in (home / 'pyocd-x86/bin/pyocd',
                                                      home / 'pyocd-env/bin/pyocd') if p.is_file())]
    found = [c for c in candidates if c]
    if found:
        return True, 'pyOCD found'
    return False, 'pyOCD not found'


STEPS = (
    {
        'key': 'welcome', 'image': '1-welcome.svg',
        'title': 'Welcome to MCU Configuration Studio',
        'body': (
            '<p>Configure the pins, clock tree and peripherals of NXP S32K3 '
            'microcontrollers (S32K344, S32K358) and generate a ready-to-build '
            'firmware project based on NXP RTD drivers.</p>'
            '<p>This guide walks through the one-time setup and the everyday '
            'workflow. Steps marked <b>&#10003;</b> are already done on this '
            'computer.</p>'
            '<p style="color:#8999a4">Independent tool, not affiliated with NXP. '
            'The generated RTD configuration code is not validated or supported by '
            'NXP and may differ from the output of the NXP configuration tools: use '
            'it for prototyping and evaluation, and the official NXP tools for '
            'production and functional-safety projects. See Help &rsaquo; License '
            'and Disclaimer.</p>'),
    },
    {
        'key': 'database', 'image': '2-database.svg', 'check': check_database,
        'title': 'Install the device database',
        'body': (
            '<p>Pin multiplexing, pad masks, DMA and interrupt data come from your '
            'own copy of the NXP <b>S32K3XX Reference Manual</b> '
            '(S32K3XXRM.pdf, free download from nxp.com after sign-in). They are '
            'not shipped with the tool.</p>'
            '<p>In Terminal, run once (creates the Python environment if needed):</p>'
            '<pre>cd @ROOT@\n'
            'python3 -m venv .venv\n'
            'source .venv/bin/activate\n'
            'python -m pip install -r requirements.txt -r requirements-tools.txt\n'
            'python tools/import_nxp.py ~/Downloads/S32K3XXRM.pdf</pre>'
            '<p>This writes the databases to <code>database/</code>. Restart the '
            'application afterwards.</p>'),
    },
    {
        'key': 'rtd', 'image': '3-rtd.svg', 'check': check_rtd,
        'title': 'Select your NXP RTD 7.0.1 folder',
        'body': (
            '<p>Code generation uses the NXP Real-Time Drivers (RTD) for S32K3, '
            'version 7.0.1. They are NXP software: each user downloads them from '
            'NXP and accepts NXP\'s license.</p>'
            '<ol>'
            '<li>Sign in at <a href="https://www.nxp.com">nxp.com</a> (free account) '
            'and search for <b>S32K3 Real-Time Drivers</b>.</li>'
            '<li>Download version <b>7.0.1</b>, the update-site ZIP (its name looks like '
            '<code>SW32K3_S32M27x_RTD_R23-11_7.0.1_…_updatesite.zip</code>), and '
            'extract it into any folder you like.</li>'
            '<li>In <b>Project Manager &rsaquo; Project &rsaquo; MCU and Firmware '
            'Package</b>, click <b>Browse…</b> next to <b>NXP RTD folder</b> and '
            'select that folder.</li>'
            '</ol>'
            '<p>You do this once per computer: the choice is used by every project '
            'and is never written into project files, so projects can be shared. '
            'The RTD stays where it is; generated firmware projects receive only '
            'the driver sources they use.</p>'),
    },
    {
        'key': 'project', 'image': '4-project.svg',
        'title': 'Start a project',
        'body': (
            '<p>On the <b>Home</b> page choose <b>Start my project from MCU…</b> to '
            'pick a device, or <b>Start my project from board…</b> for a known '
            'board such as the <b>FRDM-A-S32K344</b>: its LEDs, buttons, debug UART '
            'and CAN pins are then pre-configured.</p>'
            '<p>Save the project with <b>File &rsaquo; Save</b> (Ctrl+S). The '
            '<code>.s32.json</code> file holds every decision and can be reopened '
            'at any time.</p>'),
    },
    {
        'key': 'configure', 'image': '5-configure.svg',
        'title': 'Configure pins, clock and peripherals',
        'body': (
            '<ul>'
            '<li><b>Pinout</b>: click a pad to assign a signal; give it a user label '
            '(it becomes a <code>&lt;LABEL&gt;_PIN</code> macro).</li>'
            '<li><b>Clock</b>: set the clock tree or use <i>Resolve</i> to reach a '
            'core frequency with the PLL; limits are checked live.</li>'
            '<li><b>Peripherals</b>: CAN, LPUART, LPSPI, LPI2C, ADC, eMIOS, plus '
            'NVIC priorities and DMA requests.</li>'
            '</ul>'
            '<p>The <b>Validation</b> page lists conflicts before you generate.</p>'),
    },
    {
        'key': 'generate', 'image': '6-generate.svg',
        'title': 'Generate the firmware project',
        'body': (
            '<p>In <b>Project Manager</b> set the <i>Project location</i> and, for a '
            'complete RTD project, the backend <i>Unified RTD firmware generator</i>. '
            'Optionally enable <i>one .c/.h pair per peripheral</i>.</p>'
            '<p>Press <b>GENERATE CODE</b> (Ctrl+G). Write your code only between '
            '<code>USER CODE BEGIN</code> / <code>END</code> markers: it is kept '
            'when you change the configuration and generate again.</p>'),
    },
    {
        'key': 'build', 'image': '7-build.svg', 'check': check_toolchain,
        'title': 'Build',
        'body': (
            '<p>Install the Arm GNU toolchain and CMake once (macOS with Homebrew):</p>'
            '<pre>brew install --cask gcc-arm-embedded\nbrew install cmake</pre>'
            '<p>Then, in the generated project folder:</p>'
            '<pre>cmake --preset Debug\ncmake --build --preset Debug</pre>'
            '<p>The ELF, HEX and BIN files are written to <code>build/</code>.</p>'),
    },
    {
        'key': 'flash', 'image': '8-flash.svg', 'check': check_flasher,
        'title': 'Flash and run',
        'body': (
            '<p>The FRDM-A-S32K344 on-board debugger is a PEmicro OpenSDA probe. '
            'Flash it with pyOCD and its PEmicro plug-in:</p>'
            '<pre>python3 -m venv ~/pyocd-env\n'
            '~/pyocd-env/bin/pip install "pyocd[pemicro]"\n'
            '~/pyocd-env/bin/pyocd flash -t s32k344 build/&lt;project&gt;.elf</pre>'
            '<p><b>Apple Silicon:</b> the PEmicro library is Intel-only. Create the '
            'environment with <code>arch -x86_64 /usr/bin/python3 -m venv '
            '~/pyocd-x86</code> and run pyOCD with <code>arch -x86_64</code> '
            '(Rosetta).</p>'
            '<p>Disconnect external buses you have not reviewed and check the board '
            'jumpers before running a new configuration.</p>'),
    },
)


def image(step):
    return IMAGES / step['image']


def status(step):
    """(done, detail) for steps with a check, None otherwise.  Never raises."""
    check = step.get('check')
    if not check:
        return None
    try:
        return check()
    except Exception as error:  # a broken check must not break the dialog
        return False, str(error)


def first_pending():
    """Index of the first setup step not yet done (0 when everything is ready)."""
    for index, step in enumerate(STEPS):
        result = status(step)
        if result is not None and not result[0]:
            return index
    return 0


def index_of(key):
    return next(i for i, step in enumerate(STEPS) if step['key'] == key)


def should_show(settings_value, environ=None):
    """Startup decision from the stored setting and the S32_STUDIO_WELCOME override."""
    value = (environ if environ is not None else os.environ).get(ENV)
    if value in ('0', '1'):
        return value == '1'
    if settings_value is None:
        return True
    return str(settings_value).lower() not in ('false', '0', 'no')


def segments(body):
    """Split a step body into ('html', text) and ('code', command) parts.

    <pre> blocks become commands shown with a copy button; their HTML entities
    are decoded so the clipboard gets exactly what the shell expects.
    """
    parts = []
    for index, chunk in enumerate(re.split(r'<pre>(.*?)</pre>', body, flags=re.S)):
        if index % 2:
            parts.append(('code', html.unescape(chunk)))
        elif chunk.strip():
            parts.append(('html', chunk.strip()))
    return parts


def root_for_shell(root=None, home=None):
    """Repository folder as typed in a terminal: ``~/...`` under home, quoted if needed."""
    root = Path(root or ROOT)
    home = Path(home or Path.home())
    try:
        relative = root.relative_to(home)
    except ValueError:
        return shlex.quote(str(root))
    text = relative.as_posix()
    if text == '.':
        return '~'
    return '~/' + (text if shlex.quote(text) == text else shlex.quote(text))


def body(step):
    """Step HTML with this installation's folder filled into the commands."""
    return step['body'].replace('@ROOT@', html.escape(root_for_shell()))
