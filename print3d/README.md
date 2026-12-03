# print3d: SHADE01 3D-printed model

Turns the cockpit's 3D model into a **printable solid** to produce a desktop model.
Still in preparation: only the folder and these notes exist; there is no print script yet (2026-09-27).

## Relationship to the source model

- The single source of the geometry is [`web/model/striver.py`](../web/model/striver.py) (a Blender 4.5 script).
  No separate print geometry is drawn; the print script loads the source and **only post-processes** it. When the
  aircraft dimensions change, fixing the source updates both.

> [!WARNING]
> Do not modify the source model for printing. The cockpit (`web/public/cockpit.js`) finds parts by node name
> (`rotor_*`, `aileron_*`, `hatch_*`, `bay_*`, ...). Changing names or structure silently removes rotors, control
> surfaces and bays from the screen.

- When run, the source exports a `.glb` at the end (`bpy.ops.export_scene.gltf`, currently line 2131 of
  `striver.py`). A print script that only needs the geometry must have a way to skip this; see
  [Open decisions](#open-decisions).

## Files

```text
print3d/
  README.md     this document: decisions, rules, procedure
  print.py      (planned) striver.py geometry -> print processing -> STL/3MF
  out/          (planned) output files, not committed (.gitignore)
```

Usage (planned, same form as the source script):

```bash
~/tools/blender-4.5.9-linux-x64/blender -b -P print3d/print.py -- print3d/out/shade01_1-10.stl
```

## Default scale: 1:10

| Scale | Wingspan | Length | Propeller ⌀ | Print bed |
|---|---|---|---|---|
| 1:12 | 175 mm | 100 mm | 36 mm | 180 mm class, resin |
| **1:10** | **210 mm** | **120 mm** | **43 mm** | **220 to 256 mm FDM, one piece** |
| 1:8 | 262 mm | 150 mm | 54 mm | diagonal on a 256 mm bed |
| 1:5 | 420 mm | 240 mm | 86 mm | split wings, assembled |

Source dimensions: wingspan 2,100 mm, fuselage 1,200 mm, rotor radius 0.215 m (`striver.py`).

## Processing rules

The source is built for display and cannot be printed as is. The print script must:

| Target | State in source | Action |
|---|---|---|
| `bay_*` | Click areas (invisible boxes) | Remove |
| `in_*` | Parts inside the fuselage (battery, FC, ESC, ...) | Remove |
| `registration`, `name` | Zero-thickness lettering planes | Remove (use a sticker) or emboss 0.3 to 0.5 mm |
| `hinge_*`, `servo_*`, `panel_seam_*` | 1.5 mm plates and groove lines | Remove; 0.15 mm at 1:10 |
| `root_band_*`, `center_panel_*`, `band` | Thin shells over the surface, open-ended tubes | Remove (paint instead) |
| Propeller blades | 4 mm thick, 0.4 mm at 1:10 | Thicken to the minimum, or remove and keep up to the motor |
| Everything else | Separate overlapping meshes per part | Merge into one (Boolean union or Voxel remesh) |

The rotor discs (spin indicator) are added on screen by `cockpit.js` and are not in the model.

**Minimum thickness (at print scale):** FDM 1.2 mm, resin 0.6 mm. Anything thinner is thickened or removed.

## Procedure

1. Build the source geometry with `print.py` and process it according to the rules above.
2. Apply the scale (Blender units m to print mm: ×100 for 1:10).
3. Check with the Blender **3D Print Toolbox**: closed solid (manifold), nothing below the minimum thickness.
4. Export STL/3MF to `out/`.
5. Set orientation and supports in the slicer; for a one-piece print, belly down.
6. Print once and record any broken areas under [Print log](#print-log).

## Open decisions

- [ ] Printer model and bed size, to fix the scale
- [ ] FDM or resin
- [ ] One piece or split (if split, locating pin positions)
- [ ] Propellers: thickened and included, or removed with only the motors kept
- [ ] Markings: embossed or sticker
- [ ] How to skip the source `.glb` export: add an argument to `striver.py`, or split the geometry into a module

## Print log

(none yet)
