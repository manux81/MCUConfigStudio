import paths
import json
import re
from pathlib import Path
from model import Database,Route
DEVICES=('S32K344','S32K358')

def available_devices():
    extra = {p.stem for p in paths.DATABASE.glob('S32K3*.json')
             if re.fullmatch(r'S32K3\d{2}', p.stem)
             and all((paths.DATABASE / (p.stem + suffix)).is_file()
                     for suffix in ('-padmask.json', '-resources.json'))}
    return (*DEVICES, *sorted(extra - set(DEVICES)))
MISSING=('The {device} device database is not installed. It is generated from your own NXP '
         'S32K3XXRM reference manual (database/README.md): python3 tools/import_nxp.py S32K3XXRM.pdf')
def device_db(device):
    if device not in available_devices():raise ValueError('Unsupported device or missing imported database')
    path=paths.DATABASE/f'{device}.json'
    if not path.is_file():
        raise ValueError(MISSING.format(device=device))
    d=json.loads(path.read_text())
    db=Database([Route(r['name'],registers=tuple(tuple(x) for x in r['registers'])) for r in d['routes']],d['source'],True)
    db.physical={int(k):v for k,v in d['physical'].items()};db.device=device
    return db
