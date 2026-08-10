# BotC follow/PVE stuck recovery and logs

## Context

`follow` sometimes stalled and `pve` could appear stuck while approaching mobs. The shared pathing layer treated lower A* waypoints as reached when horizontal overlap was close, even if the bot was still one block above the waypoint. That can skip the step-down waypoint and leave follow/PVE movement in a bad state.

PVE also had very little logging for no-target, target selection, approach, and attack decisions.

## Changes

- `follow`, `follow_entity`, and `pve` now use physics-backed path stepping like `goto`.
- Lower A* waypoints are no longer popped from horizontal overlap alone; vertical proximity is required.
- Follow commands initialize movement timing and emit `task_set` movement audit records.
- Added movement audit/debug events:
  - `follow_target_resolved`
  - `path_tick`
  - `path_waypoint_selected`
  - `pve_target_selected`
  - `pve_approach_requested`
  - `pve_attack_sent`
  - `pve_no_target`
  - `pve_attack_cooldown`
- PVE debug logs now include entity id/name/type, target position, distance, vertical delta, attack thresholds, and aim angles.
- `_attack_entity` now returns whether an attack packet was actually sent, so logs can distinguish cooldown from attack.

Use `!debug on` or `!show_logs on` for console movement logs. For NDJSON movement audit logs, enable the existing movement audit env flags.

## Validation

- `python -m pytest runs/botc/tests/test_chat.py -k "follow or pve or path_step or lower_astar or physics_recovery"`
- `python -m pytest runs/botc/tests`
