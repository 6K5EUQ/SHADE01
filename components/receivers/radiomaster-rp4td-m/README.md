# RadioMaster RP4TD-M ExpressLRS receiver

RadioMaster ExpressLRS 2.4GHz mini true-diversity receiver. It is the RC and telemetry receiver of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md); the transmitter is the ELRS module built into the
[RadioMaster Boxer](../../transmitters/radiomaster-boxer/README.md).

## Specifications

| Item | Value |
|---|---|
| MCU / RF chip | ESP32 / SX1281 ×2 (true diversity) |
| Antennas | 65mm 2.4GHz T-type ×2 |
| Maximum update rate | 500Hz / F1000Hz |
| Telemetry RF power | Up to 2×10mW |
| Operating voltage | DC 5.0V |
| Weight | 1.00g (without antennas) / 3.30g (with antennas) |
| Board | 18.10 × 16.00 × 2.00mm |
| Firmware target | RadioMaster RP4TD-M 2400 RX |

## Current configuration

| Item | Value |
|---|---|
| Receiver firmware | ExpressLRS 3.5.6 (ee188b) ISM2G4, official build unchanged |
| Serial Protocol | MAVLink |
| Binding | Bind phrase, stored as Persistent. Bound UID `45,5,9,157,112,199` |
| TX (built into Boxer) | Unified 4.1.0 custom build, Link Mode = MAVLink, with the [battery telemetry patch](../../transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md) |
| Link | Packet Rate 333Hz Full / Telem Ratio 1:2 / 13211bps (downlink ceiling 1651 B/s) |
| Backpack | 1.5.9, Telemetry = wifi. The `shadex-link` service on rim3 wakes it and receives from it ([DESIGN](../../../shadex/DESIGN.md)) |
| FC port | TELEM1 (UART7), `MAV_0_CONFIG=101`, `SER_TEL1_BAUD=460800`, `MAV_0_RATE=1400`, `MAV_0_FORWARD=0` |

RC control and telemetry share a single MAVLink link. The PX4 firmware on the FC (37e76b278a) does not include
`crsf_rc`.

The receiver does not need the battery telemetry patch: the MAVLink-to-CRSF conversion happens only in the TX.

Link bandwidth and measured throughput: see the ELRS section of [OPERATIONS.md](../../../OPERATIONS.md).

## Installation in this aircraft

### Wiring to the FC (Pixhawk 6C Mini TELEM1)

| RP4TD-M pad | → | TELEM1 pin | Signal |
|---|---|---|---|
| VCC (5V) | → | 1 | VCC +5V |
| GND | → | 6 | GND |
| TX | → | 3 | UART7_RX |
| RX | → | 2 | UART7_TX |
| — | | 4, 5 | Not connected (CTS/RTS) |

- TX and RX are crossed. The supplied cable has four bare wires (red/green/white/black) soldered to the receiver pads
  and a crimped 6-pin JST-GH on the FC end.
- Which of green/white is TX was not read from the silkscreen. The receiver works with green and white swapped and
  re-wired (2026-08-19). Swapping them causes no damage (3.3V logic).
- 5V comes from TELEM1 pin 1. There is no separate BEC.
- Soldering: tip 1mm or smaller, 300–330℃, under 2 s per pad. Afterwards check adjacent pads for shorts and insulate
  the whole board with heat-shrink.

### Binding

- Binding uses a bind phrase. A receiver with a phrase set does not enter manual binding mode. If the LED stays on
  `Green heartbeat` (Web update mode), the phrase does not match.
- LED `Triple blink then pause` means a Model Match mismatch. Model Match is not used.
- After reflashing the TX, only the TX side needs to be re-bound; see the
  [procedure](../../transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md#-플래시-후-바인딩-재설정-필요).

## Known issues

### "Sensor lost" was not bandwidth saturation

The repeated "Sensor lost" message on the transmitter was caused by `MAV_0_FORWARD=1` (2026-09-09). USB bridge
traffic was forwarded to TELEM1 and used 95% of the link. After setting it to `0`: `txbuf` 100,
`rate_multiplier` 1.000, `BAD_DATA` 0.

The earlier diagnosis of "250Hz / 615 B/s / 96% saturation" was wrong. Do not cite it.
History: [FC_CHANGELOG](../../../FC_CHANGELOG.md#-2026-09-09--sensor-lost-원인-규명과-해결-mav_0_forward--extrastxt--mav_0_rate).

Related behaviour:

- `MAV_0_RATE` applies only to the TELEM1 instance and takes effect only after an FC reboot (`_datarate` is read
  once at start-up). It cannot be verified while watching over USB.
- PX4 throttles the send rate from `RADIO_STATUS.txbuf`: ×0.80 when `txbuf<25`, recovering only by ×1.025 when
  `>50`, with a floor of 0.05 (`mavlink_main.cpp`).
- Telem Ratio 1:2 is already the maximum. More telemetry would need Packet Rate 500Hz, which reduces range.

## History

| Date | Event |
|---|---|
| 2026-08-19 to 08-21 | Installed in the aircraft; TELEM1 wiring and binding |
| 2026-09-09 | "Sensor lost" fixed with `MAV_0_FORWARD=0` |

One unit owned, installed in the aircraft.

## References

| Content | File |
|---|---|
| Specifications and dimensions | [images/02-specifications-and-tcxo.png](images/02-specifications-and-tcxo.png), [images/03-specs-weight-size-package.png](images/03-specs-weight-size-package.png) |
| WebUI main page (3.5.6) | [images/webui-rx-main-fw356.jpg](images/webui-rx-main-fw356.jpg) |
| WebUI: Binding storage, Bound UID | [images/webui-rx-binding-storage.jpg](images/webui-rx-binding-storage.jpg) |
| WebUI: Serial Protocol | [images/webui-rx-serial-protocol.jpg](images/webui-rx-serial-protocol.jpg) |
| WebUI: Model Match / Force telemetry off | [images/webui-rx-modelmatch-forcetelem.jpg](images/webui-rx-modelmatch-forcetelem.jpg) |
| Manufacturer manual | [RP4TD-manual.pdf](RP4TD-manual.pdf) |
