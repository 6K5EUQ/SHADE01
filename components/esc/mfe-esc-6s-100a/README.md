# MFE ESC 6100 (6S 100A, cruise motor)

Makeflyeasy (MFE) brushless ESC that drives the **cruise (propulsion) motor**
([MFE X4120 KV430](../../motors/mfe-x4120-kv430/README.md)) of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md). One owned and in use (included with PNP).

- Manufacturer: Makeflyeasy (MFE), model MFE ESC 6100
- Location: [head cabin (nose)](../../../airframes/striver-mini-vtol/README.md#photos), built-in ESC bay, max ESC size
  71×38mm

## Specifications

| Item | Value |
|---|---|
| Battery | 6S LiPo |
| Continuous current | 100A |
| Burst current (10 s) | 120A |
| Power cable | 12AWG, 25cm |
| Motor cable | 12AWG, 42cm |
| Signal cable | 30-strand black/white twisted pair, 46cm |
| Bullet connectors (banana head) | 4.0mm female |
| Cold-pressed terminals | OT2.5-4 |
| Size | 74×37×16mm |
| Weight | 85g |

Within the 6S 80–100A ESC range recommended for the cruise motor
[MFE X4120 KV430](../../motors/mfe-x4120-kv430/README.md).

## Connectors and wiring

The board sits in a finned aluminium/plastic housing (heat-sink grille). The following cables come out of it:

| Connector | Cable | Use |
|---|---|---|
| Main power input (+/−) | 12AWG, 25cm, OT2.5-4 cold-pressed terminals | Battery / power bus |
| 3-phase motor output | 12AWG, 42cm, 4.0mm female bullet connectors | Motor U/V/W phases |
| Signal cable | 30-strand black/white twisted pair, 46cm | PWM signal input from receiver/FC |

### Signal connector (inspected 2026-08-14)

**A 3-pin housing (marked Harwin Inc., estimated) with only the two outer pins wired; the middle pin is empty.**

| Pin position | Wire | Use | FC connection |
|---|---|---|---|
| End | **White** | Signal | Channel `S` pin |
| **Middle** | **None (empty slot)** | — | `+` (VDD_SERVO) unused |
| End | **Black** | GND | Channel `−` pin |

- Plugs **straight into the FC PWM header; no rework needed**.
- Why `+` is not used: the ESC is powered directly from the [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md),
  so it does not need the FC servo rail (UBEC 5.3V). GND is needed as the **signal reference**.

> [!WARNING]
> With the middle slot empty, the connector **physically fits reversed**. Reversed, signal and GND swap and the **ESC gets
> no signal** (nothing burns because the middle `+` is empty; the motor just does not spin). Before plugging in, find the
> `S` pin on the FC silkscreen and put **white on the `S` side**.

> [!WARNING]
> Do not confuse this with the [MFE UBEC](../../power/mfe-ubec-3s14s-10a/README.md) output connector. The UBEC is the
> opposite, with only `+`/`−` wired, and plugging that one in reversed does cause damage.

### Connector compatibility (checked 2026-08-08)

1. **Power input to the [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md#pdb-to-esc-connector-mismatch-resolved-by-soldering-2026-08-31):
   resolved by soldering (2026-08-31).** The ESC power input was originally an **OT2.5-4 ring terminal** and the PDB ESC
   outputs are **XT90**, so they could not be connected as supplied. The ring terminals were cut off and the connectors
   **soldered directly** (2026-08-31).

   > [!WARNING]
   > This exceeds the XT90 rating (45A continuous); the connector needs replacing. See [OPERATIONS.md](../../../OPERATIONS.md).

2. **3-phase motor output**: 4.0mm female bullets on the ESC side. Wired to the cruise motor and flying normally. Not
   compatible with the VTOL ESCs, which use 3.5mm.

## Throttle calibration

Throttle travel calibration method:

1. **Power up**: 1 beep.
2. **Throttle signal detected**: 1 long beep.
3. **Throttle stick above mid (measuring max throttle)**: repeated beeps while measuring.
4. **Hold max throttle for 3 s**: save-complete beep sequence (max throttle saved).
5. **Throttle stick below mid (measuring min throttle)**: repeated double beeps while measuring.
6. **Hold min throttle for 3 s**: save-complete beep sequence (min throttle saved).
7. **Throttle calibration complete**: 1 beep; the motor can now run.

Per the manufacturer example, the highest tone is a short beep and the lowest tone a long beep.

Normal operation beeps:

1. Power up: beep.
2. Throttle signal detected: beep.
3. Zero throttle detected: beep.
4. Motor ready to run (OK).

## Installation in this aircraft

| Item | Detail |
|---|---|
| Quantity | 1 (cruise motor) |
| Motor | [MFE X4120 KV430](../../motors/mfe-x4120-kv430/README.md) |
| Propeller | APC1612 |

## Images

| Item | File | Notes |
|---|---|---|
| Exterior | [images/01-product-page.png](images/01-product-page.png) | |
| Parameters and tuning | [images/02-params-wiring-tuning-cautions-disclaimer.png](images/02-params-wiring-tuning-cautions-disclaimer.png) | Manufacturer spec sheet |
