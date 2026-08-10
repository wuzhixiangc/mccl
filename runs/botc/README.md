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

The `pve` console entry point uses the same login and hotbar item flow, but clicks the last parsed clickable menu slot instead of the middle slot.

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

The same non-function operation surface is available through owner `&` for child bots, and through `!ctrl_bot <botname> <operation> args...` for ops. Reusable A*, position observation, physics state, and safe packet stepping now live in `pymcclient.movement`; BotC keeps chat/task selection, combat, structures, and its audit policy. The `botc.movement` package remains as a compatibility export layer for old imports. Task commands use time-limited A* pathing over the loaded `pymcclient` world cache for `goto`/`follow`, 0.6-wide collision probes, jump/fall physics, waypoint progress checks, stuck path resets, fly movement, follow-entity missing timeouts, and server-position correction pauses. If nearby chunks are not loaded, movement falls back to paced direct stepping. If chunks are loaded but A* cannot find a safe path, BotC waits/replans instead of walking straight through obstacles. Collision is still name-based through `pymcclient` block helpers rather than Fabric voxel shapes. `function`, `function_stop`, and `function_force_stop` are disabled everywhere for injection safety.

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

## HTTP API, unlimited tokens, and MCP

Complete request/response schemas, costs, error formats, and all 22 default MCP tool
signatures are documented in [HTTP_MCP_API.md](HTTP_MCP_API.md).

Install BotC's runtime dependencies once:

```sh
python -m venv .venv
.venv/bin/python -m pip install -e .
```

Using a project virtual environment is recommended because the MCP SDK and
other Python applications may require different Starlette/FastAPI versions.
Replace `python` with `.venv/bin/python` in the commands below when using it.

The HTTP service is local-only and defaults to
`http://127.0.0.1:38473`. Configure it in `botc.json5`:

```json5
{
  http: {
    enabled: true,
    host: '127.0.0.1',
    port: 38473,
    admin_token: 'replace-with-a-long-random-secret',
    db: './tmp/botc_http.sqlite3',
  },
  mcp: {
    base_url: 'http://127.0.0.1:38473',
    token: '', // User token, never the HTTP admin token.
    timeout: 30,
    transport: 'streamable-http',
    authorization_mode: 'client-token',
    host: '127.0.0.1',
    port: 8766,
    resource_server_url: 'http://127.0.0.1:8766/mcp',
    issuer_url: 'https://your-oauth-issuer.example/',
    expose_admin_tools: false,
    allowed_hosts: ['127.0.0.1:*', 'localhost:*', '[::1]:*'],
    allowed_origins: ['http://127.0.0.1:*', 'http://localhost:*'],
  },
}
```

The `mcp` section is consumed by
`python scripts/botc_mcp.py serve --config botc.json5`; the main BotC process
does not automatically start MCP. For a reverse proxy, append the exact
hostname and `hostname:*` to `allowed_hosts` without a scheme or `/mcp`.

Tokens have two independent properties: owner scope and billing mode.

- The admin token comes from `http.admin_token`. It creates user tokens,
  grants aircoins, reads the ledger, and can use root chat/tell. It cannot
  control a token-bound child.
- An owner-bound user token has an `owner`, child username, and child password.
  It can control that child through HTTP/MCP and use root chat/tell.
- An ownerless service token omits `owner` but remains bound to one child
  username and password. Its child is API-only: in-game owner commands,
  `!ctrl_bot`, squads, root structure commands, and the interactive terminal
  cannot control it. Root chat/tell API calls are also rejected. Only the
  token's HTTP/MCP child, status, and structure APIs may operate it.
- Either user-token type can be normal or `unlimited`. Normal tokens spend
  aircoins. Unlimited tokens spend zero, while operations are still written to
  the ledger with their listed cost for auditing. Unlimited is a database
  permission, not an extremely large integer balance.
- A temporary token is a 60–86400 second alias of a permanent user token. It
  shares the source token's child binding, balance, structures, and billing
  account. It expires and can be revoked independently; revoking the source
  token invalidates every alias.

Admin routes:

- `POST /api/admin/tokens`: create/update a token with `token` (optional),
  `owner` (optional), `username`, `password`, and `unlimited` (optional).
- `GET /api/admin/tokens?limit=100` and
  `GET /api/admin/tokens/<token_hash>`: list/read token metadata without
  exposing raw tokens or passwords.
- `DELETE /api/admin/tokens/<token_hash>`: revoke a token with `active=0`
  while preserving its ledger and structure audit data.
- `POST /api/admin/grant`: grant a positive `amount` to a normal token.
- `GET /api/admin/ledger?limit=100`: inspect recent balance/audit entries.

User routes:

- `GET /api/status`
- `POST /api/child/start`, `/api/child/stop`, `/api/child/command`
- `POST /api/child/movement`, `/api/child/combat`,
  `/api/child/inventory`, `/api/child/container`, `/api/child/automation`
- `GET /api/child/replies`
- `POST /api/child/entities`, `/api/child/snapshot`, `/api/child/map_chunk`
- `POST /api/child/structure/load`, `/api/child/structure/status`, and
  `/api/child/structure/stop`
- `POST /api/root/chat`, `/api/root/tell`
- `GET /api/structures`, `POST /api/structures/upload`, and
  `DELETE /api/structures/<name>`
- `POST /api/tokens/temp`

All API routes require `Authorization: Bearer <token>`. POST bodies accept
standard JSON or JSON5; responses are always strict JSON.

`/api/child/snapshot` returns bounded structured state rather than packet
history: player position/rotation/health, protocol state, online players,
inventory and open-container slots, entities, and loaded chunk coordinates.
Use `entity_limit`, `inventory_limit`, and `chunk_limit` to bound those
sections. For selected chunk palettes, block entities, or bounded block lists,
use `/api/child/map_chunk`.

Structure load accepts `name`, optional `fresh`, optional `helpers` as a list
of safe block item names, and optional `speed` from `0.03` through `0.34`.
Load/status/stop are queued child actions; read their eventual results through
`/api/child/replies`.

### Token CRUD helper

`scripts/botc_tokens.py` wraps the admin token APIs:

```sh
export BOTC_ADMIN_TOKEN='your-admin-token'

# Create; omit --owner for an ownerless token.
python scripts/botc_tokens.py create \
  --username serviceBot \
  --password child-login-password \
  --unlimited

python scripts/botc_tokens.py list
python scripts/botc_tokens.py get --token-hash '<sha256-from-list>'

# Update requires the original raw token and complete new binding values.
python scripts/botc_tokens.py update \
  --token '<raw-user-token>' \
  --owner 'PlayerName' \
  --username childBot \
  --password child-login-password \
  --no-unlimited

# Soft-delete/revoke; omit --yes for an interactive confirmation.
python scripts/botc_tokens.py delete \
  --token-hash '<sha256-from-list>' \
  --yes
```

`delete` blocks future HTTP/MCP authentication but does not stop a child that
is already running. Stop the child before revoking its token. Updating with
the same raw token reactivates it.

### Temporary user tokens

A permanent user token can create a short-lived alias without an admin token:

```sh
export BOTC_TOKEN='permanent-user-token'
python scripts/botc_tmp_token.py --ttl 10m
```

The helper reads `BOTC_TOKEN`, otherwise prompts without echo. It also accepts
`--source-token`, integer seconds, and `--base-url`. Its stdout contains only
the one-time token JSON. Temporary tokens cannot create further aliases.

### Create an unlimited MCP token

Start BotC first, then provision through the admin API:

```sh
python scripts/botc_mcp.py create-token \
  --base-url http://127.0.0.1:38473 \
  --admin-token 'your-admin-token' \
  --owner 'YourPlayerName' \
  --username 'childBotName' \
  --password 'child-login-password'
```

This creates an owner-bound unlimited token. Omit `--owner` to create an
ownerless unlimited service token:

```sh
python scripts/botc_mcp.py create-token \
  --admin-token 'your-admin-token' \
  --username 'serviceBotName' \
  --password 'child-login-password'
```

The command prints the generated token once. It never accesses SQLite
directly. To choose a stable token, add `--token 'your-random-token'`.
Environment variables are also supported: `BOTC_HTTP_URL`,
`BOTC_ADMIN_TOKEN`, `BOTC_OWNER`, `BOTC_USERNAME`, `BOTC_PASSWORD`, and
`BOTC_TOKEN`.

### MCP over stdio

The stdio transport is intended for Cursor and other local MCP hosts. Configure
the host with an absolute script path and pass secrets through its environment:

```json
{
  "mcpServers": {
    "botc": {
      "command": "/opt/anaconda3/bin/python",
      "args": [
        "/absolute/path/to/mccl/runs/botc/scripts/botc_mcp.py",
        "serve",
        "--transport",
        "stdio"
      ],
      "env": {
        "BOTC_HTTP_URL": "http://127.0.0.1:38473",
        "BOTC_TOKEN": "generated-user-token"
      }
    }
  }
}
```

Do not print anything to the stdio server's stdout; stdout is reserved for MCP
protocol messages. The provided script follows this rule.

### MCP over Streamable HTTP

To expose the same tools on a local MCP endpoint:

```sh
python scripts/botc_mcp.py serve --config botc.json5
```

Or provide the same values explicitly:

```sh
BOTC_TOKEN='generated-user-token' \
python scripts/botc_mcp.py serve \
  --transport streamable-http \
  --authorization-mode fixed \
  --host 127.0.0.1 \
  --port 8766
```

Connect the MCP client to `http://127.0.0.1:8766/mcp`. `fixed` preserves the
old single-token behavior. Streamable HTTP otherwise defaults to
`client-token`: configure `issuer_url` and `resource_server_url`, then send a
BotC token in each MCP request's `Authorization: Bearer ...` header. Every tool
call validates and forwards that request's token independently, so concurrent
clients do not share identity. BotC only introspects bearer tokens; it is not
an OAuth authorization server and does not provide discovery or token
issuance. The configured issuer must be supplied by the deployment.

Available MCP tools:

- `bot_status`
- `start_child` / `stop_child`
- `child_command` / `child_replies`
- `child_movement` / `child_combat` / `child_inventory` /
  `child_container` / `child_automation`
- `child_entities` / `child_snapshot` / `child_map_chunk`
- `root_chat` / `root_tell`
- `list_structures` / `upload_structure` / `delete_structure` /
  `load_structure` / `structure_status` / `stop_structure`
- `create_temp_token`

Setting `mcp.expose_admin_tools: true` adds seven `admin_*` tools for token
CRUD, grants, and ledger reads. They still require an admin bearer token on
every call and are hidden by default.

The MCP token determines the owner scope and child account. `root_chat` and
`root_tell` are registered for compatibility but return
`ownerless_token_scope` when an ownerless token calls them. Giving the token to
an MCP host grants that host its allowed capabilities; store it as a secret
and revoke or replace it if exposed.

## Survival structure loading

Start the authenticated local service (it refuses non-loopback bind addresses):

```sh
cp botc.example.json5 botc.json5
# Edit botc.json5, especially the Minecraft password and HTTP admin token.
PYTHONPATH=../../pymcclient/src:src python -m botc --config botc.json5
```

`botc.json5` is ignored by Git because it contains secrets. The default endpoint
is `http://127.0.0.1:38473`. Create a normal user token through the existing
admin API/dashboard and bind it to an owner and child username. In mcclientmod:

POST request bodies accept both standard JSON and hand-written JSON5. JSON5
allows comments, trailing commas, single quotes, and unquoted keys:

```sh
curl http://127.0.0.1:38473/api/root/chat \
  -H 'Authorization: Bearer your-admin-token' \
  -H 'Content-Type: application/json5' \
  --data-binary @- <<'JSON5'
{
  // Easier to edit by hand than strict JSON.
  message: 'hello from BotC',
}
JSON5
```

`Content-Type: application/json` remains accepted for existing clients.
Responses always use strict `application/json`; ledger records and uploaded
structure manifests also remain standard JSON.

In mcclientmod:

```text
/structure login
/structure compile namespace:name
/structure upload namespace:name
/structure list
```

`/structure login` reads the user token from the clipboard, does not render it, and keeps it only in memory. Vanilla gzip structure NBT files are read from `config/mcclient/structures/<namespace>/<name>.nbt`; integrated-server worlds also use `generated/<namespace>/structures/<name>.nbt`. Upload names are normalized and cannot contain arbitrary paths.

The child owner (or an operator) can then run:

```text
!load_structure <child> <namespace:name> [fresh] [helpers=minecraft:dirt,minecraft:cobblestone] [speed=0.03..0.34]
!load_structure_status <child>
!load_structure_stop <child>
```

The origin is the child's integer foot position when a new run starts. Add `fresh` (or `--fresh`) to ignore an older checkpoint and start at the child's current feet; the old run is retained for audit but is no longer the latest after the new run checkpoints. BotC first compares the loaded world, refuses to replace existing non-passable blocks, reports unsupported blocks/entities/NBT, checks inventory, and uses a nearby crafting table for supported 3x3 recipes, including stone to stone bricks. Smelting, stonecutting, smithing, command/structure blocks, arbitrary block-entity data, and exact entity NBT are not forged; their outputs must be supplied directly or are reported unsupported.

`speed=` sets the child's structure movement speed before the run starts. The default is `0.20`; accepted values are `0.03` through `0.34`. Lower values are safer on strict or laggy servers, while higher values build faster but can receive more server corrections. Structure status and audit records include the active speed.

Directional palette properties are placed with survival inputs: support face, cursor, and above all the standing position. For horizontally facing blocks (stairs, doors, furnaces, and similar) the bot relocates to a stand where naturally looking at the click point puts its yaw inside the required facing quadrant, so the orientation holds even on servers that ignore look-only packets. Sign and skull rotations still use an exact-yaw look because their 22.5-degree granularity cannot be reached by position alone. The resulting runtime state must match exactly; neighbor-derived stair shapes, vertical facings, and active states such as `open=true` are reported unsupported until a deterministic survival sequence exists.

Wrong blocks already occupying a structure coordinate are no longer fatal. If the block is breakable, the bot walks into digging reach, holds the best matching tool from its inventory (pickaxe, shovel, or axe by material family; bare hand otherwise), digs with escalating wait times, and then places the correct block. This also drives the removal of same-name blocks that verified with the wrong state. Only truly unbreakable blocks (bedrock, barriers, command blocks, portals, and similar) are reported as blocked.

Top-half stairs, slabs, and trapdoors are placed only through side faces with an upper-half cursor or the underside of a block above, because clicking the top face of the block below can never produce the top half. When such a block has no legal side support (bottom rows of a structure on open ground), the task plans a helper column beside it instead of misplacing and retrying.

Placement stands are also checked for vertical reachability before navigation. A stand two or more blocks above the bot is never sent directly to the movement controller. BotC first plans a climbable helper ramp: each step is one block higher and horizontally adjacent (including diagonal steps), existing structure/terrain blocks may serve as ramp steps, and missing steps are filled with the declared helper material. If no ramp can be built, that high stand is rejected and a lower placement stand is selected.

Disconnected or floating sections can use explicit helper materials. `helpers=` accepts only the safe allowlist shown by an invalid-option error (`dirt`, `cobblestone`, `netherrack`, `stone`, and `cobbled_deepslate`). BotC plans a bounded minimal vertical support chain, never overwrites manifest coordinates or existing blocks, and removes only helpers recorded as placed by that run in reverse order. Helpers, confirmed structure placements, and crafting progress are checkpointed in the HTTP SQLite database. A reconnect rechecks world state before resuming, and `stop` keeps both build and helper-cleanup state for a later `load_structure`.

Structure diagnostics are written to `tmp/structure_audit.ndjson` while DEBUG logging is enabled, or explicitly with `BOTC_STRUCTURE_AUDIT=1`. The records correlate each build step with predicted/server positions, rotation, path target, physics progress, selected stand, target block state, placement rule/yaw, helper progress, aiming, placement verification, and completion.

## Run

From this directory:

```sh
cp botc.example.json5 botc.json5
PYTHONPATH=../../pymcclient/src:src python -m botc --config botc.json5
```

The JSON5 file supports comments, trailing commas, and unquoted keys. It groups
Minecraft, DeepSeek, runtime, HTTP, and logging settings. Relative `api_key`
and `http.db` paths resolve from the configuration file's directory. Explicit
command-line options override configured values, so this remains valid:

```sh
PYTHONPATH=../../pymcclient/src:src python -m botc \
  --config botc.json5 \
  --username temporaryBot \
  --log-level DEBUG
```

Without `--config`, all previous command lines and defaults still work. The
DeepSeek API key is read from `~/key-1.api-key` by default.

Useful options:

```sh
PYTHONPATH=../../pymcclient/src:src python -m botc --debug
PYTHONPATH=../../pymcclient/src:src python -m botc --log-level DEBUG
PYTHONPATH=../../pymcclient/src:src python -m botc --no-srv --log-level DEBUG
PYTHONPATH=../../pymcclient/src:src python -m botc --menu-slot 13
PYTHONPATH=../../pymcclient/src:src python -m botc --entry-flow pve
PYTHONPATH=../../pymcclient/src:src python -m botc --login-as-chat
PYTHONPATH=../../pymcclient/src:src python -m botc --op YourPlayerName
PYTHONPATH=../../pymcclient/src:src python -m botc --http --http-admin-token <admin-token>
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
