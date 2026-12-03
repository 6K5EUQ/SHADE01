# FC tools

Scripts that connect to the flight controller to read or write its SD files, mission and parameters.

## Tools

| Tool | Target | Protocol |
|---|---|---|
| [`fcport.py`](fcport.py) | Picks the FC port: USB id (Pixhawk 6C) and first heartbeat (PX4, VTOL) | — |
| [`extras_push.py`](extras_push.py) | `/fs/microsd/etc/extras.txt` (TELEM1 streams) | MAVFTP |
| [`loggertopics_push.py`](loggertopics_push.py) | `/fs/microsd/etc/logging/logger_topics.txt` | MAVFTP |
| [`mission_push.py`](mission_push.py) | Whole mission (CLI) | MISSION protocol |
| [`missionlib.py`](missionlib.py) | Shared mission read/write, used by `mission_push.py` and the SHADEX backend | MISSION protocol |
| [`param_backup.py`](param_backup.py) | All parameters to `.params` | PARAM |
| [`param_restore.py`](param_restore.py) | `.params` to FC | PARAM |
| [`reboot.py`](reboot.py) | Reboot | — |
| [`elrs_hz.py`](elrs_hz.py) | Measures arrival Hz on the ELRS path (read-only), see [MEASURING.md](MEASURING.md) | Backpack UDP |

`extras_push.py` and `mission_push.py` have three modes, `backup` / `verify` / `push`; only `push` writes to the FC.
On every connection they check `SAFETY_ARMED` and abort if the vehicle is armed.

Missions are documented in [`missions/README.md`](../../missions/README.md), including the allowed commands (84, 85,
3000) and how to write the 5 s hover.

## `extras.txt`

Downloads and uploads `/fs/microsd/etc/extras.txt` on the FC SD card over MAVFTP. This is the script used for the
2026-09-11 change.

> [!WARNING]
> This writes to the FC. Read [`FC_CHANGELOG.md`](../../FC_CHANGELOG.md) first.

### Usage

```bash
# on rim3 (the PC with the FC attached)
systemctl --user stop shade-bridge          # release the port; do not kill

.venv/bin/python tools/fc/extras_push.py backup --backup ~/fc-backup/extras.txt.fcbak-$(date +%Y%m%d-%H%M%S)
.venv/bin/python tools/fc/extras_push.py verify --backup <file above> --new config/extras.txt
.venv/bin/python tools/fc/extras_push.py push   --new config/extras.txt
.venv/bin/python tools/fc/reboot.py         # extras.txt is read only at boot

systemctl --user start shade-bridge         # always restart it
```

### Safeguards

| Check | Behaviour |
|---|---|
| Arm check | Checks `SAFETY_ARMED` on every connection and aborts if armed |
| First line | `verify` compares the `ms5525dso …` line (airspeed sensor start) byte for byte and aborts on mismatch |
| Read-back | After upload, `push` reads the file back over a new connection and compares CRC32 |
| Backup | Do not `push` without a `backup`; otherwise there is nothing to roll back to |

## Known issues

- Reading back on the same session right after `cmd_put` returns `no sessions available`, because the write session
  is not closed. The script opens a new connection. Even with this error the upload may have succeeded; judge only by
  the read-back CRC.
- `-r 0` does not disable a stream; it sets it to `inf`. Use `-r 0.01` to suppress.
- `SET_MESSAGE_INTERVAL` does not change TELEM1. Rates are per MAVLink instance, and the USB link and the bridge are
  both on the USB instance. Only `extras.txt` plus a reboot changes TELEM1.
- The Hz seen over USB is not the TELEM1 Hz. ELRS measurements must be taken on the backpack path.
