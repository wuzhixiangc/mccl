# 2026-06-13 mcclientmod Calculate Query UI

## Scope

Added a `/calculate <query>` client command to `mcclientmod` for simple
read-only Minecraft client state queries with an in-game history UI.

The user selected:

- command name: `/calculate`
- query scope: broad player/world/entity/inventory/combat-debug data
- UI behavior: open a history screen immediately after each command

## Files

- `mcclientmod/mcclient/src/client/java/com/mcclient/McclientClient.java`
- `mcclientmod/mcclient/src/client/java/com/mcclient/CalculateHistory.java`
- `mcclientmod/mcclient/src/client/java/com/mcclient/CalculateQueryEngine.java`
- `mcclientmod/mcclient/src/client/java/com/mcclient/gui/CalculateHistoryScreen.java`

## Query language

The expression language is intentionally small and read-only:

- No assignment, loops, reflection, script execution, or side effects.
- Supports variables, dot properties, functions, arithmetic/comparison/logical
  operators, numbers, booleans, and quoted strings.
- Examples:
  - `/calculate pos`
  - `/calculate pos.x`
  - `/calculate health < 10`
  - `/calculate nearest_player.name`
  - `/calculate nearest_player.distance`
  - `/calculate count(players)`
  - `/calculate block(0,-1,0)`
  - `/calculate item_count("minecraft:end_crystal")`
  - `/calculate look_entity.type`
  - `/calculate look_block`

Supported high-level data:

- Player: `pos`, `pos.x/y/z`, `block_pos`, `health`, `max_health`, `food`,
  `yaw`, `pitch`, `dimension`, `biome`.
- Entities: `players`, `entities`, `crystals`, `nearest_player`,
  `nearest_entity`, `nearest_crystal`.
- Entity properties: `.id`, `.name`, `.type`, `.x/.y/.z`, `.pos`,
  `.distance`, `.health` for living entities.
- Crosshair debug: `look_entity`, `look_block`.
- Inventory: `selected_item`, `selected_count`,
  `item_count("minecraft:item_id")`.
- Functions: `count(x)`, `distance(entity)`, `distance(x,y,z)`,
  `block(dx,dy,dz)`, `item_count(id)`.

## UI

`/calculate <query>` evaluates the expression, records expression/result/time,
and opens `CalculateHistoryScreen`.

The screen shows:

- a compact help section with variables/functions/examples,
- recent query records with timestamp and success/error status,
- clear and close buttons,
- mouse-wheel scrolling when the history exceeds visible rows.

Additional commands:

- `/calculate help`
- `/calculate ui`
- `/calculate clear`

## Validation

```sh
"/Users/wuzhixiang/mccl/mcclientmod/mcclient/gradlew" \
  -p "/Users/wuzhixiang/mccl/mcclientmod/mcclient" compileClientJava --no-daemon
```

Result:

- `BUILD SUCCESSFUL`
- IDE diagnostics clean for the edited files.

Notes:

- `compileJava` alone does not compile the client source set in this split
  Loom project, so `compileClientJava` was used for validation.
- The first Gradle wrapper download required unrestricted permissions; later
  client compile completed in ~5s.
