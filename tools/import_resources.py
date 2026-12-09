"""Deprecated entry point: ``tools/import_nxp.py`` now builds every database file.

Kept so existing instructions keep working:
    python tools/import_resources.py /path/to/S32K3XXRM.pdf
"""
import sys

import import_nxp

if __name__ == '__main__':
    sys.exit(import_nxp.main(sys.argv[1:]))
