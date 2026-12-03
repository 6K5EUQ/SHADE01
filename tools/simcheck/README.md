# simcheck

Compares the simulator against real flights and dry-runs missions in it. Uses the virtual vehicle of the cockpit's
**Practice** (`연습`) tab, [`web/public/sim.js`](../../web/public/sim.js), unchanged. Nothing is sent to the FC.

## Mission dry-run

```bash
node tools/simcheck/mission.mjs missions/03-move-test.plan
node tools/simcheck/mission.mjs ~/.cache/shadex/fc_mission.json --wind 4,270 --runs 20 --battery 23.5V
```

| Option | Meaning |
|---|---|
| `--wind M,DIR` | Mean wind in m/s, direction it blows from in degrees |
| `--gust G` | Gust standard deviation in m/s (default mean wind × 0.4, minimum 0.3) |
| `--runs N` | Run N times with different gusts (default 10); the verdict uses the worst case |
| `--battery 23.5V` · `80%` | Starting battery (default full) |
| `--params FILE` | FC parameters (default: latest post snapshot in `params/`) |
| `--aspd-k K` · `--dpres PA` | Pitot error: true/calibrated airspeed ratio, differential-pressure zero error |
| `--json` | Print the result as JSON |

The verdict is the margin to the FC thresholds:

| Check | Pass condition |
|---|---|
| Completion | Every run completes without quadchute or failsafe |
| Transition altitude loss | < 75% of `VT_QC_T_ALT_LOSS` |
| Fixed-wing minimum altitude | > `VT_FW_MIN_ALT` + 5 m |
| Fixed-wing altitude loss | < 75% of `VT_QC_ALT_LOSS` |
| Pitch, roll | < 80% of the quadchute angles |
| Airspeed | > `FW_AIRSPD_MIN` − 1 |
| Remaining battery | > 30% |
| Voltage | > 21.0 V |
| Landing point error | < 5 m (when available) |

The fixed-wing checks apply only when the mission flies fixed-wing. Exit code 0 = pass, 1 = fail.

> [!NOTE]
> Automatic fixed-wing flight (84, 85, fixed-wing waypoints, loiter) has not yet been validated against a real flight.
> It will be tuned with the first fixed-wing mission log.

## Comparing with real flights

```bash
.venv/bin/python tools/simcheck/extract.py logs/log_698_*.ulg      # log -> ~/.cache/shade01-simcheck/*.npz
.venv/bin/python tools/simcheck/feed.py logs/log_698_*.ulg         # -> *.feed.json (inputs, state, wind, pitot estimate)
.venv/bin/python tools/simcheck/score.py --wind fit ~/.cache/shade01-simcheck/*.feed.json   # 10 s window comparison
.venv/bin/python tools/simcheck/free.py --wind fit ~/.cache/shade01-simcheck/log_698*.feed.json   # whole flight
.venv/bin/python tools/simcheck/catalog.py logs/*.ulg              # flight list (airborne time, modes, fixed-wing time)
```

- Inputs are that flight's `manual_control_setpoint` (sticks, 5 Hz) and `input_rc` (switches); parameters are the
  values stored in the log.
- `--wind fit` estimates wind (per 60 s segment), pitot scale and differential-pressure zero error directly from
  fixed-wing circles and turn rate. The FC's own wind estimate uses the same pitot and contains its error. On quad-only
  days use the log wind (`--wind log`); without it, no wind.
- Mission items come from `navigator_mission_item`, home from the first global position, and starting battery from the
  voltage just before arming.

### Results

As of 2026-11-24 (11/17–11/23, 148 quad and 116 fixed-wing segments, medians):

| | Altitude | Position | Speed | Heading |
|---|---|---|---|---|
| Quad, 10 s | 0.1 m | 0.5 m | 0.1 m/s | 2.0° |
| Fixed-wing, 10 s | 1.0 m | 7.3 m | 0.5 m/s | 2.3° |

## Known issues

- ALTCTL drifts when there is no wind record.
- On days when the wind shifts to 4–5 m/s, such as 11/20, fixed-wing position diverges.
- Transition time on 11/23 is 1–3 s short (low-speed pitot).
- Arrival at mission waypoints is 0.5–4.5 s early.

## Files

| File | Purpose |
|---|---|
| [`mission.mjs`](mission.mjs) | Mission dry-run |
| [`replay.mjs`](replay.mjs) | Replays a flown log through `sim.js` (free run or `--win` windows) |
| [`extract.py`](extract.py) | `.ulg` to cached `.npz` |
| [`feed.py`](feed.py) | Cached log to JSON feed for `replay.mjs` |
| [`score.py`](score.py) | Windowed comparison |
| [`free.py`](free.py) | Whole-flight free run |
| [`catalog.py`](catalog.py) | One line per cached flight |
