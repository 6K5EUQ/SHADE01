# MFE M4112 KV460 VTOL motor

High-efficiency brushless motor from Makeflyeasy (MFE). It is the VTOL (vertical take-off and landing) motor of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md), one on each of the four rotor arms. Four units are
owned and in service.

- Manufacturer: Makeflyeasy (MFE)
- Model: M4112. The model name says KV460; the spec table says KV 400.
- Mount: [multirotor motor base](../../../airframes/striver-mini-vtol/README.md#photos) (CNC-machined
  aluminium alloy, supports motors up to φ65mm outer diameter)

## Specifications

### Basic parameters

| Item | Value |
|---|---|
| Motor model | M4112KV460 |
| Slot/pole construction | 12N14P |
| Motor size | 49.8×27mm |
| Enamelled wire rating | 180℃ |
| Magnet rating | 180℃ |
| Protection rating | IP35 |
| Output leads | 100mm |
| Off-core heat dissipation design | Yes |
| Rotor dynamic balance test | ≤5mg |
| Coil withstand voltage test | 500V AC |
| Propeller mounting holes | M3⌀12×4 / M3⌀15×4 |
| Motor mounting holes | M3⌀30×4 |

### Technical parameters

| Item | Value |
|---|---|
| KV | 400 (model name says KV460) |
| Rated voltage | 6S |
| No-load current | 1.1A / 20V |
| Phase-to-phase internal resistance | 113mΩ |
| Motor weight | 177g |
| Maximum current | 39A |
| Maximum power | 955W |
| Maximum thrust | 4100g |
| Maximum torque | 1.2 N·m |
| Recommended ESC | 50A |
| Recommended propeller | 1555 carbon fibre |

Used here with the 6S 50A VTOL ESC ([MFE ESC 650](../../esc/mfe-esc-650-50a/README.md)) and 1550 propellers
([configuration list](../../../airframes/striver-mini-vtol/README.md#configuration-list)).

### Test data (24V, carbon fibre 1555 propeller)

| Current (A) | Thrust (g) | Power (W) | Efficiency (g/W) |
|---|---|---|---|
| 0.8 | 294 | 19.2 | 15.31 |
| 1.4 | 442 | 33.6 | 13.15 |
| 2.5 | 675 | 60 | 11.25 |
| 3.0 | 731 | 72 | 10.15 |
| 3.6 | 801 | 86.4 | 9.27 |
| 5.0 | 1019 | 120 | 8.49 |
| 7.3 | 1351 | 175.2 | 7.71 |
| 8.6 | 1472 | 206.4 | 7.13 |
| 10.1 | 1614 | 242.4 | 6.66 |
| 12.2 | 1878 | 292.8 | 6.41 |
| 15.5 | 2201 | 372 | 5.92 |
| 18.0 | 2454 | 432 | 5.68 |
| 20.7 | 2703 | 496.8 | 5.44 |
| 23.2 | 2868 | 556.8 | 5.15 |
| 25.9 | 3192 | 621.6 | 5.14 |
| 29.6 | 3384 | 710.4 | 4.76 |
| 32.2 | 3542 | 772.8 | 4.58 |
| 35.9 | 3810 | 861.6 | 4.42 |
| 39.8 | 4108 | 955.2 | 4.30 |

Efficiency curve: [images/09-tensile-force-curve.png](images/09-tensile-force-curve.png)

## Installation in this aircraft

| Item | Value |
|---|---|
| Quantity | 4 (one per VTOL rotor arm) |
| ESC | [MFE ESC 650](../../esc/mfe-esc-650-50a/README.md#connector-compatibility-checked-2026-08-08) |
| Lead connector | Mates with the ESC three-phase output (3.5mm female bullet); wired and flown without issues |

## References

| Content | File | Notes |
|---|---|---|
| Exterior | [images/01-product-page.png](images/01-product-page.png) | |
| Basic/technical parameters and test data tables | [images/02-basic-technical-params-and-test-data.png](images/02-basic-technical-params-and-test-data.png) | Includes the drawing (motor and propeller mounting hole positions) |
| Thrust/efficiency curve (Tensile Force Effect Curve) | [images/09-tensile-force-curve.png](images/09-tensile-force-curve.png) | Graph area cropped from the original full-page capture |
