"""Repository locations used by the application modules in ``src/``.

Data and resources live next to ``src/`` at the repository root: ``assets/``,
``database/``, ``firmware/``, ``third_party/`` and ``packages/``.
"""
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
ASSETS = ROOT / 'assets'
DATABASE = ROOT / 'database'
FIRMWARE = ROOT / 'firmware'
THIRD_PARTY = ROOT / 'third_party'
PACKAGES = ROOT / 'packages'
