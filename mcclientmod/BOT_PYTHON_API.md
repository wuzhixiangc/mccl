# Bot Python API

This document describes the local Python function API exposed by `/bot function`.

## Script Location

Put scripts in the Minecraft run directory:

```text
config/mcclient/functions/
```

For the normal macOS Minecraft client, this is usually:

```text
~/Library/Application Support/minecraft/config/mcclient/functions/
```

For a Gradle development run, it may be:

```text
mcclient/run/config/mcclient/functions/
```

You can also use an absolute `.py` path. Relative paths are resolved only inside
`config/mcclient/functions/`.

## Command Usage

Run the default `main(api, *args)` function:

```text
/bot function <botName> hello.py
```

Run a named function:

```text
/bot function <botName> hello.py:run
```

Pass arguments:

```text
/bot function <botName> hello.py arg1 "arg two"
```

Arguments are parsed like shell words and passed as strings to the Python
function.

Stop a running function:

```text
/bot function_stop <botName>
/bot function_force_stop <botName>
```

`function_stop` is cooperative: the script should check `api.is_running()` and
return. `function_force_stop` also clears movement and attempts to interrupt the
Python thread.

## Script Shape

```python
def main(api, *args):
    api.log(f"args={args}")
    api.chat("hello from bot")

def finish(api):
    api.stop()
    api.log("cleanup done")
```

Only one function can run per bot at a time. Long-running scripts should call
`api.is_running()` and use `api.sleep()` instead of tight loops.
If the script defines `finish(api)`, it is called once when the function
finishes, is stopped, or is force-stopped.

## Bot CPVP And PVE Commands

Run crystal/respawn-anchor PvP on one bot:

```text
/bot cpvp <botName> [dont_attack_player_list...]
/bot cpvp_stop <botName>
```

The ignore list is space separated:

```text
/bot cpvp bot1 Alice Bob Steve
```

`/bot cpvp` targets cached players only, then uses an approximate protocol-side
version of `CrystalPvpManager`'s decision flow: break useful nearby crystals,
score crystal bases by target damage minus self-damage, place obsidian when no
base is available, and try a respawn-anchor sequence (shield, anchor, glowstone,
detonate) when it can score a useful placement.

The previous chase-and-attack behavior is now `/bot pve`:

```text
/bot pve <botName> [ignore_target_list...]
/bot pve_stop <botName>
```

`/bot pve` keeps the older behavior: chase the nearest non-ignored cached entity,
melee when close, break nearby crystals, place crystals on cached obsidian/bedrock
bases, and place obsidian near the target when no base is available.

Inventory expectations:

- Put end crystals in hotbar slot 0 or offhand.
- Put obsidian in hotbar slot 1.
- Put respawn anchors in hotbar slot 2.
- Put glowstone in hotbar slot 3.
- If item names are available from the cached inventory, the bot will try to
  select matching crystal/obsidian/anchor/glowstone items automatically.
  Otherwise it falls back to those slots and logs a warning.

Limitations compared to the local `L` key CPVP:

- It uses protocol/cache data from the bot, not the local client's full
  `CrystalPvpManager` damage simulation.
- Player name filtering depends on `player_info` packets being decoded; if a
  player name is not known yet, the bot logs that ignore filtering is partial.
- Entity type IDs are inferred best-effort, so crystal identification can depend
  on the server/protocol data available to `pymcclient`.

## Bot Speed Command

Set the movement speed used by `/bot goto`, `/bot follow`, and `/bot fly`:

```text
/bot set_speed <botName> <speed>
/bot physics <botName> on|off
```

The same value is applied to walking/path movement and flying. Python scripts can
set walk/fly separately with `api.set_speed(walk=0.20, fly=0.32)`. Values are
clamped to conservative per-tick movement limits.

The physics engine is enabled by default and keeps idle bots grounded between
movement commands. Use `/bot physics <botName> off` only when you explicitly want
to pause idle physics updates.

## OOP Style API

The flat API remains supported. New scripts can also use namespaced objects:

```python
api.pos
api.rot
api.movement.status()
api.movement.set_speed(speed=None, walk=None, fly=None)
api.movement.speed()
api.movement.goto(x, y, z, stop=0.45)
api.movement.follow(x, y, z, stop=3.0)
api.movement.fly_to(x, y, z)
api.movement.set_physics(enabled=True)
api.movement.stop()

api.inventory.snapshot()
api.inventory.selected()
api.inventory.hotbar[0]
api.inventory.hotbar.select(0)
api.inventory.offhand()
api.inventory.request()

api.window.click(slot, button=0, mode=0)
api.window.quick_move(slot)
api.window.move(source_slot, target_slot)
api.window.swap(slot, hotbar_slot)
api.window.drop(slot, entire_stack=False)
api.window.close()

api.world.block(x, y, z)
api.world.block_name(x, y, z)
api.world.find_blocks(block, radius=8)
api.world.nearby(radius=4)
api.world.query(name=None, center=None, radius=8, limit=256, predicate=None, sort=True, passable=None, solid=None, min_radius=0.0)
api.world.around(center=None, radius=4, limit=256)
api.world.nearest(name=None, center=None, radius=8, passable=None, solid=None)
api.world.find(name, radius=8, limit=256, center=None)
api.world.passable(center=None, radius=4, limit=256)
api.world.solid(center=None, radius=4, limit=256)
api.world.is_passable(x, y, z)
api.world.is_solid(x, y, z)
api.world.chunk_loaded(chunk_x, chunk_z)

api.entities.all()
api.entities.by_id(entity_id)
api.entities.nearest(max_range=64.0, name=None, entity_type=None, predicate=None)
api.entities.query(center=None, radius=64.0, limit=None, predicate=None, sort=True, name=None, entity_type=None, uuid=None, min_radius=0.0)
api.entities.around(center=None, radius=64.0, limit=None)
api.entities.first(...)
api.entities.named(name, radius=64.0, limit=None, center=None)
api.entities.by_type(entity_type, radius=64.0, limit=None, center=None)
api.entities.players(radius=64.0, limit=None, center=None)
api.entities.attack(entity_or_id)
api.entities.interact(entity_or_id)

api.item.use()
api.item.use_once()
api.item.throw()
api.item.start_use()
api.item.hold(seconds=1.0)
api.item.charge(ticks=20)
api.item.release()

api.chat("message")
api.chat.say("message")
api.chat.command("spawn")
```

OOP helpers return lightweight objects where useful:

```python
pos = api.pos                 # Position(x, y, z)
target = api.entities.nearest()
block = api.world.block(api.pos.offset(0, -1, 0))
item = api.inventory.selected()

if target:
    target.look_at()
    target.attack()

if block and not block.passable:
    block.use()
```

### Query API

Entity queries return `Entity` objects in OOP style:

```python
nearby = api.entities.query(radius=12, limit=5)
around_point = api.entities.query(center=api.pos.offset(10, 0, 0), radius=6)
filtered = api.entities.query(radius=16, predicate=lambda e: e.distance and e.distance > 3)
named = api.entities.named("Steve", radius=32)
crystals = api.entities.by_type(63, radius=16)
nearest_named = api.entities.nearest(name="Steve", max_range=64)

target = api.entities.by_id(123)
if target:
    target.attack()
```

Block queries return `Block` objects in OOP style:

```python
chests = api.world.query("chest", radius=16, limit=10)
solid_blocks = api.world.query(center=api.pos, radius=4, solid=True)
safe_air = api.world.query(radius=3, passable=True, predicate=lambda b: b.y >= api.pos.y)
nearest_chest = api.world.nearest("chest", radius=32)
nearby_air = api.world.passable(radius=3)

for block in chests:
    api.log(block)
```

The flat query methods return serializable dicts:

```python
api.query_entities(radius=12, limit=5, name="Steve", entity_type=None, min_radius=2)
api.find_entities(name="Steve", radius=32)
api.nearest_matching_entity(name="Steve", radius=64)
api.query_blocks("minecraft:chest", radius=16, limit=10, min_radius=2)
api.find_blocks_query("chest", radius=16, limit=10)
api.nearest_block("chest", radius=32)
```

## State API

```python
api.state()
api.position()
api.rotation()
api.health()
api.selected_slot()
api.selected_item()
api.hotbar_slot(slot)
api.offhand_item()
api.inventory()
api.hotbar()
api.main_inventory()
api.container()
api.current_window()
api.entities()
api.nearest_entity(max_range=64.0)
api.query_entities(center=None, radius=64.0, limit=None, sort=True, name=None, entity_type=None, uuid=None, min_radius=0.0)
api.find_entities(name=None, entity_type=None, radius=64.0, limit=None, center=None)
api.nearest_matching_entity(name=None, entity_type=None, radius=64.0, center=None)
api.aim(max_range=5.0)
api.movement()
api.speed()
api.block(x, y, z)
api.block_name(x, y, z)
api.find_blocks(block, radius=8)
api.nearby_blocks(radius=4)
api.query_blocks(name=None, center=None, radius=8, limit=256, sort=True, passable=None, solid=None, min_radius=0.0)
api.find_blocks_query(name=None, radius=8, limit=256, center=None, passable=None, solid=None)
api.nearest_block(name=None, radius=8, center=None, passable=None, solid=None)
api.is_chunk_loaded(chunk_x, chunk_z)
```

`api.inventory()` returns a dict with `hotbar`, `inventory`, and `container`
lists, plus current window metadata.

`api.aim()` returns the nearest cached target in the bot's view direction:

```python
{"type": "block", "x": 1, "y": 64, "z": 1, "name": "minecraft:stone", "distance": 3.2}
{"type": "entity", "entity_id": 123, "position": (1.0, 64.0, 1.0), "distance": 2.4}
```

It returns `None` if no cached block/entity is found in range.

## Action API

```python
api.chat(message)
api.command(command)
api.look_at(x, y, z)
api.move_to(x, y, z, on_ground=True)
api.follow_to(x, y, z, stop=3.0)
api.goto(x, y, z, stop=0.45)
api.stop()
api.clear_task()
api.set_speed(speed=None, walk=None, fly=None)
api.set_physics(enabled=True)

api.allow_fly(enabled=True)
api.fly_to(x, y, z)
api.debug(enabled=True)
api.show_logs(enabled=True)
api.collect(radius=8.0)
api.anti_afk(enabled=True)
api.transfer()

api.slot(slot)
api.use()
api.use_once()
api.throw_item()
api.start_use()
api.use_for(seconds=1.0, release=True)
api.hold_use(seconds=1.0)
api.charge_item(ticks=20)
api.use_block(x, y, z, face=1)
api.use_held_item_on_block(x, y, z, face=1)
api.attack_nearest(range=5.0)
api.attack_entity(entity_id)
api.interact_entity(entity_id)

api.dig_start(x, y, z, face=1)
api.dig_stop(x, y, z, face=1)
api.dig_abort(x, y, z, face=1)

api.drop()
api.drop_one()
api.release_use()
api.offhand()
api.respawn()
api.swing()

api.click_container(slot, button=0, mode=0)
api.get_item_from_container(slot)
api.quick_move(slot)
api.move_slot(source_slot, target_slot)
api.swap_with_hotbar(slot, hotbar_slot)
api.drop_window_slot(slot, entire_stack=False)
api.close_container()
api.request_inventory()
```

## Utility API

```python
api.sleep(seconds)
api.log(message)
api.is_running()
```

## Examples

### Say Hello

```python
def main(api, *args):
    api.log(api.state())
    api.chat("hello")
```

### Fly Briefly

```python
def main(api, x="0", y="80", z="0"):
    api.allow_fly(True)
    api.fly_to(float(x), float(y), float(z))
    api.sleep(2.0)
    api.stop()
```

### Print Inventory Snapshot

```python
def main(api, *args):
    inv = api.inventory()
    api.log(f"window={inv['window_id']} hotbar={inv['hotbar']}")
```

### Attack Nearest Entity

```python
def main(api, range="5"):
    target = api.nearest_entity(float(range))
    api.log(f"target={target}")
    if target:
        api.attack_entity(target["entity_id"])
```

### Use Aimed Target

```python
def main(api, *args):
    target = api.aim(6.0)
    api.log(f"aim={target}")
    if target and target["type"] == "entity":
        api.attack_entity(target["entity_id"])
    elif target and target["type"] == "block":
        api.use_block(target["x"], target["y"], target["z"])
```

### OOP Movement And Inventory

```python
def main(api, *args):
    api.chat.say(f"starting at {api.pos}")
    selected = api.inventory.selected()
    api.log(f"selected={selected}")

    target = api.entities.nearest(8)
    if target:
        target.look_at()
        api.item.use_once()

    ground = api.world.block(api.pos.offset(0, -1, 0))
    api.log(f"standing on {ground}")
    api.movement.goto(api.pos.offset(2, 0, 0))
```

### Query Blocks And Entities

```python
def main(api, *args):
    for chest in api.world.query("chest", radius=20, limit=3):
        api.log(f"chest={chest} distance={chest.distance}")

    entities = api.entities.query(
        radius=10,
        predicate=lambda entity: entity.distance is not None and entity.distance > 1.5,
    )
    if entities:
        entities[0].look_at()
        entities[0].attack()
```

## Related Commands

```text
/bot api
/bot info <botName>
/bot inventory <botName>
/bot window <botName>
/bot cpvp <botName> [dont_attack_player_list...]
/bot cpvp_stop <botName>
```
