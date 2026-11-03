#!/usr/bin/env python3
"""Package the dependency-free panel in the official flat ZIP .foxe format."""
import json
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parents[1]
source = root / 'extensions/erpm-limit'
manifest = json.loads((source / 'package.json').read_text())
target = root / 'dashboards' / f"{manifest['publisher']}.{manifest['name']}-{manifest['version']}.foxe"
with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
    for name in ('package.json', 'README.md', 'CHANGELOG.md', manifest['main']):
        info = zipfile.ZipInfo(name, date_time=(2026, 10, 14, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, (source / name).read_bytes())
print(target)
bundle = root / 'dashboards/manual-dashboard-slider.zip'
with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
    for path in (target, root / 'dashboards/manual-controls.json',
                 root / 'dashboards/INSTALL-WINDOWS.md'):
        info = zipfile.ZipInfo(path.name, date_time=(2026, 10, 14, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, path.read_bytes())
print(bundle)
