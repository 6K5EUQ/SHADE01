#!/usr/bin/env python3
"""정본 서버에 올릴 값이 있는 로그인지 가른다.

    uploadable.py <path.ulg> [...]        →  <판정><TAB><사유><TAB><경로>

판정은 `skip` 또는 `keep` 이다. 한 줄에 하나씩, 인자 순서대로 낸다.

## 무엇을 막나

| 사유 | 뜻 |
|---|---|
| `unreadable` | 서버가 이 파일을 렌더하지 못한다 — 목록에 회색 줄만 남는다 |
| `abort` | arm 하자마자 disarm (`classify()` 기준 6초 이하) |
| `indoor` | **야외 GPS 판정**(`outdoor_enough()`: 위성 15기 이상 · eph 1.0m 이하)을 못 넘었다 — GPS 기록이 없어도 (2026-11-07) |

`ground`·`hover`·`noarm`·`unknown` 은 **올린다.** 지상 시험도 진동·전류 점검에
쓰이고, 나중에 되돌아볼 수 있어야 한다.

## 🔴 자동 모드 태그는 주 배지와 **나란히** 붙는다 (2026-09-13)

`nav` 에 `AUTO_MISSION`·`AUTO_RTL` 이 있으면 `auto_tags()` 가 `misn`·`rtl` 을 낸다.
**주 배지를 덮지 않는다** — 「호버 + RTL」, 「지상 + 미션 + RTL」 처럼 겹친다.
호버였는지 실비행이었는지와 자동 모드를 걸었는지는 별개의 사실이고, 둘 다 알아야
한다.

`misn` 은 모드 전이가 없어도 잡는다. FC 가 진입을 거부하면 `nav_state` 는 STAB
그대로고 STATUSTEXT 만 남는다 — 2026-09-11 3차 시도가 그랬다.

**태그가 있으면 배지가 `ground` 여도 올린다.** 2026-09-11 미션 3회 실패가 전부
0.73~0.74MB 라 `ground` 로 지워졌는데, **그 셋이 dataman 결함의 유일한 증거**였다
([분석](../../flights/2026-09-11-mission-failure.md)). 시도했다는 사실 자체가
기록 가치다 — 성공 여부는 상관없다.

⚠️ **야외에서만 올린다** (자동 모드 태그도). `outdoor_enough()` 가 **위성 15기 이상 · eph 1.0m 이하**
를 요구한다. `gps_verdict()` 의 「fix 3D 를 한 번이라도 잡았나」로는 부족하다 —
창가 실내도 fix 3 이 잡힌다 (실측 2026-09-12: fix 3 · 위성 11 · eph 2.41m).
야외 실측은 위성 30~31 · eph 0.14~0.17m 라 여유가 넉넉하다.

⚠️ **크기 문턱은 여기서 못 푼다.** `flightsync` 3단계가 **받기 전에** 크기로 거르는데,
그 시점에는 파일 내용을 모른다. 작은 미션 로그를 가져오려면
`./shade01 sync --min-size=0.5` 로 받아야 하고, **그 뒤로는 이 판정이 지우지 않는다.**

## 🔴 판정은 서버가 실제로 도는 경로를 그대로 태운다

`summarize()` 만 불러 보고 통과시키면 안 된다. 서버는 `extract.py full` 을 돌리고,
**요약이 멀쩡해도 `build_track()` 에서 터지는 로그가 있다** (실측 2026-09-05:
`SP` 미정의로 6개가 회색 행이 됐는데 `row` 모드로는 전부 정상으로 보였다).
여기서 같은 함수들을 같은 순서로 부르는 이유가 그것이다.

🔴 `pyulog` 를 직접 부르지 않는다 — 잘린 메시지에서 조용히 멈춘다
   (PARSING.md).
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'web'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'qgclog'))

import extract                                            # noqa: E402
import qgclog                                             # noqa: E402

# 이 배지가 붙으면 올리지 않는다. extract.classify() 가 내는 값이다.
SKIP_BADGES = {'abort'}

# GPS fix_type 은 0~8 이다 (MAVLink GPS_FIX_TYPE). 그 밖의 값은 깨진 바이트다 —
# 실측: log_182 는 1584샘플이 4(RTK)인데 한 샘플만 215 였다. 유효값만 본다.
_FIX_MAX_VALID = 8

# 3D fix. 이것을 한 번도 못 잡았으면 하늘이 안 보이는 곳에 있었다는 뜻이다.
_FIX_3D = 3

# PX4 는 펌웨어에 따라 토픽 이름이 다르다. 둘 다 봐야 한다 —
# `sensor_gps` 만 보면 9/2 의 실제 야외 비행(log_182·log_186)이 "GPS 없음"으로
# 잡힌다. 실측으로 확인했다.
_GPS_TOPICS = ('sensor_gps', 'vehicle_gps_position')


def gps_verdict(ulog):
    """(실내인가, 사유). 판단할 근거가 없으면 (False, 사유) 로 둔다."""
    data = {x.name: x for x in ulog.data_list}
    g = None
    for name in _GPS_TOPICS:
        if name in data:
            g = data[name]
            break
    if g is None or 'fix_type' not in g.data:
        # GPS 토픽이 아예 없다. **실내라고 단정하지 않는다** — 너무 짧아
        # 한 번도 발행되지 않았을 수 있다 (실측: 9/5 야외 세션의 1.5초 로그).
        return False, 'gps 근거 없음'
    fix = np.asarray(g.data['fix_type'])
    fix = fix[(fix >= 0) & (fix <= _FIX_MAX_VALID)]
    if fix.size == 0:
        return False, 'gps 값이 전부 깨짐'
    if int(fix.max()) < _FIX_3D:
        return True, 'indoor: fix 최대 %d (3D 못 잡음)' % int(fix.max())
    return False, 'fix %d' % int(fix.max())


# 🔴 `misn`·`rtl` 은 **야외에서만** 살린다 (2026-09-13).
#
# `gps_verdict()` 의 「fix 3D 를 한 번이라도 잡았나」로는 부족하다. 실내에서도
# 창가면 fix 3 이 잡힌다 — 실측 2026-09-12 실내 시험이 fix 3 · 위성 11 이었다.
# 그것을 야외로 오인하면 지상 시험이 미션 로그로 올라간다.
#
# 실측 대비 (2026-09-11 야외 ↔ 2026-09-12 실내):
#
#   야외   fix 4 · 위성 30~31 · eph 0.14~0.17
#   실내   fix 3 · 위성  7~11 · eph 2.41~5.43
#
# 위성·eph 어느 쪽으로 갈라도 되지만 **둘 다 본다** — 한쪽만 보면 장비를 바꿨을
# 때 기준이 무너진다. 경계는 실측 사이 넉넉한 곳에 둔다.
_OUTDOOR_MIN_SATS = 15          # 야외 30, 실내 11
_OUTDOOR_MAX_EPH = 1.0          # 야외 0.17, 실내 2.41 (m)


def outdoor_enough(ulog):
    """(야외인가, 사유). 자동 모드 배지를 살릴지 가르는 엄격한 기준이다."""
    data = {x.name: x for x in ulog.data_list}
    g = None
    for name in _GPS_TOPICS:
        if name in data:
            g = data[name]
            break
    if g is None:
        return False, 'gps 토픽 없음'
    sat = np.asarray(g.data.get('satellites_used', []))
    sat = sat[(sat >= 0) & (sat <= 64)]
    eph = np.asarray(g.data.get('eph', []), dtype=float)
    eph = eph[np.isfinite(eph) & (eph > 0)]
    if sat.size == 0 and eph.size == 0:
        return False, '위성·eph 둘 다 없다'
    smax = int(sat.max()) if sat.size else -1
    emed = float(np.median(eph)) if eph.size else -1.0
    if 0 <= smax < _OUTDOOR_MIN_SATS:
        return False, '위성 최대 %d (야외 기준 %d)' % (smax, _OUTDOOR_MIN_SATS)
    if emed > _OUTDOOR_MAX_EPH:
        return False, 'eph 중앙 %.2fm (야외 기준 %.1fm)' % (emed, _OUTDOOR_MAX_EPH)
    return True, '위성 %d · eph %.2fm' % (smax, emed)


def verdict(path):
    """(skip|keep, 사유). 판정에 실패하면 올리는 쪽으로 기운다."""
    try:
        rep, _ = extract.summarize(path)
    except qgclog.LogUnreadable as exc:
        return 'skip', 'unreadable: %s' % exc
    except Exception as exc:                              # noqa: BLE001
        return 'skip', 'unreadable: %s: %s' % (type(exc).__name__, exc)

    # 서버가 도는 나머지 절반. 여기서 터지면 목록에 회색 줄이 된다.
    try:
        ulog, _ = qgclog._load(path)
        t0, t1, _armed = extract.armed_window(ulog)
        extract.flight_key(ulog, t0, t1)
        extract.decoded_points(ulog)
        extract.build_track(ulog, t0, t1)
    except Exception as exc:                              # noqa: BLE001
        return 'skip', 'unreadable(full): %s: %s' % (type(exc).__name__, exc)

    try:
        indoor, why = gps_verdict(ulog)
    except Exception as exc:                              # noqa: BLE001
        indoor, why = False, 'gps 판정 실패(%s)' % type(exc).__name__
    if indoor:
        return 'skip', why
    # 🔴 야외 GPS 판정(위성 15기 · eph 1.0m)을 못 넘으면 올리지 않는다 — GPS 기록이 없는 것도 (2026-11-07 사용자 결정).
    #    창가 실내도 fix 3D 가 잡혀 위의 판정을 통과했다 — 8/21·9/1·9/9·9/17 실내 시험 19편이 그렇게 올라갔다.
    try:
        outdoor, why2 = outdoor_enough(ulog)
    except Exception as exc:                              # noqa: BLE001
        outdoor, why2 = True, '야외 판정 실패(%s) — 올린다' % type(exc).__name__
    if not outdoor:
        return 'skip', 'indoor: %s' % why2

    # classify() 는 row 를 받는다 — 판정에 쓰는 값만 채워 준다.
    # 🔴 `nav` 를 빼먹지 마라. 없으면 자동 모드 배지(rtl·misn)가 안 나오고
    #    미션 시도 로그가 `ground` 로 지워진다 (2026-09-11 에 실제로 그랬다).
    row = {
        'armed': rep.get('armed'),
        'duration': rep.get('duration'),
        'alt_max': rep.get('alt_max'),
        'speed_max': rep.get('speed_max'),
        'nav': rep.get('nav'),
        'msgs': rep.get('msgs'),
    }
    try:
        badge = extract.classify(row)
    except Exception as exc:                              # noqa: BLE001
        # 🔴 판정이 터지면 **올린다.** 막는 쪽으로 기울면 멀쩡한 비행이
        #    조용히 사라진다 — 서버가 정본 보관소다.
        return 'keep', 'classify 실패(%s) — 올린다' % type(exc).__name__
    if badge in SKIP_BADGES:
        return 'skip', badge

    # 🔴 자동 모드를 **시도한** 로그는 배지가 `ground` 여도 살린다 (2026-09-13).
    #    2026-09-11 미션 3회 실패가 전부 0.73MB 라 `ground` 로 지워졌는데,
    #    그 셋이 dataman 결함의 유일한 증거였다.
    #    실내는 위에서 이미 걸렀다.
    auto = extract.auto_tags(rep.get('nav'), rep.get('msgs'))
    if auto:
        return 'keep', '%s+%s (%s)' % (badge, '+'.join(auto), why2)
    return 'keep', badge

def main():
    if len(sys.argv) < 2:
        sys.exit('사용법: uploadable.py <path.ulg> [...]')
    for path in sys.argv[1:]:
        try:
            v, why = verdict(path)
        except Exception as exc:                          # noqa: BLE001
            v, why = 'keep', '판정 불가(%s) — 올린다' % type(exc).__name__
        print('%s\t%s\t%s' % (v, why, path), flush=True)


if __name__ == '__main__':
    main()
