# Holybro PM08-CAN power module (14S, 200A)

DroneCAN power module. It reports battery voltage and current to the FC over CAN and powers the FC. It is mounted in
the [distribution cabin](../../../airframes/striver-mini-vtol/README.md#photos) together with the
[PDB 300A](../holybro-pdb-300a-side-entry/README.md). One unit owned (not included in the PNP kit).

- Documentation: https://docs.holybro.com/power-module-and-pdb/power-module-comparison

## Specifications

| Item | Value |
|---|---|
| Processor | STM32F405RG 168MHz |
| Input voltage | 7–60.9V (2S–14S) |
| Continuous current | 200A |
| Burst current | 400A @ 25℃, 1 s |
| Maximum current sensing range | 376A |
| Accuracy | Voltage ±0.1V / current ±5% / temperature ±1℃ |
| Power leads | 8AWG (pre-wired) |
| FC power output | 5.2V (spec sheet) / 5.3V (silkscreen on the unit), 3A max, two outputs `POWER1` and `POWER2` |
| FC connectors | Molex CLIK-Mate 2mm 6-pin ×2 |
| Connectors on our unit | BAT IN XT90 female / BAT OUT ring terminal |
| Size / weight | 45×41×26mm / 185g |
| Bus | DroneCAN, node ID 124 |

## Installation in this aircraft

### Power path (in-line passthrough)

The PM08 is in series between the battery and the PDB (not a parallel sensing tap).

```text
Battery [Fullymax 6S 16000mAh, XT90-S male]
   │  XT90-S ⟷ XT90 female
   ▼
PM08-CAN  [BAT IN] ──internal shunt──► [BAT OUT: ring terminal]
   │                                       │ 8AWG
   ├─ POWER1 ─► FC Power1 (5.3V) + CAN1    ▼
   └─ POWER2 ─► unused             PDB 300A [BAT-IN screw terminal] ─► ESC ×5, UBEC
```

### Current capacity

1. The series path is limited by the PM08 at 200A (the PDB is rated 300A).
2. The XT90 between the battery and the PM08 is the actual bottleneck.

> [!WARNING]
> The battery-to-PM08 XT90 is exceeded in normal operation and needs replacing. Measurements:
> [OPERATIONS.md](../../../OPERATIONS.md).

### Connection to the FC (Pixhawk 6C Mini)

The PM08 carries power and CAN on one 6-pin connector; the 6C Mini takes them on separate Power1 (6-pin) and CAN1
(4-pin) connectors. The supplied Y-splitter cable joins them. The 6C Mini has no Power2, so redundant FC power is not
possible and PM08 POWER2 is unused.

PM08 POWER1/POWER2 pinout (product page): `5V / 5V / CAN-H / CAN-L / GND / GND`.

#### Wiring as installed (2026-08-11, verified working)

| PM08 POWER1 pin | Wire colour | → Pixhawk 6C Mini | Signal |
|---|---|---|---|
| 1, 2 | Red ×2 | Power1 pins 1, 2 | VDD5V_BRICK1 |
| 5, 6 | Black ×2 | Power1 pins 5, 6 | GND |
| 3 | Yellow | CAN1 pin 2 | CAN1_H |
| 4 | Blue | CAN1 pin 3 | CAN1_L |

- Intentionally not connected: FC CAN1 pin 1 (VCC, would conflict with 5V), Power1 pins 3 and 4 (analog sensing),
  CAN1 pin 4 (GND; left empty by the supplied cable design, common with Power1 GND inside the FC).
- If CAN values jump or drop out, first suspect the missing CAN1 GND and add one wire.

![PM08 unit and supplied cables](images/04-product-with-bundled-cables.png)

### Parameters (current)

| Parameter | Value |
|---|---|
| `UAVCAN_ENABLE` | `2` |
| `UAVCAN_SUB_BAT` | `2` |
| `BAT1_SOURCE` | `1` (External) |

Confirmed in `params/px4_params_20261018-0130-post-wven0.params`.

## Known issues

### The node ID is reported as the battery ID

PX4 uses the DroneCAN node ID directly as `BATTERY_STATUS.id`, so `id=124`. No parameter changes this.
ELRS 4.1.0 discarded this value, so the battery did not show on the transmitter. See
[ELRS battery telemetry fix](../../transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md).
