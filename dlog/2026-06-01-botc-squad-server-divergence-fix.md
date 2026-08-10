# 2026-06-01 BotC Squad Server Divergence Fix

Adjusted movement arrival/origin handling based on squad PVE runtime logs.

## Evidence

Debug logs showed child bots could have a predicted `bot_position` close to the
target while `server_position` was still several blocks away. Example pattern:

- `distance=1.566`, `stop_distance=1.6`
- `bot_position` near target
- `server_position` far behind
- `_path_step_towards` considered the follow task arrived

This could make a bot stop moving or spin near a target while the server-visible
position was not actually close enough.

## Change

- `MovementNavigator.origin()` now switches to `server_position` when predicted
  and server positions diverge by more than 1.25 blocks.
- `MovementNavigator.arrival_is_stable(..., clear_on_arrival=False)` now rejects
  arrival if `server_position` is farther than `stop_distance + 0.5` from the
  target.
- Kept squad debug instrumentation active for post-fix verification.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "squad or movement_observation or movement_origin or follow_entity_does_not_arrive or direct_step"
# 14 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 236 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
