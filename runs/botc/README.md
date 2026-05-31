# BotC

BotC is a standalone Python Minecraft bot for `lblt.xyz`. It uses the local `pymcclient` package directly and does not depend on `mcclientmod`.

## Behavior

On startup the bot:

1. Connects to `lblt.xyz` as `bot751225`.
2. Sends `/login 751225`.
3. Selects hotbar slot `3`, the fourth hotbar item.
4. Uses the selected item.
5. Waits for the server chest-style menu.
6. Clicks slot `13`, the middle slot of a 3-row chest menu.
7. Listens for chat commands after the server switch.

After login, BotC prints Chinese usage hints for in-game `!chat` / `!tell` and terminal `chat` / `tell`.

Supported commands:

- `!chat <message>` asks DeepSeek and replies publicly.
- `!tell <message>` asks DeepSeek and replies with `/tell <sender> <reply>` when the sender can be parsed from chat.
- `!appendhistory <history>` appends a context note for future replies.
- `!clearhistory` clears normal conversation/history context.
- `!system <prompt>` appends extra system prompt instructions.

Commands can be sent in public chat or privately with `/tell <botname> !command ...`. Private tell formats such as `Alex whispers to you: !goto 1 64 2` and `Alex -> bot751225: !respawn` are parsed so operators can control the root bot without exposing the command in public chat.

History and system commands require local operator permission. In the terminal running BotC, type:

```text
op <playername>
```

You can also use `deop <playername>` and `ops` in the terminal.

Terminal/root commands:

- `chat <message>` sends public chat from the root bot.
- `tell <target> <message>` sends `/tell <target> <message>` from the root bot.
- `logout` or `shutdown` stops the root bot and all child bots cleanly.
- `logout_child_bot <name>` stops and removes a named child bot.
- Any root mcclient-style command can be typed without `!`, such as `respawn`, `slot 3`, `attack`, `inventory`, `command <server command>`, `create_bot <name> <owner>`, or `ctrl_bot <botname> <operation> args...`.

When BotC exits through `Ctrl+C`, `logout`, or `shutdown`, it tries to send `/logout` before closing each Minecraft connection.

Operator-only mcclient-style commands:

- Help: `!help`
- Multi-bot: `!create_bot <name> <owner>` creates an isolated child BotC account with its own register/login/menu flow and no AI chat; `!create_rbot <name>` creates an operator-only child bot with no normal owner. `!ctrl_bot <botname> <operation> args...` controls any child bot, including operator-only bots.
- Owner control: after an op creates `!create_bot bota player`, `player` can use `&start_use`, `&slot 3`, `&respawn`, `&logout`, and other mcclient-style operation names to control their latest created bot. `&switch <botname>` selects a different bot owned by that player. Operator-only `!create_rbot` bots cannot be selected with `&switch`; use `!ctrl_bot`. `&logout` stops that owner's active child bot. Owner `&` control intentionally excludes `function`, `function_stop`, and `function_force_stop`.
- Owner automation: `&auto save <name> <step>; <step>; ...`, `&auto run <name> [times]`, `&auto stop`, `&auto list`, `&auto show <name>`, `&auto delete <name>`. Ops can use the same automation controls with `!ctrl_bot <botname> auto <subcommand> ...`.
- Squads: `!squad create <name> <bot1> <bot2> ...`, `!squad pve <name> [guard:<player>|radius:<n>|target:<entityId|nearest>]`, `!squad status <name>`, `!squad role <name> <bot> <leader|fighter|guard|support>`, `!squad stop <name>`, `!squad disband <name>`. Squad PVE assigns child bots to registry-validated attackable mobs and skips invalid entities such as items, experience orbs, projectiles, displays, and vehicles.
- Entity: `!attack [range]`, `!attackid <entityId>`, `!attack_entity <entityId>`, `!interact <entityId>`, `!lookat <x> <y> <z>|aim`
- Item/use: `!use`, `!use_once`, `!throw_item`, `!start_use`, `!use_for [seconds]`, `!hold_use [seconds]`, `!charge_item [ticks]`, `!releaseuse`, `!offhand`, `!swing`
- Block/container: `!useblock <x> <y> <z>|aim [face]`, `!specialblock <x> <y> <z>|aim [face]`, `!dig <start|stop|abort> <x> <y> <z>|aim [face]`, `!clickcontainer <slot> [button] [mode]`, `!getitem_from_container <slot>`, `!quick_move <slot>`, `!move_slot <source> <target>`, `!swap_with_hotbar <slot> <hotbarSlot>`, `!move_to_hotbar <sourceSlot> <hotbarSlot>`, `!item_to_hotbar <itemId> <hotbarSlot>`, `!drop_window_slot <slot> [all]`, `!closecontainer`
- Inventory/equipment: `!inventory_items` or `!items` lists all known non-empty inventory slots; `!equip_armor <sourceSlot> [helmet|chestplate|leggings|boots]` shift-clicks or moves an armor item into the chosen armor slot.
- Common control: `!respawn`, `!slot <0-8>`, `!drop`, `!dropone`, `!request_inventory`, `!inventory`, `!window`, `!info`, `!status`
- Chat/server commands: `!command <server command>`, `!botchat <message>`, `!say <message>`
- Task movement/settings: `!goto <x> <y> <z>|aim [stopDistance]`, `!follow <player> [distance]`, `!follow_entity <entityId> [distance]`, `!unfollow`, `!stop`, `!fly <x> <y> <z>|aim`, `!allowfly on|off`, `!physics on|off`, `!set_speed <value>`, `!debug on|off`, `!show_logs on|off`
- Utility/combat tasks: `!antiafk on|off`, `!collect [radius]`, `!cpvp`, `!cpvp_stop`, `!pve`, `!pve_stop`

The same non-function operation surface is available through owner `&` for child bots, and through `!ctrl_bot <botname> <operation> args...` for ops. Task commands use BotC's in-process task controller with movement logic translated from mcclientmod's `BotPythonBridge`: time-limited A* pathing over the loaded `pymcclient` world cache for `goto`/`follow`, 0.6-wide collision probes, jump/fall physics, waypoint progress checks, stuck path resets, fly movement, follow-entity missing timeouts, and server-position correction pauses. If nearby chunks are not loaded, movement falls back to direct stepping. If chunks are loaded but A* cannot find a safe path, BotC waits/replans instead of walking straight through obstacles. Collision is still name-based through `pymcclient` block helpers rather than Fabric voxel shapes. `function`, `function_stop`, and `function_force_stop` are disabled everywhere for injection safety.

Coordinate commands accept `aim` as a BotC-side approximation of mcclientmod aim. It raycasts from the bot's own current position and rotation into the cached world, so it uses the bot's view direction rather than the human operator's local crosshair. If no cached solid block is hit, BotC returns a clear error.

Optional Java compute bridge: build `mcclientmod/mcclient/compute` and set `MCCLIENT_COMPUTE_JAR=/path/to/mcclient-compute-*.jar` with `jpype1` installed. When available, BotC asks the Java bridge for pathfinding and CPVP/PVE planning, then still executes packets through `pymcclient`. If the JVM, jar, or bridge call fails, BotC logs the reason and falls back to Python movement/combat logic.

Child bot command results are always reported by the root bot. Child bots do not send `/tell` or public chat as part of owner control.

Automation examples:

```text
&auto save eat slot 1; start_use; wait 1.5; release_use
&auto run eat 3
&auto stop
!ctrl_bot bota auto run eat
!create_bot botb 玩家名
!create_rbot publicbot
!ctrl_bot publicbot slot 3
!squad create guards bota botb
!squad pve guards guard:玩家名 radius:32
!squad status guards
```

Automation programs are a small safe DSL, not code. They can only run whitelisted child bot actions plus bounded `wait <seconds>` steps. They cannot access Python, shell commands, files, network APIs, raw server commands, `botchat`, or `say`.

## Run

From this directory:

```sh
PYTHONPATH=../../pymcclient/src:src python -m botc
```

The DeepSeek API key is read from `~/key-1.api-key` by default.

Useful options:

```sh
PYTHONPATH=../../pymcclient/src:src python -m botc --debug
PYTHONPATH=../../pymcclient/src:src python -m botc --log-level DEBUG
PYTHONPATH=../../pymcclient/src:src python -m botc --no-srv --log-level DEBUG
PYTHONPATH=../../pymcclient/src:src python -m botc --menu-slot 13
PYTHONPATH=../../pymcclient/src:src python -m botc --login-as-chat
PYTHONPATH=../../pymcclient/src:src python -m botc --op YourPlayerName
```

For a normal offline-mode test server that does not use the `lblt.xyz`
`/login` + hotbar menu flow, use direct entry:

```sh
PYTHONPATH=../../pymcclient/src:src python -m botc --host localhost --username testbot --entry-flow direct
```

`--direct-entry` is a shortcut for `--entry-flow direct`.
In-game control commands other than `!chat` and `!tell` require local operator
permission. Add one or more operators at startup with `--op <playername>`, or
type `op <playername>` in the BotC terminal after it starts.

## Fabric `/botc` Bridge

When the mcclientmod Fabric client is running, it starts a local BotC bridge on
`127.0.0.1:8765`. The most reliable way to connect is from the BotC terminal:

```text
connect_fabric 127.0.0.1:8765
```

You can also connect from Minecraft chat or private tell as a BotC local op:

```text
!connect_fabric 127.0.0.1:8765
```

Then run BotC commands from the Fabric client:

```text
/botc !list
/botc !create_bot bota 玩家名
/botc &goto aim
/botc !ctrl_bot bota useblock aim
```

Commands sent through `/botc` include the Fabric player's real crosshair target.
For those commands, `aim` uses `CommandAimTarget` from the Fabric client. Normal
chat commands like `!goto aim` still use the bot's own view direction.

## Notes

The first version keeps the UI click conservative and configurable. If the lblt menu layout changes, run with a different `--menu-slot`; the default is the middle diamond-sword position requested for the current menu.

Chat packets are decoded from the available `pymcclient` events and raw packet payloads. Server-specific chat formats may require adding another sender pattern if private `!tell` replies cannot identify the sender.
