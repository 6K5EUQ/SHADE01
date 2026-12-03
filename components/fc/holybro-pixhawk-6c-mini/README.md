# Holybro Pixhawk 6C Mini

Flight controller (FC) mounted in the [FC cabin](../../../airframes/striver-mini-vtol/README.md#photos) of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md). One unit owned; not part of PNP, bought separately.
It runs custom PX4 v1.17.0 firmware (see [Firmware](#firmware)).

## Specifications

### Processors and sensors

| Item | Value |
|---|---|
| FMU processor | STM32H743, Arm Cortex-M7, 480MHz, 2MB flash, 1MB SRAM |
| IO processor | STM32F103, Arm Cortex-M3, 72MHz, 64KB SRAM |
| Accelerometer / gyro | ICM-42688-P, BMI088 |
| Magnetometer | IST8310 |
| Barometer | MS5611 |

### Dimensions and weight

| Model | Dimensions | Weight |
|---|---|---|
| Model A (Legacy) | 53.3×39×16.2mm | 39.2g |
| Model A (Current) | 54.3×39×17.5mm | 42.4g |
| Model B | 58.3×39×18.15mm | 46.8g |

### Power ratings

| Item | Value |
|---|---|
| Max input voltage | 6V |
| USB power input | 4.75–5.25V |
| Servo rail input | 0–36V |
| Telem1 + GPS1 output current limit | 1.5A |
| All other ports combined, current limit | 1.5A |

### Connectors

| Ports | Connector |
|---|---|
| Most ports | JST-GH, 1.25mm pitch |
| FMU debug port | JST-SH, 1mm pitch |
| DSM RC port | JST-ZH, 1.5mm pitch |

## Ports

| Port | Pins | Notes |
|---|---|---|
| Power1 | 6 | 1–2: VDD5V_BRICK1 (in) / 3: CURRENT1 / 4: VOLTAGE1 / 5–6: GND |
| ~~Power2~~ | — | **Not present** on the Mini (no FC power redundancy) |
| Telem1 / Telem2 | 6 each | UART TX/RX + CTS/RTS + GND. Telem1 = UART7, Telem2 = UART5 |
| GPS1 | 10 | UART + I2C + SAFETY_SWITCH + LED + BUZZER |
| GPS2 | 6 | UART8 + I2C2 |
| I2C | 4 | VCC / I2C2_SCL / I2C2_SDA / GND |
| CAN1 / CAN2 | 4 each | 1: VCC / 2: CAN*_H / 3: CAN*_L / 4: GND |
| **MAIN OUT** | **8 channels** | S/+/- 3-pin. S = IO_CH1–8 |
| **AUX OUT** | **6 channels** | S/+/- 3-pin. AUX5 and AUX6 are separate 3-pin headers below the main header |
| DSM RC / PPM·SBUS / RSSI / RC IN | | Unused |

Full pinout: https://docs.holybro.com/autopilot/pixhawk-6c-mini/pixhawk-6c-mini-ports

### PWM outputs (MAIN/AUX)

| Pin | Signal | Voltage |
|---|---|---|
| S | IO_CH1–8 (MAIN) / FMU_CH1–6 (AUX) | +3.3V (5V with MOD) |
| + | VDD_SERVO | 0–36V (external input) |
| - | GND | GND |

- The FC does not supply the `+` pin. It is a common rail fed externally (by the UBEC).
- The MFE ESCs and S3054 servos work correctly with the 3.3V signal (several dozen flights).
- Channel numbers run **right to left**: channel 1 is at the far right of the header. See the drawing
  [01-pinout-model-a-current.jpg](images/01-pinout-model-a-current.jpg).

### Servo power (MFE UBEC)

The [MFE UBEC](../../power/mfe-ubec-3s14s-10a/README.md) (5.3V/10A) feeds the servo rail. This is a separate circuit from
the FC's own supply (Power1, from the PM08).

- **One** UBEC is plugged into both **MAIN5** (MAIN rail) and **AUX4** (AUX rail) and feeds both rails. That is why
  `PWM_MAIN_FUNC5=0` and `PWM_AUX_FUNC4=0` (see the table below). Confirmed by the pilot on 2026-11-06.
- Servos take signal and power over their 3 wires (S/+/-). The ESCs do not use `+`; they take power directly from the
  [PDB](../../power/holybro-pdb-300a-side-entry/README.md).

![UBEC connection position](images/05-ubec-servo-rail-position.png)

## Installation in this aircraft

### Connected parts

| Device | Port |
|---|---|
| [Holybro M10N GPS](../../gps/holybro-m10n/README.md) | GPS1 |
| [Airspeed sensor](../../sensors/holybro-airspeed-dronecan/README.md) | **I2C** |
| [PM08-CAN](../../power/holybro-pm08-can/README.md) | CAN1 (sensing) + Power1 (power); see [wiring](../../power/holybro-pm08-can/README.md#wiring-as-installed-2026-08-11-verified-working) |
| 5 ESCs, 5 servos | MAIN / AUX; see [output assignment](#output-assignment-measured-2026-09-01) |
| RC receiver ([RP4TD-M](../../receivers/radiomaster-rp4td-m/README.md)) | **Telem1 (UART7), MAVLink**: `MAV_0_CONFIG=101`, `SER_TEL1_BAUD=460800` |
| USB-C | Direct to the `rim3` PC (bridge) |

### UART assignment

| Port | UART | Used by | Parameters |
|---|---|---|---|
| **Telem1** | UART7 | RP4TD-M receiver (MAVLink) | `MAV_0_CONFIG=101` |
| Telem2 | UART5 | **Dead** (tested 2026-10-12 and 2026-10-14); not usable | No MAVLink instance (`MAV_1` is now used by GPS2) |
| GPS2 | UART8 | **Pi5 MAVLink** (3 wires, 2026-11-06) | `MAV_1_CONFIG=202`, `SER_GPS2_BAUD=921600`, `MAV_1_FLOW_CTRL=0` |

### Output assignment (measured 2026-09-01)

Current values, matching `params/px4_params_20261116-1240-post-transsw8.params`. Summary in
[OPERATIONS.md](../../../OPERATIONS.md#출력-배치-2026-09-01-실측).

| Header | Channel | `FUNC` | Function | PWM | Disarmed |
|---|---|---|---|---|---|
| **MAIN** | **1** | 202 | **Right aileron** (Servo2) | **100Hz** | 1500 neutral |
| **MAIN** | **2** | 201 | **Left aileron** (Servo1) | **100Hz** | 1500 neutral |
| MAIN | 3 | 102 | VTOL **right rear** (Motor2) | 400Hz | 1000 |
| MAIN | 4 | 103 | VTOL **right front** (Motor3) | 400Hz | 1000 |
| **MAIN** | **5** | 0 | **UBEC 5.3V input** (signal unused) | 400Hz | 1000 |
| MAIN | 6 | 104 | VTOL **left rear** (Motor4) | 400Hz | 1000 |
| MAIN | 7 | 105 | VTOL **left front** (Motor5) | 400Hz | 1000 |
| **MAIN** | **8** | 101 | **Cruise motor** (Motor1) | 400Hz | 1000 |
| AUX | 1 | 204 | **Elevator** (Servo4, CS3) | 100Hz | 1500 |
| AUX | 2 | 205 | **Rudder** (Servo5, CS4) | 100Hz | 1500 |
| AUX | 3 | 203 | **Elevator** (Servo3, CS2) | 100Hz | 1500 |
| AUX | 4 | 0 | **UBEC 5.3V input** (signal unused, same UBEC as MAIN5) | 100Hz | — |
| AUX | 5–6 | 0 | Unused | 100Hz | — |

All channels: `MIN/MAX` = 1000/2000, `FAIL` = −1 (disabled). `PWM_AUX_TIM0~2=100`.

### PWM timer groups

PWM frequency can only be set per timer group (measured in the QGC Actuators screen). Do not mix servos and motors in one
group.

| Group | Channels | Current |
|---|---|---|
| `PWM_MAIN_TIM0` | **MAIN1–2** | **100Hz** (servos only) |
| `PWM_MAIN_TIM1` | MAIN3–4 | 400Hz (motors) |
| `PWM_MAIN_TIM2` | MAIN5–8 | 400Hz (motors) |
| `PWM_AUX_TIM0~2` | AUX | 100Hz (servos) |

> [!WARNING]
> 400Hz is unsafe for servos (safe range 40–200Hz). The [MFE S3054](../../servos/mfe-s3054/README.md) does not state an
> update rate.

> [!IMPORTANT]
> A change to `PWM_MAIN_TIM*` reaches the IO board only after a reboot. Check it with `pwm_rate_hz` in `px4io status`.

### Moving a wire to another output

These parameters must move with the wire:

| Parameter | Meaning |
|---|---|
| `PWM_MAIN_FUNC<N>` | What the pin drives |
| `PWM_MAIN_DIS<N>` | Output while disarmed: **servo 1500 (neutral) / motor 1000 (stop)** |
| `PWM_MAIN_REV` | Reverse **bitmask** (bit0 = MAIN1). Moving a reversed servo means moving its bit too |
| `PWM_MAIN_MIN/MAX<N>` | Travel range. 1000/2000 on all channels |

If `DIS` is not moved, the servo **swings to one end** while disarmed. If `REV` is not moved, the control surface moves
**the wrong way**. The mixer (`CA_SV_CS*`, `CA_ROTOR*`) works on Servo/Motor **numbers**, so it is not affected by a change
of physical port.

### QGC Actuators setup

Channels are assigned in **Vehicle Setup → Actuators** (Geometry → Actuator Outputs). Protocol and frequency are set per
**group**.

| Column | Meaning |
|---|---|
| Function | What the pin does. `Disabled` if unused |
| Disarmed | Pulse width (µs) while disarmed |
| Minimum / Maximum | Output lower / upper limit |
| Center (for Servos) | Neutral point. `-1` = midpoint of Min/Max |
| Rev Range (for Servos) | Reverses output direction |

- No 400Hz, DShot or OneShot on a servo group. The ESCs use analog PWM; see
  [throttle calibration](../../esc/mfe-esc-650-50a/README.md#throttle-calibration).
- The UBEC feed channel (MAIN5) is `Disabled`.
- QGC shows `AUX 7-8`, but the hardware has only 6 AUX channels. Do not assign them.
- The red banner "One or more actuator still needs to be assigned" means an unassigned function remains.

## Firmware

Custom PX4 v1.17.0 build `37e76b278a`: v1.17.0 plus 2 dataman fixes, with 6 modules removed. Flash usage **89.7%**. The
build and flash procedure is maintained in [docs/firmware/BUILD.md](../../../docs/firmware/BUILD.md).

## Images

| Item | File |
|---|---|
| Pinout drawing, Model A (Current) | [images/01-pinout-model-a-current.jpg](images/01-pinout-model-a-current.jpg) |
| Pinout drawing, Model B | [images/02-pinout-model-b.jpg](images/02-pinout-model-b.jpg) |
| Pinout drawing, Model A (Legacy) | [images/03-pinout-model-a-legacy.jpg](images/03-pinout-model-a-legacy.jpg) |
| Connector pin 1 position | [images/04-pin-number.png](images/04-pin-number.png) |
| UBEC connection position | [images/05-ubec-servo-rail-position.png](images/05-ubec-servo-rail-position.png) |

## References

- Holybro documentation: https://docs.holybro.com/autopilot/pixhawk-6c-mini/overview
- Port pinout: https://docs.holybro.com/autopilot/pixhawk-6c-mini/pixhawk-6c-mini-ports
