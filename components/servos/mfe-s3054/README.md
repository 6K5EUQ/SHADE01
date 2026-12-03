# MFE 3054 digital servo

Full metal gear, anti-interference digital servo from Makeflyeasy (MFE). It drives the control surfaces (ailerons,
vertical and horizontal tail) of the [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md). Five units are
owned and in service (included in the PNP kit).

- Manufacturer: Makeflyeasy (MFE), model MFE 3054
- Mounts: [adapter/aileron servo cabin](../../../airframes/striver-mini-vtol/README.md#photos),
  [vertical tail](../../../airframes/striver-mini-vtol/README.md#photos),
  [horizontal tail](../../../airframes/striver-mini-vtol/README.md#photos)
- Power: [MFE UBEC (3S-14S 10A)](../../power/mfe-ubec-3s14s-10a/README.md) (5.3V)

## Specifications

### Basic parameters

| Item | Value |
|---|---|
| Voltage | 4.8–6.0V |
| Operating temperature | −20℃ to +60℃ |
| Cable length | 25cm |
| Weight | 23g |

### Performance parameters

| Item | 4.8V | 6.0V |
|---|---|---|
| Maximum torque | 3.1 Kgf·cm | 3.6 Kgf·cm |
| No-load speed | 0.15 s/60° | 0.13 s/60° |

### Dimensions (from the engineering drawing)

| Item | Value |
|---|---|
| Body width | 35.00mm |
| Top boss width | 10.00mm |
| Top boss height | 7.00mm |
| Body thickness | 12.60mm |
| Horn shaft diameter | ⌀4.20mm ×2 (25T spline) |
| Overall length (side view, including mounting tabs) | 28.00mm |
| Body length (side view) | 27.00mm |
| Case width (side view, excluding mounting tabs) | 18.00mm |

Full drawing: [images/04-parameters-and-disclaimer-start.png](images/04-parameters-and-disclaimer-start.png)

## Installation in this aircraft

Five units. The authoritative output layout is in [OPERATIONS.md](../../../OPERATIONS.md); see also the FC
[measured layout](../../fc/holybro-pixhawk-6c-mini/README.md#output-assignment-measured-2026-09-01).

| Control surface | FC output |
|---|---|
| Right aileron | MAIN1 (Servo2) |
| Left aileron | MAIN2 (Servo1) |
| Elevator ×2 | AUX1 (Servo4) · AUX3 (Servo3) |
| Rudder | AUX2 (Servo5) |

The left and right horizontal tail halves have independent servos, so the aircraft can still return if one fails
([horizontal tail structure](../../../airframes/striver-mini-vtol/README.md#photos)).

## Notes

> [!WARNING]
> The update frequency is not specified. The safe range is 40–200Hz; 400Hz damages most servos. This aircraft
> runs at 100Hz (`PWM_MAIN_TIM0=100`, `PWM_AUX_TIM0~2=100`). See
> [6C Mini PWM timer groups](../../fc/holybro-pixhawk-6c-mini/README.md#pwm-timer-groups).

## References

| Content | File | Notes |
|---|---|---|
| Exterior | [images/01-product-page.png](images/01-product-page.png) | |
| Product parameters (dimensions/performance) | [images/04-parameters-and-disclaimer-start.png](images/04-parameters-and-disclaimer-start.png) | |
