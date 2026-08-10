# 2026-06-01 BotC Squad Targeting Fix

Adjusted squad PVE targeting based on runtime debug evidence.

## Evidence

Debug logs showed two concrete failure modes:

- Root assigned `attack_entity` for a target id that a child bot did not have in
  its local entity tracker (`target_found=false`).
- Some `follow_entity` tasks considered movement arrived at roughly 2.6 blocks
  with `stop_distance=2.7`, while squad was already switching to attack near
  that range. This could leave the bot close enough by the algorithm but not
  reliably close enough to hit.

## Change

- Squad now only sends `attack_entity` when the child bot can see the target in
  its own entity tracker and is within `SQUAD_ATTACK_DISTANCE = 2.2`.
- If the child can see the target but is farther away, squad sends
  `follow_entity <id> 1.6`.
- If the child cannot see the root-selected entity id, squad falls back to
  `goto <target x> <target y> <target z> 1.6` using the root-observed position.
- Debug instrumentation remains active for post-fix verification.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "squad"
# 7 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 234 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
