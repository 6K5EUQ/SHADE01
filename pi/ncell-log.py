#!/usr/bin/env python3
"""기체 Pi5 — LTE 이웃셀 기록 (2026-11-28). 비행 중 상향 멈춤이 다중 셀 핑퐁 핸드오버 때문인지 보려고.

이웃셀 목록은 동글 웹(goform)엔 없고 모뎀 AT 로만 나온다. 그래서 동글(192.168.0.1)에 telnet(4719)으로
붙어 /bin/at 로 AT 를 쏴 응답 원문을 1줄씩 남긴다. 포맷(+ZNCELLINFO 등)이 기종·상황마다 달라, 파싱하지 않고
원문 그대로 저장한다(분석은 나중에). net-log 는 건드리지 않는다.

    ~/shade-net/ncell/YYYY-MM-DD.csv   (KST, 지난 날 .csv.gz, KEEP_DAYS 보관)
열: time · zncell(AT+ZNCELLINFO? 이웃셀) · cereg(AT+CEREG? serving 셀·등록상태) · zsinr(AT+ZSINR 안테나별)
    · cesq(AT+CESQ RSRP/RSRQ 인덱스) — 콤마는 ';' 로 바꿔 넣는다.
root 불필요(동글 telnet 은 별도 계정). 동글 USB 링크(192.168.0.x)로만 — LTE·기체 서비스 무관.
"""
import gzip
import os
import shutil
import socket
import time
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
LOG_DIR = os.path.expanduser(os.environ.get('NCELL_LOG_DIR', '~/shade-net/ncell'))
KEEP_DAYS = 30
HOST = os.environ.get('SHADEX_DONGLE_IP', '192.168.0.1')
PORT = int(os.environ.get('NCELL_TELNET_PORT', '4719'))
USER = os.environ.get('NCELL_TELNET_USER', 'root')
PW = os.environ.get('NCELL_TELNET_PW', 'oelinux123')
POLL_S = 2.0
CMDS = ['AT+ZNCELLINFO?', 'AT+CEREG?', 'AT+ZSINR', 'AT+CESQ']
COLS = ['time', 'zncell', 'cereg', 'zsinr', 'cesq']
IAC = 255


def _neg(sock, data):
    out = bytearray(); i = 0
    while i < len(data):
        if data[i] == IAC and i + 2 < len(data):
            c, o = data[i + 1], data[i + 2]
            if c == 253: out += bytes([IAC, 252, o])      # DO  -> WONT
            elif c == 251: out += bytes([IAC, 254, o])    # WILL-> DONT
            i += 3
        else:
            i += 1
    if out:
        sock.sendall(out)


def _read(sock, until, t=3.0):
    sock.settimeout(t); buf = b''
    try:
        while True:
            d = sock.recv(4096)
            if not d:
                break
            _neg(sock, d); buf += d
            if until(buf):
                break
    except socket.timeout:
        pass
    clean = bytearray(); i = 0
    while i < len(buf):
        if buf[i] == IAC:
            i += 3
        else:
            clean.append(buf[i]); i += 1
    return clean.decode('latin1', 'replace')


class Dongle:
    """동글 telnet 세션 하나를 유지하고, at(cmd) 로 AT 응답 원문을 돌려준다. 끊기면 다음 호출에서 다시 붙는다."""

    def __init__(self):
        self.s = None

    def _connect(self):
        self.close()
        s = socket.create_connection((HOST, PORT), timeout=6)
        _read(s, lambda b: b'login:' in b.lower(), 4)
        s.sendall((USER + '\r\n').encode()); _read(s, lambda b: b'password:' in b.lower(), 2)
        s.sendall((PW + '\r\n').encode()); _read(s, lambda b: b'#' in b or b'$' in b, 3)
        self.s = s

    def at(self, cmd):
        if self.s is None:
            self._connect()
        self.s.sendall(('at s "%s"\r\n' % cmd).encode())
        out = _read(self.s, lambda b: b'OK' in b or b'ERROR' in b, 3)
        # /bin/at 가 되비친 명령줄·프롬프트를 빼고, +RESP 줄만 한 줄로
        lines = [l.strip() for l in out.splitlines()
                 if l.strip() and 'at s "' not in l and not l.strip().endswith('#') and l.strip() != 'OK']
        return ' '.join(lines).replace(',', ';')

    def close(self):
        if self.s is not None:
            try:
                self.s.sendall(b'exit\r\n'); self.s.close()
            except OSError:
                pass
            self.s = None


def housekeep(today):
    cut = (datetime.now(KST) - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    for n in os.listdir(LOG_DIR):
        day = n[:10]
        p = os.path.join(LOG_DIR, n)
        if day < cut:
            os.remove(p)
        elif n.endswith('.csv') and day < today:          # 과거 날짜만 (시계 틀어진 부팅에 오늘·미래 파일 보호)
            gz = p + '.gz'
            with open(p, 'rb') as src, gzip.open(gz, 'ab' if os.path.exists(gz) else 'wb') as dst:
                shutil.copyfileobj(src, dst)
            os.remove(p)


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    dongle = Dongle()
    day, out = None, None
    nxt = time.monotonic()
    while True:
        nxt += POLL_S
        time.sleep(max(0.0, nxt - time.monotonic()))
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
        try:
            vals = [dongle.at(c) for c in CMDS]
        except Exception:
            dongle.close()                                 # 다음 주기에 재접속
            vals = ['', '', '', '']
        row = [now.strftime('%H:%M:%S')] + vals
        out.write(','.join(row) + '\n')


if __name__ == '__main__':
    main()
