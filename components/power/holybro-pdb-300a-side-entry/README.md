# Holybro PDB 300A (Side Entry)

High-current power distribution board from Holybro. It is mounted in the
[distribution cabin](../../../airframes/striver-mini-vtol/README.md#photos) of the
[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md) and feeds battery power to the ESCs.

- Manufacturer: Holybro, SKU 18139
- Product page: https://holybro.com/products/power-distribution-board-pdb-300a-side-entry
- Use: battery power distribution to each ESC ([MFE ESC 650](../../esc/mfe-esc-650-50a/README.md) ×4,
  [MFE ESC 6100](../../esc/mfe-esc-6s-100a/README.md) ×1)
- Rating: 300A continuous / 1000A burst

## Specifications

### Connectors (Side Entry version, SKU 18139)

| Connector | Count | Orientation |
|---|---|---|
| XT90 | 5 | Side-facing |
| XT30 | 2 | Side-facing |
| High current screw terminals | — | BAT-IN input |

### Dimensions

| Item | Value |
|---|---|
| Board size | 80×80mm |
| Mounting pattern | 70×70mm (M3 mounting holes) |
| Board height (including side connectors) | About 20mm |
| Mounting holes | M3 |

Full dimension drawing: [images/01-product-page-specs-dimensions.png](images/01-product-page-specs-dimensions.png)

## Installation in this aircraft

One unit, bought separately (not included in the PNP kit).

### Power path

```text
Battery (6S LiPo)
      │
      ▼
[PM08-CAN]  BAT IN ──internal shunt──► BAT OUT     ← power module comes first, in series
      │                                   │
      └─► CAN/5.2V ──► FC                 ▼
                        BAT-IN (screw terminal) ──► PDB 300A (Side Entry)
                                              │
                    ┌─────────────┬───────────┼───────────┬─────────────┐
                  (XT90)        (XT90)      (XT90)      (XT90)       (XT90)   ← PDB outputs
                    ┆             ┆           ┆           ┆             ┆
                    ┆   conversion needed (ESC side is ring terminal, not XT90)
                    ▼             ▼           ▼           ▼             ▼
              VTOL ESC #1   VTOL ESC #2  VTOL ESC #3  VTOL ESC #4  Cruise ESC
             (OT2.5-4 ring terminal)                          (OT2.5-4 ring terminal)
```

- The PDB sits downstream of the [PM08-CAN](../holybro-pm08-can/README.md) (on its BAT OUT side). The PM08 is in
  series (in-line) between the battery and the PDB; it is not a parallel sensing tap at the PDB input. Confirmed from
  the "Battery IN/OUT Options" section of the Holybro product page (2026-08-03).
- The PDB battery input is the BAT-IN screw terminal (high-current input). The PM08 BAT OUT connects here.
- Each ESC branches off an XT90. This exceeds the connector rating; see the warning below.
- The two XT30s are for low-current peripherals (servo power, payload, etc.).
- The battery is not connected to the PDB directly; it comes in through the PM08 (see [Power path](#power-path)).

### PDB to ESC connector mismatch, resolved by soldering (2026-08-31)

The PDB outputs are XT90, but the power input leads of all five ESCs end in `OT2.5-4` cold-crimp ring terminals.
This is a different connector type, not a gender mismatch, so they cannot be connected as delivered.

| Part | Power input termination | Source |
|---|---|---|
| VTOL ESC ×4 ([MFE ESC 650 50A](../../esc/mfe-esc-650-50a/README.md#connectors-and-wiring)) | 16AWG, OT2.5-4 ring terminal | Documentation, plus the ring terminal on the red lead in the [product-photos.webp](../../esc/mfe-esc-650-50a/images/product-photos.webp) photo |
| Cruise ESC ×1 ([MFE ESC 6S 100A](../../esc/mfe-esc-6s-100a/README.md#connectors-and-wiring)) | 12AWG, OT2.5-4 ring terminal | Documentation |

The PDB screw terminal is a single BAT-IN input, so the five ESCs cannot be attached there.

Fix (done): the ESC ring terminals were cut off and connectors soldered on directly. No adapter cables are used, so
there are no extra contact points to heat up. The aircraft flies in this configuration.

> [!WARNING]
> The XT90 connectors (45A continuous) are exceeded in normal operation and need replacing (XT120/AS150 class).
> Measurements: [OPERATIONS.md](../../../OPERATIONS.md).

Continuous connector ratings (Holybro
[Connector & Wire Rating](https://docs.holybro.com/power-module-and-pdb/power-module/connector-and-wire-rating)):
XT60 30A / XT90 45A / XT120 60A / AS150 75A / AS300 150A. The connectors, not the board, are the bottleneck.

## References

| Content | File |
|---|---|
| Exterior and dimension drawing | [images/01-product-page-specs-dimensions.png](images/01-product-page-specs-dimensions.png) |
