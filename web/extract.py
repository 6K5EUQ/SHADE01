#!/usr/bin/env python3
"""ULog 하나를 읽어 웹이 쓸 JSON 세 덩어리를 stdout 으로 낸다.

    extract.py row   <path>   목록 한 줄
    extract.py full  <path>   요약 + 시계열 (서버가 쪼개 캐시한다)

🔴 **이 파일이 유일한 파싱 경로다.** `pyulog` 를 직접 부르지 마라 — 잘린 메시지
하나에서 읽기를 포기해 23MB 로그가 27초로 보인다. 반드시 `qgclog._load()` 를 거친다.
자세한 이유: <repo>/PARSING.md.

고도는 반드시 `qgclog._agl()` 로 arm 기준 상대고도를 만든다. `z` 를 그대로 쓰면
EKF 원점 기준이라 지상 로그가 -7.0 m 로 나온다.

시계열은 **균일 격자**로 리샘플한다. 토픽마다 레이트가 달라서(자세 20Hz,
지역위치 10Hz, 배터리·스틱 5Hz, IMU 1Hz) 각자의 시간축을 그대로 보내면 지도·차트·
재생 커서가 서로 다른 인덱스를 쓰게 되고, 거기서 "고도와 위치가 한 칸씩 어긋나는"
버그가 난다. 격자 하나를 공유하면 `i = round(t * rate)` 산술 하나로 전부 정렬된다.

⚠️ 격자 값은 **보여주기용**이다. 최대/최소는 리샘플 전 원본에서 뽑아 `sum` 에 담는다
(5Hz 격자는 79.3A 같은 순간 첨두를 놓칠 수 있다).
"""

import datetime
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "qgclog"))
import qgclog  # noqa: E402


GRID_HZ = 5.0          # 배터리·스틱의 실제 레이트. 이보다 올려도 절반이 복제값이다.
GRID_MAX_PTS = 4000    # 긴 비행에서 격자가 무한정 커지지 않게. 넘으면 레이트를 낮춘다.
MAX_EVENTS = 500       # FC 메시지 상한


def coerce(o):
    """numpy·datetime 을 JSON 이 아는 타입으로. NaN/inf 는 null 로."""
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return [coerce(x) for x in o.tolist()]
    if isinstance(o, (datetime.datetime, datetime.date)):
        return o.isoformat()
    raise TypeError("직렬화 못 하는 타입: %s" % type(o).__name__)


def jsonable(o):
    """NaN/inf 를 null 로 **미리** 바꾼다. 컨테이너는 재귀로 훑는다.

    🔴 `json.dumps(default=coerce)` 만으로는 못 막는다 (2026-09-10 실측).
       `default=` 는 json 이 **모르는 타입**에만 불린다. NaN 은 그냥 float
       (numpy float 도 float 서브클래스) 이라 json 이 안다고 여기고
       `NaN` 이라는 글자를 그대로 뱉는다 — 그런데 `NaN` 은 JSON 표준에
       없어서 `JSON.parse` 가 거부한다. 파이썬끼리는 왕복이 되므로
       CLI 로 확인하면 멀쩡해 보이는 것이 이 버그를 오래 숨겼다.

       실제 사고: log_11_2026-8-21-15-52-24.ulg 이 웹에서 "읽기 실패" 로
       떴다. 파일은 멀쩡했고 파서도 성공했는데, 자기장 표준편차가 0 이라
       상관계수가 0/0 = NaN 이 되어 `"mag_corr": NaN` 이 나갔다.
       서버는 그것을 "추출기 출력이 JSON 이 아니다" 로만 보고했다.

       allow_nan=False 로 예외를 받는 길도 있지만, 그러면 값 하나 때문에
       리포트 전체가 죽는다. 한 필드만 null 로 떨어뜨리는 편이 낫다.
    """
    if isinstance(o, float):                    # numpy float 도 여기 걸린다
        return None if math.isnan(o) or math.isinf(o) else o
    if isinstance(o, np.floating):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return [jsonable(x) for x in o.tolist()]
    if isinstance(o, dict):
        return {k: jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(x) for x in o]
    return o


def clean(arr, limit=None):
    """길이를 보존하며 이상치를 NaN 으로. 시계열 전용.

    `qgclog._sane()` 은 샘플을 **버려서** 배열이 짧아진다. 시계열에 그걸 쓰면
    시간축이 밀린다. 여기서는 값만 죽이고 자리는 남긴다.

    `limit` 은 물리적으로 불가능한 크기를 걸러낸다. 파일이 깨지면 float32 한 샘플의
    지수부가 튀어 `5.03e14 m` 같은 값이 나오는데(실측: log_182), 유효 플래그로는
    안 걸린다 — EKF 가 낸 값이 아니라 파일이 깨진 것이기 때문이다. 이걸 안 거르면
    차트 y축이 그 한 점에 끌려가 나머지가 평평한 선이 된다.
    """
    a = np.asarray(arr, dtype=np.float64).copy()
    a[~np.isfinite(a)] = np.nan
    if limit is not None:
        a[np.abs(a) > limit] = np.nan
    return a


def to_grid(t_src, v_src, grid):
    """원본 (시각, 값) 을 균일 격자에 올린다. 격자 밖은 NaN."""
    v = clean(v_src)
    ok = np.isfinite(v)
    if ok.sum() < 2:
        return [None] * len(grid)
    ts = np.asarray(t_src)[ok]
    # np.interp 는 범위 밖을 가장자리 값으로 채운다(기본). 격자 첫/끝 점은 첫 샘플보다
    # 수십 ms 바깥이기 마련이라 그 정도는 채워야 한다 — 안 그러면 t=0 의 읽기 패널이
    # 전부 '–' 로 나온다. 대신 진짜로 데이터가 없는 구간(한 격자 간격 이상)은 지운다.
    out = np.interp(grid, ts, v[ok])
    tol = 1.0 / GRID_HZ
    out[(grid < ts[0] - tol) | (grid > ts[-1] + tol)] = np.nan
    return [None if math.isnan(x) else round(float(x), 3) for x in out]


def armed_window(ulog):
    """(t0, t1, armed) — arm 구간. arm 이 없으면 로그 전체 구간과 armed=False."""
    a = qgclog.get(ulog, "actuator_armed")
    if a is not None:
        t = a.data["timestamp"] / 1e6
        on = a.data["armed"].astype(bool)
        if on.any():
            return float(t[on][0]), float(t[on][-1]), True
    # arm 이 없어도 지상 시험 로그로서 볼 값이 있다. 전체 구간을 쓴다.
    lo, hi = None, None
    for d in ulog.data_list:
        ts = d.data.get("timestamp")
        if ts is None or not len(ts):
            continue
        lo = ts[0] / 1e6 if lo is None else min(lo, ts[0] / 1e6)
        hi = ts[-1] / 1e6 if hi is None else max(hi, ts[-1] / 1e6)
    if lo is None:
        raise qgclog.LogUnreadable("타임스탬프가 있는 토픽이 하나도 없다.")
    return float(lo), float(hi), False


def win(ulog, name, t0, t1):
    """토픽을 구간으로 자른 (dataset, 상대시각, mask). 없으면 (None, None, None)."""
    d = qgclog.get(ulog, name)
    if d is None:
        return None, None, None
    t = d.data["timestamp"] / 1e6
    m = (t >= t0) & (t <= t1)
    if not m.any():
        return None, None, None
    return d, t[m] - t0, m


def live_motor_channels(d, m):
    """실제로 쓰이는 모터 채널 번호. control[0] 이 미사용인 기체가 있어 자동 탐지한다."""
    out = []
    for i in range(12):
        k = "control[%d]" % i
        if k not in d.data:
            continue
        v = d.data[k][m]
        v = v[np.isfinite(v)]
        if v.size and v.max() > -0.9:
            out.append(i)
    return out


def build_track(ulog, t0, t1):
    """지도 궤적 + 균일 격자 시계열."""
    dur = max(t1 - t0, 0.001)
    hz = GRID_HZ
    while dur * hz > GRID_MAX_PTS and hz > 1.0:
        hz /= 2.0
    n = int(dur * hz) + 1
    grid = np.arange(n) / hz
    trk = {"hz": hz, "n": n, "dur": round(dur, 2)}

    # 한계는 qgclog 의 것과 같은 상수를 쓴다 — 요약과 시계열이 갈리면 안 된다.
    # 🔴 함수 첫머리에서 잡는다. `vehicle_local_position` 블록 안에 두면 그 토픽이
    #    없는 로그에서 아래 대기속도 줄이 UnboundLocalError 로 터져 **로그 전체가
    #    "읽기 실패"로 보인다** (실측 2026-09-05: 6개가 이 한 줄 때문에 회색 행이
    #    돼 있었다. row 모드는 멀쩡해서 목록만 보고는 원인을 못 찾는다).
    AL, SP = qgclog._SANE_ALT_M, qgclog._SANE_SPEED_MS

    # ── 위치·고도·속도 ──────────────────────────────────────────
    p, tp, mp = win(ulog, "vehicle_local_position", t0, t1)
    if p is not None:
        agl = qgclog._agl(-clean(p.data["z"][mp], AL), tp)
        trk["alt"] = to_grid(tp, clean(agl, AL), grid)
        trk["spd"] = to_grid(tp, np.hypot(clean(p.data["vx"][mp], SP),
                                          clean(p.data["vy"][mp], SP)), grid)
        trk["climb"] = to_grid(tp, -clean(p.data["vz"][mp], SP), grid)

    g, tg, mg = win(ulog, "vehicle_global_position", t0, t1)
    if g is not None:
        # 위경도는 to_grid 의 소수 3자리 반올림으로는 못 쓴다 (1도 ≈ 111km).
        # 같은 규칙을 쓰되 7자리로 남긴다.
        tol = 1.0 / hz
        for key, src, lim in (("lat", g.data["lat"][mg], 90.0),
                              ("lon", g.data["lon"][mg], 180.0)):
            v = clean(src, lim)
            ok = np.isfinite(v)
            if ok.sum() < 2:
                continue
            ts = tg[ok]
            arr = np.interp(grid, ts, v[ok])
            arr[(grid < ts[0] - tol) | (grid > ts[-1] + tol)] = np.nan
            trk[key] = [None if math.isnan(x) else round(float(x), 7) for x in arr]

    # 기수방위 — 쿼터니언에서 yaw. 도 단위 0~360.
    a, ta, ma = win(ulog, "vehicle_attitude", t0, t1)
    if a is not None:
        q = [clean(a.data["q[%d]" % i][ma]) for i in range(4)]
        qn = np.sqrt(sum(x ** 2 for x in q))
        bad = ~np.isfinite(qn) | (np.abs(qn - 1.0) > 0.1)   # 깨진 샘플
        yaw = np.degrees(np.arctan2(2 * (q[0] * q[3] + q[1] * q[2]),
                                    1 - 2 * (q[2] ** 2 + q[3] ** 2))) % 360.0
        roll = np.degrees(np.arctan2(2 * (q[0] * q[1] + q[2] * q[3]),
                                     1 - 2 * (q[1] ** 2 + q[2] ** 2)))
        pitch = np.degrees(np.arcsin(np.clip(2 * (q[0] * q[2] - q[3] * q[1]), -1, 1)))
        for arr in (yaw, roll, pitch):
            arr[bad] = np.nan
        # 방위는 0/360 을 넘나들어 선형보간이 틀린다. 최근접 샘플을 쓴다.
        idx = np.clip(np.searchsorted(ta, grid), 0, len(ta) - 1)
        trk["hdg"] = [None if math.isnan(yaw[i]) else round(float(yaw[i]), 1) for i in idx]
        trk["roll"] = to_grid(ta, roll, grid)
        trk["pitch"] = to_grid(ta, pitch, grid)

    # ── 자세 목표 (실측과 한 축에 겹쳐 "추종했나" 를 본다) ────────
    # PX4 Flight Review 의 핵심 관용구다. 그 코드 주석이 설계 철학을 그대로 말한다:
    #   colors2 = [...]  # 'what it is' and 'what it should be'
    # 실측과 목표를 같은 축에 놓으면 차이를 따로 계산하지 않아도 눈에 보인다.
    sp, tsp, msp = win(ulog, "vehicle_attitude_setpoint", t0, t1)
    if sp is not None:
        if "q_d[0]" in sp.data:
            # 최신 PX4 는 목표 자세를 쿼터니언 q_d[] 로 낸다 (예전엔 roll_body 였다).
            qd = [clean(sp.data["q_d[%d]" % i][msp]) for i in range(4)]
            qn = np.sqrt(sum(x ** 2 for x in qd))
            bad = ~np.isfinite(qn) | (np.abs(qn - 1.0) > 0.1)
            r = np.degrees(np.arctan2(2 * (qd[0] * qd[1] + qd[2] * qd[3]),
                                      1 - 2 * (qd[1] ** 2 + qd[2] ** 2)))
            pch = np.degrees(np.arcsin(np.clip(2 * (qd[0] * qd[2] - qd[3] * qd[1]), -1, 1)))
            r[bad] = np.nan
            pch[bad] = np.nan
            trk["roll_sp"] = to_grid(tsp, r, grid)
            trk["pitch_sp"] = to_grid(tsp, pch, grid)
        else:
            for src, dst in (("roll_body", "roll_sp"), ("pitch_body", "pitch_sp")):
                if src in sp.data:
                    trk[dst] = to_grid(tsp, np.degrees(clean(sp.data[src][msp], 10.0)), grid)

    # ── 각속도 (실측 + 목표) ────────────────────────────────────
    av, tav, mav = win(ulog, "vehicle_angular_velocity", t0, t1)
    if av is not None:
        for i, ax in enumerate("xyz"):
            k = "xyz[%d]" % i
            if k in av.data:
                trk["rate_" + ax] = to_grid(tav, np.degrees(clean(av.data[k][mav], 100.0)), grid)
    rs, trs, mrs = win(ulog, "vehicle_rates_setpoint", t0, t1)
    if rs is not None:
        for ax in "xyz":
            src = {"x": "roll", "y": "pitch", "z": "yaw"}[ax]
            if src in rs.data:
                trk["rate_%s_sp" % ax] = to_grid(
                    trs, np.degrees(clean(rs.data[src][mrs], 100.0)), grid)

    # ── 고도 여러 출처 (융합 vs 기압 vs GPS) ────────────────────
    # 같은 물리량을 다른 센서로 겹쳐 그리면 어느 센서가 튀는지 바로 보인다.
    ad, tad, mad = win(ulog, "vehicle_air_data", t0, t1)
    if ad is not None and "baro_alt_meter" in ad.data:
        b = clean(ad.data["baro_alt_meter"][mad], qgclog._SANE_ALT_M)
        fin = b[np.isfinite(b)]
        if fin.size:
            trk["alt_baro"] = to_grid(tad, b - np.median(fin[:max(1, int(len(fin) * 0.02))]), grid)

    # ── 진동 ────────────────────────────────────────────────────
    im, tim, mim = win(ulog, "vehicle_imu_status", t0, t1)
    if im is not None and "accel_vibration_metric" in im.data:
        trk["vib"] = to_grid(tim, clean(im.data["accel_vibration_metric"][mim], 1000.0), grid)

    # ── 나침반 간섭 ─────────────────────────────────────────────
    # 🔴 **무엇을 보는 것인가**: 모터 전류가 만드는 자기장이 나침반을 끌어당기는
    #    정도다. 이 기체는 최대 90A 를 뽑는데 전원선이 나침반 근처를 지난다 —
    #    2026-09-05 실측에서 전류와 자기장 세기의 상관이 **−0.91** 이었다.
    #    상관이 크면 스로틀을 올릴 때마다 기수가 돌아간다 (Position 모드 드리프트).
    #
    #    |B| 는 3축 합성 세기(Gauss)다. 기체가 회전해도 지자기 세기 자체는
    #    안 변하는 것이 정상이므로, 비행 중 |B| 가 출렁이면 그것은 방향이
    #    아니라 **간섭**이다. 전류와 나란히 그려야 원인이 보인다.
    mg, tmg, mmg = win(ulog, "vehicle_magnetometer", t0, t1)
    if mg is not None and "magnetometer_ga[0]" in mg.data:
        mx = clean(mg.data["magnetometer_ga[0]"][mmg], 10.0)
        my = clean(mg.data["magnetometer_ga[1]"][mmg], 10.0)
        mz = clean(mg.data["magnetometer_ga[2]"][mmg], 10.0)
        n = min(len(mx), len(my), len(mz))
        if n:
            trk["mag_norm"] = to_grid(tmg[:n], np.sqrt(mx[:n]**2 + my[:n]**2 + mz[:n]**2), grid)

    # ── GPS 품질 ────────────────────────────────────────────────
    gp, tgp, mgp = win(ulog, "sensor_gps", t0, t1)
    if gp is not None:
        if "satellites_used" in gp.data:
            trk["sats"] = to_grid(tgp, clean(gp.data["satellites_used"][mgp], 100.0), grid)
        if "eph" in gp.data:
            trk["eph"] = to_grid(tgp, clean(gp.data["eph"][mgp], 1000.0), grid)

    # ── 대기속도 (피토관) ──────────────────────────────────────
    # 속도 단에 같이 얹는다. 지상 정지 상태에서 음수가 나오면 영점(SENS_DPRES_OFF)
    # 이 틀어진 것이다 — 실측 log_184 는 정지 중 -5.2 m/s 로 읽혔다. 수평속도와
    # 나란히 놓으면 그 어긋남이 바로 보인다.
    av, tav, mav = win(ulog, "airspeed_validated", t0, t1)
    key = "calibrated_airspeed_m_s"
    if av is None or key not in av.data:
        av, tav, mav = win(ulog, "airspeed", t0, t1)
        key = "indicated_airspeed_m_s"
    if av is not None and key in av.data:
        trk["aspd"] = to_grid(tav, clean(av.data[key][mav], SP), grid)

    # ── EKF innovation (센서 간 불일치) ─────────────────────────
    iv, tiv, miv = win(ulog, "estimator_innovation_test_ratios", t0, t1)
    if iv is not None:
        # 1.0 을 넘은 적 있는 필드만 싣는다. 전부 실으면 20개가 넘어 읽을 수 없다.
        best = []
        for k, v in iv.data.items():
            if k.startswith("timestamp"):
                continue
            # 대기속도는 속도 단에 실제 값으로 그린다. 영점(SENS_DPRES_OFF)이
            # 틀어져 있는 동안은 여기서 늘 한계를 넘어 다른 센서를 가린다.
            if k in ("airspeed", "beta"):
                continue
            vv = clean(v[miv], 100.0)
            fin = vv[np.isfinite(vv)]
            if fin.size and np.nanmax(np.abs(fin)) > qgclog.INNOV_WARN:
                best.append((float(np.nanmax(np.abs(fin))), k, vv))
        for _, k, vv in sorted(best, reverse=True)[:4]:
            trk["innov_" + k.replace("[", "_").replace("]", "")] = to_grid(tiv, np.abs(vv), grid)

    # ── CPU ─────────────────────────────────────────────────────
    cp, tcp, mcp = win(ulog, "cpuload", t0, t1)
    if cp is not None:
        for src, dst in (("load", "cpu"), ("ram_usage", "ram")):
            if src in cp.data:
                trk[dst] = to_grid(tcp, clean(cp.data[src][mcp], 10.0) * 100, grid)

    # ── 통신 (조종 링크) ────────────────────────────────────────
    # 🔴 이것이 **조종 링크** 세기다 (2026-09-12 규명). ELRS 백팩이 링크
    #    통계를 MAVLink RADIO_STATUS 로 변환해 88Hz 로 흘린다 — CRSF 직결이
    #    꺼져 있어도(RC_CRSF_PRT_CFG=0) 값이 온다.
    #
    #    `input_rc.rssi` 가 100 고정인 것은 PX4 내부 필드라 그럴 뿐이다.
    #    링크 정보 자체는 이쪽 경로로 멀쩡히 들어온다.
    #
    #    근거 (2026-09-11 실측): remote_rssi 중앙 73 → -73dBm 으로 ELRS
    #    실사용 범위(-40~-105)와 일치하고, 188m 편에서 거리 상관 +0.83.
    #
    #    **remote_rssi**(기체 쪽 수신)가 주선이다 — 로컬 `rssi` 는 91% 가
    #    254(포화)로 이 백팩이 안 채우는 값이다.
    rs, trs, mrs = win(ulog, "radio_status", t0, t1)
    if rs is not None:
        # 0 은 "값 없음" 이다. clean() 은 못 거르므로 NaN 으로 바꿔 둔다 —
        # 안 그러면 링크가 잠깐 쉰 자리가 바닥까지 떨어진 선으로 보인다.
        def _rssi(key):
            a = clean(rs.data[key][mrs], 300.0)
            a[a <= 0] = np.nan
            return a
        if "remote_rssi" in rs.data:
            trk["rssi_air"] = to_grid(trs, _rssi("remote_rssi"), grid)
        if "rssi" in rs.data:
            trk["rssi_gnd"] = to_grid(trs, _rssi("rssi"), grid)
        if "noise" in rs.data:
            trk["rf_noise"] = to_grid(trs, clean(rs.data["noise"][mrs], 300.0), grid)
        # txbuf 는 송신 버퍼 여유(%)다. 떨어지면 링크가 밀리고 있다는 뜻 —
        # 2026-09-09 "Sensor lost" 때 이 값이 먼저 움직였다.
        if "txbuf" in rs.data:
            trk["tx_buf"] = to_grid(trs, clean(rs.data["txbuf"][mrs], 200.0), grid)

    # 홈에서의 거리. 통신을 거리와 같이 봐야 "멀어서 나빠진 것인가" 를 가린다.
    if trk.get("lat") and trk.get("lon"):
        hp = qgclog.get(ulog, "home_position")
        if hp is not None and len(hp.data.get("lat", [])):
            hlat, hlon = float(hp.data["lat"][-1]), float(hp.data["lon"][-1])
            dd = []
            for la, lo in zip(trk["lat"], trk["lon"]):
                if la is None or lo is None:
                    dd.append(None)
                    continue
                dx = (la - hlat) * 111320.0
                dy = (lo - hlon) * 111320.0 * math.cos(math.radians(hlat))
                dd.append(round(math.hypot(dx, dy), 1))
            trk["home_dist"] = dd

    # ── 배터리 ──────────────────────────────────────────────────
    b, tb, mb = win(ulog, "battery_status", t0, t1)
    if b is not None:
        trk["cur"] = to_grid(tb, clean(b.data["current_a"][mb], 1000.0), grid)
        trk["volt"] = to_grid(tb, clean(b.data["voltage_v"][mb], 200.0), grid)

    # ── 조종 입력 ───────────────────────────────────────────────
    mc, tm, mm = win(ulog, "manual_control_setpoint", t0, t1)
    if mc is not None:
        for k in ("roll", "pitch", "yaw", "throttle"):
            if k in mc.data:
                trk["stick_" + k] = to_grid(tm, clean(mc.data[k][mm], 10.0), grid)

    # ── 모터 ────────────────────────────────────────────────────
    mo, tmo, mmo = win(ulog, "actuator_motors", t0, t1)
    if mo is not None:
        chans = live_motor_channels(mo, mmo)
        trk["motors"] = {str(i): to_grid(tmo, clean(mo.data["control[%d]" % i][mmo], 10.0), grid)
                         for i in chans}

    # ── 비행모드 밴드 (리샘플하지 않는다 — 전환 지점 그대로) ─────
    s, ts, ms = win(ulog, "vehicle_status", t0, t1)
    if s is not None:
        tr = qgclog.transitions(ts, s.data["nav_state"][ms], qgclog.NAV_STATE)
        trk["modes"] = [{"t": round(float(x), 2), "name": str(v)} for x, v in tr]
    else:
        # `vehicle_status` 가 통째로 없는 로그가 있다 (실측: log_182, 디코딩 89.2%).
        # 그러면 모드 밴드도 읽기 패널의 '모드' 도 비어 버린다. 제어 플래그로
        # 대신 세운다 — nav_state 만큼 세밀하진 않지만 어느 계열인지는 알려준다.
        c, tc, mc_ = win(ulog, "vehicle_control_mode", t0, t1)
        if c is not None:
            def flag(k):
                return c.data[k][mc_].astype(bool) if k in c.data else np.zeros(mc_.sum(), bool)
            auto, pos = flag("flag_control_auto_enabled"), flag("flag_control_position_enabled")
            alt, man = flag("flag_control_altitude_enabled"), flag("flag_control_manual_enabled")
            code = np.where(auto, 3, np.where(pos & man, 2,
                            np.where(alt & man, 1, np.where(man, 0, 4))))
            NAMES = {0: "MANUAL~", 1: "ALTCTL~", 2: "POSCTL~", 3: "AUTO~", 4: "?"}
            tr = qgclog.transitions(tc, code)
            trk["modes"] = [{"t": round(float(x), 2), "name": NAMES.get(int(v), "?")}
                            for x, v in tr]
            # 물결표는 '추정' 이라는 표시다. 화면에서 그대로 보인다.
            trk["modes_estimated"] = True

    # ── 착륙(접지) 구간 ────────────────────────────────────────
    # 접지 뒤에도 EKF 는 값을 계속 낸다. 지면효과로 기압이 흔들려 고도가
    # 몇 십 cm 올라가고 상승률이 +로 뒤집히는데, 표시가 없으면 "착륙 직전에
    # 다시 떴다" 로 읽힌다 (실측 log_184: 198.7s 접지 후 AGL 1.24→1.43 m).
    # 그 구간을 밴드로 덮어 "여기부터는 비행이 아니다" 를 눈에 보이게 한다.
    ld, tld, mld = win(ulog, "vehicle_land_detected", t0, t1)
    if ld is not None and "landed" in ld.data:
        lv = ld.data["landed"][mld].astype(bool)
        spans, st = [], None
        for tt, v in zip(tld, lv):
            if v and st is None:
                st = float(tt)
            elif not v and st is not None:
                spans.append([round(st, 2), round(float(tt), 2)]); st = None
        if st is not None:
            # 접지한 채로 로그가 끝나면 마지막 샘플이 아니라 **구간 끝까지** 덮는다.
            # 실측(log_184): landed=1 샘플이 198.8s 하나뿐인데 창은 199.75s 까지다.
            # 마지막 샘플로 닫으면 폭 0 이 되어 정작 볼 구간이 사라진다.
            spans.append([round(st, 2), round(dur, 2)])
        # 이륙 직전까지의 '아직 땅' 구간은 덮지 않는다 — 가릴 것이 없다.
        # 스치듯 뜨는 한두 샘플짜리 판정도 버린다.
        trk["landed_spans"] = [a for a in spans
                               if a[1] - a[0] >= 0.5 and a[1] > dur * 0.5]

    # failsafe 는 vehicle_status 가 있을 때만 읽는다 (위 else 로 들어온 로그엔 없다)
    if s is not None and "failsafe" in s.data:
        fs = qgclog.transitions(ts, s.data["failsafe"][ms].astype(int))
        trk["failsafe"] = [{"t": round(float(x), 2), "on": bool(v)} for x, v in fs]

    # ── failsafe 플래그별 구간 ──────────────────────────────────
    f, tf, mf = win(ulog, "failsafe_flags", t0, t1)
    if f is not None:
        flags = {}
        for k, v in f.data.items():
            if k.startswith("timestamp"):
                continue
            vv = v[mf]
            if not vv.size or not set(np.unique(vv)).issubset({0, 1}) or not vv.any():
                continue
            flags[k] = [{"t": round(float(x), 2), "on": bool(y)}
                        for x, y in qgclog.transitions(tf, vv.astype(int))]
        if flags:
            trk["flags"] = flags

    # ── FC 메시지 ───────────────────────────────────────────────
    ev = []
    for m in ulog.logged_messages:
        rt = m.timestamp / 1e6 - t0
        if -1.0 <= rt <= (t1 - t0) + 1.0:
            ev.append({"t": round(rt, 2),
                       "lvl": qgclog._log_level(m),
                       "lvl_str": m.log_level_str(),
                       "msg": m.message.strip()})
    trk["events"] = ev[:MAX_EVENTS]
    return trk


def flight_key(ulog, t0, t1):
    """같은 비행을 가리키는 열쇠. 파일명이 달라도 이걸로 묶인다.

    FC 는 로그를 `/fs/microsd/log/<날짜>/<HH_MM_SS>.ulg` 로 저장하고, 그 경로를
    로그 안에 남긴다. QGC 로 받으면 `log_<n>_...` 로 이름이 바뀌므로 파일명으로는
    같은 비행인지 알 수 없다 — 실측으로 한 비행이 두 줄로 보이는 경우가 4쌍 있었다.
    경로가 안 남은 로그(짧게 끊긴 것들)는 부팅시각+구간으로 대신한다.
    """
    for m in ulog.logged_messages:
        if "/fs/microsd" in m.message:
            return m.message.split()[-1]
    boot = ulog.msg_info_dict.get("boot_time_utc_us")
    if boot:
        return "boot:%s:%.0f:%.0f" % (boot, t0, t1)
    return None


def decoded_points(ulog):
    """디코딩된 샘플 수. 같은 비행의 사본 중 어느 쪽이 온전한지 고르는 데 쓴다."""
    return sum(len(d.data["timestamp"]) for d in ulog.data_list)


# 🔴 자동 모드를 **시도한** 로그는 크기·고도와 무관하게 남긴다 (2026-09-13).
#    2026-09-11 미션 3회 실패가 전부 0.73~0.74MB 라 `ground` 로 지워졌는데,
#    그 셋이 dataman 결함의 유일한 증거였다. 시도가 곧 기록 가치다 —
#    성공했는지는 상관없다.
#
# 🔴 **주 배지를 덮지 않는다** — 나란히 붙는 태그다. 「호버 + 미션 + RTL」 처럼
#    한 비행이 여럿을 동시에 가질 수 있어야 한다. 호버였는지 실비행이었는지는
#    자동 모드를 걸었는지와 별개의 사실이고, 둘 다 알아야 한다.
_AUTO_TAGS = (("AUTO_MISSION", "misn"), ("AUTO_RTL", "rtl"))

# 🔴 모드 전이가 **없는** 미션 시도도 있다. FC 가 진입 자체를 거부하면
#    nav_state 는 STAB 그대로고 STATUSTEXT 만 남는다 — 2026-09-11 3차 시도가
#    정확히 그랬다 (`Switching to Mission is currently not available`).
#    그것까지 `misn` 으로 잡지 않으면 셋 중 하나를 놓친다.
_MISN_TEXT = ("switching to mission", "no valid mission",
              "waypoint could not be read", "mission check failed")


def auto_tags(nav, msgs=None):
    """시도한 자동 모드 태그 목록. 없으면 빈 리스트.

    `analyse()` 의 `nav` 는 [(시각, 모드이름)], `msgs` 는 [(시각, 등급, 본문)] 이다
    — 둘 다 이미 나와 있어 추가 파싱이 필요 없다.

    순서는 `misn` → `rtl` 로 고정한다. 미션을 걸었다 실패해 RTL 로 빠지는 것이
    우리 사례라 (2026-09-11), 읽는 순서가 그대로 사건 순서가 된다.
    """
    names = {str(n) for _, n in (nav or [])}
    tags = [tag for want, tag in _AUTO_TAGS if want in names]
    if "misn" not in tags:
        # 진입이 거부돼 모드가 안 바뀐 경우 — 본문으로 잡는다.
        for m in (msgs or []):
            if any(k in str(m[-1]).lower() for k in _MISN_TEXT):
                tags.insert(0, "misn")
                break
    return tags


def reached_fw(ulog):
    """고정익까지 천이를 마치고 날았는가 — 목록의 「순항」 태그.
    vehicle_status 가 고정익(2)·천이 아님인 동안 대지속도가 10 m/s 를 넘은 적이 있다.
    속도 조건이 없으면 8월 지상 시험(고정익 모드만 켜고 제자리, 속도 0 — log_64·66·77·87)까지 잡혔다."""
    ds = {d.name: d.data for d in ulog.data_list if d.name in ("vehicle_status", "vehicle_local_position")}
    vs, lp = ds.get("vehicle_status"), ds.get("vehicle_local_position")
    if vs is None or lp is None or "vehicle_type" not in vs:
        return False
    fw = vs["vehicle_type"] == 2
    if "in_transition_mode" in vs:
        fw &= vs["in_transition_mode"] == 0
    if not fw.any():
        return False
    i = np.clip(np.searchsorted(vs["timestamp"], lp["timestamp"], "right") - 1, 0, None)
    return bool((fw[i] & (np.hypot(lp["vx"], lp["vy"]) > 10)).any())


def classify(row):
    """목록 배지. 임계값은 skills/shade01-log/SKILL.md 의 휴리스틱 그대로.

    단정적 문장은 만들지 않는다 — 로그는 '무엇' 만 알고 '왜' 는 모른다.
    """
    if not row.get("armed"):
        return "noarm"
    dur = row.get("duration") or 0
    alt = row.get("alt_max")
    spd = row.get("speed_max")
    if spd is not None and spd >= 3.0:
        return "flight"
    if alt is not None and alt >= 10.0:
        return "flight"          # 실비행
    # ⚠️ 고도·속도가 없어도 **arm 하고 6초 만에 내린 것은 abort 다.** 이 검사가
    #    None 가드 뒤에 있던 동안, 위치 토픽이 안 실린 1~5초짜리 로그가 전부
    #    `unknown` 으로 빠져 지상 시험과 구분되지 않았다 (실측 2026-09-05: 6건).
    if dur <= 6:
        return "abort"           # 즉시 disarm — 이륙 포기이거나 지상 점검
    if alt is None or spd is None:
        return "unknown"
    if alt < 0.5 and spd <= 0.5:
        return "ground"          # 지상
    return "hover"               # 저고도·저속 — 호버이거나 지상 확인


def summarize(path):
    """analyse() 를 돌리고, arm 이 없으면 예외를 잡아 최소 요약이라도 만든다."""
    try:
        rep = qgclog.analyse(path)
        rep.pop("path", None)
        rep["armed"] = True
        return rep, None
    except qgclog.LogUnreadable as exc:
        reason = str(exc)
        if "arm" not in reason:
            raise
        # arm 이 없는 지상 로그. 목록에서 사라지게 두지 않는다.
        ulog, repaired = qgclog._load(path)
        t0, t1, _ = armed_window(ulog)
        info = ulog.msg_info_dict
        return {"armed": False, "duration": t1 - t0, "t0": t0, "t1": t1,
                "hw": info.get("ver_hw", "?"), "sw": info.get("ver_sw", "?")[:12],
                "utc": qgclog.kst(info["boot_time_utc_us"]) if "boot_time_utc_us" in info else None,
                "repaired": repaired, "corrupt": bool(getattr(ulog, "file_corrupt", False)),
                "findings": [], "good": [], "msgs": [], "note": reason}, reason


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("row", "full"):
        sys.exit("사용법: extract.py row|full <path.ulg>")
    mode, path = sys.argv[1], sys.argv[2]

    try:
        rep, note = summarize(path)
    except qgclog.LogUnreadable as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return
    except Exception as exc:                                  # noqa: BLE001
        print(json.dumps({"ok": False,
                          "error": "%s: %s" % (type(exc).__name__, exc)},
                         ensure_ascii=False))
        return

    st = os.stat(path)
    # 정렬·표시 시각은 **파일명**이 정본이다. `boot_time_utc_us` 는 부팅 시각이라
    # 한 세션에서 나온 로그가 전부 같은 값이 된다 (실측: 같은 값 3개가 겹쳤다).
    # qgclog.list_logs() 도 같은 이유로 파일명을 쓴다.
    stamp = qgclog._time_from_name(path)
    row = {
        "name": os.path.basename(path),
        "size": st.st_size,
        "utc": stamp if stamp is not None else rep.get("utc"),
        "time_source": "filename" if stamp is not None else "boot",
        "boot_utc": rep.get("utc"),
        "duration": rep.get("duration"),
        "alt_max": rep.get("alt_max"),
        "speed_max": rep.get("speed_max"),
        "armed": rep.get("armed", True),
        "repaired": bool(rep.get("repaired")),
        "corrupt": bool(rep.get("corrupt")),
        "findings_n": len(rep.get("findings", [])),
        "cur_max": rep.get("cur_max"),
        "vib_max": rep.get("vib_max"),
        "hw": rep.get("hw"),
        # 분류 전용 — JSON 으로 내보내지 않는다 (아래에서 뺀다). 목록 행에는
        # 배지만 있으면 되고, 모드 밴드는 `full` 의 trk.modes 가 따로 낸다.
        "nav": rep.get("nav"),
        "msgs": rep.get("msgs"),
    }
    row["badge"] = classify(row)
    # 자동 모드 태그는 주 배지와 **나란히** 붙는다 — 덮지 않는다.
    row["auto"] = auto_tags(row.pop("nav", None), row.pop("msgs", None))

    ulog, _ = qgclog._load(path)
    t0, t1, armed = armed_window(ulog)
    if reached_fw(ulog):
        row["auto"].append("fw")
    row["flight"] = flight_key(ulog, t0, t1)
    row["points"] = decoded_points(ulog)

    if mode == "row":
        print(json.dumps(jsonable({"ok": True, "row": row}),
                         default=coerce, allow_nan=False, ensure_ascii=False))
        return

    out = {"ok": True, "row": row, "sum": rep, "trk": build_track(ulog, t0, t1)}
    out["sum"]["uuid"] = ulog.msg_info_dict.get("sys_uuid", "?")
    if note:
        out["sum"]["note"] = note
    # allow_nan=False 는 안전망이다 — jsonable 이 놓친 NaN 이 있으면 조용히
    # 나가는 대신 여기서 죽는다. 조용히 나가면 웹이 "읽기 실패" 로만 보인다.
    print(json.dumps(jsonable(out), default=coerce, allow_nan=False,
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
