# MFE X4120 KV430 cruise motor

High-efficiency brushless motor from Makeflyeasy (MFE). It is the cruise (propulsion) motor of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md): in the 4+1 layout it is the single forward pull
motor in the nose (head cabin). One unit is owned and in service.

- Manufacturer: Makeflyeasy (MFE)
- Model: X4120, KV430
- Mount: [head cabin (nose)](../../../airframes/striver-mini-vtol/README.md#photos), PC alloy plastic motor
  base, supports motors up to φ60mm outer diameter

## Specifications

### Basic parameters

| Item | Value |
|---|---|
| Motor model | 4120 KV430 |
| Slot/pole construction | 12N14P |
| Motor size | 50×47.5mm |
| Enamelled wire rating | 200℃ |
| Magnet rating | 180℃ |
| Magnet shape | Arch |
| Output leads | 12AWG, 100mm |
| Rotor dynamic balance test | ≤5mg |
| Coil withstand voltage test | 500V AC |
| Propeller mounting holes | M3⌀12×4 |
| Motor mounting holes | M4⌀8×4 |

### Performance parameters

| Item | Value |
|---|---|
| KV | 430 |
| Rated voltage | 6S |
| No-load current | 1.5A / 10V |
| Internal resistance | 26mΩ |
| Maximum current | 79A / 30 s |
| Maximum power | 2425W |
| Maximum pull | 5800g (single motor) |
| Motor weight | 307g |
| Recommended ESC | 6S 80–100A |
| Recommended propeller | APC 1612E |

Used here with the 6S 100A cruise ESC ([MFE ESC 6100](../../esc/mfe-esc-6s-100a/README.md)) and an APC 1612 propeller.

### Test data (24V, APC 1612 propeller)

| Current (A) | Thrust (g) | Power (W) | Efficiency (g/W) |
|---|---|---|---|
| 1.3 | 264 | 31.2 | 8.462 |
| 2.4 | 461 | 57.6 | 8.003 |
| 3.4 | 638 | 81.6 | 7.819 |
| 4.3 | 756 | 103.2 | 7.326 |
| 5.5 | 844 | 132 | 6.394 |
| 6.8 | 1031 | 163.2 | 6.317 |
| 9.8 | 1371 | 235.2 | 5.829 |
| 12.6 | 1714 | 302.4 | 5.668 |
| 14.5 | 1973 | 348 | 5.670 |
| 18.0 | 2335 | 432 | 5.405 |
| 24.2 | 2934 | 580.8 | 5.052 |
| 30.5 | 3475 | 732 | 4.747 |
| 38.5 | 3899 | 924 | 4.220 |
| 45.3 | 4378 | 1087.2 | 4.027 |
| 50.0 | 4612 | 1200 | 3.843 |
| 62.1 | 4754 | 1490.4 | 3.190 |
| 69.3 | 5024 | 1663.2 | 3.021 |
| 79.0 | 5501 | 1896 | 2.901 |

### Engineering drawing dimensions

| Item | Value |
|---|---|
| Overall length (drawing label "50") | 50mm (whether this includes the connector is not labelled on the drawing; assumed) |
| Overall length (drawing label "47.5") | 47.5mm |
| Body outer diameter | ⌀50mm |
| Shaft-related dimension (drawing label "⌀14") | ⌀14mm (not stated to be the shaft diameter; inferred from its position) |
| Output lead length | 110mm |
| Motor mounting holes | 4×M4×0.7, ⌀30.0 PCD |
| Propeller mounting holes | 4×M3×0.5, ⌀17.0 PCD |
| Shaft adapter (prop seat) | ⌀3.1/⌀10.4 (pin), ⌀10.5/⌀25.0 (washer), M8 thread 22.0/28.0/36.0mm, 8×⌀3.2 holes (⌀27.0/⌀15.0/⌀14.0/⌀17.0/⌀8.0 PCD) |

Full drawing: [images/05-engineering-drawings.webp](images/05-engineering-drawings.webp)

## Installation in this aircraft

| Item | Value |
|---|---|
| Quantity | 1 (cruise motor) |
| ESC | [MFE ESC 6S 100A](../../esc/mfe-esc-6s-100a/README.md#connector-compatibility-checked-2026-08-08) |
| Lead connector | Mates with the ESC three-phase output (4.0mm female bullet); wired and flown without issues |

The 4.0mm bullets are not compatible with the VTOL motor/ESC set, which uses 3.5mm.

## References

| Content | File |
|---|---|
| Product overview (model name, exterior) | [images/01-overview.webp](images/01-overview.webp) |
| Performance overview (307g, 5800g max pull) | [images/02-performance-output.webp](images/02-performance-output.webp) |
| Engineering drawing | [images/05-engineering-drawings.webp](images/05-engineering-drawings.webp) |
| Basic and performance parameter table | [images/06-basic-and-performance-parameters.webp](images/06-basic-and-performance-parameters.webp) |
| Test parameter table and efficiency curve | [images/07-test-parameters.webp](images/07-test-parameters.webp) |
