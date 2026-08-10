# 2026-06-03 BotC / pymcclient Fix Pass

Starting a focused bug-fix pass for BotC and pymcclient after reviewing
`memory/`, recent `dlog/` entries, protocol notes, and the existing audit logs.

## Scope

- `pymcclient`: protocol semantics for Minecraft Java 1.21.11 / protocol 774,
  especially player position synchronization, the local player entity id, and
  MITM position handling.
- `runs/botc`: movement diagnostics, squad child-local entity mapping, and AI
  duplicate command handling.

## Constraints

- Do not change continuous movement origin back to stale `server_position`.
  Continuous movement should keep using the predicted/commanded position.
- Do not reintroduce tiny movement packet spam by resetting movement budget state
  on budget-starved ticks.
- Do not blindly send root-observed entity ids to child bots when a child-local
  entity id can be resolved.
- Do not restore root chat spam for internal squad commands.
- Do not treat `client.position` alone as proof of successful movement.

## Verification Targets

Unit tests:

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
```

Manual / real-server checks after code changes:

```text
!status
!goto <nearby flat coordinate>
!follow_entity <visible mob id> 1.6
!squad pve guards guard:<player> radius:16 target:nearest
```

Inspect `predicted_pos` vs `server_pos`, visible observer movement,
`runs/botc/tmp/squad_audit.ndjson`, and `runs/botc/tmp/ai_audit.ndjson`.

## Changes

- `pymcclient` now stores the local play `entity_id` from `LoginPlay`, resets
  play-session state on respawn while preserving that id, and allows
  `player_loaded` to be sent again after the next server position sync.
- MITM session cache now mirrors relative `PlayPosition` flag handling and keeps
  the local play `entity_id` from `LoginPlay`.
- BotC movement debug summaries now include predicted and server distances to
  the active target, plus server position, without changing continuous movement
  origin.
- Squad PVE audit records root target uuid/type/position, child candidate count,
  selected child-local target id/source, and fallback reason when the child
  cannot map the root target.
- AI inbound dedupe now treats commands as equivalent when one duplicate lacks a
  parsed sender but kind/prefix/message match within the existing 2s window.

## Validation

Focused checks:

```sh
PYTHONPATH="pymcclient/src" python -m pytest pymcclient/tests/test_client_actions.py pymcclient/tests/test_mitm_client_actions.py -q
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "movement or goto or follow_entity or server_position or direct_step"
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "squad"
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "recent_inbound or duplicate or reply_worker"
```

Full unit suite:

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
```

Result: `248 passed`. Pytest emitted one sandbox-related cache warning because
it could not write `/Users/wuzhixiang/.pytest_cache`.

Manual real-server checks still need to be run in a live BotC session:

```text
!status
!goto <nearby flat coordinate>
!follow_entity <visible mob id> 1.6
!squad pve guards guard:<player> radius:16 target:nearest
```

## Live Goto Follow-Up

A live Skyblock check showed `!goto 10 -60 -73` being accepted and queued, but
the bot remained visually stuck from the observer/player view. The likely
failure mode is a loaded chunk where local A* cannot resolve a stand-space path
because the server uses a void/skyblock dimension or incomplete local block
state, while the short horizontal line is still clear enough for conservative
direct movement.

Added a narrow fallback: when A* returns no waypoint for a nearby target, the
target is outside the arrival stop distance, vertical delta is small, and the
cached body-collision segment is clear, BotC sends the normal direct step. This
does not change continuous movement origin and does not bypass stable-arrival
checks when already inside the stop radius.

Validation:

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "nearby_clear_no_path or path_step_does_not_direct_step_when_astar_has_no_path or far_empty_astar_path"
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "movement or goto or follow_entity or server_position or direct_step or astar"
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests -q
```

Result: `127 passed` for the full BotC test suite.

## Pure pymcclient Local Probe

Added `runs/botc/tmp/pymcclient_forward_probe.py` to test movement without BotC
task logic or mcclientmod. The probe opens a mover `MinecraftClient`, optionally
opens a second observer `MinecraftClient`, waits for initial `PlayPosition`, then
sends repeated `move_and_look` packets in the current forward direction.

Local direct server check:

```sh
PYTHONPATH="pymcclient/src" python runs/botc/tmp/pymcclient_forward_probe.py \
  --host 127.0.0.1 --port 25566 --no-srv \
  --username PymcMvLocal --observer-username PymcObLocal \
  --password "" --steps 12 --step 0.20 \
  --output runs/botc/tmp/pymcclient_forward_probe_local_direct.json
```

Result: observer saw `PymcMvLocal` move from approximately
`(1.5, -60.0, -1.3)` to `(1.5, -60.0, 0.9)`. This proves basic
`pymcclient.move_and_look` serverbound movement is accepted and observer-visible
on `127.0.0.1:25566` in direct mode. The mover's `server_position` remained at
the initial `PlayPosition`, confirming that accepted normal movement is not
echoed back as authoritative `server_position`.

## PlayPosition Event Consumer Fix

Confirmed against Minecraft Wiki protocol docs and Yarn/NeoForge 1.21.11 API
docs that clientbound `Synchronize Player Position` / `PlayerPositionLookS2CPacket`
is a teleport/sync packet with relative flags. A set bit means the coordinate
or rotation value is relative; the client must confirm the teleport ID. This
means raw packet `x/y/z` is not always an absolute server position.

`pymcclient` already resolves those relative flags into `client.server_position`.
BotC's `position` event handlers were still passing raw `packet.x/y/z` into the
movement controller, which could corrupt the server sync position after relative
teleports. Root and child bot handlers now record `client.server_position`
through a small helper instead.

Also inspected `mcclientmod` compute/pathfinding:

- `mcclient/compute` is a plain DTO-based Java compute library. It returns
  path/action suggestions and intentionally does not use Fabric runtime classes
  or send movement packets.
- `pymcclient/java_bridge.py` only snapshots Python client state and converts
  Java path/action results back to Python.
- `BotPythonBridge`'s embedded Python movement loop did contain the same stale
  origin risk by preferring `server_position` for normal movement. It now uses
  predicted `client.position` for continuous movement and reserves resolved
  `server_position` for PlayPosition sync handling.

Validation:

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "resolved_client_server_position or server_position_sync or movement or goto"
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests/test_client_actions.py pymcclient/tests/test_mitm_client_actions.py runs/botc/tests/test_chat.py -q
"mcclientmod/mcclient/gradlew" -p "mcclientmod/mcclient" compileJava
```

Result: focused BotC tests passed (`14 passed`), combined `pymcclient` + BotC
tests passed (`169 passed`), and mcclientmod Java compilation passed.

## MITM Goto Debug Pass

Added `runs/botc/tmp/mitm_goto_debug.py`, a transparent decrypted/offline
`MinecraftMitmProxy` packet logger for movement debugging. It listens locally,
forwards to the real server, and writes NDJSON records for:

- S->C `position` / PlayPosition, respawn, transfer, entity move packets.
- C->S teleport confirm, player loaded, chat, command, and movement packets.
- decoded serverbound movement coordinates (`x/y/z/yaw/pitch/flags`) because
  the default registry intentionally does not decode serverbound packets.

Current command:

```sh
PYTHONPATH="pymcclient/src" python runs/botc/tmp/mitm_goto_debug.py \
  --listen-host 127.0.0.1 --listen-port 25567 \
  --remote-host 127.0.0.1 --remote-port 25566 \
  --output runs/botc/tmp/mitm_goto_debug.ndjson
```

Baseline pure `pymcclient` through MITM:

```sh
PYTHONPATH="pymcclient/src" python runs/botc/tmp/pymcclient_forward_probe.py \
  --host 127.0.0.1 --port 25567 --no-srv \
  --username MitmProbe2 --password "" --steps 3 --step 0.20 \
  --output runs/botc/tmp/mitm_probe_result.json
```

Result: MITM logged initial S->C `position`, C->S `teleport_confirm`,
`player_loaded`, and normal C->S `position_look` steps with increasing `z`.
This confirms the MITM setup observes movement packets correctly.

Standalone BotC through MITM:

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m botc.main \
  --host 127.0.0.1 --port 25567 --no-srv \
  --entry-flow direct --username BotCMitm --password "" \
  --once --log-level DEBUG --poll-timeout 0.05
```

Then terminal command:

```text
goto -5.5 -63 7.5
```

Finding: BotC did send C->S `position_look` movement packets. The failure is
not "no movement packets sent". After several valid horizontal steps, BotC sent
`position_look` packets with `y=-61.0` while the server repeatedly replied with
S->C `position` corrections at the same X/Z but `y=-60.0`, each with a new
teleport id. This explains the visible stuck behavior: BotC keeps attempting a
server-rejected vertical/downward step and the server keeps teleport-correcting
it back.

Next debugging target is BotC/mcclientmod path/physics height selection around
downward steps in the Skyblock void dimension, not pymcclient's basic movement
packet sending.

## Evidence-Driven Goto Movement Fix

Implemented the fix pass requested after MITM debugging, targeting the behavior
shown by packet evidence rather than the earlier general plan.

Standalone BotC changes:

- A* no-path handling now has a second nearby fallback for same-level movement.
  If the target is close, the vertical delta is small, and the cached world has
  no known body-block obstacle along the lane, BotC keeps sending direct walking
  steps even when A* cannot prove a complete stand-space path. This covers the
  Skyblock/void case where block cache ground data can be incomplete but normal
  serverbound walking is still accepted.
- Downward terrain stepping no longer snaps by sending a pure vertical one-block
  drop before moving horizontally. For one-block descents it now moves
  horizontally first and lets the normal terrain/physics handling lower Y. This
  directly addresses the MITM finding where packets with `y=-61.0` were
  repeatedly rejected and corrected back to `y=-60.0`.

mcclientmod / BotPythonBridge changes:

- The embedded Python movement loop now has the same nearby direct no-path
  fallback. Previously, if A* and local recovery both failed, `/bot goto` could
  set the target and then simply return every tick. It now sends bounded direct
  walking steps for close same-level targets with no known body-block obstacle.
- This is separate from the earlier compute-library inspection: the Java compute
  library still only suggests paths/actions and does not send movement packets.
  The issue was in the bridge movement loop's no-path behavior.

Validation:

```sh
python -m pytest runs/botc/tests/test_chat.py -q -k "descends_one_block or target_floor_unknown or nearby_clear_no_path or goto or movement"
python -m pytest runs/botc/tests/test_chat.py -q
"mcclientmod/mcclient/gradlew" -p "mcclientmod/mcclient" compileJava
```

Result: focused movement/goto tests passed (`15 passed`), full BotC chat tests
passed (`129 passed`), and mcclientmod Java compilation passed.

## Goto Movement Decision Audit Fix

Implemented the approved "Goto Movement Evidence" plan for the later failure
shape where BotC accepted `goto 2 -60 -75` but emitted no post-command movement
packets.

Changes:

- Added always-on structured movement decision audit records at
  `runs/botc/tmp/movement_decisions.ndjson`. The log records task set, server
  sync, no-packet reasons, fallback decisions, safe move blocks, packet
  requests, arrival clears, target/origin/server position, path length, and
  pathfinder availability. Repeated identical no-packet/fallback-rejected
  reasons are throttled so tight tick loops do not flood the audit file.
- Added a regression test for the observed shape:
  `(6.708, -60, -75.5)` -> `(2, -60, -75)`.
- The clean MITM repro showed the no-send branch exactly: A* selected an
  intermediate centering waypoint `(6.5, -60, -75.5)`, but `_step_towards`
  used a `0.35` stop distance for intermediate waypoints, so distance `0.208`
  was treated as "already reached" every tick. MITM saw only the login
  `position_look` and later `/logout`, while the decision log repeatedly wrote
  `reason=within_stop_distance`.
- Fixed the exact branch by introducing `ASTAR_WAYPOINT_STOP_DISTANCE = 0.08`
  for A* intermediate waypoint stepping. Final user-requested `stopDistance`
  semantics remain unchanged.

Post-fix verification:

```sh
python -m pytest runs/botc/tests/test_chat.py -q -k "goto or movement or no_path or decision"
python -m pytest runs/botc/tests/test_chat.py -q
```

Result: focused movement tests passed (`16 passed`), full BotC chat tests passed
(`130 passed`), and linter diagnostics were clean for the edited files.

Manual MITM acceptance:

- Repro command used BotC direct mode through a fresh MITM listener forwarding
  to `127.0.0.1:25566`, then sent terminal command `goto 2 -60 -75`.
- After the fix, `movement_decisions.ndjson` contains `event=packet_requested`
  after `task_set`.
- `mitm_goto_debug.ndjson` contains post-goto C->S `position_look` packets,
  starting with movement from `x=6.708...` to `x=6.508...`; the old
  `within_stop_distance` loop is gone.
- No `mcclientmod` change was made in this pass because the confirmed failure
  was in standalone BotC's Python A* waypoint stop threshold.

## Goto Default Physics Down-Step Fix

Follow-up after live/manual movement showed that `goto` could still get stuck at
the edge of a one-block descent unless physics was manually enabled.

Changes:

- `goto` now automatically uses BotC's physics stepper whenever a pathfinder is
  available. This does not flip the user's persistent `physics_enabled` setting;
  it only forces physics for active `goto` path stepping. `fly` and direct
  fallback behavior are unchanged.
- When physics stepping from solid ground toward a lower waypoint, BotC now
  treats a known lower landing surface under the next horizontal position as a
  safe edge step. It sends the horizontal edge-crossing move with
  `on_ground=False` and starts downward velocity, instead of staying grounded at
  the lip of the block.
- Added a regression test for stepping from `(0.5, 64.0, 0.95)` toward a lower
  landing at `(0.5, 63.0, 1.5)` with `physics_enabled=False`. The first `goto`
  step must cross the edge at the current Y and mark `on_ground=False`.

Validation:

```sh
python -m pytest runs/botc/tests/test_chat.py -q -k "edge or descends_one_block or goto or movement or no_path or decision"
python -m pytest runs/botc/tests/test_chat.py -q
```

Result: focused goto/physics tests passed (`19 passed`), full BotC chat tests
passed (`131 passed`), and linter diagnostics were clean for the edited files.

## mcclientmod DashCA Obstruction-Aware Positioning

Follow-up request: make DashCA / mcclientmod CPvP recognize obsidian and other
blocking blocks when choosing the best combat position.

Finding:

- DashCA's crystal/anchor damage calculation already uses
  `ServerExplosion.getSeenPercent`, so damage against entities accounts for
  world occlusion.
- The DashCA plan chooser still mostly scored action positions by candidate
  damage and path length. Its stand-position scoring did not directly reward
  the local player being behind a blast-blocking obstacle, and the older helper
  only treated obsidian/bedrock as useful shielding.

Changes:

- Added DashCA cover scoring in `CrystalPvpManager`: sample rays from the
  explosion/interact point to the candidate feet/body/eye positions and detect
  intervening collision blocks.
- Strong blast-resistant cover receives the largest protection weight:
  bedrock, obsidian, crying obsidian, respawn anchors, and ender chests. Other
  non-empty collision blocks still count as partial obstruction.
- Crystal and anchor DashCA attack plans now use this cover-aware self-damage
  estimate before selecting a route/action position. Unsafe positions are
  filtered out, and covered positions receive a score bonus.
- The existing "solid block between" helper now uses the same generic collision
  based cover check instead of only obsidian/bedrock.

Validation:

```sh
./gradlew build
```

Result: local `mcclientmod/mcclient` build passed (`BUILD SUCCESSFUL in 16s`),
and linter diagnostics were clean for `CrystalPvpManager.java`.
