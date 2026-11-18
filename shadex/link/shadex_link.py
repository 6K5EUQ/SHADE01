#!/usr/bin/env python3
"""shadex-link — 링크 서비스. 기체 링크(USB·LTE·ELRS)와 로컬 소비자(트래커·SHADEX·QGC)를 잇는다.

설계 정본은 shadex/DESIGN.md 「shadex-link — 링크 서비스」 절이다.

    USB  브리지 127.0.0.1:14550 ──┐                ┌─► 트래커 127.0.0.1:14552 (ELRS 만 — USB 는 브리지가 14551 로 직접 준다)
    ELRS 백팩 10.0.0.1 (AP 붙을 때) ───┼─ shadex-link ──┼─► SHADEX 127.0.0.1:14560 ◄─ 상행 127.0.0.1:14561
    LTE  기체 Pi5 브리지 (Tailscale) ───┘                └─► QGC    127.0.0.1:14570 ◄─ 상행 127.0.0.1:14571 (기본 꺼짐, 2026-11-18)
         LTE 하행은 트래커 127.0.0.1:14553 으로 따로 넘긴다 (트래커가 경로를 가른다)

🔴 이 서비스는 GCS 하트비트를 스스로 보내지 않는다. GCS 하트비트는 SHADEX 앱만 보낸다
   (앱이 꺼지면 아무도 안 보내서, 비행 중이면 COM_DL_LOSS_T 뒤 RTL — 의도된 동작).
   링크마다 1 Hz 로 보내는 것은 백팩·브리지가 「말을 건 곳」을 배우게 하는 깨우기 패킷뿐이다.

상행(14561·14571)은 프레임 단위로 파싱한다:
  - HEARTBEAT·RTL 명령은 활성 링크 전부로, 그 밖의 프레임은 **선택된 링크 하나**로만 보낸다
    (같은 명령이 두 링크로 가 미션 응답이 겹치는 것을 막는다).
    선택: auto(기본 — USB → LTE → ELRS 순으로 처음 살아 있는 링크) · USB · LTE · ELRS.
    「살아 있음」= 그 링크에서 최근 ALIVE_SEC 초 안에 바이트를 받았다.
    고정한 링크가 FALLBACK_SEC(5초) 넘게 끊기면 살아 있는 다른 링크(USB → LTE → ELRS 순)로 넘어가고,
    살아나면 되돌아온다. 살아 있는 링크가 하나도 없으면 명령은 버리고 로그를 남긴다.
    LTE 링크는 `--pi`(SHADEX_LINK_PI, 기체 Pi5 브리지 Tailscale 주소:14550)로 켠다 — 기본 off, rim3 의
    ~/.config/shadex-link.env 가 켠다. Pi5 브리지는 rim3 만 상행을 받는다.
  - 미션 잠금: MISSION_REQUEST_LIST·MISSION_COUNT 를 보낸 클라이언트가 잠금을 잡고, 그동안
    다른 클라이언트의 MISSION_* 프레임은 버린다.
선택은 제어 HTTP(127.0.0.1:4590 — GET /state, POST /select {"mode":...})로 바꾼다.

    .venv/bin/python shadex/link/shadex_link.py
    SHADEX_LINK_WAKE=raw .venv/bin/python shadex/link/shadex_link.py --pi 192.168.1.50:14550
"""

import argparse
import json
import os
import select
import socket
import struct
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# mavutil 은 이 변수가 없으면 MAVLink1 전용 모듈을 고른다 — 0xFD 프레임을 못 읽는다.
os.environ.setdefault('MAVLINK20', '1')
try:
    from pymavlink import mavutil
except ImportError:
    sys.exit('pymavlink 이 없다. .venv/bin/python 으로 돌려라.')

MAV = mavutil.mavlink

READ_CHUNK = 4096
WAKE_SEC = 1.0          # 깨우기 주기. 브리지 PEER_TIMEOUT(30초)·백팩 모두 넉넉히 넘는다
WATCH_SEC = 3.0         # 백팩 AP 를 다시 보는 주기
LOCK_SEC = 10.0         # 미션 잠금 유지 시간 (잠금을 쥔 쪽의 마지막 미션 프레임 기준)
ALIVE_SEC = 3.0         # 링크 「살아 있음」 — 이 안에 그 링크에서 바이트를 받았다
FALLBACK_SEC = 5.0      # 고정한 링크가 이만큼 끊기면 다른 링크로 넘어간다 (살아나면 되돌아온다)
DROP_LOG_SEC = 5.0      # 링크가 없어 버린 명령의 로그 간격

STAMP_MAGIC = b'SXT1'      # LTE 상행 앞머리 — 뒤에 보낸 시각(float64 초). Pi5 mav_bridge.StaleGate 가 뗀다
MODES = ('auto', 'USB', 'LTE', 'ELRS')
# 자동 선택 순서 — 유선, 그다음 LTE(대역 넓고 촘촘), 마지막 ELRS. 트래커 LINK_PRIORITY 와 같게.
AUTO_ORDER = ('USB', 'LTE', 'ELRS')
MSG_HEARTBEAT = MAV.MAVLINK_MSG_ID_HEARTBEAT
MSG_COMMAND_LONG = MAV.MAVLINK_MSG_ID_COMMAND_LONG

MSG_MISSION_ACK = MAV.MAVLINK_MSG_ID_MISSION_ACK
LOCK_START = {MAV.MAVLINK_MSG_ID_MISSION_REQUEST_LIST, MAV.MAVLINK_MSG_ID_MISSION_COUNT}


def log(msg):
    print(msg, flush=True)


def hostport(s, default_port=None):
    """'1.2.3.4:14550' → ('1.2.3.4', 14550). 'off'·빈 값이면 None."""
    s = (s or '').strip()
    if not s or s.lower() == 'off':
        return None
    if ':' in s:
        h, _, p = s.rpartition(':')
        return (h or '127.0.0.1', int(p))
    if default_port is None:
        raise ValueError('포트가 없다: %s' % s)
    return (s, default_port)


# ── 깨우기 패킷 ─────────────────────────────────────────────────────────
# 🔴 PX4 가 이것을 지상국으로 세면 안 된다 — 세면 앱이 꺼져도 「지상국 연결」로 남아
#    시동이 걸리고, 비행 중 지상국이 죽어도 RTL 이 안 걸린다.
#
#    근거 (PX4 src/modules/mavlink/mavlink_receiver.cpp, MavlinkReceiver::handle_message_heartbeat):
#        const bool same_system = (msg->sysid == mavlink_system.sysid);
#        if (same_system || hb.type == MAV_TYPE_GCS) {
#            switch (hb.type) { ... case MAV_TYPE_GCS: _heartbeat_type_gcs = now; ... }
#    지상국 연결 판정(_heartbeat_type_gcs → telemetry_status.heartbeat_type_gcs → Commander 의
#    gcs_connection_lost)은 type == MAV_TYPE_GCS 일 때만 갱신된다.
#    heartbeat-generic 은 type=MAV_TYPE_GENERIC(0), sysid 250 이다. 이 기체 MAV_SYS_ID=1 이라
#    same_system 도 거짓 — if 블록에 아예 안 들어가 어떤 「연결됨」 시각도 안 바뀐다.
#    raw 는 MAVLink 프레임이 아니라(0x00 은 시작 바이트 0xFD/0xFE 가 아니다) 파서가 버린다.
#    백팩이 텔레메트리를 주는지는 실기로만 안다 — 그래서 방식을 고를 수 있게 둔다.
WAKE_MODES = ('heartbeat-generic', 'raw', 'off')
WAKE_SYSID = 250
WAKE_COMPID = 191


def wake_packet(mode):
    if mode == 'off':
        return None
    if mode == 'raw':
        return b'\x00'
    if mode == 'heartbeat-generic':
        buf = []

        class _Out:
            def write(self, b):
                buf.append(bytes(b))

        m = MAV.MAVLink(_Out(), srcSystem=WAKE_SYSID, srcComponent=WAKE_COMPID)
        m.heartbeat_send(MAV.MAV_TYPE_GENERIC, MAV.MAV_AUTOPILOT_INVALID,
                         0, 0, MAV.MAV_STATE_UNINIT)
        return b''.join(buf)
    raise ValueError('wake 는 %s 중 하나다: %s' % ('|'.join(WAKE_MODES), mode))


# ── 백팩 감지 ──────────
def local_backpack_addr(host='10.0.0.1'):
    """이 PC 에 붙은 백팩 대역(10.0.0.x) 주소. 없으면 None.

    UDP connect() 는 패킷을 안 보내고 라우팅만 본다 — 3초마다 `ip` 를 띄우지 않으려고 이렇게 한다.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((host, 9))
        ip = s.getsockname()[0]
        return ip if ip.startswith('10.0.0.') else None
    except OSError:
        return None
    finally:
        s.close()


def backpack_ports(host='10.0.0.1', default=(14555, 14550)):
    """백팩의 (listen, send) 포트. GET /mavlink → {"ports":{"listen":14555,"send":14550}}.

    🔴 말을 걸 곳은 listen 이다(send 가 아니다). 헷갈리면 백팩이 GCS 주소를 못 배운다
       (실측 rim3 2026-09-05). 실패하면 ELRS 기본값.
    """
    try:
        with urllib.request.urlopen('http://%s/mavlink' % host, timeout=3) as r:
            p = json.loads(r.read().decode())['ports']
            return int(p['listen']), int(p['send'])
    except Exception:
        return default


# ── 링크 ───────────────────────────────────────────────────────────────
class Link:
    """기체 쪽 링크 하나. sock 이 열려 있으면 활성이다."""
    kind = '?'
    consumers = ('app', 'qgc')          # 하행을 받을 로컬 소비자

    def __init__(self):
        self.sock = None
        self.dest = None                 # 상행·깨우기를 보낼 곳
        self.last_wake = -1e9
        self.last_rx = None              # 이 링크에서 마지막으로 받은 시각 (서비스 시계)

    @property
    def active(self):
        return self.sock is not None and self.dest is not None

    def accept(self, addr):
        """이 송신자가 받은 링크의 상대가 맞나."""
        return True

    def send(self, data):
        if not self.active:
            return
        try:
            self.sock.sendto(data, self.dest)
        except OSError:
            pass                         # 링크가 잠시 없을 수 있다. 다음 주기에 다시 한다

    def tick(self, now):
        pass

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None


class UdpOutLink(Link):
    """정해진 주소로 보내 피어로 등록하고 그 답을 받는다 (브리지·Pi)."""

    def __init__(self, kind, dest, bind=('', 0)):
        super().__init__()
        self.kind = kind
        self.dest = dest
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # 🔴 브리지는 14551 출발을 읽기 전용으로 버린다 — 0 이면 커널이 임시 포트를 준다.
        s.bind(bind)
        s.setblocking(False)
        self.sock = s
        log('링크 %s → %s:%d' % (kind, dest[0], dest[1]))

    def accept(self, addr):
        return addr == self.dest


class PiLink(UdpOutLink):
    """기체 탑재 Pi5 브리지 — LTE·Tailscale 너머. 하행은 트래커의 LTE 자리(tracker_lte)로 간다."""
    consumers = ('tracker_lte', 'app', 'qgc')

    def __init__(self, dest, bind=('', 0), clock=time.time):
        super().__init__('LTE', dest, bind)
        self.wall = clock

    def send(self, data):
        # 🔴 보낸 시각을 붙인다 — Pi5 브리지가 늦게 몰려 온 상행(DERP 중계에 쌓였던 것)을 FC 에 안 쓴다.
        #    형식은 shade-bridge/mav_bridge.py 의 STAMP_MAGIC 과 같다. 바꾸면 둘 다 바꾼다.
        super().send(STAMP_MAGIC + struct.pack('<d', self.wall()) + data)


class ElrsLink(Link):
    """ELRS 백팩. AP 에 붙어 10.0.0.x 가 생기면 그 주소의 send 포트를 잡고, 사라지면 닫는다.

    addr_fn·ports_fn 은 시험에서 주입한다 (실제 네트워크를 안 건드린다).
    """
    kind = 'ELRS'
    consumers = ('tracker', 'app', 'qgc')

    def __init__(self, host='10.0.0.1', addr_fn=None, ports_fn=None, bind_ip=None):
        super().__init__()
        self.host = host
        self.addr_fn = addr_fn or (lambda: local_backpack_addr(host))
        self.ports_fn = ports_fn or (lambda: backpack_ports(host))
        self.bind_ip = bind_ip           # 시험용: 감지된 주소 대신 여기에 바인딩
        self.want = None                 # 감시 스레드가 정한 (로컬 주소, listen, send)
        self.cur = None
        self.last_watch = -1e9
        self.warned_bind = None
        self.dbm = None                  # RADIO_STATUS remrssi → 기체 쪽 수신 세기(dBm). 링크 막대용
        self._p = None

    def note(self, data):
        """하행에서 RADIO_STATUS 만 본다 (백팩 하행은 ~1 KB/s 라 파싱해도 싸다)."""
        if self._p is None:
            self._p = _parser()
        for m, _ in frames(self._p, data):
            if m is not None and m.get_type() == 'RADIO_STATUS' and 0 < m.remrssi < 200:
                self.dbm = -int(m.remrssi)

    def watch(self):
        """AP 상태를 본다. HTTP 조회가 3초 걸릴 수 있어 주 루프 밖(스레드)에서 부른다."""
        addr = self.addr_fn()
        if addr is None:
            self.want = None
        elif self.want is None or self.want[0] != addr:
            # 🔴 포트는 AP 가 돌아올 때마다 다시 묻는다 — 한 번 실패해 기본값으로 굳으면
            #    나중에 AP 가 올라와도 틀린 포트로 계속 쏜다 (실측 2026-09-06).
            listen, send = self.ports_fn()
            self.want = (addr, listen, send)

    def accept(self, addr):
        return addr[0] == self.dest[0]

    def tick(self, now):
        want = self.want
        if want == self.cur:
            return
        if self.cur is not None:
            self.close()
            log('링크 사라짐 ELRS %s:%d' % (self.cur[0], self.cur[2]))
            self.cur = None
            self.dest = None
            self.last_rx = None
            self.dbm = None
        if want is None:
            return
        addr, listen, send = want
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind((self.bind_ip or addr, send))
        except OSError as e:
            s.close()
            if self.warned_bind != (want, e.errno):
                self.warned_bind = (want, e.errno)
                log('ELRS %s:%d 를 못 연다 (%s) — 다음 주기에 다시 한다' % (addr, send, e))
            return
        s.setblocking(False)
        self.sock = s
        self.dest = (self.host, listen)
        self.cur = want
        self.warned_bind = None
        self.last_wake = -1e9
        log('링크 생김 ELRS %s:%d ↔ 백팩 %s:%d' % (addr, send, self.host, listen))


# ── 미션 잠금 ───────────────────────────────────────────────────────────
class MissionLock:
    """한 번에 한 클라이언트만 미션을 주고받게 한다.

    잡기: 클라이언트가 MISSION_REQUEST_LIST 또는 MISSION_COUNT 를 보낸다.
    풀기: FC 쪽에서 MISSION_ACK 가 온다(업로드 끝) · 잠금을 쥔 클라이언트가 MISSION_ACK 를
          보낸다(다운로드 끝 — 이때는 FC 가 ACK 를 안 보낸다) · 쥔 쪽의 마지막 미션 프레임 뒤
          timeout 초가 지난다.
    """

    def __init__(self, clock, timeout=LOCK_SEC):
        self.clock = clock
        self.timeout = timeout
        self.owner = None
        self.last = 0.0
        self.blocked = 0

    def _expire(self):
        if self.owner is not None and self.clock() - self.last > self.timeout:
            log('미션 잠금 해제 %s (%.0f초 무응답)' % (self.owner, self.timeout))
            self.owner = None

    def held(self):
        self._expire()
        return self.owner is not None

    def uplink(self, client, msg):
        """클라이언트 → FC 프레임. 통과면 True."""
        self._expire()
        if not msg.get_type().startswith('MISSION_'):
            return True
        if self.owner is not None and self.owner != client:
            self.blocked += 1
            log('미션 차단 %s %s (잠금: %s)' % (client, msg.get_type(), self.owner))
            return False
        mid = msg.get_msgId()
        if self.owner is None and mid in LOCK_START:
            log('미션 잠금 획득 %s (%s)' % (client, msg.get_type()))
            self.owner = client
        if self.owner == client:
            self.last = self.clock()
            if mid == MSG_MISSION_ACK:
                log('미션 잠금 해제 %s (클라이언트 ACK)' % client)
                self.owner = None
        return True

    def downlink(self, msg):
        if self.owner is not None and msg.get_msgId() == MSG_MISSION_ACK:
            log('미션 잠금 해제 %s (FC ACK type=%d)' % (self.owner, msg.type))
            self.owner = None


# ── 서비스 ─────────────────────────────────────────────────────────────
def _parser():
    p = MAV.MAVLink(None)
    p.robust_parsing = True
    return p


def frames(parser, data):
    """datagram → [(msg, 원래 바이트)]. MAVLink 가 아닌 바이트는 (None, 바이트) 로 그대로 둔다."""
    out = []
    for m in parser.parse_buffer(data) or []:
        if m.get_type() == 'BAD_DATA':
            out.append((None, bytes(m.data)))
        else:
            out.append((m, bytes(m.get_msgbuf())))
    return out


class Service:
    def __init__(self, links, consumers, clients, wake=b'', clock=time.monotonic,
                 lock_sec=LOCK_SEC):
        """links: [Link]. consumers: {'tracker'|'app'|'qgc': (host, port)} 하행 대상.
        clients: {'app'|'qgc': (host, port)} 상행을 받으려고 서비스가 바인딩하는 주소."""
        self.links = links
        self.consumers = consumers
        self.clock = clock
        self.wake = wake
        self.lock = MissionLock(clock, lock_sec)
        self.client_socks = {}           # 이름 → 소켓. 그 소비자에게 하행도 이 소켓으로 보낸다
        self.cparsers = {}
        for name, addr in clients.items():
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(addr)
            s.setblocking(False)
            self.client_socks[name] = s
            self.cparsers[name] = _parser()
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)   # 소켓 없는 소비자(트래커)용
        self.dparsers = {}               # 잠금 중에만 하행을 파싱한다 (ACK 를 찾으려고)
        self.stats = {'down': 0, 'up': 0, 'dropped': 0, 'nolink': 0}
        self.mode = 'auto'               # 제어 HTTP 스레드가 바꾼다 (문자열 대입 하나라 락 없음)
        self.t0 = clock()
        self.last_drop_log = -1e9
        self.err_log = {}           # 예외 자리 → 마지막으로 남긴 때

    # ── 링크 선택 ──
    def _link(self, kind):
        for link in self.links:
            if link.kind == kind:
                return link
        return None

    def _alive(self, link, now):
        return (link is not None and link.active and link.last_rx is not None
                and now - link.last_rx < ALIVE_SEC)

    def selected(self, now=None):
        """명령(하트비트가 아닌 프레임)이 나갈 링크. 없으면 None."""
        now = self.clock() if now is None else now
        mode = self.mode
        if mode == 'auto':
            for kind in AUTO_ORDER:
                link = self._link(kind)
                if self._alive(link, now):
                    return link
            return None
        link = self._link(mode)
        if self._alive(link, now):
            return link
        # 고정한 링크가 FALLBACK_SEC 넘게 끊겼으면 살아 있는 다른 링크로 넘어간다.
        # 고정 링크가 다시 살아나면 위에서 바로 그것을 고른다 (모드는 그대로 고정).
        last = link.last_rx if link is not None and link.last_rx is not None else self.t0
        if now - last >= FALLBACK_SEC:
            for kind in AUTO_ORDER:
                other = self._link(kind)
                if other is not link and self._alive(other, now):
                    return other
        return None

    def select(self, mode):
        if mode not in MODES:
            raise ValueError('mode 는 %s 중 하나다' % '|'.join(MODES))
        if mode != self.mode:
            log('링크 선택 %s → %s' % (self.mode, mode))
        self.mode = mode

    def state(self):
        now = self.clock()
        links = {}
        for kind in AUTO_ORDER:
            link = self._link(kind)
            if link is None:
                continue                 # 꺼 둔 링크(--pi off 등)는 상태에 안 낸다
            t = link.last_rx if link.active else None
            links[kind] = {'up': self._alive(link, now), 'open': link.active,   # open: 상행을 보낼 수 있다(하행과 별개)
                           'age': None if t is None else round(now - t, 1)}
            if kind == 'ELRS' and link.dbm is not None:
                links[kind]['dbm'] = link.dbm
        sel = self.selected(now)
        fb = self.mode != 'auto' and sel is not None and sel.kind != self.mode
        return {'mode': self.mode, 'active': sel.kind if sel else None, 'fallback': fb, 'links': links}

    def _to_consumer(self, name, data):
        addr = self.consumers.get(name)
        if addr is None:
            return
        s = self.client_socks.get(name, self.out)
        try:
            s.sendto(data, addr)
        except OSError:
            pass

    def _downlink(self, link, data):
        self.stats['down'] += 1
        link.last_rx = self.clock()
        if link.kind == 'ELRS':
            link.note(data)
        for name in link.consumers:
            self._to_consumer(name, data)
        if self.lock.held():
            p = self.dparsers.setdefault(id(link), _parser())
            for m, _ in frames(p, data):
                if m is not None:
                    self.lock.downlink(m)
        else:
            self.dparsers.clear()

    def _uplink(self, client, data):
        # 하트비트는 활성 링크 전부 — 앱의 GCS 하트비트가 USB·LTE·ELRS 로 모두 간다.
        # 나머지는 선택된 링크 하나로만. 선택된 링크는 datagram 을 순서 그대로 받는다.
        sel = self.selected()
        keep, hbs, nolink = [], [], 0
        for m, raw in frames(self.cparsers[client], data):
            if m is not None and (m.get_msgId() == MSG_HEARTBEAT or (
                    m.get_msgId() == MSG_COMMAND_LONG and m.command == MAV.MAV_CMD_NAV_RETURN_TO_LAUNCH)):
                hbs.append(raw)          # RTL 도 — 하행이 끊겨 선택 링크가 없어도 상행으로 나가야 한다
            elif sel is None:
                nolink += 1              # 잠금보다 먼저 버린다 — 안 나간 프레임이 잠금을 잡으면 안 된다
                continue
            elif m is not None and not self.lock.uplink(client, m):
                self.stats['dropped'] += 1
                continue
            keep.append(raw)
        if nolink:
            self.stats['nolink'] += nolink
            now = self.clock()
            if now - self.last_drop_log >= DROP_LOG_SEC:
                self.last_drop_log = now
                log('명령 버림 %s %d프레임 — 선택 %s 링크가 죽어 있다 (누적 %d)'
                    % (client, nolink, self.mode, self.stats['nolink']))
        if not keep:
            return
        self.stats['up'] += 1
        hb = b''.join(hbs)
        for link in self.links:
            if link is sel:
                link.send(b''.join(keep))
            elif hb:
                link.send(hb)

    def step(self, timeout=0.2):
        now = self.clock()
        for link in self.links:
            link.tick(now)
            if self.wake and link.active and now - link.last_wake >= WAKE_SEC:
                link.last_wake = now
                link.send(self.wake)
        rmap = {}
        for link in self.links:
            if link.sock is not None:
                rmap[link.sock] = ('link', link)
        for name, s in self.client_socks.items():
            rmap[s] = ('client', name)
        r, _, _ = select.select(list(rmap), [], [], timeout)
        for s in r:
            what, who = rmap[s]
            while True:
                try:
                    data, addr = s.recvfrom(READ_CHUNK)
                except (BlockingIOError, InterruptedError):
                    break
                except OSError:
                    break                # ICMP 거부 등 — 이 소켓은 이번 주기에 그만 읽는다
                if not data:
                    break
                # 🔴 프레임 하나의 예외가 서비스를 끄지 않게 (2026-11-18) — 꺼지면 재시작까지 하트비트가 3~5초 빈다
                try:
                    if what == 'link':
                        if who.accept(addr):
                            self._downlink(who, data)
                    else:
                        self._uplink(who, data)
                except Exception as e:
                    self._error('%s %s' % (what, getattr(who, 'kind', who)), e)

    def _error(self, where, e):
        """처리 중 예외 — 세고, 같은 자리는 DROP_LOG_SEC 에 한 줄만 남긴다 (첫 번은 traceback 까지)."""
        self.stats['errors'] = self.stats.get('errors', 0) + 1
        now = self.clock()
        last = self.err_log.get(where)
        if last is None:
            import traceback
            log('🔴 처리 예외 %s: %r\n%s' % (where, e, traceback.format_exc()))
        elif now - last < DROP_LOG_SEC:
            return
        else:
            log('🔴 처리 예외 %s: %r (누적 %d)' % (where, e, self.stats['errors']))
        self.err_log[where] = now

    def close(self):
        for link in self.links:
            link.close()
        for s in self.client_socks.values():
            s.close()
        self.out.close()


# ── 제어 HTTP (127.0.0.1:4590) ─────────────────────────────────────────
def _local_host(host):
    h = (host or '').strip().lower()
    h = h[:h.find(']') + 1] if h.startswith('[') else h.rsplit(':', 1)[0]
    return h in ('127.0.0.1', 'localhost', '[::1]')


def make_ctl_server(svc, addr):
    """GET /state · POST /select {"mode":"auto|USB|ELRS"} → 둘 다 svc.state()."""

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, d):
            body = json.dumps(d, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.split('?')[0] == '/state':
                return self._send(200, svc.state())
            self._send(404, {'error': 'not found'})

        def do_POST(self):
            path = self.path.split('?')[0]
            n = int(self.headers.get('Content-Length') or 0)
            # 🔴 SHADEX 백엔드(파이썬)만 부른다. 브라우저에 열린 남의 페이지(CSRF)·DNS 재바인딩을 막는다 —
            #    브라우저는 POST 에 늘 Origin 을 붙이고, 백엔드는 안 붙인다. Host 는 루프백이어야 한다.
            #    (X-SHADEX 는 요구하지 않는다 — 그 헤더를 안 보내는 백엔드 사본도 아직 돈다)
            if self.headers.get('Origin') or not _local_host(self.headers.get('Host')):
                self.rfile.read(n)
                return self._send(403, {'error': 'forbidden'})
            if path != '/select':
                return self._send(404, {'error': 'not found'})
            try:
                d = json.loads(self.rfile.read(n) or b'{}')
                svc.select(d['mode'])
            except (ValueError, KeyError, TypeError):
                return self._send(400, {'error': 'need {"mode":"%s"}' % '|'.join(MODES)})
            self._send(200, svc.state())

    srv = ThreadingHTTPServer(addr, H)
    srv.daemon_threads = True
    return srv


def _watch_loop(elrs):
    while True:
        try:
            elrs.watch()
        except Exception as e:
            # 🔴 이 스레드가 죽으면 백팩이 영영 안 잡힌다 — 무슨 예외든 계속 돈다.
            log('ELRS 감시 오류(계속한다): %s' % e)
        time.sleep(WATCH_SEC)


def main(argv=None):
    env = os.environ.get
    ap = argparse.ArgumentParser(description='SHADEX 링크 서비스 (GCS 하트비트는 안 보낸다)')
    ap.add_argument('--usb', default=env('SHADEX_LINK_USB', '127.0.0.1:14550'),
                    help="브리지 주소. 'off' 면 끈다")
    ap.add_argument('--elrs', default=env('SHADEX_LINK_ELRS', 'on'), choices=('on', 'off'))
    ap.add_argument('--backpack', default=env('SHADEX_LINK_BACKPACK', '10.0.0.1'))
    ap.add_argument('--pi', default=env('SHADEX_LINK_PI', 'off'),
                    help="기체 Pi5 브리지 주소 (LTE). 'off' 면 끈다")
    ap.add_argument('--wake', default=env('SHADEX_LINK_WAKE', 'heartbeat-generic'),
                    choices=WAKE_MODES)
    ap.add_argument('--tracker', default=env('SHADEX_LINK_TRACKER', '127.0.0.1:14552'),
                    help='ELRS 하행을 넘길 트래커')
    ap.add_argument('--tracker-lte', default=env('SHADEX_LINK_TRACKER_LTE', '127.0.0.1:14553'),
                    help='LTE 하행을 넘길 트래커 자리')
    ap.add_argument('--app', default=env('SHADEX_LINK_APP', '127.0.0.1:14560'))
    ap.add_argument('--app-in', default=env('SHADEX_LINK_APP_IN', '127.0.0.1:14561'))
    # 🔴 QGC 입구는 기본으로 닫는다 (2026-11-18) — QGC 를 안 쓰고, 열려 있으면 rim3 의 아무 프로세스나 14571 로 FC 에 쓴다.
    #    쓰려면 SHADEX_LINK_QGC=127.0.0.1:14570 · SHADEX_LINK_QGC_IN=127.0.0.1:14571 로 연다
    ap.add_argument('--qgc', default=env('SHADEX_LINK_QGC', 'off'))
    ap.add_argument('--qgc-in', default=env('SHADEX_LINK_QGC_IN', 'off'))
    ap.add_argument('--lock-sec', type=float, default=float(env('SHADEX_LINK_LOCK_SEC', LOCK_SEC)))
    ap.add_argument('--ctl', default=env('SHADEX_LINK_CTL', '127.0.0.1:4590'),
                    help="링크 선택 제어 HTTP. 'off' 면 끈다")
    a = ap.parse_args(argv)

    links = []
    usb = hostport(a.usb)
    if usb:
        # 브리지가 localhost 에만 열려 있으니 이 소켓도 localhost 에만 연다 — 네트워크에서 안 보인다.
        links.append(UdpOutLink('USB', usb, bind=('127.0.0.1' if usb[0].startswith('127.') else '', 0)))
    pi = hostport(a.pi)
    if pi:
        links.append(PiLink(pi))
    elrs = None
    if a.elrs == 'on':
        elrs = ElrsLink(a.backpack)
        links.append(elrs)
        log('링크 ELRS — 백팩 %s AP 를 %.0f초마다 본다' % (a.backpack, WATCH_SEC))

    consumers = {k: hostport(v) for k, v in
                 (('tracker', a.tracker), ('tracker_lte', a.tracker_lte), ('app', a.app), ('qgc', a.qgc))}
    clients = {k: hostport(v) for k, v in (('app', a.app_in), ('qgc', a.qgc_in))}
    clients = {k: v for k, v in clients.items() if v}

    svc = Service(links, consumers, clients, wake=wake_packet(a.wake), lock_sec=a.lock_sec)
    log('깨우기 %s (GCS 하트비트 아님) · 하행 → %s · 상행 ← %s'
        % (a.wake,
           ' '.join('%s=%s:%d' % (k, v[0], v[1]) for k, v in consumers.items() if v),
           ' '.join('%s=%s:%d' % (k, v[0], v[1]) for k, v in clients.items())))
    if elrs is not None:
        threading.Thread(target=_watch_loop, args=(elrs,), daemon=True).start()
    ctl = hostport(a.ctl)
    if ctl:
        threading.Thread(target=make_ctl_server(svc, ctl).serve_forever, daemon=True).start()
        log('링크 선택 %s · 제어 http://%s:%d' % (svc.mode, ctl[0], ctl[1]))
    try:
        while True:
            try:
                svc.step()
            except KeyboardInterrupt:
                raise
            except Exception as e:      # 주기 하나가 터져도 서비스는 산다 — 하트비트 전달이 끊기지 않게
                svc._error('step', e)
                time.sleep(0.05)
    except KeyboardInterrupt:
        log('종료')
    finally:
        svc.close()


if __name__ == '__main__':
    main()
