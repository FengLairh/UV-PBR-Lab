# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
base=Path(__file__).resolve().parent
target=base/'dist'/'UV_PBR_Lab_0.3.0_preview.zip'
target.parent.mkdir(exist_ok=True)
with ZipFile(target,'w',compression=ZIP_DEFLATED) as z:
    for p in sorted((base/'uv_pbr_pipeline').glob('*.py')):
        z.write(p,p.relative_to(base))
    z.write(base/'LICENSE','uv_pbr_pipeline/LICENSE')
    z.write(base/'README.md','uv_pbr_pipeline/README.md')
with ZipFile(target) as z: assert z.testzip() is None
print(target)
