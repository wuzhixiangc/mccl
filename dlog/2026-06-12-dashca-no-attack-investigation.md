# 2026-06-12 DashCA "No Attack, Only Item Switching" Investigation

## Symptom

Live test (`!dashca target:awndawd ignore:testbot maxself:20`, 15:45-15:46 on
the local skyblock server): the bot visibly only switched hotbar items and
never attacked or detonated anything.

## Evidence

`runs/botc/tmp/dashca_audit.ndjson` (run 1781249482936, 405 records):

- 81 `place_crystal` action_sent, 4 `place_anchor`, 5 `charge_anchor`,
  4 `detonate_anchor` — but **zero `attack_entity` / `break_existing_crystal`**
  events. The planner never saw a crystal entity spawn, so it kept re-planning
  and re-sending placements.
- Early records show client vs server position divergence of ~14 blocks
  (client `(-2.2, -63, 7.4)` vs server `(5.2, -63, -4.8)`); late records
  converge to ~0.8 with eye-to-block distance 3.5-3.8 (in reach), and
  placement still had no effect.

Server side (`/Users/wuzhixiang/mcservertestskyblock`):

- `server.properties`: `spawn-protection=16`, `gamemode=creative`,
  `force-gamemode=true`, offline mode, Fabric 1.21.11.
- `world/level.dat` spawn pos = `(0, -60, 0)`.
- All crystal placement blocks in the run (e.g. `(-1,-64,-11)`, `(-6,-64,6)`)
  are within Chebyshev distance 16 of spawn.
- `testbot` is **not** in `ops.json`.

## Root causes

1. **Environment: spawn protection.** Non-op players cannot build/use items
   on blocks within `spawn-protection` radius; the server silently drops the
   `use_item_on` packets. No crystal ever spawned, so DashCA's
   place-then-break loop never reached the break step. Hotbar slot changes
   are always accepted, which is why only item switching was visible.
2. **Code: swapped item ids in `pymcclient/items.py`.**
   `respawn_anchor` and `glowstone` were swapped
   (`respawn_anchor=367, glowstone=1397`; registry truth is
   `glowstone=367`, `respawn_anchor=1397`, confirmed against
   `pymcclient/data/items_1_21_11.json` and the live `!items` output).
   Effect: "place anchor" selected glowstone, "charge anchor" selected the
   anchor item, and the anchor detonator filter compared against the wrong
   id. The whole respawn-anchor cycle was scrambled even ignoring spawn
   protection.

## Fixes

- Corrected `ItemIds` in `pymcclient/src/pymcclient/items.py`
  (`glowstone=367`, `respawn_anchor=1397`).
- Added `test_item_ids_match_registry_data` in
  `pymcclient/tests/test_combat_helpers.py`: validates every `ItemIds` field
  against `items_1_21_11.json` so ids can no longer silently drift.

Validation: full suites `277 passed`
(`PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q`).

## Crystal PvP mechanics research (for DashCA correctness)

Confirmed via Minecraft Wiki / crystal PvP guides:

- Crystals place only on obsidian/bedrock, require the two blocks above to be
  air/replaceable AND no entity intersecting the placement column. A target
  standing on the base block prevents placement.
- Crystals explode when attacked by anything (even 0-damage hits);
  explosion power 6, damage biased toward the lower half of hitboxes —
  knock target up, then place+break ("hit-crystal", "dtap").
- Core loop: place -> break immediately -> reposition; respawn anchors are an
  overworld alternative (place anchor -> glowstone charge -> right-click with
  non-glowstone item).
- I-frames: 0.5s damage/knockback immunity window; face-placing trades on it.
- Server-side interaction ranges (1.20.5+ attributes):
  block ~4.5 (+1 leniency), entity ~3.0 (+1) in survival; creative is wider.
  DashCA's `place_range=4.8` and crystal-break gate `place_range+1.0=5.8`
  are borderline for survival entity reach — worth revisiting if live tests
  show attacks being silently dropped.

## Next live test checklist

1. Fix the environment first, either:
   - in-game as an op (e.g. `awndawd`): `/op testbot`, or
   - `spawn-protection=0` in `server.properties` + restart, or
   - fight > 16 blocks away from `(0, -60, 0)`.
2. Target must be in survival (creative players take no explosion damage).
3. Re-run `!dashca target:<name> ignore:testbot` and check
   `dashca_audit.ndjson` for `break_existing_crystal` / `attack_entity`
   events following `place_crystal`.
4. If placements succeed but attacks are dropped, revisit the crystal-break
   reach gate in `pymcclient/src/pymcclient/combat/dashca.py`.
