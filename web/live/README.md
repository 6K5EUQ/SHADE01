# web/live: live tracker

A local server that receives FC telemetry and keeps it as a single state (`mav_live.py`, the `shade-live` service).
rim3 and the aircraft Pi5 each run their own. The local screen (`http://localhost:4400`), the cockpit (`/cockpit`),
the SHADEX app and the web relay (`livepush.py`) all read from it. The same code also runs on the lab server as the
website's `.ulg` playback backend (`shade-playback`, :4401).

> [!IMPORTANT]
> The tracker is read-only. It sends nothing to the FC; see [No uplink](#no-uplink-how-it-is-guaranteed). Control
> is done only in the SHADEX app.

## Usage

```bash
systemctl --user status shade-live                 # rim3: starts at boot
journalctl --user -u shade-live -n 30 --no-pager
./web/live/live                                    # by hand (foreground). Stop the service first; see below
```

Operating procedure: [`skills/shade01-live`](../../skills/shade01-live/SKILL.md).

## Data sources

Configuration is in `~/.config/shade-live.env` (`LIVE_LISTEN=127.0.0.1:14551,127.0.0.1:14552,127.0.0.1:14553`,
`LIVE_BACKPACK_AUTOBIND=0`).

| Port | Path | Sender |
|---|---|---|
| `127.0.0.1:14551` | **USB** | Bridge `mav_bridge.py` ([shade-bridge](../../shade-bridge/README.md)) |
| `127.0.0.1:14552` | **ELRS** | `shadex-link`, forwarded from the backpack ([shadex/DESIGN.md](../../shadex/DESIGN.md)) |
| `127.0.0.1:14553` | **LTE** | `shadex-link`, forwarded from the aircraft Pi5 bridge (Tailscale `100.113.82.108:14550`) ([pi/](../../pi/README.md)) |

The path is identified **by the local port the packet arrived on** (`_link_kind()`, `LIVE_ELRS_PORTS` default 14552,
`LIVE_LTE_PORTS` default 14553). The tracker does not open the backpack socket itself; waking the backpack and its
ports are handled by shadex-link. The reference port table is in [shadex/DESIGN.md](../../shadex/DESIGN.md).

**It listens on all three at once and uses one live path for the screen** (`LINK_PRIORITY = ('USB', 'LTE', 'ELRS')`):

| Situation | Path used by the screen |
|---|---|
| Several arriving | The first in order: **USB, LTE, ELRS** |
| Preferred path silent for `LINK_FALLBACK_AFTER` (2 s) | Moves to the next path (in flight: USB unplugged goes to LTE, LTE lost goes to ELRS) |
| Preferred path returns | Back to that path |
| All silent | Keeps the one that spoke last |

- The fallback (2 s) is shorter than `LINK_TIMEOUT` (3 s), so it switches before "link lost" appears.
- Frames from different paths are **never mixed into the same `st.d`**. Their update rates differ and altitude and
  attitude would jump. Lower-priority paths are also recorded per path (`_LTE`/`_ELRS`). USB is not recorded
  (2026-11-08, ground work).
- Failing to open one socket is not fatal. The tracker exits only if it cannot open any.

## Screen

The local screen (`/`) has four panes: HUD | map / data | charts. The cockpit (`/cockpit`) is the same file as on the
website ([web/README.md](../README.md)).

| Area | Content |
|---|---|
| HUD | Artificial horizon + ARMED / mode / warnings. Left tape **ground speed**, right tape altitude AGL and climb rate, top tape heading, course and home direction |
| HUD bottom left | Battery temperature (`BATTERY_STATUS.temperature`). Orange at 45 ℃, red at 60 ℃. There is no hardware for ESC or motor temperature or per-cell voltage |
| Gauges | Altitude, battery, satellites / speed, current, position error / motors (2×2 in aircraft layout) |
| Map | Satellite tiles + track |
| Charts | Scrolling time series. Altitude and speed by default; power, attitude, vibration, GPS and EKF are opt-in. The window stops scrolling while the mouse is over it |

### Display rules

- **Airspeed is not shown.** The left tape is ground speed. Pitot readings drift with sensor temperature at rest and
  at low speed; the zero reference is
  [FC_CHANGELOG 2026-10-13](../../FC_CHANGELOG.md#2026-10-13--에어스피드-영점-판정-fc-값은-안-바꿨다).
- **Colour budget.** Normal states are all neutral grey. `--bad` is used only for things that need action now:
  current > 60 A, battery < 20 %, link lost or data stopped, CRITICAL. Fixed-wing and transition (`vtol≠MC`) are
  normal operation, so they show only the state name in a neutral colour, without `--bad` or blinking (since
  fixed-wing flight was opened on 2026-11-16; the old rule blinked `vtol≠MC` as `--bad`).
- **A frozen instrument says it is frozen.** If `live=false` or aircraft data stops for 3 s or more, a freeze overlay
  covers the HUD.
- **Missing values are not drawn.** With no heading it does not draw 0°; the heading tape is dimmed and reads `—`. Off-screen markers become triangles.
- **Motors are judged on whether the four agree.** If they spread by more than 20 percentage points, only the outlier
  is coloured. Grid positions are fixed with `grid-area` so they cannot drift from the aircraft layout.
- **KILL**: when `HEARTBEAT.system_status == MAV_STATE_FLIGHT_TERMINATION(8)`, EMERGENCY STOP blinks in the centre of
  the HUD and the ARM and mode indicators are hidden. The decision uses the state reported by the FC, not a switch
  channel.
- Only **the highest-priority item blinks**: KILL, then general warnings. (The VTOL indicator does not blink.)

### Values not drawn

`mission` (the tracker does not fill it for the screen), `cells` (the PM08 does not report cell voltages; use
`volt/6`), `alt_msl` (missions and RTL are all relative to home), `radio_*` (no SiK), `vz` (differs from `climb` only
in sign), `rc_chan`, and the geofence ceiling line (the server does not send `GF_*`; a hard-coded number would
silently diverge from the FC).

### Motors are read from `actuator_outputs`

- The reference for the motor and servo output layout is the output layout section of
  [OPERATIONS.md](../../OPERATIONS.md).
- Live (`SERVO_OUTPUT_RAW`, `servoN_raw` from 1) and playback (`actuator_outputs.output[]` from 0) **count from
  different starting indices.** The same pin is `servo3_raw` = `output[2]`. Do not copy a number from one to the
  other.
- `actuator_motors` is not used; in this aircraft's logs it is mostly invalid.

### Vibration and EKF

- Vibration is in `vehicle_imu_status.accel_vibration_metric` (there is no `vibration` topic). Clipping is
  cumulative since boot, so the per-flight count is (last value − first value).
- The EKF magnetometer ratio is `hdg_test_ratio` in v1.17 (no `mag_test_ratio`). Both are read and whichever arrives
  first is used.

## Self-test after screen changes

Runs a synthetic `?demo=1` feed and measures the DOM; no FC needed. **FAIL must be 0 before deploying.**

```bash
.venv/bin/python tools/web/cdpshot.py \
  http://127.0.0.1:4400/_selftest.html /tmp/st.png 150 \
  "document.body.innerText.match(/\d+ PASS[^\n]*/)?.[0]" 1440x3000
```

A full run takes about 150 s. It has finished only when the last line reads
`완료. FAIL 이 0 이어야 배포한다` ("Done. FAIL must be 0 before deploying").
Manual checks: `/?demo=1`, `/?demo=1&roll=90&pitch=10`, `/?demo=1&cur=61`, `/?demo=1&sys=8` (KILL).

`chart.js` and `app.css` are used directly from `web/public/`; do not move this folder on its own.

## Log playback (`.ulg`)

Shows past flights on the same instruments. The server bakes the log into **the same shape as live (`d`)**, so the
instrument code is shared. The cockpit picks logs from the Logs tab list ([web/README.md](../README.md)).

The server has **no "open file"**. Every request names the log with `?name=`, and the browser decides the time.
Viewers playing back separately do not interfere. Baked results stay in a disk cache (gzip JSON); only the 3 most
recent are kept in memory.

| Path (all GET) | Action |
|---|---|
| `/api/logs` | List. The lab server is the reference (`logsource.py`) |
| `/api/playback/open?name=` | Starts baking (async). Opens **only names in the list**, which blocks path traversal |
| `/api/playback/info?name=` | `idle` · `loading` · `ready` · `error` |
| `/api/playback/frames?name=` | All frames of the flight; the cockpit fetches them once on open and interpolates |
| `/api/playback/series?name=` | Full time series for the charts |
| `/api/playback/state?name=&t=<sec>` | State at that time, same shape as `/api/state` |

- A log not present on this PC is fetched from the lab server on open, that one file only
  (`logsource.ensure_local`). If the lab server is down, the list still appears from local copies (`source: 'local'`).
- **`pyulog` is not called directly.** [`playback.py`](playback.py) goes through `qgclog._load()`; see
  [PARSING.md](../../PARSING.md).
- Truncated logs also open via `_repair()` and are labelled recovered (`복구됨`).
- The screen indicates playback: highlighted border, link dot reads log playback (`로그 재생`), source `LOG`. Live
  polling is paused during playback.

### Lab server playback service

On the website, `server.js` forwards `/api/playback/*` unchanged to `127.0.0.1:4401`. The unit is
[`shade-playback.service`](shade-playback.service).

```bash
systemctl --user status shade-playback     # on the lab server
```

- `pymavlink` must be installed in `~/shade01-venv`.
- It is started with `SHADE_LOG_HOST=` (empty), meaning "I am the reference". If not empty, it tries to ssh to
  itself and the list comes back empty.
- After changing `web/live/`, **restart this service too**, or website playback will not pick up the change.

## Recording (`.tlog`)

When the aircraft is ARMED outdoors, the bytes received over the link are written as `.tlog` (the QGC standard
format). Files are written only to `logs/live/` on rim3.

```text
logs/live/2026-09-05_18-24-03_KST_USB.tlog      received over direct USB (not written since 2026-11-08)
logs/live/2026-09-05_18-24-03_KST_LTE.tlog      received over LTE (Pi5)
logs/live/2026-09-05_18-24-03_KST_ELRS.tlog     received over ELRS
```

`_FC` files before 2026-11-08 are the old name for USB and LTE written to one file. Listing and playback still work.

- **Not a substitute for `.ulg`.** It holds only what came through telemetry; it records what the link saw at the
  time.
- **Black box**: the file opens on ARM. LTE and ELRS files written while ARMED are **all** kept regardless of GPS or
  size (so a crash with a GPS failure is kept, 2026-11-07; every flight is kept and deletion is up to the user,
  2026-11-08). Only direct USB must pass the **outdoor** test at least once (`fix_type >= 3`, 6 or more satellites,
  `REC_MIN_FIX`/`REC_MIN_SATS`) to be kept. Data is flushed to disk every second, so even if all links drop and the
  file stays open, everything received so far is on disk.
- File names are in **KST**, one new file per ARM. After DISARM it keeps writing for 10 s (`REC_TAIL_S`) and then
  closes. Re-arming during the tail continues the same file.
- **Each path gets its own file.** The same flight shares the same session time, and the list groups files within
  90 s (`REC_GROUP_S`) into one row.
- **Size thresholds differ per link** (`REC_MIN_KEEP_BYTES`): USB **1 MB**, ELRS and LTE **50 KB** (only for files
  that never saw ARM). Each file is judged separately. Files are deleted after 30 days.
- `systemctl stop/restart` (SIGTERM) fsyncs, closes and judges open files the same way as Ctrl-C.
- Discarded files are logged with a reason: `journalctl --user -u shade-live | grep 기록` shows `기록 시작` (started),
  `기록 종료` (closed) and `기록 버림 (…)` (discarded).
- Bottom bar: `REC ELRS+LTE` while recording, `실내대기` (indoor standby) when ARMED but the outdoor test has not
  passed, `기록 오류` (recording error) for disk problems.
- Tracking continues even when the disk is full. Disable recording with `--no-record`; change the location with
  `--rec-dir` or `LIVE_TLOG_DIR`.
- `logs/live/` is in `.gitignore`.

Local `.tlog` playback API (the server fills State with past frames and streams them):

| Path | Action |
|---|---|
| `/api/recordings` | List, grouped by flight |
| `/api/play/load?name=<file>` | Open. Accepts a file name only |
| `/api/play/play` · `/pause` · `/seek?t=` · `/speed?v=` · `/unload` | Controls |

## Web relay: `livepush.py`

```text
[FC] ─UART/USB─► [Pi5 tracker :4400] ─HTTPS POST (LTE)─► [lab server] ─► web cockpit
```

- Uploads **every 0.1 s**, gzip-compressed, **incrementally** (`since`, `msince`: only new track points and
  messages). The server decompresses based on `Content-Encoding`.
- `shade-livepush.service` **runs on the aircraft Pi5** (2026-11-06; the old relay on rim3 was turned off). **The
  Share (`공유`) button in the SHADEX app on rim3 turns it on and off on the Pi5** (off by default). If web live shows
  `—`, first check whether this is off.
- It is meaningful only on the aircraft Pi5. On a PC without the aircraft it only uploads "disconnected".
- `LIVE_PUSH_KEY` is kept in `~/.config/shade-live.env` on the Pi5. The repo is public, so never commit it.
- Cloudflare blocks the `Python-urllib` User-Agent (`error code: 1010`, a 403 unrelated to the key), so it sends its
  own User-Agent.
- One-way only. There is no path that sends anything received from the server to the FC.

## No uplink: how it is guaranteed

| Mechanism | Check |
|---|---|
| No `sendto`/`send` calls on sockets in the code | `grep -n "sendto" web/live/mav_live.py` |
| The parser is created as `MAVLink(None)`, with no output file | Calling a `*_send()` by mistake raises an exception |
| `mavutil.mavlink_connection()` is not used | That wrapper automatically sends heartbeats back |
| HTTP has only `do_GET` | POST returns 501 |
| HTTP binds only to `127.0.0.1` and `::1` | `ss -tlnp \| grep 4400` |
| The bridge does not forward UDP from 14551 to the FC | `READONLY_PORTS` in `mav_bridge.py` |

## API (local tracker)

| Path | Action |
|---|---|
| `/api/state` (= `/api/live/state`) | Current state. `?since=` and `?msince=` for incremental track and messages, `?track=0` omits the track |
| `/api/link?pin=auto\|USB\|LTE\|ELRS` | Pins the path used by the screen. Clicking the badge cycles auto, USB, LTE, ELRS, auto. **Programs on this PC only** (Host check) |
| `/api/reset` | Clears track and messages. This PC only |
| `/api/logs`, `/api/playback/*` | See [Log playback](#log-playback-ulg) |
| `/api/recordings`, `/api/play/*` | See [Recording](#recording-tlog) |

The `/api/state` response also includes `rec` (recording state) and `play` (playback state).

## Files

```text
mav_live.py        UDP receive -> MAVLink decode -> one state -> local HTTP (+ .tlog recording, .ulg playback)
playback.py        .ulg -> frame sequence in the same shape as live
logsource.py       log list (lab server is the reference), fetch a single file
lognames.py        displays log names by the QGC rule (log_<number>_<end time KST>.ulg)
livepush.py        state -> web (one-way)
public/            local screen (index.html, live.js, live.css, _selftest.html)
live               start by hand
```

| Unit | Runs on | Purpose |
|---|---|---|
| `shade-live.service` | rim3 (the Pi5 also runs a local tracker) | Tracker (`~/.config/shade-live.env`) |
| `shade-livepush.service` | **Pi5** | Web relay (LTE); turned on and off by **Share** in the rim3 app |
| `shade-playback.service` | Lab server | Website `.ulg` playback (:4401) |
| `shadex-link.service` | rim3 | Forwards ELRS downlink to 14552 and LTE downlink to 14553 ([shadex/DESIGN.md](../../shadex/DESIGN.md)) |

It uses polling (20 Hz), not WebSocket. The server holds only the current state, and after a disconnect the next
poll recovers on its own.

## Notes

- **Before a GPS fix, "altitude" is a barometric AMSL placeholder** (`d.alt_src = baro`). Once fixed it changes to
  altitude relative to home.
- PX4 sends `ESTIMATOR_STATUS` (not `EKF_STATUS_REPORT`). Values are ratios; above 1.0 the innovation test is
  failing.
- `BATTERY_STATUS.voltages[]` filters out only the unused marker **65535**. The PM08 splits the total voltage into
  65534 units starting in the first slot.
- Chart samples are taken before the early return, so a dead link inserts null and breaks the line.
- **A single NaN blanks the whole screen.** `NaN` from `json.dumps` is not valid JSON; `dumps_json()` turns it into
  null. Check the API through a parser:

  ```bash
  curl -s "http://localhost:4400/api/state?track=0" | python3 -m json.tool >/dev/null && echo OK
  ```

- Colours passed to chart.js go through `cssVar()`; SVG attributes do not resolve `var(--…)`.
- The PX4 mode is in the upper byte of `custom_mode`. pymavlink's `mode_mapping` is for ArduPilot.

## Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| `서버 없음` (no server) | `systemctl --user is-active shade-live` | `systemctl --user restart shade-live` |
| Service active but `서버 없음` | `curl … \| python3 -m json.tool` | NaN in the response; see [Notes](#notes) |
| `링크 없음` (no link), USB | `journalctl --user -u shade-bridge \| grep "udp=" \| tail -1` | Check the bridge is up on `127.0.0.1:14550` and the FC is plugged in; see [shade-bridge](../../shade-bridge/README.md) |
| `링크 없음`, LTE | `journalctl --user -u shadex-link -n 20` | Check the Pi5 bridge (`100.113.82.108`) is alive and Tailscale is connected; see [pi/](../../pi/README.md) |
| `링크 없음`, ELRS | `journalctl --user -u shadex-link -n 20` | Check the connection to the backpack AP and the backpack checklist; see [shadex/DESIGN.md](../../shadex/DESIGN.md#백팩) |
| Values frozen | Is `pkt` in the header increasing? | If not, the link is down. If it is, the FC is not sending that message |
| Charts empty | Does `/chart.js` return 404? | Check the `web/public` fallback |
| Web live shows `—` | App **Share**, `systemctl --user is-active shade-livepush` | Turn sharing on |

### Running by hand while editing code

A hand-started tracker and the systemd unit compete for the same ports, and whichever wins does so silently.
**Stop the unit first and return to the unit when done.** Do not leave a hand-started process running.

```bash
systemctl --user stop shade-live          # when editing the tracker
ss -lunp | grep -E '145[0-9][0-9]'        # who holds the ports
systemctl --user start shade-live
systemctl --user is-active shade-live shade-bridge shadex-link
```

| Listener | Meaning |
|---|---|
| `127.0.0.1:14550` | `shade-bridge` |
| `127.0.0.1:14551` · `14552` · `14553` | Tracker (USB, ELRS, LTE) |
| `127.0.0.1:14561` | `shadex-link` uplink (14571 for QGC is off by default) |
| `10.0.0.x:14550` | `shadex-link` backpack socket |
| `0.0.0.0:14550` | Wildcard: takes the backpack port too. Check the bridge's `MAV_BIND` |
