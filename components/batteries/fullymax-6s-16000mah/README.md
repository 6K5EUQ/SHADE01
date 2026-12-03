# Fullymax 6S 16000mAh 25C LiPo battery (XT90S)

Fullymax 22.2V 6S industrial LiPo battery. It is the main power battery of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md), carried in the
[battery cabin](../../../airframes/striver-mini-vtol/README.md#photos). Owned and in service.

- Manufacturer: Fullymax
- Use: main propulsion power, supplied through [PM08-CAN](../../power/holybro-pm08-can/README.md) →
  [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md) → each ESC

## Specifications

| Item | Value |
|---|---|
| Voltage | 22.2V (6S) |
| Capacity | 16,000mAh |
| Weight | About 2,150g |
| Continuous discharge | 25C (400A) |
| Maximum burst discharge (3 s) | 50C (800A) |
| Internal resistance | ≤1.0mΩ |
| Configuration | 6S1P (LiPo) |
| Connector | XT90-S (anti-spark) |
| Length | About 196.5mm |
| Width | About 89mm |
| Thickness | About 59.2mm |

## Installation in this aircraft

Connected to the [Holybro PM08-CAN](../../power/holybro-pm08-can/README.md) BAT IN.

### Fit in the Striver Mini VTOL

| Item | Battery cabin spec | This battery | Result |
|---|---|---|---|
| Cabin size | 260×130×72mm | 196.5×89×59.2mm | Fits with room to spare |
| Maximum supported capacity | 6S@30000mAh | 6S@16000mAh | Within range |
| [Endurance Range 1](../../../airframes/striver-mini-vtol/README.md#endurance) scenario | 6S@16000mAh | Matches | Yes |

### Discharge current

25C × 16Ah = 400A continuous, 50C = 800A burst. The battery is not the bottleneck; the series path is limited to
200A by the [PM08-CAN](../../power/holybro-pm08-can/README.md#current-capacity).

### Connector

The battery output connector is an XT90-S (anti-spark) and plugs directly into the
[PM08-CAN](../../power/holybro-pm08-can/README.md#power-path-in-line-passthrough) BAT IN (XT90 female).

> [!WARNING]
> The XT90 (45A continuous) is exceeded in normal operation and needs replacing. Measurements:
> [OPERATIONS.md](../../../OPERATIONS.md).

#### Connector gender check (from product photos, 2026-08-08)

| Side | Connector | Gender | Evidence |
|---|---|---|---|
| This battery | XT90-S | Male (plug) | Battery photo in the spec sheet [images/02-features-and-specs.png](images/02-features-and-specs.png): two cylindrical bullet pins protrude from the mating face; green marking on the housing (identifies the anti-spark type) |
| [PM08-CAN](../../power/holybro-pm08-can/README.md#power-path-in-line-passthrough) BAT IN | XT90 | Female (socket) | PM08 product photo: mating face is flat and closed with no pins; heat-shrink collar on the wire side |

Battery (male) to PM08 (female) mates directly. This matches the usual XT90 convention (battery male, load side
female), and it is also the normal orientation for short-circuit risk, since the battery side does not leave bare
male contacts exposed.

The XT90-S pre-charge resistor is built into the male connector, so the anti-spark function works even when the
mating part is a plain XT90 female.

## References

| Content | File | Notes |
|---|---|---|
| Exterior | [images/01-product-page.png](images/01-product-page.png) | |
| Detailed spec sheet | [images/02-features-and-specs.png](images/02-features-and-specs.png) | Includes dimension drawing |
