# mcclientmod K extended attack

## Context

The K key opens the Aim Assist module. Its auto-attack only attacked targets already inside normal melee reach. The requested behavior is to make K's attack stronger up to 12 blocks by briefly moving into attack range, attacking once, then returning, while avoiding wall clipping and limiting movement to one packet per tick.

## Changes

- Extended Aim Assist auto-attack target acquisition to 12 blocks.
- Added a blink attack state machine in `AimAssistManager`:
  - plan a path to a reachable attack position around the target,
  - send one movement packet per tick along that path,
  - attack once when inside reach,
  - return along the reverse path with one movement packet per tick.
- Reused `AStarPathfinder` for path planning so wall clipping is rejected.
- Added per-segment body/collision sampling before each sent movement packet.
- Kept normal close-range auto-attack behavior unchanged.

## Validation

- `ReadLints` on `AimAssistManager.java`
- `./gradlew compileClientJava`
