#!/usr/bin/env python3
"""MAVLink 실시간 상태 수집기 — 라이브 트래킹 페이지의 데이터원.

UDP 로 들어오는 MAVLink 를 디코딩해 "지금 상태" 하나를 들고 있다가, 로컬
HTTP 로 내준다. 로그(.ulg) 재생이 아니라 **현재 프레임**이다.

    ./mav_live.py                       # 14550 에서 듣는다 (백팩·브리지 공용)
    ./mav_live.py --port 14550 --http 4400

🔴 읽기 전용이다. 소켓에 **아무것도 쓰지 않는다.**
   pymavlink 의 mavutil.mavlink_connection() 을 쓰지 않는 이유가 이것이다 —
   그 래퍼는 heartbeat 를 자동으로 되쏘고 param/mission 요청을 보낼 길을 열어
   둔다. 여기서는 socket.recvfrom() 만 하고 sendto() 는 코드에 없다. 브라우저가
   무엇을 하든 FC 로 나가는 바이트는 0 이다 (README "No uplink: how it is guaranteed").

받는 경로는 셋이다. **셋을 동시에 듣는다** — 갈아타는 데 재시작이 필요 없다:
  - USB   shade-bridge  FC USB → UDP 중계 (127.0.0.1:14551)
  - LTE   기체 Pi5 브리지 → Tailscale → shadex-link 가 127.0.0.1:14553 으로 넘긴다
  - ELRS  백팩 → shadex-link 가 127.0.0.1:14552 로 넘긴다 (TELEM1 경유)

여럿이 살아 있으면 **USB → LTE → ELRS** 순으로 하나를 쓴다 (`LINK_PRIORITY`,
USB 우선 2026-10-16, LTE 는 2026-11-06). 근거는 아래 `LINK_PRIORITY` 주석. 우선
경로가 조용해지면 `LINK_FALLBACK_AFTER` 초 뒤 아래 경로가 이어받는다.

    ./mav_live.py --listen 14550 --listen 10.0.0.100:14550

⚠️ 브리지가 이미 14550 을 쓰고 있으면 여기서 시끄럽게 죽는다. SO_REUSEADDR 을
   켜서 조용히 나눠 갖게 하면 커널이 패킷을 둘 중 하나에만 주므로, QGC 와
   이 페이지가 서로 프레임을 훔쳐 간다. 그때는 --port 로 비켜라
   (브리지의 고정 대상에 127.0.0.1:14551 을 추가하는 방식).
"""

import argparse
import errno
import json
import math
import os
import re
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
# playback.py 는 이 폴더에 있다. systemd 는 임의의 cwd 로 띄우므로 경로를 박는다.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools', 'fc'))
import fcport                                              # noqa: E402

try:
    from pymavlink import mavutil
    from pymavlink.dialects.v20 import common as mavlink2
except ImportError:
    sys.exit("pymavlink 이 없다. .venv/bin/python 으로 돌려라 "
             "(PARSING.md).")

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(HERE, 'public')

# 궤적 보관 상한. 5Hz 로 들어와도 40분치다. 넘으면 앞을 버린다 —
# 브라우저가 늦게 붙어도 지금까지의 항적을 다 받아야 지도가 맞다.
TRACK_MAX = 12000

# 이 시간 동안 프레임이 없으면 링크가 끊긴 것으로 본다. ELRS 백팩은
# 대역폭이 좁아 하트비트 간격이 벌어지므로 넉넉히 잡는다.
LINK_TIMEOUT = 3.0

# 🔴 낡은 실측값 — 이 파일에 있던 「백팩 285 B/s·자세 1.6Hz」 를 지웠다
#    (2026-09-11). 그 값은 **2026-09-06 측정**이고, 당시 FC 는 고장 상태였다:
#    `MAV_0_FORWARD=1` 이라 USB 브리지 트래픽 2736 B/s 가 TELEM1 으로 밀려나가
#    PX4 가 `rate_multiplier` 를 **하한 0.050** 까지 조이고 있었다 (`txbuf` 0).
#    1.6Hz 는 링크의 성능이 아니라 **그 감산의 결과**다.
#
#    2026-09-09 에 원인을 잡았다 (`MAV_0_FORWARD=0`, `extras.txt` 재배분,
#    `MAV_0_RATE` 990→1400). 이후 `rate_multiplier` **1.000** · `txbuf` **100**
#    — 지금은 깎이지 않는다. 설정한 Hz 가 그대로 나간다.
#
#    ⚠️ 그러므로 「설정 Hz 의 1/3만 도착한다」 는 식으로 저 숫자에서 비율을
#       끌어내지 마라. 고장 시절 값으로 현재 성능을 추정하는 것이다 —
#       2026-09-11 에 실제로 그 오류를 한 번 저질렀다.
#       현재 링크 제원은 root README "ELRS" 와 FC_CHANGELOG 9/9 항목이 정본이다.
#
# 여러 경로가 동시에 들어올 때 무엇을 화면에 쓸지 — 앞이 강하다.
#
# 🔴 **USB 가 우선이다** — USB 우선 (2026-10-16 사용자 결정 — 둘 다 살아 있으면
#    USB). SHADEX 링크 서비스의 명령 경로 선택(auto = USB 우선)과 맞춘 것이다 —
#    화면이 보여 주는 경로와 명령이 나가는 경로가 같아야 한다.
#
#    2026-09-11 ~ 10-16 에는 ELRS 우선이었다 (지상에서도 날 때와 같은 링크를
#    보려고). ELRS 를 지상에서 보고 싶으면 `/api/link?pin=ELRS` 로 고정한다.
#    USB 는 지상에서만 붙어 있으므로, 비행에 나가 케이블이 빠지면 LTE → ELRS 순으로
#    이어받는다.
#
#    백팩 대역폭 실측 (2026-09-11, FC_CHANGELOG): 설정 Hz 의 **94%** 도착,
#    `BAD_DATA` 0, 자세 9.4Hz.
LINK_PRIORITY = ('USB', 'LTE', 'ELRS')
# 🔴 LTE(기체 Pi5 → Tailscale)는 USB 다음이다 (2026-11-06 사용자 결정). 비행 중엔 ELRS·LTE 가
#    둘 다 들어오는데 LTE 가 촘촘하므로 LTE 를 보여 주고, 끊기면 ELRS 가 이어받는다.

# 우선 경로가 이만큼 조용하면 아래 경로로 넘긴다. LINK_TIMEOUT 보다 짧게 잡는다
# — 링크가 죽었다고 화면에 뜨기 **전에** 살아 있는 쪽으로 갈아타야, 갈아타는
# 동안 계기가 빈다는 인상이 안 생긴다.
LINK_FALLBACK_AFTER = 2.0
# 고정한 경로가 이만큼 조용하면 다음 경로로 — SHADEX 링크 서비스 FALLBACK_SEC 와 같게 (명령도 그때 넘어간다)
LINK_PIN_FALLBACK = 5.0

# 항적에 점을 찍는 최소 간격(m). GPS 노이즈로 제자리에서 점이 쌓이는 것을 막는다.
TRACK_MIN_MOVE = 0.4

# PX4 custom_mode 해석 — ArduPilot 과 다르다. pymavlink 의 mode_mapping 은
# APM 용이라 PX4 에 쓰면 엉뚱한 이름이 나온다. PX4 는 상위 바이트에
# main_mode, 그 위 바이트에 sub_mode 를 넣는다 (px4_custom_mode.h).
PX4_MAIN = {
    1: 'MANUAL', 2: 'ALTCTL', 3: 'POSCTL', 4: 'AUTO', 5: 'ACRO',
    6: 'OFFBOARD', 7: 'STABILIZED', 8: 'RATTITUDE', 9: 'SIMPLE', 10: 'TERMINATION',
}
PX4_SUB = {
    1: 'READY', 2: 'TAKEOFF', 3: 'LOITER', 4: 'MISSION',
    5: 'RTL', 6: 'LAND', 7: 'RTGS', 8: 'FOLLOW', 9: 'PRECLAND', 10: 'VTOL_TAKEOFF',
}


def decode_px4_mode(custom_mode, base_mode):
    """custom_mode → 사람이 읽는 모드 이름."""
    if not custom_mode:
        # 커스텀 모드가 안 켜져 있으면 base_mode 밖에 볼 것이 없다.
        if base_mode & mavlink2.MAV_MODE_FLAG_MANUAL_INPUT_ENABLED:
            return 'MANUAL'
        return '?'
    main = (custom_mode >> 16) & 0xFF
    sub = (custom_mode >> 24) & 0xFF
    name = PX4_MAIN.get(main, 'MODE%d' % main)
    if main == 4:                                    # AUTO 일 때만 sub 가 의미 있다
        return 'AUTO.' + PX4_SUB.get(sub, str(sub))
    return name


# VTOL 상태. FW·천이 중이면 화면에 띄운다.
VTOL_STATE = {
    0: '', 1: 'TRANSITION→FW', 2: 'TRANSITION→MC', 3: 'MC', 4: 'FW',
}

# EKF(추정기) 상태 플래그 중 "이것이 죽으면 곤란한" 것만 고른다.
#
# ⚠️ PX4 는 ESTIMATOR_STATUS 를 보낸다. ArduPilot 의 EKF_STATUS_REPORT 가 아니다
#    (근거: PX4-Autopilot/src/modules/mavlink/streams/ESTIMATOR_STATUS.hpp).
#    이름이 비슷해 헷갈리기 쉬운데 pymavlink common 에는 EKF_* 상수 자체가 없다.
EKF_FLAGS = [
    ('attitude', mavlink2.ESTIMATOR_ATTITUDE),
    ('vel_horiz', mavlink2.ESTIMATOR_VELOCITY_HORIZ),
    ('pos_horiz', mavlink2.ESTIMATOR_POS_HORIZ_REL),
    ('pos_abs', mavlink2.ESTIMATOR_POS_HORIZ_ABS),
    ('alt', mavlink2.ESTIMATOR_POS_VERT_ABS),
]

# MAV_SEVERITY 0-7. STATUSTEXT 를 화면에 띄울 때 색을 정한다.
SEVERITY = ['EMERG', 'ALERT', 'CRIT', 'ERROR', 'WARN', 'NOTICE', 'INFO', 'DEBUG']

MAX_MESSAGES = 200

# 쪼개진 STATUSTEXT 의 나머지 조각을 이만큼 기다린다. 넘으면 있는 것만 잇는다.
CHUNK_TIMEOUT = 2.0

# 실시간 기록물이 쌓이는 곳. `.ulg` 와 섞이지 않게 하위 폴더를 쓴다 —
# qgclog 의 `_repair()` 가 형제 로그를 기증자로 찾으므로 `logs/` 평면에
# tlog 를 끼워 넣으면 안 된다 (PARSING.md).
LIVE_DIR = os.environ.get(
    'LIVE_TLOG_DIR', os.path.join(HERE, '..', '..', 'logs', 'live'))

# disarm 뒤 이만큼 더 받아 적고 닫는다. 착륙 직후의 경고·마지막 자세가
# 잘리지 않게 한다 — 9/5 세션에서 Kill 이후 5초 안에 진단이 나왔다.
REC_TAIL_S = 10.0

# ── 야외 판정 ──────────────────────────────────────────────────────────
# 🔴 GPS 로 가른다 — 3D fix 이고 위성 6기 이상. 실내에서는 fix 가 2 이하로
#    머물거나 위성이 서너 개에서 멎으므로 자연히 걸러진다. `qgclog.py` 가
#    지난 로그를 실내로 판정하는 기준과 같은 성질이다.
REC_MIN_FIX = 3
REC_MIN_SATS = 6

# ── 남길 것을 고르는 기준 (2026-09-06) ────────────────────────────────
# 🔴 **일단 다 적고, 닫을 때 판정해서 지운다.** 예전에는 야외 판정을
#    통과해야 파일을 열었는데, 그러면 fix 가 늦게 잡힌 비행의 **앞부분이
#    통째로 없다** — 이륙 순간이 가장 보고 싶은 구간인데 그게 빠졌다.
#    지금은 arm 하면 무조건 적기 시작하고, 닫을 때 아래 둘을 본다:
#
#      1. 비행 중 한 번이라도 야외(fix≥3, 위성≥6)였나
#      2. 파일이 REC_MIN_KEEP_BYTES 이상인가
#
#    둘 다 맞아야 남는다. 하나라도 아니면 지운다 — 실내 벤치 arm 과
#    즉시 disarm 이 목록을 덮는 것을 막는 것이 원래 목적이고, 그 목적은
#    파일을 **안 여는 것**이 아니라 **안 남기는 것**으로 달성된다.
#    🔴 문턱은 **링크마다 다르다** (2026-09-09 실측으로 물렸다).
#    1MB 하나를 두 경로에 똑같이 걸었더니, 그 값이 "비행의 가치" 가 아니라
#    "링크 대역폭" 을 재고 있었다. 그날 야외 실비행 9편이 전부 버려졌다:
#
#      지상시험  22초  USB   1.17MB  → 남음
#      실비행   388초  ELRS  0.50MB  → 버려짐   ← 6.5분을 날고도
#
#    ELRS 백팩은 USB 의 1/5 도 안 되는 속도로 흐른다(실측 아래). 그래서
#    백팩으로 나간 비행은 **아무리 길어도 1MB 를 못 넘긴다** — 구조적으로
#    절대 안 남는 경로였다.
#
#    ELRS 실측 (2026-09-09 야외, 전부 fix≥3·위성≥6 통과):
#       92초 0.1MB · 124초 0.1MB · 136초 0.2MB
#      223초 0.3MB · 271초 0.3MB · 388초 0.5MB
#    같은 날 실내·미연결 ELRS 는 19~40초에 0.0MB 였다 — 백팩이 안 붙으면
#    바이트가 아예 안 쌓이므로, 낮은 문턱으로도 지상 arm 은 그대로 걸러진다.
#
#    크기 문턱은 "링크가 실제로 흐르고 있었나" 만 본다.
#
#    🔴 블랙박스 (2026-11-07 사용자 결정): LTE·ELRS 는 GPS 야외 판정 없이 남긴다 — GPS 고장으로 떨어진
#       비행도 남아야 한다. 야외 판정은 USB 직결(지상시험)에만 건다. LTE 는 비행 중 앱이 안 쓰는 메시지를
#       빼고 받아 약 10 KB/s 라 1MB 문턱이면 100초 안에 떨어진 비행이 지워진다 — ELRS 와 같은 50KB.
#    🔴 파일은 링크마다 따로다 — `_USB` / `_LTE` / `_ELRS` (2026-11-08). 예전 `_FC` 는 USB·LTE 를 한 파일에
#       섞었다. 옛 `_FC` 파일도 목록·재생은 그대로 된다.
#    🔴 LTE·ELRS 는 ARM 중에 적은 것이면 크기와 상관없이 남긴다 (2026-11-08 사용자 결정) — 비행은 전부 남기고
#       필요 없는 것은 사용자가 지운다. 아래 50KB 문턱은 ARM 을 못 본 LTE·ELRS 파일에만 걸린다.
REC_MIN_KEEP_BYTES = {
    'USB':  1_000_000,    # USB 직결 — 1MB. 22초 지상시험이 1.17MB 다
    'LTE':  50_000,       # 기체 Pi5 LTE
    'ELRS': 50_000,       # 백팩 — 50KB. 실비행 최소가 92초 0.1MB 였다
}
REC_FLUSH_S = 1.0         # 이만큼마다 디스크에 쓴다 — 링크가 다 끊겨 파일이 열린 채 남아도 앞까지는 디스크에 있다
REC_MIN_KEEP_DEFAULT = 1_000_000      # 모르는 경로는 보수적으로

# 오래된 기록은 지운다. 몇 달을 켜 두면 ARM 마다 파일이 생기는데 아무도 안
# 지운다 — git 에도 안 올라가니(.gitignore) 조용히 디스크만 먹는다.
# 정본은 shade01.shade-signals.com 이고 이것은 이 PC 의 사본이므로 넉넉히 잡아도 된다.
REC_KEEP_DAYS = 30        # 2026-11-07 사용자 결정 (90 → 30)


def _outdoor(d):
    """지금 값이 야외인가. `State.d` 를 그대로 받는다."""
    fix = d.get('fix')
    sats = d.get('sats')
    if fix is None or sats is None:
        return False
    return fix >= REC_MIN_FIX and sats >= REC_MIN_SATS


class _Sink:
    """한 수신 경로의 파일 하나. 열고·쓰고·닫는 것만 안다."""

    def __init__(self, dirpath, kind):
        self.dir = dirpath
        self.kind = kind           # 'USB' | 'LTE' | 'ELRS' — 파일명의 경로이자 받은 링크
        self.f = None
        self.path = None
        self.started = None
        self.frames = 0
        self.bytes = 0
        self.error = None
        # 이 파일이 사는 동안 **한 번이라도** 야외 GPS 를 봤나. 닫을 때
        # 남길지 지울지의 판정 절반이다 (나머지 절반은 크기).
        self.outdoor = False
        self.armed = False         # ARM 중에 적은 프레임이 있나 — LTE·ELRS 는 그러면 무조건 남긴다
        self.flushed = 0.0

    def open(self, stamp):
        """stamp 는 이 **비행 세션**의 시작 시각 (time.time). 경로가 달라도
        같은 비행이면 같은 stamp 를 받아 파일명 앞부분이 같아진다 — 목록에서
        두 파일을 한 비행으로 묶는 근거가 이 이름이다."""
        try:
            os.makedirs(self.dir, exist_ok=True)
            # 파일명은 **KST 로컬시각**이다. `.ulg` 가 UTC 라 헷갈리는 것을
            # 문서가 반복해 경고하는데(PROCEDURE §1-3), 이 파일은 사람이
            # 고르라고 있는 것이므로 조종자의 시계에 맞춘다. 안이 UTC 인 것과
            # 무관하다 — 그래서 이름에 KST 를 박아 둔다.
            #
            # 🔴 뒤의 `_KST_<경로>` 두 토막이 규약이다. `list_recordings()` 가
            #    앞의 시각으로 비행을 묶고 뒤의 경로로 줄을 가른다.
            name = '%s_KST_%s.tlog' % (
                time.strftime('%Y-%m-%d_%H-%M-%S', time.localtime(stamp)), self.kind)
            path = os.path.join(self.dir, name)
            self.f = open(path, 'ab')
            self.path = path
            self.started = time.time()
            self.frames = self.bytes = 0
            self.error = None
            print('기록 시작  %s' % path, flush=True)
        except OSError as e:
            # 디스크가 차거나 권한이 없어도 **트래킹은 계속돼야 한다.**
            self.f = self.path = None
            self.error = str(e)
            print('기록 못 함: %s' % e, file=sys.stderr, flush=True)

    def write(self, data):
        if self.f is None:
            return
        try:
            # 8바이트 빅엔디안 마이크로초 — QGC tlog 규약.
            self.f.write(int(time.time() * 1e6).to_bytes(8, 'big'))
            self.f.write(data)
            self.frames += 1
            self.bytes += len(data) + 8
            if time.monotonic() - self.flushed >= REC_FLUSH_S:
                self.flush()
        except OSError as e:
            self.error = str(e)
            print('기록 중단: %s' % e, file=sys.stderr, flush=True)
            self.close()

    def flush(self):
        self.flushed = time.monotonic()
        if self.f is not None:
            try:
                self.f.flush()
            except OSError as e:
                self.error = str(e)

    def _sync(self):
        """닫기 직전에 디스크까지 내린다 — systemd 재시작·전원 차단에도 받은 데까지 남게."""
        try:
            self.f.flush()
            os.fsync(self.f.fileno())
        except (OSError, ValueError):
            pass

    def close(self):
        """닫고, 남길 값어치가 있으면 요약을 준다. 지웠거나 안 열렸으면 None.

        🔴 판정은 **여기서** 한다 — 적는 동안이 아니라. 그래야 fix 가 늦게
           잡힌 비행도 앞부분이 남는다 (REC_MIN_KEEP_BYTES 주석 참조).
        """
        if self.f is None:
            self.path = None
            return None
        self._sync()
        try:
            self.f.close()
        except OSError:
            pass
        info = None
        path, dur = self.path, (time.time() - self.started if self.started else 0)
        if path:
            why = self._discard_reason()
            if why is None:
                info = {'name': os.path.basename(path), 'kind': self.kind,
                        'frames': self.frames, 'bytes': self.bytes,
                        'dur': round(dur, 1)}
                print('기록 종료  %s  (%d프레임 %.1fMB %.0f초)'
                      % (path, self.frames, self.bytes / 1e6, dur), flush=True)
            else:
                # 남길 값어치가 없다 — 지운다. 실패해도 트래킹은 계속돼야 하므로
                # 조용히 넘어가되, 왜 지웠는지는 반드시 찍는다.
                try:
                    os.remove(path)
                    print('기록 버림  %s  (%s — %.1fMB %.0f초)'
                          % (os.path.basename(path), why, self.bytes / 1e6, dur),
                          flush=True)
                except OSError as e:
                    print('기록 못 지움 %s: %s' % (path, e), file=sys.stderr, flush=True)
        self.f = self.path = self.started = None
        return info

    def _discard_reason(self):
        """버릴 이유. 남길 것이면 None."""
        if self.kind == 'USB' and not self.outdoor:
            return '실내 — GPS 야외 판정을 한 번도 못 넘었다'
        # 블랙박스 — LTE·ELRS 는 ARM 중에 적었으면 크기와 상관없이 남긴다
        if self.kind in ('LTE', 'ELRS') and self.armed:
            return None
        # 문턱은 링크마다 다르다 — REC_MIN_KEEP_BYTES 주석 참조
        floor = REC_MIN_KEEP_BYTES.get(self.kind, REC_MIN_KEEP_DEFAULT)
        if self.bytes < floor:
            return '%.2fMB < %.2fMB(%s)' % (self.bytes / 1e6, floor / 1e6, self.kind)
        return None


class Recorder:
    """야외 ARM 구간을 원시 MAVLink(.tlog)로 받아 적는다.

    QGC 표준 tlog 형식이다 — 프레임마다 **8바이트 빅엔디안 마이크로초 UTC**를
    앞에 붙인 것. 그래서 QGC 로 바로 열리고 pymavlink 로도 재파싱된다.

    🔴 읽기 전용 원칙은 그대로다. 이 클래스는 **디스크에만** 쓴다. 소켓으로
       나가는 바이트는 여전히 0 이다.

    왜 원시 바이트인가: 파싱에 실패한 프레임도 원본이 남는다. 화면에 안 나가는
    필드도 나중에 다시 뽑을 수 있다 — 무엇이 필요할지는 사고가 난 뒤에 안다.

    🔴 **수신 경로마다 파일을 따로 연다** (USB 직결 / LTE / ELRS 백팩). 셋은
       대역폭도 갱신 주기도 다르고(⚠️ 아래 「낡은 실측값」 참조), 한 파일에
       섞으면 어느 링크가 무엇을 놓쳤는지 못 가린다 —
       링크 비교가 이 기체의 반복 과제라 섞으면 안 된다.

       같은 비행의 파일들은 **같은 세션 시각**을 이름에 달고 나온다. 목록이
       그 시각으로 묶어 한 줄로 보여 준다.
    """

    def __init__(self, dirpath, enabled=True):
        self.dir = os.path.abspath(dirpath)
        self.enabled = enabled
        self.sinks = {}            # 'USB'|'LTE'|'ELRS' -> _Sink (열려 있는 것만)
        self.stamp = None          # 이 비행 세션의 시작 시각 (time.time)
        self.armed = False         # 기체가 지금 arm 인가
        self._closing_at = None    # disarm 후 닫을 시각 (monotonic)
        self.last = None           # 마지막으로 닫은 비행 (화면 표시용)
        self.error = None          # 디스크 문제를 화면에 드러낸다
        # arm 은 했는데 아직 야외가 아니라 못 적고 있는 상태. 화면에 드러낸다 —
        # "왜 안 찍히나" 를 조종자가 바로 알아야 한다.
        self.waiting = False

    # ── 세션 ──────────────────────────────────────────────────────
    def _closeall(self):
        infos = [s.close() for s in self.sinks.values()]
        infos = [i for i in infos if i]
        if infos:
            self.last = {'when': self.stamp, 'files': infos,
                         'dur': max(i['dur'] for i in infos)}
        self.sinks = {}
        self.stamp = None
        self._closing_at = None
        self.waiting = False

    def on_arm(self, armed):
        """armed 가 **바뀐** 순간에만 불린다."""
        if not self.enabled:
            return
        self.armed = armed
        if armed:
            self._closing_at = None       # 꼬리 대기 중에 다시 떴으면 이어 쓴다
            # 파일은 여기서 열지 않는다. 야외 판정을 통과한 첫 프레임에서
            # `write()` 가 연다 — arm 시점에 fix 가 아직 없을 수 있다.
        elif self.sinks:
            # 바로 닫지 않는다. REC_TAIL_S 동안 더 받아 적는다.
            self._closing_at = time.monotonic() + REC_TAIL_S
        else:
            self.waiting = False          # 못 적은 채 끝난 arm

    def write(self, data, kind, d):
        """수신한 UDP 페이로드 그대로. 락 밖에서 부르지 마라 (st.lock 안).

        kind 는 `_link_kind()` 결과('USB'/'LTE'/'ELRS'), d 는 지금 `State.d` 다.
        """
        if not self.enabled:
            return
        if self._closing_at is not None and time.monotonic() >= self._closing_at:
            self._closeall()
            return
        if not self.armed and self._closing_at is None:
            return
        # 🔴 블랙박스는 비행 링크(LTE·ELRS)만 (2026-11-08). USB 는 지상 작업이라 안 적는다.
        if kind not in ('LTE', 'ELRS'):
            return
        k = kind
        sink = self.sinks.get(k)
        if sink is None:
            # 꼬리 시간에 처음 보는 경로가 나타나면 새로 열지 않는다 —
            # disarm 뒤 10초짜리 조각 파일이 목록을 어지럽힌다.
            if self._closing_at is not None:
                return
            # 🔴 야외인지 **묻지 않고 연다.** 판정은 닫을 때 한다 — 그래야
            #    fix 가 늦게 잡힌 비행도 이륙 순간이 남는다.
            if self.stamp is None:
                self.stamp = time.time()
            sink = self.sinks[k] = _Sink(self.dir, k)
            sink.open(self.stamp)
            if sink.error:
                self.error = sink.error
        # 이 비행이 야외였다는 사실은 **한 번 참이면 계속 참**이다. 착륙 후
        # fix 를 잃어도 이미 야외 비행이었던 것은 변하지 않는다.
        if not sink.outdoor and _outdoor(d):
            sink.outdoor = True
        if self.armed:
            sink.armed = True
        # 화면의 「실내대기」는 이제 "안 적는 중" 이 아니라 "적고는 있는데
        # 아직 야외를 못 봤다(=이대로 끝나면 버려진다)" 는 뜻이다. LTE·ELRS 는 GPS 와 상관없이 남는다.
        self.waiting = not any(sk.outdoor or sk.kind != 'USB' for sk in self.sinks.values())
        sink.write(data)
        if sink.error:
            self.error = sink.error

    def tick(self):
        """프레임이 안 들어와도 꼬리 시간이 지나면 닫아야 한다. 링크가 끊겨도 받은 데까지 디스크에 쓴다."""
        for sk in self.sinks.values():
            sk.flush()
        if self.sinks and self._closing_at is not None \
                and time.monotonic() >= self._closing_at:
            self._closeall()

    def _close(self):
        """종료 경로용. main() 이 Ctrl-C·SIGTERM 에서 부른다. 닫은 뒤 들어오는 프레임이
        새 파일을 열지 않게 기록을 끈다 (수신 스레드는 프로세스가 끝날 때까지 돈다)."""
        self._closeall()
        self.enabled = False

    def status(self):
        files = [{'kind': s.kind, 'name': os.path.basename(s.path) if s.path else None,
                  'frames': s.frames, 'bytes': s.bytes}
                 for s in self.sinks.values() if s.path]
        started = min((s.started for s in self.sinks.values() if s.started),
                      default=None)
        return {
            'on': self.enabled,
            'rec': bool(files),
            # 지금 적고 있는 경로들. 화면이 'ELRS+LTE' 처럼 보여 준다.
            'kinds': sorted(f['kind'] for f in files),
            'files': files,
            'frames': sum(f['frames'] for f in files),
            'bytes': sum(f['bytes'] for f in files),
            'dur': round(time.time() - started, 1) if started else None,
            # arm 했는데 GPS 를 기다리는 중 — 화면이 "실내" 라고 말한다.
            'waiting': self.waiting,
            'last': self.last,
            'error': self.error,
        }


# 레코드 사이 시각이 이보다 벌어지면 다음 레코드로 보지 않는다 (링크가 잠시 끊긴 구간보다 넉넉히).
TLOG_GAP_US = 120_000_000


def _record_starts(buf):
    """레코드 시각 후보 위치 — 첫 시각과 상위 4바이트(약 71분 단위)가 같거나 하나 큰 곳 전부. 정렬돼 있다."""
    if len(buf) < 8:
        return []
    hi = int.from_bytes(buf[0:8], 'big') >> 32
    pos = []
    for h in (hi, hi + 1):
        pos += [m.start() for m in re.finditer(re.escape(h.to_bytes(4, 'big')), buf)]
    return sorted(pos)


def read_tlog(path):
    """tlog 를 [(t_us, bytes), ...] 로 읽는다.

    QGC tlog = [8바이트 빅엔디안 us][데이터] 반복.

    🔴 레코드가 MAVLink 프레임 하나라고 믿지 마라 (2026-11-06). 브리지(USB·GPS2 UART·LTE)는 시리얼을
       임의 길이 조각으로 보내고 트래커는 받은 조각을 그대로 적는다 — 그 `_FC.tlog` 를 프레임 길이로
       자르면 첫 레코드에서 동기를 잃어 0 프레임이 됐다. 그래서 다음 레코드는 다음 「시각」을 찾아 가른다.
       재생(Player)은 파서 하나로 이어 읽으므로 조각이 프레임 중간에서 끊겨도 된다.

    ⚠️ 전원이 급단되면 마지막 조각이 잘린다 — `.ulg` 와 같은 성질이다
       (PROCEDURE "꼬리 잘림은 손상이 아니다"). 파서가 그 앞까지 읽는다.
    """
    with open(path, 'rb') as f:
        buf = f.read()
    # 다음 레코드 = 후보 중 시각이 직전 이상 TLOG_GAP_US 이하인 첫 곳. 페이로드에서 우연히 맞을 확률은 무시할 만하다.
    cand = _record_starts(buf)
    out, i, n, k = [], 0, len(buf), 0
    while i + 8 < n:
        t_us = int.from_bytes(buf[i:i + 8], 'big')
        j = n
        while k < len(cand) and cand[k] <= i + 8:
            k += 1
        m = k
        while m < len(cand):
            c = cand[m]
            if c + 8 <= n and t_us <= int.from_bytes(buf[c:c + 8], 'big') <= t_us + TLOG_GAP_US:
                j = c
                break
            m += 1
        out.append((t_us, buf[i + 8:j]))
        i = j
    return out


class Player:
    """녹화된 tlog 를 시간축에 맞춰 State 에 흘려 넣는다.

    재생도 **실시간과 같은 handle() 을 통과한다.** 그래서 화면에 나오는 값이
    실시간과 한 글자도 다르지 않다 — 재생 전용 경로를 따로 만들면 두 그림이
    조용히 갈라진다.
    """

    def __init__(self, st):
        self.st = st
        self.frames = []
        self.name = None
        self.i = 0
        self.speed = 1.0
        self.playing = False
        self.t0 = None             # 프레임 기준 시각(us)
        self.wall = None           # 재생을 시작한 monotonic
        self.base = 0.0            # 시작 시점의 재생 위치(초)
        self.dur = 0.0
        self.thread = None
        self.stop = False

    def load(self, path):
        frames = read_tlog(path)
        if not frames:
            raise ValueError('읽을 프레임이 없다')
        with self.st.lock:
            self.frames = frames
            self.name = os.path.basename(path)
            self.t0 = frames[0][0]
            self.dur = (frames[-1][0] - self.t0) / 1e6
            self.i = 0
            self.base = 0.0
            self.playing = False
            self._reset_state()
        return {'name': self.name, 'frames': len(frames), 'dur': round(self.dur, 1)}

    def _reset_state(self):
        """st.lock 을 잡은 채로 부른다."""
        st = self.st
        st.d.clear()
        st.track.clear()
        st.track_total = 0
        st._last_pt = None
        st.messages.clear()
        st.msg_total = 0
        st._chunks.clear()         # 재조립 중이던 조각도 같이 버린다
        st.home = None
        st.mission = []
        st._seq += 1

    def pos(self):
        """지금 재생 위치(초)."""
        if self.playing and self.wall is not None:
            return min(self.base + (time.monotonic() - self.wall) * self.speed, self.dur)
        return self.base

    def _apply_upto(self, target_s):
        """target_s 까지의 프레임을 State 에 먹인다. st.lock 안에서."""
        mav = mavlink2.MAVLink(None)
        mav.robust_parsing = True
        while self.i < len(self.frames):
            t_us, data = self.frames[self.i]
            if (t_us - self.t0) / 1e6 > target_s:
                break
            try:
                for m in mav.parse_buffer(data) or []:
                    if m.get_type() == 'BAD_DATA':
                        continue
                    try:
                        handle(m, self.st)
                    except Exception:
                        pass
            except Exception:
                pass
            self.i += 1
        # 재생 중에는 링크가 살아 있는 것처럼 보여야 한다 — 화면의 '끊김'
        # 표시는 실시간 전용 판정이다.
        self.st.seen = time.monotonic()

    def seek(self, sec):
        sec = max(0.0, min(sec, self.dur))
        with self.st.lock:
            # 뒤로 갈 때는 상태를 지우고 처음부터 다시 먹인다. MAVLink 는
            # 증분이라 되감기가 없다 — 앞 프레임을 안 먹으면 값이 남는다.
            if sec < self.pos():
                self._reset_state()
                self.i = 0
            self.base = sec
            self.wall = time.monotonic()
            self._apply_upto(sec)

    def _run(self):
        while not self.stop and self.playing:
            with self.st.lock:
                p = self.pos()
                self._apply_upto(p)
                if p >= self.dur:
                    self.playing = False
                    self.base = self.dur
                    break
            time.sleep(0.05)

    def play(self):
        with self.st.lock:
            if not self.frames or self.playing:
                return
            if self.base >= self.dur:        # 끝에서 다시 누르면 처음부터
                self._reset_state()
                self.i = 0
                self.base = 0.0
            self.playing = True
            self.wall = time.monotonic()
        self.stop = False
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def pause(self):
        with self.st.lock:
            if self.playing:
                self.base = self.pos()
                self.playing = False

    def set_speed(self, v):
        with self.st.lock:
            if self.playing:
                self.base = self.pos()
                self.wall = time.monotonic()
            self.speed = max(0.1, min(v, 50.0))

    def unload(self):
        self.pause()
        with self.st.lock:
            self.frames = []
            self.name = None
            self.i = 0
            self.base = self.dur = 0.0
            self._reset_state()

    def status(self):
        if not self.frames:
            return None
        return {'name': self.name, 'playing': self.playing,
                'pos': round(self.pos(), 2), 'dur': round(self.dur, 2),
                'speed': self.speed, 'frames': len(self.frames)}


# 파일명 규약: `YYYY-MM-DD_HH-MM-SS_KST_<경로>.tlog`. `_Sink.open()` 이 만든다.
# 경로가 없는 옛 파일(`..._KST.tlog`)도 읽는다 — 9/5 이전 기록이 그 이름이다.
# `_FC` 는 2026-11-08 이전 이름이다 (USB·LTE 를 한 파일에 적었다). 그 뒤는 `_USB`/`_LTE`/`_ELRS`.
_REC_NAME = re.compile(
    r'^(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})_KST(?:_(ELRS|LTE|USB|FC))?\.tlog$')

# 같은 비행으로 묶는 시각 허용치(초). 여러 경로의 첫 프레임이 정확히 같은 순간에
# 오지는 않는다 — 한 세션에서 같은 stamp 로 열므로 보통 0 이지만, 옛 파일과
# 서버 재시작을 건너뛰지 않으려면 여유가 필요하다.
#
# ⚠️ 너무 크게 잡으면 연달아 띄운 두 비행이 한 줄로 뭉친다. 이 기체는 배터리
#    교체에 수 분이 걸리므로 90초면 겹칠 일이 없다.
REC_GROUP_S = 90.0


def _rec_stamp(name):
    """파일명 → (epoch 초, 경로). 규약에서 벗어난 이름은 None."""
    m = _REC_NAME.match(name)
    if not m:
        return None
    date, hh, mm, ss, kind = m.groups()
    try:
        # 파일명은 KST 로컬시각이다 — 로컬 타임존으로 되돌린다.
        tm = time.strptime('%s %s:%s:%s' % (date, hh, mm, ss), '%Y-%m-%d %H:%M:%S')
        epoch = time.mktime(tm)
    except (ValueError, OverflowError):
        return None
    return epoch, (kind or 'FC')


def prune_recordings(dirpath, days=REC_KEEP_DAYS):
    """REC_KEEP_DAYS 보다 오래된 .tlog 를 지운다. 지운 개수를 돌려준다.

    🔴 실패해도 조용히 넘어간다 — 청소가 트래킹을 막으면 안 된다.
    """
    cutoff = time.time() - days * 86400
    n = 0
    try:
        names = os.listdir(dirpath)
    except OSError:
        return 0
    for name in names:
        if not name.endswith('.tlog'):
            continue
        path = os.path.join(dirpath, name)
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
                n += 1
        except OSError:
            pass
    if n:
        print('오래된 기록 %d개 지움 (%d일 지난 것)' % (n, days), flush=True)
    return n


def list_recordings(dirpath):
    """logs/live/ 의 .tlog 를 **비행 단위로 묶어** 돌려준다. 최신 먼저.

    한 비행에서 여러 경로(USB·LTE·ELRS, 옛 이름 FC)로 받으면 파일이 경로마다 나온다.
    둘은 같은 시각을 이름에 달고 열리므로(`_Sink.open()`), 시각이
    REC_GROUP_S 안이면 한 줄로 묶는다.

    반환: [{'when': epoch, 'label': '2026-09-05 09:24',
            'files': [{'name','kind','size','mtime'}, ...],
            'size': 합계, 'kinds': ['ELRS','LTE']}, ...]
    """
    try:
        names = [n for n in os.listdir(dirpath) if n.endswith('.tlog')]
    except OSError:
        return []
    items = []
    for n in names:
        p = os.path.join(dirpath, n)
        try:
            stt = os.stat(p)
        except OSError:
            continue
        parsed = _rec_stamp(n)
        # 이름이 규약을 벗어나면 파일 mtime 을 시각으로 쓴다. 묶이지 않고
        # 혼자 한 줄이 되겠지만 **목록에서 사라지지는 않는다.**
        when, kind = parsed if parsed else (stt.st_mtime, 'FC')
        items.append({'name': n, 'kind': kind, 'size': stt.st_size,
                      'mtime': int(stt.st_mtime), 'when': when})

    items.sort(key=lambda x: x['when'], reverse=True)

    groups = []
    for it in items:
        g = groups[-1] if groups else None
        # 같은 경로가 이미 그 그룹에 있으면 다른 비행이다 — 한 비행에서 같은
        # 경로로 두 파일이 나오지 않는다. 안 가르면 연속 비행이 통째로 뭉친다.
        if g is not None and abs(g['when'] - it['when']) <= REC_GROUP_S \
                and not any(f['kind'] == it['kind'] for f in g['files']):
            g['files'].append(it)
            g['when'] = max(g['when'], it['when'])
        else:
            groups.append({'when': it['when'], 'files': [it]})

    out = []
    for g in groups:
        fs = sorted(g['files'], key=lambda f: f['kind'])
        out.append({
            'when': int(g['when']),
            'label': time.strftime('%Y-%m-%d %H:%M', time.localtime(g['when'])),
            'files': [{'name': f['name'], 'kind': f['kind'],
                       'size': f['size'], 'mtime': f['mtime']} for f in fs],
            'size': sum(f['size'] for f in fs),
            'kinds': [f['kind'] for f in fs],
        })
    return out


def _finite(o):
    """NaN·Infinity 를 None 으로 바꾼다. 중첩 dict/list 까지 훑는다.

    🔴 이것이 없으면 화면 전체가 죽는다. 파이썬 json 은 NaN 을 **그대로**
       `NaN` 이라 적는데 그건 유효한 JSON 이 아니다. 브라우저의 JSON.parse 는
       필드 하나 때문에 응답 전체를 거부하므로, EKF 비율 하나가 NaN 인 순간
       고도·전압·모드까지 같이 사라지고 페이지는 "서버 없음" 을 띄운다.
       (2026-09-05 실기에서 발생: ESTIMATOR_STATUS 의 vel/pos 비율이 NaN.
        FC 가 EKF 를 아직 초기화하지 않았을 때 그렇게 온다.)

       curl 로는 안 보인다 — 파싱을 안 하니까. 반드시 파서를 거쳐 확인하라.
    """
    if isinstance(o, float):
        return None if o != o or o in (float('inf'), float('-inf')) else o
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_finite(v) for v in o]
    return o


# SHADEX 앱이 FC 에서 읽거나 올린 미션 — 앱 백엔드(shadex/backend/mission.py)가 이 파일에 쓴다.
# 🔴 트래커는 파일을 읽기만 한다. HTTP 로 받는 입구를 만들지 않는다 (트래커는 GET 만 있다).
FC_MISSION_FILE = os.environ.get(
    'SHADEX_FC_MISSION', os.path.join(os.path.expanduser('~'), '.cache', 'shadex', 'fc_mission.json'))
_fcm = {'mtime': None, 'items': []}


def _alt_frame(m):
    try:
        return [float(m[4]), int(m[5])]
    except (IndexError, TypeError, ValueError):
        return []


def fc_mission():
    """[[lat, lon, seq, cmd, alt, frame], ...] — 파일이 바뀌었을 때만 다시 읽는다. 옛 파일은 alt·frame 이 없다."""
    try:
        mt = os.stat(FC_MISSION_FILE).st_mtime
    except OSError:
        _fcm.update(mtime=None, items=[])
        return []
    if mt != _fcm['mtime']:
        try:
            with open(FC_MISSION_FILE, encoding='utf-8') as fh:
                items = json.load(fh).get('items') or []
            _fcm.update(mtime=mt, items=[[float(m[0]), float(m[1]), int(m[2]), int(m[3])] + _alt_frame(m)
                                         for m in items if isinstance(m, list) and len(m) >= 4])
        except (OSError, ValueError, TypeError, AttributeError):
            _fcm.update(mtime=mt, items=[])
    return _fcm['items']


def _local_host(host):
    """Host 헤더가 이 PC 의 루프백 이름인가 (포트는 상관없다)."""
    h = (host or '').strip().lower()
    if h.startswith('['):
        h = h[:h.find(']') + 1]
    else:
        h = h.rsplit(':', 1)[0]
    return h in ('127.0.0.1', 'localhost', '[::1]')


def dumps_json(obj):
    """브라우저가 반드시 파싱할 수 있는 JSON. allow_nan=False 로 이중 방어한다."""
    return json.dumps(_finite(obj), ensure_ascii=False, allow_nan=False)


def _qs(query, key):
    """쿼리스트링에서 값 하나.

    ⚠️ parse_qs 가 이미 퍼센트 인코딩을 푼다. 여기서 또 unquote 하면
       파일명에 '%' 나 '+' 가 든 로그를 못 연다.
    """
    from urllib.parse import parse_qs
    vals = parse_qs(query).get(key)
    return vals[0] if vals else None


class State:
    """지금 기체 상태 하나. 락으로 감싼다 — 수신 스레드와 HTTP 스레드가 함께 본다."""

    def __init__(self):
        self.lock = threading.Lock()
        self.seen = 0.0            # 마지막 프레임 수신 시각 (monotonic)
        self.boot = time.time()
        self.packets = 0
        self.bytes = 0
        self.src = None            # 화면에 반영 중인 경로의 마지막 (ip, port)
        self.sysid = None
        self.compid = None

        # 경로별 마지막 수신 시각(monotonic). 여러 경로를 동시에 듣기 때문에
        # "지금 어느 쪽이 살아 있나" 를 링크 종류별로 따로 들고 있어야 한다.
        #   {'USB': monotonic, 'LTE': monotonic, 'ELRS': monotonic}
        self.link_seen = {}

        # 조종자가 화면에서 고정한 경로. None 이면 자동(LINK_PRIORITY).
        self.pin = None

        self.rec = None            # Recorder. main() 이 꽂는다
        self.player = None         # Player. main() 이 꽂는다
        # 🔴 기록기가 보는 arm 상태는 d['armed'] 와 **따로** 둔다. 재생 중에는
        #    d 가 과거 프레임의 값으로 덮이므로, 그것을 기준으로 삼으면 실제
        #    기체가 arm 해도 파일이 안 갈린다.
        self._rec_armed = None
        # 🔴 기록기의 야외 판정이 보는 GPS 도 d 와 **따로** 둔다. 같은 이유다 —
        #    재생 중에는 d 의 fix/sats 가 로그의 값이라, 실내에서 arm 해도
        #    지난 비행의 위성 12기가 보여 파일이 열려 버린다.
        self.rec_gps = {}
        self.d = {}                # 화면에 그대로 나가는 값들
        self.track = []            # [[lat, lon, alt_rel], ...]
        self.messages = []         # STATUSTEXT 최근 것 (청크를 이어붙인 것)
        self.msg_total = 0         # 지금까지 넣은 줄 수 — 메시지 증분(msince)의 기준
        self._chunks = {}          # 재조립 중인 STATUSTEXT. {id: [sev, {seq: text}, 받은시각]}
        self.home = None           # [lat, lon]
        self.mission = []          # [[lat, lon, seq, cmd], ...]
        self._last_pt = None
        self._seq = 0              # 프론트가 증분을 알아채는 카운터

        # 항적에 **지금까지 쌓은 총 개수**. TRACK_MAX 로 앞을 버려도 계속 는다.
        # 클라이언트는 이 값으로 "어디까지 받았나"를 말한다 — 리스트 인덱스로
        # 주고받으면 앞이 잘리는 순간 같은 인덱스가 다른 점을 가리켜, 긴 비행에서
        # 항적이 조용히 빠지거나 겹친다.
        self.track_total = 0

    def touch(self, addr, nbytes, kind=None):
        # 수신 스레드만 쓰지만 snapshot() 이 락 안에서 읽으므로 여기서도 잠근다.
        with self.lock:
            now = time.monotonic()
            if kind:
                self.link_seen[kind] = now
            self.packets += 1
            self.bytes += nbytes
            # `seen`·`src` 는 **화면에 쓰는 경로**의 것이다. 아래 경로의 프레임까지
            # 여기 찍으면, 우선 경로가 죽었는데도 링크가 붙어 있는 것처럼 보인다.
            if kind is None or kind == self._active_locked(now):
                self.seen = now
                self.src = addr

    def _active_locked(self, now=None):
        """지금 화면에 쓸 경로. 락을 **이미 쥔 채** 부른다.

        LINK_PRIORITY 순서로 훑어 살아 있는 첫 경로를 고른다. 우선 경로가
        LINK_FALLBACK_AFTER 보다 오래 조용하면 다음 경로로 내려간다.

        조종자가 경로를 고정해 두었으면 그것을 먼저 따른다. 🔴 고정한 경로가
        LINK_PIN_FALLBACK 넘게 조용하면 살아 있는 다음 경로로 넘어간다 (2026-11-18) —
        SHADEX 링크 서비스가 명령을 그때 다른 링크로 넘기므로, 화면도 같이 넘어가야
        멈춘 숫자를 살아 있는 값으로 보지 않는다. 고정 경로가 살아나면 바로 돌아온다.

        ⚠️ 고정 기능은 "USB 우선이라 LTE·ELRS 를 못 본다" 를 푸는 손잡이다.
        USB 우선 (2026-10-16 사용자 결정) 이라 USB 가 붙어 있는 동안
        LTE·ELRS 를 보려면 그 경로로 고정한다 (`/api/link?pin=USB|LTE|ELRS|auto`).
        """
        now = time.monotonic() if now is None else now
        if self.pin in LINK_PRIORITY:
            t = self.link_seen.get(self.pin)
            if t is not None and now - t < LINK_PIN_FALLBACK:
                return self.pin
        for kind in LINK_PRIORITY:
            t = self.link_seen.get(kind)
            if t is not None and now - t < LINK_FALLBACK_AFTER:
                return kind
        # 전부 조용하다 — 가장 최근에 말한 쪽을 유지한다. 화면 값이 어느 경로의
        # 마지막 값인지는 여전히 알려 줘야 한다.
        if self.pin in LINK_PRIORITY:
            return self.pin          # 다 조용하면 고정한 경로 — 그 경로가 끊겼다고 보여 준다
        if not self.link_seen:
            return None
        return max(self.link_seen, key=self.link_seen.get)

    def active_link(self):
        with self.lock:
            return self._active_locked()

    def _messages_locked(self, msince):
        """최근 40줄, 또는 msince 번 뒤의 줄만. 받는 쪽이 더 많이 알거나(트래커 재시작)
        이미 버린 줄을 원하면 최근 40줄을 통째로 — msg_from 으로 알린다."""
        first = self.msg_total - len(self.messages)
        if msince is None or msince > self.msg_total or msince < first:
            out = self.messages[-40:]
        else:
            out = self.messages[msince - first:][-40:]
        return {'messages': out, 'msg_n': self.msg_total, 'msg_from': self.msg_total - len(out)}

    def snapshot(self, since=None, want_track=True, msince=None):
        """HTTP 로 나갈 형태. since(총 개수 기준) 이후의 항적만 잘라 보낸다.

        want_track=False 면 항적을 빼고 개수만 알린다.
        msince 를 주면 메시지도 증분이다 — 그 번호 뒤의 줄만 (msg_from 이 첫 줄 번호).
        웹 중계(livepush)만 쓴다. 안 주면 지금처럼 최근 40줄.
        """
        with self.lock:
            live = (time.monotonic() - self.seen) < LINK_TIMEOUT if self.seen else False
            n = len(self.track)
            dropped = self.track_total - n        # 앞에서 버려진 개수
            if since is None or since < dropped or since > self.track_total:
                # 처음 붙었거나, 못 받는 사이에 앞이 잘렸거나, 이 트래커가 다시 떠서
                # 받는 쪽이 더 많이 안다 → 가진 것을 통째로 (track_from 이 0 부터).
                start = 0
            else:
                start = min(since - dropped, n)
            return {
                'live': live,
                'seq': self._seq,
                'age': round(time.monotonic() - self.seen, 2) if self.seen else None,
                'packets': self.packets,
                'bytes': self.bytes,
                'src': '%s:%d' % self.src if self.src else None,
                'link': self._active_locked(),
                # 지금 붙어 있는 경로 전부. 여럿이 살아 있으면 전부 값이 있다 —
                # 화면은 `link` 를 쓰지만, 어느 쪽이 더 붙어 있는지 진단할 때
                # 이것을 본다.
                'links': {
                    k: round(time.monotonic() - t, 2)
                    for k, t in self.link_seen.items()
                },
                # 고정된 경로. None 이면 자동. 화면이 이 값으로 배지를 칠한다.
                'pin': self.pin,
                'sysid': self.sysid,
                'uptime': round(time.time() - self.boot),
                'd': dict(self.d),
                'home': self.home,
                'mission': self.mission or fc_mission(),
                'track_n': self.track_total,
                # 이 응답의 첫 점이 전체에서 몇 번째인가. 0 이면 "처음부터 다시".
                'track_from': dropped + start,
                'track': self.track[start:] if want_track else [],
                **self._messages_locked(msince),
                'rec': self.rec.status() if self.rec else None,
                'play': self.player.status() if self.player else None,
            }


# 이 로컬 포트로 받은 것은 ELRS 다 — shadex-link 가 백팩 하행을 여기로 넘긴다.
ELRS_PORTS = {int(p) for p in os.environ.get('LIVE_ELRS_PORTS', '14552').split(',') if p.strip()}
# 이 로컬 포트로 받은 것은 LTE 다 — shadex-link 가 Pi5 브리지 하행을 여기로 넘긴다.
LTE_PORTS = {int(p) for p in os.environ.get('LIVE_LTE_PORTS', '14553').split(',') if p.strip()}
# 받을 송신자 IP (쉼표). 비우면 누구에게서나. ku·gram 의 보기 전용 트래커는 rim3 하나만 받는다 —
# 다른 기기가 가짜 텔레메트리를 밀어 넣지 못하게 (2026-10-16).
ALLOW_SRC = {x.strip() for x in os.environ.get('LIVE_ALLOW_SRC', '').split(',') if x.strip()}


def _link_kind(src, port=None):
    """이 프레임이 어느 경로로 왔나 — 'ELRS' · 'LTE' · 'USB'.

    셋은 대역폭도 갱신 주기도 달라서 지금 무엇을 보고 있는지가 화면에
    드러나야 한다 (⚠️ 수치는 「낡은 실측값」 참조).

      받은 로컬 포트가 LIVE_ELRS_PORTS(기본 14552) → 'ELRS'
         shadex-link 가 백팩 하행을 127.0.0.1 로 넘기므로 송신 IP 로는 못 가른다
      받은 로컬 포트가 LIVE_LTE_PORTS(기본 14553)  → 'LTE'
         shadex-link 가 Pi5 브리지 하행을 127.0.0.1 로 넘긴다
      10.0.0.x   조종기 ELRS 백팩 AP → 'ELRS'
      그 외      shade-bridge 가 FC USB 를 중계 → 'USB'

    ⚠️ 브리지는 자기 Tailscale 주소(100.x)나 127.0.0.1 로 보낸다. 백팩만
       10.0.0.0/24 를 쓰므로 그것만 보면 갈린다.
    """
    if not src:
        return None
    if port in ELRS_PORTS:
        return 'ELRS'
    if port in LTE_PORTS:
        return 'LTE'
    ip = src[0]
    return 'ELRS' if ip.startswith('10.0.0.') else 'USB'


def _push_track(st, lat, lon, alt):
    """항적에 한 점 쌓는다. 유효한 좌표일 때만 — fix 전에는 0,0 이 들어온다.

    🔴 GLOBAL_POSITION_INT 와 GPS_RAW_INT **양쪽에서** 부른다 (2026-09-10).
       예전에는 전자 안에만 있었는데, 이 기체는 그 스트림이 안 와서
       (실측: GPS_RAW 201회 / GLOBAL 0회) 궤적이 한 점도 안 쌓였다.
    """
    if not (lat or lon):
        return
    pt = [round(lat, 7), round(lon, 7), round(alt, 1) if alt is not None else 0.0]
    if st._last_pt is None or _moved(st._last_pt, pt) > TRACK_MIN_MOVE:
        # 🔴 네 번째 항목은 **이 점이 생긴 시각**(unix 초) 이다 (2026-09-10).
        #    프론트가 시간 창(1분/3분/10분)으로 궤적을 자르는 데 쓴다.
        #    예전에는 프론트가 "받은 시각" 을 붙였는데, 새로고침하면 서버가
        #    5533점을 **한 묶음으로** 주므로 전부 같은 시각이 됐다 — 그래서
        #    1분을 골라도 하나도 안 잘렸다. 시각은 만든 쪽이 알아야 한다.
        pt.append(round(time.time(), 1))
        st.track.append(pt)
        st.track_total += 1              # 앞을 버려도 계속 는다 (증분 전송의 기준)
        st._last_pt = pt
        if len(st.track) > TRACK_MAX:
            del st.track[:len(st.track) - TRACK_MAX]


def handle(msg, st):
    """MAVLink 메시지 하나를 상태에 반영한다."""
    t = msg.get_type()
    d = st.d

    if t == 'HEARTBEAT':
        # 컴패니언(Pi)·GCS 도 하트비트를 낸다. 기체(autopilot != INVALID)만 본다.
        if msg.autopilot == mavlink2.MAV_AUTOPILOT_INVALID:
            return
        # 🔴 이 기체(PX4 · VTOL)만 받는다. 다른 기체도 sysid 1 이다 —
        #    sysid 로는 못 가른다 (QGC tlog 실측: ArduPilot 쿼드 3/2).
        if fcport.check_heartbeat(msg):
            return
        st.sysid = msg.get_srcSystem()
        st.compid = msg.get_srcComponent()
        # 마지막 조각을 놓친 STATUSTEXT 를 여기서 털어낸다. 하트비트는 1Hz 로
        # 꾸준히 오므로, 조각이 유실돼도 2초 안에 있는 것만이라도 나온다.
        _flush_chunks(st, time.time(), keep=None)
        armed = bool(msg.base_mode & mavlink2.MAV_MODE_FLAG_SAFETY_ARMED)
        # 바뀐 순간에만 기록기를 건드린다. 하트비트는 1Hz 로 계속 오므로
        # 매번 부르면 파일을 여닫는 판정이 초마다 돈다.
        # 재생 중이면 이 경로로 오는 것은 과거 프레임이다 — 기록기는 위쪽
        # 수신 루프가 실기 하트비트로 따로 몬다.
        replaying = st.player is not None and st.player.frames
        if st.rec is not None and not replaying and armed != st._rec_armed:
            st.rec.on_arm(armed)
            st._rec_armed = armed
        d['armed'] = armed
        d['mode'] = decode_px4_mode(msg.custom_mode, msg.base_mode)
        d['system_status'] = msg.system_status

    elif t == 'GLOBAL_POSITION_INT':
        lat, lon = msg.lat / 1e7, msg.lon / 1e7
        # 🔴 0/0 을 좌표로 받지 마라 (2026-09-13). EKF 가 수평 위치를 못 잡으면
        #    (실내에서 늘 그렇다 — ekf.pos_horiz=false) FC 는 이 메시지를 계속
        #    보내면서 lat/lon 만 **0 으로** 채운다. 그대로 쓰면 기체가 기니만
        #    앞바다(0°N 0°E)에 찍혀 지도에서 사라진다.
        #    실측 2026-09-13: GLOBAL 76회 전부 lat=0 lon=0 인데, 같은 시각
        #    GPS_RAW_INT 는 35.1798105/128.5562417 을 fix3·위성8 로 주고 있었다.
        #    게다가 여기서 lat_src 를 'global' 로 박아 버리면 아래 GPS_RAW_INT
        #    폴백이 **영영 막힌다** — 그래서 좌표가 유효할 때만 손댄다.
        if msg.lat or msg.lon:
            d['lat'], d['lon'] = lat, lon
            # EKF 를 거친 값이라 GPS_RAW_INT 폴백보다 우선한다 (아래 참조).
            d['lat_src'] = 'global'
        d['alt_msl'] = msg.alt / 1000.0
        d['alt'] = msg.relative_alt / 1000.0          # 홈 기준 상대고도
        d['alt_src'] = 'gps'
        d['vx'], d['vy'], d['vz'] = msg.vx / 100.0, msg.vy / 100.0, msg.vz / 100.0
        d['groundspeed'] = math.hypot(msg.vx, msg.vy) / 100.0
        d['climb'] = -msg.vz / 100.0
        d['hdg'] = msg.hdg / 100.0 if msg.hdg != 65535 else None

        # 항적도 마찬가지다 — 0/0 을 넣으면 지도에 적도까지 선이 그어진다.
        if msg.lat or msg.lon:
            _push_track(st, lat, lon, d.get('alt'))

    elif t == 'ATTITUDE':
        d['roll'] = math.degrees(msg.roll)
        d['pitch'] = math.degrees(msg.pitch)
        d['yaw'] = math.degrees(msg.yaw) % 360

    elif t == 'VFR_HUD':
        d['airspeed'] = msg.airspeed
        d['groundspeed'] = msg.groundspeed
        d['throttle'] = msg.throttle
        d['climb'] = msg.climb
        # 🔴 GLOBAL_POSITION_INT 가 오기 전까지의 자리표시다 — VFR_HUD.alt 는
        #    **기압 AMSL** 이지 홈 기준 상대고도가 아니다. 예전에는 첫 값만 잡고
        #    굳혔는데(`if 'alt' not in d`), GPS fix 가 없는 지상에서는 GPI 가
        #    영영 안 와서 뷰어마다 **자기가 켜진 순간의 기압고도**를 들고 있었다.
        #    실측 2026-09-06: rim3 54.56 / ku 120.56 → ku 재시작 뒤 58.85 —
        #    같은 FC, 같은 브리지, 값만 셋. 웹은 rim3 것을 그대로 받아 54.56.
        #    GPI 를 한 번이라도 본 뒤에는 건드리지 않는다.
        if d.get('alt_src') != 'gps':
            d['alt'] = msg.alt
            d['alt_src'] = 'baro'

    elif t == 'SCALED_PRESSURE':
        # 차압(피토) 센서 온도. 0 이면 FC 가 안 채운 것. 시동 중엔 Pi5 브리지가 LTE 로 이 메시지를 빼므로
        # 수신 시각을 같이 둔다 — 화면은 시각이 멈추면 값을 버린다.
        if msg.temperature_press_diff:
            d['aspd_temp'] = round(msg.temperature_press_diff / 100.0, 1)
            d['aspd_temp_t'] = round(time.time(), 1)

    elif t == 'SYS_STATUS':
        d['volt'] = msg.voltage_battery / 1000.0 if msg.voltage_battery != 65535 else None
        d['cur'] = msg.current_battery / 100.0 if msg.current_battery != -1 else None
        # 🔴 잔량은 BATTERY_STATUS 가 이겨야 한다 — 아래 참조. 조건 없이 대입하던
        #    때는 두 메시지가 이 칸을 번갈아 덮어써서, 웹의 % 가 조종기 화면과
        #    어긋나 보였다. 조종기(ELRS)는 BATTERY_STATUS 만 읽는다.
        # 🔴 FC 가 **무효를 명시하면** 그것이 최신 사실이다 (2026-09-12).
        #    voltage 65535 · remaining -1 은 "배터리가 없다" 는 뜻이지
        #    "값을 못 받았다" 가 아니다. 배터리를 뽑으면 이 상태가 된다.
        #    예전에는 battery_status 로 굳으면 이 분기를 통째로 건너뛰어,
        #    배터리를 뽑아도 화면에 5% · 15184mAh 가 그대로 남았다 —
        #    "잔재값" 으로 보이던 것이 이것이다.
        if msg.voltage_battery == 65535 and msg.battery_remaining == -1:
            for k in ('batt_pct', 'mah', 'batt_temp', 'volt', 'cur'):
                d.pop(k, None)
            d.pop('batt_pct_src', None)
        elif d.get('batt_pct_src') != 'battery_status':
            d['batt_pct'] = msg.battery_remaining if msg.battery_remaining != -1 else None
            d['batt_pct_src'] = 'sys_status'
        d['load'] = msg.load / 10.0
        # 시동 가능 여부 — PX4 는 지금 모드에서 시동이 되면 health 의 PREARM_CHECK 비트를 켠다
        #   (SYS_STATUS.hpp: health_report.can_arm_mode_flags). 콕핏이 시동 불가 이유를 띄울지 이걸로 정한다
        d['prearm_ok'] = bool(msg.onboard_control_sensors_health & 0x10000000)

    elif t == 'BATTERY_STATUS':
        # PM08 DroneCAN 이 여기로 온다. SYS_STATUS 보다 정확하다.
        if msg.current_battery != -1:
            d['cur'] = msg.current_battery / 100.0

        # voltages[] 는 셀 전압일 수도, "총 전압을 쪼갠 것" 일 수도 있다.
        # PX4 는 셀 전압을 모르면(PM08 이 그렇다) 총 전압을 첫 칸에 넣고,
        # 65535 를 넘으면 65534 짜리 덩어리로 쪼개 담는다.
        #   미사용 = 65535(UINT16_MAX),  실제 덩어리 = 65534
        # 65534 까지 걸러내면 65.5V 를 통째로 잃는다. 65535 만 뺀다.
        # 근거: PX4-Autopilot/src/modules/mavlink/streams/BATTERY_STATUS.hpp
        cells = [x for x in msg.voltages if x != 65535]
        ext = [x for x in getattr(msg, 'voltages_ext', []) or [] if x not in (0, 65535)]
        if cells:
            d['volt'] = round((sum(cells) + sum(ext)) / 1000.0, 2)
            d['cells'] = len(cells) + len(ext)
        # 잔량은 두 메시지가 다른 것을 센다. BATTERY_STATUS 는 PM08 인스턴스를
        # 그대로 보고하고(PX4 가 DroneCAN 노드 ID 124 를 배터리 id 로 쓴다),
        # SYS_STATUS 는 FC 가 고른 주 배터리 요약이라 값도 갱신 시점도 다르다.
        # 여기 값이 실측이고 PX4 의 SoC 융합(전류적산 + 전압)을 거친 것이라
        # 한 번이라도 오면 이쪽으로 굳힌다. 링크가 끊겨 SYS_STATUS 만 남아도
        # 마지막 값이 남지 낡은 소스로 되돌아가지는 않는다.
        if msg.battery_remaining != -1:
            d['batt_pct'] = msg.battery_remaining
            d['batt_pct_src'] = 'battery_status'
        if msg.current_consumed != -1:
            d['mah'] = msg.current_consumed
        # PM08 이 주는 배터리 온도. cdegC(1/100 도) 이고 32767 이 "모름" 이다.
        # ESC·모터 온도는 없다 — ESC 텔레메트리가 FC 로 안 올라온다(실측 ESC_STATUS 0회).
        if msg.temperature != 32767:
            d['batt_temp'] = round(msg.temperature / 100.0, 1)

    elif t == 'GPS_RAW_INT':
        d['fix'] = msg.fix_type
        d['sats'] = msg.satellites_visible
        # 기록기의 야외 판정용 사본. d 는 재생이 덮으므로 따로 둔다.
        st.rec_gps['fix'] = msg.fix_type
        st.rec_gps['sats'] = msg.satellites_visible
        d['eph'] = msg.eph / 100.0 if msg.eph != 65535 else None

        # 🔴 좌표 폴백 (2026-09-10). 지도가 빈 판이던 원인이다.
        #    lat/lon 은 GLOBAL_POSITION_INT 에서만 채우고 있었는데, 이 기체는
        #    **그 스트림이 안 온다** (실측: GPS_RAW_INT 201회 / GLOBAL 0회).
        #    fix 3·위성 8·eph 3.14m 로 GPS 는 멀쩡히 잡혀 있는데도 화면에는
        #    "GPS 대기 중" 만 떴다 — 계기는 fix 를, 지도는 lat 을 보고 있어서
        #    같은 화면이 서로 다른 말을 했다.
        #
        #    GPS_RAW_INT 의 좌표는 EKF 를 거치지 않은 **생 수신기 값**이라
        #    GLOBAL_POSITION_INT 보다 덜 매끄럽다. 그래서 **덮지 않고 채우기만**
        #    한다 — GLOBAL 이 오는 기체에서는 그쪽이 계속 이긴다.
        if msg.fix_type >= 2 and (msg.lat or msg.lon) \
                and d.get('lat_src') != 'global':
            d['lat'] = msg.lat / 1e7
            d['lon'] = msg.lon / 1e7
            d['lat_src'] = 'gps_raw'
            _push_track(st, d['lat'], d['lon'], d.get('alt'))

    elif t == 'VIBRATION':
        d['vibe'] = [round(msg.vibration_x, 2), round(msg.vibration_y, 2),
                     round(msg.vibration_z, 2)]

    elif t == 'ESTIMATOR_STATUS':
        d['ekf'] = {k: bool(msg.flags & f) for k, f in EKF_FLAGS}
        # 비율(ratio) 이다. 1.0 을 넘으면 그 센서의 혁신 검사가 깨지고 있다는 뜻 —
        # 분산이 아니므로 "낮을수록 좋다"가 아니라 "1 을 넘으면 나쁘다"로 읽는다.
        d['ekf_ratio'] = {
            'vel': round(msg.vel_ratio, 2),
            'pos': round(msg.pos_horiz_ratio, 2),
            'alt': round(msg.pos_vert_ratio, 2),
            'mag': round(msg.mag_ratio, 2),
        }
        d['eph_ekf'] = round(msg.pos_horiz_accuracy, 2)

    elif t == 'EXTENDED_SYS_STATE':
        d['vtol'] = VTOL_STATE.get(msg.vtol_state, '')
        d['landed'] = msg.landed_state          # 1=지상 2=공중

    elif t == 'SERVO_OUTPUT_RAW':
        # 모터별 추력. PX4 는 PWM us 를 보낸다 — % 로 바꾼다.
        #
        # ⚠️ ACTUATOR_OUTPUT_STATUS 가 아니다. PX4 의 스트림 설정은
        #    SERVO_OUTPUT_RAW_0 만 켠다 (mavlink_main.cpp) — 전자를 기다리면
        #    영원히 안 온다 (실측 2026-09-05).
        #
        # 🔴 이 기체 배치에 묶인 값이다 (OPERATIONS.md 「출력 배치」):
        #    MAIN3/4/6/7 = VTOL 우후/우전/좌후/좌전.
        #
        # 🔴 여기 숫자는 MAIN 핀 번호 그대로다. `SERVO_OUTPUT_RAW` 의 필드는
        #    `servo1_raw` 부터라 **1 부터 센다** — MAIN3 이 곧 servo3_raw 다.
        #    재생 쪽(playback.py)은 ULog `actuator_outputs` 를 읽는데 그쪽
        #    `output[]` 은 0 부터라 같은 핀이 2,3,5,6 이다. 두 파일의 숫자가
        #    다른 것은 그래서이고, 둘 다 맞다.
        #    ⚠️ 여기를 2,3,5,6 으로 "고치지" 마라. 그러면 MAIN2(좌 에일러론)
        #       와 MAIN5(UBEC) 를 추력으로 그린다 — 조용히 틀린 화면이 된다.
        #    MAIN1/2 는 에일러론 서보(100Hz), MAIN8 은 크루즈, MAIN5 는 UBEC —
        #    서보를 추력으로 그리면 거짓말이 된다.
        #
        # 🔴 `port` 를 가른다. port 0 = MAIN1~8, port 1 = AUX1~8. PX4 는 지금
        #    port 0 만 보내지만, AUX 가 오기 시작하면 AUX1 을 MAIN1 로 읽어
        #    엘리베이터를 모터로 그리게 된다.
        raw = lambda i: getattr(msg, 'servo%d_raw' % i, 0)
        # 조종면: PWM 을 중립 1500 기준 -1~+1 로 편다. 안 나오는 채널(<900)은 None.
        # 방향(+ 가 올라가나 내려가나)은 여기서 정하지 않는다 — 기체마다 반전이
        # 다르고 (엘리베이터 반전, OPERATIONS.md 2026-09-01) 화면이 정한다.
        surf = lambda v: None if (v is None or v < 900) else \
            round(max(-1.0, min(1.0, (v - 1500.0) / 500.0)), 3)
        port = getattr(msg, 'port', 0) or 0
        if port == 1:
            # AUX1/AUX3 = 엘리베이터 ×2, AUX2 = 러더 (OPERATIONS.md 「출력 배치」)
            sv = dict(d.get('servos') or {})
            sv.update({'E1': surf(raw(1)), 'R': surf(raw(2)), 'E2': surf(raw(3))})
            d['servos'] = sv
        else:
            # PWM 1000~2000us 를 0~100% 로 편다. 안 도는 채널(<900)은 None.
            pct = lambda v: None if (v is None or v < 900) else \
                round(max(0.0, min(100.0, (v - 1000.0) / 10.0)), 1)
            out = {name: pct(raw(i)) for name, i in (('RB', 3), ('RF', 4), ('LB', 6), ('LF', 7))}
            if any(v is not None for v in out.values()):
                d['motors'] = out
            # MAIN8 크루즈 모터 (%), MAIN1/2 우/좌 에일러론
            d['cruise'] = pct(raw(8))
            sv = dict(d.get('servos') or {})
            sv.update({'AR': surf(raw(1)), 'AL': surf(raw(2))})
            d['servos'] = sv

    elif t == 'RC_CHANNELS':
        d['rssi'] = msg.rssi if msg.rssi != 255 else None
        # 8 로 자르면 CH9(KILL)·CH10 이 화면에서 사라진다 — 링크는 16 까지 온다.
        # chancount 가 실제로 몇 개가 유효한지 말해 준다.
        n = min(getattr(msg, 'chancount', 8) or 8, 18)
        d['rc_chan'] = [getattr(msg, 'chan%d_raw' % i) for i in range(1, n + 1)]
        d['rc_count'] = n
        # 받은 시각(epoch 초). ELRS 로는 RC_CHANNELS 가 ~0.01 Hz 라 화면이 낡은 값을 흐리게 그린다.
        d['rc_t'] = round(time.time(), 1)

    elif t == 'RADIO_STATUS':
        # 🔴 ELRS 백팩이 **조종 링크 품질**을 여기 실어 보낸다 (2026-09-12 규명).
        #    CRSF 직결이 아니어도 링크 세기를 알 수 있다 — 백팩이 ELRS 링크
        #    통계를 MAVLink 로 변환해 88Hz 로 흘린다.
        #
        #    `remrssi`(기체 쪽 수신)가 그 값이다. 음수 dBm 으로 읽는다:
        #      73 → -73dBm.  ELRS 실사용은 -40(근접) ~ -105(한계) 범위다.
        #    거리 상관 +0.83 실측(188m 편) — 고정 더미가 아니라 실측값이다.
        #
        #    `rssi`(지상 쪽)는 이 백팩이 안 채운다. 91% 가 254 로 포화라
        #    변별력이 없으므로 화면에 쓰지 않는다.
        d['radio_rssi'] = msg.rssi
        d['radio_remrssi'] = msg.remrssi
        d['radio_noise'] = msg.noise
        # 화면이 바로 쓸 dBm. 0 은 "값 없음" 이고, 200 을 넘는 것은 포화·오염
        # 이라 버린다 (로그 실측에 252·254 가 섞여 있었다).
        if 0 < msg.remrssi < 200:
            d['link_dbm'] = -int(msg.remrssi)

    elif t == 'HOME_POSITION':
        st.home = [round(msg.latitude / 1e7, 7), round(msg.longitude / 1e7, 7)]

    elif t == 'NAV_CONTROLLER_OUTPUT':
        d['wp_dist'] = msg.wp_dist
        d['xtrack'] = round(msg.xtrack_error, 1)

    elif t == 'MISSION_CURRENT':
        d['wp_seq'] = msg.seq
        # MAVLink2 확장 필드 — MAVLink1 프레임(0xFE)에는 없다. pymavlink 은 없는 필드를
        # 0 으로 채워 주므로 hasattr 로는 못 가른다. 프레임 첫 바이트로 본다.
        buf = msg.get_msgbuf() if hasattr(msg, 'get_msgbuf') else None
        if buf and buf[0] != 0xFE and hasattr(msg, 'total'):
            d['wp_total'] = msg.total
            d['mis_state'] = msg.mission_state
            d['mis_mode'] = msg.mission_mode

    elif t == 'STATUSTEXT':
        text = msg.text.decode() if isinstance(msg.text, bytes) else msg.text
        sev = SEVERITY[msg.severity] if msg.severity < len(SEVERITY) else '?'
        _statustext(st, sev, text, getattr(msg, 'id', 0), getattr(msg, 'chunk_seq', 0))

    else:
        return

    st._seq += 1


def _push_message(st, sev, text):
    """완성된 한 줄을 목록에 넣는다."""
    st.messages.append({'t': round(time.time()), 'sev': sev, 'text': text.strip()})
    st.msg_total += 1
    if len(st.messages) > MAX_MESSAGES:
        del st.messages[:len(st.messages) - MAX_MESSAGES]


def _statustext(st, sev, text, sid, seq):
    """STATUSTEXT 청크를 이어붙여 한 줄로 만든다.

    🔴 MAVLink 의 text 필드는 **50바이트 고정**이다. 더 긴 문장은 PX4 가
       쪼개 보내고, 같은 `id` 에 `chunk_seq` 0,1,2… 를 매긴다. 이어붙이지
       않으면 꼬리 조각이 **따로 한 줄**이 된다:

           'Arming denied: Resolve system health failures firs'   (seq 0)
           't'                                                    (seq 1)

       화면은 새 메시지 중 마지막 것을 띄우므로 **`t` 만 떴다** — 무엇을
       하라는 것인지 알 수가 없다. 2026-09-15 로그에도 같은 것이 있다
       ('RTL: start return at 61 m (20 m above destin' + '\\t').

    청크가 유실될 수 있어(ELRS 는 손실 링크다) 끝을 기다리기만 하면 영영
    안 나온다. 그래서 두 가지로 끊는다 — 50바이트를 다 못 채운 조각이 오면
    그것이 마지막이고, 그 전에 다른 id 가 오거나 시간이 지나면 있는 것만
    이어붙여 내보낸다. **불완전해도 내보내는 편이 낫다** — 조각 하나보다는
    읽을 수 있다.
    """
    now = time.time()

    # 🔴 PX4 는 50바이트를 널로 채워 보낸다. 이어붙이기 **전에** 떼야 한다 —
    #    나중에 strip() 해도 가운데에 낀 널은 안 없어진다.
    text = text.rstrip('\x00')

    # 쪼개지지 않은 보통 메시지. 버퍼를 거치지 않는다.
    if not sid and not seq:
        _flush_chunks(st, now, keep=None, before=True)
        _push_message(st, sev, text)
        return

    buf = st._chunks.get(sid)
    if buf is None:
        # 새 id 가 시작됐다 — 먼저 오던 것들은 더 기다려도 안 온다. 그것들을
        # **먼저** 내보내야 화면에 시간 순서대로 쌓인다.
        _flush_chunks(st, now, keep=sid, before=True)
        buf = st._chunks[sid] = [sev, {}, now]
    buf[1][seq] = text
    buf[2] = now

    # 끝났는지 본다. 50바이트를 다 못 채운 조각이 마지막이고(PX4 는 꽉 채워야
    # 이어 보낸다), seq 0 부터 그 조각까지 빠짐없이 있어야 한다.
    #
    # ⚠️ 조각 하나만 보고 판단하면 안 된다. UDP 는 순서를 보장하지 않아
    #    꼬리(seq 1)가 먼저 도착하는 일이 있다 — 그때 바로 내보내면 예전처럼
    #    't' 한 글자만 뜬다.
    parts = buf[1]
    last = max(parts)
    if len(parts[last].encode()) < 50 and set(parts) == set(range(last + 1)):
        _emit_chunks(st, sid)


def _emit_chunks(st, sid):
    """버퍼에 모인 조각을 seq 순으로 이어붙여 내보낸다."""
    buf = st._chunks.pop(sid, None)
    if not buf:
        return
    sev, parts, _ = buf
    text = ''.join(parts[k] for k in sorted(parts))
    if text.strip():           # 조각을 다 놓쳤으면 빈 줄을 남기지 않는다
        _push_message(st, sev, text)


def _flush_chunks(st, now, keep=None, before=False):
    """끝나지 않은 재조립을 정리한다. `keep` 인 id 는 건드리지 않는다.

    `before=True` 는 새 메시지가 도착해서 부르는 경우다 — 먼저 오던 것이
    더 올 리 없으니 시간을 안 따지고 바로 내보낸다. 그래야 화면에 도착
    순서대로 쌓인다. `before=False` 는 하트비트가 부르는 주기 청소라
    `CHUNK_TIMEOUT` 을 넘긴 것만 턴다.
    """
    for sid in [k for k in st._chunks if k != keep]:
        if before or now - st._chunks[sid][2] > CHUNK_TIMEOUT:
            _emit_chunks(st, sid)


def _moved(a, b):
    """두 좌표 사이 대략 거리(m). 짧은 거리라 평면 근사로 충분하다."""
    dlat = (b[0] - a[0]) * 111320.0
    dlon = (b[1] - a[1]) * 111320.0 * math.cos(math.radians(a[0]))
    return math.hypot(dlat, dlon)


def _sniff_gps(msgs, st):
    """재생 중에도 **실기의** GPS 만 골라 `st.rec_gps` 를 갱신한다.

    재생 중에는 `handle()` 이 안 돌아 rec_gps 가 멎는다. 그 사이 실제로 arm
    하면 야외 판정이 옛 값(또는 빈 값)으로 굳어 기록이 안 열리거나 잘못 열린다.
    화면에는 아무것도 넣지 않는다 — 이 함수는 판정용 두 숫자만 만진다.
    """
    for m in msgs:
        if m.get_type() == 'GPS_RAW_INT':
            st.rec_gps['fix'] = m.fix_type
            st.rec_gps['sats'] = m.satellites_visible


def receiver(sock, st, alive=None):
    """UDP 수신 루프. 이 함수는 소켓에 쓰지 않는다.

    alive 가 주어지면 그것이 False 를 돌려주는 순간 루프를 끝낸다 — 백팩
    소켓처럼 도중에 은퇴하는 것을 위해서다.

    🔴 닫힌 소켓에서 `continue` 로 버티면 안 된다. 스레드가 소켓 객체를
       계속 붙들고 있어 **포트가 안 풀린다** — 다음에 같은 자리를 열려고 할
       때 EADDRINUSE 로 실패한다. AP 를 껐다 켰다 하면 두 번째부터 영영
       안 붙었다 (실측 2026-09-06, 200회 토글 시험에서 199회 실패).
    """
    # 송신 주소마다 파서를 따로 둔다. 한 파서에 여러 기기의 바이트를 섞어
    # 넣으면 시퀀스가 어긋나 프레임을 통째로 버린다 (기체·Pi·GCS 가 같은
    # UDP 로 들어온다).
    #
    # 주소는 포트까지 포함하므로 GCS 가 재시작할 때마다 새 항목이 생긴다.
    # 안 지우면 며칠 켜 둔 동안 조용히 쌓인다 — 마지막 수신 시각을 같이 들고
    # 오래된 것을 버린다.
    parsers = {}                    # addr -> [MAVLink, 마지막 수신 monotonic]
    last_sweep = time.monotonic()
    # 🔴 블로킹으로 두면 링크가 끊긴 순간 이 루프가 영영 멈춘다. 그러면
    #    disarm 뒤 꼬리 시간이 지나도 파일이 안 닫혀 열린 채 남는다.
    #    1초마다 깨어나 rec.tick() 을 돌린다.
    sock.settimeout(1.0)
    try:
        lport = sock.getsockname()[1]   # 어느 포트로 받았나 — 경로 구분에 쓴다
    except OSError:
        return
    while True:
        try:
            data, addr = sock.recvfrom(4096)
        except socket.timeout:
            if alive is not None and not alive():
                return
            if st.rec is not None:
                with st.lock:
                    st.rec.tick()
            continue
        except OSError:
            # 소켓이 닫혔다(은퇴) — 스레드도 같이 끝난다. 그래야 fd 가 풀린다.
            return
        if ALLOW_SRC and addr[0] not in ALLOW_SRC:
            continue
        if not data:
            continue
        kind = _link_kind(addr, lport)

        now = time.monotonic()
        ent = parsers.get(addr)
        if ent is None:
            mav = mavlink2.MAVLink(None)
            mav.robust_parsing = True
            ent = parsers[addr] = [mav, now, False]   # [파서, 마지막 수신, 다른 기체]
        else:
            ent[1] = now
        mav = ent[0]
        # 다른 기체로 판정된 송신자는 링크로도 안 친다 — 중재가 그쪽으로 넘어가면 안 된다.
        if not ent[2]:
            st.touch(addr, len(data), kind)

        # 5분 넘게 조용한 송신자의 파서는 버린다.
        if now - last_sweep > 60.0:
            last_sweep = now
            for a in [a for a, e in parsers.items() if now - e[1] > 300.0]:
                del parsers[a]
        try:
            msgs = mav.parse_buffer(data) or []
        except Exception:
            continue
        # 🔴 송신자 단위로 가른다. 기체 하트비트가 이 기체(PX4 · VTOL)가 아니면
        #    그 주소의 프레임은 화면에도 기록에도 안 넣는다 — 다른 기체 스트림이다.
        for m in msgs:
            if m.get_type() == 'HEARTBEAT' and fcport.is_vehicle(m):
                foreign = fcport.check_heartbeat(m)
                if foreign and not ent[2]:
                    print('mav_live: %s:%d 무시 — %s' % (addr[0], addr[1], foreign),
                          file=sys.stderr, flush=True)
                ent[2] = bool(foreign)
        if ent[2]:
            continue
        with st.lock:
            # 🔴 재생 중에는 들어오는 프레임을 화면에 반영하지 않는다. 섞으면
            #    과거와 현재가 한 화면에서 엎치락뒤치락한다. 기록은 계속한다 —
            #    재생을 보는 사이에도 실제 비행이 벌어질 수 있다.
            replaying = st.player is not None and st.player.frames
            # 🔴 여러 경로를 동시에 듣는다. 화면(`st.d`)에 쓰는 것은 **우선 경로
            #    하나뿐**이다 — 둘의 프레임을 같은 d 에 섞으면 갱신 주기가 다른
            #    두 링크가 서로 덮어써 고도·자세가 튄다 (갱신 주기가 다르다).
            #    아래 경로의 프레임도 버리지는 않는다: 기록기가 경로별로 따로
            #    적고(`_USB`/`_LTE`/`_ELRS`), link_seen 도 이미 찍혔으므로 우선 경로가
            #    죽는 순간 곧바로 이어받는다.
            passive = kind is not None and kind != st._active_locked()
            if not replaying and not passive:
                for m in msgs:
                    if m.get_type() == 'BAD_DATA':
                        continue
                    try:
                        handle(m, st)
                    except Exception:
                        pass      # 한 메시지가 이상해도 수집은 계속돼야 한다
            else:
                # 화면에는 안 넣더라도 arm 전환은 봐야 기록 파일이 갈린다.
                # 재생 중이든 아래 경로든 마찬가지다.
                for m in msgs:
                    if m.get_type() != 'HEARTBEAT':
                        continue
                    if m.autopilot == mavlink2.MAV_AUTOPILOT_INVALID:
                        continue
                    if fcport.check_heartbeat(m):
                        continue          # 다른 기체
                    a = bool(m.base_mode & mavlink2.MAV_MODE_FLAG_SAFETY_ARMED)
                    if st.rec is not None and a != st._rec_armed:
                        st.rec.on_arm(a)
                    st._rec_armed = a
            # handle() 뒤에 쓴다 — HEARTBEAT 이 파일을 여는 순간의 그 패킷도
            # 기록에 들어가야 arm 시점이 파일 첫 프레임이 된다.
            #
            # 🔴 야외 판정은 `st.rec_gps` 로 한다 — `st.d` 가 아니다. 재생 중에는
            #    d 가 과거 프레임의 GPS 로 덮이므로, 지난 비행을 돌려 보는 동안
            #    실내 arm 이 야외로 오인돼 파일이 열린다. rec_gps 는 실기 프레임만
            #    본다 (`handle()` 이 재생 경로에서는 안 돌고, 아래가 원본 바이트를
            #    따로 훑기 때문이다).
            if st.rec is not None:
                # 아래 경로의 프레임도 야외 판정 GPS 는 스스로 챙겨야 한다 —
                # handle() 을 안 거쳤으므로 rec_gps 가 안 채워진다.
                if replaying or passive:
                    _sniff_gps(msgs, st)
                st.rec.write(data, kind, st.rec_gps)


class Playback:
    """구워 둔 로그들. 이름으로 찾는다 — 보는 사람마다 따로 연다.

    🔴 재생 시각은 **브라우저가** 정한다. 서버는 이름 하나에 대해 "구운 비행 전체"
       를 내줄 뿐 「지금 열린 파일」을 갖지 않는다. 예전에는 서버에 세션이 하나뿐이라
       A 가 X 를 여는 사이 B 가 Y 를 열면 A 화면에 Y 가 재생됐다 (2026-10-17 검토).

    - 굽기는 일꾼 스레드 WORKERS 개가 차례로 한다. 같은 이름은 한 번만 굽는다.
      목록에 있는 이름만 받으므로 줄의 길이는 로그 수를 넘지 않는다.
    - 구운 결과는 디스크(cache_dir)에 gzip JSON 으로 남긴다. 파서가 바뀌면(지문)
      다시 굽는다. 메모리에는 최근 MEM 개만 둔다.
    """

    MEM = 3
    WORKERS = 2

    def __init__(self, cache_dir=None):
        import collections
        import queue
        self.lock = threading.Lock()
        self.ready = collections.OrderedDict()   # name -> load_flight() 결과
        self.busy = {}                           # name -> {'state': 'queued'|'loading', 'note'}
        self.err = {}                            # name -> 메시지
        self.last = None                         # 마지막으로 연 이름 — 이름 없이 묻는 옛 화면용
        self.q = queue.Queue()
        self.cache_dir = cache_dir
        self.fp = self._fingerprint()
        for _ in range(self.WORKERS):
            threading.Thread(target=self._work, daemon=True).start()

    @staticmethod
    def _fingerprint():
        import hashlib
        h = hashlib.sha1()
        for f in (os.path.join(HERE, 'playback.py'),
                  os.path.join(HERE, '..', '..', 'tools', 'qgclog', 'qgclog.py')):
            try:
                with open(f, 'rb') as fh:
                    h.update(fh.read())
            except OSError:
                h.update(f.encode())
        return h.hexdigest()[:10]

    def request(self, name, resolve):
        """name 을 굽게 한다(이미 있으면 그대로). resolve(name) 은 로컬 경로를 돌려준다."""
        with self.lock:
            self.last = name
            if name in self.ready:
                self.ready.move_to_end(name)
                return
            if name in self.busy:
                return
            self.err.pop(name, None)
            self.busy[name] = {'state': 'queued', 'note': None}
        self.q.put((name, resolve))

    def _work(self):
        while True:
            name, resolve = self.q.get()
            try:
                with self.lock:
                    self.busy[name] = {'state': 'loading', 'note': '받는 중'}
                path = resolve(name)
                with self.lock:
                    self.busy[name] = {'state': 'loading', 'note': None}
                fl = self._bake(name, path)
            except Exception as exc:
                with self.lock:
                    self.busy.pop(name, None)
                    self.err[name] = str(exc) or exc.__class__.__name__
                continue
            with self.lock:
                self.busy.pop(name, None)
                self.ready[name] = fl
                self.ready.move_to_end(name)
                while len(self.ready) > self.MEM:
                    self.ready.popitem(last=False)

    def _bake(self, name, path):
        """디스크 캐시가 있으면 읽고, 없으면 구워서 남긴다."""
        import gzip
        import playback
        cf = None
        if self.cache_dir:
            st = os.stat(path)
            safe = re.sub(r'[^\w.-]', '_', name)
            cf = os.path.join(self.cache_dir, '%s.%s.%d.%d.json.gz'
                              % (safe, self.fp, st.st_size, int(st.st_mtime)))
            try:
                with gzip.open(cf, 'rt', encoding='utf-8') as fh:
                    return json.load(fh)
            except FileNotFoundError:
                pass
            except (OSError, ValueError, EOFError) as exc:
                # 잘린 캐시(쓰다 죽음)는 EOFError 다 — 지우고 새로 굽는다. 안 지우면 그 로그는 영영 안 열린다.
                print('재생 캐시가 깨졌다, 다시 굽는다: %s (%s)' % (os.path.basename(cf), exc),
                      file=sys.stderr, flush=True)
                try:
                    os.unlink(cf)
                except OSError:
                    pass
        fl = playback.load_flight(path)
        if cf:
            try:
                os.makedirs(self.cache_dir, exist_ok=True)
                tmp = '%s.%d.tmp' % (cf, os.getpid())
                with gzip.open(tmp, 'wt', encoding='utf-8') as fh:
                    fh.write(dumps_json(fl))
                os.replace(tmp, cf)
                # 같은 로그의 옛 지문 파일은 지운다
                pre = os.path.basename(cf).split('.%s.' % self.fp)[0] + '.'
                for f in os.listdir(self.cache_dir):
                    if f.startswith(pre) and f != os.path.basename(cf) and f.endswith('.json.gz'):
                        try:
                            os.unlink(os.path.join(self.cache_dir, f))
                        except OSError:
                            pass
            except OSError as exc:
                print('재생 캐시를 못 쓴다: %s' % exc, file=sys.stderr, flush=True)
            # 디스크에 쓴 것과 같은 모양(NaN → null 등)으로 맞춘다
            fl = json.loads(dumps_json(fl))
        return fl

    def _get(self, name):
        with self.lock:
            fl = self.ready.get(name)
            if fl is not None:
                self.ready.move_to_end(name)
            return fl

    def info(self, name):
        """name 이 어디까지 왔나. 프레임은 빼고 요약만."""
        with self.lock:
            b = self.busy.get(name)
            if b:
                return {'state': 'loading', 'name': name, 'note': b['note']}
            if name in self.err:
                return {'state': 'error', 'name': name, 'error': self.err[name]}
            f = self.ready.get(name)
            if not f:
                return {'state': 'idle', 'name': name}
            return {'state': 'ready', 'name': f['name'], 'dur': f['dur'],
                    'utc': f['utc'], 't0_utc': f.get('t0_utc'), 'hz': f['hz'], 'frames': len(f['frames']),
                    'repaired': f['repaired'], 'home': f['home'],
                    'track_n': len(f['track']), 'messages_n': len(f['messages'])}

    def series(self, name):
        """차트가 쓸 전량 시계열. 화면의 `trk` 와 **같은 채널 이름**으로 낸다.

        라이브는 폴 한 번이 격자 한 칸이지만 재생은 되감을 수 있어야 하므로,
        열 때 한 번 통째로 주고 브라우저는 커서만 옮긴다.
        """
        fl = self._get(name)
        if not fl:
            return None
        frames = fl['frames']
        cols = {k: [] for k in ('alt', 'climb', 'spd', 'aspd', 'roll', 'pitch',
                                'cur', 'volt', 'vib', 'sats', 'eph',
                                'ekf_vel', 'ekf_pos', 'ekf_alt', 'ekf_mag')}
        modes = []
        last_mode = None
        for fr in frames:
            d = fr['d']
            cols['alt'].append(d.get('alt'))
            cols['climb'].append(d.get('climb'))
            cols['spd'].append(d.get('groundspeed'))
            cols['aspd'].append(d.get('airspeed'))
            cols['roll'].append(d.get('roll'))
            cols['pitch'].append(d.get('pitch'))
            cols['cur'].append(d.get('cur'))
            cols['volt'].append(d.get('volt'))
            # 화면의 `vib` 채널은 축별 최대값이다 (pushSample 과 같은 식).
            vb = d.get('vibe')
            cols['vib'].append(max(vb) if vb else None)
            cols['sats'].append(d.get('sats'))
            cols['eph'].append(d.get('eph'))
            r = d.get('ekf_ratio') or {}
            cols['ekf_vel'].append(r.get('vel'))
            cols['ekf_pos'].append(r.get('pos'))
            cols['ekf_alt'].append(r.get('alt'))
            cols['ekf_mag'].append(r.get('mag'))
            m = d.get('mode')
            if m and m != last_mode:
                modes.append({'t': fr['t'], 'name': m})
                last_mode = m
        return {'hz': fl['hz'], 'n': len(frames),
                'dur': fl['dur'], 'cols': cols, 'modes': modes,
                'messages': fl['messages']}

    def frames(self, name):
        """비행 전체를 한 번에 — 콕핏이 화면 프레임마다 격자 사이를 보간한다.

        `at()` 을 폴하면 웹 경유 왕복(0.2~0.3 s)이 격자(0.2 s)보다 길어 갱신이
        초당 2~4번, 불규칙하게 온다 — 기체가 뚝뚝 끊긴다. 키는 한 번만 싣는다.
        """
        f = self._get(name)
        if not f:
            return None
        keys = sorted({k for fr in f['frames'] for k in fr['d']})
        # t0_utc — 프레임 t=0 의 UTC epoch 초. 앱이 재생 시각으로 기내 녹화를 맞춘다
        return {'name': f['name'], 'hz': f['hz'], 'dur': f['dur'], 'home': f['home'], 't0_utc': f.get('t0_utc'), 'keys': keys,
                'rows': [[fr['d'].get(k) for k in keys] for fr in f['frames']],
                'track': f['track'], 'messages': f['messages'], 'mission': f.get('mission', []), 'rtl': f.get('rtl', [])}

    def at(self, name, ts):
        """재생 시각 ts(초) 의 상태를 라이브와 **같은 모양**으로 만든다.

        화면 코드가 라이브인지 재생인지 몰라도 되게 하는 것이 요점이다 —
        `d`·`messages`·`home` 이 전부 같은 자리에 온다.
        """
        f = self._get(name)
        if not f:
            return None
        frames = f['frames']
        if not frames:
            return None
        i = int(round(ts * f['hz']))
        i = max(0, min(len(frames) - 1, i))
        fr = frames[i]
        # 지난 메시지만 보여준다 — 아직 안 온 경고를 미리 띄우면 재생이 아니다.
        msgs = [m for m in f['messages'] if m['t'] <= fr['t']][-40:]
        # 🔴 항적도 재생 시각까지만 준다 (2026-09-10). 예전엔 빈 배열을 줬는데,
        #    그러면 화면이 라이브 세션의 항적을 지우지 않아 로그 위에 실내
        #    GPS 표류 꼬리가 파란 선으로 남았다. 되감기가 되므로 매번 처음부터
        #    (track_from=0) 통째로 준다 — 280점 수준이라 싸다.
        trk = [p for p in f['track'] if len(p) > 3 and p[3] <= fr['t']]
        return {
            'live': True,          # 화면의 프리즈 오버레이를 켜지 않는다
            'playback': True,
            'name': f['name'],
            'dur': f['dur'],
            'utc': f['utc'],
            'pos': fr['t'],
            'i': i,
            'n': len(frames),
            'seq': i,
            'age': 0,
            'packets': i,
            'link': 'LOG',
            'src': f['name'],
            'sysid': 1,
            'uptime': round(fr['t']),
            'd': fr['d'],
            'home': f['home'],
            'mission': [],
            'track_n': len(trk),
            'track_from': 0,
            'track': trk,
            'messages': msgs,
        }


class Handler(BaseHTTPRequestHandler):
    st = None
    rec_dir = None
    pb = None

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split('?')[0]
        query = self.path.split('?')[1] if '?' in self.path else ''

        # 콕핏(web/public/cockpit.html)을 이 PC 에서 바로 연다 — 웹은 (Pi5 →) LTE → 랩서버 →
        # 다시 인터넷을 거쳐 실측 1~3초 늦는다 (옛 rim3 중계 때 잰 값). 여기서 열면 FC 에서 화면까지 이 PC 안에서 끝난다.
        # 콕핏은 웹서버 이름(/api/live/state)으로 부르므로 같은 상태를 그 이름으로도 낸다.
        if path in ('/cockpit', '/cockpit/'):
            path = '/cockpit.html'
            self.path = path
        # 상태를 바꾸는 두 경로는 이 PC 의 프로그램만 부른다. 브라우저에 열린 남의 페이지가
        # <img src=…> 로 부르거나 DNS 재바인딩으로 들어오는 것을 Host 로 막는다.
        if path in ('/api/link', '/api/reset') and not _local_host(self.headers.get('Host')):
            return self._send(403, '{"error":"local only"}', 'application/json')
        if path == '/api/live/state':
            path = '/api/state'
        if path == '/api/state':
            since = 0
            # track=0 이면 항적을 아예 안 보낸다. 차트만 보는 화면(지금의
            # 라이브 페이지)이 40분 비행에서 매 폴 수백 KB 를 받지 않게 한다.
            want_track = True
            msince = None
            for kv in query.split('&'):
                if kv.startswith('msince='):
                    try:
                        msince = int(kv[7:])
                    except ValueError:
                        pass
                elif kv.startswith('since='):
                    try:
                        since = int(kv[6:])
                    except ValueError:
                        pass
                elif kv == 'track=0':
                    want_track = False
            body = dumps_json(self.st.snapshot(since, want_track, msince))
            return self._send(200, body, 'application/json; charset=utf-8')

        # 화면에 쓸 수신 경로를 고정한다. FC 로 나가는 바이트는 여전히 0 이다 —
        # 이미 듣고 있는 두 스트림 중 무엇을 그릴지만 고른다.
        if path == '/api/link':
            want = _qs(query, 'pin')
            if want in ('auto', ''):
                self.st.pin = None
            elif want in LINK_PRIORITY:
                self.st.pin = want
            else:
                return self._send(400, dumps_json(
                    {'error': 'pin 은 %s 또는 auto 여야 한다'
                              % ' / '.join(LINK_PRIORITY)}),
                    'application/json; charset=utf-8')
            return self._send(200, dumps_json(
                {'pin': self.st.pin, 'link': self.st.active_link()}),
                'application/json; charset=utf-8')

        # ── 로그 재생 ──────────────────────────────────────────────
        # 🔴 전부 GET 이다. POST 를 열지 않는다 — "HTTP 는 do_GET 만 있다" 가
        #    이 서버의 읽기 전용 보장 중 하나다 (README "No uplink: how it is guaranteed").
        #    재생은 로컬 파일을 읽을 뿐 FC 와 아무 관계가 없지만, 보장을
        #    깨뜨리지 않는 편이 검증하기 쉽다.
        if path == '/api/logs':
            # 🔴 목록의 정본은 **labserver** 다. 이 PC 의 logs/ 는 작업 사본이라
            #    여기에만 있는 로그가 생기면 그 PC 가 죽을 때 사라진다 —
            #    gram 에만 있던 20개를 9/6 에 발견했다. 재생할 때 그 파일
            #    하나만 받아 온다 (logsource.ensure_local).
            import logsource
            try:
                c = logsource.catalog(force=_qs(query, 'refresh') == '1')
            except Exception as exc:
                return self._send(200, dumps_json({'logs': [], 'error': str(exc)}),
                                  'application/json; charset=utf-8')
            return self._send(200, dumps_json(
                {'logs': c['items'], 'source': c['source'],
                 'remote': c['remote'], 'error': c['error']}),
                'application/json; charset=utf-8')

        if path.startswith('/api/playback/'):
            # 🔴 재생은 이름으로만 찾는다 — 서버에는 「지금 열린 파일」이 없다.
            #    사람마다 다른 로그를 동시에 봐도 서로 안 밟는다.
            name = _qs(query, 'name')
            if not name and path != '/api/playback/open':
                # 이름 없이 묻는 옛 화면(옛 콕핏·SHADEX 앱 사본)은 마지막으로 연 것을 본다 — 예전 동작
                name = self.pb.last
            if path == '/api/playback/close':
                return self._send(200, '{"ok":true}', 'application/json')
            if not name:
                return self._send(400, '{"error":"name 이 없다"}', 'application/json')
            jt = 'application/json; charset=utf-8'
            if path == '/api/playback/open':
                import logsource
                # 🔴 목록에 있는 파일만 연다. 이름을 그대로 경로로 쓰면
                #    ?name=../../etc/passwd 로 아무 파일이나 열린다.
                try:
                    allowed = {e['name'] for e in logsource.catalog()['items']}
                except Exception as exc:
                    return self._send(500, dumps_json({'error': str(exc)}), jt)
                if name not in allowed:
                    return self._send(404, '{"error":"그런 로그가 없다"}', 'application/json')
                # 이 PC 에 없으면 labserver 에서 받아 온다 (logsource.ensure_local).
                # 큰 로그는 수십 초 걸리므로 일꾼 스레드가 하고, 프론트는 info 를 폴한다.
                self.pb.request(name, logsource.ensure_local)
                return self._send(200, dumps_json(self.pb.info(name)), jt)
            if path == '/api/playback/info':
                return self._send(200, dumps_json(self.pb.info(name)), jt)
            if path == '/api/playback/series':
                # 차트용 전량 시계열. 재생은 되감기가 있으므로 열 때 한 번 통째로 받는다.
                body = self.pb.series(name)
            elif path == '/api/playback/frames':
                body = self.pb.frames(name)
            elif path == '/api/playback/state':
                try:
                    ts = float(_qs(query, 't') or 0.0)
                except ValueError:
                    ts = 0.0
                body = self.pb.at(name, ts)
            else:
                return self._send(404, '{"error":"not found"}', 'application/json')
            if body is None:
                return self._send(409, dumps_json(self.pb.info(name)), jt)
            return self._send(200, dumps_json(body), jt)

        # 화면에는 이걸 부르는 버튼이 없다 (지우기 버튼을 뺐다, 2026-09-05).
        # curl 로는 여전히 쓸 수 있어 남겨 둔다 — 긴 지상 테스트 뒤 차트를
        # 비우고 싶을 때 편하다.
        if path == '/api/reset':
            # 항적만 지운다. 새 비행을 같은 창에서 볼 때 쓴다. what=track 이면 FC 메시지는 남긴다 (앱의 Del 키).
            only_track = 'what=track' in query.split('&')
            with self.st.lock:
                self.st.track.clear()
                self.st.track_total = 0      # 안 되돌리면 dropped 가 음수가 된다
                self.st._last_pt = None
                if only_track:
                    return self._send(200, '{"ok":true}', 'application/json')
                self.st.messages.clear()
                self.st.msg_total = 0
                self.st._chunks.clear()
            return self._send(200, '{"ok":true}', 'application/json')

        # ── 재생 ──────────────────────────────────────────────────
        # 기록된 .tlog 를 같은 화면에 흘린다. 프론트는 /api/state 하나만
        # 보므로, 서버가 State 를 과거 값으로 채우면 그림이 그대로 나온다.
        if path == '/api/recordings':
            body = dumps_json({'dir': os.path.abspath(self.rec_dir),
                               'items': list_recordings(self.rec_dir)})
            return self._send(200, body, 'application/json; charset=utf-8')

        # ⚠️ `/api/play` 로 시작만 보면 **`/api/playback/*` 까지 삼킨다.**
        #    ulg 재생(위 /api/playback/…)과 tlog 재생이 한 서버에 같이 살므로
        #    접두사를 `/api/play/` 로 못박는다. 위 라우트가 먼저라 지금도
        #    동작은 하지만, 순서에 기대는 코드는 다음 편집에서 깨진다.
        if path == '/api/play' or path.startswith('/api/play/'):
            pl = self.st.player
            q = dict(kv.split('=', 1) for kv in query.split('&') if '=' in kv)
            act = path[len('/api/play'):].lstrip('/')
            try:
                if act == 'load':
                    name = unquote(q.get('name', ''))
                    # 🔴 경로 탈출 방지 — 파일명만 받는다.
                    if not name or '/' in name or '\\' in name or not name.endswith('.tlog'):
                        return self._send(400, '{"error":"이름이 이상하다"}',
                                          'application/json')
                    full = os.path.join(self.rec_dir, name)
                    if not os.path.isfile(full):
                        return self._send(404, '{"error":"없는 파일"}',
                                          'application/json')
                    info = pl.load(full)
                    return self._send(200, dumps_json({'ok': True, **info}),
                                      'application/json; charset=utf-8')
                if act == 'play':
                    pl.play()
                elif act == 'pause':
                    pl.pause()
                elif act == 'seek':
                    pl.seek(float(q.get('t', 0)))
                elif act == 'speed':
                    pl.set_speed(float(q.get('v', 1)))
                elif act == 'unload':
                    pl.unload()
                else:
                    return self._send(404, '{"error":"모르는 동작"}', 'application/json')
            except (ValueError, OSError) as e:
                return self._send(400, dumps_json({'error': str(e)}),
                                  'application/json; charset=utf-8')
            return self._send(200, dumps_json({'ok': True, 'play': pl.status()}),
                              'application/json; charset=utf-8')

        rel = 'index.html' if path == '/' else path.lstrip('/')
        full = os.path.normpath(os.path.join(PUBLIC, rel))
        if not full.startswith(PUBLIC):
            return self._send(403, 'no', 'text/plain')
        # 지도 타일·CSS 는 기존 뷰어(web/public)의 것을 그대로 쓴다.
        if not os.path.exists(full):
            alt = os.path.normpath(os.path.join(HERE, '..', 'public', rel))
            if alt.startswith(os.path.normpath(os.path.join(HERE, '..', 'public'))) \
                    and os.path.exists(alt):
                full = alt
        try:
            with open(full, 'rb') as f:
                body = f.read()
        except OSError:
            return self._send(404, 'not found', 'text/plain')
        ext = os.path.splitext(full)[1].lower()
        ctype = {'.html': 'text/html; charset=utf-8',
                 '.js': 'text/javascript; charset=utf-8',
                 '.css': 'text/css; charset=utf-8',
                 '.png': 'image/png', '.svg': 'image/svg+xml', '.glb': 'model/gltf-binary',
                 '.json': 'application/json', '.woff2': 'font/woff2', '.jpg': 'image/jpeg'}.get(ext, 'application/octet-stream')
        self._send(200, body, ctype)

    def log_message(self, *a):
        pass          # 접근 로그로 터미널을 덮지 않는다


def parse_listen(spec, default_port):
    """'10.0.0.100:14550' · ':14551' · '14551' → (주소, 포트)."""
    spec = spec.strip()
    if not spec:
        raise ValueError('빈 값')
    if ':' in spec:
        host, _, port = spec.rpartition(':')
        host = host or '0.0.0.0'
    else:
        # 숫자뿐이면 포트, 아니면 주소.
        if spec.isdigit():
            host, port = '0.0.0.0', spec
        else:
            host, port = spec, str(default_port)
    try:
        port = int(port)
    except ValueError:
        raise ValueError('포트가 숫자가 아니다: %r' % port)
    if not 1 <= port <= 65535:
        raise ValueError('포트 범위를 벗어났다: %d' % port)
    return (host, port)


def bind_udp(addr, port):
    """UDP 소켓 하나를 연다. 못 열면 이유를 말하고 None.

    🔴 SO_REUSEADDR 을 켜지 않는다 — mav_bridge.py 와 같은 이유다. 조용히
       포트를 나눠 가지면 커널이 패킷을 한쪽에만 주어, QGC 와 이 페이지가
       프레임을 서로 훔쳐 간다.

    여기서 죽지 않고 None 을 돌려주는 이유: 경로를 여럿 듣기 때문이다. 백팩
    AP 를 떠나면 10.0.0.x 가 사라져 EADDRNOTAVAIL 이 나는데(실측 rim3
    2026-09-05), 그것 때문에 브리지 경로까지 같이 잃으면 안 된다. 하나도
    못 열었을 때만 main() 이 죽는다.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((addr, port))
    except OSError as e:
        sock.close()
        if e.errno == errno.EADDRNOTAVAIL:
            print('%s:%d — 그 주소가 이 PC 에 없다 (AP 를 떠났나?). 건너뛴다'
                  % (addr, port), flush=True)
        elif e.errno == errno.EADDRINUSE:
            print('%s:%d — 이미 누가 쓰고 있다. 건너뛴다' % (addr, port), flush=True)
        else:
            print('%s:%d — 못 연다 (%s). 건너뛴다' % (addr, port, e), flush=True)
        return None
    return sock


# ── 백팩 자동 감지 ────────────────────────────────────────────────────
# 백팩 AP 는 켜졌다 꺼졌다 한다. 그때마다 사람이 다시 띄우지 않으려면
# **트래커가 스스로** 붙었는지 보고 소켓을 열고 닫아야 한다.
BACKPACK_IP = os.environ.get('BACKPACK_IP', '10.0.0.1')
BACKPACK_NET = '10.0.0.'          # 이 대역의 주소가 생기면 AP 에 붙은 것이다
WATCH_SEC = 3.0                   # 감시 주기
# 0 이면 백팩 자동 바인딩을 끈다 — shadex-link 가 백팩 포트를 쥐고 14552 로 넘겨 줄 때.
BACKPACK_AUTOBIND = os.environ.get('LIVE_BACKPACK_AUTOBIND', '1') != '0'


def _local_backpack_addr():
    """이 PC 에 붙은 백팩 대역(10.0.0.x) 주소. 없으면 None.

    소켓 하나로 물어본다 — `ip` 를 부르지 않는 이유는 3초마다 프로세스를
    띄우고 싶지 않아서다. UDP connect() 는 패킷을 안 보낸다(라우팅만 본다).
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((BACKPACK_IP, 9))
        ip = s.getsockname()[0]
        return ip if ip.startswith(BACKPACK_NET) else None
    except OSError:
        return None
    finally:
        s.close()


def _backpack_send_port(host, default=14550):
    """백팩이 **보내는** 포트. 우리가 들어야 할 쪽이다.

    GET /mavlink → {"ports":{"listen":14555,"send":14550}, ...}
    """
    try:
        import json as _json
        import urllib.request
        with urllib.request.urlopen('http://%s/mavlink' % host, timeout=3) as r:
            return int(_json.loads(r.read().decode())['ports']['send'])
    except Exception:
        return default


class Listeners:
    """열려 있는 UDP 소켓들을 관리한다. 백팩은 붙고 떨어지는 대로 따라간다.

    🔴 이 클래스가 있는 이유: 예전에는 소켓을 시작할 때 한 번만 열었다. 그래서
       백팩 AP 에 나중에 붙으면 트래커를 다시 띄워야 했고, 안 치면
       조용했다. 이제 감시 스레드가 3초마다 보고 알아서 연다/닫는다.

    🔴 **여는 데 실패해도 절대 죽지 않는다.** 유닛에 StartLimitBurst=3/60s 가
       걸려 있어서, 프로세스가 죽고 되살아나기를 1분에 세 번 하면 systemd 가
       영영 포기한다 — WiFi 를 껐다 켰다 하는 운용에서 언젠가 반드시 밟는다.
       그래서 실패는 다음 주기에 다시 시도할 뿐이다.
    """

    def __init__(self, st, fixed):
        self.st = st
        self.fixed = list(fixed)      # [(addr, port)] — 항상 열어 두려는 것
        self.socks = {}               # (addr, port) -> socket
        self.threads = {}             # (addr, port) -> 그 소켓의 수신 스레드
        self.lock = threading.Lock()
        self.bp_key = None            # 지금 열려 있는 백팩 소켓의 (addr, port)

    def _open(self, addr, port):
        if (addr, port) in self.socks:
            return True
        sock = bind_udp(addr, port)
        if sock is None:
            return False
        self.socks[(addr, port)] = sock
        th = threading.Thread(target=receiver, args=(sock, self.st), daemon=True)
        self.threads[(addr, port)] = th
        th.start()
        return True

    def _close(self, key):
        sock = self.socks.pop(key, None)
        th = self.threads.pop(key, None)
        if sock is None:
            return
        # 소켓을 닫으면 그 수신 스레드의 recvfrom 이 OSError 로 끝난다.
        try:
            sock.close()
        except OSError:
            pass
        # 🔴 스레드가 끝날 때까지 기다린다. 안 기다리면 그 스레드가 소켓
        #    객체를 붙들고 있는 동안 **포트가 안 풀려서**, 같은 자리를 다시
        #    열 때 EADDRINUSE 로 실패한다 — AP 를 두 번째 켤 때부터 영영
        #    안 붙는다 (실측 2026-09-06: 200회 토글 중 199회 실패).
        #    recvfrom 타임아웃이 1초라 그보다 넉넉히 준다.
        if th is not None and th.is_alive():
            th.join(timeout=2.5)
            if th.is_alive():
                print('경고: %s:%d 수신 스레드가 안 끝났다' % key,
                      file=sys.stderr, flush=True)
        print('닫음  %s:%d (백팩 AP 를 떠났다)' % key, flush=True)

    def start(self):
        """고정 소켓을 연다. 하나도 못 열면 False — main() 이 그때만 죽는다."""
        with self.lock:
            for addr, port in self.fixed:
                self._open(addr, port)
            return bool(self.socks)

    def _tick(self):
        addr = _local_backpack_addr() if BACKPACK_AUTOBIND else None
        with self.lock:
            # 고정 소켓 중 아직 못 연 것이 있으면 계속 시도한다 — 부팅 때
            # 브리지보다 먼저 떠서 포트를 놓쳤을 수 있다.
            for a, p in self.fixed:
                if (a, p) not in self.socks:
                    self._open(a, p)

            if addr is None:
                # AP 를 떠났다. 백팩 소켓은 주소가 사라졌으므로 닫는다.
                if self.bp_key is not None:
                    self._close(self.bp_key)
                    self.bp_key = None
                return

            # AP 에 붙어 있다. 이미 맞는 소켓이 열려 있으면 할 일이 없다.
            if self.bp_key is not None and self.bp_key[0] == addr:
                return
            if self.bp_key is not None:
                self._close(self.bp_key)      # 주소가 바뀌었다 (재접속)
                self.bp_key = None

        # 포트를 묻는 동안은 락을 놓는다 — HTTP 3초 타임아웃이 걸릴 수 있다.
        port = _backpack_send_port(BACKPACK_IP)
        with self.lock:
            if self.bp_key is not None:
                return
            # 고정 소켓이 이미 그 자리를 쥐고 있으면 새로 열 필요가 없다.
            if (addr, port) in self.socks:
                return
            if self._open(addr, port):
                self.bp_key = (addr, port)
                print('열림  %s:%d (백팩 AP 에 붙었다)' % (addr, port), flush=True)

    def run(self):
        last_prune = time.monotonic()
        while True:
            try:
                self._tick()
                # 하루에 한 번 오래된 기록을 치운다. 몇 달 켜 두는 것이
                # 전제이므로 시작할 때 한 번으로는 부족하다.
                if time.monotonic() - last_prune > 86400:
                    last_prune = time.monotonic()
                    if self.st.rec is not None and self.st.rec.enabled:
                        prune_recordings(self.st.rec.dir)
            except Exception as e:
                # 🔴 어떤 예외도 이 스레드를 끝내면 안 된다. 끝나면 그 뒤로
                #    백팩이 영영 안 잡히는데, 아무도 눈치채지 못한다.
                print('리스너 감시 오류(계속한다): %s' % e, file=sys.stderr, flush=True)
            time.sleep(WATCH_SEC)


def main():
    ap = argparse.ArgumentParser(description='MAVLink 실시간 트래킹 (읽기 전용)')
    ap.add_argument('--port', type=int, default=int(os.environ.get('LIVE_UDP', '14550')),
                    help='MAVLink UDP 리슨 포트 (기본 14550)')
    ap.add_argument('--http', type=int, default=int(os.environ.get('LIVE_HTTP', '4400')),
                    help='웹 페이지 포트 (기본 4400)')
    ap.add_argument('--bind', default='0.0.0.0',
                    help='UDP 바인딩 주소. 기본은 전부 — 백팩(10.0.0.x)과 '
                         '브리지(tailscale)가 서로 다른 인터페이스로 들어오기 때문이다')
    ap.add_argument('--listen', action='append', metavar='[주소:]포트',
                    default=[x for x in os.environ.get('LIVE_LISTEN', '').split(',') if x.strip()],
                    help='들을 곳. 여러 번 줄 수 있다 — USB·LTE·ELRS 를 **동시에** 듣고 '
                         '살아 있는 쪽을 쓴다 (USB → LTE → ELRS). 예: '
                         "--listen 14550 --listen 10.0.0.100:14550. "
                         '주면 --bind/--port 대신 이것을 쓴다')
    ap.add_argument('--rec-dir', default=LIVE_DIR,
                    help='실시간 기록(.tlog) 폴더. 기본은 리포의 logs/live/ '
                         '— 이 PC 안에만 쓴다')
    ap.add_argument('--no-record', action='store_true',
                    help='ARM 구간 .tlog 기록을 끈다 (기본은 켜짐)')
    args = ap.parse_args()

    st = State()
    st.rec = Recorder(args.rec_dir, enabled=not args.no_record)
    st.player = Player(st)
    if st.rec.enabled:
        prune_recordings(st.rec.dir)

    # 들을 곳을 정한다. --listen 이 있으면 그대로, 없으면 --bind/--port 하나.
    wanted = []
    for spec in (args.listen or []):
        try:
            wanted.append(parse_listen(spec, args.port))
        except ValueError as e:
            print('--listen %s: %s' % (spec, e), file=sys.stderr)
            sys.exit(2)
    if not wanted:
        wanted = [(args.bind, args.port)]
    # 같은 (주소, 포트) 를 두 번 열지 않는다 — 두 번째가 EADDRINUSE 로 죽는다.
    wanted = list(dict.fromkeys(wanted))

    lst = Listeners(st, wanted)
    # 🔴 고정 소켓이 하나라도 열렸으면 산다. 백팩은 감시 스레드가 나중에
    #    열어 주므로, 지금 AP 에 안 붙어 있다고 죽을 이유가 없다.
    if not lst.start():
        print('들을 수 있는 UDP 소켓이 하나도 없다:', file=sys.stderr)
        for addr, port in wanted:
            print('  %s:%d' % (addr, port), file=sys.stderr)
        print('이미 QGC 나 브리지가 쓰고 있다. 확인:  ss -ulnp | grep 1455',
              file=sys.stderr)
        print('다른 포트로 비켜라:  --port 14551', file=sys.stderr)
        sys.exit(1)

    socks = [(sk, a, p) for (a, p), sk in lst.socks.items()]
    threading.Thread(target=lst.run, daemon=True).start()

    Handler.st = st
    Handler.rec_dir = os.path.abspath(args.rec_dir)
    import logsource
    Handler.pb = Playback(os.environ.get('SHADE_PB_CACHE') or os.path.join(
        os.path.dirname(os.path.abspath(logsource.LOCAL_DIR)), 'cache', 'playback'))
    srv = ThreadingHTTPServer(('127.0.0.1', args.http), Handler)
    # 브라우저는 localhost 를 ::1(IPv6) 로 먼저 찾는다 — 127.0.0.1 만 들으면 「연결 거부」가 뜬다.
    # 같은 PC 안의 ::1 도 같이 듣는다 (밖으로는 여전히 안 열린다).
    try:
        class _V6(ThreadingHTTPServer):
            address_family = socket.AF_INET6
        srv6 = _V6(('::1', args.http), Handler)
        srv6.daemon_threads = True
        threading.Thread(target=srv6.serve_forever, daemon=True).start()
    except OSError:
        pass
    srv.daemon_threads = True

    for i, (_, addr, port) in enumerate(socks):
        label = 'MAVLink UDP ' if i == 0 else '            '
        print('%s %s:%-6d %s' % (label, addr, port,
                                 '(읽기 전용 — FC 로 아무것도 안 보낸다)'
                                 if i == 0 else ''))
    if BACKPACK_AUTOBIND:
        print('             백팩 AP 는 붙는 대로 알아서 연다 (%.0f초마다 확인)'
              % WATCH_SEC)
    else:
        print('             백팩 자동 바인딩 꺼짐 (LIVE_BACKPACK_AUTOBIND=0)')
    print('             여럿 들어오면 %s 를 쓴다' % ' → '.join(LINK_PRIORITY))
    print('라이브 페이지  http://127.0.0.1:%d' % args.http)
    if st.rec.enabled:
        print('기록          %s  (ARM 마다 새 .tlog)' % os.path.abspath(args.rec_dir))
    else:
        print('기록          꺼짐 (--no-record)')
    print('멈추려면 Ctrl-C')

    # systemd stop/restart 는 SIGTERM 이다 — Ctrl-C 와 같은 길(아래 finally)로 기록을 닫게 한다.
    # 안 받으면 기본 동작으로 즉사해 열린 .tlog 의 버림 판정·fsync 가 안 돈다.
    def _on_term(signum, frame):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)   # 닫는 도중 두 번째 SIGTERM 이 끊지 않게
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _on_term)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\n종료')
    finally:
        # 🔴 Ctrl-C 로 죽어도 파일을 닫는다. 안 닫으면 마지막 몇 프레임이
        #    OS 버퍼에 남은 채 사라진다.
        with st.lock:
            st.rec._close()


if __name__ == '__main__':
    main()
