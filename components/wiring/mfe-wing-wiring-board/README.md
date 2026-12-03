# MFE Striver Wing Terminal (FDZ Mini, 35cm)

Makeflyeasy (MFE) wing power and signal distribution board. It sits in the
[adaptor / aileron servo cabin](../../../airframes/striver-mini-vtol/README.md#structure-and-cabins) of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md) and distributes the power and signals arriving through
the wing-to-fuselage 9+2 connector to the VTOL motors (rotors) and the aileron servo. One board per wing; two owned
(included with PNP).

## Specifications

| Item | Value |
|---|---|
| Manufacturer | Makeflyeasy (MFE) |
| Model | FDZ Mini (35cm) |
| Supplied wire | 14AWG silicone |
| Power terminals | `−` / `+` screw terminals (M4, estimated) |
| Signal header | 8-pin, 4 channels `S1`–`S4`, rows `PWM` / `+5V` / `GND` |
| Quantity owned | 2 (one per wing) |

This is the same part as "Wing terminal ×2" in the airframe
[configuration list](../../../airframes/striver-mini-vtol/README.md#configuration-list).

## Board layout

Read from [images/01-product-photo.png](images/01-product-photo.png), close-up inspection on 2026-08-14.

The photo shows **two boards of the same design stacked on top of each other** (the left and right wing set, i.e. "Wing
terminal ×2" in the configuration list). They are not two units with different functions. The front board hides some
terminals of the rear board, which makes the counts look different.

```text
      [−]        (M4 screw terminals)       [+]        ← power distribution
   ┌───────────────────────────────────────────┐
   │        S1      S2      S3      S4         │  ← top labels
 P │        ▯▯      ▯▯      ▯▯      ▯▯         │ P
 W │      ┌────────────────────────────┐       │ W
 M │      │  ○ ○ ○ ○ ○ ○ ○ ○  (header) │       │ M
+5V│      └────────────────────────────┘       │ +5V
GND│        ▯▯      ▯▯      ▯▯      ▯▯         │ GND
   │        S1      S2      S3      S4         │  ← bottom labels
   └───────────────────────────────────────────┘
   left row labels                      right row labels (identical)
```

| Area | Finding |
|---|---|
| Top screw terminals | **Two terminals, `−` / `+`** (M4 estimated, silver crimp lugs with Phillips screws). Large white `+` mark on the silkscreen. Heavy red/black 14AWG silicone wire. Used for **VTOL motor power distribution** |
| Signal header | Centre 8-pin header. **`S1 S2 S3 S4` labels printed both above and below** (the same 4 channels reachable from either side) |
| Row labels | **`PWM` / `+5V` / `GND`**, 3 rows, printed **identically on the left and right edges** of the board, so the 3-pin servo connector orientation can be read from either side |
| Two 3-pin connectors on the left | Standard black-housing servo connectors (female) on black/white twisted pairs. Channel signal leads |
| Ring terminal | One gold ring terminal visible in the cable bundle; end of a power lead |
| Silkscreen marking | Revision marking of the form `...V1.2` printed vertically on the left (full string not readable at this resolution) |

### Pin layout

`PWM / +5V / GND` (3 rows) × `S1`–`S4` (4 columns). The layout takes **one standard servo connector per channel**. The row
order is `PWM` (signal) → `+5V` → `GND`, which matches the usual JR/Futaba servo connector order (signal, power, ground).

> [!NOTE]
> The top/bottom arrangement in the drawing above is flattened from the photo's perspective. Confirm the physical
> orientation from the silkscreen after installation.

## Installation in this aircraft

### Wiring overview

```text
                    Fuselage
   [PDB 300A] ──power──┐       [FC 6C Mini] ──signal──┐
                       │                              │
                       ▼                              ▼
              Wing-to-fuselage 9+2 connector  (A1/A2 = Power+/−, 1–9 = signals)
                       │
        ═══════════════╪══════════════  ← wing separation line
                       ▼
        ┌──────── Wing Terminal (this board) ────────┐
        │                                            │
   [−][+] screw terminals                      S1–S4 header
        │                                            │
        ├─► front rotor ESC power                    ├─► front rotor ESC signal
        └─► rear rotor ESC power                     ├─► rear rotor ESC signal
                                                     └─► aileron servo (PWM/+5V/GND)
```

### Power: `−` / `+` screw terminals

VTOL motor power arrives on wing connector pins **A1 (Power+) / A2 (Power−)**, lands on the board's `+`/`−` screw
terminals, and is distributed to the **two VTOL ESCs** on that wing ([MFE ESC 650](../../esc/mfe-esc-650-50a/README.md)).

- The supplied wire is **14AWG silicone**, some ends already crimped with **ring terminals**, which are screwed to the
  terminals.
- The ESC power input is also an `OT2.5-4 ring terminal`, so **this section is joined ring terminal to ring terminal with
  screws**. Unlike the fuselage side, where the
  [PDB and ESC connectors did not match (XT90)](../../power/holybro-pdb-300a-side-entry/README.md#pdb-to-esc-connector-mismatch-resolved-by-soldering-2026-08-31),
  **no connector rework is needed inside the wing**.

> [!WARNING]
> Check polarity: match the silkscreen `+`/`−` marks against the red (+) / black (−) wires.

### Signal: S1–S4 header

Each channel is one `PWM / +5V / GND` 3-pin set and takes a standard servo connector.

| Load | Connector | Caution |
|---|---|---|
| 2 VTOL ESCs | 3-pin housing, **white (Signal) + black (GND), middle slot empty** ([ESC connector inspection](../../esc/mfe-esc-6s-100a/README.md#signal-connector-inspected-2026-08-14)) | With the middle empty it **also fits reversed**. Align white with the `PWM` row; reversed, the motor does not spin |
| 1 aileron servo | Standard 3-pin (signal/+5V/GND all wired) | All 3 pins used. **Plugging it in reversed damages the servo** |

> [!WARNING]
> ESC and servo connectors look the same but are **wired differently** (ESC: 2 pins only; servo: all 3). A reversed servo
> really does burn, so confirm the `+5V` row on the silkscreen before plugging in.

### Left/right wing channels

The board is the same part on both wings, but **the signals arriving from the fuselage differ**:

| Wing | ESC signals (9-pin connector) | Servo signal |
|---|---|---|
| Left | Pin 5 = ESC A3, pin 6 = ESC A2 | Pin 7 = Servo M1 |
| Right | Pin 5 = ESC A1, pin 6 = ESC A4 | Pin 7 = Servo M5 |

The boards are interchangeable, but **after installation the motor rotation direction and channel mapping differ between
left and right**. Swapping the wings during assembly breaks the match with the FC channels.

### Assembly order

1. Confirm the 9+2 wing connector **matches 1:1** (manufacturer warning, prevents short circuits).
2. Power: screw the ring terminals to the `+`/`−` screw terminals and check polarity.
3. Signals: plug the 2 ESCs and 1 servo into their assigned channels among S1–S4, with **white toward `PWM`**.
4. **Before applying power**, check `+`↔`−` for a short with a multimeter.
5. With the propellers removed, check motor rotation direction and channel mapping.

### Connections in the airframe

| Item | Detail |
|---|---|
| Location | [Adaptor / aileron servo cabin](../../../airframes/striver-mini-vtol/README.md#structure-and-cabins) (centre of the wing) |
| Upstream | Fuselage power and signals through the [wing-to-fuselage 9+2 connector](../../../airframes/striver-mini-vtol/README.md#photos) |
| Downstream | VTOL rotors ([MFE ESC 650](../../esc/mfe-esc-650-50a/README.md) + [MFE M4112 KV460](../../motors/mfe-m4112-kv460/README.md)), aileron servo ([MFE 3054](../../servos/mfe-s3054/README.md)) |

## Notes and open questions

Resolved:

- Whether the two boards were separate units with different functions: resolved 2026-08-14. Close-up inspection showed
  **two boards of the same design** (left and right wing). The apparent 3 vs 2 screw terminals was the front board hiding
  the rear one; **both boards have two terminals, `−`/`+`**.
- `PWM/+5V/GND` order: resolved 2026-08-14, confirmed on the silkscreen on both edges.
- Channel count, S1–S4 (4 channels) vs S1–S5 (5 channels) in the airframe document: the photo shows **only S1–S4** on both
  the top and bottom labels, with no sign of a fifth channel. The
  [adaptor / aileron servo cabin description](../../../airframes/striver-mini-vtol/README.md#structure-and-cabins) has
  since been corrected to S1–S4.

Open:

- **Which load each of S1–S4 drives is not confirmed.** Each wing needs 2 VTOL ESCs (front/rear rotor) + 1 aileron servo =
  **3 channels**, so one of the 4 channels is probably spare or used for airspeed. The mapping between S1–S4 and the
  [9-pin wing connector map](../../../airframes/striver-mini-vtol/README.md#41-wiring-reference-pixsurvey-v3-fc) (left:
  ESC A3/A2 + Servo M1, right: ESC A1/A4 + Servo M5) still has to be checked on the hardware.
- Which channels the two 3-pin connectors on the left come from is not confirmed.
- The full silkscreen revision string is not readable (only the `V1.2` part).

## Images

| Item | File | Notes |
|---|---|---|
| Product photo | [images/01-product-photo.png](images/01-product-photo.png) | Two boards stacked |
