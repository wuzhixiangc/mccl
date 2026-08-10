# pymcclient normal movement API

## Motivation

`MinecraftClient.move_to()` and `move_and_look()` are intentionally thin
absolute-position packet helpers. BotC had accumulated the higher-level logic
needed to turn those packets into normal movement: A*, bounding-box collision
probes, gravity, jumping, step-down handling, swimming, tick speed budgets, and
server correction pauses. Other pymcclient users could not reuse that behavior.

## Implementation

- Added `pymcclient.movement` with `MovementController`, `MovementOptions`,
  `MovementStatus`, `MovementPhysicsState`, `MovementNavigator`, and
  `AStarPathfinder`.
- `MovementController` is explicitly ticked and starts no background thread.
  It supports `goto`, `walk_toward`, manual jump requests, stop, arrival waits,
  server-position observations, and a decision callback.
- The packet motor rejects oversized individual steps and continues to call the
  existing absolute packet APIs internally. Existing movement method signatures
  and semantics were not changed.
- Added `MinecraftClient.create_movement_controller()`, `look_at()`, and
  `set_sprinting()`. World-aware `is_passable` and `is_solid_floor` are now
  public exports.
- BotC imports the shared pathfinder/navigation/state types through a
  compatibility `botc.movement` layer and delegates its final safe movement
  packet step to `MovementController.send_step`. BotC task selection, movement
  audit events, combat, and structure policy remain BotC-owned.
- The old `BOTC_ENABLE_JAVA_PATHFINDING` environment variable remains accepted;
  library users may use `PYMCCLIENT_ENABLE_JAVA_PATHFINDING`.
- MITM was intentionally left unchanged for the first version.

## Verification

New pymcclient tests cover paced flat walking, A* obstacle routing, one-block
jumps, one-block descents, water buoyancy, explicit stop/wait behavior, server
correction pauses, speed validation, public exports, look-at rotation, and
sprint packets. Existing raw movement packet tests remain the compatibility
oracle, and the BotC suite verifies that its command/task behavior still uses
the shared primitives without changing command semantics.
