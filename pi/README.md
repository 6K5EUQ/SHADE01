# Pi5 onboard companion (`shade01`)

A Raspberry Pi 5 that stays in the airframe as the main onboard computer. It connects directly to the FC (GPS2 UART;
USB during indoor work), provides the LTE link, camera recording, log prefetch and web relay, and is the backend for
the ku, gram and sw apps. Control goes over ELRS; the heartbeat comes from the rim3 app.

## Overview

| Item | Value |
|---|---|
| Access | `ssh shade01@100.113.82.108` (Tailscale node `shade01`); passwordless sudo |
| OS | Ubuntu 26.04, kernel `7.0.0-1020-raspi` |
| Internet | LTE dongle LDW931-K (KT) on USB `enx344b50000000`, DHCP `192.168.0.100`, comes up without configuration |
| LTE priority | [`lte-failover`](lte-failover.sh) service, see [LTE failover](#lte-failover) |
| Dongle admin | `http://192.168.0.1` (from the Pi), default account `admin`, see [Dongle Wi-Fi](#dongle-wi-fi) |
| Dongle driver | 16 KB receive backport, [`rndis-agg/`](rndis-agg/README.md). Without it the downlink is about 90 KB/s |
| FC connection | Main: GPS2 UART on `/dev/ttyAMA0` at 921600. Backup: USB (`/dev/ttyACM0`) |
| FC bridge | `shade-bridge`, see [FC bridge](#fc-bridge) |
| Python | `~/shade-venv` (pymavlink, pyserial) |
| Repository | `~/SHADE01`; push from rim3 with `git push ssh://shade01@100.113.82.108/home/shade01/SHADE01 main` |

## Wiring

| Pi 5 pin | Direction | GPS2 pin |
|---|---|---|
| 8 (TX) | → | 3 |
| 10 (RX) | ← | 2 |
| 6 (GND) | — | 6 |

> [!WARNING]
> Never run a serial console on `ttyAMA0`. With a console attached, the FC's 921600 data is read as break / SysRq and
> the Pi hangs (this happened on 2026-11-06). Disabled in: `/boot/firmware/current/cmdline.txt` and `old/cmdline.txt`
> (`console=serial0,115200` removed), `serial-getty@ttyAMA0` masked, `/etc/sysctl.d/90-no-sysrq.conf`
> (`kernel.sysrq=0`). After a kernel upgrade, check that the console has not come back in cmdline.

## Services

| Service | Type | Unit file |
|---|---|---|
| `shade-bridge` | system | [`shade-bridge.service`](shade-bridge.service) |
| `lte-failover` | system | [`lte-failover.service`](lte-failover.service) |
| `ups-log` | system | [`ups-log.service`](ups-log.service) |
| `net-log` | user | [`net-log.service`](net-log.service) |
| `ncell-log` | user | [`ncell-log.service`](ncell-log.service) |
| `shadex-cam` | user | [`cam/shadex-cam.service`](cam/shadex-cam.service) |
| `shadex-backend` | user | [`shadex-backend.service`](shadex-backend.service) |

Install commands are in the header comment of each unit file.

### FC bridge

`shade-bridge` (system service) uses the UART as main link, falls back to USB after 5 s without data, and checks every
30 s whether the main link is back. It listens on UDP `100.113.82.108:14550` (Tailscale; uplink is accepted only from
rim3 `100.117.47.105`) and forwards to `127.0.0.1:14551` (the local Pi5 tracker, read-only).

### LTE failover

The `lte-failover` service turns Wi-Fi off after 3 consecutive successful LTE pings and turns it on when LTE has been
down for more than 1 minute. It does nothing while armed or when the arm state is unknown, and it does not take `wlan0`
down while `wlan0` is attached to the Osmo Nano (2026-11-28). Routing also prefers LTE
([`20-lte.network`](20-lte.network), metric 100 vs. Wi-Fi 600). At boot the dongle comes up about 20 s late, and the Pi
connects over Wi-Fi in the meantime.

### Status log

[`ups-log`](ups-log.py) (system service) records every second: UPS voltage, charge, external power (GPIO6), CPU
temperature and load, RAM, to `/var/log/shade-ups/YYYY-MM-DD.csv`. Past days are gzipped and deleted after 7 days.
Charge `pct` comes from the fuel-gauge chip, because while charging the voltage sits at 4.20 V and cannot be used.
`state` is `bat`, `chg` or `hold`.

Charge control (X1202 GPIO16): charging stops (`hold`) when the chip reads 90% or more and resumes below 80%
(2026-11-30). EEPROM `PSU_MAX_CURRENT=5000` (2026-11-30).

### Network log

[`net-log`](net-log.py) (user service) records every second, to `~/shade-net/YYYY-MM-DD.csv`, kept 30 days:

- LTE RSRP, RSSI, signal bars, cell ID, connection state (from the dongle, every 5 s)
- LTE SINR and RSRQ (added 2026-11-28)
- ping in ms to rim3 and the lab server (`x` = lost)
- Tailscale path (direct / relay)
- LTE transmit / receive B/s
- arm state

It exists to separate the causes of LTE dropouts in flight (2026-11-11).

[`ncell-log`](ncell-log.py) (user service, 2026-11-28) records the modem's raw replies to neighbour-cell AT commands
every 2 s to `~/shade-net/ncell/YYYY-MM-DD.csv`, kept 30 days.

### Camera

[`shadex-cam`](cam/shadex_cam.py) (user service), IMX219.

| Mode | Format | Notes |
|---|---|---|
| Recording while armed | 1080p 30 fps H.264, ultrafast crf26 | Raised from 720p on 2026-11-10. Writes `~/shade-cam/rec/YYYYMMDD_HHMMSS.mp4` (fragmented mp4, about 1.3 cores). Deleted automatically after 30 days. If the link drops and the arm state is unknown, recording continues for 10 more minutes |
| Live view | 1280×720 15 fps MJPEG | Only while the app's camera button is on. Served through the Pi5 backend at `/api/cam/live`. When disarmed, only the stream runs, no recording |

Live view adapts to the network, and telemetry takes priority (2026-11-18): the stream steps down as soon as the
net-log rim3 round trip exceeds 0.4 s, pauses (one frame every 5 s) above 1 s or on loss, and steps up one level only
after 30 s of good link below 0.25 s. While armed the ceiling is 640×360 10 fps. Live view serves one PC at a time
(whichever opened it first) and stops within 5 s after the app goes away.

The old phone camera service `shade-cam` (`~/SHADE_APP/cam`) could not share the camera and was turned off (2026-11-08).

## Notes

- Over LTE, Tailscale goes through the Tokyo relay (DERP): 120–180 ms latency (about 8 ms direct over Wi-Fi). This is
  not the cause of any speed limit.
- Wi-Fi (`wlan0`) has only `eduroam` and `iptimE` in netplan. Where neither is present it stays off and only scans.
  `iw` is not installed; scan with `sudo wpa_cli -i wlan0 scan`, then `scan_results`.
- `~/SHADE_APP` is for the phone app. Its `shade-cam` service is disabled; the camera is used by `shadex-cam`.
- Disabled to avoid downloads in flight (2026-11-07): Tailscale auto-update (`tailscale set --auto-update=false`,
  check only) and `fwupd-refresh.timer`. apt auto-update and snap were never present. Update Tailscale on the ground
  with `sudo tailscale update`.
- `ModemManager` is stopped and masked (2026-11-06): it can send AT commands to the FC USB serial (`ttyACM0`). The
  dongle is RNDIS and does not need it.

### Dongle Wi-Fi

> [!WARNING]
> Turn off the dongle's Wi-Fi before flight. It is 2.4 GHz, next to ELRS (2.4 GHz).

The app's check tab looks at the dongle and Pi5 Wi-Fi and gives NO GO if either is on or if the dongle USB is missing.
The **OFF** button turns it off, but only when the dongle is attached to the Pi5 over USB and LTE is up; otherwise the
Pi5 is connected through that Wi-Fi and would drop. Turn it back on from the dongle admin page.
