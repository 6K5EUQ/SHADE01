#!/usr/bin/env python3
"""기체 Pi5 네트워크 기록 — 비행 중 LTE 끊김의 원인을 가르려고 1초마다 남긴다 (2026-11-11).

    ~/shade-net/YYYY-MM-DD.csv   (KST 날짜, 지난 날은 .csv.gz 로 압축, KEEP_DAYS 지나면 지운다)

열:
  time      KST
  armed     1/0 — Pi5 트래커가 본 시동 (빈칸 = 트래커가 FC 를 못 봄)
  rsrp      LTE RSRP dBm · rssi dBm · bars 신호 막대(0~5) · net 망 종류 · cell 셀 ID · ppp 접속 상태
            — 동글(LDW931-K) 관리 화면, DONGLE_S 마다 (로그인이 느리다). 이 동글은 RSRQ·SINR 을 안 준다
  rim3_ms   rim3 까지 ping 왕복 ms (Tailscale) — x = 1초 안에 응답 없음(손실), 빈칸 = 이 1초에 결과 없음
  lab_ms    랩서버까지 ping 왕복 ms (Tailscale)
  rim3_path · lab_path  Tailscale 경로: direct / relay:<이름> / idle — PATH_S 마다
  tx_bps · rx_bps  LTE 인터페이스(기본 경로) 초당 바이트
  sinr · rsrq  LTE SINR dB · RSRQ dB — 숨은 명령 GOFORM_GET_CRRRSP_INFO (2026-11-28 추가, 비행 중 멈춤이 간섭인지 보려고). 맨 뒤 두 열

FC 로는 아무것도 안 보낸다. root 가 필요 없다 (pi/net-log.service — user 서비스).
"""
import base64
import gzip
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
LOG_DIR = os.path.expanduser(os.environ.get('NET_LOG_DIR', '~/shade-net'))
KEEP_DAYS = 30
TRACKER = os.environ.get('NET_TRACKER', 'http://127.0.0.1:4400')
DONGLE = os.environ.get('SHADEX_DONGLE', 'http://192.168.0.1')
DONGLE_PW = os.environ.get('SHADEX_DONGLE_PW', 'admin')
DONGLE_S = 5.0
PATH_S = 10.0
TARGETS = {'rim3': os.environ.get('NET_RIM3', '100.117.47.105'),
           'lab': os.environ.get('NET_LAB', '100.86.239.31')}
COLS = ['time', 'armed', 'rsrp', 'rssi', 'bars', 'net', 'cell', 'ppp', 'rim3_ms', 'lab_ms',
        'rim3_path', 'lab_path', 'tx_bps', 'rx_bps', 'sinr', 'rsrq']

_RTT = re.compile(r'time=([\d.]+) ms')


class Pinger:
    """ping 을 1초 간격으로 계속 돌린다. take() — 지난 1초의 응답 ms (여럿이면 큰 쪽), 응답 없이 1초가
    지난 것만 있으면 'x', 아무 결과도 없으면 None."""

    def __init__(self, host):
        self.host, self.rtt, self.lost = host, [], False
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                # -O: 응답이 안 오면 다음 보낼 때 「no answer yet」 을 찍는다 — 손실을 줄로 받는다
                p = subprocess.Popen(['ping', '-n', '-O', '-i', '1', '-W', '1', self.host],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                for line in p.stdout:
                    m = _RTT.search(line)
                    with self.lock:
                        if m:
                            self.rtt.append(float(m.group(1)))
                        elif 'no answer' in line:
                            self.lost = True
                p.wait()
            except Exception:
                pass
            time.sleep(1)

    def take(self):
        with self.lock:
            rtt, lost = self.rtt, self.lost
            self.rtt, self.lost = [], False
        return '%.1f' % max(rtt) if rtt else 'x' if lost else None


class Dongle:
    """LTE 동글 신호 — 뒤에서 DONGLE_S 마다 읽어 마지막 값을 둔다. 세션이 풀렸으면 한 번 로그인."""

    FIELDS = 'loginfo,lte_rsrp,rssi,signalbar,network_type,cell_id,ppp_status'
    # SINR·RSRQ 는 이 숨은 명령에서만 나온다 (다른 필드와 묶으면 빈값, 단독·비로그인으로 읽힌다).
    CRRRSP = 'GOFORM_GET_CRRRSP_INFO'

    def __init__(self):
        # opener 는 하나만 만들어 쓴다 — 버린 opener 는 SSL 컨텍스트(~0.5 MB)를 품은 순환참조로 남아
        # 동글이 없을 때 하루 수백 MB 씩 쌓였다 (2026-11-20). 실패하면 쿠키(세션)만 비운다.
        self.jar = http.cookiejar.CookieJar()
        self.v, self.op = {}, urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        threading.Thread(target=self._run, daemon=True).start()

    def _read(self):
        hdr = {'Referer': DONGLE + '/index.html'}
        q = DONGLE + '/goform/goform_get_cmd_process?multi_data=1&isTest=false&cmd=' + self.FIELDS
        for attempt in (0, 1):
            with self.op.open(urllib.request.Request(q, headers=hdr), timeout=10) as r:
                d = json.loads(r.read())
            if d.get('loginfo') == 'ok' or attempt:
                return d
            self.op.open(urllib.request.Request(
                DONGLE + '/goform/goform_set_cmd_process', headers=hdr,
                data=('isTest=false&goformId=LOGIN&password=' + base64.b64encode(DONGLE_PW.encode()).decode()).encode()),
                timeout=15).read()

    def _crrrsp(self):
        hdr = {'Referer': DONGLE + '/index.html'}
        q = DONGLE + '/goform/goform_get_cmd_process?isTest=false&cmd=' + self.CRRRSP
        with self.op.open(urllib.request.Request(q, headers=hdr), timeout=10) as r:
            return json.loads(r.read()) or {}

    def _run(self):
        while True:
            t0 = time.monotonic()
            try:
                d = self._read()
                c = {}
                try:
                    c = self._crrrsp()
                except Exception:
                    pass
                self.v = {'rsrp': d.get('lte_rsrp'), 'rssi': d.get('rssi'), 'bars': d.get('signalbar'),
                          'net': d.get('network_type'), 'cell': d.get('cell_id'), 'ppp': d.get('ppp_status'),
                          'sinr': c.get('sinr'), 'rsrq': c.get('rsrq')}
            except Exception:
                self.jar.clear()
                self.v = {}                          # 못 읽었으면 빈칸 — 낡은 값을 남기지 않는다
            time.sleep(max(0.5, DONGLE_S - (time.monotonic() - t0)))


class Paths:
    """Tailscale 경로 (direct / relay:<이름> / idle) — PATH_S 마다."""

    def __init__(self):
        self.v = {}
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                st = json.loads(subprocess.run(['tailscale', 'status', '--json'], capture_output=True, text=True,
                                               timeout=10).stdout)
                v = {}
                for peer in (st.get('Peer') or {}).values():
                    for name, ip in TARGETS.items():
                        if ip in (peer.get('TailscaleIPs') or []):
                            v[name] = ('direct' if peer.get('CurAddr') else
                                       'relay:' + peer['Relay'] if peer.get('Relay') and peer.get('Active') else 'idle')
                self.v = v
            except Exception:
                self.v = {}
            time.sleep(PATH_S)


def armed():
    try:
        with urllib.request.urlopen(TRACKER + '/api/state?track=0', timeout=0.8) as r:
            j = json.loads(r.read())
        return ('1' if (j.get('d') or {}).get('armed') else '0') if j.get('live') else ''
    except Exception:
        return ''


def wan_iface():
    try:
        out = subprocess.run(['ip', 'route', 'get', '1.1.1.1'], capture_output=True, text=True, timeout=2).stdout
        m = re.search(r' dev (\S+)', out)
        return m.group(1) if m else None
    except Exception:
        return None


def nic_bytes(iface):
    try:
        base = '/sys/class/net/%s/statistics/' % iface
        return int(open(base + 'tx_bytes').read()), int(open(base + 'rx_bytes').read())
    except Exception:
        return None


def housekeep(today):
    """지난 날 CSV 를 압축하고 KEEP_DAYS 지난 것을 지운다."""
    cut = (datetime.now(KST) - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    for n in os.listdir(LOG_DIR):
        day = n[:10]
        p = os.path.join(LOG_DIR, n)
        if day < cut:
            os.remove(p)
        elif n.endswith('.csv') and day < today:   # 과거 날짜만 (시계가 과거로 틀어진 부팅에 오늘·미래 파일을 건드리지 않게)
            gz = p + '.gz'
            # 같은 날 .gz 를 덮어쓰지 않는다 — 이어붙인다(멀티 멤버 gzip, zcat 이 이어 읽는다). 하루 두 번 부팅해도 안 지워진다.
            with open(p, 'rb') as src, gzip.open(gz, 'ab' if os.path.exists(gz) else 'wb') as dst:
                shutil.copyfileobj(src, dst)
            os.remove(p)


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    pings = {k: Pinger(ip) for k, ip in TARGETS.items()}
    dongle, paths = Dongle(), Paths()
    iface, prev, iface_at = None, None, 0.0
    day, out = None, None
    nxt = time.monotonic()
    while True:
        nxt += 1.0
        time.sleep(max(0.0, nxt - time.monotonic()))
        if time.monotonic() > nxt + 5:          # 오래 멈췄다 (절전 등) — 밀린 초를 몰아 쓰지 않는다
            nxt = time.monotonic()
        now = datetime.now(KST)
        if now.strftime('%Y-%m-%d') != day:
            if out:
                out.close()
            day = now.strftime('%Y-%m-%d')
            housekeep(day)
            path = os.path.join(LOG_DIR, day + '.csv')
            new = not os.path.exists(path)
            out = open(path, 'a', buffering=1)
            if new:
                out.write(','.join(COLS) + '\n')
        if iface is None or time.monotonic() - iface_at > 30:
            iface, iface_at = wan_iface(), time.monotonic()
        cur = nic_bytes(iface) if iface else None
        tx = rx = ''
        if cur and prev:
            tx, rx = cur[0] - prev[0], cur[1] - prev[1]
        prev = cur
        d, p = dongle.v, paths.v
        ms = {k: pg.take() for k, pg in pings.items()}
        row = [now.strftime('%H:%M:%S'), armed(), d.get('rsrp'), d.get('rssi'), d.get('bars'), d.get('net'),
               d.get('cell'), d.get('ppp'),
               ms['rim3'], ms['lab'],
               p.get('rim3'), p.get('lab'), tx, rx, d.get('sinr'), d.get('rsrq')]
        out.write(','.join('' if v is None else str(v).replace(',', ' ') for v in row) + '\n')


if __name__ == '__main__':
    main()
