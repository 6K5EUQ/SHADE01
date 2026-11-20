"""Copernicus GLO-30 타일에서 미션 탭용 지형 격자를 잘라 web/public/terrain/ 에 쓴다.

    python make_dem.py <Copernicus_DSM_COG_10_N35_00_E128_00_DEM.tif> [lat lon half_deg [half_lon_deg]]

타일은 계정 없이 받는다:
    https://copernicus-dem-30m.s3.amazonaws.com/<이름>/<이름>.tif
읽기에 tifffile·imagecodecs·numpy 가 필요하다 (한 번만 돌리는 도구라 저장소 의존성에 넣지 않았다).

출력: dem.bin (int16 LE, 0.1 m 단위, 북→남 행) + dem.json (lat0·lon0 = 첫 화소 중심, 간격 1″).
GLO-30 은 화소 중심 기준(PixelIsPoint)이다. 출처 표기는 README.md.
"""
import json
import sys
from pathlib import Path

import numpy as np
import tifffile

OUT = Path(__file__).resolve().parents[2] / 'web' / 'public' / 'terrain'
STEP = 1 / 3600


def main(tif, lat=35.181, lon=128.554, half=0.1, half_lon=None):
    half_lon = half if half_lon is None else half_lon
    t = tifffile.TiffFile(tif)
    g = t.geotiff_metadata
    lon_tl, lat_tl = g['ModelTiepoint'][3], g['ModelTiepoint'][4]
    a = t.pages[0].asarray()
    r0, r1 = round((lat_tl - (lat + half)) / STEP), round((lat_tl - (lat - half)) / STEP)
    c0, c1 = round((lon - half_lon - lon_tl) / STEP), round((lon + half_lon - lon_tl) / STEP)
    r0, c0 = max(r0, 0), max(c0, 0)
    r1, c1 = min(r1, a.shape[0] - 1), min(c1, a.shape[1] - 1)
    sub = a[r0:r1 + 1, c0:c1 + 1]
    OUT.mkdir(parents=True, exist_ok=True)
    np.round(sub * 10).astype('<i2').tofile(OUT / 'dem.bin')
    meta = {'lat0': lat_tl - r0 * STEP, 'lon0': lon_tl + c0 * STEP, 'step': STEP,
            'rows': sub.shape[0], 'cols': sub.shape[1], 'scale': 0.1, 'src': Path(tif).name}
    (OUT / 'dem.json').write_text(json.dumps(meta) + '\n')
    print(meta, f'{sub.min():.1f}~{sub.max():.1f} m')


if __name__ == '__main__':
    main(sys.argv[1], *map(float, sys.argv[2:6]))
