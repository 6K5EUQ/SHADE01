#!/usr/bin/env python3
"""비행장 주변 위성 타일을 미리 캐시에 받는다 (이미 있는 건 건너뜀)."""
import argparse
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from server import DEFAULT_CACHE, get_tile, http_fetch  # noqa: E402


def deg2tile(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def tiles_for(lat, lon, radius_km, z):
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * math.cos(math.radians(lat)))
    x0, y1 = deg2tile(lat - dlat, lon - dlon, z)
    x1, y0 = deg2tile(lat + dlat, lon + dlon, z)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lat', type=float, required=True)
    ap.add_argument('--lon', type=float, required=True)
    ap.add_argument('--radius-km', type=float, default=2.0)
    ap.add_argument('--zoom', default='14-19')
    ap.add_argument('--cache', default=str(DEFAULT_CACHE))
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    z0, _, z1 = a.zoom.partition('-')
    z0, z1 = int(z0), int(z1 or z0)
    cache = Path(a.cache)
    todo, total = [], 0
    for z in range(z0, z1 + 1):
        ts = tiles_for(a.lat, a.lon, a.radius_km, z)
        total += len(ts)
        todo += [t for t in ts if not (cache / str(t[0]) / str(t[1]) / f'{t[2]}.jpg').is_file()]
    print(f'타일 총 {total}장, 받을 것 {len(todo)}장 (이미 있음 {total - len(todo)})')
    if a.dry or not todo:
        return 0

    def one(t):
        for _ in range(3):  # 최초 + 재시도 2회
            if get_tile(cache, *t, fetch=http_fetch) is not None:
                return True
        return False

    done = fail = 0
    with ThreadPoolExecutor(4) as ex:
        for ok in ex.map(one, todo):
            done += ok
            fail += not ok
            if (done + fail) % 200 == 0:
                print(f'  {done + fail}/{len(todo)}', flush=True)
    print(f'완료 {done}장, 실패 {fail}장')
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
