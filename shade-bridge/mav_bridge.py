#!/usr/bin/env python3
"""FC 시리얼 ↔ UDP MAVLink 브리지.

FC 를 USB 로 직결한 PC(rim3)와, FC 를 UART(예비 USB)로 잡은 기체 탑재 Pi5 에서 **같은 파일이** 돈다.
FC 를 읽어 UDP 로 중계하고, 반대 방향도 그대로 흘린다.

    ./mav_bridge.py 127.0.0.1:14551        # rim3 (pc_bridge.sh) · Pi5 (pi/shade-bridge.service) 모두 이 꼴

인자로 준 주소는 "고정 대상" 이다. GCS 가 먼저 말을 걸지 않아도 텔레메트리를
밀어주므로, 대상은 UDP 만 바인딩하면 기체가 뜬다. 지금 고정 대상은 이 기계의 로컬 트래커
(127.0.0.1:14551, 읽기 전용) 하나다 — 다른 PC 로 중계하던 것은 2026-10-12 에 없앴다.
인자 없이 띄우면 먼저 말을 걸어온 GCS 에게만 보낸다 (Pi5 는 rim3 링크 서비스만, MAV_ALLOW).

환경변수:
    MAV_SERIAL   시리얼 포트 (기본 이 기체 FC 의 by-id 링크 — FC USB 직결)
    MAV_BAUD     보레이트   (기본 921600)
    MAV_UDP_PORT UDP 리슨 포트 (기본 14550)
    MAV_SERIALS  우선순위 목록 "경로@보레이트,…" — 앞이 메인, 뒤가 예비. "usb" 는 이 기체 FC 의 by-id 링크.
                 주면 MAV_SERIAL·MAV_BAUD 는 안 쓴다. 기체 탑재 Pi5: /dev/ttyAMA0@921600,usb
    MAV_PEER_BATCH_MS  peer 로 보낼 바이트를 이만큼 모아 보낸다 (기본 0 = 읽는 대로). Pi5 LTE 패킷 수 절약
    MAV_PEER_DROP_ARMED  시동 중에만 peer(원격 GCS)로 안 보낼 메시지 ID "331,105,…". 고정 대상(로컬 트래커·tlog)은
                 그대로 받는다. 비우면 거르지 않는다 (기본). 기체 탑재 Pi5 의 LTE 절약용

pyserial 외에는 의존성이 없다. mavlink-router / MAVProxy / pymavlink 를 쓰지
않는 이유는 프레임을 해석할 필요가 없기 때문이다 — 바이트를 그대로 옮긴다.
"""

import os
import select
import socket
import struct
import sys
import time

import serial

# 🔴 ttyACM0 을 기본으로 두지 마라 — 다른 기체 FC 가 꽂히면 그것을 중계한다.
#    by-id 링크 그 자체를 연다 (다시 열 때도 이 FC 만 열린다). 정본은 fcport.
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "fc"))
import fcport                                              # noqa: E402

SERIAL_PORT = os.environ.get("MAV_SERIAL") or fcport.BY_ID   # 글롭이면 열 때마다 찾는다
BAUD = int(os.environ.get("MAV_BAUD", "921600"))


def parse_serials(spec):
    """'/dev/ttyAMA0@921600,usb' → [('/dev/ttyAMA0', 921600), (fcport.BY_ID, BAUD)]."""
    out = []
    for item in (spec or "").split(","):
        path, _, baud = item.strip().partition("@")
        if path:
            out.append((fcport.BY_ID if path == "usb" else path, int(baud or BAUD)))
    return out


# (경로, 보레이트) 우선순위. 하나면 예전과 같다 (rim3 USB 직결).
CANDIDATES = parse_serials(os.environ.get("MAV_SERIALS")) or [(SERIAL_PORT, BAUD)]
SWITCH_S = 5.0        # 후보가 둘 이상일 때 이만큼 FC 데이터가 없으면 다음 후보로 넘어간다
FAILBACK_S = 30.0     # 예비로 도는 동안 이 간격으로 메인에 이 기체 하트비트가 오는지 본다
UDP_PORT = int(os.environ.get("MAV_UDP_PORT", "14550"))

# 어느 주소에 바인딩할지. 비워두면 Tailscale 주소를 찾아 거기에만 연다.
# 0.0.0.0 을 명시하면 모든 인터페이스에 열린다 — 공인 IP 가 있는 PC 에서는 위험하다.
BIND_ADDR = os.environ.get("MAV_BIND", "")

# 이 IP 들에서 온 UDP 만 FC 로 흘린다. 고정 대상 + 로컬 + 자기 자신은 자동 포함.
# 쉼표로 더 추가할 수 있다.  MAV_ALLOW_ANY=1 이면 검사를 끈다 (권장하지 않음).
ALLOW_EXTRA = [x.strip() for x in os.environ.get("MAV_ALLOW", "").split(",") if x.strip()]
ALLOW_ANY = os.environ.get("MAV_ALLOW_ANY", "") == "1"

# Tailscale 이 쓰는 CGNAT 대역 100.64.0.0/10.
TAILSCALE_NET = (100 << 24) | (64 << 16)
TAILSCALE_MASK = 0xFFC00000

# 이 시간 동안 아무 것도 안 보낸 GCS 는 목록에서 뺀다. 고정 대상은 영향 없다.
PEER_TIMEOUT = 30.0

# 시리얼이 사라졌을 때 다시 열어보는 간격.
REOPEN_INTERVAL = 2.0
# 🔴 FC 쓰기 제한시간 (2026-11-18). FC 가 받기를 멈추면(USB 버퍼가 참) 쓰기가 영원히 막혀 루프 전체 — FC 읽기·
#    중계·먹통 감시까지 — 가 선다. 넘으면 그 datagram 만 버리고, WRITE_STALL_S 넘게 이어지면 포트를 다시 연다.
WRITE_TIMEOUT_S = 0.2
WRITE_STALL_S = 3.0
STALL_EXIT_S = 30        # 장치가 보이는데 FC 데이터가 이만큼 없으면 먹통으로 보고 종료한다

# Tailscale 주소가 아직 없을 때 다시 찾아보는 간격 (부팅 직후 레이스).
TAILSCALE_WAIT_INTERVAL = 3.0

# 한 번에 읽는 최대 바이트. MAVLink v2 최대 프레임(280B)보다 넉넉하게.
READ_CHUNK = 4096

# peer 로 보낼 바이트를 이만큼(ms) 모아 보낸다. LTE 는 Tailscale 중계 포장이 패킷마다 붙어 바이트보다
# 패킷 수가 사용량을 정한다 (2026-11-06 비행: 1340 pkt/s, 동글 tx 가 내용의 약 5배). 0 이면 읽는 대로 (기본).
PEER_BATCH_S = float(os.environ.get("MAV_PEER_BATCH_MS", "0")) / 1000.0
PEER_BATCH_MAX = 1200    # Tailscale MTU 1280 아래 — 쪼개지지 않게

# 시동 중 peer 로 안 보낼 메시지 ID. 지상(시동 꺼짐)에서는 전부 보낸다 — 비행 전 점검(preflight)이
# HIGHRES_IMU·SCALED_PRESSURE·ALTITUDE 등을 peer 로 읽는다.
PEER_DROP_ARMED = {int(x) for x in os.environ.get("MAV_PEER_DROP_ARMED", "").split(",") if x.strip()}

# FILE_TRANSFER_PROTOCOL — FC 의 MAVFTP 응답(로그 받기 ~500 KB/s)은 FTP 를 보낸 peer 에게만 준다.
# 기체 Pi5 에서 백엔드가 브리지 너머로 로그를 받는 동안 같은 바이트가 LTE 로 rim3 에도 가지 않게 (2026-11-10).
FTP_MSG = 110


def msgids(data):
    """UDP 데이터그램 속 MAVLink 메시지 ID 들 (앞에서부터 프레임 단위로)."""
    out, i, n = [], 0, len(data)
    while i < n:
        c = data[i]
        if c == 0xFD and n - i >= 10:
            out.append(data[i + 7] | data[i + 8] << 8 | data[i + 9] << 16)
            i += 12 + data[i + 1] + (13 if data[i + 2] & 1 else 0)
        elif c == 0xFE and n - i >= 6:
            out.append(data[i + 5])
            i += 8 + data[i + 1]
        else:
            i += 1
    return out


class PeerFilter:
    """FC 바이트 흐름을 MAVLink 프레임으로 갈라 시동 중이면 `drop` 의 메시지를 뺀다.

    시동 여부는 흐름 속 FC(comp 1) HEARTBEAT 의 base_mode 로 본다. 프레임이 아닌 바이트(동기 전)는
    그대로 흘린다 — 거르는 쪽이 틀려도 텔레메트리가 사라지지 않게. 끝이 잘린 프레임은 다음 조각까지 들고 있다.
    """
    MAX_FRAME = 280

    def __init__(self, drop):
        self.drop = set(drop)
        self.buf = bytearray()
        self.armed = False
        self.ftp = []            # FTP(110) 프레임은 따로 — 요청한 peer 에게만 간다 (꺼내 쓴 쪽이 비운다)

    def feed(self, data):
        return b"".join(self.segments(data))

    def segments(self, data):
        """feed 와 같되 조각 목록으로 — 한 조각은 온전한 프레임 하나이거나 프레임이 아닌 바이트 덩어리다.
        묶어 보낼 때(pack) 프레임이 데이터그램 경계에 걸려 잘리지 않게 한다."""
        b = self.buf
        b += data
        out = []
        i = 0
        n = len(b)
        while i < n:
            c = b[i]
            if c == 0xFD:
                if n - i < 10:
                    break
                ln, flags = b[i + 1], b[i + 2]
                total = 12 + ln + (13 if flags & 1 else 0)
                comp, msgid, pay = b[i + 6], b[i + 7] | b[i + 8] << 8 | b[i + 9] << 16, i + 10
            elif c == 0xFE:
                if n - i < 6:
                    break
                ln = b[i + 1]
                total = 8 + ln
                comp, msgid, pay = b[i + 4], b[i + 5], i + 6
            else:
                j = i + 1
                while j < n and b[j] not in (0xFD, 0xFE):
                    j += 1
                out.append(bytes(b[i:j]))
                i = j
                continue
            if n - i < total:
                break
            if msgid == 0 and comp == 1:
                # HEARTBEAT: custom_mode(4) type autopilot base_mode … — v2 는 끝의 0 을 잘라 보낸다
                self.armed = ln > 6 and bool(b[pay + 6] & 0x80)
            if msgid == FTP_MSG:
                self.ftp.append(bytes(b[i:i + total]))
            elif not (self.armed and msgid in self.drop):
                out.append(bytes(b[i:i + total]))
            i += total
        del b[:i]
        if len(b) > self.MAX_FRAME:          # 길이 바이트가 쓰레기였다 — 들고 있지 말고 흘린다
            out.append(bytes(b))
            b.clear()
        return out


def pack(segments, size=PEER_BATCH_MAX):
    """조각들을 size 이하 데이터그램으로 묶는다. 조각은 쪼개지 않는다 — size 보다 긴 조각
    (프레임이 아닌 바이트 덩어리만 그럴 수 있다)만 잘라 보낸다."""
    out, cur = [], bytearray()
    for seg in segments:
        if cur and len(cur) + len(seg) > size:
            out.append(bytes(cur))
            cur.clear()
        while len(seg) > size:
            out.append(bytes(seg[:size]))
            seg = seg[size:]
        cur += seg
    if cur:
        out.append(bytes(cur))
    return out


def log(msg):
    print(msg, flush=True)


def parse_target(s):
    """'IP:PORT' 또는 'IP' (포트 생략 시 UDP_PORT)."""
    if ":" in s:
        host, _, port = s.rpartition(":")
        return (host, int(port))
    return (s, UDP_PORT)


def ip_to_int(ip):
    try:
        a, b, c, d = (int(x) for x in ip.split("."))
    except ValueError:
        return None
    return (a << 24) | (b << 16) | (c << 8) | d


def is_tailscale(ip):
    v = ip_to_int(ip)
    return v is not None and (v & TAILSCALE_MASK) == TAILSCALE_NET


def local_addr_for(target_ip):
    """target 으로 나갈 때 커널이 고를 로컬 주소. 패킷은 보내지 않는다."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((target_ip, 9))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def find_tailscale_addr(fixed):
    """Tailscale 로컬 주소를 찾는다. 못 찾으면 None."""
    # 고정 대상 중 Tailscale 주소로 나가는 경로의 로컬 주소를 쓴다.
    for host, _ in fixed:
        if is_tailscale(host):
            local = local_addr_for(host)
            if local and is_tailscale(local):
                return local

    # 고정 대상이 없으면 Tailscale 의 MagicDNS 주소로 경로를 물어본다.
    local = local_addr_for("100.100.100.100")
    if local and is_tailscale(local):
        return local

    return None


def pick_bind_addr(fixed):
    """바인딩할 주소를 고른다. Tailscale 주소가 있으면 거기에만 연다.

    🔴 0.0.0.0 으로 폴백하지 않는다 (2026-09-21). 와일드카드로 열면 이 PC 의
       **모든** 인터페이스를 먹는데, 거기에는 ELRS 백팩 AP 주소(10.0.0.x)도
       들어간다. 그러면 라이브 트래커가 백팩 포트를 못 열어 ELRS 경로가
       통째로 막힌다 — 2026-09-18 부팅 때 실제로 그랬고, 사흘 뒤 알아챘다.
       그때 브리지는 멀쩡히 도는 것처럼 보였다. 조용히 넓게 여는 것보다
       늦게라도 좁게 여는 편이 낫다.

    부팅 직후에는 Tailscale 이 아직 안 올라와 탐지가 실패한다. 그래서 죽지
    않고 기다린다 — 원인이 레이스였으니 죽이면 같은 창에서 영영 못 뜬다.
    """
    if BIND_ADDR:
        return BIND_ADDR, "MAV_BIND 지정"

    addr = find_tailscale_addr(fixed)
    if addr:
        return addr, "Tailscale 자동탐지"

    log("mav_bridge: Tailscale 주소가 아직 없다 (부팅 직후인가?). 기다린다.")
    log("mav_bridge: 0.0.0.0 으로는 안 연다 — ELRS 백팩 포트까지 먹는다.")
    log("mav_bridge: 바로 열려면 MAV_BIND=<tailscale 주소> 를 줘라.")

    waited = 0.0
    while True:
        time.sleep(TAILSCALE_WAIT_INTERVAL)
        waited += TAILSCALE_WAIT_INTERVAL
        addr = find_tailscale_addr(fixed)
        if addr:
            log("mav_bridge: Tailscale 주소를 찾았다 (%.0f초 기다림)" % waited)
            return addr, "Tailscale 자동탐지"
        if waited % 60 < TAILSCALE_WAIT_INTERVAL:
            log("mav_bridge: 아직 Tailscale 주소가 없다 (%.0f초)" % waited)


# 🔴 열고 나서 첫 FC 하트비트가 이 기체인지 보기 전에는 **양방향 다 막는다.**
#    지정한 포트여도 같다 — 같은 6C 를 쓰는 다른 기체일 수 있다. 아니면 포트를
#    닫고 이만큼 쉬었다가 다시 본다 (그 사이 포트를 쥐지 않는다).
WRONG_FC_HOLDOFF = 30.0

# MAVLink HEARTBEAT (msgid 0) 의 CRC_EXTRA.
_HB_CRC_EXTRA = 50


def _x25(data, crc=0xFFFF):
    for b in data:
        t = (b ^ crc) & 0xFF
        t = (t ^ (t << 4)) & 0xFF
        crc = ((crc >> 8) ^ (t << 8) ^ (t << 3) ^ (t >> 4)) & 0xFFFF
    return crc


class _Hb:
    def __init__(self, typ, autopilot):
        self.type, self.autopilot = typ, autopilot


def find_heartbeat(buf):
    """버퍼에서 FC 하트비트 하나를 찾는다 → (_Hb, 소비한 바이트) 또는 (None, 버릴 수 있는 바이트).

    CRC 까지 맞는 프레임만 믿는다. 다른 메시지 안의 0xFD/0xFE 를 헤더로
    오인해 "다른 FC" 로 판정하면 안 된다. GCS·주변기기 하트비트는 건너뛴다.
    """
    i, n = 0, len(buf)
    while i < n:
        stx = buf[i]
        if stx == 0xFE:                      # v1: len seq sys comp msgid
            hl = 6
            if i + hl > n:
                break
            plen, msgid = buf[i + 1], buf[i + 5]
        elif stx == 0xFD:                    # v2: len incf cmpf seq sys comp msgid(3)
            hl = 10
            if i + hl > n:
                break
            plen = buf[i + 1]
            msgid = buf[i + 7] | (buf[i + 8] << 8) | (buf[i + 9] << 16)
        else:
            i += 1
            continue
        end = i + hl + plen + 2
        if end > n:
            break
        if msgid == 0 and plen <= 9:
            crc = _x25(bytes(buf[i + 1:i + hl + plen]) + bytes([_HB_CRC_EXTRA]))
            if crc == (buf[end - 2] | (buf[end - 1] << 8)):
                p = bytes(buf[i + hl:i + hl + plen]) + bytes(9 - plen)   # v2 뒤 0 잘림
                hb = _Hb(p[4], p[5])
                if fcport.is_vehicle(hb):
                    return hb, end
                i = end
                continue
        i += 1
    return None, i


def open_serial(path=None, baud=None):
    """시리얼을 연다. 실패하면 None — 호출자가 재시도한다.

    exclusive=True 로 연다. QGC 의 autoConnectPixhawk 가 켜져 있으면 QGC 가
    같은 /dev/ttyACM* 를 먼저 잡아 FC 를 낚아채고, 브리지는 읽기가 빈 채로
    도는 좀비가 된다 — 다른 PC 에서는 기체가 그냥 사라진 것처럼 보인다.
    """
    try:
        path = path or SERIAL_PORT
        port = fcport.find_port() if path == fcport.BY_ID else path
        if port is None:
            return None, fcport.NO_PORT
        ser = serial.Serial(port, baud or BAUD, timeout=0, write_timeout=WRITE_TIMEOUT_S, exclusive=True)
    except (serial.SerialException, OSError) as e:
        return None, e
    return ser, None


def probe(path, baud, secs=2.0):
    """path 를 잠깐 열어 이 기체 FC 하트비트가 오는지 본다. 쓰지는 않는다."""
    ser, _ = open_serial(path, baud)
    if ser is None:
        return False
    buf = bytearray()
    end = time.monotonic() + secs
    try:
        while time.monotonic() < end:
            r, _, _ = select.select([ser], [], [], 0.2)
            if r:
                buf += ser.read(READ_CHUNK)
            hb, used = find_heartbeat(buf)
            del buf[:used]
            if hb is not None:
                return not fcport.check_heartbeat(hb)
    except (serial.SerialException, OSError):
        return False
    finally:
        try:
            ser.close()
        except Exception:
            pass
    return False


# ── LTE 상행 나이 검사 (2026-11-18) ───────────────────────────────────────
# rim3 링크 서비스(shadex-link)는 LTE 로 보내는 datagram 앞에 STAMP_MAGIC + 보낸 시각(float64, 초)을 붙인다.
# Tailscale 이 도쿄 중계(DERP, TCP)를 타면 LTE 가 멈춘 동안 패킷이 버려지지 않고 쌓였다가 한꺼번에 온다 —
# 그대로 FC 에 쓰면 지나간 모드 변경·RTL 이 늦게 들어가고, 몰려 온 하트비트가 끊김을 가린다.
# 시계 차이는 받은 패킷으로 맞춘다: (받은 시각 − 보낸 시각) 의 최근 STAMP_WINDOW 초 최솟값을 기준으로 삼아
# 그보다 STAMP_MAX_AGE 넘게 늦은 것을 버린다 — 두 PC 시계가 몇 초 어긋나도 된다.
# 표시 없는 datagram(로컬·점검 도구)은 예전대로 그대로 쓴다.
STAMP_MAGIC = b"SXT1"
STAMP_LEN = len(STAMP_MAGIC) + 8
STAMP_MAX_AGE = float(os.environ.get("MAV_STAMP_MAX_MS", "1000")) / 1000.0
STAMP_WINDOW = 30.0
STAMP_RESYNC = 10.0


class StaleGate:
    """보낸 시각이 붙은 datagram 이 기준보다 얼마나 늦었나 보고 늦은 것을 가른다.

    늦은 패킷은 기준에 넣지 않는다 — 오래 멈췄다 몰려 와도 몰린 패킷이 새 기준이 되지 않는다.
    늦은 것만 STAMP_RESYNC 초 넘게 이어지면 시계가 뛴 것으로 보고 기준을 새로 잡는다.
    """

    def __init__(self, max_age=STAMP_MAX_AGE, window=STAMP_WINDOW, resync=STAMP_RESYNC):
        self.max_age = max_age
        self.window = window
        self.resync = resync
        self.q = []               # (받은 시각, 지연) — 지연이 오름차순인 최솟값 큐. q[0] 이 기준
        self.stale_since = None
        self.dropped = 0
        self.resyncs = 0

    def check(self, data, now):
        """(FC 에 쓸 바이트, 늦었나). 표시가 없으면 그대로 통과."""
        if not data.startswith(STAMP_MAGIC) or len(data) < STAMP_LEN:
            return data, False
        off = now - struct.unpack_from("<d", data, len(STAMP_MAGIC))[0]
        data = data[STAMP_LEN:]
        q = self.q
        while len(q) > 1 and q[0][0] < now - self.window:
            q.pop(0)              # 하나는 남긴다 — 오래 조용했어도 멈추기 전 기준으로 판정
        if q and off - q[0][1] > self.max_age:
            if self.stale_since is None:
                self.stale_since = now
            if now - self.stale_since < self.resync:
                self.dropped += 1
                return data, True
            q.clear()             # 늦은 것만 계속 — 시계가 뛰었다. 기준을 새로 잡는다
            self.resyncs += 1
        self.stale_since = None
        while q and q[-1][1] >= off:
            q.pop()
        q.append((now, off))
        return data, False


class UartLoss:
    """UART 수신 손실 카운터(커널 icount)를 1초마다 보고 늘었으면 한 줄 남긴다 (2026-11-18).

    Pi5 GPS2 UART(921600, 흐름 제어 없음)에서 overrun 이 쌓였다 — 언제 느는지(평소·몰릴 때·다시 열 때)
    가르려고 적는다. /proc/tty/driver 는 root 만 읽으니 열린 포트에 TIOCGICOUNT 를 묻는다.
    USB(ACM) 처럼 지원하지 않는 포트는 조용히 건너뛴다.
    """
    TIOCGICOUNT = 0x545D
    FIELDS = ("cts", "dsr", "rng", "dcd", "rx", "tx", "frame", "overrun", "parity", "brk", "buf_overrun")

    def __init__(self):
        self.fd = None
        self.prev = None

    def read(self, fd):
        import fcntl
        buf = fcntl.ioctl(fd, self.TIOCGICOUNT, bytes(80))
        return dict(zip(self.FIELDS, struct.unpack_from("<11i", buf)))

    def poll(self, ser, name):
        try:
            fd = ser.fileno()
            cur = self.read(fd)
        except Exception:
            self.fd = self.prev = None
            return None
        if fd != self.fd or self.prev is None:
            self.fd, self.prev = fd, cur     # 새로 연 포트 — 기준만 잡는다
            return None
        d = {k: cur[k] - self.prev[k] for k in ("rx", "frame", "overrun", "parity", "buf_overrun")}
        self.prev = cur
        if d["frame"] or d["overrun"] or d["parity"] or d["buf_overrun"]:
            line = ("mav_bridge: UART 손실 %s overrun +%d frame +%d parity +%d buf +%d (지난 1초 수신 %d B, 누적 overrun %d)"
                    % (name, d["overrun"], d["frame"], d["parity"], d["buf_overrun"], d["rx"], cur["overrun"]))
            log(line)
            return line
        return None


def main():
    fixed = [parse_target(a) for a in sys.argv[1:]]

    bind_addr, why = pick_bind_addr(fixed)

    # 🔴 자기 자신(바인딩한 주소:포트)은 중계 대상에서 뺀다 (2026-10-12). 주소 탐지(위)는 이 목록의 호스트로
    #    "내 Tailscale 주소" 를 찾으니 탐지가 끝난 뒤에 뺀다. 빼지 않으면 FC 출력이 UDP 로 자기 소켓에 돌아와
    #    다시 FC 로 쓰인다 — FC 가 자기 텔레메트리(약 25 kB/s)를 되받아 `ODOMETRY: estimator_type 8 unsupported`
    #    를 초당 5번 냈다. 이 PC 의 QGC 는 이 포트를 못 쥐니(브리지가 쥔다) 그 대상은 어차피 쓸모없다.
    own = {(bind_addr, UDP_PORT)}
    if bind_addr == "0.0.0.0":
        own.add(("127.0.0.1", UDP_PORT))
    loops = [t for t in fixed if t in own]
    if loops:
        fixed = [t for t in fixed if t not in own]
        log("mav_bridge: 자기 자신은 중계 대상에서 뺐다 (되돌아오는 고리 방지): "
            + ", ".join("%s:%d" % t for t in loops))

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # SO_REUSEADDR 을 켜지 않는다. 켜면 두 번째 브리지나 QGC 가 같은 포트에
    # 조용히 붙어, 커널이 패킷을 둘 중 하나에만 주면서 원격 GCS 명령이
    # 사라진다. 여기서 시끄럽게 죽는 편이 낫다.
    try:
        sock.bind((bind_addr, UDP_PORT))
    except OSError as e:
        log("mav_bridge: %s:%d 를 열 수 없다 (%s)" % (bind_addr, UDP_PORT, e))
        log("mav_bridge: 이미 브리지나 QGC 가 이 포트를 쓰고 있다. 확인:")
        log("mav_bridge:   ss -ulnp | grep %d" % UDP_PORT)
        sys.exit(1)
    sock.setblocking(False)

    # 받은 UDP 를 FC 로 흘려보낼 IP. 여기 없는 곳에서 온 것은 버린다.
    allowed = set(ALLOW_EXTRA)
    allowed.update(host for host, _ in fixed)
    allowed.update(("127.0.0.1", bind_addr))
    allowed.discard("0.0.0.0")

    # 🔴 **웹·트래커 포트는 상행을 절대 안 준다** (2026-09-17).
    #    허용 목록은 IP 기준이라, 트래커가 같은 호스트에서 돌면 (127.0.0.1,
    #    rim3) 그 IP 가 이미 허용에 들어 있다. 그러면 웹 쪽에서 실수로든
    #    고의로든 보낸 바이트가 FC 에 그대로 꽂힌다 — 조종 중에 그런 일이
    #    생기면 안 된다.
    #
    #    그래서 **포트로 막는다.** 14551 은 읽기 전용 트래커 자리다
    #    (pc_bridge.sh 의 TARGETS 주석 참조). 조종은 14550 으로만 한다.
    READONLY_PORTS = {14551}

    log("mav_bridge: serial=%s udp=%s:%d (%s)"
        % (", ".join("%s@%d" % c for c in CANDIDATES), bind_addr, UDP_PORT, why))
    if fixed:
        log("mav_bridge: fixed targets: " + ", ".join("%s:%d" % t for t in fixed))
    else:
        log("mav_bridge: no fixed targets - waiting for a GCS to speak first")

    if ALLOW_ANY:
        log("mav_bridge: ⚠️  MAV_ALLOW_ANY=1 - 송신자 검사를 하지 않는다")
    else:
        log("mav_bridge: 허용 송신자: " + ", ".join(sorted(allowed)))

    if bind_addr == "0.0.0.0":
        log("mav_bridge: ⚠️  모든 인터페이스에 열렸다. 이 호스트에 공인 IP 가 있으면")
        log("mav_bridge: ⚠️  인터넷에서 FC 로 MAVLink 를 주입할 수 있다.")
        log("mav_bridge: ⚠️  ELRS 백팩 AP(10.0.0.x) 포트까지 먹어 라이브 트래커의")
        log("mav_bridge: ⚠️  백팩 경로가 막힌다 — 2026-09-18 에 실제로 그랬다.")
        log("mav_bridge: ⚠️  MAV_BIND=<tailscale 주소> 로 좁혀라.")

    # 이미 거절을 알린 송신자. 로그가 넘치지 않게 IP 당 한 번만 찍는다.
    refused = set()

    # 시리얼이 끊긴 동안 명령을 버렸다고 이미 알렸는지.
    dropped_while_down = False
    gate = StaleGate()
    write_stall_since = None      # FC 쓰기 제한시간이 처음 걸린 때 — 성공하면 None
    write_dropped = 0
    stale_logged = 0.0

    # 최근에 패킷을 보내온 GCS. {(ip, port): 마지막 수신 시각}
    peers = {}
    # FTP 를 보낸 peer {(ip, port): 마지막 FTP 시각} — FC 의 FTP 응답은 이들에게만 간다
    ftp_peers = {}
    # 묶어 보낼 때도 프레임 단위로 갈라야 데이터그램이 프레임 중간에서 끊기지 않는다 (거를 것이 없어도).
    # FTP 응답을 골라내야 하므로 늘 프레임으로 가른다.
    pfilter = PeerFilter(PEER_DROP_ARMED)
    pend = []               # peer 로 보낼 조각 — PEER_BATCH_S 동안 모아 데이터그램으로 (pack)
    pend_len = 0
    pend_since = 0.0

    def flush_peers(now):
        nonlocal pend_since, pend_len
        for chunk in pack(pend):
            for addr in peers:
                if now - peers[addr] > PEER_TIMEOUT or addr in fixed:
                    continue          # 고정 대상은 따로 원본을 받는다
                try:
                    sock.sendto(chunk, addr)
                except OSError:
                    pass
        pend.clear()
        pend_len = 0
        pend_since = 0.0

    if PEER_DROP_ARMED:
        log("mav_bridge: 시동 중 peer 로 안 보내는 메시지: " + ",".join(map(str, sorted(PEER_DROP_ARMED))))

    ser = None
    last_open_try = 0.0
    warned_open = False

    # 이 기체 FC 인지 하트비트로 확인했나. 확인 전에는 아무것도 안 흘린다.
    verified = False
    hb_buf = bytearray()
    hold_until = 0.0          # 다른 FC 였으면 이때까지 포트를 안 연다
    warned_wrong = False
    last_data = time.monotonic()   # FC 에서 마지막으로 바이트를 받은 때
    cand = 0                        # 지금 쓰는 CANDIDATES 번호 (0 = 메인)
    last_probe = time.monotonic()
    uart_loss = UartLoss()
    last_icount = 0.0

    while True:
        now = time.monotonic()
        if ser is not None and now - last_icount >= 1.0:
            last_icount = now
            uart_loss.poll(ser, CANDIDATES[cand][0])

        # 🔴 장치는 보이는데 FC 데이터가 STALL_EXIT_S 넘게 없으면 먹통이다 — 스스로 죽는다.
        #    서비스는 Restart=always 라 3초 뒤 다시 뜨고, 프로세스만 살아 있는 채로
        #    웹이 조용히 비는 일(2026-10-10)을 막는다. 장치가 없거나 다른 FC 를 피해
        #    포트를 닫아 둔 동안은 세지 않는다.
        if now < hold_until:
            last_data = now
        elif len(CANDIDATES) > 1:
            # 🔴 후보가 여럿이면 죽지 않고 다음 후보로 넘어간다 — 메인(UART)이 끊겨도 USB 로 이어진다.
            if ser is not None and now - last_data > SWITCH_S:
                log("mav_bridge: %s 에서 %.0f초째 FC 데이터가 없다 - 다음 후보로" % (CANDIDATES[cand][0], SWITCH_S))
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                cand = (cand + 1) % len(CANDIDATES)
                last_open_try = 0.0
                last_data = now
            elif ser is not None and cand and verified and now - last_probe > FAILBACK_S:
                last_probe = now
                if probe(*CANDIDATES[0]):
                    log("mav_bridge: 메인 %s 에 FC 가 돌아왔다 - 되돌아간다" % CANDIDATES[0][0])
                    try:
                        ser.close()
                    except Exception:
                        pass
                    ser = None
                    cand = 0
                    last_open_try = 0.0
                    last_data = now
        elif now - last_data > STALL_EXIT_S:
            if fcport.find_port():
                log("mav_bridge: 🔴 FC 장치는 있는데 %d초째 데이터가 없다 - 종료한다 (systemd 가 다시 띄운다)"
                    % STALL_EXIT_S)
                sys.exit(1)
            last_data = now

        # 시리얼이 없으면 주기적으로 다시 연다. FC 전원이 나중에 들어와도,
        # USB-시리얼이 뽑혔다 꽂혀도 여기서 회복한다.
        if ser is None:
            if now - last_open_try < REOPEN_INTERVAL or now < hold_until:
                time.sleep(0.1)
                continue
            last_open_try = now
            path, baud = CANDIDATES[cand]
            ser, err = open_serial(path, baud)
            if ser is None:
                if not warned_open:
                    log("mav_bridge: cannot open %s (%s) - retrying" % (path, err))
                    warned_open = True
                cand = (cand + 1) % len(CANDIDATES)
                continue
            log("mav_bridge: serial opened: %s @ %d" % (path, baud))
            if pfilter:
                pfilter.buf.clear()          # 옛 포트의 잘린 프레임을 새 흐름에 붙이지 않는다
            last_data = now
            last_probe = now
            # 시리얼이 없는 동안 소켓 버퍼에 쌓인 것을 버리고 시작한다.
            # 안 버리면 복구 직후 옛 명령이 FC 로 들어간다.
            flushed = 0
            while True:
                try:
                    sock.recvfrom(READ_CHUNK)
                    flushed += 1
                except (BlockingIOError, OSError):
                    break
            if flushed:
                log("mav_bridge: 밀려 있던 GCS 패킷 %d 개 버림" % flushed)
            dropped_while_down = False
            warned_open = False
            verified = False
            hb_buf.clear()

        if pend and now - pend_since >= PEER_BATCH_S:
            flush_peers(now)
        try:
            rlist, _, _ = select.select([ser, sock], [], [], PEER_BATCH_S if pend else 0.2)
        except (OSError, ValueError):
            # 시리얼 fd 가 무효해진 경우 (장치 사라짐).
            rlist = []
            try:
                ser.close()
            except Exception:
                pass
            ser = None
            log("mav_bridge: serial went away - will reopen")
            continue

        now = time.monotonic()

        # 시리얼 → UDP (고정 대상 + 살아있는 peer)
        if ser in rlist:
            try:
                data = ser.read(READ_CHUNK)
            except (serial.SerialException, OSError) as e:
                log("mav_bridge: serial read failed (%s) - will reopen" % e)
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                continue
            if data:
                last_data = now

            if data and not verified:
                # 🔴 첫 FC 하트비트를 보기 전에는 중계하지 않는다.
                hb_buf += data
                hb, used = find_heartbeat(hb_buf)
                del hb_buf[:used]
                del hb_buf[:-1024]           # 헤더만 걸린 쓰레기가 쌓이지 않게
                if hb is not None:
                    err = fcport.check_heartbeat(hb)
                    if err:
                        if not warned_wrong:
                            log("mav_bridge: 🔴 %s: %s - 중계 안 함, 포트를 닫는다 (%.0f초마다 다시 본다)"
                                % (CANDIDATES[cand][0], err, WRONG_FC_HOLDOFF))
                            warned_wrong = True
                        try:
                            ser.close()
                        except Exception:
                            pass
                        ser = None
                        hold_until = now + WRONG_FC_HOLDOFF
                        continue
                    verified = True
                    warned_wrong = False
                    log("mav_bridge: FC 확인 (autopilot=%d type=%d) - 중계 시작"
                        % (hb.autopilot, hb.type))
                    # 확인 전에 쌓인 GCS 명령은 버린다 (열 때와 같은 이유).
                    while True:
                        try:
                            sock.recvfrom(READ_CHUNK)
                        except (BlockingIOError, OSError):
                            break
                continue

            if data:
                segs = pfilter.segments(data)
                if pfilter.ftp:
                    for chunk in pack(pfilter.ftp):
                        for addr, t in ftp_peers.items():
                            if now - t <= PEER_TIMEOUT and addr not in fixed:
                                try:
                                    sock.sendto(chunk, addr)
                                except OSError:
                                    pass
                    pfilter.ftp.clear()
                pend += segs
                pend_len += sum(map(len, segs))
                if not PEER_BATCH_S or pend_len >= PEER_BATCH_MAX:
                    flush_peers(now)
                elif not pend_since:
                    pend_since = now
                for addr in fixed:
                    try:
                        sock.sendto(data, addr)
                    except OSError:
                        pass

        # UDP → 시리얼 (양방향: 명령·파라미터 읽기/쓰기)
        if sock in rlist:
            while True:
                try:
                    data, addr = sock.recvfrom(READ_CHUNK)
                except BlockingIOError:
                    break
                except OSError:
                    break
                if not data:
                    break
                if not ALLOW_ANY and addr[0] not in allowed:
                    if addr[0] not in refused:
                        refused.add(addr[0])
                        log("mav_bridge: 거절 %s - 허용 목록에 없다 (FC 로 안 보냄)" % (addr[0],))
                    continue
                # 🔴 트래커 포트에서 온 것은 IP 가 허용이어도 FC 로 안 보낸다.
                #    ALLOW_ANY 여도 이 검사는 건너뛰지 않는다 — 단방향이
                #    설정으로 풀려서는 안 되는 성질의 것이다.
                if addr[1] in READONLY_PORTS:
                    if addr not in refused:
                        refused.add(addr)
                        log("mav_bridge: 거절 %s:%d - 읽기 전용 포트다 (웹·트래커는 상행 없음)"
                            % (addr[0], addr[1]))
                    continue
                data, stale = gate.check(data, time.time())
                if stale:
                    # 🔴 늦게 몰려 온 상행 — FC 로 안 쓴다 (하트비트도). 5초에 한 줄만 남긴다
                    if now - stale_logged >= 5.0:
                        stale_logged = now
                        log("mav_bridge: 늦은 상행 버림 %s (%.0f ms 넘게 늦음, 누적 %d)"
                            % (addr[0], gate.max_age * 1000, gate.dropped))
                    continue
                if addr not in peers:
                    log("GCS connected: %s" % (addr,))
                peers[addr] = now
                if FTP_MSG in msgids(data):
                    ftp_peers[addr] = now
                if ser is None or not verified:
                    # 시리얼이 끊긴 동안 들어온 명령은 버린다. 소켓 버퍼에
                    # 쌓아 두면 복구 순간 밀린 명령이 한꺼번에 FC 로 쏟아진다
                    # — 조종자가 이미 지나갔다고 생각한 모드 변경까지 포함해서.
                    # 🔴 이 기체 FC 인지 확인하기 전에도 버린다.
                    if not dropped_while_down:
                        log("mav_bridge: 시리얼이 없거나 FC 확인 전 - 그동안 들어온 GCS 명령은 버린다")
                        dropped_while_down = True
                    continue
                if True:
                    try:
                        ser.write(data)
                        write_stall_since = None
                    except serial.SerialTimeoutException:
                        write_dropped += 1
                        if write_stall_since is None:
                            write_stall_since = now
                            log("mav_bridge: FC 쓰기 %.1f초 제한 넘음 - 그 명령은 버린다 (누적 %d)"
                                % (WRITE_TIMEOUT_S, write_dropped))
                        if now - write_stall_since < WRITE_STALL_S:
                            continue
                        log("mav_bridge: FC 쓰기가 %.0f초째 막힌다 - 포트를 다시 연다" % WRITE_STALL_S)
                        write_stall_since = None
                        try:
                            ser.close()
                        except Exception:
                            pass
                        ser = None
                        break
                    except (serial.SerialException, OSError) as e:
                        log("mav_bridge: serial write failed (%s) - will reopen" % e)
                        try:
                            ser.close()
                        except Exception:
                            pass
                        ser = None
                        break

        # 오래된 peer 정리
        stale = [a for a, t in peers.items() if now - t > PEER_TIMEOUT]
        for a in stale:
            del peers[a]
            ftp_peers.pop(a, None)
            log("GCS timed out: %s" % (a,))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
