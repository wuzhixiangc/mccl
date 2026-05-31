# 2026-05-31 Bug Repair Roadmap Execution

Implemented the first pass of the mccl repair roadmap.

## Movement Baseline

- Added `runs/botc/docs/movement-baseline.md`.
- Defined movement success around observer-visible or `server_position` progress.
- Documented `client.position` as diagnostic predicted state, not proof of server movement.

## BotC Movement

- Added `runs/botc/src/botc/movement/navigator.py`.
- Extracted movement observation, server-visible origin selection, loaded-chunk checks,
  arrival stability, and step budgeting behind `MovementNavigator`.
- Updated `BotTaskController` to use the navigator origin for path/direct/physics steps
  and single-step safety checks.
- Added tests that protect against clearing `goto` when only predicted position has
  arrived and against direct steps outrunning server sync.

## Squad Tests

- Added deterministic unit coverage for squad add/remove/disband/target/PVE options.
- Added PVE assignment coverage for max attackers, not-ready bots, near attack vs far
  follow, and throttling.

## mcclientmod `/bot`

- Ported the server-visible movement-origin rule into `BotPythonBridge`.
- Added bridge state fields for predicted and server positions.
- Stopped `BotConnection.move()` from updating `BotProfile` from local prediction;
  profile position now comes back through bridge state after server sync.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q
# 111 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 226 passed, 1 pytest cache warning outside workspace

cd mcclientmod/mcclient && ./gradlew compileJava
# BUILD SUCCESSFUL
```

## Remaining Risk

- Real observer integration was documented but not converted into a committed automated
  harness in this pass.
- `BotPythonBridge.java` still contains a large duplicated movement implementation.
  This change only ports the server-visible origin rule; deeper `/bot` stability work
  should remain separate.
- Far `goto` and real squad PVE still need observer-backed validation after short
  movement scenarios are stable.
