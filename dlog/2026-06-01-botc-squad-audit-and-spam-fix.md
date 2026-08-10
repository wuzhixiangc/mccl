# 2026-06-01 BotC Squad Audit and Spam Fix

Reduced root chat spam from squad PVE and added file-backed squad diagnostics.

## Problem

During squad PVE testing, the root bot could be kicked for spamming. Squad PVE
assigns child bot actions repeatedly, and each successful child action used to
produce a root chat status reply. There was also no persistent file log showing
why a member did or did not chase a target.

## Change

- Suppressed routine child bot status chat for commands with `prefix="squad"`.
  Squad commands still execute; they just do not send root chat replies for each
  internal `follow_entity` / `attack_entity` assignment.
- Added `runs/botc/tmp/squad_audit.ndjson`.
- Squad audit events include:
  - `pve_tick`
  - `pve_skip`
  - `member_assigned`
  - `member_throttled`

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "squad"
# 6 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 233 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
