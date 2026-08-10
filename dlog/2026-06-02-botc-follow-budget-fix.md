# 2026-06-02 BotC Follow Movement Budget Fix

Fixed a movement-budget issue that could make long-distance `goto`/`follow`
appear stuck.

## Evidence

Protocol research showed that Minecraft servers count movement packets per tick
and can effectively throttle/rollback clients that send too many movement
packets. Runtime logs also showed many BotC movement packets with tiny
horizontal deltas such as `0.005` to `0.03`, which are too small to be visible
and can flood the server.

## Change

- Updated `MovementNavigator.step_budget()` so budget-starved calls do not reset
  `last_step_time`.
- Movement now waits until at least one movement tick has elapsed before sending
  another step, then sends the normal configured step budget.
- This should reduce tiny movement packet spam and restore visible progress on
  long-distance `goto` / `follow_entity`.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "movement_budget or rate_limits or direct_step or follow_entity or goto"
# 16 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 242 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
