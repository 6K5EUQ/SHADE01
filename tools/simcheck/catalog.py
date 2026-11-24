"""One line per cached flight: date, airborne time, modes, fixed-wing time. Duplicates (same start) are dropped."""
import sys, glob, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
from extract import load

NAV = {0: 'MAN', 1: 'ALT', 2: 'POS', 3: 'MIS', 4: 'LOI', 5: 'RTL', 15: 'STB', 17: 'TKO', 18: 'LND', 14: 'OFF'}


def summary(f):
    D = load(f)
    t = D['vehicle_land_detected/t']; landed = D['vehicle_land_detected/landed']
    air = float(np.sum(np.diff(t)[landed[:-1] < 0.5])) if len(t) > 1 else 0
    vt = D['vehicle_status/t']; nav = D['vehicle_status/nav_state'].astype(int); vty = D['vehicle_status/vehicle_type']
    fw = float(np.sum(np.diff(vt)[(vty[:-1] == 2)])) if len(vt) > 1 else 0
    modes = sorted({NAV.get(n, str(n)) for n in nav[D['vehicle_status/arming_state'] == 2]})
    h = -D['vehicle_local_position/z']
    start = dt.datetime.fromtimestamp(int(D['start_utc']) / 1e6 + 9 * 3600, dt.timezone.utc) if int(D['start_utc']) > 1e15 else None
    return dict(f=Path(f).name, air=air, fw=fw, modes=modes, hmax=float(h.max()) if len(h) else 0,
                gps_utc=int(D['start_utc']), aspd=D['params'].get('ASPD_SCALE_1'), thr_h=D['params'].get('MPC_THR_HOVER'))


if __name__ == '__main__':
    from extract import CACHE
    seen = {}
    for f in sorted(sys.argv[1:]):
        try:
            s = summary(f)
        except Exception as e:
            print('FAIL', f, e); continue
        key = (round(s['air']), round(s['hmax'], 1), round(s['fw']))
        if s['air'] < 20 or key in seen:
            continue
        seen[key] = 1
        print('%-36s air %5.0fs fw %4.0fs hmax %6.1f  %-22s aspd %.3f hover %.2f' % (s['f'], s['air'], s['fw'], s['hmax'], ','.join(s['modes']), s['aspd'] or 0, s['thr_h'] or 0))
