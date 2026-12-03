# RadioMaster Boxer (M2) transmitter

RadioMaster Boxer M2 radio controller, internal RF ExpressLRS 2.4GHz version. Paired with the
[RP4TD-M receiver](../../receivers/radiomaster-rp4td-m/README.md), it controls the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md). One unit owned and in service.

- Operating system: EdgeTX
- Internal ELRS TX: Unified 4.1.0 custom build (see [Custom ELRS firmware](#custom-elrs-firmware)), Link Mode =
  MAVLink, ISM 2.4GHz
- Backpack: 1.5.9, Telemetry = wifi. The `shadex-link` service on rim3 joins the backpack AP, wakes it and receives
  from it ([DESIGN](../../../shadex/DESIGN.md))
- Link: 333Hz Full / 1:2, see the [receiver documentation](../../receivers/radiomaster-rp4td-m/README.md#current-configuration)

## Specifications (M2)

| Item | Value |
|---|---|
| Size / weight | 235×178×77mm / 532.5g |
| Frequency | 2.400–2.480GHz |
| Processor | STM32F407VGT6, 1MB flash, 192KB RAM |
| Internal ELRS update rate | Up to 1,000Hz, output up to 1W, cooling fan |
| Display | 128×64 monochrome LCD |
| Channels | Up to 16 (all 16 reach the FC over MAVLink, `RC_CHAN_CNT=16`) |
| Voltage | 6.6–8.4V DC (2S) |
| Battery | 3.7V Li-ion 18650 ×2 or 2S LiPo. Do not use LiFe or 3.6V/4.10V 18650 cells (damages the charging circuit) |
| Charging | USB-C QC3.0, 2.0A max |
| Module bay | JR-compatible external |

> [!WARNING]
> Do not power on without the antenna attached. The internal RF module will be damaged.

### Controls

| Control | Type |
|---|---|
| SA / SD / SE | 2-position toggle (SE latching) |
| SB / SC | 3-position toggle |
| SF | Momentary |
| S1 / S2 | Dial |
| T1–T4 | Trim |

Channel assignments are in [Switch mapping](switch-mapping.md).

## Installation in this aircraft

| Connected to | Relationship |
|---|---|
| [RP4TD-M receiver](../../receivers/radiomaster-rp4td-m/README.md) | Bound. The receiver connects to [Pixhawk 6C Mini](../../fc/holybro-pixhawk-6c-mini/README.md) TELEM1 over MAVLink (`MAV_0_CONFIG=101`, 460800) |

### Switch mapping

Channel assignments, the RC value convention (up = 1000 / down = 2000), mode latching and RTL:
[Switch mapping](switch-mapping.md).

### Telemetry screen

The Lua script ([`shade.lua`](shade.lua)) and the pitfalls of the 128×64 monochrome display:
[Telemetry screen](telemetry-screen.md).

### Custom ELRS firmware

Since 2026-08-22 the internal ELRS TX runs a 4.1.0 custom build with a one-line patch. It fixes
[PM08-CAN](../../power/holybro-pm08-can/README.md) DroneCAN battery telemetry not appearing on the transmitter screen.

> [!IMPORTANT]
> - Overwriting it with official firmware makes the battery display disappear again.
> - Every reflash requires re-binding (Bound UID `45,5,9,157,112,199`).

Details: [ELRS battery telemetry fix](elrs-battery-telemetry-fix.md).

## References

| Content | File |
|---|---|
| TX WebUI: ELRS 4.1.0 info | [images/webui-tx-info-elrs-410.jpg](images/webui-tx-info-elrs-410.jpg), [images/webui-tx-info-elrs-410-2.jpg](images/webui-tx-info-elrs-410-2.jpg) |
| Front/back control diagram (A1.9 manual) | [images/01-front-back-diagram-specs.png](images/01-front-back-diagram-specs.png) |
| Manual text: safety, battery, binding (A1.9) | [images/02-intro-safety-battery-charging.png](images/02-intro-safety-battery-charging.png) |
