# preflight

Preflight check. Connects once and finishes in a single pass; the terminal and the SHADEX app run the same code and get
the same answer.

## Usage

```text
./shade01 test                              terminal (human-readable)
./shade01 test --json                       one JSON document (machine-readable)
./shade01 test --stream                     NDJSON, one line per result as it arrives
SHADEX app                                  check tab in the cockpit
```

## How it works

### Checks run in parallel

The requests for 66 parameters and for the mission go out at once, and telemetry is collected on the same socket while
the replies are awaited. A group therefore finishes as soon as its own data has arrived. Measured on 2026-09-20 with the
rim3 FC:

```text
0.15s  fixed-wing/transition · failsafe · geofence · mission · navigation/mission   (five at once)
0.31s  power · sensors
0.61s  GPS/estimator
1.07s  vehicle state
 —     link · FC messages did not finish (transmitter was off)
```

The screen fills in that order. List numbers are positions, not execution order.

Progress is how many of the items listed in `GROUP_NEEDS` have actually arrived. Remaining time is not converted into a
percentage; that would look plausible while nothing has arrived.

### Checks outside the FC

Added 2026-11-18 (`check_site`): queries the Pi5 backend `/api/lte?health=1` and the PC kernel log.

| Group | Item | Reason |
|---|---|---|
| Airspeed | Pitot calibration date (asks for confirmation if the last `SENS_DPRES_OFF` row in FC_CHANGELOG is not today) · transition margin (`VT_ARSP_TRANS ≥ FW_AIRSPD_MIN + 2`) | The zero drifts with sensor temperature · pitot noise during quad flight |
| Pi5 | LTE dongle USB · undervoltage (now and this boot) · UPS external power · bridge running on UART | On 11/17 the dongle dropped on undervoltage and did not return |
| Mission | USB removal: NO GO if the FC USB (app firmware, not bootloader) was removed from this PC or the Pi5 after the FC powered up | USB removal after boot = dataman timeout |

### Stream lines

| `t` | Meaning |
|---|---|
| `start` | What will be checked: group names and screen text |
| `prog` | Per-group progress `0.0–1.0`, every 0.15 s, only when the value changes |
| `group` | A group finished; contains its verdict |
| `done` | Everything finished; same document as `--json` |

> [!IMPORTANT]
> `done` is authoritative. An intermediate `group` verdict is based only on what had arrived so far, and a value that
> arrived later may have changed it. The screen reconciles its state from `done`.

### Verdicts are made only in `preflight.py`

The app screen (cockpit check tab, `web/public/cockpit.js`) only draws the `level` and `verdict` it receives. If values
were reinterpreted in JS, the two copies would drift and one day the terminal would say GO while the app says NO-GO.
Thresholds are changed only in `EXPECT` in `preflight.py`, and the reason is recorded in `FC_CHANGELOG.md` with the
change.

### Call path from the app

```text
SHADEX app ──▶ rim3 backend (shadex/backend/server.py)   POST /api/preflight/stream?t=6
                 │  subprocess: preflight.py --stream --no-color -t 6
                 ▼
             preflight.py ──MAVLink──▶ FC
```

The ku, gram and sw apps receive the same lines through the Pi5 backend. NDJSON is passed through without
interpretation. Only one run at a time is allowed (a second request gets 409).

### Read-only by construction

`preflight.py` never sends `PARAM_SET`, `COMMAND_LONG` or a mission upload. The backend accepts only the collection time
(a number, 0–120 s) and puts it on the command line. FC values cannot change through this path, so nothing needs to be
recorded in `FC_CHANGELOG.md`.

## Testing without the vehicle

Most of the verdict code runs only when something is wrong. On a healthy vehicle the NO-GO paths never execute.

```bash
# terminal A
.venv/bin/python tools/preflight/fakefc.py good --port 14999
#   good fw nogps batt armed vibe; only good should give GO

# terminal B
./shade01 test -t 5 --conn udpout:127.0.0.1:14999
./shade01 test -t 5 --conn udpout:127.0.0.1:14999 --json | python3 -m json.tool
```

`good` gives GO (confirmed 2026-11-16). `BASE_PARAMS` follows the latest snapshot
(`params/px4_params_20261116-1240-post-transsw8.params`); when `EXPECT` changes, update it too. `fw` sets
`RC_MAP_TRANS_SW=7` (transition on SC), `VT_ELEV_MC_LOCK=0` and `COM_PREARM_MODE=0`, and must give NO GO.
`MIS_DIST_1WP` is not in the dump, so the PX4 default is used.

## Files

| File | Purpose |
|---|---|
| `preflight.py` | Reference for verdicts. Thresholds (`EXPECT`), checks, groups and progress are all here |
| `fakefc.py` | Fake FC for running the verdict code without the vehicle |

## References

[`skills/shade01-test/SKILL.md`](../../skills/shade01-test/SKILL.md) procedure ·
[`shadex/README.md`](../../shadex/README.md) app · [`FC_CHANGELOG.md`](../../FC_CHANGELOG.md) basis for thresholds
