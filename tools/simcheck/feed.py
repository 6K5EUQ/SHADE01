"""Cached log -> JSON feed for replay.mjs (inputs, wind, logged state). Prints the feed path."""
import sys, json, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
from extract import load, CACHE


def eul(D, p):
    w, x, y, z = (D[p + '[%d]' % i] for i in range(4))
    r = np.degrees(np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
    pi = np.degrees(np.arcsin(np.clip(2 * (w * y - z * x), -1, 1)))
    ya = np.degrees(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    return r, pi, ya


def _grid(vn, ve, vd, cas, k=None):
    g = np.arange(-10, 10.01, 0.1)
    best = None
    for a in g:
        d = np.sqrt((vn - a) ** 2 + (ve[None, :] - g[:, None]) ** 2 + vd ** 2)
        kk = (d * cas).sum(1) / (cas ** 2).sum() if k is None else np.full(len(g), k)
        e = ((d - kk[:, None] * cas) ** 2).mean(1)
        j = int(np.argmin(e))
        if best is None or e[j] < best[0]:
            best = (float(e[j]), float(a), float(g[j]), float(kk[j]))
    return best


def fit_wind(D, chunk=60.0):
    """Fixed-wing flight: k = true airspeed / FC calibrated airspeed (whole flight) and the wind (n, e) per `chunk` seconds,
    least squares |ground velocity - wind| = k * CAS. The EKF wind leans on the same pitot, so it carries its error."""
    if 'vehicle_status/t' not in D:
        return None
    T = np.arange(0, D['vehicle_local_position/t'][-1], 0.2)
    H = lambda tt, v: v[np.clip(np.searchsorted(tt, T, side='right') - 1, 0, len(v) - 1)]
    fw = (H(D['vehicle_status/t'], D['vehicle_status/vehicle_type']) == 2) & (H(D['vehicle_status/t'], D['vehicle_status/in_transition_mode']) == 0)
    if fw.sum() < 100:
        return None
    I = lambda k: np.interp(T, D[k.split('/')[0] + '/t'], D[k])
    vn, ve, vd, cas = I('vehicle_local_position/vx'), I('vehicle_local_position/vy'), I('vehicle_local_position/vz'), I('airspeed_validated/calibrated_airspeed_m_s')
    e, a, b, k = _grid(vn[fw], ve[fw], vd[fw], cas[fw])
    # 선회율로 다시 — 정상선회 yaw rate = g·tanφ / V_air. 같은 롤에서 더 빨리 돌면 실제 공기속도가 그만큼 낮다
    r, _, y = eul(D, 'vehicle_attitude/q')
    roll = np.interp(T, D['vehicle_attitude/t'], r); yaw = np.interp(T, D['vehicle_attitude/t'], np.degrees(np.unwrap(np.radians(y))))
    yr = np.gradient(yaw, T); V = np.hypot(vn - a, ve - b)
    m = fw & (np.abs(roll) > 8) & (np.abs(roll) < 35)
    pred = np.degrees(9.81 * np.tan(np.radians(roll)) / np.maximum(V, 5))
    ratio = float(np.sum(pred[m] * yr[m]) / np.sum(pred[m] ** 2)) if m.sum() > 200 else 1.0
    k_pos = k
    k = k / ratio
    e, a, b, _ = _grid(vn[fw], ve[fw], vd[fw], cas[fw], k)
    out = {'k': round(k, 4), 'k_pos': round(k_pos, 4), 'turn': round(ratio, 4), 'rms': round(math.sqrt(e), 2), 'wn': round(a, 2), 'we': round(b, 2), 't': [], 'n': [], 'e': []}
    t0, t1 = T[fw][0], T[fw][-1]
    # 차압 영점 오차 — 천이 중(실제 3 m/s 이상) CAS = sqrt(u² − 2·off/ρ) / k 로 맞춘다
    tr = (H(D['vehicle_status/t'], D['vehicle_status/in_transition_mode']) == 1) & (H(D['vehicle_status/t'], D['vehicle_status/vehicle_type']) == 1)
    r_, _, y_ = eul(D, 'vehicle_attitude/q'); yy = np.radians(np.interp(T, D['vehicle_attitude/t'], np.degrees(np.unwrap(np.radians(y_)))))
    u = (vn - a) * np.cos(yy) + (ve - b) * np.sin(yy)
    m = tr & (u > 3)
    if m.sum() > 30:
        offs = np.arange(-40, 60.5, 1.0)
        errs = [np.median(np.abs(np.sqrt(np.maximum(0, u[m] ** 2 - 2 * o / 1.225)) / k - cas[m])) for o in offs]
        out['dp'] = float(offs[int(np.argmin(errs))])
    else:
        out['dp'] = 0.0
    c = t0
    while c < t1:
        m = fw & (T >= c) & (T < c + chunk)
        if m.sum() > 100:   # at least 20 s of fixed-wing in the chunk
            _, a, b, _ = _grid(vn[m], ve[m], vd[m], cas[m], k)
            out['t'].append(round(float(T[m].mean()), 1)); out['n'].append(round(a, 2)); out['e'].append(round(b, 2))
        c += chunk
    return out


def feed(path):
    D = load(path)
    out = CACHE / (Path(path).stem + '.feed.json')
    r4 = lambda a: np.round(np.asarray(a, float), 3).tolist()
    F = {'params': D['params']}
    F['rc_t'] = r4(D['input_rc/t']); F['rc'] = np.stack([D['input_rc/values[%d]' % i] for i in range(16)], 1).astype(int).tolist()
    m = 'manual_control_setpoint/'
    F['m_t'] = r4(D[m + 't']); F['m'] = [r4(D[m + k]) for k in ('roll', 'pitch', 'throttle', 'yaw')]
    lp = 'vehicle_local_position/'
    F['lp_t'] = r4(D[lp + 't']); F['lp'] = [r4(D[lp + 'x']), r4(D[lp + 'y']), r4(-D[lp + 'z']), r4(D[lp + 'vx']), r4(D[lp + 'vy']), r4(-D[lp + 'vz'])]
    r, p, y = eul(D, 'vehicle_attitude/q')
    F['at_t'] = r4(D['vehicle_attitude/t']); F['at'] = [r4(r), r4(p), r4(y)]
    vs = 'vehicle_status/'
    F['vs_t'] = r4(D[vs + 't']); F['vs'] = [D[vs + k].astype(int).tolist() for k in ('nav_state', 'arming_state', 'vehicle_type', 'in_transition_mode')]
    F['ld_t'] = r4(D['vehicle_land_detected/t']); F['ld'] = D['vehicle_land_detected/landed'].astype(int).tolist()
    if 'wind/t' in D:
        F['w_t'] = r4(D['wind/t']); F['w'] = [r4(D['wind/windspeed_north']), r4(D['wind/windspeed_east'])]
    if 'airspeed_validated/t' in D:
        F['as_t'] = r4(D['airspeed_validated/t']); F['as'] = r4(D['airspeed_validated/calibrated_airspeed_m_s'])
        F['fit'] = fit_wind(D)
    ts = 'trajectory_setpoint/'
    if ts + 't' in D:
        F['ts_t'] = r4(D[ts + 't']); F['ts'] = [r4(np.nan_to_num(D[ts + k], nan=-999)) for k in ('velocity[0]', 'velocity[1]', 'velocity[2]')]
    b = 'battery_status/'
    if b + 't' in D:
        F['b_t'] = r4(D[b + 't']); F['b'] = [r4(D[b + 'voltage_v']), r4(D[b + 'current_a']), r4(D[b + 'discharged_mah'])]
    n = 'navigator_mission_item/'
    if n + 't' in D:
        # 미션 — navigator_mission_item 은 항목이 바뀔 때마다 찍힌다. 같은 번호가 여러 번(착륙은 접근 경유점 16 → 21) 나오니
        #   명령은 이착륙·천이·선회를 경유점보다 앞세우고, 좌표·고도는 그 명령의 기록에서. 고도는 홈 기준으로 맞춘다
        home = float(D['vehicle_global_position/alt'][0]) if 'vehicle_global_position/alt' in D else 0.0
        rank = {22: 5, 21: 5, 84: 5, 85: 5, 19: 4, 17: 4, 16: 1}
        best = {}
        for q, c, la, lo, al, ar, ti, lr, rel in zip(*(D[n + k] for k in ('sequence_current', 'nav_cmd', 'latitude', 'longitude', 'altitude', 'acceptance_radius', 'time_inside', 'loiter_radius', 'altitude_is_relative'))):
            q, c = int(q), int(c)
            if c == 0: continue
            it = dict(seq=q, cmd=c, lat=float(la), lon=float(lo), alt=float(al) if rel > 0.5 else float(al) - home, r=float(ar), hold=float(ti), lr=float(lr))
            if q not in best or rank.get(c, 2) > rank.get(best[q]['cmd'], 2):
                best[q] = it
        F['mi'] = [best[q] for q in sorted(best)]
    g = 'vehicle_global_position/'
    F['gp0'] = [float(D[g + 'lat'][0]), float(D[g + 'lon'][0]), float(D[g + 'alt'][0])] if g + 'lat' in D and len(D[g + 'lat']) else None
    F['lp0'] = [float(D[lp + 'x'][0]), float(D[lp + 'y'][0])]
    out.write_text(json.dumps(F, allow_nan=False))
    return out


if __name__ == '__main__':
    for p in sys.argv[1:]:
        print(feed(p))
