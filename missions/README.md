# Missions

Reference `.plan` files for every mission uploaded to the FC. The number is the name.

## Missions

| # | File | Contents | Takeoff / land | Status |
|---|---|---|---|---|
| 01 | [`01-square-5pt.plan`](01-square-5pt.plan) | 5 m square loop, 4 points, 163.6 m / about 77 s (6 items) | 22 / 21 | Kept. Uploaded 10/17, no longer on the FC |
| 02 | [`02-hover-test.plan`](02-hover-test.plan) | Vertical takeoff to 5 m, 5 s hover, land | 22 / 21 | Kept |
| 03 | [`03-move-test.plan`](03-move-test.plan) | Takeoff to 5 m, 5 waypoints at 30 m, land (7 items) | 22 / 21 | Kept |
| 04 | [`04-test01.plan`](04-test01.plan) | Takeoff to 10 m, 1 waypoint, land (3 items) | 22 / 21 | Uploaded 2026-11-20 14:18 (SHADEX) |

01 and 03 share the takeoff point `35.1810871, 128.5538216`; 02 uses `35.1811111, 128.5537291`; 04 uses
`35.377964, 128.6123058`.

The FC currently holds an unnamed 3-item mission, not one of these `.plan` files (last uploaded 2026-11-20 17:14 via
SHADEX; see [FC_CHANGELOG](../FC_CHANGELOG.md)).

## Fixed-wing transition commands

Allowed since 2026-11-16.

| Command | Meaning |
|---|---|
| `84` VTOL_TAKEOFF | Climbs vertically and then transitions to fixed-wing, without the switch |
| `85` VTOL_LAND | Back-transition, then vertical landing |
| `3000` DO_VTOL_TRANSITION | Transition in place. Not in the SHADEX editor (CLI only) |

Missions meant to fly as a quad keep using `22`/`21`: once `84` is in the mission, arming the mission alone triggers a
transition. `NAV_FORCE_VT=1` only acts when the vehicle is already in FW mode.

## How the 5 s hover is written

`LOITER_TIME` (19) param1 is the hold time in seconds. A multicopter stops at that point and waits (a fixed-wing
circles: the branch in `mission_block.cpp:225` takes the loiter path only for `VEHICLE_TYPE_FIXED_WING`).

```text
0  TAKEOFF     (22)  alt 5.0
1  LOITER_TIME (19)  alt 5.0   param1 = 5.0  <- 5 s
2  LAND        (21)  alt 0.0
```

`WAYPOINT` (16) with `time_inside` gives the same effect (`get_time_inside()` in
`~/PX4-Autopilot/src/modules/navigator/mission_block.cpp` holds at a WAYPOINT for `ROTARY_WING`), but it is not used:
with transitions enabled (2026-11-16) it is silently ignored once the vehicle is in fixed-wing, and the hover
disappears. Command 19 holds in every vehicle type.

## Uploading

> [!WARNING]
> This writes to the FC. Read [`FC_CHANGELOG.md`](../FC_CHANGELOG.md) first.

The default path is the mission tab of the SHADEX app: upload, read back and compare, then record in `FC_CHANGELOG.md`,
commit and push ([`shadex/README.md`](../shadex/README.md)).

The CLI is the fallback:

```bash
# on rim3 (the PC with the FC attached)
systemctl --user stop shade-bridge          # release the port; do not kill

.venv/bin/python tools/fc/mission_push.py backup --backup ~/fc-backup/mission.plan.fcbak-$(date +%Y%m%d-%H%M%S)
.venv/bin/python tools/fc/mission_push.py verify --new missions/02-hover-test.plan
.venv/bin/python tools/fc/mission_push.py push   --new missions/02-hover-test.plan

systemctl --user start shade-bridge         # always restart it
```

After uploading, `push` reads the whole mission back and compares every item. Missions have no CRC, so this is the only
check: `MISSION_ACK` means "received", not "identical".

## Known issues

- An empty mission (0 items) in the web tracker does not mean the FC is empty. The tracker does not request the
  mission. Use `mission_push.py backup` to see what is actually on the FC. Measured 2026-09-11: the tracker showed 0
  while the FC held 6 items.
- `plannedHomePosition` is only for QGC display. The real home is set by the FC at arming. Mission item coordinates
  are absolute, so arming at the wrong place makes the vehicle fly to those coordinates.
- Leave the yaw value (p4) empty (`null`). `mission_push.py` and SHADEX send `null` as NaN (since 2026-10-18, accepted
  by the FC), and the FC then faces the waypoint per `MPC_YAW_MODE=4`. Writing `0` locks the heading to north.
  `null` in p1–p3 is sent as 0.
