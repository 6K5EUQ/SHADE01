"""Run replay.mjs over feeds and print per-axis errors.

    .venv/bin/python tools/simcheck/score.py [--win 10] feed.json ...
windows: put the sim on the logged state, fly WIN seconds on the logged sticks, compare the end.
"""
import sys, json, subprocess, tempfile, os
from pathlib import Path
import numpy as np
HERE = Path(__file__).parent
args = sys.argv[1:]
win = '10'
wind = 'log'
extra = []
if '--force' in args:
    i = args.index('--force'); extra = ['--force', args[i + 1]]; del args[i:i + 2]
if '--wind' in args:
    i = args.index('--wind'); wind = args[i + 1]; del args[i:i + 2]
if '--win' in args:
    i = args.index('--win'); win = args[i + 1]; del args[i:i + 2]
tot = {'MC': [], 'FW': []}
for f in args:
    with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as tf:
        out = tf.name
    subprocess.run(['node', str(HERE / 'replay.mjs'), f, '--win', win, '--wind', wind, '--out', out] + extra, check=True, capture_output=True)
    W = json.load(open(out)); os.unlink(out)
    for ph in ('MC', 'FW'):
        w = [x for x in W if x['fw'] == (ph == 'FW')]
        if not w:
            continue
        tot[ph] += w
        a = lambda k: np.abs([np.nan if x[k] is None else x[k] for x in w])
        print('%-34s %s n=%3d  |dh| %5.1f m  |dpos| %5.1f m (move %5.0f)  |dspd| %4.1f  |dyaw| %5.1f°' % (
            Path(f).name[:34], ph, len(w), np.nanmedian(a('dh')), np.nanmedian(a('dpos')), np.nanmedian(a('move')), np.nanmedian(a('dspd')), np.nanmedian(a('dyaw'))))
for ph, w in tot.items():
    if w:
        a = lambda k: np.abs([np.nan if x[k] is None else x[k] for x in w])
        print('== %s all n=%d  |dh| med %.1f p90 %.1f · |dpos| med %.1f p90 %.1f · |dspd| med %.1f · |dyaw| med %.1f p90 %.1f' % (
            ph, len(w), np.nanmedian(a('dh')), np.nanpercentile(a('dh'), 90), np.nanmedian(a('dpos')), np.nanpercentile(a('dpos'), 90), np.nanmedian(a('dspd')), np.nanmedian(a('dyaw')), np.nanpercentile(a('dyaw'), 90)))
