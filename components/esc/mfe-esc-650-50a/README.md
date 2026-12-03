# MFE ESC 650 (6S 50A, VTOL motors)

Brushless ESC custom-made by Makeflyeasy (MFE) for the Striver Mini VTOL series. One ESC drives each of the **four VTOL
(lift) motors** of the [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md); four owned and in use (included
with PNP).

- Manufacturer: Makeflyeasy (MFE), model MFE ESC 650
- Location: [inside the rotor arm at the motor joint](../../../airframes/striver-mini-vtol/README.md#photos) (inserted into
  the carbon rotor-arm tube, finished with a thermal silicone pad and an aluminium cover)

## Specifications

| Item | Value |
|---|---|
| Battery | 6S LiPo |
| Continuous current | 50A |
| Burst current (10 s) | 70A |
| BEC | None (NO BEC; separate power required) |
| Weight | 49g |
| Power wire | 16AWG, 51.5cm |
| Motor wire | 16AWG, 4cm |
| Signal wire | 30-strand black/white double twisted pair, 46cm |
| Bullet connectors | 3.5mm female |
| Pressed terminals | OT2.5-4 (ring terminal) |
| Cooling | Thermal silicone pad + aluminium housing (finned), inserted inside the carbon rotor-arm tube |
| Form factor | Built into the rotor arm (round carbon tube), aluminium cover fastened at the end |

### Motor compatibility

The manufacturer states that this ESC is optimised for the MFE 5008 KV400 motor. This aircraft pairs it with the
[MFE M4112 KV460](../../motors/mfe-m4112-kv460/README.md) (KV 400 in its spec table); no start-up or over-current problems
over several dozen flights.

## Connectors and wiring

Connectors and terminals visible on the board (photo: [images/product-photos.webp](images/product-photos.webp)):

| Connector | Cable colour / form | Use |
|---|---|---|
| Main power input (+) | Heavy red silicone cable, 16AWG, OT2.5-4 ring terminal crimped on the end | Battery / power bus B+ |
| Main power input (−) | Heavy black silicone cable, 16AWG, OT2.5-4 ring terminal crimped on the end | Battery / power bus B− |
| 3-phase motor output | 3 black cables, 16AWG 4cm, 3.5mm female bullet connectors | Motor U/V/W phases |
| Signal cable | Black/white 30-strand double twisted pair, 46cm | To the FC: white (Signal) and black (GND), middle slot empty ([inspection](../mfe-esc-6s-100a/README.md#signal-connector-inspected-2026-08-14)) |

The back of the board exposes two large capacitors (marked A2146) and the power input pads (+/−). This side faces the
carbon rotor-arm tube for contact and heat dissipation.

### Cables

| Cable | Spec | Length | Notes |
|---|---|---|---|
| Power (heavy red/black) | 16AWG, silicone insulation | 51.5cm | Battery to ESC or distribution board to ESC. OT2.5-4 ring terminal crimped on the end |
| Motor output | 16AWG, 3 wires | 4cm | Soldered to the ESC board, 3.5mm female bullet connectors to the motor |
| Signal | 30-strand black/white double twisted pair | 46cm | ESC to FC / wing terminal board |

### Connector compatibility (checked 2026-08-08)

1. **Power input to the [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md#pdb-to-esc-connector-mismatch-resolved-by-soldering-2026-08-31):
   resolved by soldering (2026-08-31).** The ESC power input was originally an **OT2.5-4 ring terminal** and the PDB ESC
   outputs are **XT90**, so they could not be connected as supplied. The ring terminals were cut off and the connectors
   **soldered directly** (2026-08-31). Details in the PDB document.
2. **3-phase motor output**: 3.5mm female bullets on the ESC side. Wired to the VTOL motors and flying normally. Not
   compatible with the cruise ESC, which uses 4.0mm.

## Installation in this aircraft

Assembly reference photo: [images/assembly-process.webp](images/assembly-process.webp)

1. **Route the cables**: pass the cables through the rotor arm (carbon tube) first, then insert the ESC board into the end
   of the tube.
2. **Apply the thermal silicone pad** over the hot components on the ESC board (MOSFETs, etc.) to conduct heat into the
   aluminium cover.
3. **Fit the cover**: put on the aluminium heat-sink cover and tighten the four corner screws.
4. **Connect power and signal**: power wires to the 6S power bus, signal wire to the FC motor channel
   ([output assignment](../../../OPERATIONS.md)), 3 phases to the VTOL motor.
5. **Calibrate**: after first installation, run the throttle min/max calibration in [Throttle calibration](#throttle-calibration).

> [!WARNING]
> When using the [Striver Mini VTOL wiring diagram](../../../airframes/striver-mini-vtol/README.md#41-wiring-reference-pixsurvey-v3-fc),
> confirm that the connector wiring matches 1:1 before applying power (prevents short circuits; manufacturer warning).

## Throttle calibration

Throttle travel calibration (by beeps):

1. Power up: 1 beep.
2. Throttle signal detected (arming sequence starts): 1 long beep.
3. Throttle above mid (measuring max throttle): repeated short beeps.
4. Hold max throttle for 3 s: save-complete beep sequence (max value saved).
5. Throttle below mid (measuring min throttle): repeated short double beeps.
6. Hold min throttle for 3 s: save-complete beep sequence (min value saved).
7. The calibration is now saved. The ESC can be powered off or used straight away.

Normal boot-up:

1. Set the transmitter throttle to minimum, then switch it on.
2. Connect the battery. About 1 s later the motor plays "1-2-3" followed by a "1-" beep: the ESC is ready (armed).

## Images

| Item | File | Notes |
|---|---|---|
| Product photos (top / bottom / full wiring) | [images/product-photos.webp](images/product-photos.webp) | Front and back of the board, power terminal close-up |
| Product parameters + tuning process | [images/parameters-and-tuning.webp](images/parameters-and-tuning.webp) | Manufacturer spec sheet |
| Assembly (cable routing → thermal pad → cover) | [images/assembly-process.webp](images/assembly-process.webp) | Manufacturer assembly guide |
