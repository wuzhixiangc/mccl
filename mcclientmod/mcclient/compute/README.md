# mcclient-compute

Plain Java compute library for BotC and `pymcclient` JPype calls.

This module intentionally avoids Fabric runtime classes such as `Minecraft`,
`LocalPlayer`, and `Level`. Callers pass plain DTO snapshots and execute the
returned actions themselves.

## Build

```bash
cd mcclientmod/mcclient
./gradlew :compute:jar
```

The jar is written to:

```text
compute/build/libs/mcclient-compute-<version>.jar
```

## API

Package: `com.mcclient.compute`

- `PathfinderService.findPath(WorldSnapshot, EntitySnapshot[], PlayerSnapshot, Vec3d, Vec3d, PathOptions)`
- `CombatPlanner.nextCpvpAction(WorldSnapshot, EntitySnapshot[], PlayerSnapshot, CombatOptions)`
- DTOs: `Vec3d`, `BlockPos3`, `EntitySnapshot`, `PlayerSnapshot`, `WorldSnapshot`, `PathOptions`, `CombatOptions`, `PlannedAction`

The first implementation uses block-name passability semantics matching
`pymcclient.world_helpers`. It is a stable JPype surface and can later be
improved with richer collision metadata.
