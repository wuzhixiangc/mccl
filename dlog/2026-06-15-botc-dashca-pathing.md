# BotC DashCA pathing fix

## Context

`!dashca target:nearest ignore:testbot range:96 maxself:40` can now acquire a target and attack, but movement sometimes stalls while descending steps. The old BotC DashCA movement reused `_path_step_towards`, so it inherited normal `goto` behavior: A* waypoint popping by horizontal proximity, arrival stability checks, and physics/gravity stepping.

That differs from `mcclientmod` DashCA, which follows its own dash path and sends absolute position packets along path points. Lower waypoints are not considered reached just because the horizontal position is close.

## Changes

- Added `_dashca_path_step_towards` in `runs/botc/src/botc/minecraft.py`.
- Routed DashCA `move_to` actions through the new DashCA-specific path follower instead of `_path_step_towards`.
- Added mcclientmod-style route sampling with body-clear checks at 0.5 block intervals.
- Changed DashCA waypoint reach checks to strict 3D distance (`0.05`) so lower stair waypoints are not skipped from horizontal proximity.
- Sent DashCA absolute move packets with larger mcclientmod-style packet bounds and `on_ground` based on whether the Y coordinate changed.
- Kept normal `goto` physics behavior unchanged.

## Validation

- `python -m pytest runs/botc/tests/test_chat.py -k "dashca or path_step or direct_step_descends or goto_uses_physics"`
- `python -m pytest runs/botc/tests`
- `ReadLints` on edited BotC files
