# 2026-07-08 BotC PVE and Movement Stability

Investigated intermittent `!pve` failures and movement stalls against the local
server on port 25566. The failures were not one bug: death handling, chunk
streaming, unreachable goals, ledge collision, and water movement could each
leave the bot running with stale or invalid state.

## Scope

- Added BotC death handling for root and child sessions:
  - stop ticking tasks while health is zero;
  - clear path/physics state after death;
  - request respawn automatically.
- Added the Minecraft 1.20.2+ `chunk_batch_received` acknowledgement to
  `pymcclient`, preventing chunk/entity streaming from stopping after respawn or
  server switches.
- Hardened movement around ledges and down-steps:
  - collision probes now use the real player half-width and sample corners;
  - ground support checks sample the full player footprint instead of only the
    center column;
  - blocked diagonal moves can slide along one clear axis instead of replaying
    the same rejected move forever.
- Improved water movement with buoyancy and staged bank climb-out behavior.
- Resolved unreachable target heights to the walkable surface in the requested
  column, so commands such as `!goto -826 -64 -718` terminate instead of
  wandering downhill indefinitely.
- Changed arrival checks to use the resolved standable block center when the
  resolved location remains in the requested column.
- Added movement/server-correction audit data, including recent sent positions,
  to distinguish predicted movement from server-visible movement.

## Root Causes

1. A dead bot continued ticking tasks and sending movement against invalid
   state.
2. `pymcclient` did not acknowledge chunk batches, so the server stopped
   streaming chunks and entities after a respawn reset.
3. Center-only collision and ground probes could classify a ledge move as
   unsupported even while part of the player bounding box overlapped the upper
   block.
4. A blocked diagonal segment sent no packet, leaving the origin unchanged and
   causing the identical move to be retried forever.
5. Literal, unreachable Y coordinates remained the planning goal even when the
   target column had a valid surface far above them.
6. Water buoyancy could stop before the bot cleared a bank, producing repeated
   sink-and-rise loops.

## Validation

```sh
cd runs/botc
PYTHONPATH=src:../../pymcclient/src python -m pytest tests/ -q
```

Result:

- Full BotC suite passed: `192 passed`.
- The original deep-Y goto completed against the local test server after being
  resolved to the target column surface.
- Three live movement legs covering descent, water, and uneven terrain all
  reached their targets.
- An independent observer confirmed server-visible movement during the final
  run.

## Notes

- Runtime movement instrumentation was intentionally retained until the live
  fixes were verified.
- The local BotC and observer processes used for this investigation were later
  stopped because they consumed noticeable resources.
