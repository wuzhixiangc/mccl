# pymcclient

`pymcclient` is a Python framework for the Minecraft Java Edition network
protocol. This package targets Minecraft Java `1.21.11` with protocol version
`774`.

The first version focuses on protocol work: binary codecs, packet framing,
compression, state transitions, server status/ping, offline-mode login, and an
event-friendly play-state foundation. It is not a renderer or full game engine.

## Install For Development

```bash
python -m pip install -e ".[dev]"
```

## Server Status

```python
from pymcclient import MinecraftClient

client = MinecraftClient("localhost")
result = client.status()

print(result.status)
print(f"{result.latency_ms:.1f} ms")
```

## Offline-Mode Connection

```python
from pymcclient import MinecraftClient

client = MinecraftClient("localhost")
client.connect(username="Steve")
client.run_forever()
```

`connect()` enters the play state. Keep the process alive with `run_forever()`
or your own `poll()` loop; otherwise the server will immediately log a normal
disconnect when the Python process exits.

Minecraft SRV records are resolved by default when connecting to a hostname on
the default port. Enable protocol logging while testing public servers:

```python
client = MinecraftClient("lblt.xyz", debug=True)
client.connect("CursorBot")
```

Pass `use_srv=False` to force a direct connection to the provided host and port.

## Core Actions

Once the client has entered the play state, synchronous action helpers can send
common serverbound packets:

```python
client.move_and_look(0.0, 80.0, 0.0, yaw=90.0, pitch=0.0)
client.command("list")
client.chat("hello from pymcclient")
client.select_hotbar_slot(0)
client.use_item()
client.close_container(window_id=1)
client.drop_item()
```

Entity and block APIs are parameter-driven; the caller must provide ids or
coordinates from their own world/entity tracking:

```python
client.attack(entity_id=123)
client.interact_entity(entity_id=123)
client.use_block(10, 64, -5)
client.start_digging(10, 64, -5)
client.stop_digging(10, 64, -5)
```

Survival/adventure respawn can be requested manually or automated:

```python
client.respawn()

client = MinecraftClient("localhost", auto_respawn=True)
client.connect("CursorBot")
client.run_forever()
```

## Special Items

Special items use the same Minecraft play packets as normal right-click actions.
`pymcclient` exposes generic helpers so item behavior can be composed by timing:

```python
# Wind charge, ender pearl, snowball, egg, splash potion, etc.
client.throw_held_item()

# Bow, crossbow, trident, spear-like charged items.
client.charge_item(ticks=20)

# Shield, food, potion, milk bucket, spyglass, or other continuous-use items.
client.hold_item_use(ticks=40)
client.release_use_item()

# Flint and steel, shears, hoe, brush, boats, minecarts, spawn eggs, etc.
client.use_held_item_on_block(10, 64, -5)
```

Lower-level sequence control is also available:

```python
client.start_using_item()
client.run_forever(stop_after=1.0)
client.release_use_item()

client.use_item_for(seconds=1.0, release=True)
client.use_item_for(ticks=10, release=False)
```

Some servers use special items that open a chest-like menu. The client tracks
the latest open container id and state id, so menu slots can be clicked after
the `window_opened` or `open_window` event:

```python
def on_menu(_event):
    client.click_menu_slot(13)  # normal left click, empty item-change prediction

client.on("window_opened", on_menu)
client.use_item()
client.run_forever()
```

For lower-level control use `click_window_slot()` with an explicit `window_id`,
`state_id`, button, click mode, changed slots, and carried item.
If a menu click triggers Minecraft's `transfer` packet, the Python client will
follow it with transfer-intent login, and the MITM proxy will rewrite the target
back through the local proxy when `follow_transfers=True`.

Inventory slots are also exposed through a shared snapshot API:

```python
hotbar = client.get_hotbar()
selected = client.get_selected_item()
offhand = client.get_offhand()
open_slots = client.get_open_window_slots()

client.quick_move_slot(13)
client.swap_with_hotbar(13, 0)
client.move_slot(13, 22)
client.drop_window_slot(13, entire_stack=True)
```

`view_inventory()` and `open_inventory()` return the local
`InventorySnapshot`; this library does not open a graphical inventory screen.

## Server Packet Events

All Minecraft Java `1.21.11` Login, Configuration, and Play packet ids are
registered by protocol name. Selected packets are decoded into event objects;
the rest are exposed as `RawPacket` with the correct packet name and raw
payload. Register handlers by protocol packet name:

```python
client.on("update_health", lambda event: print(event.health, event.food))
client.on("spawn_entity", lambda event: print(event.entity_id, event.entity_type))
client.on("block_change", lambda event: print(event.location, event.block_state_id))
client.on("set_slot", lambda event: print(event.window_id, event.slot, event.raw_item))

client.connect("CursorBot")
client.run_forever()
```

Complex data such as `Slot`, NBT, and entity metadata is preserved as raw bytes
in the first implementation so callers can inspect it without breaking packet
processing.

## World Cache

`map_chunk`, `block_change`, `multi_block_change`, and `unload_chunk` packets
update an in-memory `client.world` cache. Chunk sections are decoded through the
Minecraft paletted container format, so cached blocks can be queried by world
coordinates:

```python
client.on("chunk_loaded", lambda chunk: print("loaded", chunk.x, chunk.z))
client.on("block_updated", lambda event: print(event["position"], event["block_state_id"]))

client.connect("CursorBot")
client.run_forever(stop_after=5)

state_id = client.get_block_under_player()
info = client.get_block_info(0, 64, 0)
matches = client.find_blocks("minecraft:stone", radius=8)
nearby = client.get_nearby_blocks(radius=4)
```

The lower-level cache is also available as `client.world`:

```python
client.world.get_block(0, 64, 0)
client.world.set_block(0, 64, 0, 1)
client.world.loaded_chunks()
client.world.unload_chunk(0, 0)
```

## Optional Java Compute Bridge

`pymcclient` can optionally call a JPype-loaded mcclient compute jar for
expensive movement and combat planning. This is disabled by default; normal
Python fallback behavior remains available without Java.

Build the compute jar from the mcclient project:

```bash
cd ../mcclientmod/mcclient
./gradlew :compute:jar
```

Then run Python with the jar path:

```bash
export MCCLIENT_COMPUTE_JAR=../mcclientmod/mcclient/compute/build/libs/mcclient-compute-1.0.0.jar
python -m pip install -e ".[compute]"
```

The bridge is lazy and safe to import:

```python
from pymcclient import get_compute_bridge

bridge = get_compute_bridge()
if bridge.available:
    path = bridge.find_path(client, client.position, (10.5, 64.0, 10.5))
```

The current jar exposes plain-data DTOs and services under
`com.mcclient.compute`. It does not require a running Fabric client and does not
execute packets; callers still send movement, attack, and block-use packets via
`MinecraftClient`.

## NBT Output

The package vendors `minecraft_nbt_editor.py` and exposes small helpers for
turning raw NBT bytes into SNBT:

```python
from pymcclient import raw_nbt_to_snbt, try_raw_nbt_to_snbt

snbt = raw_nbt_to_snbt(raw_nbt, named_root=False)
maybe_snbt = try_raw_nbt_to_snbt(raw_packet_bytes)
```

Decoded packets and cached block entities with raw NBT also expose convenience
methods:

```python
client.on("tile_entity_data", lambda event: print(event.raw_nbt_to_snbt()))
client.on("block_entity_updated", lambda entity: print(entity.raw_nbt_to_snbt()))

entity = client.world.get_block_entity(10, 64, -5)
if entity:
    print(entity.raw_nbt_to_snbt())
```

For raw packet fields that are not guaranteed to be pure NBT, such as item or
metadata payloads, helper methods return `None` when the bytes cannot be parsed.

## Transparent Proxy

`MinecraftProxy` can listen on a local port and forward an official Minecraft
client to a real server:

```python
from pymcclient import MinecraftProxy

proxy = MinecraftProxy(
    listen_host="127.0.0.1",
    listen_port=25566,
    remote_host="example.com",
    remote_port=25565,
)

proxy.on_event("connected", lambda ctx: print(ctx.client_address))
proxy.on_event("closed", lambda ctx: print(ctx.bytes_from_client, ctx.bytes_from_server))
proxy.serve_forever()
```

Online-mode traffic becomes encrypted during login, so this transparent proxy
does not decode Minecraft packets or safely modify play-state packets. The byte
callbacks operate on arbitrary TCP chunks and are mainly useful for logging,
traffic accounting, or experiments where the caller understands the stream:

```python
proxy.on_client_bytes(lambda data, ctx: data)  # client -> server
proxy.on_server_bytes(lambda data, ctx: data)  # server -> client
```

Run the example and point the official client at the listen address:

```bash
python examples/transparent_proxy.py real.server.example --listen-port 25566
```

## Packet MITM Proxy

`MinecraftMitmProxy` adds a packet-level callback API for decrypted/offline
packet streams:

```python
from pymcclient import MinecraftMitmProxy

proxy = MinecraftMitmProxy(
    listen_host="127.0.0.1",
    listen_port=25567,
    remote_host="localhost",
    remote_port=25566,
)

proxy.on_client_packet_id(0x00, lambda event: event)       # forward unchanged
proxy.on_client_packet("set_protocol", lambda event: event)
proxy.on_server_packet("map_chunk", lambda event: None)    # drop
proxy.serve_forever()
```

Callbacks receive a `MitmPacketEvent` with `direction`, `state`, `packet_id`,
`payload`, `decoded`, and `name`. They may return the original event, a decoded
replacement object, raw replacement bytes, `MitmRawPacket`, or `None` to drop.

Once a decrypted MITM connection reaches play state, the proxy also mirrors the
main `MinecraftClient` action/query helpers. Calls represent the official client
connected to the proxy and inject serverbound packets into the real-server leg:

```python
proxy.on_event("play_ready", lambda ctx: proxy.chat("hello from proxy"))

proxy.move_to(0.0, 80.0, 0.0)
proxy.use_block(10, 64, -5)
proxy.swing()
proxy.find_blocks("minecraft:chest", radius=8)
```

These action methods require an active play session. They raise `RuntimeError`
if called before a client is connected and decoded into play state.

`MinecraftMitmProxy` can also keep a vanilla client behind the proxy when a
server sends the Play-state `transfer` packet ("正在转移到另一个服务器...").
By default it rewrites the transfer target to the proxy listen address, records
the real target, and routes the client's follow-up Handshake intent `3` to that
recorded server:

```python
proxy = MinecraftMitmProxy(
    listen_host="127.0.0.1",
    listen_port=25565,
    remote_host="hub.example",
    remote_port=25565,
    public_host="127.0.0.1",  # address the official client should reconnect to
    public_port=25565,
)

proxy.on_event("transfer", lambda ctx: print("transfer to", ctx.transfer_target))
```

Set `follow_transfers=False` to preserve the original transfer packet and let
the official client connect directly to the target server.

The online-mode building blocks are present in `pymcclient.crypto` and
`pymcclient.online_auth`, including Minecraft server hash, RSA helpers,
AES/CFB8 streams, and Mojang session join. A complete online-mode packet MITM
must be configured with a real Minecraft access token and must terminate two
encrypted sessions; the real server sees the proxy-authenticated profile. Until
that authentication path is wired for your account, use `MinecraftProxy` for
transparent online forwarding or `MinecraftMitmProxy` with offline/decrypted
servers.

## Terminal UI Client

The examples include a small `curses` TUI that keeps the connection alive,
shows selected play-state events, and lets you send chat, server commands, and
basic actions from one terminal:

```bash
python examples/tui_client.py localhost --username CursorBot
```

Type normal text to chat. Type `/help` in the TUI for local shortcuts such as
`/info`, `/pos`, `/health`, `/held`, `/events`, `/slot 0`, `/move 0 80 0`,
`/look 90 0`, `/dig ~ ~-1 ~`, `/digstart 10 64 -5`, `/digstop 10 64 -5`,
`/hotbar`, `/readnbt hotbar 0`, `/use`, `/drop`, and `/respawn`.
Unknown slash commands are forwarded to the server without the leading slash, so
`/list` runs the Minecraft `list` command.

World-coordinate arguments accept Minecraft-style relative coordinates:
`~`, `~1`, and `~-2`. For example, `/move ~ ~1 ~` moves one block up,
`/block ~ ~-1 ~` checks the block below the player, and `/readnbt tile ~ ~ ~`
reads cached block-entity NBT at the current block position. `/chunk ~ ~`
resolves relative to the player's current chunk.

World-cache commands query decoded chunk and block data already received from
the server:

```text
/chunks [limit]
/chunk CHUNK_X CHUNK_Z
/chunkhere
/block X Y Z
/under
/nearby [radius] [limit]
/find BLOCK [radius] [limit]
```

Inventory and NBT commands use cached `set_slot`, `window_items`,
`tile_entity_data`, and `entity_metadata` packets. `/readnbt` uses
`~/hahhaha/minecraft_nbt_editor.py` first and falls back to the built-in
hex/ascii preview when live protocol bytes are not shaped like a complete NBT
root:

```text
/items [limit]
/hotbar
/readnbt item SLOT [limit]
/readnbt slot WINDOW_ID SLOT [limit]
/readnbt hotbar SLOT [limit]
/readnbt tile X Y Z [limit]
/readnbt entity ENTITY_ID [limit]
/readnbt last [limit]
/nbt tile X Y Z [limit]
/read nbt tile X Y Z [limit]
```

`tile` NBT is only available for cached block entities such as chests, signs,
and furnaces. Normal blocks usually have no NBT. Live entity packets expose
metadata bytes, not full save-file entity NBT, so entity parsing depends on what
the server has sent.

Online-mode Microsoft authentication and encryption are intentionally left for a
later extension behind the auth interface.
