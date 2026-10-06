#!/usr/bin/env python3
"""Detect the ELRS 2.4G rate from a short IQ capture by the burst period.
Every rate has a unique packet interval, which fixes SF/CR/OTA/NPRE/NPAY.
usage: detect_rate.py <iq.sc16> <sr>   ->  prints a shell-eval'able line."""
import sys, numpy as np

# interval_ms -> (name, SF, CR_den, OTA_bytes, NPRE, NPAY)
RATES = [
    (2.000, "500Hz",   5, 6, 8, 12, None),   # NPAY filled below
    (3.003, "333Full", 5, 8, 13, 12, 44),
    (4.000, "250Hz",   6, 8, 8, 14, 24),
    (6.666, "150Hz",   7, 8, 8, 12, None),
    (10.00, "100Full", 7, 8, 13, 12, 32),
    (20.00, "50Hz",    8, 8, 8, 12, 18),
]
def npay(sf, ota):          # 2 + ceil(coded/sf), coded = 8*(ota*2)
    import math
    return 2 + math.ceil(8*(ota*2)/sf)

x = np.fromfile(sys.argv[1], np.int16).astype(np.float32).view(np.complex64)
sr = float(sys.argv[2])
blk = max(1, int(sr*1e-5))                 # ~10us energy blocks
p = (np.abs(x[:len(x)//blk*blk])**2).reshape(-1, blk).mean(1)
on = p > np.sqrt(np.percentile(p, 10)*np.percentile(p, 90))
r = np.flatnonzero(np.diff(on.astype(int)) == 1)
if len(r) < 5:
    sys.stderr.write("no bursts detected\n"); sys.exit(1)
d_ms = np.diff(r)*blk/sr*1e3
# dominant interval = mode of rounded intervals (ignore sub-ms = same-burst splits)
cand = d_ms[d_ms > 1.0]
per = np.median(cand[np.abs(cand-np.median(cand)) < 0.5*np.median(cand)])
name, sf, crd, ota, npre, best = min(
    [(abs(per-iv), n, s, c, o, pr, nq) for iv, n, s, c, o, pr, nq in RATES])[1:]
np_ = best if best else npay(sf, ota)
sys.stderr.write(f"period {per:.3f}ms -> {name}  SF{sf} CR4/{crd} OTA{ota} NPRE{npre} NPAY{np_}\n")
print(f"RATE={name} SF={sf} CR={crd} OTA={ota} NPRE={npre} NPAY={np_} PLEN={ota}")
