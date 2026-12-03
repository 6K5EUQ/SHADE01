# MFE UBEC 3S-14S 10A (control surface servo power)

External UBEC from Makeflyeasy (MFE). One unit comes with the [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)
PNP kit and is in service. It powers the control surface servos ([MFE 3054](../../servos/mfe-s3054/README.md) ×5).

## Specifications

| Item | Value |
|---|---|
| Input | 3S–14S LiPo |
| Output | 5.3V (configuration list and spec sheet); the label on the unit says 6V |
| Continuous current | 10A |
| Burst current | 20A (10 s) |
| Size / weight | 55×33×13mm / 57g |
| Input leads | Red/black 18AWG, 60cm, bare ends |
| Output leads | Dual red/black 22AWG, 15cm, two female servo connectors |

## Installation in this aircraft

- Output goes to FC MAIN5 `+`/`-` to power the servo rail (`PWM_MAIN_FUNC5=0`). See the
  [FC documentation](../../fc/holybro-pixhawk-6c-mini/README.md#servo-power-mfe-ubec); the authoritative output
  layout is in [OPERATIONS.md](../../../OPERATIONS.md).
- This is a separate supply from the FC's own power (Power1, [PM08](../holybro-pm08-can/README.md)).

## Known issues

- The output voltage markings disagree (spec sheet 5.3V, label 6V). The servos are rated up to 6.0V, so measure the
  output with a multimeter to settle it.

## References

| Content | File |
|---|---|
| Unit | [images/01-product-photos.png](images/01-product-photos.png) |
| Spec sheet | [images/02-description-specs.png](images/02-description-specs.png) |
| Wired unit (label "3S-14S 6V 10A") | [images/03-wired-product-photo.png](images/03-wired-product-photo.png) |
