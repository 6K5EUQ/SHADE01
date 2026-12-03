# Holybro airspeed sensor

Differential-pressure airspeed sensor. It is mounted in the
[adapter/aileron servo cabin](../../../airframes/striver-mini-vtol/README.md#photos) of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md). One unit owned (no redundancy, not included in the
PNP kit).

> [!NOTE]
> The folder is named `dronecan`, but the installed unit is I2C, not CAN.

## Specifications

| Item | Value |
|---|---|
| Sensor | MS5525DSO |
| Interface | I2C (bus 2, address 0x76) |

## Installation in this aircraft

| Item | Value |
|---|---|
| Driver | `SENS_EN_MS5525DS=1`, `ms5525dso start -X -b 2 -a 0x76` (I2C 2 / 0x76) |
| FC connection | [Pixhawk 6C Mini](../../fc/holybro-pixhawk-6c-mini/README.md) I2C port (4-pin JST-GH) |
| Tubing | Correct: blowing into it gives a positive reading |

FC I2C port pinout:

| Pin | Signal |
|---|---|
| 1 (red) | VCC +5V |
| 2 | I2C2_SCL (+3.3V) |
| 3 | I2C2_SDA (+3.3V) |
| 4 | GND |

- Only the [PM08-CAN](../../power/holybro-pm08-can/README.md) is on CAN1.
- Wing connector pins 1–4 in the original PDF wiring diagram (`Airspeed− / SDA / SCL / 5V`) apply as-is for I2C.

## Calibration

### Zero offset

The zero offset moves with sensor temperature (about −2.5 to −2.8 Pa per 1 °C). Recalibrate on the day of every
fixed-wing flight with the pitot tip covered, using the SHADEX pitot calibration (2026-11-16).

| Period | `SENS_DPRES_OFF` | Notes |
|---|---|---|
| 2026-09-11 to 11-09 | `-3.0643` | Judged correct on 2026-10-13, but only valid at September–October temperatures. With this value in November the sensor reads +6.5 m/s at rest |
| 2026-11-09 | `22.41` | SHADEX pitot calibration, matched November temperatures |
| 2026-11-27 (latest) | `41.973` | SHADEX pitot calibration, sensor 18.6 °C (see [FC_CHANGELOG.md](../../../FC_CHANGELOG.md)) |

Analysis: [FC_CHANGELOG.md, "2026-10-13 airspeed zero judgement"](../../../FC_CHANGELOG.md#2026-10-13--에어스피드-영점-판정-fc-값은-안-바꿨다).

> [!WARNING]
> Do not use at-rest or low-speed readings to judge the zero. They swing between −5 and +4.6 m/s with sensor
> temperature (about −2.8 Pa per 1 °C, zero at 32.8 °C).

### Scale

Before the first fixed-wing flights the scale was `ASPD_SCALE_1=1.0` (not learned) and readings were about 10% low
in the high-speed range. PX4 has since learned it in flight: `1.0612` on 2026-11-21 and `1.0767` in the 2026-11-23
parameter snapshot (`params/px4_params_20261123-185959-post-trans.params`).
