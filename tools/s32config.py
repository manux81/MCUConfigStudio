#!/usr/bin/env python3
"""Command-line interface of MCU Configuration Studio (engine: src/s32config.py).

    python tools/s32config.py validate project.s32config
    python tools/s32config.py generate project.s32config --output ./build-project
    python tools/s32config.py packages import-rtd ~/Downloads/<RTD 7.0.1>.zip
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from s32config import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main())
