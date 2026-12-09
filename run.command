#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
source .venv/bin/activate
if ! python -c 'from PySide6.QtWidgets import QApplication' >/dev/null 2>&1; then
  python -m pip install -r requirements.txt
fi
# Refresh Git-derived metadata before launch, so a new tag is visible
# without regenerating version.py by hand. Non-fatal outside a Git checkout.
bash tools/version.sh . || true
exec python src/app.py
