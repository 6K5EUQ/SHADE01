# qgclog

PX4 flight log analyser. Reads a ULog (`.ulg`) and reports what went wrong, what went well and what to fix next.

## Usage

```bash
./qgc log list        # list recent flights; 1 is the most recent
./qgc log 1           # analyse flight 1
./qgc log <path.ulg>  # analyse a specific file
```

`./shade01 log ...` and `tools/qgclog/qgclog` run the same thing.

> [!IMPORTANT]
> Do not call `pyulog` directly. Custom analysis also goes through `qgclog._load(path)`. Cause and how to check:
> [PARSING.md](../../PARSING.md).

Downloading logs from the FC: [FETCHING.md](FETCHING.md). USB only, no QGC; MAVFTP burst reads fetch 7.6 MB in 18 s,
using `fcfetch.py`.

### Example output

The tool prints its report in Korean.

```text
비행 로그 분석  log_85_2026-8-22-14-11-06.ulg
  일시      2026-08-22 14:07:43 KST
  비행시간  107초 (1.8분)
  최고고도  1.7 m   최대속도 3.6 m/s

[배터리]
  전압    22.47 ~ 23.59 V   셀당 최저 3.74 V   강하 1.12 V
  전류    평균 39.2 A   최대 78.2 A   소모 1179 mAh
  >45A    97회, 누적 43.0s, 최장 연속 2.4s

문제 (7건)
  1. [전류] 최대 78.2A — 커넥터 연속 정격 45A 초과
     → 비행 후 XT90 커넥터 발열 확인. 지속되면 AS150/XT120 교체
  ...
```

## Requirements

`pyulog`, `numpy`. The launcher looks for an interpreter in this order: `$QGCLOG_PYTHON`, the repository's
`.venv/bin/python`, `python3`, `python`. Creating the venv: [PARSING.md](../../PARSING.md).

## Configuration

### Detection thresholds

| Item | Threshold | Basis |
|---|---|---|
| Current | 45 A continuous / 90 A peak | Holybro [Connector & Wire Rating](https://docs.holybro.com/power-module-and-pdb/power-module/connector-and-wire-rating), XT90 @10AWG |
| Cell voltage | 3.5 V | 6S LiPo warning level |
| Vibration | 10 warning / 30 critical | PX4 `accel_vibration_metric` recommended range |
| Clipping | > 0 | Any IMU saturation is abnormal |
| EKF innovation | test ratio > 1.0 | By PX4 definition 1.0 is the rejection threshold |
| Airspeed | mean < 0 | Physically impossible |
| Attitude | 45° tilt | Normal multirotor range; fixed-wing (VTOL FW) segments are excluded |
| Unallocated torque | 0.3 | Control allocation margin exhausted |
| Magnetic interference | current–field correlation 0.5 | Power-line interference |

If the airframe changes, edit the constants at the top of `qgclog.py`. The values above are for the
[SHADE airframe](../../README.md); in particular 45 A comes from the
[PM08 XT90 bottleneck](../../components/power/holybro-pm08-can/README.md#current-capacity).

### Log directory search order

`--dir` > `$QGC_LOG_DIR` > the repository's `logs/` > `~/SHADE01/logs` > `~/SHADE01/QGroundControl/Logs` >
`~/QGroundControl/SHADE01/logs` > `~/QGroundControl/Logs` > `~/Documents/QGroundControl/Logs` > `./Logs`

## Interpreting results

- Most failsafe flags are normal. `auto_mission_missing`, `gcs_connection_lost` and `offboard_control_signal_lost`
  always appear in a manual flight without a mission.
- Times are seconds relative to arming.
- Automatic findings have no context: the log alone cannot tell an intended aggressive manoeuvre from loss of control.

## Flight reports

Per-flight reports accumulate in [`flights/`](../../flights/). Trends (rising vibration, rising current, battery
ageing) only show when several flights are compared, not from a single flight.
