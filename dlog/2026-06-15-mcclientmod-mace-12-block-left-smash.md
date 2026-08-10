# mcclientmod mace 12-block left-smash

## Context

The Z key opens the Mace PvP module. Its left-click teleport smash previously only worked when the target was already within normal melee alignment range. The requested option extends left-smash to 12 blocks by moving into mace attack range before performing the existing smash.

## Changes

- Added a `12格左砸` option to the Mace PvP settings screen.
- When `左键瞬砸` and `12格左砸` are enabled, a aimed left-click can start a 12-block extended smash.
- The sequence:
  - plans an A* path to a reachable attack position near the target,
  - sends one movement packet per tick along the path,
  - runs the existing left-smash logic at the action position,
  - returns along the reverse path with one movement packet per tick.
- Movement segments sample block collision to avoid wall clipping.
- Normal close-range left-smash behavior is unchanged.

## Validation

- `ReadLints` on `MacePvpManager.java` and `MacePvpScreen.java`
- `./gradlew compileClientJava`
