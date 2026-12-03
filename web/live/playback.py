#!/usr/bin/env python3
"""로그(.ulg) → 라이브 화면과 **같은 모양**의 프레임 열.

라이브 페이지는 `mav_live.py` 가 만드는 `d` 딕셔너리 하나를 5Hz 로 긁어 그린다.
여기서는 같은 `d` 를 **로그에서** 만든다. 화면 코드는 한 줄도 안 바뀐다 —
어느 쪽에서 왔든 계기가 같은 값을 같은 이름으로 받기 때문이다.

    from playback import load_flight
    fl = load_flight('logs/2026-09-05_09_24_04.ulg')
    fl['frames'][0]     # {'t': 0.0, 'd': {...}}

🔴 **`pyulog` 를 직접 부르지 않는다.** 잘린 로그에서 조용히 멈춘다 —
   `tools/qgclog/qgclog.py` 의 `_load()` 를 거친다. 그쪽이 구독 섹션이 깨진
   파일을 형제 로그로 복구한다 (CLAUDE.md 「pyulog 를 직접 부르지 마라」).

🔴 **읽기 전용이다.** 파일을 열어 읽기만 한다. FC 와는 아무 관계가 없다 —
   재생 중에도 실시간 수신 스레드는 그대로 돈다.

## 왜 프레임을 미리 다 만드나

로그는 토픽마다 주기가 다르다 (자세 50Hz, GPS 5Hz, 배터리 5Hz). 화면은
"그 시각의 상태" 하나를 원하므로, 재생 시각마다 각 토픽에서 **그 시각 이하의
마지막 값**을 골라야 한다 — 실시간에서 마지막 수신값이 남아 있는 것과 같다.
매 요청마다 이 탐색을 하면 폴 하나가 수십 ms 를 먹으므로, 열 때 한 번에
5Hz 격자로 굽는다. 40분 비행이면 12000 프레임 — 메모리로 수십 MB 다.
"""

import bisect
import math
import os
import sys
from datetime import timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools', 'qgclog'))

# 재생 격자. 라이브 폴 주기(200ms)와 같게 잡는다 — 화면이 같은 리듬으로 움직인다.
FRAME_HZ = 5.0

# 구운 결과의 모양이 바뀌면 올린다. 캐시 지문(mav_live._fingerprint)이 이 파일을 통째로 해시하므로
# 이 숫자가 바뀌면 옛 캐시는 전부 다시 굽는다. 3 = 미션·RTL 경로 추가. 2 = t0_utc 추가 (2026-11-08, 재생 중 기내 영상 맞추기)
BAKE_VERSION = 3

# GPS 시각으로 인정하는 하한 (2001 년) — 수신 전 0·작은 값은 버린다
_UTC_MIN_US = 1e15

# 라이브의 PX4_MAIN/PX4_SUB 는 MAVLink custom_mode 용이다. 로그는 nav_state 라
# 이름 체계가 다르다. 화면에 나가는 문자열을 라이브와 **같게** 맞춘다:
# 라이브는 'AUTO.MISSION' / 'POSCTL' 처럼 쓴다.
NAV_TO_LIVE = {
    0: 'MANUAL', 1: 'ALTCTL', 2: 'POSCTL', 3: 'AUTO.MISSION', 4: 'AUTO.LOITER',
    5: 'AUTO.RTL', 6: 'AUTO.RCRECOVER', 7: 'AUTO.RTGS', 8: 'AUTO.LANDENGFAIL',
    9: 'AUTO.LANDGPSFAIL', 10: 'ACRO', 11: 'UNUSED', 12: 'DESCEND',
    13: 'TERMINATION', 14: 'OFFBOARD', 15: 'STABILIZED', 16: 'RATTITUDE',
    17: 'AUTO.TAKEOFF', 18: 'AUTO.LAND', 19: 'AUTO.FOLLOW',
    20: 'AUTO.PRECLAND', 21: 'ORBIT', 22: 'AUTO.VTOL_TAKEOFF',
}

# 라이브 mav_live.py 의 VTOL_STATE 와 **같은 문자열**이어야 한다. 화면이
# 'MC' 가 아니면 붉은 경고를 띄우므로 여기서 이름이 어긋나면 재생 내내 빨갛다.
VTOL_TO_LIVE = {0: '', 1: 'TRANSITION→FW', 2: 'TRANSITION→MC', 3: 'MC', 4: 'FW'}

_KST = timezone(timedelta(hours=9))     # _time_from_name 은 KST 로 준다

SEVERITY = ['EMERG', 'ALERT', 'CRIT', 'ERROR', 'WARN', 'NOTICE', 'INFO', 'DEBUG']


def _q_to_euler(w, x, y, z):
    """쿼터니언 → (roll, pitch, yaw) 도. 로그는 자세를 쿼터니언으로만 준다."""
    sinr = 2.0 * (w * x + y * z)
    cosr = 1.0 - 2.0 * (x * x + y * y)
    roll = math.atan2(sinr, cosr)
    sinp = 2.0 * (w * y - z * x)
    sinp = max(-1.0, min(1.0, sinp))
    pitch = math.asin(sinp)
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    yaw = math.atan2(siny, cosy)
    return math.degrees(roll), math.degrees(pitch), math.degrees(yaw) % 360


class _Track:
    """한 토픽의 시계열. 재생 시각으로 '그 이하 마지막 표본'을 찾는다.

    실시간에서 새 프레임이 안 오면 화면이 옛 값을 계속 들고 있는 것과 같은
    동작이다 — 선형 보간을 하지 않는 이유가 이것이다. 없는 값을 지어내면
    로그에 없던 중간값이 계기에 뜬다.
    """

    def __init__(self, t, cols):
        self.t = t                # 정렬된 시각 리스트 (초, arm 기준 상대)
        self.cols = cols          # {이름: 값 리스트}

    def at(self, ts):
        """ts 이하의 마지막 인덱스.

        ts 가 첫 표본보다 앞서면 **첫 표본**을 준다. arm 직후에 처음 발행되는
        토픽(vehicle_status·sensor_gps 등)이 있어서, 그러지 않으면 0초 프레임만
        모드·ARMED·고도가 통째로 비어 재생 시작이 깨진 것처럼 보인다.
        같은 비행의 첫 값이므로 없는 값을 지어내는 것이 아니다.
        """
        i = bisect.bisect_right(self.t, ts) - 1
        if i >= 0:
            return i
        return 0 if self.t else None


def _track(ulog, name, fields, t0, multi_id=None):
    """토픽 하나를 _Track 으로. 없으면 None. multi_id 를 주면 그 인스턴스만."""
    import qgclog as Q
    if multi_id is None:
        ds = Q.get(ulog, name)
    else:
        ds = next((x for x in ulog.data_list if x.name == name and x.multi_id == multi_id), None)
    if ds is None:
        return None
    data = ds.data
    t = (data['timestamp'] / 1e6 - t0).tolist()
    cols = {}
    for key, src in fields.items():
        if src in data:
            cols[key] = data[src].tolist()
    if not cols:
        return None
    return _Track(t, cols)


def _val(tr, i, key, default=None):
    if tr is None or i is None:
        return default
    col = tr.cols.get(key)
    if col is None or i >= len(col):
        return default
    v = col[i]
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return default
    return v


# 9/15 기준 MAIN 배치 — 로그에 출력 설정이 없을 때만 쓴다.
MAIN_DEFAULT = {'RB': 'output[2]', 'RF': 'output[3]', 'LB': 'output[5]', 'LF': 'output[6]',
                'CR': 'output[7]', 'AR': 'output[0]', 'AL': 'output[1]'}


def _main_map(P):
    """로그 자신의 출력 설정(PWM_MAIN_FUNCn · CA_ROTORn · CA_SV_CSn_TYPE)으로 핀을 찾는다.

    🔴 핀 배치는 날짜마다 다르다. 9/01 재배치 전 로그는 MAIN2 가 크루즈, MAIN5·8 이
    에일러론이었다 — 고정 인덱스로 읽으면 MAIN8 의 에일러론 중립 1500us 가 「크루즈 50%」
    로 뜨고, 크루즈 모터는 에일러론으로 읽힌다 (log_98, 2026-08-25 실측).
    기능 번호: 101~108 = 모터1~8(CA_ROTOR0~7), 201~208 = 서보1~8(CA_SV_CS0~7).
    로터는 AX>0.5 면 크루즈(앞으로 미는 축), 아니면 PX(앞+)·PY(오른쪽+) 부호로 LF/RF/LB/RB.
    서보는 TYPE 1 = 왼쪽 에일러론, 2 = 오른쪽 에일러론.
    """
    m = {}
    for n in range(1, 9):
        f = P.get('PWM_MAIN_FUNC%d' % n)
        if f is None:
            continue
        f, ch = int(f), 'output[%d]' % (n - 1)
        if 101 <= f <= 108:
            r = f - 101
            if P.get('CA_ROTOR%d_AX' % r, 0) > 0.5:
                m['CR'] = ch
            else:
                px, py = P.get('CA_ROTOR%d_PX' % r, 0), P.get('CA_ROTOR%d_PY' % r, 0)
                m[('L' if py < 0 else 'R') + ('F' if px > 0 else 'B')] = ch
        elif 201 <= f <= 208:
            t = P.get('CA_SV_CS%d_TYPE' % (f - 201))
            if t == 1:
                m['AL'] = ch
            elif t == 2:
                m['AR'] = ch
    return m if len(m) == len(MAIN_DEFAULT) else dict(MAIN_DEFAULT)


def _utc_offset(ulog):
    """(로그 시각 → UTC epoch 초 로 더할 값) 또는 None. GPS 의 time_utc_usec 와 그 표본의 timestamp 를 짝짓는다.

    vehicle_gps_position(5~10 Hz) 을 먼저, 없으면 sensor_gps. 짝마다 차이를 내고 중앙값을 쓴다 —
    GPS 수신 전(0)·튀는 한 표본이 값을 흔들지 않게. 파일명 시각은 초 단위에 로그 시작과 어긋나 기내 영상
    맞추기엔 거칠다 — 이쪽이 정본이다.
    """
    import qgclog as Q
    for name in ('vehicle_gps_position', 'sensor_gps'):
        ds = Q.get(ulog, name)
        if ds is None or 'time_utc_usec' not in ds.data:
            continue
        ts, tu = ds.data['timestamp'], ds.data['time_utc_usec']
        off = sorted(float(tu[k]) / 1e6 - float(ts[k]) / 1e6
                     for k in range(len(ts)) if tu[k] > _UTC_MIN_US and ts[k] > 0)
        if off:
            return off[len(off) // 2]
    return None


def _routes(items, status, home, t0, t1):
    """그 비행의 미션·RTL 경로 — navigator_mission_item(FC 가 수행한 항목)에서. (mission, rtl)

    mission = [[lat, lon, seq, cmd, 홈 기준 고도, 3], ...] (실시간 S.mission 과 같은 모양)
    rtl     = [[[lat, lon, 홈 기준 고도], ...], ...] (RTL 한 번이 한 구간)
    올린 미션 원본은 로그에 없다 — 수행하지 못한 항목은 없고, 이륙점은 실제 이륙한 자리다.
    항목은 모드가 바뀌는 순간 찍혀 vehicle_status 보다 살짝 앞설 수 있다 — 0.5초 뒤의 모드로 가른다.
    """
    if items is None or status is None or home is None or 'altitude_is_relative' not in items:
        return [], []
    ts, st = items['timestamp'] / 1e6, status['timestamp'] / 1e6
    nav, ht = status['nav_state'], home['timestamp'] / 1e6
    if not len(ts) or not len(st) or not len(ht):
        return [], []
    by_seq, rtl, prev = {}, [], None
    for i, t in enumerate(ts):
        la, lo, cmd = float(items['latitude'][i]), float(items['longitude'][i]), int(items['nav_cmd'][i])
        if not t0 - 1 <= t <= t1 + 1 or not cmd or la != la or lo != lo or (not la and not lo):
            continue
        n = int(nav[max(0, int(st.searchsorted(t + 0.5, side='right')) - 1)])
        if n not in (3, 5):
            continue
        alt = float(items['altitude'][i])
        if not items['altitude_is_relative'][i]:
            alt -= float(home['alt'][max(0, int(ht.searchsorted(t, side='right')) - 1)])
        if alt != alt:
            continue
        p = [round(la, 7), round(lo, 7), round(alt, 1)]
        if n == 3:
            # 번호마다 진짜 명령 하나 — 이륙 뒤·착륙 앞에 FC 가 끼우는 WAYPOINT(16)는 뺀다
            q = int(items['sequence_current'][i])
            if q not in by_seq or (by_seq[q][3] == 16 and cmd != 16):
                by_seq[q] = [p[0], p[1], q, cmd, p[2], 3]
            continue
        i0 = int(st.searchsorted(prev)) if prev is not None else 0
        if prev is None or (nav[i0:int(st.searchsorted(t + 0.5, side='right'))] != 5).any():
            rtl.append([])
        prev = t
        last = rtl[-1][-1] if rtl[-1] else None
        if not last or abs(last[0] - p[0]) > 2e-6 or abs(last[1] - p[1]) > 2e-6 or abs(last[2] - p[2]) > 0.5:
            rtl[-1].append(p)
    return [by_seq[q] for q in sorted(by_seq)], rtl


def load_flight(path):
    """로그 하나를 프레임 열로 굽는다.

    반환: {'name','path','dur','utc','t0_utc','t0_src','frames':[{'t','d'},...],'messages':[...],
           'home':[lat,lon] 또는 None, 'track':[[lat,lon,alt],...]}
    """
    import qgclog as Q

    ulog, repaired = Q._load(path)
    if not ulog.data_list:
        raise Q.LogUnreadable('디코딩할 토픽이 없다.')

    # ── 구간 정하기 ────────────────────────────────────────────────
    # arm 구간이 있으면 그것을, 없으면(지상 로그) 로그 전체를 쓴다.
    # `analyse()` 는 지상 로그를 거부하지만, 재생은 지상 테스트도 보고 싶다.
    armed = Q.get(ulog, 'actuator_armed')
    t0 = t1 = None
    if armed is not None:
        ta = armed.data['timestamp'] / 1e6
        isa = armed.data['armed'].astype(bool)
        if isa.any():
            t0, t1 = float(ta[isa][0]), float(ta[isa][-1])
    if t0 is None:
        # 지상 로그 — 아무 토픽이나 잡아 전체 구간을 쓴다.
        spans = [(d.data['timestamp'][0] / 1e6, d.data['timestamp'][-1] / 1e6)
                 for d in ulog.data_list if len(d.data['timestamp'])]
        if not spans:
            raise Q.LogUnreadable('표본이 없다.')
        t0 = float(min(s for s, _ in spans))
        t1 = float(max(e for _, e in spans))

    dur = max(0.0, t1 - t0)

    # ── 토픽 → 트랙 ────────────────────────────────────────────────
    gpos = _track(ulog, 'vehicle_global_position',
                  {'lat': 'lat', 'lon': 'lon', 'alt': 'alt', 'eph': 'eph'}, t0)
    lpos = _track(ulog, 'vehicle_local_position',
                  {'vx': 'vx', 'vy': 'vy', 'vz': 'vz', 'z': 'z',
                   'heading': 'heading', 'ref_alt': 'ref_alt'}, t0)
    att = _track(ulog, 'vehicle_attitude',
                 {'q0': 'q[0]', 'q1': 'q[1]', 'q2': 'q[2]', 'q3': 'q[3]'}, t0)
    # KILL — 라이브는 HEARTBEAT.system_status 8(FLIGHT_TERMINATION)로 받는다. PX4 가 그 값을
    # 내는 조건(actuator_armed 의 kill·termination·lockdown)을 로그에서 그대로 본다.
    kill = _track(ulog, 'actuator_armed', {'k': 'kill', 't': 'termination', 'l': 'lockdown'}, t0)
    status = _track(ulog, 'vehicle_status',
                    {'nav': 'nav_state', 'arming': 'arming_state',
                     'failsafe': 'failsafe', 'ui': 'nav_state_user_intention'}, t0)
    batt = _track(ulog, 'battery_status',
                  {'v': 'voltage_v', 'i': 'current_a', 'rem': 'remaining',
                   'mah': 'discharged_mah', 'cells': 'cell_count'}, t0)
    gps = _track(ulog, 'sensor_gps',
                 {'fix': 'fix_type', 'sats': 'satellites_used', 'eph': 'eph'}, t0)
    # EKF 혁신 검사 비율. 1.0 을 넘으면 그 센서가 깨지고 있다는 뜻이다
    # (분산이 아니다 — mav_live.py 의 같은 주석 참조).
    # ⚠️ 자기(mag)는 펌웨어에 따라 이름이 다르다. 이 기체 로그(v1.17)는
    #    `mag_test_ratio` 가 없고 `hdg_test_ratio` 를 준다 — 둘 다 받아 둔다.
    est = _track(ulog, 'estimator_status',
                 {'vel': 'vel_test_ratio', 'pos': 'pos_test_ratio',
                  'hgt': 'hgt_test_ratio', 'mag': 'mag_test_ratio',
                  'hdg': 'hdg_test_ratio', 'acc': 'pos_horiz_accuracy'}, t0)
    land = _track(ulog, 'vehicle_land_detected', {'landed': 'landed'}, t0)
    vtol = _track(ulog, 'vtol_vehicle_status', {'st': 'vehicle_vtol_state'}, t0)
    aspd = _track(ulog, 'airspeed_validated',
                  {'a': 'calibrated_airspeed_m_s'}, t0)

    # 모터. **actuator_outputs**(PWM us)를 쓴다 — `mav_live.py` 가 실시간에
    # SERVO_OUTPUT_RAW 를 쓰는 것과 같은 값이라 두 화면의 % 가 정확히 맞는다.
    #
    # 🔴 actuator_motors(control[], 0~1 정규화)를 쓰면 안 된다. 이 기체 로그에서
    #    control[0] 은 4292 표본 중 2개만 유효하고 control[3] 은 1e19 같은 쓰레기가
    #    섞여 있다 (실측 2026-09-05). 그대로 그리면 좌전 모터가 통째로 비거나
    #    말도 안 되는 값이 뜬다.
    #
    # 🔴 인덱스는 기체 배치에 묶여 있다 — OPERATIONS.md 「출력 배치」:
    #    MAIN3/4/6/7 = VTOL 우후/우전/좌후/좌전 → output[] 은 0부터라 2,3,5,6.
    #    실시간(mav_live.py)은 MAVLink `SERVO_OUTPUT_RAW` 를 읽는데 그쪽 필드는
    #    servo1_raw 부터라 **1 부터** 세어 3,4,6,7 이다. 같은 핀이고 둘 다 맞다.
    #    MAIN1/2 는 에일러론 서보(로그에서 1500 고정), MAIN8 은 크루즈(1000 고정).
    #    서보를 추력으로 그리면 거짓말이 된다.
    mot = _track(ulog, 'actuator_outputs', _main_map(ulog.initial_parameters), t0)
    # AUX — actuator_outputs 두 번째 인스턴스. AUX1/AUX3 엘리베이터, AUX2 러더
    # (OPERATIONS.md 「출력 배치」). 9/5 로그 실측: multi_id 1 의 output[0..2] 가
    # 1500 중립이고 나머지는 0 — 이 셋만 서보다.
    aux = _track(ulog, 'actuator_outputs',
                 {'E1': 'output[0]', 'R': 'output[1]', 'E2': 'output[2]'}, t0, multi_id=1)

    # 진동. 라이브는 MAVLink `VIBRATION`(x/y/z) 을 받지만 로그에는 그 토픽이
    # 없고 **`vehicle_imu_status`** 에 들어 있다 — `accel_vibration_metric`
    # 하나로 온다 (축별이 아니다).
    #
    # ⚠️ 화면의 진동 차트는 `Math.max(...d.vibe)` 를 쓰므로 리스트여야 한다.
    #    축별 값이 없으니 한 칸짜리 리스트로 넣는다 — 없는 축을 지어내지 않는다.
    #    `qgclog.py` 의 진동 분석도 같은 필드를 쓴다 (VIB_WARN=10 / VIB_BAD=30).
    imu = _track(ulog, 'vehicle_imu_status',
                 {'vib': 'accel_vibration_metric', 'gvib': 'gyro_vibration_metric',
                  'c0': 'accel_clipping[0]', 'c1': 'accel_clipping[1]',
                  'c2': 'accel_clipping[2]'}, t0)
    # 조종기 입력 — 라이브 RC_CHANNELS 의 `rc_chan` 과 같은 모양(PWM 리스트). 콕핏 스틱 그림이 CH1~4 를 쓴다.
    rc = _track(ulog, 'input_rc', {'c%d' % k: 'values[%d]' % k for k in range(4)}, t0)

    # ── 홈 위치 ────────────────────────────────────────────────────
    # 🔴 home_position 은 비행 중에도 다시 찍힌다 (log_363: 5번, 마지막은 착지 뒤).
    #    마지막 값을 쓰면 H 가 **착지한 자리**에 선다 — 이륙 자리와 5 m 어긋났다.
    #    이륙 순간(처음 landed=0)에 유효하던 값을 쓴다. 상대고도 기준(href)도 같은 값.
    home = None
    href = None
    href_t = []                    # [(로그 시각, 홈 고도)] — 프레임마다 그때의 홈으로 상대고도를 낸다
    hp = Q.get(ulog, 'home_position')
    if hp is not None and len(hp.data['timestamp']):
        th = hp.data['timestamp'] / 1e6
        ok = [k for k in range(len(th)) if 0 < th[k] < 1e9]     # 음수가 넘친 쓰레기 시각은 뺀다
        ld = Q.get(ulog, 'vehicle_land_detected')
        t_to = None
        if ld is not None:
            air = [k for k in range(len(ld.data['landed'])) if not ld.data['landed'][k]]
            if air:
                t_to = float(ld.data['timestamp'][air[0]]) / 1e6
        pick = [k for k in ok if t_to is None or th[k] <= t_to + 1.0]
        k = pick[-1] if pick else (ok[0] if ok else len(th) - 1)
        try:
            home = [round(float(hp.data['lat'][k]), 7), round(float(hp.data['lon'][k]), 7)]
        except (KeyError, IndexError):
            home = None
        if 'alt' in hp.data:
            href = float(hp.data['alt'][k])
            # 🔴 상대고도는 그 시각에 유효하던 홈 고도로 뺀다 (2026-11-07). FC 의 relative_alt 와 같은 방식이다 —
            #    FC 는 지상에 있는 동안 홈 고도를 계속 고친다(GPS 고도 흐름, log_513 에서 39.6 → 37.9 m).
            #    이륙 직전 값 하나로 빼면 재생이 땅 위에서 −1.2 m 로 시작해 −2.7 m 로 끝났다.
            href_t = sorted((float(th[j]) - t0, float(hp.data['alt'][j])) for j in ok)

    # ── STATUSTEXT ─────────────────────────────────────────────────
    messages = []
    for m in getattr(ulog, 'logged_messages', []) or []:
        ts = m.timestamp / 1e6 - t0
        if ts < -1 or ts > dur + 1:
            continue
        lvl = getattr(m, 'log_level', 6)
        # pyulog 는 syslog 레벨을 문자 코드로 준다 ('6' 등) — 숫자로 맞춘다.
        if isinstance(lvl, str):
            lvl = ord(lvl) - ord('0') if lvl.isdigit() else 6
        elif isinstance(lvl, int) and lvl >= ord('0'):
            lvl -= ord('0')       # 정수로 올 때도 문자 코드다 (54 = '6' = INFO) — 안 빼면 전부 '?' 가 된다
        messages.append({'t': round(ts, 1),
                         'sev': SEVERITY[lvl] if 0 <= lvl < len(SEVERITY) else '?',
                         'text': m.message.strip()})
    messages.sort(key=lambda x: x['t'])

    # ── 프레임 굽기 ────────────────────────────────────────────────
    href_ts = [x[0] for x in href_t]
    n = int(dur * FRAME_HZ) + 1
    frames = []
    track = []
    last_pt = None

    for k in range(n):
        ts = k / FRAME_HZ
        d = {}

        i = gpos.at(ts) if gpos else None
        if i is not None:
            lat = _val(gpos, i, 'lat')
            lon = _val(gpos, i, 'lon')
            alt = _val(gpos, i, 'alt')
            if href_t:
                href = href_t[max(bisect.bisect_right(href_ts, ts) - 1, 0)][1]
            if lat is not None and lon is not None and (lat or lon):
                d['lat'], d['lon'] = lat, lon
                pt = [round(lat, 7), round(lon, 7),
                      round((alt - href) if (alt is not None and href is not None) else 0.0, 1)]
                if last_pt is None or _moved(last_pt, pt) > 0.4:
                    # 네 번째 항목은 로그 시각(초). at(t) 가 여기까지만 잘라 보내고,
                    # 화면은 이 값으로 시간 창을 자른다 — 라이브의 unix 초와 같은 자리다.
                    pt.append(round(ts, 1))
                    track.append(pt)
                    last_pt = pt
            if alt is not None:
                d['alt_msl'] = round(alt, 2)
                # 홈 기준 상대고도 — 라이브의 `alt` 와 같은 의미여야 한다.
                if href is not None:
                    d['alt'] = round(alt - href, 2)
            e = _val(gpos, i, 'eph')
            if e is not None:
                d['eph'] = round(e, 2)

        i = lpos.at(ts) if lpos else None
        if i is not None:
            vx = _val(lpos, i, 'vx')
            vy = _val(lpos, i, 'vy')
            vz = _val(lpos, i, 'vz')
            if vx is not None and vy is not None:
                d['vx'], d['vy'] = round(vx, 2), round(vy, 2)
                d['groundspeed'] = round(math.hypot(vx, vy), 2)
            if vz is not None:
                d['vz'] = round(vz, 2)
                d['climb'] = round(-vz, 2)
            hd = _val(lpos, i, 'heading')
            if hd is not None:
                d['hdg'] = round(math.degrees(hd) % 360, 1)
            # global_position 이 없을 때만 지역 z 로 고도를 채운다 (z 는 아래가 +).
            if 'alt' not in d:
                z = _val(lpos, i, 'z')
                if z is not None:
                    d['alt'] = round(-z, 2)

        i = att.at(ts) if att else None
        if i is not None:
            q = [_val(att, i, 'q%d' % j) for j in range(4)]
            if all(v is not None for v in q):
                r, p, y = _q_to_euler(*q)
                d['roll'], d['pitch'], d['yaw'] = round(r, 2), round(p, 2), round(y, 1)
                d.setdefault('hdg', d['yaw'])

        i = status.at(ts) if status else None
        if i is not None:
            nav = _val(status, i, 'nav')
            if nav is not None:
                d['mode'] = NAV_TO_LIVE.get(int(nav), 'NAV%d' % int(nav))
            arming = _val(status, i, 'arming')
            # PX4 arming_state: 1=DISARMED 2=ARMED (v1.14+)
            if arming is not None:
                d['armed'] = int(arming) == 2
            fs = _val(status, i, 'failsafe')
            if fs is not None:
                d['failsafe'] = bool(fs)
            # RTL 이 FC 판단(페일세이프·다른 모드에서 넘어감)인지 조종사 선택인지.
            # 조종사가 고른 모드(user_intention)가 RTL 이 아니면 FC 가 건 것이다.
            if nav is not None and int(nav) == 5:
                ui = _val(status, i, 'ui')
                d['rtl_auto'] = bool(fs) or (ui is not None and int(ui) != 5)
        i = kill.at(ts) if kill else None
        if i is not None and any(_val(kill, i, k) for k in ('k', 't', 'l')):
            d['system_status'] = 8

        i = batt.at(ts) if batt else None
        if i is not None:
            v = _val(batt, i, 'v')
            if v is not None:
                d['volt'] = round(v, 2)
            cur = _val(batt, i, 'i')
            if cur is not None:
                d['cur'] = round(cur, 2)
            rem = _val(batt, i, 'rem')
            if rem is not None:
                d['batt_pct'] = round(rem * 100)
            mah = _val(batt, i, 'mah')
            if mah is not None:
                d['mah'] = round(mah)

        i = gps.at(ts) if gps else None
        if i is not None:
            fx = _val(gps, i, 'fix')
            if fx is not None:
                d['fix'] = int(fx)
            sa = _val(gps, i, 'sats')
            if sa is not None:
                d['sats'] = int(sa)
            if 'eph' not in d:
                e = _val(gps, i, 'eph')
                if e is not None:
                    d['eph'] = round(e, 2)

        i = est.at(ts) if est else None
        if i is not None:
            ratio = {}
            for key, col in (('vel', 'vel'), ('pos', 'pos'), ('alt', 'hgt'),
                             ('mag', 'mag'), ('mag', 'hdg')):
                if key in ratio:
                    continue                  # mag 는 먼저 잡힌 쪽을 쓴다
                v = _val(est, i, col)
                if v is not None:
                    ratio[key] = round(v, 2)
            if ratio:
                d['ekf_ratio'] = ratio
            acc = _val(est, i, 'acc')
            if acc is not None:
                d['eph_ekf'] = round(acc, 2)

        i = land.at(ts) if land else None
        if i is not None:
            lv = _val(land, i, 'landed')
            if lv is not None:
                d['landed'] = 1 if lv else 2      # 라이브와 같게 1=지상 2=공중

        i = vtol.at(ts) if vtol else None
        if i is not None:
            v = _val(vtol, i, 'st')
            if v is not None:
                d['vtol'] = VTOL_TO_LIVE.get(int(v), '')

        i = aspd.at(ts) if aspd else None
        if i is not None:
            a = _val(aspd, i, 'a')
            if a is not None:
                d['airspeed'] = round(a, 2)

        i = imu.at(ts) if imu else None
        if i is not None:
            v = _val(imu, i, 'vib')
            if v is not None:
                # 한 칸짜리 리스트 — 축별 값이 로그에 없다. 화면은 max() 를 쓴다.
                d['vibe'] = [round(v, 2)]
            g = _val(imu, i, 'gvib')
            if g is not None:
                d['gyro_vibe'] = round(g, 4)
            clip = 0
            for c in ('c0', 'c1', 'c2'):
                cv = _val(imu, i, c)
                if cv is not None:
                    clip += int(cv)
            d['clip'] = clip

        i = mot.at(ts) if mot else None
        if i is not None:
            # PWM us → %. `mav_live.py` 와 **같은 식**이다: 1000~2000us 를 0~100%,
            # 900 미만(안 도는 채널)은 None. 두 화면이 같은 숫자를 보여야 한다.
            out = {}
            for name in ('LF', 'RF', 'LB', 'RB'):
                v = _val(mot, i, name)
                out[name] = None if (v is None or v < 900) else \
                    round(max(0.0, min(100.0, (v - 1000.0) / 10.0)), 1)
            if any(v is not None for v in out.values()):
                d['motors'] = out
            # 크루즈(MAIN8) % 와 에일러론(MAIN1/2) -1~+1 — mav_live.py 와 같은 식
            v = _val(mot, i, 'CR')
            d['cruise'] = None if (v is None or v < 900) else \
                round(max(0.0, min(100.0, (v - 1000.0) / 10.0)), 1)
            sv = {}
            for name in ('AR', 'AL'):
                v = _val(mot, i, name)
                sv[name] = None if (v is None or v < 900) else \
                    round(max(-1.0, min(1.0, (v - 1500.0) / 500.0)), 3)
            j = aux.at(ts) if aux else None
            for name in ('E1', 'R', 'E2'):
                v = _val(aux, j, name)
                sv[name] = None if (v is None or v < 900 or v > 2500) else \
                    round(max(-1.0, min(1.0, (v - 1500.0) / 500.0)), 3)
            d['servos'] = sv

        i = rc.at(ts) if rc else None
        if i is not None:
            ch = [_val(rc, i, 'c%d' % k) for k in range(4)]
            if all(v for v in ch):
                d['rc_chan'] = [int(v) for v in ch]

        frames.append({'t': round(ts, 2), 'd': d})

    pick = lambda n: (lambda x: x.data if x is not None else None)(Q.get(ulog, n))
    mission, rtl = _routes(pick('navigator_mission_item'), pick('vehicle_status'), pick('home_position'), t0, t1)

    stamp = Q._time_from_name(path)
    # t0_utc — 프레임 t=0 의 UTC epoch 초. 기내 녹화(Pi5, 시계 NTP)와 맞추는 기준.
    # GPS 시각이 없으면 파일명(KST, 초 단위)으로 — 거칠다 (t0_src='name')
    off = _utc_offset(ulog)
    if off is not None:
        t0_utc, t0_src = round(t0 + off, 3), 'gps'
    elif stamp:
        t0_utc, t0_src = round(stamp.replace(tzinfo=_KST).timestamp(), 3), 'name'
    else:
        t0_utc, t0_src = None, None
    return {
        'name': os.path.basename(path),
        'path': path,
        'dur': round(dur, 1),
        'utc': stamp.strftime('%Y-%m-%d %H:%M:%S') if stamp else None,
        't0_utc': t0_utc,
        't0_src': t0_src,
        'repaired': bool(repaired),
        'hz': FRAME_HZ,
        'frames': frames,
        'messages': messages,
        'home': home,
        'track': track,
        'mission': mission,
        'rtl': rtl,
    }


def _moved(a, b):
    """두 점 사이 거리(m). mav_live 와 같은 근사."""
    dlat = (b[0] - a[0]) * 111320.0
    dlon = (b[1] - a[1]) * 111320.0 * math.cos(math.radians(a[0]))
    return math.hypot(dlat, dlon)


def list_logs(log_dir=None):
    """재생할 수 있는 로그 목록. 최신순 — 1번이 가장 최근이다."""
    import qgclog as Q
    d = Q.find_log_dir(log_dir)
    out = []
    for p in Q.list_logs(d):
        stamp = Q._time_from_name(p)
        try:
            size = os.path.getsize(p)
        except OSError:
            size = 0
        out.append({
            'name': os.path.basename(p),
            'path': p,
            'size': size,
            'when': stamp.strftime('%Y-%m-%d %H:%M') if stamp else None,
        })
    return out


if __name__ == '__main__':
    if len(sys.argv) < 2:
        for i, e in enumerate(list_logs(), 1):
            print('%3d  %-34s %8.1fMB  %s' % (i, e['name'], e['size'] / 1e6, e['when'] or ''))
        sys.exit(0)
    fl = load_flight(sys.argv[1])
    print('%s  %.1fs  프레임 %d  메시지 %d  항적 %d'
          % (fl['name'], fl['dur'], len(fl['frames']), len(fl['messages']), len(fl['track'])))
    mid = fl['frames'][len(fl['frames']) // 2]['d']
    for k in sorted(mid):
        print('   %-12s %s' % (k, mid[k]))
