# 2026-05-31 BotC Direct Step Movement

BotC direct movement now handles simple vertical terrain changes with physics
disabled.

## Changes

- Removed the temporary debug instrumentation from the previous goto sync
  investigation after the user confirmed the stale server-position bug was fixed.
- Updated default `_direct_step_to` movement to use terrain-aware vertical
  movement:
  - one-block upward waypoints now snap to the adjacent stand-space center
    instead of doing a partial Y-only jump into the block side
  - one-block downward waypoints also snap to the adjacent lower stand-space
    center
- Added tests for direct movement stepping up and descending one block without
  enabling physics mode.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "direct_step or goto or path_step or physics_step or movement_observation"
# 15 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 228 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed Python files reported no errors.

## Remaining Risk

This is a small-step terrain improvement for direct/default movement. Real
server validation is still needed for longer stair sequences, slabs, water,
ladders, and larger drops.

## Follow-up Adjustment

After testing, partial `+0.42` jumps could clip into the wall side and trigger
server rubber-banding. The implementation was adjusted to snap only to adjacent
A*-valid stand spaces and temporarily allow the larger one-block absolute move.

## Second Follow-up Adjustment

The one-shot snap was still rejected by the server in live testing. The terrain
step now runs in two packets:

1. Vertical move in-place to the target stand-space Y.
2. Horizontal move at that Y to the adjacent stand-space center.

The pending terrain step is stored in `MovementPhysicsState` and cleared by
navigation resets or after the horizontal phase.
