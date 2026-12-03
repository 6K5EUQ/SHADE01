# web: shade01.shade-signals.com flight log viewer

Upload a log and it appears in the list; open it to get an analysis page where the track on the map and the
time-axis charts play back in sync. Parsing uses the repo's own [`tools/qgclog`](../tools/qgclog/).

Viewing is public. Only uploading needs the shared password.

## Pages

```text
Cockpit   https://shade01.shade-signals.com/                    home: 3D aircraft + live, mission, logs (/cockpit is the same page)
List      https://shade01.shade-signals.com/analysis/log
Analysis  https://shade01.shade-signals.com/analysis/log/<id>   ?t=113.5 starts at that moment
Compare   https://shade01.shade-signals.com/analysis/compare?a=<id>&b=<id>
Intro     https://shade01.shade-signals.com/intro               system overview: aircraft, payload, LOB to FIX
Health    https://shade01.shade-signals.com/api/health
```

The old `/log/<id>` and `/compare` URLs return a 301 to the new locations.

> [!IMPORTANT]
> The website is read-only. Mission editing, upload, preflight checks and sharing are done only in the
> [SHADEX app](../shadex/README.md); those features are enabled only when the same cockpit files are loaded with `?app=1`.

## Cockpit `/` (2026-09-26)

An aircraft status screen in the style of the Tesla Model 3/Y light mode. It is a single page,
`web/public/cockpit.html`. When no aircraft is connected the live fields show `—`.

Endpoints it reads:

| Path | Content |
|---|---|
| `/api/live/state` | Live state (pushed by the aircraft Pi5) |
| `/api/logs` · `/api/logs/<id>/sum` | Log list and summary |
| `/api/playback/*` | Log playback, forwarded to `127.0.0.1:4401` (`shade-playback`, `mav_live.py`) |
| `/api/cam/recs` · `/api/cam/rec/<name>` | Onboard recording list and file (Range requests). Only recordings the Pi5 uploaded together with a log upload. The website has no live video path |
| `/terrain/dem.json` · `/terrain/dem.bin` | Mission terrain ([terrain/README.md](public/terrain/README.md)) |

### Features

- **Tabs**: Flight, Check (app only), Mission, Logs. By default none is selected (no info card or tiles).
  Pressing the selected tab again deselects it. On the website the Mission tab is view-only.
- **Views**: Aircraft, Space, Map. Pressing and releasing the left Ctrl key on its own cycles through them in that order.
- **3D model**: `web/public/model/striver.glb`. Its source is the Blender script
  [`web/model/striver.py`](model/striver.py) that generates it. Dimensions come from the manufacturer's plan drawings
  (`airframes/striver-mini-vtol/images/02-structure-*`); paint and markings come from photos of the aircraft
  (2026-09-26): all white, registration number `C2NV2850087` on the top of the right wing, and the aircraft name
  `SHADE01` in the same lettering on the top of the left wing. To change the model, edit the script and rebuild it
  (Blender 4.5):

  ```bash
  ~/tools/blender-4.5.9-linux-x64/blender -b -P web/model/striver.py -- web/public/model/striver.glb [/tmp/preview.png]
  ```

  The page finds parts by node name: `rotor_LF/RF/LB/RB`, `prop_nose`, `gps`. Renaming them silently disables rotor
  spin and part highlighting.
- three.js **0.186.1** (`vendor/three/`, including GLTFLoader) and the Inter font (`vendor/inter/`) are vendored.
  No CDN is used (same rule as anime.js).
- **Home screen**: only the aircraft is shown, large, with the SHADE SIGNALS wordmark at bottom centre (it can be
  dragged to rotate). Clicking the aircraft makes it fly off along its nose direction and disappear (it tilts only as
  much as it was rotated up or down), the dashboard opens, and the aircraft flies back in from behind, circles and
  settles. Opening with `#pf` or `#map` skips this.
- The GPS field in the top bar is `satellites (horizontal error m)`, e.g. `32 (0.2)`.
- Drag the aircraft to rotate, mouse wheel or two fingers for distance, double-click for the tab's default view.
  With live data it tilts with attitude (roll/pitch), and while ARMED the rotors spin with motor output.
- **Bays**: clicking one of the six bays (nose, battery, power distribution, payload, FC, GPS) highlights it, lifts the
  top hatch and makes the fuselage translucent to show the internal parts at real size. The part summaries are in
  `BAYS` and `TAB_INFO` in `cockpit.js`, sourced from `components/*/README.md`. Update them when a part changes.
- **Control surfaces** (ailerons, elevators, rudder) move with the servo outputs. Values are `d.servos` (−1 to +1,
  neutral 1500 us): live from `SERVO_OUTPUT_RAW` in `mav_live.py` (MAIN1/2 ailerons, port 1 = AUX1 to AUX3 elevators
  and rudder), playback from the two `actuator_outputs` instances in `playback.py`. Cruise motor is `d.cruise`
  (MAIN8 %). PX4 does not send the AUX stream, so in live mode only the ailerons move (playback has AUX). Direction
  (`SURF_DIR`) and left/right mapping (`SURF_SRC`) have not yet been checked against the aircraft.
- **Predicted path**: from the ground velocity vector (`vx`, `vy`) and turn rate, 3 s ahead, with an arrowhead every
  0.5 s. Off below 0.8 m/s. It is a prediction, not the planned route.
- **Ground and home**: the floor is ground fixed to home (FC `HOME_POSITION`) and the aircraft stays in the centre.
  Ground, home, altitude and predicted path share **one scale** (`G`, 1 stage unit = 4 m). Scaling any of them
  separately makes home slide across the ground.
- **Motor load**: a motor turns yellow above 70 % and red above 80 % (same thresholds as the local tracker `live.js`).
  The motor diagram on the left and the 3D rotors (disc and value) use **the same function** (`thr`). The value is
  shown above the rotor on every tab.
- **Space and Map**: Space lays satellite imagery (Esri World Imagery) on the 3D floor at ground scale; Map is a 2D
  top-down satellite view. The centre is home (the airfield when there is no link,
  `SAT_FIELD` in `cockpit.js`).
- **Camera (log playback)**: the camera button appears only during log playback; it plays the onboard recording
  (`/api/cam/recs`) that covers that flight time, synchronised to the playback time.
- **Playback**: clicking a log in the Logs tab list opens the playback bar at the bottom. The server looks logs up
  only by `?name=` and has no "open file", so **each viewer plays back independently**. On open the page fetches the
  whole flight from `/api/playback/frames` and interpolates in the browser.
- **Check** tab: app only. Verdicts come from [`tools/preflight/`](../tools/preflight/README.md).

## Intro page `/intro`

A one-page system overview. It is the single file `web/public/intro.html`, routed to `/intro` by `server.js`.
Animation uses **anime.js 4.5.0**, vendored in `web/public/vendor/animejs/` instead of loaded from a CDN (same rule
as Leaflet).

- `web/package.json` and `package-lock.json` are committed to record versions. `web/node_modules/` is in
  `.gitignore`; installed packages are not committed.

> [!WARNING]
> Do not verify the page headlessly with `--virtual-time-budget`. It only fast-forwards `setTimeout`; anime's rAF
> engine stops at the first frame, so you capture a still image and mistake it for a pass. Use
> [`tools/web/cdpshot.py`](../tools/web/cdpshot.py), which waits in real time over CDP:
>
> ```bash
> .venv/bin/python tools/web/cdpshot.py http://127.0.0.1:4400/intro.html /tmp/intro.png 12
> ```
>
> It needs `websocket-client`, which is in `.venv` but not in the system Python.

## Live relay `/api/live/*`

Where the cockpit reads live values. The aircraft Pi5's `shade-livepush` (`web/live/livepush.py`) uploads over LTE
every 0.1 s, gzip-compressed and incremental. The **Share** (`공유`) button in the SHADEX app on rim3 turns this
service on the Pi5 on and off (off by default; the old relay on rim3 was turned off on 2026-11-06).

The relay runs on the aircraft Pi5 (`shade01`). The FC is connected to the Pi5 over UART/USB and the Pi5's local
tracker reads it. rim3 is the ground station and receives over USB, LTE and ELRS separately, but does not upload to
the website. **The lab server cannot see the FC directly**; it only holds what the Pi5 pushes. Therefore:

- If the live fields show `—`, first check whether **Share** is off in the app. Next, check whether the Pi5 is off
  or has no LTE.
- Running the relay on a PC without the aircraft is pointless; no aircraft is attached to it.

```text
[FC] ─UART/USB─> [Pi5 :4400] ──HTTPS POST 0.1 s (LTE)──> [lab server] ──> cockpit (/)
      aircraft     onboard                                 ku-labserver
[FC] ─USB·LTE·ELRS─> [rim3 :4400]   ground station screen and app (not uploaded to the web)
```

The path is **one-way only**. The Pi5 only pushes up; there is **no** path from the website to the aircraft.
`server.js` has no socket code, `livepush.py` opens nothing toward the FC, and the tracker (`mav_live.py`) still has
zero lines that write to a socket. There is structurally no way to ARM or change mode from the website.

| | |
|---|---|
| Viewing | **Public**, like the rest of the site |
| Uploading | Requires `LIVE_PUSH_KEY` (`web/.env` on the server, `~/.config/shade-live.env` on the Pi5) |
| On loss | After 12 s it shows disconnected (`끊김`). The last values remain, but `live=false` makes the screen state that it is frozen |

## Troubleshooting

- **403 on live push with a correct key**: Cloudflare blocks the `Python-urllib` User-Agent (`error code: 1010`).
  The 403 looks like a key error but is unrelated to the key. This is why `livepush.py` sends its own User-Agent.
