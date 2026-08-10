# 2026-06-13 mcclientmod Calculate Query Expansion

Expanded the `/calculate` read-only expression language after the initial UI
implementation.

## Regex Functions

Added Java `Pattern`-backed helpers with guarded syntax errors:

- `regex_match(text, pattern)` - full match.
- `regex_find(text, pattern)` - contains match.
- `regex_group(text, pattern, index)` - first match group or `null`.
- `regex_replace(text, pattern, replacement)` - replace all.
- `regex_split(text, pattern)` - split into a displayable list.

Example:

```text
/calculate regex_find(nearest_player.name, "bot|test")
/calculate regex_group("hp=18", "hp=(\\d+)", 1)
```

## New Query Surface

Player:

- `absorption`, `total_health`, `armor`, `xp_level`, `xp_progress`, `air`,
  `fire_ticks`, `fall_distance`, `speed`, `attack_cooldown`.
- `on_ground`, `sprinting`, `sneaking`, `swimming`, `fall_flying`,
  `in_water`, `in_lava`, `on_fire`, `creative`, `spectator`, `has_vehicle`.

World / block:

- `day_time`, `game_time`, `rain_level`, `thunder_level`, `moon_brightness`,
  `difficulty`, `sky_darken`.
- `biome(dx,dy,dz)`, `light(dx,dy,dz)`, `sky_light(dx,dy,dz)`,
  `block_light(dx,dy,dz)`, and `block_id(dx,dy,dz)` alias.

Inventory / equipment:

- `offhand_item`, `offhand_count`, `helmet`, `chestplate`, `leggings`,
  `boots`, `armor_items`, `hotbar_items`, `inventory_free_slots`,
  `inventory_used_slots`.

Entities:

- `living_entities`, `hostiles`, `items`, `projectiles`, `nearest_living`,
  `nearest_item`.
- Entity properties now include `.uuid`, `.alive`, `.removed`, `.width`,
  `.height`, `.eye_y`, `.yaw`, `.pitch`, `.vehicle`, `.sprinting`,
  `.max_health`, `.absorption`, `.armor`, `.hurt_time`, and item-entity
  `.item` / `.count`.

Utilities:

- String: `contains`, `starts_with`, `ends_with`, `lower`, `upper`, `len`.
- Math: `floor`, `ceil`, `round`, `abs`, `min`, `max`, `clamp`.
- Lists: `first`, `last`, `nth`.
- Entity count: `entity_count(radius)`.

Lists now display a short preview (`[a, b, +N more]`) instead of only
`list[N]`, which makes `regex_split`, `players`, and entity lists more useful
in the history UI.

## Files

- `mcclientmod/mcclient/src/client/java/com/mcclient/CalculateQueryEngine.java`

The UI screen reads `CalculateQueryEngine.helpText()`, so updating the help text
automatically updates `/calculate help` and the history screen's help panel.

## Validation

```sh
"/Users/wuzhixiang/mccl/mcclientmod/mcclient/gradlew" \
  -p "/Users/wuzhixiang/mccl/mcclientmod/mcclient" compileClientJava --no-daemon
```

Result:

- `BUILD SUCCESSFUL in 4s`
- IDE diagnostics clean for touched files.

Notes:

- `moon_brightness` uses a simple day-time phase calculation instead of a
  missing `ClientLevel#getMoonBrightness()` mapping.
- `sky_darken` uses the no-argument mapped method available in this project.
