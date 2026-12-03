# Skills

Operating procedures for this aircraft, packaged as Claude Code skills and invoked as `/<skill-name>`.

## Overview

Following one flight in time order, the four skills are used in turn: before `shade01-test`, during `shade01-live`,
right after `shade01-sync`, afterwards `shade01-log`.

| Skill | Purpose |
|---|---|
| [shade01-test](shade01-test/SKILL.md) | Before flight: reads FC, mission, GPS, power and failsafe in one pass and gives GO / NO-GO. `./shade01 test` (read-only, 3–6 s) |
| [shade01-log](shade01-log/SKILL.md) | After flight: PX4 log (`.ulg`) list and analysis. `./qgc log list`, `./qgc log <number>` |
| [shade01-live](shade01-live/SKILL.md) | Live: reads rim3 tracker (`localhost:4400`) state and diagnoses links (read-only) |
| [shade01-sync](shade01-sync/SKILL.md) | Right after flight: downloads FC logs and uploads them to the web. `./qgc sync` |

## Installation

Claude Code reads skills from `~/.claude/skills/`. Link them there:

```bash
mkdir -p ~/.claude/skills
for s in shade01-test shade01-log shade01-live shade01-sync; do
  ln -sfn "$(pwd)/skills/$s" ~/.claude/skills/$s
done
```

Run this once on each new PC. Verify by checking that the content is readable, not that the link exists; a broken
symlink still looks fine in `ls -l`:

```bash
for s in shade01-test shade01-log shade01-live shade01-sync; do
  [ -f ~/.claude/skills/$s/SKILL.md ] && echo "ok $s" || echo "MISSING $s"
done
```

### After renaming a skill (2026-09-06)

`ln -sfn` only creates the new name. The symlink under the old name remains, and the same skill then appears under two
names. Remove the old links:

```bash
rm -f ~/.claude/skills/{preflight,qgc-live,qgc-log,flight-sync}
```

> [!WARNING]
> `~/.claude/skills/` also holds other projects' skills (`bewe-*` on `ku`). Do not empty it; remove links by name.

### Updating other PCs

After pushing, run `git pull` on each PC and relink. Account names differ per host ([ACCESS.md](../gcs/ACCESS.md)):

```bash
ssh ku@100.99.120.110 'cd ~/SHADE01 && git pull && \
  for s in shade01-test shade01-log shade01-live shade01-sync; do \
    ln -sfn ~/SHADE01/skills/$s ~/.claude/skills/$s; done'
```

This repository is the reference copy. A copy placed in `~/.claude/skills/` would diverge; the skills must be versioned
together with the aircraft documentation and thresholds.

## Why the skills live here

The thresholds in `shade01-log` (current 45 A, vibration 10/30, etc.) are specific to this aircraft. 45 A comes from the
[PM08 XT90 bottleneck](../components/power/holybro-pm08-can/README.md#current-capacity) and is wrong for any other
aircraft. Skills and aircraft documentation have to change together.

The same applies to `shade01-live`: the tracker ports (USB 14551 · ELRS 14552 · LTE 14553), the guarantee that uplink is
blocked, and the NaN pitfall all depend on this repository's implementation.

The 1 MB size threshold and the 7.7 s reconnect in `shade01-sync` are MAVFTP measurements on this FC
([FLIGHT-SYNC.md](../FLIGHT-SYNC.md)). The bridge unit name also comes from this aircraft's PC setup.

The expected values in `shade01-test` all come from [FC_CHANGELOG.md](../FC_CHANGELOG.md): `GF_*=0` (geofence
deliberately disabled), `RC_MAP_TRANS_SW=8` (SD = CH8, confirmed on the vehicle 2026-11-16), `VT_ARSP_TRANS=17`,
`MPC_THR_HOVER=0.65`. All of these are wrong for any other aircraft.
