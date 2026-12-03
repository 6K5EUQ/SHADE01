# Holybro M10N GPS

Holybro GNSS + compass module, used for position/heading and as the magnetic compass. It is mounted in the
[RTK/GPS cabin](../../../airframes/striver-mini-vtol/README.md#photos) of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md) and connected to the GPS1 port of the
[Holybro Pixhawk 6C Mini](../../fc/holybro-pixhawk-6c-mini/README.md). One owned and in use (not part of PNP).

## Specifications

| Item | Value |
|---|---|
| Manufacturer | Holybro |
| GNSS chipset | u-blox M10 |
| Compass (magnetometer) | IST8310 |
| Connector | JST-GH-10P (10-pin) |
| Position accuracy | 2.0m CEP |
| Default baud rate | 115200 baud |
| Output protocols | UBX, NMEA |

### Dimensions

| Version | Dimensions |
|---|---|
| V1 | ⌀50 × 14.4mm |
| V2 | ⌀51 × 18.5mm |

Which version (V1/V2) is fitted to this aircraft has not been confirmed; see [Known issues](#known-issues).

## LED and safety switch

The top of the module has a "GPS FIX" LED and a "SWITCH" button (see photo, V1):

| Indicator / button | Function |
|---|---|
| **GPS FIX** LED | Shows 3D position fix: off = no 3D fix / blinking or solid = 3D fix. (The official documentation does not state the LED colour.) |
| **SWITCH** | **Safety switch**: physical button that gives final permission for the FC to send output to motors/servos. Behaviour depends on the firmware (below) |

Safety switch LED patterns:

| Firmware | Pattern | Meaning |
|---|---|---|
| ArduPilot | Constant blinking | System initialising |
| ArduPilot | Fast intermittent blinking | Ready; press the safety switch to enable motor/servo output |
| ArduPilot | Solid | Switch pressed; motors/servos run when armed |
| PX4 | Slow blinking | Ready; press the switch to enable motor output |
| PX4 | Fast intermittent blinking | Switch pressed; motors/servos run when armed |
| PX4 | Solid | Armed |

Depending on model and configuration, the safety switch may be **disabled by default** in PX4 and in some ArduPilot setups.

## Pinout (JST-GH-10P)

| Pin | Signal |
|---|---|
| 1 | VCC (+5V) |
| 2 | RX (in, TTL 3.3V) |
| 3 | TX (out, TTL 3.3V) |
| 4 | SCL1 (TTL 3.3V) |
| 5 | SDA1 (TTL 3.3V) |
| 6 | SAFETY_SWITCH (TTL 3.3V) |
| 7 | SAFETY_SWITCH_LED (TTL 3.3V) |
| 8 | VDD_3V3 (+3.3V) |
| 9 | BUZZER− (open drain 0–5V) |
| 10 | GND |

## Installation in this aircraft

Connected to the GPS1 port of the [Holybro Pixhawk 6C Mini](../../fc/holybro-pixhawk-6c-mini/README.md):

| GPS pin | Pixhawk GPS1 pin | Signal |
|---|---|---|
| 1 | 1 | VCC (+5V) |
| 2 (RX) | 2 (TX1 out) | Serial data |
| 3 (TX) | 3 (RX1 in) | Serial data |
| 4 (SCL1) | 4 (SCL1) | I2C |
| 5 (SDA1) | 5 (SDA1) | I2C |
| 6 | 6 (SAFETY_SWITCH) | Safety switch (optional) |
| 7 | 7 (SAFETY_SWITCH_LED) | Safety switch LED (optional) |
| 9 | 9 (BUZZER−) | Buzzer (optional) |
| 10 | 10 (GND) | GND |

The JST-GH-10P connector maps 1:1, so the module plugs straight into the Pixhawk GPS1 port without an adapter.

## Known issues

V1/V2 hardware difference: according to the Holybro documentation, the **V2 design removes the safety switch and the GPS
FIX LED** and keeps only the FC-controlled RGB UI LED.

- If the module on this aircraft shows "GPS FIX"/"SWITCH" labels, it is most likely **V1** (cross-check against V1:
  ⌀50×14.4mm in the dimensions table).
- On a V2, the LED/switch functions described above do not exist, so confirm the actual version (V1/V2) first.

## References

- Holybro documentation: https://docs.holybro.com/gps-and-rtk-system/m8n-m9n-m10-gps/standard-m10-m9n-m8n-gps/overview
