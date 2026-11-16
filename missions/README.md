# 미션 — `.plan` 정본

FC 에 올리는 미션은 전부 여기 둔다. 번호가 곧 이름이다.

| # | 파일 | 내용 | 이착륙 | 상태 |
|---|---|---|---|---|
| 01 | [`01-square-5pt.plan`](01-square-5pt.plan) | 5 m 사각 순회 4점, 163.6 m / 약 77초 (6항목) | 22 / 21 | 보존 — 10/17 에 올렸으나 지금 FC 에는 없다 |
| 02 | [`02-hover-test.plan`](02-hover-test.plan) | 수직 이륙 5 m → 5초 호버 → 착륙 | 22 / 21 | 보존 |
| 03 | [`03-move-test.plan`](03-move-test.plan) | 이륙 5 m → 30 m 웨이포인트 5점 → 착륙 (7항목) | 22 / 21 | 보존 |

01·03 의 이륙점은 `35.1810871, 128.5538216` 로 같고, 02 는 `35.1811111, 128.5537291` 로 다르다.

**FC 에는 지금 이 `.plan` 들이 아닌 이름 없는 3항목 미션이 올라가 있다** (2026-11-10, SHADEX 업로드 — [FC_CHANGELOG](../FC_CHANGELOG.md)).

## 🛩 고정익 전환 명령 (2026-11-16 부터 허용)

| 명령 | 뜻 |
|---|---|
| `84` VTOL_TAKEOFF | 수직 상승 후 **고정익 전환**까지 한다 — 스위치를 안 거친다 |
| `85` VTOL_LAND | 역천이 후 수직 착륙 |
| `3000` DO_VTOL_TRANSITION | 그 자리에서 천이. SHADEX 편집기에는 없다 (CLI 로만) |

쿼드로만 날 미션은 지금처럼 `22`/`21` 을 쓴다 — 84 를 넣는 순간 미션 시동만으로 천이가 걸린다.
`NAV_FORCE_VT=1` 은 기체가 **이미 FW 일 때만** 동작한다.

## 5초 호버를 어떻게 적었나

`LOITER_TIME`(19) 의 **param1 이 체류 초**다. 멀티콥터는 그 점에서 **정지**해 기다린다
(고정익이면 선회한다 — `mission_block.cpp:225` 의 분기가 `VEHICLE_TYPE_FIXED_WING`
일 때만 선회 경로를 탄다).

```
0  TAKEOFF     (22)  alt 5.0
1  LOITER_TIME (19)  alt 5.0   param1 = 5.0  ← 5초
2  LAND        (21)  alt 0.0
```

`WAYPOINT`(16) + `time_inside` 로도 같은 효과가 나지만
(`get_time_inside()` — `~/PX4-Autopilot/src/modules/navigator/mission_block.cpp` — 는
`ROTARY_WING` 일 때 WAYPOINT 도 체류시킨다) **그 길은 쓰지 않는다** — 천이가 열린 지금(2026-11-16)
고정익으로 넘어가면 조용히 무시되어 호버가 사라진다. 19 는 어느 기체 형태에서도 체류한다.

## 올리는 법

🔴 **FC 에 쓴다.** 작업 전 [`FC_CHANGELOG.md`](../FC_CHANGELOG.md) 를 읽어라.

**기본은 SHADEX 앱 미션 탭이다** — 올리고 되읽어 대조한 뒤 `FC_CHANGELOG.md` 기록·커밋·푸시까지 한다
([`shadex/README.md`](../shadex/README.md)).

CLI 는 보조다:

```bash
# rim3 (FC 가 붙은 PC) 에서
systemctl --user stop shade-bridge          # 포트 독점 해제 — kill 금지

.venv/bin/python tools/fc/mission_push.py backup --backup ~/fc-backup/mission.plan.fcbak-$(date +%Y%m%d-%H%M%S)
.venv/bin/python tools/fc/mission_push.py verify --new missions/02-hover-test.plan
.venv/bin/python tools/fc/mission_push.py push   --new missions/02-hover-test.plan

systemctl --user start shade-bridge         # 🔴 반드시 되살린다
```

`push` 는 올린 뒤 **전량을 되읽어 항목마다 대조**한다. 미션에는 CRC 가 없어서 그것이
유일한 확인이다 — `MISSION_ACK` 는 "받았다" 이지 "같다" 가 아니다.

## 함정

- ⚠️ **웹 트래커의 「미션 항목 0」은 FC 가 비었다는 뜻이 아니다.** 트래커는 미션을
  요청하지 않는다. 실제로 무엇이 올라가 있는지는 `mission_push.py backup` 으로 봐라.
  실측 2026-09-11: 트래커는 0 이라고 했는데 FC 에는 6항목이 들어 있었다.
- ⚠️ **`plannedHomePosition` 은 QGC 표시용이다.** 실제 홈은 ARM 할 때 FC 가 잡는다.
  미션 항목의 위경도는 절대좌표이므로, 엉뚱한 자리에서 ARM 하면 그 좌표까지 날아간다.
- ⚠️ **기수값(p4)은 비워 둬라(`null`).** `mission_push.py`·SHADEX 는 `null` 을 NaN 으로 보내고
  (2026-10-18 부터, FC 수락 확인), FC 는 `MPC_YAW_MODE=4` 대로 웨이포인트를 향한다. **`0` 을 적으면 북쪽 고정이다.**
  p1~p3 의 `null` 은 0 으로 보낸다.
