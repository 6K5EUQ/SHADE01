#!/usr/bin/env python3
"""ELRS 2.4GHz 수동 탐지 — bladeRF 로 잡아 elrs_demod 로 복조하고 웹에 올린다.

    [bladeRF] ──USB──> [rim3: 1초 캡처 → 레이트자동감지 → elrs_demod → CR_LI/CRC/MAVLink] ──HTTPS──> [랩서버] ──> /uav-detect

🔴 한 방향이다. 수신만 한다 — 송신하는 코드가 없다(bladeRF-cli 에 rx 만 건다).

캡처와 복조를 겹친다. 레이트는 패킷주기로 자동감지(전 CR_4/8 레이트). 복조기는
최적화판(단일패스 동기, dedup-먼저, 스트림병렬). 레이트별 바이너리를 미리 빌드.

    ./uavdetect.py                     # 기본값
    ./uavdetect.py --once out.json     # 한 번 잡아 파일로 (서버 안 씀)
"""

import argparse
import http.client
import json
import math
import os
import socket
import subprocess
import sys
import time
import urllib.parse
from collections import Counter

import numpy as np

import blind_fhss

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'elrs_demod_r.c')
DECODE = os.path.join(HERE, 'live_decode.py')
PYNP = os.path.join(os.path.expanduser('~'), 'SHADE01', '.venv', 'bin', 'python')
if not os.path.exists(PYNP):
    PYNP = sys.executable

CF = 2439900000
SR = 61440000
BW = 56000000
GAIN = 33
CAP_S = 1.0

# 하드코딩 UID: 블라인드 복구 전 부트스트랩/자가검증용 fallback 일 뿐이다.
# 운용 중 FHSS 락(uid_match)과 telem UID4,5 는 SYNC·블라인드 복구로 대체된다.
UID = tuple(int(v) for v in os.environ.get('UAV_UID', '45,5,9,157,112,199').split(','))
CFO_OK_KHZ = 50
# IQ invert: 실제 ELRS 링크는 NORMAL(no -i). WMEAS 측정만 반전. UID[5] 홀수 등
# 반전 기체는 UAV_INVERT=1. (추후 자동감지 가능)
INVERT = os.environ.get('UAV_INVERT', '0') == '1'
USER_AGENT = 'shade01-uavdetect/1.0'
PUSH_TIMEOUT = 8.0

# ── ELRS 2.4G 레이트: 패킷주기(ms)가 고유 → SF/CR/OTA/NPRE/NPAY 결정 ──────
#   name, interval_ms, SF, CR_den, OTA_bytes, NPRE, decode_ok(CR_LI 공식 보유)
def _npay(sf, ota, crd):
    return 2 + math.ceil(crd * (ota * 2) / sf)
RATES = [
    ('500Hz',   2.000, 5, 6, 8,  12, True),    # CR_4/6: 측정 G(gmap)로 해독
    ('333Full', 3.003, 5, 8, 13, 12, True),
    ('250Hz',   4.000, 6, 8, 8,  14, True),
    ('150Hz',   6.666, 7, 8, 8,  12, True),
    ('100Full', 10.00, 7, 8, 13, 12, True),
    ('50Hz',    20.00, 8, 8, 8,  12, True),
]
RATE_BY_NAME = {r[0]: r for r in RATES}
GMAP = {'500Hz': os.path.join(HERE, 'cr_li_G_500hz.npz')}  # CR_4/6: 공식 없어 측정 G 사용
BIN = {}   # name -> 바이너리 경로


def build():
    """레이트별 복조 바이너리를 (SF/NPAY/NPRE 상수로) 미리 빌드. -lpthread 필수."""
    for name, _iv, sf, _crd, ota, npre, _ok in RATES:
        b = os.path.join(HERE, 'elrs_demod_%s' % name)
        BIN[name] = b
        if os.path.exists(b) and os.path.getmtime(b) >= os.path.getmtime(SRC):
            continue
        subprocess.run(
            ['cc', '-O2', '-fopenmp',
             '-DSF=%d' % sf, '-DNPAY=%d' % _npay(sf, ota, _crd), '-DNPRE=%d' % npre,
             '-o', b, SRC, '-lfftw3f', '-lm', '-lpthread'], check=True)


def capture(path):
    n = int(SR * CAP_S)
    cmd = ('set frequency rx %d; set samplerate rx %d; set bandwidth rx %d; '
           'set agc rx off; set gain rx %d; '
           'rx config file=%s format=bin n=%d; rx start; rx wait'
           % (CF, SR, BW, GAIN, path, n))
    r = subprocess.run(['bladeRF-cli', '-e', cmd], capture_output=True, text=True, timeout=30)
    end = time.time()
    ok = os.path.exists(path) and os.path.getsize(path) == n * 4
    if r.returncode != 0 or not ok:
        msg = (r.stderr or r.stdout or '').strip().splitlines()
        raise RuntimeError(msg[-1] if msg else 'bladeRF 캡처 실패')
    return end - CAP_S


def detect_rate(path, nmax=18_000_000):
    """패킷주기로 레이트 자동감지. 첫 nmax 샘플만 읽어 버스트 주기 중앙값 → RATES 매칭.
    못 찾으면 None."""
    x = np.fromfile(path, np.int16, count=nmax * 2).astype(np.float32).view(np.complex64)
    blk = max(1, int(SR * 1e-5))
    p = (np.abs(x[:len(x) // blk * blk]) ** 2).reshape(-1, blk).mean(1)
    thr = np.sqrt(np.percentile(p, 10) * np.percentile(p, 90))
    r = np.flatnonzero(np.diff((p > thr).astype(int)) == 1)
    if len(r) < 6:
        return None
    d = np.diff(r) * blk / SR * 1e3
    cand = d[d > 1.0]
    if len(cand) < 4:
        return None
    med = np.median(cand)
    per = np.median(cand[np.abs(cand - med) < 0.5 * med])
    name = min(RATES, key=lambda rt: abs(per - rt[1]))[0]
    return name, round(float(per), 3)


def decode_start(path, rate_name):
    """감지된 레이트의 바이너리 | live_decode(--batch). stdout 마지막줄=묶음JSON."""
    name, _iv, sf, crd, ota, _npre, _ok = RATE_BY_NAME[rate_name]
    dcmd = [BIN[rate_name], path, '-s', str(SR), '-f', str(CF)]
    if INVERT:
        dcmd.append('-i')
    demod = subprocess.Popen(dcmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    dargs = [PYNP, DECODE, '--sf', str(sf), '--cr', str(crd), '--plen', str(ota),
             '--mav', '--batch', '--uid', ','.join(map(str, decode_uid()))]
    if rate_name in GMAP:
        dargs += ['--gmap', GMAP[rate_name]]
    dec = subprocess.Popen(dargs,
        stdin=demod.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    demod.stdout.close()
    return demod, dec


def decode_finish(procs):
    demod, dec = procs
    out, _ = dec.communicate()
    demod.wait()
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith('{'):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                break
    return {}


# ── FHSS ────────────────────────────────────────────────────────────────
FC_N, SYNC_CH, SEQ_LEN = 80, 40, 240
HOP_S = 4 * 0.003003


def build_sequence(uid):
    seed = ((uid[2] << 24) | (uid[3] << 16) | (uid[4] << 8) | (uid[5] ^ 4)) & 0x7FFFFFFF
    seq = [SYNC_CH if i % FC_N == 0 else 0 if i % FC_N == SYNC_CH else i % FC_N
           for i in range(SEQ_LEN)]
    for i in range(SEQ_LEN):
        if i % FC_N:
            seed = (214013 * seed + 2531011) % 2147483648
            r = (seed >> 16) % (FC_N - 1) + 1
            off = (i // FC_N) * FC_N
            seq[i], seq[off + r] = seq[off + r], seq[i]
    return seq


SEQ = build_sequence(UID)
assert SEQ[:10] == [40, 3, 10, 56, 58, 60, 44, 55, 14, 25]
FALLBACK_POS = blind_fhss.pos_of(SEQ)   # 하드코딩 UID 의 홉지도 (블라인드 미락 시 표시용)

# 블라인드 FHSS: SYNC 로 UID4,5 누적 → 캡처마다 UID2,3 brute → 시드락 (stateful)
TRACKER = blind_fhss.BlindTracker()


def decode_uid():
    """live_decode 에 넘길 UID. telem CRC 는 UID4,5 만 쓰므로 SYNC 가 준 UID4,5 를
    쓰고(진짜 블라인드), 아직 SYNC 전이면 하드코딩 fallback 으로 부트스트랩한다."""
    prim = TRACKER.primary()
    if prim:
        (u4, u5), lk = prim
        return (UID[0], UID[1], lk['u2'], lk['u3'], u4, u5)
    if TRACKER.sync_votes:
        u4, u5 = TRACKER.sync_votes.most_common(1)[0][0]
        return (UID[0], UID[1], UID[2], UID[3], u4, u5)
    return UID


def uid_match(pk, pos):
    if len(pk) < 8:
        return None
    best = 0
    for j in range(48):
        ph = j * HOP_S / 48
        h = Counter()
        for ms, ch, _, _ in pk:
            k = int((ms / 1000 - ph) // HOP_S)
            for i in pos.get(ch, ()):
                h[(i - k) % SEQ_LEN] += 1
        best = max(best, max(h.values()))
    return best / len(pk)


# ── 서버 ────────────────────────────────────────────────────────────────
_conn = {'c': None}


def push(to, key, payload):
    body = json.dumps(payload, separators=(',', ':')).encode()
    host = urllib.parse.urlsplit(to).netloc
    for attempt in (0, 1):
        try:
            if _conn['c'] is None:
                _conn['c'] = http.client.HTTPSConnection(host, timeout=PUSH_TIMEOUT)
            c = _conn['c']
            c.request('POST', '/api/uav-detect/push', body=body,
                      headers={'Content-Type': 'application/json', 'User-Agent': USER_AGENT,
                               'X-Live-Key': key})
            r = c.getresponse()
            raw = r.read()
            if r.status >= 400:
                raise RuntimeError('서버 %d' % r.status)
            try:
                return json.loads(raw.decode() or '{}')
            except Exception:
                return {}
        except (http.client.HTTPException, OSError):
            try:
                _conn['c'].close()
            except Exception:
                pass
            _conn['c'] = None
            if attempt:
                raise


def batch(t0, dec, rate):
    pk = dec.get('pkts', [])
    # SYNC(UID4,5) 누적 + 이번 캡처 홉으로 블라인드 UID2,3 brute → 시드락 시도
    TRACKER.add_syncs(dec.get('syncs', []))
    TRACKER.update([(p[0], p[1]) for p in pk])
    prim = TRACKER.primary()
    if prim:                                   # 블라인드 락 완료 → 복구시드로 대조
        (u4, u5), lk = prim
        pos = lk['pos']
        recovered = [lk['u2'], lk['u3'], u4, u5]  # [UID2(bit7 미상), UID3, UID4, UID5]
        lock_q = lk['q']
        # 자가검증: 복구 UID2,3,4,5 가 알려진 하드코딩과 맞나 (UID2 는 bit7 미상)
        selfchk = ([lk['u2'] & 0x7F, lk['u3'], u4, u5]
                   == [UID[2] & 0x7F, UID[3], UID[4], UID[5]])
    else:                                      # 식별중 → 하드코딩 홉지도로 표시만
        pos = FALLBACK_POS
        recovered = None
        lock_q = None
        selfchk = None
    links = [{'uid45': [k[0], k[1]], 'uid23': [v['u2'], v['u3']], 'q': v['q']}
             for k, v in TRACKER.links.items()] or None
    return {
        'pusher': socket.gethostname(), 'sdr': None, 'capturing': True,
        't0': round(t0, 3), 'dur': CAP_S,
        'rate': rate[0] if rate else None, 'period_ms': rate[1] if rate else None,
        'uid': None if (m := uid_match(pk, pos)) is None else round(m, 3),
        'recovered_uid': recovered, 'lock_quality': lock_q,
        'uid_selfcheck': selfchk, 'links': links,
        'pkts': pk,
        'crc_n': dec.get('crc_n', 0), 'crc_ok': dec.get('crc_ok', 0),
        'mav': dec.get('mav', {}), 'telem': dec.get('telem', {}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--to', default='https://shade01.bewe.co.kr')
    ap.add_argument('--shm', default='/dev/shm')
    ap.add_argument('--once', metavar='JSON')
    a = ap.parse_args()
    key = os.environ.get('LIVE_PUSH_KEY', '')
    if not a.once and not key:
        sys.exit('LIVE_PUSH_KEY 가 없다 (~/.config/shade-live.env)')
    build()
    files = [os.path.join(a.shm, 'uavdetect_%d.sc16' % i) for i in (0, 1)]

    if a.once:
        t0 = capture(files[0])
        rate = detect_rate(files[0])
        dec = decode_finish(decode_start(files[0], rate[0])) if rate and RATE_BY_NAME[rate[0]][6] else {}
        out = batch(t0, dec, rate)
        json.dump(out, open(a.once, 'w'))
        sys.stderr.write('rate=%s pkts=%d crc=%d/%d\n' % (
            rate, len(out['pkts']), out['crc_ok'], out['crc_n']))
        os.remove(files[0])
        return

    run = False
    pending = None            # (procs, t0, rate)
    cur = 0

    def hb():
        try:
            r = push(a.to, key, {'pusher': socket.gethostname(), 'capturing': False})
            return bool(r.get('run'))
        except Exception:
            return run

    while True:
        if not run and pending is None:
            run = hb()
            if not run:
                time.sleep(1)
            continue

        t0 = sdr_err = None
        if run:
            try:
                t0 = capture(files[cur])
            except Exception as e:
                sdr_err = str(e)[:80]

        if pending:
            procs, pt0, prate = pending
            dec = decode_finish(procs)
            try:
                r = push(a.to, key, batch(pt0, dec, prate))
                run = bool(r.get('run'))
            except Exception as e:
                print('push 실패:', e, file=sys.stderr, flush=True)
            pending = None

        if sdr_err:
            try:
                r = push(a.to, key, {'pusher': socket.gethostname(), 'sdr': sdr_err, 'capturing': run})
                run = bool(r.get('run'))
            except Exception:
                pass
            print('SDR:', sdr_err, file=sys.stderr, flush=True)
            time.sleep(5)
            continue

        if run and t0 is not None:
            rate = detect_rate(files[cur])
            if rate and RATE_BY_NAME[rate[0]][6]:
                pending = (decode_start(files[cur], rate[0]), t0, rate)
            else:
                # 탐지됐으나 복조공식 없음(500Hz) 또는 신호없음 → 묶음만 올림
                try:
                    r = push(a.to, key, batch(t0, {}, rate))
                    run = bool(r.get('run'))
                except Exception:
                    pass
            cur ^= 1


if __name__ == '__main__':
    main()
