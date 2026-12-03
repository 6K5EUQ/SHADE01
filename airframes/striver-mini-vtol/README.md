# Striver Mini VTOL (Makeflyeasy)

A 2100 mm class 4+1 VTOL fixed-wing UAV built for aerial survey and mapping. This document covers the manufacturer data
and the configuration of the one airframe operated from this repository.

| Item | Value |
|---|---|
| Manufacturer | Makeflyeasy (MFE) |
| Model | Striver Mini VTOL 4+1 2100mm |
| Option owned | **PNP** (Plug aNd Play: flight platform + power system; autopilot, telemetry and RC not included) |
| Technical documentation | https://doc.makeflyeasy.com |
| Community (QQ) | makeflyeasy aerial-survey exchange group, 293334316 |

## Overview

The Striver Mini VTOL is a 7 kg class vertical take-off and landing fixed-wing aircraft. The default layout is "4+1": four
VTOL (lift) motors and one cruise (propulsion) motor. A "4+2" mode with two cruise motors is also supported.

The aerodynamic shape is optimised around an inverted-T tail. The wings and the vertical and horizontal tails come apart
without tools, which keeps the aircraft portable.

## Specifications

| Item | Value |
|---|---|
| Materials | EPO, EVA, carbon fibre, engineering plastics, etc. |
| Wingspan | 2100mm |
| Rotor arm length | 744mm |
| Fuselage height (without foot pads) | 156mm |
| Fuselage length | 1200mm |
| Wing area | 59dm² |
| Cruise speed | 18–21 m/s |
| Max payload | 1kg |
| Max take-off weight | < 7.5kg |
| Max take-off altitude | 3000m (above sea level) |
| Service ceiling | 4500m (above sea level) |
| Wind resistance | Class 5 (normal operation) |
| Take-off / landing | Vertical (VTOL) |
| Load compartment size | 220×150×110mm |
| Transport box size | 1.08×0.35×0.48m |
| Assembly | Tool-less quick release |

### Endurance

| Scenario | Time / distance | Conditions |
|---|---|---|
| Range 1 | 82min / 95km | Speed 19m/s, payload 600g, battery 6S@16000mAh ([Fullymax 6S 16000mAh](../../components/batteries/fullymax-6s-16000mah/README.md)), take-off weight 6.5kg, altitude 500m |
| Range 2 | 112min / 127km | Speed 19m/s, payload 600g, battery 6S@22000mAh, take-off weight 7.1kg, altitude 500m |

## Structure and cabins

PNP includes the airframe (platform) and the power system (motors, ESCs, propellers, servos) only. The FC, GPS and
digital-link cabins in the table below are supplied as empty spaces; the modules must be bought and fitted separately.

| Section | Description | PNP status |
|---|---|---|
| Head cabin (nose) | Motor base: PC alloy plastic, supports motors up to φ60mm outer diameter. Built-in ESC bay, max ESC size 71×38mm | Cruise motor and ESC fitted |
| Battery cabin | 260×130×72mm, supports batteries up to 6S@30000mAh. Battery holder is CNC-machined PC board | Empty (battery sold separately) |
| Distribution cabin | Injection-moulded engineering plastic. (Option) dual-channel redundant flight-controller power, one servo power circuit, one payload power circuit. Antenna hole reserved for the digital link | Empty cabin structure only; the redundant power board is an optional extra |
| Load (payload) cabin | 220×150×110mm. Fits Sony A7R series cameras and 5-lens oblique cameras. Quick-release auxiliary carbon tube | Empty (camera/gimbal separate) |
| Flight control (FC) cabin | Open platform design, compatible with open-source and commercial FCs | **Empty cabin**; FC not included (the Pixsurvey Cube V3 in the PDB photo is an example from the PIX/PRO/CAN/IND options) |
| RTK/GPS cabin | Rear of the fuselage, 78×58×37mm. Takes a GPS + compass module. A PPK antenna position is reserved behind the GPS cabin | **Empty cabin**; GPS module not included |
| Wing structure | Main carbon tube φ12×900mm, auxiliary carbon tube φ10×530mm. Wing-to-fuselage joint: custom industrial 9+2 high-current connector (D-sub 9-pin + 2 power pins) | Included (platform) |
| VTOL rotor arms | 20mm square carbon-fibre tube, **clamped to the wing's main and auxiliary carbon tubes** (not attached to the fuselage), removable as one unit | Included (platform) |
| Rotor arm to motor joint | Aluminium-alloy self-locking folding mechanism (one-touch fold + rotary lock) | Included (platform) |
| Multirotor motor base | CNC-machined, anodised aluminium alloy. Supports motors up to φ65mm outer diameter. ESC bay 67×31×12mm | VTOL motors and ESCs fitted |
| Wing motor mount (4+2 mode) | Embedded box structure, supports motors up to φ44mm outer diameter (4+2 mode only) | Structure only; 4+2 motors/ESCs not included (the stock power system is 4+1) |
| Adaptor / aileron servo cabin | Centre of each wing, used to route ESC and servo wiring. A **wing terminal board** (2 metal screw terminals for power distribution, connector block S1–S4 for signal distribution; see [MFE Wing Terminal FDZ Mini](../../components/wiring/mfe-wing-wiring-board/README.md)) distributes power and signals from the wing connector to the front/rear rotors and the aileron servo. An airspeed sensor (pitot) module can be fitted here | Servo + **2 wing terminals included** (configuration list "Wing terminal ×2"). Airspeed sensor not included in PNP (optional extra) |
| Vertical tail | 5-point integrated tool-less quick release; a 9-pin gold-plated connector separates the mechanical and electrical connections together | Included (platform) |
| Horizontal tail | Tool-less quick release (one-touch lock/release). Left and right halves have independent servos, so the aircraft can still return if one fails | Servos fitted |

> [!WARNING]
> VTOL power path: the VTOL ESCs and motors sit on the rotor arms, which are attached to the wings. There is no direct
> wire from the fuselage PDB to the rotor arms. Power always passes through the **wing-to-fuselage 9+2 connector** (see
> "Wing structure" above) and the wiring inside the wing. Removing a wing disconnects power and signals at this connector.

### Power path (Holybro build)

```text
Battery (6S LiPo)
   │
   ▼
[PM08-CAN]  BAT IN ─shunt─► BAT OUT       ← in-line, voltage/current sensing
   │                          │
   ├─CAN──► FC CAN1           │            (sensing, JST-GH 4-pin)
   ├─5.2V─► FC Power1         │            (FC power, JST-GH 6-pin)
   └─5.2V─► unused            │            (6C Mini has no Power2)
                              ▼
                       [PDB 300A] BAT-IN
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
        Cruise ESC      Wing-to-fuselage 9+2 connector (left/right)
        (head cabin)             │
                                 ▼
                          Wing wiring ──► rotor arm ──► VTOL ESC ×4
```

- The PM08 sits **in series between the battery and the PDB**. Wiring the battery straight to the PDB bypasses current
  measurement. See [PM08-CAN power path](../../components/power/holybro-pm08-can/README.md#power-path-in-line-passthrough).
- The system continuous-current limit is the PM08's **200A**. The PDB is rated 300A, but the PM08 is the bottleneck in the
  series path.
- Connector ratings: XT90 is 45A continuous. Ring terminals with 8AWG or heavier wire are recommended for the main trunk
  (battery → PM08 → PDB).
- The PM08-to-FC connection needs a splitter cable. The PM08 has a combined power + CAN 6-pin connector (Molex 2.0mm); the
  6C Mini takes CAN1 (4-pin) and Power1 (6-pin) separately (JST-GH 1.25mm). See
  [PM08-CAN FC connection](../../components/power/holybro-pm08-can/README.md#connection-to-the-fc-pixhawk-6c-mini).
- FC power cannot be made redundant. The [Pixhawk 6C Mini](../../components/fc/holybro-pixhawk-6c-mini/README.md) has no
  Power2 port, so only one of the PM08's two 5.2V outputs is used. For the same reason the distribution cabin's
  "dual-channel redundant flight-controller power" option cannot be used.

### Current system diagram

Power and FC peripherals as currently installed. There are three links (USB, LTE via the Pi5, ELRS) and the ground station
is rim3. See [current operating limits](../../CLAUDE.md#지금-걸려-있는-제한).

```text
[Battery 6S 16000mAh]
        │
        ▼
   [PM08-CAN] ──CAN1──────────┐
        │  (voltage/current)  │
        │  ──5.2V(Power1)────┐│
        ▼                    ▼▼
   [PDB 300A]           [Pixhawk 6C Mini]
        │                    │
   (motor/ESC power)         ├── GPS1 ──────► [Holybro M10N GPS]
                             ├── I2C ───────► [Airspeed sensor] ──► pitot tube
                             ├── TELEM1 ────► [RP4TD-M receiver] ··ELRS·· [Boxer transmitter] ── backpack ──► rim3 shadex-link
                             │  (MAVLink, MAV_0_CONFIG=101)
                             ├── GPS2 ──────► [Pi5 shade01] ──LTE·Tailscale──► rim3  (+ IMX219 camera, web relay)
                             │  (MAVLink, MAV_1_CONFIG=202, 921600)
                             └── USB ───────► [rim3] bridge → tracker → web (ground work)
```

- **RC and telemetry**: the [RP4TD-M receiver](../../components/receivers/radiomaster-rp4td-m/README.md) carries RC and
  telemetry together as **MAVLink** on TELEM1 (UART7, `MAV_0_CONFIG=101`). The transmitter backpack is woken and received by
  `shadex-link` on rim3; see the [SHADEX design](../../shadex/DESIGN.md). Tracker link priority is USB → LTE → ELRS.
- **LTE**: the onboard [Pi5](../../pi/README.md) (`shade01`) is connected to the FC GPS2 UART (`MAV_1_CONFIG=202`, 921600)
  and forwards to rim3 over LTE and Tailscale. The Pi5 also records the IMX219 camera and runs the web relay
  (`shade-livepush`).
- **USB**: direct connection to rim3. The bridge sends only to the rim3 tracker; see [bridge](../../shade-bridge/README.md).
- **Battery level**: the PM08 CAN sensing values reach the ground through the FC.
- **TELEM2**: dead (2026-08-31).
- **Firmware**: custom PX4 **v1.17.0** `37e76b278a`, flash 89.7%; see [build](../../docs/firmware/BUILD.md).
- The output assignment of the 5 ESCs and 5 servos is in [OPERATIONS.md](../../OPERATIONS.md) and
  [output assignment](../../config/SETTINGS.md#2-출력-배치-실측-확정-2026-09-01).

## Flight modes

- **4+1 mode**: 4 VTOL motors + 1 front tractor (pull) cruise motor (default)
- **4+2 mode**: 4 VTOL motors + 2 wing-mounted cruise motors

## 4+1 wiring reference (Pixsurvey V3 FC)

This diagram comes from the manufacturer PDF and describes the complete aircraft with its FC fitted. The PNP aircraft has
no FC, so the channel layout below is only a reference pin map for fitting your own FC.

| Channel | Function |
|---|---|
| A1 (9) | Right front motor |
| A2 (10) | Left rear motor |
| A3 (11) | Left front motor |
| A4 (12) | Right rear motor |
| A5 (13) | Camera shutter cable |
| M1 | Left aileron |
| M2 | Left horizontal tail |
| M3 | Left throttle (front tractor motor) |
| M4 | Vertical tail |
| M5 | Right aileron |
| M6 | Right horizontal tail |
| M7 | Parachute |
| M8 | Right throttle |
| PPM/SBUS | Receiver input |

Wing connector pin map (9-pin, same on left and right):

| Pin | Function |
|---|---|
| 1 | Airspeed− |
| 2 | Airspeed SDA |
| 3 | Airspeed SCL |
| 4 | Airspeed 5V |
| 5 | ESC A3 (left) / A1 (right) |
| 6 | ESC A2 (left) / A4 (right) |
| 7 | Servo M1 (left) / M5 (right) |
| 8 | Servo 5V |
| 9 | Servo− |
| A1/A2 | Power+ / Power− (VTOL motor power) |

> [!WARNING]
> Manufacturer warning: before applying power, confirm that the connector wiring matches 1:1 on both sides, to avoid a
> short circuit.

## Configuration list

Options: **KIT** (airframe only) / **PNP** (platform + power system) / **PIX** (+ PixPilotV3 FC) / **PRO**
(+ PixPilotV6 Pro FC) / **CAN** (+ CAN bus FC) / **IND** (ready-to-fly, PixSurvey A2 + full RC set).

### Flying platform (all options)

| Part | Spec | Qty |
|---|---|---|
| Striver left wing | — | 1 |
| Striver right wing | — | 1 |
| Striver rotor arm | — | 2 |
| Striver rotor motor seat | — | 4 |
| Striver fuselage | — | 1 |
| Striver fuselage accessories | — | 1 |
| Striver vertical tail | — | 1 |
| Striver horizontal tail | — | 1 |
| Striver accessory kit | — | 1 |
| Striver foam case | — | 1 |

### Power system (PNP and above)

| Part | Spec | PNP | PIX | PRO | CAN | IND |
|---|---|---|---|---|---|---|
| Cruise motor | 4120 KV430 ([MFE X4120 KV430](../../components/motors/mfe-x4120-kv430/README.md)) | 1 | 1 | 1 | 1 | 1 |
| Cruise ESC | 6S 100A ([MFE ESC 6100](../../components/esc/mfe-esc-6s-100a/README.md)) | 1 | 1 | 1 | 1 | 1 |
| Cruise propeller | APC1612 | 1 | 1 | 1 | 1 | 1 |
| VTOL motor | M4112 KV460 ([MFE M4112 KV460](../../components/motors/mfe-m4112-kv460/README.md)) | 4 | 4 | 4 | 4 | 4 |
| VTOL ESC | 6S 50A ([MFE ESC 650](../../components/esc/mfe-esc-650-50a/README.md)) | 4 | 4 | 4 | 4 | 4 |
| VTOL propeller | 1550 (CW/CCW pair) | 2 pairs | 2 pairs | 2 pairs | 2 pairs | 2 pairs |
| Servo | S3054 ([MFE 3054](../../components/servos/mfe-s3054/README.md)) | 5 | 5 | 5 | 5 | 5 |
| UBEC | 3S–14S, 5.3V 10A ([MFE UBEC](../../components/power/mfe-ubec-3s14s-10a/README.md)) | 1 | 1 | – | – | – |
| Wing terminal (connector) | ([MFE Wing Terminal FDZ Mini](../../components/wiring/mfe-wing-wiring-board/README.md)) | 2 | 2 | 2 | 2 | 2 |
| Power cable pack | — | 1 | 1 | 1 | 1 | 1 |

> [!NOTE]
> The older spec sheet in the manufacturer PDF lists a 6S 80A cruise ESC, 5008 KV380 VTOL motors and 1755 propellers. The
> latest 4+1 configuration list replaces these with a 6S 100A cruise ESC, M4112 KV460 VTOL motors and 1550 propellers.
> The parts actually bought and owned follow the latest list (M4112 KV460 / 6S 100A / 1550).

### Autopilot systems (not in PNP)

| Part | PIX | PRO | CAN | IND |
|---|---|---|---|---|
| PixPilotV3 FC module | 1 | – | – | – |
| PMU module | 1 | – | – | – |
| POS2 module | 1 | 1 | – | – |
| I2C airspeed sensor | 1 | 1 | – | – |
| PixPilotV6 Pro FC module | – | 1 | 1 | – |
| PDB CAN power management | – | 1 | 1 | – |
| POS3 CAN GPS module | – | – | 1 | – |
| CAN airspeed sensor | – | – | 1 | – |
| PixSurvey A2 autopilot | – | – | – | 1 |
| PixSurvey A2 GPS | – | – | – | 1 |
| PixSurvey A2 centre plate | – | – | – | 1 |
| PixSurvey A2 safety switch | – | – | – | 1 |
| PixSurvey A2 power management | – | – | – | 1 |
| PixSurvey A2 airspeed sensor | – | – | – | 1 |

### Digital transmission (not in PNP)

| Part | PIX | PRO | CAN | IND |
|---|---|---|---|---|
| T900 Pro digital link (1 pair) | 1 | 1 | 1 | 1 |
| Glue-stick antenna | 2 | 2 | 2 | 2 |
| Signal extension cable | 1 | 1 | 1 | 1 |
| 17dBi fibreglass antenna | – | – | – | 1 |

### Remote control (IND only)

| Part | IND |
|---|---|
| ET10 transmitter | 1 |
| ET10 receiver and wiring | 1 |
| ET10 battery | 1 |

## This aircraft (PNP build)

- **Included**: flight platform (fuselage, wings, rotor arms, vertical and horizontal tails, case) and power system (cruise
  and VTOL motors, ESCs, propellers, servos, UBEC, wing terminals, power cables).
- **Bought separately** (Holybro ecosystem instead of the Makeflyeasy stock parts):

  | Function | Part | Notes |
  |---|---|---|
  | FC (autopilot) | [Holybro Pixhawk 6C Mini](../../components/fc/holybro-pixhawk-6c-mini/README.md) | |
  | GPS | [Holybro M10N](../../components/gps/holybro-m10n/README.md) | |
  | Airspeed sensor | [Holybro Airspeed](../../components/sensors/holybro-airspeed-dronecan/README.md) | One unit, no redundancy. **I2C**, connected to the FC I2C port with the pitot tube fitted; confirmed working on 2026-08-08. Pins 1–4 of the wing connector in the manufacturer diagram (Airspeed−/SDA/SCL/5V) remain valid |
  | Power distribution | [Holybro PDB 300A Side Entry](../../components/power/holybro-pdb-300a-side-entry/README.md) | |
  | Power module | [Holybro PM08-CAN (14S, 200A)](../../components/power/holybro-pm08-can/README.md) | |
  | Ground station | [SHADEX app](../../shadex/README.md) on rim3 (control); QGroundControl (USB ground work) | |
  | RC receiver | [RadioMaster RP4TD-M](../../components/receivers/radiomaster-rp4td-m/README.md) | Wired to FC TELEM1 (UART7), ELRS bound 2026-08-19, MAVLink (`MAV_0_CONFIG=101`) |
  | RC transmitter | [RadioMaster Boxer](../../components/transmitters/radiomaster-boxer/README.md) | ELRS bound with a **binding phrase** (same phrase entered in the transmitter and receiver web UIs) |

- **Not included (bought separately)**:
  - Digital transmission (telemetry/video) system (T900 Pro, antennas, etc.). The Pi5 LTE link and ELRS are used instead.
  - Camera/gimbal payload. An IMX219 camera is currently mounted on the Pi5 ([`pi/`](../../pi/README.md)).
- **Main battery**: [Fullymax 22.2V 6S 16000mAh 25C (XT90S)](../../components/batteries/fullymax-6s-16000mah/README.md),
  the same spec as the Range 1 endurance scenario.
- The FC, GPS and digital-link parts of [Structure and cabins](#structure-and-cabins) and
  [4+1 wiring reference](#41-wiring-reference-pixsurvey-v3-fc) are manufacturer reference material for the stock
  Pixsurvey V3. This aircraft uses a Holybro Pixhawk 6C Mini, so the channel layout differs; see the
  [Pixhawk 6C Mini README](../../components/fc/holybro-pixhawk-6c-mini/README.md).

## Measured surface dimensions (2026-08-22)

Usable flat areas for applying markings (registration number, serial number, etc.), measured on this aircraft. Catalogue
figures such as the 156mm fuselage height describe the full cross-section and do not account for curvature, control
surfaces or openings.

| Location | Usable area (height × width) | Notes |
|---|---|---|
| Fuselage side | **100 × 300mm** | Below the wing root. Cylindrical surface, so the start of the upper and lower curvature is excluded. The rear is a tapered cone and cannot be used |
| Vertical tail fixed fin | **250 × 150mm** | Fixed front part, rudder excluded. Flat but narrow |
| Left wing underside | **100 × 200mm** | Aileron excluded |

- The 156mm fuselage height is the full cross-section; the flat section without curvature is **100–110mm**.
- The vertical tail detaches as one piece via its 9-pin connector, so any marking on it comes off with it.
- Markings cannot go on control surfaces (ailerons, rudder).

## Photos

Reference photos of each section, extracted from the manufacturer PDF. Each image shows the outside and the inside
(cabin interior, wiring) of that section. Where a photo shows an FC, GPS or other module, that module is not part of PNP
according to the [configuration list](#configuration-list).

| Section | Photo | Notes |
|---|---|---|
| Overview | [01-overview.png](images/01-overview.png) | |
| Light/rigid structure (internal frame) | [02-structure-light-stable.png](images/02-structure-light-stable.png) | Carbon-fibre frame, internal box structure |
| Flight modes (4+1 / 4+2) | [03-flight-modes.png](images/03-flight-modes.png) | |
| Quick-release assembly / packing | [04-disassembly.png](images/04-disassembly.png) | Includes layout inside the transport box |
| Fuselage section | [05-fuselage-section.png](images/05-fuselage-section.png) | Lower support, inside of the wiring slot |
| Head cabin (nose), outside/inside | [06-head-cabin.png](images/06-head-cabin.png) | Motor, ESC grille, built-in ESC (inside) |
| Battery cabin, inside | [07-battery-cabin.png](images/07-battery-cabin.png) | Empty (battery sold separately for PNP) |
| Distribution cabin, inside | [08-distribution-cabin.png](images/08-distribution-cabin.png) | Redundant power board is an option (shown as example) |
| Load (payload) cabin, inside | [09-load-cabin.png](images/09-load-cabin.png) | Camera fitted as example (not in PNP) |
| Flight control (FC) cabin, inside | [10-flight-control-cabin.png](images/10-flight-control-cabin.png) | Pixsurvey Cube V3 fitted as example (not in PNP, supplied as an empty cabin) |
| RTK/GPS cabin, outside/inside | [11-rtk-gps-cabin.png](images/11-rtk-gps-cabin.png) | GPS module fitted as example (not in PNP, supplied as an empty cabin) |
| Wing structure, inside (carbon tubes) / connector | [12-wing-structure.png](images/12-wing-structure.png) | Includes close-up of the 9+2 pin connector |
| VTOL rotor arm, outside/inside | [13-vtol-rotor-arm.png](images/13-vtol-rotor-arm.png) | 3M reinforcement sticker, square-tube joint |
| VTOL motor mount detail | [14-vtol-motor-mount-detail.png](images/14-vtol-motor-mount-detail.png) | Folding joint, motor base, ESC board (inside) |
| Wing motor mount, 4+2 mode | [15-wing-motor-mount-4plus2.png](images/15-wing-motor-mount-4plus2.png) | 4+2 mode only, not in the stock power system |
| Adaptor / aileron servo cabin, inside | [16-adaptor-aileron-servo-cabin.png](images/16-adaptor-aileron-servo-cabin.png) | Wing terminal board, servo cabin interior |
| Vertical tail, outside/connector | [17-vertical-tail.png](images/17-vertical-tail.png) | 9-pin connector, servo joint |
| Horizontal tail, outside/inside (servo) | [18-horizontal-tail.png](images/18-horizontal-tail.png) | Independent left/right servos |
| Distributor spec sheet (material/origin/age/use) | [19-configuration-list-legacy.png](images/19-configuration-list-legacy.png) | Despite the file name this is not a parts list; it has the same content as [Distributor spec sheet](#distributor-spec-sheet) |
| Configuration list (latest, all 4+1 options) | [20-configuration-list-4plus1.png](images/20-configuration-list-4plus1.png) | Reference for the parts actually owned |

## Safety and disclaimer

Summary of the manufacturer text:

- Makeflyeasy survey-series products are sensitive items. The manufacturer accepts no liability for direct or indirect
  accidents. Military use is prohibited.
- Keep out of reach of children. Fly well clear of crowds and hazards. Do not fly when drunk, tired or mentally unwell.

## Distributor spec sheet

| Item | Value |
|---|---|
| Material | Foam |
| Country of origin | Mainland China |
| Recommended age | 14+ |
| Category | Vehicles / RC toys |

## References

- Makeflyeasy technical documentation: https://doc.makeflyeasy.com
