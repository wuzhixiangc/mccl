# 2026-06-02 BotC Restore Predicted Movement Origin

Restored BotC movement origin selection after runtime logs showed the previous
server-divergence change made movement effectively stall.

## Evidence

The debug log showed many `origin selected server due to divergence` events and
many movement packets with tiny horizontal deltas. This matched the user's report
that bots were no longer visibly moving.

## Change

- Reverted `MovementNavigator.origin()` to use the commanded/predicted position
  for continuous movement.
- Kept server-visible arrival protection so `follow_entity` does not consider
  itself arrived when server position is still far from the target.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "movement_origin or follow_entity_does_not_arrive or direct_step or squad"
# 13 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 236 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
