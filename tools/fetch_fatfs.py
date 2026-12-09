"""Fetch the supported FatFs release directly from the author's distribution.

Run: python tools/fetch_fatfs.py
The release is pinned because generated configuration and disk APIs depend on it.
"""
import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile

URL = 'https://elm-chan.org/fsw/ff/arc/ff16.zip'
SHA256 = '99f7dc1f7e095356e4a9e3dbe29959090d8b948afe2bbc5441e52fdf4b85449e'
FILES = ('ff.c', 'ff.h', 'ffconf.h', 'diskio.h', 'ffunicode.c')


def fetch(destination):
    with urllib.request.urlopen(URL, timeout=20) as response:
        data = response.read(8 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('FatFs archive checksum mismatch; installed files were not changed.')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        contents = {name: archive.read('source/' + name) for name in FILES}
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for name, content in contents.items():
        (destination / name).write_bytes(content)
    (destination / 'UPSTREAM.md').write_text(
        f'FatFs R0.16 from {URL}\nArchive SHA256: {SHA256}\n'
        'Downloaded using tools/fetch_fatfs.py. Upstream copyright and license retained.\n'
        'Official distribution: https://elm-chan.org/fsw/ff/ (release ZIP; no Git source advertised).\n')
    return destination


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path,
                        default=Path(__file__).resolve().parents[1] / 'third_party/fatfs')
    args = parser.parse_args()
    print(fetch(args.destination))
