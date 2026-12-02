"""Fetch only the pinned MindAR browser runtime and its MIT license.

Run with the project's Python interpreter. No npm or Node runtime is needed.
"""
import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

URL = 'https://registry.npmjs.org/mind-ar/-/mind-ar-1.2.5.tgz'
SHA256 = 'e14a0f6e1bdd85beb757d72354999a967efcaaac2fc9a036ce1852ea2d6c5193'
FILES = ['mindar-image.prod.js', 'controller-mGt1s8dJ.js', 'ui-fBadYuor.js']


def install(archive, destination):
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise ValueError('MindAR package checksum mismatch; no files were installed.')
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as package:
        for filename in FILES:
            data = package.extractfile('package/dist/' + filename).read()
            (destination / filename).write_bytes(data)
        (destination / 'LICENSE').write_bytes(package.extractfile('package/LICENSE').read())
    print('Installed MindAR 1.2.5 browser runtime with verified package checksum.')


if __name__ == '__main__':
    static = Path(__file__).resolve().parents[2] / 'frontend/static'
    with urllib.request.urlopen(URL, timeout=60) as response:
        install(response.read(), static / 'vendor/mindar')
