"""Free run: the whole flight on the logged sticks and wind, never corrected. Compares the milestones.

    .venv/bin/python tools/simcheck/free.py [--wind log|none|M,DIR] feed.json ...
"""
import sys, json, subprocess, tempfile, os
from pathlib import Path
import numpy as np
HERE = Path(__file__).parent
args = sys.argv[1:]
wind = 'log'
if '--wind' in args:
    i = args.index('--wind'); wind = args[i + 1]; del args[i:i + 2]


def segs(t, m):
    out, on = [], False
    for ti, x in zip(t, m):
        if x and not on: a, on = ti, True
        if not x and on: out.append((a, ti - a)); on = False
    if on: out.append((a, t[-1] - a))
    return out


def run(f):
    with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as tf:
        out = tf.name
    p = subprocess.run(['node', str(HERE / 'replay.mjs'), f, '--wind', wind, '--out', out], capture_output=True, text=True, check=True)
    T = json.load(open(out)); os.unlink(out)
    msgs = json.loads(p.stdout.strip().splitlines()[-1])['msgs']
    return T, msgs


def report(f):
    T, msgs = run(f)
    t = np.array([x['t'] for x in T]); S = np.array([x['s'] for x in T]); R = np.array([x['r'] for x in T])
    rfw = np.array([x['rfw'] for x in T]); rtr = np.array([x['rtr'] for x in T]); vt = [x['vt'] for x in T]
    sh, rh = S[:, 2], R[:, 2]
    up = lambda h: t[np.argmax(h > 0.5)] if (h > 0.5).any() else np.nan
    def climb(h):
        if not (h > 60).any():
            hi = h.max() * 0.8
        else:
            hi = 60
        if hi <= 12: return np.nan
        i, j = np.argmax(h > 10), np.argmax(h > hi)
        return (hi - 10) / (t[j] - t[i]) if t[j] > t[i] else np.nan
    print('== %s' % Path(f).name.split('.')[0])
    print('  이륙 시각   실측 %5.1f s  시뮬 %5.1f s' % (up(rh), up(sh)))
    print('  상승률      실측 %5.2f    시뮬 %5.2f m/s' % (climb(rh), climb(sh)))
    print('  최고 고도   실측 %5.1f    시뮬 %5.1f m' % (rh.max(), sh.max()))
    rf = segs(t, rtr == 1); sf = segs(t, [v.startswith('TRANSITION') for v in vt])
    if rf or sf:
        print('  천이(시작,길이)  실측 %s\n                   시뮬 %s' % ([(round(a), round(b, 1)) for a, b in rf], [(round(a), round(b, 1)) for a, b in sf]))
    fr = rfw & (rtr == 0); fs = np.array([v == 'FW' for v in vt])
    if fr.any() or fs.any():
        g = lambda A, m: np.median(np.hypot(A[m, 3], A[m, 4])) if m.any() else np.nan
        print('  고정익      실측 %4.0f s 대지 %.1f m/s · 시뮬 %4.0f s 대지 %.1f m/s' % (fr.sum() * 0.5, g(R, fr), fs.sum() * 0.5, g(S, fs)))
    air = rh > 2
    d = np.hypot(S[:, 0] - R[:, 0], S[:, 1] - R[:, 1])
    print('  고도 차     중앙 %.1f m · p90 %.1f m' % (np.median(np.abs(sh - rh)[air]), np.percentile(np.abs(sh - rh)[air], 90)))
    print('  위치 차     중앙 %.0f m · p90 %.0f m · 최대 %.0f m' % (np.median(d[air]), np.percentile(d[air], 90), d[air].max()))
    print('  끝 위치     실측 (%.0f, %.0f) 시뮬 (%.0f, %.0f)' % (R[-1, 0], R[-1, 1], S[-1, 0], S[-1, 1]))
    print('  시뮬 메시지 ' + ' | '.join(msgs[-12:]))


for f in args:
    report(f)
