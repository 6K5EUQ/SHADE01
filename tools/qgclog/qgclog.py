#!/usr/bin/env python3
"""QGC/PX4 ULog 로그 목록·분석 도구.

  qgclog list          최근 로그를 1..N 으로 나열 (1 = 가장 최근)
  qgclog <N>           N번 로그를 분석해 리포트 출력
  qgclog <path.ulg>    경로를 직접 지정해 분석

로그 디렉토리는 --dir, 환경변수 QGC_LOG_DIR, 그리고 아래 기본 후보 순으로 찾는다.
기본은 리포의 logs/ 다 — 회수한 로그는 전부 거기로 모은다.
"""
import argparse
import contextlib
import math
import warnings
import glob
import io
import os
import re
import struct
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone

import numpy as np

# 리포의 logs/ 가 정본이다. QGC 폴더는 QGC 자신이 쓰는 곳일 뿐이고,
# 회수한 로그는 SHADE01/logs/ 로 모은다 (*.ulg 는 .gitignore 됨).
REPO_LOGS = os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "logs")

DEFAULT_DIRS = [
    REPO_LOGS,
    "~/SHADE01/logs",
    "~/SHADE01/QGroundControl/Logs",
    "~/QGroundControl/SHADE01/logs",
    "~/QGroundControl/Logs",
    "~/Documents/QGroundControl/Logs",
    "./Logs",
]

# ── 판정 임계값 ──────────────────────────────────────────────────────
# 근거는 SHADE01 문서에 기록. 기체별로 다르면 여기만 고친다.
XT90_CONT_A = 45.0        # Holybro 커넥터 정격 (연속)
XT90_PEAK_A = 90.0        # 동 순간
CELL_LOW_V = 3.5          # 6S LiPo 셀당 경고선
VIB_WARN = 10.0           # accel_vibration_metric 경고
VIB_BAD = 30.0            # 동 위험
INNOV_WARN = 1.0          # EKF innovation test ratio 정상 상한
TILT_WARN = 45.0          # 멀티로터 자세 경고 (deg) — 고정익(vtol FW) 구간은 뺀다 (2026-11-16)

# 🔴 정본은 이 펌웨어의 msg/versioned/VehicleStatus.msg 다 (2026-09-11 대조).
#    옛 표를 그대로 쓰면 조용히 틀린 이름이 나온다 — 6/7/8/9/11/16 이 통째로
#    바뀌었다. 특히 **16 은 RATTITUDE 가 아니라 FREE1** 이고, 6 은
#    AUTO_RCRECOVER 가 아니라 POSITION_SLOW 다. 실측으로 걸렸다.
NAV_STATE = {
    0: "MANUAL", 1: "ALTCTL", 2: "POSCTL", 3: "AUTO_MISSION", 4: "AUTO_LOITER",
    5: "AUTO_RTL", 6: "POSITION_SLOW", 7: "FREE5", 8: "ALTITUDE_CRUISE",
    9: "FREE3", 10: "ACRO", 11: "FREE2", 12: "DESCEND",
    13: "TERMINATION", 14: "OFFBOARD", 15: "STAB", 16: "FREE1",
    17: "AUTO_TAKEOFF", 18: "AUTO_LAND", 19: "AUTO_FOLLOW_TARGET",
    20: "AUTO_PRECLAND", 21: "ORBIT", 22: "AUTO_VTOL_TAKEOFF",
    23: "EXTERNAL1", 24: "EXTERNAL2",
}
VTOL_STATE = {0: "UNDEFINED", 1: "TRANSITION_TO_FW", 2: "TRANSITION_TO_MC",
              3: "MC", 4: "FW"}


class LogUnreadable(Exception):
    """로그를 읽을 수 없다. 호출자가 그 파일만 건너뛰게 하기 위한 신호."""


def kst(boot_us):
    """PX4 boot_time_utc_us -> KST naive datetime."""
    return (datetime.fromtimestamp(boot_us / 1e6, timezone.utc)
            + timedelta(hours=9)).replace(tzinfo=None)


def find_log_dir(explicit=None):
    if explicit:
        p = os.path.expanduser(explicit)
        if os.path.isdir(p):
            return p
        sys.exit("로그 디렉토리 없음: %s" % p)
    env = os.environ.get("QGC_LOG_DIR")
    if env:
        p = os.path.expanduser(env)
        if os.path.isdir(p):
            return p
    for cand in DEFAULT_DIRS:
        p = os.path.expanduser(cand)
        if os.path.isdir(p):
            return p
    sys.exit("로그 디렉토리를 찾지 못했다. --dir 로 지정하라.")


def list_logs(log_dir):
    """최신순 정렬. 인덱스 1 = 가장 최근.

    하위 디렉토리까지 훑는다. ku 는 로그를 날짜 폴더(`logs/2026-08-31/`)에 나눠
    두는데, 예전에는 맨 위만 봐서 21개를 통째로 못 찾고 "ULog 파일이 없다" 했다.

    정렬 기준은 파일명의 시각이다. mtime 은 회수한 순서일 뿐 비행 순서가 아니다 —
    rim3 는 mtime 이 비행과 역순이라 `qgclog 1` 이 가장 오래된 비행을 열었다.
    파일명에 시각이 없는 것만 mtime 으로 떨어뜨린다.
    """
    out = []
    for root, _dirs, names in os.walk(log_dir):
        for name in names:
            if not name.lower().endswith(".ulg"):
                continue
            full = os.path.join(root, name)
            stamp = _time_from_name(full)
            key = stamp.timestamp() if stamp else os.path.getmtime(full)
            out.append((key, full))
    out.sort(reverse=True)
    return [f for _, f in out]


def _time_from_name(path):
    """파일명에서 **KST** 시각을 뽑는다. 이름 형식마다 기준 시간대가 다르다.

    boot_time_utc_us 는 '부팅' 시각이라 같은 세션 로그가 전부 같은 값이 된다.
    파일명이 로그마다 다르므로 이쪽이 정확하다.

    두 가지 형식이 섞여 있고 **시간대가 서로 다르다**:

      `log_<n>_YYYY-M-D-H-M-S.ulg`   QGC 가 내려받으며 붙인 이름 — **로컬(KST)**
      `YYYY-MM-DD_HH_MM_SS.ulg`      FC SD 에서 그대로 가져온 이름 — **UTC**

    FC 안에서는 `/fs/microsd/log/<날짜>/<HH_MM_SS>.ulg` 로 UTC 로 저장된다
    (파일명은 UTC — KST = UTC+9). 둘을 같은 시간대로 읽으면
    같은 비행이 9시간 어긋난 두 줄로 보인다 — 실측: `2026-08-31_09_38_28.ulg` 와
    `log_129_2026-8-31-18-46-02.ulg` 는 부팅시각이 같은 **한 비행**이다.
    """
    base = os.path.basename(path)
    # QGC 형식이 먼저다. 'log_' 로 시작하는 이름 안의 날짜는 이미 로컬시각이다.
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})-(\d{1,2})-(\d{2})-(\d{2})", base)
    if m:
        try:
            return datetime(*[int(x) for x in m.groups()])
        except ValueError:
            return None
    # FC 형식 — UTC 이므로 KST 로 올린다.
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})_(\d{2})_(\d{2})_(\d{2})", base)
    if m:
        try:
            return datetime(*[int(x) for x in m.groups()]) + timedelta(hours=9)
        except ValueError:
            return None
    return None


# 손상된 로그에서는 float32 한 샘플의 비트가 뒤집혀 지수부가 튄다. 실측:
# log_182 의 z 한 샘플이 5.03e14 m 로 읽혀 최고고도가 그 값으로 찍혔다.
# z_valid 플래그로는 못 거른다 — EKF 가 낸 값이 아니라 파일이 깨진 것이라
# 플래그는 True 로 남아 있다. 물리적으로 불가능한 크기만 버린다.
# arm 직후 이만큼은 지상에 정지해 있다고 보고 지면 높이를 잡는다.
_GROUND_WINDOW_S = 1.0

_SANE_ALT_M = 10000.0
_SANE_SPEED_MS = 200.0

# 정규화된 쿼터니언의 norm 은 1 이다. 이보다 더 벗어나면 EKF 출력이 아니라
# 파일이 깨진 것으로 본다. 실측상 정상 샘플은 1에서 1e-6 도 안 벗어난다.
_QUAT_NORM_TOL = 0.1


# 로그 끝의 잘린 꼬리가 이보다 작으면 '전원 급단' 으로 본다. 실측상 급단 꼬리는
# 수십 KB 를 넘지 않는다 (2026-09-02 자 로그: 5.4K / 36K / 39K).
_TRUNCATED_TAIL_MAX = 256 * 1024


def _why_broken(path):
    """읽기 실패 원인을 구분한다. '손상' 으로 뭉뚱그리지 않는다."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return "파일 읽기 실패: %s" % exc
    if len(raw) < 16 or raw[:4] != b"ULog":
        return "ULog 헤더 아님"
    o = 16
    n = len(raw)
    while o + 3 <= n:
        ln, _ty = struct.unpack_from("<HB", raw, o)
        if o + 3 + ln > n:
            # 마지막 메시지 하나가 잘린 것과 로그 중간이 깨진 것은 전혀 다르다.
            # 전원이 갑자기 끊기면 항상 꼬리가 잘린다 — 앞의 데이터는 멀쩡하다.
            # 예전에는 이걸 '99% 지점에서 붕괴' 로 찍어 손상으로 오해하게 했다.
            tail = n - o
            if tail <= _TRUNCATED_TAIL_MAX:
                return "꼬리 %d바이트 잘림 (전원 급단) — 앞 구간은 정상" % tail
            return "데이터 깨짐 — %.0f%% 지점에서 메시지 구조 붕괴" % (o / n * 100)
        o += 3 + ln
    if not _subscription_block(raw):
        return "구독 섹션 유실 — 같은 포맷의 정상 로그가 없어 복구 불가"
    return "구조는 온전하나 pyulog 가 해석 실패"


def _agl(z_up, t_rel=None):
    """arm 시점을 0 으로 잡은 상대고도. z_up 은 이미 위가 양수여야 한다.

    `vehicle_local_position` 의 z 는 EKF 원점 기준이라 이륙 지점과 다르다.
    그대로 쓰면 지상에 있던 로그가 -7.0 m 로 찍혀 "떴는지" 를 눈으로 못 가른다.
    arm 직후 기체는 지상에 정지해 있으므로 그 구간의 중앙값이 지면이다.
    첫 샘플 하나만 쓰면 노이즈를 그대로 기준으로 삼게 되므로 중앙값을 쓴다
    (실측: 둘 차이는 0.05 m 안쪽이지만 중앙값이 튐에 강하다).

    t_rel 은 arm 기준 상대초. 없으면 앞쪽 표본 일부를 지면으로 본다.
    """
    if z_up is None or len(z_up) == 0:
        return None
    if t_rel is not None and len(t_rel) == len(z_up):
        ground = z_up[t_rel <= _GROUND_WINDOW_S]
    else:
        ground = z_up[:max(1, len(z_up) // 20)]
    if len(ground) == 0:
        ground = z_up[:1]
    return z_up - np.median(ground)


def _pad(text, width, right=False):
    """표시폭 기준으로 채운다. %-Ns 는 한글을 1칸으로 세어 표가 어긋난다."""
    text = str(text)
    shown = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    fill = " " * max(0, width - shown)
    return fill + text if right else text + fill


def _log_level(msg):
    """FC 로그 메시지의 심각도를 syslog 등급(0=EMERGENCY … 7=DEBUG)으로 돌린다.

    pyulog 가 주는 `log_level` 은 등급 숫자가 아니라 그 숫자의 ASCII 바이트다
    ('0'=48 … '7'=55). 이미 등급인 값도 방어적으로 그대로 통과시킨다.
    """
    lv = msg.log_level
    return lv - 48 if 48 <= lv <= 55 else lv


def _sane(arr, limit):
    """물리적으로 불가능한 크기의 샘플을 버린다. 전부 버려지면 None."""
    if arr is None or len(arr) == 0:
        return None
    kept = arr[np.isfinite(arr) & (np.abs(arr) <= limit)]
    return kept if len(kept) else None


def quick_scan(path):
    """목록 표시용 최소 정보. 전체 파싱 없이 빠르게.

    analyse() 와 같은 패치를 반드시 먼저 건다. 예전에는 여기서만 순정 pyulog 를
    써서, analyse() 로는 멀쩡히 읽히는 로그가 목록에서는 '파싱 실패' 로 찍혔다.
    """
    from pyulog import ULog
    _patch_pyulog()
    # pyulog 는 미구독 메시지 id 를 stdout 으로 경고한다. 표가 깨지므로 삼킨다.
    info = {"size_mb": os.path.getsize(path) / 1e6,
            "utc": _time_from_name(path)}
    wanted = ["actuator_armed", "vehicle_local_position"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ulog = ULog(path, message_name_filter_list=wanted)
        datasets = ulog.data_list
    except Exception:
        datasets = []
    if not datasets:
        # 구독 섹션 유실 가능성 — 복구해 본다
        repaired = _repair(path)
        if repaired:
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    ulog = ULog(repaired)
                datasets = ulog.data_list
                info["repaired"] = True
            except Exception:
                datasets = []
            finally:
                os.unlink(repaired)
    if not datasets:
        info["error"] = _why_broken(path)
        return info
    armed_s = 0.0
    t0 = t1 = None
    for dataset in datasets:
        if dataset.name != "actuator_armed":
            continue
        t = dataset.data["timestamp"] / 1e6
        armed = dataset.data["armed"].astype(bool)
        if armed.any():
            t0, t1 = t[armed][0], t[armed][-1]
            armed_s = t1 - t0
    info["armed_s"] = armed_s

    # 고도·속도. analyse() 와 같게 arm 구간으로 자르고 같은 부호 규약을 쓴다
    # (z 는 아래가 양수라 뒤집는다). 목록과 상세 리포트가 다른 값을 내면 안 된다.
    for dataset in datasets:
        if dataset.name != "vehicle_local_position" or t0 is None:
            continue
        t = dataset.data["timestamp"] / 1e6
        mask = (t >= t0) & (t <= t1)
        # arm 시점 기준 상대고도. EKF 원점 기준을 그대로 쓰면 지상 로그가
        # -7.0 m 로 찍혀 떴는지 아닌지를 표에서 읽을 수 없다.
        agl = _agl(-dataset.data["z"][mask], t[mask] - t0)
        alt = stat(_sane(agl, _SANE_ALT_M), np.max)
        spd = stat(_sane(np.hypot(dataset.data["vx"][mask],
                                  dataset.data["vy"][mask]), _SANE_SPEED_MS), np.max)
        if alt is not None:
            info["alt_max"] = alt
        if spd is not None:
            info["speed_max"] = spd
    if info.get("utc") is None:
        boot = ulog.msg_info_dict.get("boot_time_utc_us")
        if boot:
            info["utc"] = kst(boot)
    return info


def get(ulog, name):
    for dataset in ulog.data_list:
        if dataset.name == name:
            return dataset
    return None


def stat(arr, fn, default=None):
    """빈 배열이면 default. arm 구간에 그 토픽 샘플이 하나도 없으면 빈 배열이 된다.

    numpy 집계는 빈 배열에 ValueError 를 던지고, 전부 NaN 이면 float(nan) 이
    되어 리포트에 nan 이 샌다. 둘 다 여기서 막는다.
    """
    if arr is None or len(arr) == 0:
        return default
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")      # all-NaN slice 경고
        v = fn(arr)
    v = float(v)
    return default if math.isnan(v) else v


def _patch_pyulog():
    """포맷 정의를 잃은 토픽 하나 때문에 로그 전체를 버리지 않게 한다.

    ULog 정의 구간에 깨진 바이트가 있어 'A'(0x41) 로 오독되면 pyulog 는
    거기서 정의 읽기를 멈춘다(core.py `_read_file_definitions`). 그러면 뒤에
    오는 'F'(포맷) 정의가 통째로 유실되고, 나중에 그 토픽을 참조하는 시점에
    `message_formats[type_name]` 이 KeyError 로 터져 나온다.

    pyulog 는 데이터 구간의 손상을 이미 IndexError 로 처리한다 — 잡아서
    _file_corrupt 만 세우고 계속 읽는다. KeyError 를 그 IndexError 로 바꿔
    같은 복구 경로에 태운다. 결과적으로 포맷을 잃은 그 토픽만 빠지고
    나머지 토픽은 전부 살아난다.

    참고: message_name_filter_list 로는 못 피한다. _parse_format() 이
    필터 검사보다 먼저 돌기 때문이다.
    """
    from pyulog.core import ULog
    cls = ULog._MessageAddLogged
    if getattr(cls, "_shade_patched", False):
        return
    original = cls._parse_nested_type

    def lenient(self, prefix_str, type_name, message_formats):
        try:
            return original(self, prefix_str, type_name, message_formats)
        except KeyError as exc:
            raise IndexError("format missing for %s" % (exc,)) from exc

    cls._parse_nested_type = lenient

    # 두 번째 구멍 — 짧은 메시지 하나가 로그의 나머지를 통째로 날린다.
    #
    # 읽기 루프는 메시지 종류별로 파서를 부르는데, 그 파서들이 `struct.unpack` 을
    # 길이 검사 없이 호출한다. 본문이 잘려 있으면 struct.error 가 나고, 이 예외는
    # 루프 안쪽의 `except IndexError` 에 안 걸린 채 바깥의
    # `except struct.error: pass` 까지 올라간다 — 거기서 루프가 끝난다.
    # 파일에 데이터가 20MB 더 남아 있어도 그대로 버려진다.
    #
    # 실측(2026-09-01, `09_38_28.ulg` 23MB):
    #   손도 안 댔을 때   1.5MB 에서 멈춤 — DATA  6.1% (비행 27초로 보임)
    #   DATA 만 고쳤을 때  9.9MB 에서 멈춤 — DATA 42.7% (194초)
    #   전 메시지 일괄     끝까지 읽음    — DATA  100% (453초 = 실제)
    # 로그는 멀쩡했다. 3분짜리 비행이 27초로 보이던 것이 이 버그 때문이다.
    #
    # struct.error 를 IndexError 로 바꿔 pyulog 가 이미 가진 손상 처리 경로
    # (그 메시지만 버리고 계속 읽기)에 태운다. 헤더 파서는 건드리지 않는다 —
    # 거기서 나는 struct.error 는 진짜 EOF 라 루프가 끝나는 게 맞다.
    for attr in dir(ULog):
        if not attr.startswith(("_Message", "Message")) or attr == "_MessageHeader":
            continue
        mc = getattr(ULog, attr)
        if not isinstance(mc, type) or getattr(mc, "_shade_patched", False):
            continue
        for meth in ("__init__", "initialize"):
            fn = mc.__dict__.get(meth)
            if fn is None:
                continue
            def wrap(fn):
                def guarded(self, *args, **kwargs):
                    try:
                        return fn(self, *args, **kwargs)
                    except struct.error as exc:
                        raise IndexError("truncated message: %s" % (exc,)) from exc
                return guarded
            setattr(mc, meth, wrap(fn))
        mc._shade_patched = True

    # 세 번째 구멍 — 깨진 바이트가 두 번째 FLAGS_BITS 로 오독되면 로그 전체를 버린다.
    #
    # 정의 구간이 손상되면 pyulog 는 바이트를 하나씩 밀며 재동기화를 시도하는데,
    # 그 과정에서 쓰레기가 'B'(FLAGS_BITS) 로 읽히는 일이 있다. pyulog 는 이걸
    # 스스로 알아채고 'FLAGS_BITS message must be first message' 를 찍으면서도,
    # 그 난수 바이트를 incompat_flags 로 믿고 ValueError 를 던져 파일을 통째로
    # 포기한다 (core.py `_read_file_definitions`). 이 예외는 그 함수의
    # `except IndexError` 에 안 걸리고 밖으로 나간다.
    #
    # 실측(2026-09-02, `log_180_2026-9-2-17-40-46.ulg` 1.0MB): offset 164234 에서
    # incompat [225, 43, 70, 65, 49, 187, 56, 50] 로 읽혀 1MB 전체가 버려졌다.
    # 진짜 첫 FLAGS_BITS(offset 16)는 incompat 이 전부 0 인 정상값이었다.
    #
    # 첫 메시지가 아닌 FLAGS_BITS 는 정의상 가짜다. IndexError 로 바꿔 pyulog 가
    # 이미 가진 손상 처리 경로(그 메시지만 버리고 계속)에 태운다.
    fb = ULog._MessageFlagBits
    if not getattr(fb, "_shade_flagbits_patched", False):
        fb_original = fb.__init__

        def flagbits_guarded(self, data, header, *args, **kwargs):
            if header.msg_size != len(data) or len(data) < 16:
                raise IndexError("bogus FLAGS_BITS: size %s" % header.msg_size)
            compat = list(struct.unpack("<" + "B" * 8, data[0:8]))
            incompat = list(struct.unpack("<" + "B" * 8, data[8:16]))
            # 정상 로그의 incompat 은 bit0(DEFAULT_PARAMETERS) 외에는 전부 0 이다.
            if incompat[0] & ~1 or any(incompat[1:]):
                raise IndexError("bogus FLAGS_BITS: incompat %s" % incompat)
            del compat
            return fb_original(self, data, header, *args, **kwargs)

        fb.__init__ = flagbits_guarded
        fb._shade_flagbits_patched = True

    cls._shade_patched = True


def _scan_sections(raw):
    """ULog 메시지를 훑어 (타입, offset, length) 목록을 만든다."""
    out = []
    o = 16                     # 파일 헤더 16 바이트
    n = len(raw)
    while o + 3 <= n:
        ln, ty = struct.unpack_from("<HB", raw, o)
        out.append((chr(ty) if 32 <= ty < 127 else "?", o, ln))
        o += 3 + ln
    return out


def _subscription_block(raw):
    """연속된 A(구독) 메시지 덩어리를 원본 바이트 그대로 잘라낸다."""
    for kind, off, _ln in _scan_sections(raw):
        if kind != "A":
            continue
        o = off
        blk = b""
        while o + 3 <= len(raw):
            ln, ty = struct.unpack_from("<HB", raw, o)
            if chr(ty) != "A":
                break
            blk += raw[o:o + 3 + ln]
            o += 3 + ln
        return blk
    return b""


def _repair(path):
    """구독(A) 섹션이 유실된 로그를 같은 디렉토리의 정상 로그로 복구한다.

    PX4 는 로그 앞부분에 F(포맷) → P(파라미터) → A(구독) 순으로 정의를 쓴다.
    A 가 통째로 없으면 pyulog 가 D(데이터)를 어느 토픽에 넣을지 몰라 토픽 0개가 된다.
    포맷 정의(F)가 완전히 같은 로그를 찾아 A 블록만 이식하면 읽을 수 있다.

    반환: 복구된 임시 파일 경로, 또는 복구 불가 시 None.
    """
    with open(path, "rb") as fh:          # with 없이 열면 핸들이 샌다 —
        raw = fh.read()                   # 서버처럼 오래 도는 프로세스에서 쌓인다
    if _subscription_block(raw):
        return None                       # 멀쩡하다

    def formats(buf):
        """F(포맷) 정의를 이름 -> 정의문 으로. 쓰레기로 읽힌 것은 버린다.

        손상된 로그에서는 데이터 구간의 임의 바이트가 'F' 로 오독돼 가짜 포맷이
        섞인다. 그대로 두면 기증자 로그와 정의가 '다르다' 고 판정돼 복구를
        포기하게 된다 (실측: log_180 은 가짜 2개 때문에 기증자를 못 찾았다).
        토픽 이름은 ASCII 식별자이므로 그 조건으로 걸러낸다.
        """
        out = {}
        for kind, off, ln in _scan_sections(buf):
            if kind != "F":
                continue
            txt = buf[off + 3:off + 3 + ln].decode("utf-8", "replace")
            name = txt.split(":")[0]
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                continue
            out[name] = txt
        return out

    mine = formats(raw)
    donor_blk = None
    for cand in sorted(glob.glob(os.path.join(os.path.dirname(path) or ".", "*.ulg"))):
        if os.path.abspath(cand) == os.path.abspath(path):
            continue
        try:
            with open(cand, "rb") as fh:
                other = fh.read()
        except OSError:
            continue
        blk = _subscription_block(other)
        # 기증자가 내 포맷을 전부 같은 내용으로 갖고 있어야 msg_id 매핑을 믿을 수
        # 있다. 기증자에만 있는 토픽은 무해하다 — 내 D 메시지가 참조하지 않는다.
        if not blk:
            continue
        other_fmt = formats(other)
        if all(other_fmt.get(k) == v for k, v in mine.items()):
            donor_blk = blk
            break
    if not donor_blk:
        return None

    # 정의 섹션의 끝(첫 D 직전 마지막 P 뒤)에 끼워 넣는다
    insert_at = None
    for kind, off, ln in _scan_sections(raw):
        if kind == "P":
            insert_at = off + 3 + ln
        elif kind == "D":
            break
    if insert_at is None:
        return None

    fixed = tempfile.NamedTemporaryFile(suffix=".ulg", delete=False)
    fixed.write(raw[:insert_at] + donor_blk + raw[insert_at:])
    fixed.close()
    return fixed.name


def _load(path):
    """ULog 를 연다. 구독 섹션이 없으면 한 번 복구를 시도한다.

    실패하면 LogUnreadable 을 던진다 — 배치 처리에서 한 파일 때문에
    전체가 멈추지 않도록.
    """
    from pyulog import ULog
    _patch_pyulog()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ulog = ULog(path)
    except Exception as exc:
        raise LogUnreadable(_why_broken(path) or str(exc)) from exc
    if ulog.data_list:
        return ulog, False
    repaired = _repair(path)
    if not repaired:
        return ulog, False
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ulog = ULog(repaired)
    except Exception:
        return ulog, False
    finally:
        os.unlink(repaired)
    return ulog, bool(ulog.data_list)


def transitions(t, values, mapping=None):
    """값이 바뀌는 지점만 (시각, 값) 으로."""
    if values is None or len(values) == 0:
        return []
    idx = np.where(np.diff(values.astype(float)) != 0)[0]
    out = [(t[0], values[0])]
    out += [(t[i + 1], values[i + 1]) for i in idx]
    if mapping:
        out = [(ts, mapping.get(int(v), str(v))) for ts, v in out]
    return out


def analyse(path):
    ulog, repaired = _load(path)
    rep = {"path": path, "findings": [], "good": [], "todo": [], "repaired": repaired,
           "corrupt": bool(getattr(ulog, "file_corrupt", False))}

    # ── 비행 구간 ────────────────────────────────────────────────
    armed = get(ulog, "actuator_armed")
    if armed is None:
        raise LogUnreadable("actuator_armed 토픽이 없다. 로그가 손상됐을 수 있다.")
    t_arm = armed.data["timestamp"] / 1e6
    is_armed = armed.data["armed"].astype(bool)
    if not is_armed.any():
        raise LogUnreadable("arm 된 구간이 없다 (지상 로그).")
    t0, t1 = t_arm[is_armed][0], t_arm[is_armed][-1]
    rep["t0"], rep["t1"] = t0, t1
    rep["duration"] = t1 - t0

    boot = ulog.msg_info_dict.get("boot_time_utc_us")
    rep["utc"] = kst(boot) if boot else None
    rep["hw"] = ulog.msg_info_dict.get("ver_hw", "?")
    rep["sw"] = ulog.msg_info_dict.get("ver_sw", "?")[:12]

    def window(dataset):
        """arm 구간으로 자른 (t, mask)."""
        t = dataset.data["timestamp"] / 1e6
        return t, (t >= t0) & (t <= t1)

    # ── 비행 모드 ────────────────────────────────────────────────
    status = get(ulog, "vehicle_status")
    if status is not None:
        t, mask = window(status)
        rep["nav"] = transitions(t[mask], status.data["nav_state"][mask], NAV_STATE)

    vtol = get(ulog, "vtol_vehicle_status")
    if vtol is not None and "vehicle_vtol_state" in vtol.data:
        t, mask = window(vtol)
        rep["vtol"] = transitions(t[mask], vtol.data["vehicle_vtol_state"][mask], VTOL_STATE)

    # ── 고도·속도 ────────────────────────────────────────────────
    pos = get(ulog, "vehicle_local_position")
    if pos is not None:
        t, mask = window(pos)
        alt = _sane(_agl(-pos.data["z"][mask], t[mask] - t0), _SANE_ALT_M)
        vz = _sane(-pos.data["vz"][mask], _SANE_SPEED_MS)
        spd = _sane(np.hypot(pos.data["vx"][mask], pos.data["vy"][mask]),
                    _SANE_SPEED_MS)
        alt_max = stat(alt, np.max)
        speed_max = stat(spd, np.max)
        # print_report 가 alt_max 로 게이트를 열고 speed_max 를 무조건 읽는다.
        # 둘은 같이 있거나 같이 없어야 한다.
        if alt_max is not None and speed_max is not None:
            rep["alt_max"] = alt_max
            rep["speed_max"] = speed_max
        rep["climb_max"] = stat(vz, np.max, 0.0)
        rep["descent_max"] = stat(vz, np.min, 0.0)

    # ── 배터리 ───────────────────────────────────────────────────
    batt = get(ulog, "battery_status")
    if batt is not None:
        t, mask = window(batt)
        volt = batt.data["voltage_v"][mask]
        cur = batt.data["current_a"][mask]
        cells = int(stat(batt.data.get("cell_count", [6]), np.nanmax, 6)) or 6
        v_min = stat(volt, np.min)
        v_max = stat(volt, np.max)
        # v_min 게이트가 열리면 print_report 가 형제 6개를 무조건 읽는다.
        if v_min is not None and v_max is not None:
            rep["v_min"], rep["v_max"] = v_min, v_max
            rep["cell_min"] = v_min / cells
            rep["cur_max"] = stat(cur, np.max, 0.0)
            rep["cur_mean"] = stat(cur, np.mean, 0.0)
        # discharged_mah 는 FC 부팅 후 누적치다. 이 비행분만 보려면 증가분을 써야 한다.
        dis = batt.data.get("discharged_mah")
        if dis is not None and mask.any():
            win = dis[mask]
            win = win[np.isfinite(win)]
            rep["mah"] = float(win[-1] - win[0]) if len(win) else 0.0
            rep["mah_total"] = float(win[-1]) if len(win) else 0.0
        else:
            rep["mah"] = 0.0
        rep["sag"] = stat(volt, np.max, 0.0) - stat(volt, np.min, 0.0)

        for thresh in (XT90_CONT_A, 60.0, XT90_PEAK_A):
            over = cur > thresh
            if not over.any():
                continue
            edge = np.diff(np.concatenate(([0], over.astype(int), [0])))
            starts = np.where(edge == 1)[0]
            ends = np.where(edge == -1)[0]
            tw = t[mask]
            durs = [tw[min(e, len(tw) - 1)] - tw[s] for s, e in zip(starts, ends)]
            rep.setdefault("over", []).append(
                (thresh, len(starts), float(sum(durs)), float(max(durs))))

        if rep.get("cur_max", 0.0) > XT90_CONT_A:
            rep["findings"].append(
                ("전류", "최대 %.1fA — 커넥터 연속 정격 %.0fA 초과" % (rep["cur_max"], XT90_CONT_A),
                 "비행 후 XT90 커넥터 발열 확인. 지속되면 AS150/XT120 교체"))
        if rep.get("cell_min", 99.0) < CELL_LOW_V:
            rep["findings"].append(
                ("배터리", "셀당 최저 %.2fV (경고선 %.1fV)" % (rep["cell_min"], CELL_LOW_V),
                 "부하 시 전압 강하 %.2fV. 배터리 내부저항·용량 점검" % rep["sag"]))

    # ── GPS ──────────────────────────────────────────────────────
    gps = get(ulog, "sensor_gps")
    if gps is not None:
        t, mask = window(gps)
        sats = stat(gps.data["satellites_used"][mask], np.mean)
        eph = stat(gps.data["eph"][mask], np.mean)
        epv = stat(gps.data["epv"][mask], np.mean)
        fix = stat(gps.data["fix_type"][mask], np.max)
        # sats 게이트가 열리면 eph/epv/fix 를 무조건 읽는다 — 넷은 한 묶음이다.
        if None not in (sats, eph, epv, fix):
            rep["sats"], rep["eph"], rep["epv"] = sats, eph, epv
            rep["fix"] = int(fix)
        if rep.get("sats", 0) >= 12 and rep.get("eph", 99) < 1.0:
            rep["good"].append("GPS 양호 — 위성 %.0f개, eph %.2fm" % (rep["sats"], rep["eph"]))

    # ── 진동 ─────────────────────────────────────────────────────
    imu = get(ulog, "vehicle_imu_status")
    if imu is not None:
        t, mask = window(imu)
        vib = imu.data.get("accel_vibration_metric")
        vib_mean = stat(vib[mask], np.mean) if vib is not None else None
        vib_max = stat(vib[mask], np.max) if vib is not None else None
        # vib_max 게이트가 열리면 vib_mean 을 무조건 읽는다.
        if vib_mean is not None and vib_max is not None:
            rep["vib_mean"], rep["vib_max"] = vib_mean, vib_max
            if rep["vib_max"] > VIB_BAD:
                rep["findings"].append(
                    ("진동", "accel_vibration 최대 %.1f (위험선 %.0f)" % (rep["vib_max"], VIB_BAD),
                     "프로펠러 밸런스·모터 마운트·FC 방진 점검"))
            elif rep["vib_max"] > VIB_WARN:
                rep["findings"].append(
                    ("진동", "accel_vibration 최대 %.1f (경고선 %.0f)" % (rep["vib_max"], VIB_WARN),
                     "프로펠러 밸런싱 권장. 추세 관찰"))
            else:
                rep["good"].append("진동 양호 — 최대 %.1f" % rep["vib_max"])
        clip = sum(stat(imu.data["accel_clipping[%d]" % i][mask], np.max, 0.0)
                   for i in range(3) if "accel_clipping[%d]" % i in imu.data)
        rep["clip"] = clip
        if clip > 0:
            rep["findings"].append(
                ("클리핑", "가속도계 클리핑 %d회" % clip,
                 "IMU 포화. 방진 마운트 개선 필요"))

    # ── EKF 이상 ─────────────────────────────────────────────────
    innov = get(ulog, "estimator_innovation_test_ratios")
    if innov is not None:
        t, mask = window(innov)
        bad = []
        for key, val in innov.data.items():
            if key.startswith("timestamp"):
                continue
            peak = float(np.nanmax(np.abs(val[mask]))) if val[mask].size else 0.0
            if peak > INNOV_WARN:
                bad.append((key, peak))
        rep["innov"] = sorted(bad, key=lambda x: -x[1])

    # ── 에어스피드 (VTOL 필수) ───────────────────────────────────
    asp = get(ulog, "airspeed_validated")
    if asp is not None and "true_airspeed_m_s" in asp.data:
        t, mask = window(asp)
        val = asp.data["true_airspeed_m_s"][mask]
        val = val[~np.isnan(val)]
        if val.size:
            rep["as_mean"] = stat(val, np.mean, 0.0)
            rep["as_min"] = stat(val, np.min, 0.0)
            rep["as_max"] = stat(val, np.max, 0.0)
            if rep["as_mean"] < 0:
                rep["findings"].append(
                    ("에어스피드", "평균 %.1f m/s — 음수 (물리적으로 불가)" % rep["as_mean"],
                     "피토관 튜브 역결선 또는 영점 오류. 영점은 센서 온도에 따라 흐른다 (11월 22.41) — "
                     "정지·저속 값만으로 단정하지 말고 고정익 비행 구간 GPS 대조로 판정"))

    # ── 자세 ─────────────────────────────────────────────────────
    att = get(ulog, "vehicle_attitude")
    land = get(ulog, "vehicle_land_detected")
    if att is not None:
        t, mask = window(att)
        # float64 로 올려 계산한다. float32 그대로면 깨진 샘플의 제곱이 오버플로해
        # RuntimeWarning 을 내면서 inf 가 섞인다.
        q = [att.data["q[%d]" % i][mask].astype(np.float64) for i in range(4)]
        roll = np.degrees(np.arctan2(2 * (q[0] * q[1] + q[2] * q[3]),
                                     1 - 2 * (q[1] ** 2 + q[2] ** 2)))
        pitch = np.degrees(np.arcsin(np.clip(2 * (q[0] * q[2] - q[3] * q[1]), -1, 1)))
        tw = t[mask]
        tl = land.data["timestamp"] / 1e6 if land is not None else np.empty(0)
        if tl.size:
            flying = np.interp(tw, tl, land.data["landed"].astype(float)) < 0.5
        else:
            flying = np.ones(len(tw), bool)
        # 깨진 쿼터니언 하나가 '제어 상실' 오탐을 만든다. 정규화된 쿼터니언은
        # norm 이 1 이므로 거기서 벗어난 샘플은 파일이 깨진 것이다 — EKF 가 낸
        # 값이 아니라서 다른 유효 플래그로는 안 걸린다. 고도의 5.03e14 m 와 같은 계열.
        # 실측: log_181 은 1777개 중 1개가 norm 4.25e37 이라 roll_max 가 180° 로 찍혔다.
        qnorm = np.sqrt(sum(x ** 2 for x in q))
        flying &= np.isfinite(qnorm) & (np.abs(qnorm - 1.0) < _QUAT_NORM_TOL)
        # 고정익 구간(vtol 상태 FW=4)은 뺀다 — 선회 롤이 45° 를 넘는 것은 정상이다 (2026-11-16 고정익 해금).
        # vtol 토픽이 없으면(쿼드 전용 시절 로그) 전부 멀티로터로 본다.
        if vtol is not None and "vehicle_vtol_state" in vtol.data and vtol.data["timestamp"].size:
            vt = vtol.data["timestamp"] / 1e6
            vst = vtol.data["vehicle_vtol_state"]
            flying &= vst[np.clip(np.searchsorted(vt, tw, side="right") - 1, 0, len(vt) - 1)] != 4
        if flying.any():
            rep["roll_max"] = stat(np.abs(roll[flying]), np.max, 0.0)
            rep["pitch_max"] = stat(np.abs(pitch[flying]), np.max, 0.0)
            rep["tilt_t"] = float(tw[flying][np.argmax(np.abs(roll[flying]))])
            if max(rep["roll_max"], rep["pitch_max"]) > TILT_WARN:
                rep["findings"].append(
                    # tilt_t 는 다른 시각 키(nav·msgs)와 같이 절대 로그초로 담는다.
                    # 표시할 때만 arm 기준으로 뺀다 — 이걸 빼먹어서 92초 비행이
                    # "@1263.9s" 로 나왔다.
                    ("자세", "최대 경사 roll %.0f° / pitch %.0f° @ %.1fs"
                     % (rep["roll_max"], rep["pitch_max"], rep["tilt_t"] - t0),
                     "제어 상실 의심 구간 (고정익 구간은 제외). 해당 시점 모터 출력·조종 입력 확인"))

    # ── 제어 배분 포화 ───────────────────────────────────────────
    alloc = get(ulog, "control_allocator_status")
    if alloc is not None:
        t, mask = window(alloc)
        peaks = {}
        for axis, key in enumerate(("unallocated_torque[0]", "unallocated_torque[1]",
                                    "unallocated_torque[2]", "unallocated_thrust[2]")):
            if key in alloc.data:
                peaks[key] = stat(np.abs(alloc.data[key][mask]), np.nanmax, 0.0)
        rep["alloc"] = peaks
        worst = max(peaks.values()) if peaks else 0.0
        if worst > 0.3:
            rep["findings"].append(
                ("제어 포화", "미배분 토크 최대 %.2f" % worst,
                 "모터 추력 부족 또는 기체 불균형. 무게중심·추력여유 점검"))

    # ── 자기계 간섭 ──────────────────────────────────────────────
    mag = get(ulog, "vehicle_magnetometer")
    if mag is not None and batt is not None:
        t, mask = window(mag)
        comps = [mag.data["magnetometer_ga[%d]" % i][mask] for i in range(3)]
        norm = np.sqrt(sum(c ** 2 for c in comps))
        tb, mb = window(batt)
        # np.interp 는 xp 가 비면 ValueError — 가드가 먼저 와야 한다.
        if norm.size > 10 and tb[mb].size:
            cur_i = np.interp(t[mask], tb[mb], batt.data["current_a"][mb])
            corr = float(np.corrcoef(cur_i, norm)[0, 1])
            rep["mag_corr"] = corr
            rep["mag_mean"] = stat(norm, np.mean, 0.0)
            if abs(corr) > 0.5:
                rep["findings"].append(
                    ("자기 간섭", "전류-자기장 상관 %.2f" % corr,
                     "전력선이 나침반에 간섭. GPS 마스트를 높이거나 전력선 이격"))

    # ── failsafe ────────────────────────────────────────────────
    fs = get(ulog, "failsafe_flags")
    if fs is not None:
        t, mask = window(fs)
        active = []
        for key, val in fs.data.items():
            if key == "timestamp":
                continue
            v = val[mask]
            if v.size and set(np.unique(v)).issubset({0, 1}) and v.any():
                active.append((key, stat(v, np.mean, 0.0) * 100))
        rep["failsafe"] = sorted(active, key=lambda x: -x[1])

    # ── CPU ─────────────────────────────────────────────────────
    cpu = get(ulog, "cpuload")
    if cpu is not None:
        t, mask = window(cpu)
        cpu_max = stat(cpu.data["load"][mask], np.max)
        ram_max = stat(cpu.data["ram_usage"][mask], np.max)
        # cpu_max 게이트가 열리면 ram_max 를 무조건 읽는다.
        if cpu_max is not None and ram_max is not None:
            rep["cpu_max"] = cpu_max * 100
            rep["ram_max"] = ram_max * 100
        if rep.get("cpu_max", 100) < 70:
            rep["good"].append("CPU 여유 — 최대 %.0f%%" % rep["cpu_max"])

    # ── 로그 메시지 ─────────────────────────────────────────────
    # log_level 은 syslog 등급(0~7)이 아니라 그 숫자의 **ASCII 바이트**다.
    # 54='6'(INFO), 52='4'(WARNING), 51='3'(ERROR). 그래서 `<= 4` 는 영원히 거짓이었고
    # [FC 경고] 절은 한 번도 출력된 적이 없다 — 36개 로그의 FC 메시지 358건 중
    # WARNING·ERROR 103건이 전부 조용히 빠졌다. #184 지오펜스 사건을 밝힌
    # "Geofence: approaching or outside geofence" 도 이 절에는 안 나왔다.
    rep["msgs"] = [(m.timestamp / 1e6, m.log_level_str(), m.message)
                   for m in ulog.logged_messages if _log_level(m) <= 4]
    rep["dropouts"] = (len(ulog.dropouts), sum(d.duration for d in ulog.dropouts))
    return rep


def print_report(rep):
    W = 74
    print("=" * W)
    print("비행 로그 분석  %s" % os.path.basename(rep["path"]))
    print("=" * W)
    when = rep["utc"].strftime("%Y-%m-%d %H:%M:%S KST") if rep.get("utc") else "시각 불명"
    print("  일시      %s" % when)
    # 원본이 온전하지 않았다면 숫자를 믿기 전에 먼저 알린다.
    if rep.get("repaired"):
        print("  ⚠️ 출처    구독 섹션이 유실돼 **다른 로그의 정의를 이식해** 읽었다.")
        print("            토픽 이름·필드 해석이 어긋났을 수 있다. 수치를 정본으로 쓰지 마라.")
    if rep.get("corrupt"):
        print("  ⚠️ 원본    중간에 깨진 구간이 있다 (pyulog file_corrupt).")
        print("            그 구간 샘플은 빠졌다 — 비행시간·최대값이 실제보다 작을 수 있다.")
    print("  기체      %s / PX4 %s" % (rep["hw"], rep["sw"]))
    print("  비행시간  %.0f초 (%.1f분)" % (rep["duration"], rep["duration"] / 60))
    if "alt_max" in rep:
        print("  최고고도  %.1f m   최대속도 %.1f m/s" % (rep["alt_max"], rep["speed_max"]))

    if rep.get("nav"):
        print("\n[비행 모드]")
        for ts, name in rep["nav"]:
            print("  %7.1fs  %s" % (ts - rep["t0"], name))
    if rep.get("vtol"):
        states = {name for _, name in rep["vtol"]}
        print("\n[VTOL] %s" % (" → ".join(n for _, n in rep["vtol"])
                               if len(states) > 1 else "멀티로터 모드만 (고정익 전환 없음)"))

    print("\n[배터리]")
    if "v_min" in rep:
        print("  전압    %.2f ~ %.2f V   셀당 최저 %.2f V   강하 %.2f V"
              % (rep["v_min"], rep["v_max"], rep["cell_min"], rep["sag"]))
        tot = rep.get("mah_total")
        extra = "  (부팅후 누적 %.0f)" % tot if tot and tot > rep["mah"] * 1.05 else ""
        print("  전류    평균 %.1f A   최대 %.1f A   이번비행 %.0f mAh%s"
              % (rep["cur_mean"], rep["cur_max"], rep["mah"], extra))
        for thresh, cnt, total, longest in rep.get("over", []):
            print("  >%.0fA    %d회, 누적 %.1fs, 최장 연속 %.1fs" % (thresh, cnt, total, longest))

    if "sats" in rep:
        print("\n[GPS]  위성 %.0f개  eph %.2fm  epv %.2fm  fix %d"
              % (rep["sats"], rep["eph"], rep["epv"], rep["fix"]))
    if "vib_max" in rep:
        print("[진동] 평균 %.1f  최대 %.1f  클리핑 %d회"
              % (rep["vib_mean"], rep["vib_max"], int(rep.get("clip", 0))))
    if "cpu_max" in rep:
        print("[부하] CPU 최대 %.0f%%  RAM %.0f%%" % (rep["cpu_max"], rep["ram_max"]))
    if rep.get("dropouts", (0, 0))[0]:
        print("[로그] 드롭아웃 %d회 %.0fms" % rep["dropouts"])

    if rep.get("innov"):
        print("\n[EKF 이상]  test ratio > %.1f 는 센서 불일치" % INNOV_WARN)
        for key, peak in rep["innov"][:6]:
            print("  %-28s 최대 %.2f" % (key, peak))

    if rep.get("msgs"):
        print("\n[FC 경고]")
        for ts, lvl, text in rep["msgs"][:15]:
            print("  %7.1fs [%s] %s" % (ts - rep["t0"], lvl, text))

    if rep["good"]:
        print("\n" + "-" * W)
        print("잘 된 것")
        print("-" * W)
        for line in rep["good"]:
            print("  ✅ %s" % line)

    print("\n" + "-" * W)
    print("문제 (%d건)" % len(rep["findings"]))
    print("-" * W)
    if not rep["findings"]:
        print("  자동 검출된 문제 없음")
    for i, (cat, what, fix) in enumerate(rep["findings"], 1):
        print("  %d. [%s] %s" % (i, cat, what))
        print("     → %s" % fix)

    if rep.get("failsafe"):
        print("\n[failsafe 플래그]  (지상 테스트면 정상인 것 포함)")
        for key, pct in rep["failsafe"][:8]:
            print("  %-34s %.0f%% 구간" % (key, pct))
    print("=" * W)


def main():
    ap = argparse.ArgumentParser(prog="qgclog", add_help=True)
    ap.add_argument("target", nargs="?", default="list",
                    help="'list' | 번호 | .ulg 경로")
    ap.add_argument("--dir", help="로그 디렉토리")
    ap.add_argument("-n", type=int, default=15, help="목록 개수")
    args = ap.parse_args()

    if args.target.lower().endswith(".ulg"):
        target = os.path.expanduser(args.target)
        try:
            print_report(analyse(target))
        except LogUnreadable as exc:
            sys.exit("읽을 수 없다: %s\n  %s" % (os.path.basename(target), exc))
        return

    log_dir = find_log_dir(args.dir)
    logs = list_logs(log_dir)
    if not logs:
        sys.exit("ULog 파일이 없다: %s" % log_dir)

    if args.target == "list":
        print("로그 디렉토리: %s" % log_dir)
        cols = ((4, "#"), (34, "파일"), (18, "시간(KST)"), (10, "최대고도"),
                (10, "최대속도"), (9, "비행시간"), (14, "파일크기"))
        print(" ".join(_pad(h, w) for w, h in cols))
        print("-" * (sum(w for w, _ in cols) + len(cols) - 1))
        for i, path in enumerate(logs[:args.n], 1):
            info = quick_scan(path)
            name = os.path.basename(path)[:34]
            if "error" in info:
                print("%s %s  파싱 실패: %s"
                      % (_pad(i, 4), _pad(name, 34), info["error"][:40]))
                continue
            when = info["utc"].strftime("%Y-%m-%d %H:%M") if info.get("utc") else "-"
            armed = info.get("armed_s", 0)
            flew = "%.0f초" % armed if armed else "지상"
            # 고도·속도는 vehicle_local_position 이 없으면 안 나온다. 0 으로
            # 채우면 '고도 0m 로 날았다' 로 읽히므로 '-' 로 비워 둔다.
            alt = "%.1f m" % info["alt_max"] if "alt_max" in info else "-"
            spd = "%.1f m/s" % info["speed_max"] if "speed_max" in info else "-"
            # 이식 복구본은 목록에서도 표가 나야 한다. 표시가 없으면 수치를
            # 정본으로 착각한다 — 다른 로그의 정의를 붙여 읽은 값이다.
            size = "%.1fM" % info["size_mb"]
            if info.get("repaired"):
                size += " ⚠복구"
            row = (str(i), name, when, alt, spd, flew, size)
            print(" ".join(_pad(v, w, right=(j >= 3))
                           for j, ((w, _), v) in enumerate(zip(cols, row))))
        print("\n분석: qgclog <번호>")
        return

    try:
        idx = int(args.target)
    except ValueError:
        sys.exit("번호나 'list' 또는 .ulg 경로를 넣어라: %s" % args.target)
    if not 1 <= idx <= len(logs):
        sys.exit("범위 밖이다 (1..%d)" % len(logs))
    try:
        print_report(analyse(logs[idx - 1]))
    except LogUnreadable as exc:
        sys.exit("읽을 수 없다: %s\n  %s" % (os.path.basename(logs[idx - 1]), exc))


if __name__ == "__main__":
    main()
