# PC direct-link bridge

Connects the FC **directly to rim3 over USB** and relays that serial port to localhost UDP. rim3 is the only PC with
two-way links to the aircraft (USB, the ELRS backpack and the aircraft Pi5 over LTE).

```text
FC ─USB─ mav_bridge (127.0.0.1:14550) ─► tracker 127.0.0.1:14551 (read-only, USB path)
                       ▲
                       └─ shadex-link connects as a peer (uplink for the SHADEX app and QGC)
```

The web relay is run by the aircraft Pi5, not by rim3 (2026-11-06). The Pi5 holds the FC over UART (USB as backup)
and runs **the same `mav_bridge.py`** ([`pi/shade-bridge.service`](../pi/shade-bridge.service)). The Pi5 sends to its
local tracker (`127.0.0.1:14551`) and listens on its Tailscale address (`100.113.82.108:14550`), allowing uplink only
from the rim3 link service (the LTE path). The bridge on rim3 is the USB path (ground work) and listens on localhost
only.

## Usage

It normally runs as a systemd service ([below](#installation-systemd-user-service)). To start it by hand:

```bash
./shade-bridge/pc_bridge.sh
```

It only picks up this aircraft's FC (Pixhawk 6C) by its by-id link (`/dev/serial/by-id/usb-Auterion*v6C*-if00`).
**It searches with this pattern every time it opens the port**: at power-on the FC first enumerates under the
bootloader name (`usb-Auterion_PX4_BL_FMU_v6C.x`) and then changes to `PX4_FMU_v6C.x`. The bootloader name is
skipped. `ttyACM*` devices are not scanned. If the device is present but no FC data arrives for more than 30 s, the
bridge exits and systemd restarts it 3 s later.

If the first FC heartbeat after opening is not PX4 VTOL (autopilot=12, type=22), the bridge does not relay and
closes the port (it checks again every 30 s). Until the FC is confirmed, GCS commands are not sent to it either.

## Relay targets

The `TARGETS` array in `pc_bridge.sh`. **It contains only `127.0.0.1:14551` (the rim3 tracker).**

> [!WARNING]
> Do not add other PCs (2026-10-12). Behind the LTE dongle, Tailscale went through the Tokyo relay and used about
> 186 KB/s of uplink (about 670 MB per hour). Viewing is done on the website and control in the SHADEX app.

`14551` is a read-only slot: `READONLY_PORTS` in `mav_bridge.py` does not forward UDP from that port to the FC.

## Record FC changes

> [!IMPORTANT]
> This bridge has an open uplink, so **a single `PARAM_SET` changes the aircraft configuration.** After any change,
> record the time (KST), PC, path, value and reason in [`FC_CHANGELOG.md`](../FC_CHANGELOG.md), then commit and push.
> **Read it before working, too.**

## Configuration

### Exposure

The bridge writes received UDP **to the FC as is, without parsing it.** Anyone who can reach this port can ARM,
change mode or upload missions. PX4 has no signing or authentication here. Therefore:

- **It binds to `127.0.0.1` only** (2026-10-16), via `Environment=MAV_BIND=127.0.0.1` in
  `~/.config/systemd/user/shade-bridge.service.d/bind.conf`.
- UDP from outside the allowed senders is dropped (fixed targets and `127.0.0.1` are included automatically).
- Without `MAV_BIND` it looks up the Tailscale address and binds there. If none is found it waits instead of falling
  back to `0.0.0.0`, because a wildcard bind would also take the backpack AP address (`10.0.0.x`).

| Environment variable | Meaning |
|---|---|
| `MAV_BIND` | Bind address. rim3 uses `127.0.0.1`; the Pi5 uses its Tailscale address `100.113.82.108` (uplink from rim3 only via `MAV_ALLOW`) |
| `MAV_ALLOW` | Additional allowed senders (comma-separated) |
| `MAV_ALLOW_ANY=1` | Disables the sender check. **Do not use** |
| `MAV_SERIAL` | Serial path. If set, use the by-id link (`ttyACMn` can go to a different device after replugging) |
| `MAV_SERIALS` | Priority list `path@baud,…` (`usb` = by-id). The first is primary; after 5 s without data it moves to the next candidate, and while on a backup it checks the primary for a heartbeat every 30 s and switches back. The onboard Pi5 uses `/dev/ttyAMA0@921600,usb` ([pi/](../pi/README.md)) |
| `MAV_STAMP_MAX_MS` | Allowed delay for LTE uplink (default 1000). See [Dropping late uplink](#dropping-late-uplink-2026-11-18) |

Check the bind address in the start-up log:

```bash
journalctl --user -u shade-bridge | grep "udp=" | tail -1
#   udp=127.0.0.1:14550 (MAV_BIND 지정)   expected
ss -ulnp | grep 14550                      # must be 127.0.0.1:14550
```

### Dropping late uplink (2026-11-18)

The rim3 link service (`shadex-link`) prefixes each datagram it sends over LTE with `SXT1` plus the send time
(float64 seconds). The Pi5 bridge (`StaleGate`) strips this and **does not write to the FC** anything that arrives
more than `MAV_STAMP_MAX_MS` later than the usual delay, heartbeats included. The reason: when Tailscale goes through
the Tokyo relay (DERP, TCP), packets pile up while LTE stalls and then arrive all at once (on 11/17 all 1728 s of the
flight were relay:tok). The usual delay is the minimum over received packets in the last 30 s, so the two PCs' clocks
do not need to agree. If only late packets arrive for more than 10 s, it assumes the clock jumped and re-establishes
the baseline. Datagrams without the prefix (check tools and the like) pass as before. Journal message:
`늦은 상행 버림` (late uplink dropped). The same bridge logs one `UART 손실` (UART loss) line for every second in which
the UART loss counters (overrun, frame) increase.

> [!IMPORTANT]
> Start the Pi5 bridge before the rim3 link service. An older bridge writes the prefix to the FC as is.

## QGC autoConnect fights over the serial port on the PC with the FC

With `autoConnectPixhawk=true`, QGC tries to **open a USB-connected Pixhawk directly as a serial port.** There is
only one FC USB port and it cannot be shared with the bridge. If QGC takes it, the bridge, tracker and SHADEX app
links all drop.

The bridge opens the serial port with `exclusive=True`, so QGC cannot take it while the bridge holds it. QGC can
still grab it during the **short gap while the bridge restarts** (FC reboot, exit after 30 s without data).

Current values in `~/.config/QGroundControl/QGroundControl.ini` on rim3 (2026-10-18):

```ini
[AutoConnect]
autoConnectPixhawk=true
autoConnectSiKRadio=true
autoConnectUDP=false
```

- To run QGC while the bridge is running, set `autoConnectPixhawk=false` and connect to the shadex-link port.
- `true` is the value for stopping the bridge and connecting QGC directly over USB (firmware, ESC calibration).
- QGC **overwrites its settings on exit.** Close QGC, edit the file, then start and close QGC and check the value
  survived.

## Installation: systemd user service

The unit file is [`shade-bridge.service`](shade-bridge.service).

```bash
mkdir -p ~/.config/systemd/user
cp shade-bridge/shade-bridge.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now shade-bridge      # only on the PC with the FC attached (rim3)
```

Check:

```bash
systemctl --user is-active shade-bridge
journalctl --user -u shade-bridge -n 20 --no-pager
fuser -v /dev/serial/by-id/usb-Auterion*v6C*-if00   # the bridge (python3) must hold it
```

### Starting it by hand silently kills the service

If the service and a hand-started bridge compete for the same UDP port, the service keeps restarting with
`Address already in use` until it hits the systemd restart limit and stops (2026-09-02, 634 times). **Do not run
both.** When starting it by hand while editing code, first `systemctl --user stop shade-bridge`, and `start` when
done.

### Working directly with the FC (MAVFTP, parameter writes)

The bridge holds the serial port exclusively, so **stop it briefly and always bring it back.** The order (assess
state, stop, do the work, start) and the pitfalls are in
[FC_CHANGELOG, port-using work](../FC_CHANGELOG.md#-포트를-쓰는-작업은-상태-파악--잠시-끄고--우리-것--되살리기).
Use `systemctl --user stop`, not `kill`; with `Restart=always` a killed bridge comes back.

## Troubleshooting

- **dialout group**: without serial access the script says so. Run `sudo usermod -aG dialout $USER` and log in again.
- **Port 14550 must be free**: if another process holds `127.0.0.1:14550`, the bridge fails to bind.
- SSH access: [gcs/ACCESS.md](../gcs/ACCESS.md).

## Why not pymavlink

[`mav_bridge.py`](mav_bridge.py) does not parse frames; it only moves bytes. Its only dependency is `pyserial`
(it decodes the FC heartbeat itself, only to identify the FC).
