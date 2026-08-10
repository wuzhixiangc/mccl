# 2026-06-02 BotC Movement Rollback

Rolled back the movement-breaking debug/origin changes after the user reported
that current changes made movement fail.

## Evidence

Runtime logs showed the previous `MovementNavigator.origin()` server-divergence
behavior selected server origin repeatedly and produced very small movement
deltas. This matched the report that bots were no longer visibly moving.

## Change

- Removed the temporary debug-session instrumentation from `minecraft.py` and
  `movement/navigator.py`.
- Kept movement origin on predicted/commanded position for continuous movement.
- Kept server-visible arrival protection for follow tasks.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "movement_origin or follow_entity_does_not_arrive or direct_step or squad"
# 13 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 236 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
