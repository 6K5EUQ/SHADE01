# SHADEX

Desktop ground station for SHADE01. The design reference is [DESIGN.md](DESIGN.md). It includes the shell, backend,
link service, mission editing and upload.

## Usage

```bash
shadex/scripts/shadex-run.sh        # runs npm ci on first start
shadex/scripts/install-desktop.sh   # app menu entry + desktop icon
```

`git pull` is the update mechanism; the app runs directly from source.

## Architecture

| Path | Role |
|---|---|
| `app/main.js` | Starts the backend as a child process and opens a window on `http://127.0.0.1:4500/cockpit?app=1`. Closing the window stops the backend. Closing while armed asks for confirmation |
| `app/preload.js` | Sends a window signal to main over IPC every second. `POST /api/alive` is sent by `main.js` |
| `backend/server.py` | `127.0.0.1:4500`: static files (`web/public`), tracker (4400) proxy, GCS heartbeat, preflight check stream, sharing, tile cache |
| `backend/mission.py` | Mission read, check, upload, read-back, `FC_CHANGELOG` entry, commit, push |
| `backend/logsync.py` | FC logs to the lab server (`shadex logs sync`) |
| `link/shadex_link.py` | Link service (`shadex-link.service`): connects the USB, LTE (aircraft Pi5) and ELRS links to the tracker, backend and QGC |
| `cli/shadex.py` | CLI (`shadex …`) |
| `tools/prefetch_tiles.py` | Pre-downloads map tiles for the airfield |

## CLI

```bash
shadex/scripts/install-cli.sh       # links ~/.local/bin/shadex
```

Every command goes through the backend (`127.0.0.1:4500`, `SHADEX_URL`). If the app is running it uses that
backend; otherwise it starts a temporary backend for the duration of the command (which sends no alive, so no
ground-station heartbeat). Every command accepts `--json`.

| Command | Action |
|---|---|
| `shadex status [-w [sec]]` | Link, arm state, flight mode, battery, GPS, altitude, speed, mission progress, heartbeat, sharing |
| `shadex link [auto\|usb\|lte\|wifi]` | Show or select the link (`wifi` = ELRS). Auto order is USB, LTE, ELRS |
| `shadex share [on\|off]` | Web live sharing |
| `shadex mission read [--out file.plan]` | FC mission table |
| `shadex mission list` · `show <name>` · `check <file\|name>` | List, show and check missions in `missions/` |
| `shadex mission upload <file\|name> [--yes]` | Check, confirm (y/N), upload, then read back, commit and push. Refused while armed |
| `shadex mission save <name> <file.plan>` | Save into `missions/` with a number prefix |
| `shadex check [-t sec]` | Preflight check. Exit code 0 GO, 1 NO-GO, 2 needs review |
| `shadex logs` | Log list |
| `shadex logs sync [--dry]` | FC logs to the lab server (fetches and uploads only missing ones, applies the outdoor test and assigns numbers). Refused while armed |
| `shadex tiles prefetch [--lat --lon --radius-km --zoom]` | Pre-download airfield tiles |
| `shadex run` | Windowless app: starts the backend and sends alive every second. Ctrl-C while armed asks once more |

Mission names can be given as `02-hover-test`, `02` or `hover-test`.

## GCS heartbeat

Only the app on rim3 sends it. It stops when the window's alive signal has been missing for 3 s (the FC then
returns to launch after 10 s). Status: `GET /api/hb`. The reference is [DESIGN.md heartbeat](DESIGN.md#하트비트).

Safeguards (2026-11-18):

- **The cockpit signal is the basis.** Without the signal the fully loaded cockpit sends every second, there is no
  alive (a broken screen sends no heartbeat).
- **A stalled screen is reloaded by the app immediately**: when the signal is missing for 3 s (10 s for a freshly
  loaded screen), at most once per 20 s, so it recovers before RTL (about 13 s).
- **Screen files are those from app start only.** A reload in flight does not pick up files changed by `git pull`
  or editing. A new screen requires restarting the app.
- **Termination signals (SIGTERM, SIGINT, SIGHUP) go through the same confirmation as closing the window.** The
  backend ignores SIGTERM; the app shuts it down by closing its stdin. `kill -9` cannot be intercepted.
- **The log is `~/.cache/shadex/app.log`** (app and backend together, rotated to `.1` above 20 MB), so the app does
  not hang when the output pipe breaks after the screen locks.

> [!WARNING]
> If the backend dies and restarts, it loads the code on disk. Do not run `git pull` on rim3 during a flight.

## Remote app on ku, gram and sw

The same app started on ku, gram or sw runs in remote mode. It is remote whenever the hostname is not `rim3`
(override with `SHADEX_ROLE`). The screen is the same as the rim3 app; `/api/*` is forwarded to the **aircraft Pi5
backend** at its Tailscale address (`100.113.82.108:4500`, `SHADEX_MASTER`).

> [!IMPORTANT]
> Reading or uploading FC missions and writing FC values is done only by the rim3 app (2026-11-08). The Pi5 backend
> refuses with `SHADEX_FC_CONTROL=0` (403), and the remote app has no such buttons.

Viewing, editing and checking stored missions, sharing, preflight checks, log upload and the camera all work. The
camera is one PC at a time: until the PC that turned it on turns it off, other PCs see "in use" (`사용 중`).

**Recorded video stays in `~/Videos/shade01/` on the PC that played it** (2026-11-18). It is downloaded from the
Pi5 on first playback and never deleted (manage the disk yourself). Files in the old location
`~/.cache/shadex/camrec/` are moved there when the app starts. Originals on the Pi5 are deleted after 30 days.

- The Pi5 entry point accepts only addresses in `SHADEX_PEERS` (default ku-dgs1, rim3, gram, sw) and rejects
  `alive` (heartbeat), static files and browser requests.
- The remote app polls only while running: live state twice per second (gzip, about 1 KB) and status fields every
  2 s. It stops polling while the window is hidden.
- Map tiles are fetched by that PC; the log list and playback come from the website (lab server). The Pi5 LTE
  uplink is not used for them.
- Install: `git pull`, then `shadex/scripts/install-desktop.sh` (npm ci on first start).

## Debugging

Viewing the app window from another PC. The app opens remote debugging only on `127.0.0.1:9222` (rim3 loopback).
From gram or another PC:

```bash
ssh -N -L 9222:127.0.0.1:9222 rim3@rim3
```

In Chrome, open `chrome://inspect`, add `localhost:9222` under Configure, then click inspect under "SHADE01". This
shows the real app window's screen, console and network.

> [!WARNING]
> DevTools attaches to the live app window, so buttons and console commands act on the real aircraft (mission
> upload and so on). Use it only for viewing and debugging.

## Tests

```bash
.venv/bin/python -m pytest shadex/backend -q
.venv/bin/python -m pytest shadex/cli -q
.venv/bin/python -m pytest tools/access -q    # Cloudflare Access service token (web host only)
.venv/bin/python shadex/tools/prefetch_tiles.py --lat 35.1811 --lon 128.5538 --radius-km 2 --zoom 14-19 --dry
```
