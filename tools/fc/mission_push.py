#!/usr/bin/env python3
"""QGC `.plan` 을 FC 의 미션으로 올리고, 되읽어 대조한다.

    backup  — FC 의 현재 미션을 .plan 으로 내려받는다 (아무것도 안 쓴다)
    verify  — 올릴 .plan 을 펌웨어 규칙으로 검사한다 (연결 안 함)
    push    — 미션을 올린다 (되읽어 항목별로 대조)

🔴 push 만 FC 에 쓴다. backup/verify 는 읽기 전용이다.

extras.txt 와 달리 미션은 MAVFTP 가 아니라 **MISSION 프로토콜**로 오간다
(MISSION_COUNT → MISSION_REQUEST_INT → MISSION_ITEM_INT → MISSION_ACK).
그래서 CRC 가 없다. 대신 올린 뒤 **전량을 되읽어 항목마다 비교**한다.

84(VTOL_TAKEOFF)·85(VTOL_LAND)·3000(DO_VTOL_TRANSITION) 은 고정익 전환을 건다.
   쿼드 전용(2026-09-04~11-15) 동안 verify 가 거부했고, 2026-11-16 고정익을 열며 허용했다.
   CLI 는 3000 도 올린다 — SHADEX 편집기(ALLOWED)는 84·85 까지만 받고 3000 은 거부한다.
"""
import argparse
import json
import sys

import missionlib as ml
from missionlib import (NAME, SCALE, MissionError, check, compare, describe,  # noqa: F401
                        to_plan)

# 로직은 missionlib.py 에 있다 (SHADEX 백엔드와 같이 쓴다). 여기는 CLI 껍데기다 —
# 라이브러리의 MissionError 를 예전과 같은 sys.exit 메시지로 바꾼다.


def load_plan(path):
    try:
        return ml.load_plan(path)
    except MissionError as e:
        sys.exit(str(e))


def connect(dev, baud):
    # 🔴 by-id 로 이 기체 FC 만 연다. --dev 를 줘도 하트비트는 본다 —
    #    다른 기체 FC 면 여기서 끝난다 (NotThisFC).
    try:
        m = ml.open_serial(dev, baud)
    except MissionError as e:
        sys.exit(str(e))
    print('연결: sys %d comp %d' % (m.target_system, m.target_component), flush=True)
    # 🔴 ARM 이면 아무것도 안 한다.
    hb = m.recv_match(type='HEARTBEAT', blocking=True, timeout=10)
    armed = ml.is_armed(hb)
    print('ARM 상태: %s' % ('🔴 ARMED' if armed else 'disarmed'), flush=True)
    if armed:
        sys.exit('🔴 ARM 상태다. 중단한다.')
    return m


def download(m):
    """FC 의 현재 미션을 전량 받는다. 읽기 전용."""
    try:
        return ml.download(m)
    except MissionError as e:
        sys.exit(str(e))


def upload(m, items):
    """.plan 항목을 FC 로 올린다. 🔴 여기서만 FC 에 쓴다."""
    try:
        ml.upload(m, items)
    except MissionError as e:
        sys.exit(str(e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=('backup', 'verify', 'push'))
    ap.add_argument('--dev', default=None, help='기본: 이 기체 FC 의 by-id 링크')
    ap.add_argument('--baud', type=int, default=115200)
    ap.add_argument('--backup', default=None, help='백업을 쓸 .plan 경로')
    ap.add_argument('--new', default=None, help='올릴 .plan')
    a = ap.parse_args()

    if a.mode == 'verify':
        if not a.new:
            sys.exit('--new 가 필요하다')
        items = load_plan(a.new)
        print('%s:' % a.new)
        describe(items)
        print('검사:')
        if not check(items):
            sys.exit('🔴 검사 실패 — 올리지 마라')
        print('  ✅ 통과')
        return

    m = connect(a.dev, a.baud)

    if a.mode == 'backup':
        got = download(m)
        if not got:
            print('FC 에 미션이 없다 — 백업할 것이 없다')
            if a.backup:
                open(a.backup, 'w').write(json.dumps(to_plan([]), indent=4) + '\n')
                print('빈 미션으로 기록: %s' % a.backup)
            return
        for i, g in enumerate(got):
            print('  %d  %-12s(%4d)  alt=%-6s %.7f,%.7f'
                  % (i, NAME.get(g.command, '?'), g.command, g.z,
                     g.x / SCALE, g.y / SCALE))
        if a.backup:
            open(a.backup, 'w').write(json.dumps(to_plan(got), indent=4) + '\n')
            print('저장: %s' % a.backup)
        return

    # push
    if not a.new:
        sys.exit('--new 가 필요하다')
    items = load_plan(a.new)
    print('올릴 것:')
    describe(items)
    print('검사:')
    if not check(items):
        sys.exit('🔴 검사 실패 — 올리지 않는다')
    print('  ✅ 통과')

    print('올리는 중...')
    upload(m, items)

    # 🔴 되읽어 대조한다. ACCEPTED 는 "받았다" 일 뿐 "같다" 가 아니다.
    print('되읽어 대조...')
    got = download(m)
    if compare(items, got):
        print('✅ 올린 것과 FC 의 미션이 같다')
    else:
        sys.exit('🔴 대조 실패 — FC 의 미션을 믿지 마라')


if __name__ == '__main__':
    main()
