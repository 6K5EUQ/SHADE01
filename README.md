# SHADE01

Operations repository for one self-built VTOL UAV (Makeflyeasy Striver Mini, 4+1): flight data collection, analysis and visualization.

**[Cockpit](https://shade01.shade-signals.com)** · **[Flight logs](https://shade01.shade-signals.com/analysis/log)** · **[System overview](https://shade01.shade-signals.com/intro)**

![In flight](docs/images/00-flight.jpg)

```mermaid
flowchart LR
  FC["FC · PX4"] -- "USB / ELRS" --> PC["Ground PC<br/>MAVLink receiver"]
  FC -- "GPS2 UART" --> PI["Onboard Pi5"]
  PI -- "LTE · Tailscale" --> PC
  PI -- relay --> SV["Own server"]
  LOG["Flight log .ulg"] -- upload --> SV
  SV -- "Cloudflare Tunnel" --> WEB["shade01.shade-signals.com"]
```

## Features

### 3D cockpit

[shade01.shade-signals.com](https://shade01.shade-signals.com)

![Cockpit start screen](docs/images/06-cockpit-start.jpg)

Draws vehicle attitude, motor load, predicted path and home position, live or while replaying a past flight.

| Replay on satellite map | Motor load · predicted path · home |
|:---:|:---:|
| ![Cockpit satellite map](docs/images/07-cockpit-replay.jpg) | ![Cockpit 3D replay](docs/images/10-cockpit-replay-3d.jpg) |
| **Power train · rotor directions** | |
| ![Cockpit power](docs/images/09-cockpit-power.jpg) | |

### Flight log analysis

[shade01.shade-signals.com/analysis/log](https://shade01.shade-signals.com/analysis/log)

Uploaded logs are parsed automatically. The list shows maximum altitude, maximum speed, flight time and maximum current
per flight; current at a hazardous level is shown in red.

![Flight log list](docs/images/02-loglist.png)

The flight path is drawn on a map and replayed together with charts. Altitude, speed, attitude, stick input, motor output,
power, vibration, link, GPS quality and sensor disagreement can be overlaid to trace the cause at a given moment.

![Flight analysis](docs/images/03-analysis.png)

### Preflight check

The check tab in the SHADEX ground-station app cockpit reads the FC, checks failsafe, geofence, GPS, battery and sensor
state, and gives a go / no-go verdict. The web cockpit has no check tab. The same check runs in a terminal as
`./shade01 test` ([`tools/preflight/`](tools/preflight/README.md)).

### Application concept: SIGINT reconnaissance UAV

[shade01.shade-signals.com/intro](https://shade01.shade-signals.com/intro)

![System overview](docs/images/05-intro.png)

## Aircraft specifications

| Item | Value |
|---|---|
| Airframe | Makeflyeasy [Striver Mini VTOL 4+1](airframes/striver-mini-vtol/README.md), wingspan 2100 mm, fuselage 1200 mm |
| Weight | Max takeoff 6.98 kg · max payload 1 kg |
| Cruise | 18–21 m/s · max takeoff altitude 3000 m |
| VTOL motors | [MFE M4112 KV460](components/motors/mfe-m4112-kv460/README.md) ×4 |
| Cruise motor | [MFE X4120 KV430](components/motors/mfe-x4120-kv430/README.md) ×1 |
| VTOL ESC | [MFE ESC 650](components/esc/mfe-esc-650-50a/README.md) 6S 50A ×4 |
| Cruise ESC | [MFE ESC 6100](components/esc/mfe-esc-6s-100a/README.md) 6S 100A ×1 |
| Servos | [MFE S3054](components/servos/mfe-s3054/README.md) digital full-metal ×5 |
| Flight controller | PX4 v1.17.0 · [Holybro Pixhawk 6C Mini](components/fc/holybro-pixhawk-6c-mini/README.md) |
| GPS | [Holybro M10N](components/gps/holybro-m10n/README.md) (GNSS + compass) |
| Power | [Holybro PM08](components/power/holybro-pm08-can/README.md) DroneCAN |
| Battery | [Fullymax 6S 16000mAh](components/batteries/fullymax-6s-16000mah/README.md) 25C (XT90S) |
| Transmitter | [RadioMaster Boxer](components/transmitters/radiomaster-boxer/README.md) (EdgeTX) |
| Receiver | [RadioMaster RP4TD-M](components/receivers/radiomaster-rp4td-m/README.md), ELRS 2.4 GHz |
| Registration no. | C2NV2850087 |
| Insurance | Bodily injury unlimited (KRW 200 million) · property damage KRW 500 million |

## Links

The vehicle has three links. The ground station is `rim3`; the onboard computer is the Pi5 (`shade01`).

| Link | Path | Used for |
|---|---|---|
| ELRS | Transmitter / backpack ↔ rim3 | Main link; RC and telemetry |
| LTE | FC ─ GPS2 UART/USB ─ Pi5 ═ LTE · Tailscale ═ rim3 | In flight, the denser link ([`pi/`](pi/README.md)) |
| USB | FC directly on rim3 | Ground work: parameters, firmware, log retrieval |

The rim3 link service and tracker receive all three and use one, in the order USB → LTE → ELRS. Missions and commands
go over the link chosen in the same order; heartbeat and RTL go out on every live link. The Pi5 bridge accepts only rim3.
Ports and backpack wake-up: [`shadex/DESIGN.md`](shadex/DESIGN.md). Full link layout: [OPERATIONS.md](OPERATIONS.md).

### ELRS

| Device | Firmware | Setting |
|---|---|---|
| TX (built into Boxer) | Unified 4.1.0 custom ([battery patch](components/transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md); reflashing requires rebinding) | Link Mode = MAVLink |
| RX RP4TD-M | 3.5.6 (ee188b) ISM2G4 | Serial = MAVLink, Bound UID `45,5,9,157,112,199` |
| Backpack | 1.5.9 | Telemetry = wifi |

`Packet Rate 333Hz Full` / `Telem Ratio 1:2` / 13211 bps, giving a downlink ceiling of 1651 B/s.
`MAV_0_RATE=1400` (85% of the ceiling); measured send rate 936 B/s, `BAD_DATA` 0, 94% of the configured Hz arriving
(2026-09-11). Measurement method: [tools/fc/MEASURING.md](tools/fc/MEASURING.md). The Hz seen over USB is not the
TELEM1 Hz.

## Operating limits

- The web is read-only; control is only from the SHADEX app ([`shadex/`](shadex/README.md)) on rim3, ku, gram and sw
  (2026-11-08). The ku, gram and sw apps go through the Pi5 backend. Reading or uploading the FC mission and writing FC
  values is allowed only from the rim3 app; the Pi5 backend returns 403 to the others.
- The web and the app share the cockpit in [`web/public/cockpit.*`](web/public/cockpit.js). Check, mission editing,
  sharing, heartbeat and log upload are enabled only with `?app=1`.
- Only the SHADEX app on rim3 sends the ground-station heartbeat (`NAV_DLL_ACT=2`). With the app (or QGC) closed the
  vehicle will not arm, and closing it in flight triggers RTL after about 10 s. This is intended.
- The web relay (`shade-livepush`) runs on the Pi5 and is switched by the **Share** (`공유`) button in the rim3 app;
  it is off by default.
- The rim3 bridge sends only to the rim3 tracker (2026-10-12). Do not add other PCs' QGC or trackers back to `TARGETS` in
  [`pc_bridge.sh`](shade-bridge/pc_bridge.sh); doing so used about 186 KB/s of LTE uplink. "No link on another PC" is
  this decision, not a fault ([rationale](shade-bridge/README.md#relay-targets)).
- Fixed-wing flight is enabled (2026-11-16): manual transition on the SD switch (CH8, `RC_MAP_TRANS_SW=8`) and mission
  transition via `84`/`85`. Quadchute (15 m · pitch 35° · roll 45° · altitude loss 15 m, then back to quad and RTL,
  2026-11-18) is the safety net. Airspeeds: stall 10, minimum 15 (first-flight margin, originally 13), cruise 20,
  maximum 25 m/s, matched to the manufacturer's ArduPlane 4.6.3 values; transition 17 m/s (2026-11-18, minimum + 2 for
  pitot noise) ([rationale](FC_CHANGELOG.md#2026-11-16-1203--고정익-비행-준비-속도퀵슈트rtl천이-스위치)).
- If USB was unplugged after boot, reboot on battery before starting a mission. USB removal after boot causes mission
  failure (`dataman timeout`) ([OPERATIONS.md](OPERATIONS.md#미션-실패--usb-분리)).
- The airspeed zero drifts with sensor temperature (about −2.5 Pa per °C): `−3.06` was right in September–October,
  `22.41` in November. Cover the pitot tip and run the SHADEX pitot calibration on every fixed-wing flight day. The
  scale (`ASPD_SCALE_1=1.0`) is still open.

> [!IMPORTANT]
> Every change to FC values (parameter writes, calibration, firmware flash, mission or geofence upload, actuator
> remapping) is recorded in [`FC_CHANGELOG.md`](FC_CHANGELOG.md) and committed and pushed. Read it before touching the FC.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r web/requirements.txt

./shade01 test          # preflight check, GO / NO-GO (read-only, 3–6 s)
./shade01 sync          # after a flight: FC -> lab server
./shade01 log list      # list recent flights
./shade01 log 1         # analyse the most recent flight
```

`./qgc` is the older name for the same entry point; both work.

## Repository layout

| Path | Contents |
|---|---|
| [`OPERATIONS.md`](OPERATIONS.md) | Operations detail: vehicle identity, links, current state, before the next flight |
| [`FC_CHANGELOG.md`](FC_CHANGELOG.md) | FC change log; read before any FC work |
| [`FLIGHT-SYNC.md`](FLIGHT-SYNC.md) | After a flight: `./shade01 sync` from FC to the web |
| [`PARSING.md`](PARSING.md) | Log parsing reference; read before reading logs |
| [`shadex/`](shadex/README.md) | SHADEX ground-station app: running, CLI, structure ([design](shadex/DESIGN.md)) |
| [`web/`](web/README.md) | Web cockpit and log analysis server |
| [`shade-bridge/`](shade-bridge/README.md) | FC ↔ UDP MAVLink bridge |
| [`pi/`](pi/README.md) | Onboard Pi5: access, LTE dongle, dongle driver fix |
| [`docs/firmware/`](docs/firmware/BUILD.md) | Firmware build and flash (`.px4` files are not in git) |
| [`missions/`](missions/README.md) | Mission `.plan` files, numbered; how to upload, forbidden commands |
| [`tools/preflight/`](tools/preflight/README.md) | Preflight check: thresholds and verdict logic |
| [`tools/qgclog/`](tools/qgclog/README.md) | PX4 log analyser |
| [`tools/fc/`](tools/fc/README.md) | Tools that connect to the FC |
| [`tools/simcheck/`](tools/simcheck/README.md) | Simulator vs. real flight comparison, mission dry-run |
| [`tools/elrs-backpack/`](tools/elrs-backpack/README.md) | ELRS backpack AP password patch |
| [`skills/`](skills/README.md) | Scripted procedures: preflight, live status, sync, log analysis |
| [`config/SETTINGS.md`](config/SETTINGS.md) | Output mapping and RC mapping structure from the 9/2 snapshot (do not quote values) |
| [`gcs/ACCESS.md`](gcs/ACCESS.md) | Per-PC Tailscale addresses, accounts, constraints |
| [`params/`](params/) | FC parameter snapshots |
| [`airframes/`](airframes/striver-mini-vtol/README.md), [`components/`](components/) | Airframe and component documentation |
| [`print3d/`](print3d/README.md) | 3D-printed model derived from `web/model/striver.py` (in preparation) |
| [`flights/`](flights/) | Per-flight analyses; kept even when the `.ulg` is gone |
