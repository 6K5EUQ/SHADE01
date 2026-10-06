#!/usr/bin/env python3
"""ELRS 2.4GHz 수동 탐지 — bladeRF 로 잡아 elrs_demod 로 복조하고 웹에 올린다.

    [bladeRF] ──USB──> [rim3: 1초 캡처 → elrs_demod] ──HTTPS POST──> [랩서버] ──> /uav-detect

🔴 한 방향이다. 수신만 한다 — 송신하는 코드가 없다(bladeRF-cli 에 rx 만 건다).
   서버에서 받은 응답으로 아무것도 하지 않는다.

캡처와 복조를 겹친다: 묶음 A 를 복조하는 동안 묶음 B 를 잡는다. 61.44 MSPS
1초 복조가 rim3 에서 ~2초라 주기는 그쪽이 정한다.

    ./uavdetect.py                     # 기본값
    ./uavdetect.py --once out.json     # 한 번 잡아 파일로 (서버 안 씀)
"""

import argparse
import http.client
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'elrs_demod_r.c')
BIN = os.path.join(HERE, 'elrs_demod_r')
DECODE = os.path.join(HERE, 'live_decode.py')
# 복조·CR_LI 해독은 numpy 가 필요하다 — rim3 는 SHADE01 venv 에만 있다.
PYNP = os.path.join(os.path.expanduser('~'), 'SHADE01', '.venv', 'bin', 'python')
if not os.path.exists(PYNP):
    PYNP = sys.executable

# 캡처 설정 — 2026-10-05~06 실측 캡처와 같다. CF 는 DC 를 피해 채널 격자(.4)
# 사이에 둔다. 61.44M 이면 대역 밖 채널도 접혀 들어와 80채널이 다 잡힌다.
CF = 2439900000
SR = 61440000
BW = 56000000
GAIN = 33
CAP_S = 1.0

# 바인드 UID — 이 UID 의 홉 순서와 맞는 비율을 「UID 일치」로 올린다. 기본값은
# 이 기체의 바인드(이미 OPERATIONS.md 등에 공개됨). 다른 기체면 UAV_UID 로 바꾼다.
UID = tuple(int(v) for v in os.environ.get('UAV_UID', '45,5,9,157,112,199').split(','))

# 채널 번호를 믿을 수 있는 패킷만 쓴다. 이보다 CFO 가 크면 이웃·앨리어스 채널의
# 사본이다 (FHSS 대조로 실측: 중심 패킷 99.9% 일치, 나머지 0%).
CFO_OK_KHZ = 50

USER_AGENT = 'shade01-uavdetect/1.0'   # Python-urllib 는 Cloudflare 가 막는다
PUSH_TIMEOUT = 8.0


def build():
    if os.path.exists(BIN) and os.path.getmtime(BIN) >= os.path.getmtime(SRC):
        return
    subprocess.run(['cc', '-O2', '-fopenmp', '-o', BIN, SRC, '-lfftw3f', '-lm'], check=True)


def capture(path):
    """CAP_S 초를 path 에 받는다. 성공하면 캡처 시작 시각(epoch), 실패면 예외."""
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


def decode_start(path):
    """복조(C) | CR_LI 해독·CRC·MAVLink(live_decode --batch) 파이프.
    stdout 마지막 줄 = 묶음 JSON 한 줄."""
    demod = subprocess.Popen([BIN, path, '-s', str(SR), '-f', str(CF)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    dec = subprocess.Popen(
        [PYNP, DECODE, '--sf', '5', '--cr', '8', '--plen', '13', '--mav', '--batch',
         '--uid', ','.join(map(str, UID))],
        stdin=demod.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    demod.stdout.close()      # dec 가 EOF 를 받도록
    return demod, dec


def decode_finish(procs):
    """묶음 JSON dict. 실패하면 빈 dict."""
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


# ── FHSS (ExpressLRS FHSSrandomiseFHSSsequence, 4.1.0) ──────────────────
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
assert SEQ[:10] == [40, 3, 10, 56, 58, 60, 44, 55, 14, 25]   # Python·C 와 대조된 값
POS = {}
for i, c in enumerate(SEQ):
    POS.setdefault(c, []).append(i)


def uid_match(pk):
    """이 UID 의 홉 순서로 설명되는 패킷 비율 (0~1). pk = [[ms, ch, snr, cfo], ...]."""
    if len(pk) < 8:
        return None
    best = 0
    for j in range(48):
        ph = j * HOP_S / 48
        h = Counter()
        for ms, ch, _, _ in pk:
            k = int((ms / 1000 - ph) // HOP_S)
            for i in POS.get(ch, ()):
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


def batch(t0, dec):
    """live_decode --batch 의 JSON(dec) 을 서버 묶음으로."""
    pk = dec.get('pkts', [])
    return {
        'pusher': socket.gethostname(), 'sdr': None, 'capturing': True,
        't0': round(t0, 3), 'dur': CAP_S,
        'uid': None if (m := uid_match(pk)) is None else round(m, 3),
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
        dec = decode_finish(decode_start(files[0]))
        json.dump(batch(t0, dec), open(a.once, 'w'))
        os.remove(files[0])
        return

    # 🔴 서비스는 늘 떠 있고, 웹 탐지 버튼이 켤 때만 SDR 을 돌린다. run 은
    #    서버가 push/heartbeat 응답으로 내려 준다 (라이브 pin 과 같은 한 방향).
    run = False
    pending = None            # (proc, t0, file) 복조 중인 묶음
    cur = 0

    def hb():
        """꺼져 있을 때 1초 심박. 서버가 run=1 을 실어 주면 그걸 받는다."""
        try:
            r = push(a.to, key, {'pusher': socket.gethostname(), 'capturing': False})
            return bool(r.get('run'))
        except Exception:
            return run

    while True:
        # 꺼져 있고 비울 것도 없으면 1초 심박만 돌며 켜지기를 기다린다.
        if not run and pending is None:
            run = hb()
            if not run:
                time.sleep(1)
            continue

        # 켜져 있을 때만 다음 묶음을 잡는다 (복조와 겹친다). 방금 꺼졌으면
        # 새로 잡지 않고, 손에 든 pending 만 마저 복조해 올리고 멈춘다.
        t0 = sdr_err = None
        if run:
            try:
                t0 = capture(files[cur])
            except Exception as e:
                sdr_err = str(e)[:80]

        if pending:
            procs, pt0, pf = pending
            dec = decode_finish(procs)
            try:
                r = push(a.to, key, batch(pt0, dec))
                run = bool(r.get('run'))      # 응답에 실린 on/off 를 반영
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

        # 아직 켜져 있으면 방금 잡은 것을 복조에 건다. 꺼졌으면 pending 없이
        # 루프를 돌아 심박 대기로 떨어진다.
        if run and t0 is not None:
            pending = (decode_start(files[cur]), t0, files[cur])
            cur ^= 1


if __name__ == '__main__':
    main()
