from __future__ import annotations

import argparse
from collections import deque
import curses
from dataclasses import dataclass, field
import importlib.util
from math import floor
from pathlib import Path
from queue import Empty, Queue
import shlex
import struct
import threading
import time
from typing import Callable

from pymcclient import MinecraftClient
from pymcclient.inventory import parse_item_stack, parse_window_items_slots
from pymcclient.packets.play import Direction


ClientAction = Callable[[MinecraftClient], None]
NBT_EDITOR_PATH = Path.home() / "hahhaha" / "minecraft_nbt_editor.py"
NBT_EDITOR_MODULE: object | None = None
NBT_EDITOR_ERROR: str | None = None


@dataclass(frozen=True, slots=True)
class CachedItem:
    window_id: int
    slot: int
    raw_item: bytes


@dataclass(frozen=True, slots=True)
class CachedNbt:
    source: str
    raw_nbt: bytes


@dataclass
class TuiState:
    commands: Queue[tuple[str, ClientAction]] = field(default_factory=Queue)
    stop: threading.Event = field(default_factory=threading.Event)
    network_done: threading.Event = field(default_factory=threading.Event)
    log: deque[str] = field(default_factory=lambda: deque(maxlen=500))
    lock: threading.Lock = field(default_factory=threading.Lock)
    connected: bool = False
    status: str = "starting"
    position: tuple[float, float, float] | None = None
    rotation: tuple[float, float] = (0.0, 0.0)
    health: float | None = None
    food: int | None = None
    selected_slot: int = 0
    loaded_chunks: set[tuple[int, int]] = field(default_factory=set)
    loaded_chunk_events: int = 0
    unloaded_chunk_events: int = 0
    block_update_events: int = 0
    hotbar: dict[int, CachedItem] = field(default_factory=dict)
    items: dict[tuple[int, int], CachedItem] = field(default_factory=dict)
    window_items: dict[int, bytes] = field(default_factory=dict)
    tile_nbt: dict[tuple[int, int, int], bytes] = field(default_factory=dict)
    entity_nbt: dict[int, bytes] = field(default_factory=dict)
    last_nbt: CachedNbt | None = None

    def add_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        with self.lock:
            self.log.append(f"[{timestamp}] {message}")

    def set_status(self, status: str) -> None:
        with self.lock:
            self.status = status


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a terminal UI Minecraft client.")
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="CursorBot")
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.5,
        help="Socket timeout in seconds; lower values make the TUI react faster.",
    )
    parser.add_argument("--auto-respawn", action="store_true")
    args = parser.parse_args()

    state = TuiState()
    worker = threading.Thread(target=run_network, args=(args, state), daemon=True)
    worker.start()
    curses.wrapper(run_screen, args, state)
    state.stop.set()
    worker.join(timeout=2)


def run_network(args: argparse.Namespace, state: TuiState) -> None:
    client = MinecraftClient(
        args.host,
        args.port,
        timeout=args.timeout,
        auto_respawn=args.auto_respawn,
    )
    register_handlers(client, state)

    try:
        state.set_status("connecting")
        state.add_log(f"connecting to {args.host}:{args.port} as {args.username}")
        client.connect(args.username)
        with state.lock:
            state.connected = True
            state.status = "connected"
        state.add_log("connected; enter chat text or /help")

        while not state.stop.is_set():
            drain_commands(client, state)
            try:
                client.poll()
            except TimeoutError:
                continue
    except Exception as exc:
        state.set_status("disconnected")
        state.add_log(f"network error: {exc}")
    finally:
        client.close()
        with state.lock:
            state.connected = False
            if state.status != "disconnected":
                state.status = "closed" if state.stop.is_set() else "disconnected"
        state.network_done.set()


def register_handlers(client: MinecraftClient, state: TuiState) -> None:
    def on_login(event: object) -> None:
        entity_id = getattr(event, "entity_id", "?")
        world_state = getattr(event, "world_state", None)
        world_name = getattr(world_state, "name", "?")
        state.add_log(f"login entity={entity_id} world={world_name}")

    def on_position(event: object) -> None:
        position = (float(getattr(event, "x")), float(getattr(event, "y")), float(getattr(event, "z")))
        rotation = (float(getattr(event, "yaw")), float(getattr(event, "pitch")))
        with state.lock:
            state.position = position
            state.rotation = rotation

    def on_health(event: object) -> None:
        health = float(getattr(event, "health"))
        food = int(getattr(event, "food"))
        with state.lock:
            state.health = health
            state.food = food
        state.add_log(f"health={health:g} food={food}")

    def on_experience(event: object) -> None:
        state.add_log(
            f"experience level={getattr(event, 'level')} total={getattr(event, 'total_experience')}"
        )

    def on_block_change(event: object) -> None:
        state.add_log(
            f"block change at {getattr(event, 'location')} state={getattr(event, 'block_state_id')}"
        )

    def on_chunk_loaded(chunk: object) -> None:
        chunk_x = int(getattr(chunk, "x"))
        chunk_z = int(getattr(chunk, "z"))
        with state.lock:
            state.loaded_chunks.add((chunk_x, chunk_z))
            state.loaded_chunk_events += 1
            loaded = state.loaded_chunk_events
        state.add_log(
            f"chunk loaded ({chunk_x}, {chunk_z}) "
            f"sections={len(getattr(chunk, 'sections', {}))} total_loaded_events={loaded}"
        )

    def on_chunk_unloaded(event: object) -> None:
        chunk_x = event.get("chunk_x", "?") if isinstance(event, dict) else "?"
        chunk_z = event.get("chunk_z", "?") if isinstance(event, dict) else "?"
        with state.lock:
            if isinstance(chunk_x, int) and isinstance(chunk_z, int):
                state.loaded_chunks.discard((chunk_x, chunk_z))
            state.unloaded_chunk_events += 1
        state.add_log(f"chunk unloaded ({chunk_x}, {chunk_z})")

    def on_blocks_updated(updates: object) -> None:
        count = len(updates) if isinstance(updates, list) else 0
        with state.lock:
            state.block_update_events += count
        state.add_log(f"multi block update count={count}")

    def on_set_slot(event: object) -> None:
        window_id = int(getattr(event, "window_id"))
        slot = int(getattr(event, "slot"))
        raw_item = bytes(getattr(event, "raw_item"))
        hotbar_slot = hotbar_slot_from_window_slot(window_id, slot)
        if hotbar_slot is None:
            with state.lock:
                state.items[(window_id, slot)] = CachedItem(window_id, slot, raw_item)
                state.last_nbt = CachedNbt(f"item window {window_id} slot {slot}", raw_item)
            state.add_log(f"item window={window_id} slot={slot} updated: {format_raw_item(raw_item)}")
            return
        item = CachedItem(window_id, slot, raw_item)
        with state.lock:
            state.items[(window_id, slot)] = item
            state.hotbar[hotbar_slot] = item
            state.last_nbt = CachedNbt(f"hotbar {hotbar_slot}", raw_item)
        state.add_log(f"hotbar {hotbar_slot} updated: {format_raw_item(raw_item)}")

    def on_window_items(event: object) -> None:
        window_id = int(getattr(event, "window_id"))
        raw_items = bytes(getattr(event, "raw_items"))
        parsed_slots, note = parse_window_items_slots(raw_items)
        with state.lock:
            state.window_items[window_id] = raw_items
            state.last_nbt = CachedNbt(f"window {window_id} items", raw_items)
            for slot, raw_item in parsed_slots.items():
                item = CachedItem(window_id, slot, raw_item)
                state.items[(window_id, slot)] = item
                hotbar_slot = hotbar_slot_from_window_slot(window_id, slot)
                if hotbar_slot is not None:
                    current = state.hotbar.get(hotbar_slot)
                    if current is None or not is_non_empty_raw_item(current.raw_item) or is_non_empty_raw_item(raw_item):
                        state.hotbar[hotbar_slot] = item
        state.add_log(
            f"window items window={window_id} state={getattr(event, 'state_id')} "
            f"raw={len(raw_items)} bytes parsed_slots={len(parsed_slots)}"
        )
        if note:
            state.add_log(f"window item parse note: {note}")

    def on_tile_entity_data(event: object) -> None:
        location = tuple(getattr(event, "location"))
        raw_nbt = bytes(getattr(event, "raw_nbt"))
        if len(location) != 3:
            return
        position = (int(location[0]), int(location[1]), int(location[2]))
        with state.lock:
            state.tile_nbt[position] = raw_nbt
            state.last_nbt = CachedNbt(f"tile {position}", raw_nbt)
        state.add_log(f"tile nbt at {position}: {len(raw_nbt)} bytes")

    def on_entity_metadata(event: object) -> None:
        entity_id = int(getattr(event, "entity_id"))
        raw_metadata = bytes(getattr(event, "raw_metadata"))
        with state.lock:
            state.entity_nbt[entity_id] = raw_metadata
            state.last_nbt = CachedNbt(f"entity {entity_id} metadata", raw_metadata)
        state.add_log(f"entity metadata {entity_id}: {len(raw_metadata)} bytes")

    client.on("login", on_login)
    client.on("position", on_position)
    client.on("update_health", on_health)
    client.on("experience", on_experience)
    client.on("block_change", on_block_change)
    client.on("set_slot", on_set_slot)
    client.on("window_items", on_window_items)
    client.on("tile_entity_data", on_tile_entity_data)
    client.on("entity_metadata", on_entity_metadata)
    client.on("chunk_loaded", on_chunk_loaded)
    client.on("chunk_unloaded", on_chunk_unloaded)
    client.on("block_updated", lambda _event: increment_block_updates(state, 1))
    client.on("blocks_updated", on_blocks_updated)
    client.on("held_item_slot", lambda event: update_slot(state, read_slot(event)))
    client.on("kick_disconnect", lambda event: state.add_log(f"kicked: {event!r}"))


def increment_block_updates(state: TuiState, count: int) -> None:
    with state.lock:
        state.block_update_events += count


def read_slot(event: object) -> int:
    slot = getattr(event, "slot", getattr(event, "slot_id", None))
    if slot is None:
        raise AttributeError(f"{type(event).__name__} has no slot field")
    return int(slot)


def update_slot(state: TuiState, slot: int) -> None:
    with state.lock:
        state.selected_slot = slot
    state.add_log(f"selected hotbar slot {slot}")


def drain_commands(client: MinecraftClient, state: TuiState) -> None:
    while not state.stop.is_set():
        try:
            label, action = state.commands.get_nowait()
        except Empty:
            return
        try:
            action(client)
            if label:
                state.add_log(label)
        except Exception as exc:
            state.add_log(f"action failed: {exc}")


def run_screen(stdscr: curses.window, args: argparse.Namespace, state: TuiState) -> None:
    curses.curs_set(1)
    curses.use_default_colors()
    stdscr.nodelay(True)
    stdscr.timeout(50)

    buffer = ""
    while not state.stop.is_set():
        draw(stdscr, args, state, buffer)
        try:
            key = stdscr.get_wch()
        except curses.error:
            continue

        if isinstance(key, str):
            if key in {"\n", "\r"}:
                submit_line(buffer, state)
                buffer = ""
            elif key in {"\b", "\x7f"}:
                buffer = buffer[:-1]
            elif key == "\x03":
                state.stop.set()
            elif key.isprintable():
                buffer += key
        elif key in {curses.KEY_BACKSPACE, curses.KEY_DC}:
            buffer = buffer[:-1]


def draw(stdscr: curses.window, args: argparse.Namespace, state: TuiState, buffer: str) -> None:
    height, width = stdscr.getmaxyx()
    stdscr.erase()

    with state.lock:
        status = state.status
        position = state.position
        rotation = state.rotation
        health = state.health
        food = state.food
        selected_slot = state.selected_slot
        loaded_chunks = len(state.loaded_chunks)
        loaded_chunk_events = state.loaded_chunk_events
        lines = list(state.log)

    title = f"pymcclient TUI | {args.host}:{args.port} | {args.username} | {status}"
    stats = (
        f"pos={format_position(position)} rot=({rotation[0]:.1f},{rotation[1]:.1f}) "
        f"health={format_optional(health)} food={format_optional(food)} slot={selected_slot} "
        f"chunks={loaded_chunks}"
    )
    help_text = "Enter chat text, /server-command, or /help. Ctrl+C or /quit exits."

    add_line(stdscr, 0, 0, title, width, curses.A_BOLD)
    add_line(stdscr, 1, 0, stats, width)
    add_line(stdscr, 2, 0, help_text, width)

    log_start = 4
    prompt_rows = 2
    log_height = max(1, height - log_start - prompt_rows)
    visible_lines = lines[-log_height:]
    for offset, line in enumerate(visible_lines):
        add_line(stdscr, log_start + offset, 0, line, width)

    prompt_row = max(0, height - 1)
    prompt = f"> {buffer}"
    add_line(stdscr, prompt_row, 0, prompt, width, curses.A_REVERSE)
    stdscr.move(prompt_row, min(len(prompt), max(0, width - 1)))
    stdscr.refresh()


def submit_line(line: str, state: TuiState) -> None:
    text = line.strip()
    if not text:
        return
    if text == "/quit":
        state.add_log("disconnecting")
        state.stop.set()
        return
    if text == "/help":
        state.add_log("info: /info, /pos, /where, /health, /held, /events")
        state.add_log("nbt: /items, /hotbar, /readnbt item SLOT, /readnbt slot WINDOW SLOT")
        state.add_log("nbt: /readnbt hotbar SLOT, /readnbt tile X Y Z, /readnbt entity ID")
        state.add_log("nbt: /readnbt last, /nbt ..., /read nbt ...")
        state.add_log("world: /chunks [limit], /chunk X Z, /chunkhere, /block X Y Z, /under")
        state.add_log("coords: X Y Z accepts absolute values or relative values like ~, ~1, ~-2")
        state.add_log("world: /nearby [radius] [limit], /find BLOCK [radius] [limit]")
        state.add_log("commands: /slot N, /move X Y Z, /look YAW PITCH, /swing, /use")
        state.add_log("commands: /dig X Y Z [face], /digstart X Y Z [face], /digstop X Y Z [face]")
        state.add_log("commands: /digabort X Y Z [face], /drop, /dropstack, /offhand, /respawn, /quit")
        state.add_log("unknown /commands are sent to the server without the leading slash")
        return
    if handle_info_command(text, state):
        return

    try:
        queued = parse_action(text, state)
    except ValueError as exc:
        state.add_log(str(exc))
        return
    state.commands.put(queued)


def handle_info_command(text: str, state: TuiState) -> bool:
    try:
        parts = shlex.split(text[1:]) if text.startswith("/") else []
    except ValueError as exc:
        state.add_log(f"invalid command: {exc}")
        return True
    if not parts:
        return False

    command, *args = parts
    if command not in {"info", "status", "pos", "where", "health", "held", "events"}:
        return False
    if args:
        state.add_log(f"usage: /{command}")
        return True

    with state.lock:
        status = state.status
        connected = state.connected
        position = state.position
        rotation = state.rotation
        health = state.health
        food = state.food
        selected_slot = state.selected_slot
        loaded_chunks = len(state.loaded_chunks)
        loaded_chunk_events = state.loaded_chunk_events
        unloaded_chunk_events = state.unloaded_chunk_events
        block_update_events = state.block_update_events

    if command in {"info", "status"}:
        state.add_log(f"status={status} connected={connected}")
        state.add_log(
            f"pos={format_position(position)} rot=({rotation[0]:.1f},{rotation[1]:.1f}) "
            f"health={format_optional(health)} food={format_optional(food)} slot={selected_slot}"
        )
        state.add_log(
            f"chunks={loaded_chunks} loaded_events={loaded_chunk_events} unloaded_events={unloaded_chunk_events} "
            f"block_updates={block_update_events}"
        )
    elif command in {"pos", "where"}:
        state.add_log(f"pos={format_position(position)} rot=({rotation[0]:.1f},{rotation[1]:.1f})")
    elif command == "health":
        state.add_log(f"health={format_optional(health)} food={format_optional(food)}")
    elif command == "held":
        state.add_log(f"selected hotbar slot {selected_slot}")
    elif command == "events":
        state.add_log("events: login, position, update_health, experience, block_change, held_item_slot")
        state.add_log("events: set_slot, window_items, tile_entity_data, entity_metadata")
        state.add_log("events: chunk_loaded, chunk_unloaded, block_updated, blocks_updated")
    return True


def parse_action(text: str, state: TuiState) -> tuple[str, ClientAction]:
    if not text.startswith("/"):
        return f"chat: {text}", lambda client: client.chat(text)

    parts = shlex.split(text[1:])
    if not parts:
        raise ValueError("empty command")

    command, *args = parts
    if command == "slot":
        if len(args) != 1:
            raise ValueError("usage: /slot 0-8")
        slot = int(args[0])
        if slot < 0 or slot > 8:
            raise ValueError("slot must be between 0 and 8")
        return f"selected hotbar slot {slot}", lambda client: client.select_hotbar_slot(slot)
    if command == "move":
        if len(args) != 3:
            raise ValueError("usage: /move X Y Z")
        x, y, z = parse_world_coords(args, state, mode="float")
        return f"moved to ({x:g}, {y:g}, {z:g})", lambda client: client.move_to(x, y, z)
    if command == "look":
        if len(args) != 2:
            raise ValueError("usage: /look YAW PITCH")
        yaw, pitch = (float(value) for value in args)
        return f"look yaw={yaw:g} pitch={pitch:g}", lambda client: client.look(yaw, pitch)
    if command == "chunks":
        limit = parse_optional_int(args, default=20, name="limit", minimum=1, maximum=100)

        def show_chunks(client: MinecraftClient) -> None:
            chunks = client.world.loaded_chunks()
            state.add_log(f"loaded chunks: {len(chunks)}")
            for chunk_x, chunk_z in chunks[:limit]:
                state.add_log(f"chunk ({chunk_x}, {chunk_z})")
            if len(chunks) > limit:
                state.add_log(f"... {len(chunks) - limit} more chunks")

        return "", show_chunks
    if command == "chunk":
        if len(args) != 2:
            raise ValueError("usage: /chunk CHUNK_X CHUNK_Z")
        chunk_x, chunk_z = parse_chunk_coords(args, state)
        return "", lambda client: describe_chunk(client, state, chunk_x, chunk_z)
    if command == "chunkhere":
        ensure_no_args(command, args)

        def show_current_chunk(client: MinecraftClient) -> None:
            if client.position is None:
                state.add_log("position is unknown")
                return
            x, _y, z = client.position
            describe_chunk(client, state, chunk_coord(floor(x)), chunk_coord(floor(z)))

        return "", show_current_chunk
    if command == "block":
        if len(args) != 3:
            raise ValueError("usage: /block X Y Z")
        x, y, z = parse_world_coords(args, state, mode="block")
        return "", lambda client: describe_block(client, state, x, y, z)
    if command == "under":
        ensure_no_args(command, args)

        def show_block_under_player(client: MinecraftClient) -> None:
            if client.position is None:
                state.add_log("position is unknown")
                return
            x, y, z = client.position
            describe_block(client, state, floor(x), floor(y) - 1, floor(z))

        return "", show_block_under_player
    if command == "nearby":
        radius, limit = parse_radius_limit(args, default_radius=4, default_limit=20)
        return "", lambda client: show_nearby_blocks(client, state, radius, limit)
    if command == "find":
        if not args:
            raise ValueError("usage: /find BLOCK [radius] [limit]")
        block = parse_block_selector(args[0])
        radius, limit = parse_radius_limit(args[1:], default_radius=8, default_limit=20)
        return "", lambda client: find_blocks(client, state, block, radius, limit)
    if command == "hotbar":
        ensure_no_args(command, args)
        return "", lambda _client: show_hotbar(state)
    if command == "items":
        limit = parse_optional_int(args, default=30, name="limit", minimum=1, maximum=200)
        return "", lambda _client: show_items(state, limit)
    if command in {"readnbt", "nbt"}:
        target, limit = parse_readnbt_args(args, state)
        return "", lambda _client: show_nbt(state, target, limit)
    if command == "read" and args[:1] == ["nbt"]:
        target, limit = parse_readnbt_args(args[1:], state)
        return "", lambda _client: show_nbt(state, target, limit)
    if command == "dig":
        x, y, z, face = parse_block_args(command, args, state)

        def dig_once(client: MinecraftClient) -> None:
            client.start_digging(x, y, z, face=face)
            client.stop_digging(x, y, z, face=face)

        return f"dig block ({x}, {y}, {z}) face={face.name.lower()}", dig_once
    if command == "digstart":
        x, y, z, face = parse_block_args(command, args, state)
        return (
            f"start digging ({x}, {y}, {z}) face={face.name.lower()}",
            lambda client: client.start_digging(x, y, z, face=face),
        )
    if command == "digstop":
        x, y, z, face = parse_block_args(command, args, state)
        return (
            f"stop digging ({x}, {y}, {z}) face={face.name.lower()}",
            lambda client: client.stop_digging(x, y, z, face=face),
        )
    if command == "digabort":
        x, y, z, face = parse_block_args(command, args, state)
        return (
            f"abort digging ({x}, {y}, {z}) face={face.name.lower()}",
            lambda client: client.abort_digging(x, y, z, face=face),
        )
    if command == "swing":
        ensure_no_args(command, args)
        return "swing", lambda client: client.swing()
    if command == "use":
        ensure_no_args(command, args)
        return "use item", lambda client: client.use_item()
    if command == "drop":
        ensure_no_args(command, args)
        return "drop item", lambda client: client.drop_item()
    if command == "dropstack":
        ensure_no_args(command, args)
        return "drop stack", lambda client: client.drop_stack()
    if command == "offhand":
        ensure_no_args(command, args)
        return "swap offhand", lambda client: client.swap_offhand()
    if command == "respawn":
        ensure_no_args(command, args)
        return "respawn requested", lambda client: client.respawn()

    return f"command: /{text[1:]}", lambda client: client.command(text[1:])


def ensure_no_args(command: str, args: list[str]) -> None:
    if args:
        raise ValueError(f"usage: /{command}")


def parse_optional_int(
    args: list[str],
    *,
    default: int,
    name: str,
    minimum: int,
    maximum: int,
) -> int:
    if len(args) > 1:
        raise ValueError(f"usage: /chunks [{name}]")
    value = default if not args else int(args[0])
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def parse_radius_limit(
    args: list[str],
    *,
    default_radius: int,
    default_limit: int,
) -> tuple[int, int]:
    if len(args) > 2:
        raise ValueError("expected [radius] [limit]")
    radius = default_radius if len(args) < 1 else int(args[0])
    limit = default_limit if len(args) < 2 else int(args[1])
    if radius < 0 or radius > 16:
        raise ValueError("radius must be between 0 and 16")
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")
    return radius, limit


def parse_block_selector(value: str) -> int | str:
    try:
        return int(value)
    except ValueError:
        return value


def parse_world_coords(
    values: list[str],
    state: TuiState,
    *,
    mode: str,
) -> tuple[float, float, float] | tuple[int, int, int]:
    if len(values) != 3:
        raise ValueError("expected X Y Z")
    if any(value.startswith("~") for value in values):
        position = require_position(state)
    else:
        position = None
    coords = [
        parse_coordinate(value, base=None if position is None else position[index], mode=mode)
        for index, value in enumerate(values)
    ]
    if mode == "block":
        return int(coords[0]), int(coords[1]), int(coords[2])
    return float(coords[0]), float(coords[1]), float(coords[2])


def parse_coordinate(value: str, *, base: float | None, mode: str) -> float | int:
    if value.startswith("~"):
        if base is None:
            raise ValueError("relative coordinates require a known player position")
        suffix = value[1:]
        offset = 0.0 if suffix == "" else float(suffix)
        result = base + offset
    else:
        result = float(value)
    if mode == "block":
        return floor(result)
    if mode == "float":
        return result
    raise ValueError(f"unknown coordinate mode {mode!r}")


def require_position(state: TuiState) -> tuple[float, float, float]:
    with state.lock:
        position = state.position
    if position is None:
        raise ValueError("relative coordinates require a known player position")
    return position


def parse_chunk_coords(values: list[str], state: TuiState) -> tuple[int, int]:
    if len(values) != 2:
        raise ValueError("expected CHUNK_X CHUNK_Z")
    if any(value.startswith("~") for value in values):
        x, _y, z = require_position(state)
        base = (chunk_coord(floor(x)), chunk_coord(floor(z)))
    else:
        base = None
    coords = [
        parse_chunk_coordinate(value, base=None if base is None else base[index])
        for index, value in enumerate(values)
    ]
    return coords[0], coords[1]


def parse_chunk_coordinate(value: str, *, base: int | None) -> int:
    if value.startswith("~"):
        if base is None:
            raise ValueError("relative chunk coordinates require a known player position")
        suffix = value[1:]
        return base + (0 if suffix == "" else int(suffix))
    return int(value)


def parse_readnbt_args(args: list[str], state: TuiState) -> tuple[tuple[str, object], int]:
    if not args:
        raise ValueError("usage: /readnbt last [limit] | hotbar SLOT [limit] | tile X Y Z [limit]")
    target = args[0]
    if target == "last":
        if len(args) > 2:
            raise ValueError("usage: /readnbt last [limit]")
        limit = parse_nbt_limit(args[1:] if len(args) == 2 else [])
        return ("last", None), limit
    if target == "hotbar":
        if len(args) not in {2, 3}:
            raise ValueError("usage: /readnbt hotbar SLOT [limit]")
        slot = int(args[1])
        if slot < 0 or slot > 8:
            raise ValueError("hotbar slot must be between 0 and 8")
        limit = parse_nbt_limit(args[2:] if len(args) == 3 else [])
        return ("hotbar", slot), limit
    if target == "item":
        if len(args) not in {2, 3}:
            raise ValueError("usage: /readnbt item SLOT [limit]")
        slot = int(args[1])
        limit = parse_nbt_limit(args[2:] if len(args) == 3 else [])
        return ("item", (0, slot)), limit
    if target == "slot":
        if len(args) not in {3, 4}:
            raise ValueError("usage: /readnbt slot WINDOW_ID SLOT [limit]")
        window_id = int(args[1])
        slot = int(args[2])
        limit = parse_nbt_limit(args[3:] if len(args) == 4 else [])
        return ("item", (window_id, slot)), limit
    if target in {"tile", "block"}:
        if len(args) not in {4, 5}:
            raise ValueError(f"usage: /readnbt {target} X Y Z [limit]")
        position = parse_world_coords(args[1:4], state, mode="block")
        limit = parse_nbt_limit(args[4:] if len(args) == 5 else [])
        return ("tile", position), limit
    if target == "entity":
        if len(args) not in {2, 3}:
            raise ValueError("usage: /readnbt entity ENTITY_ID [limit]")
        entity_id = int(args[1])
        limit = parse_nbt_limit(args[2:] if len(args) == 3 else [])
        return ("entity", entity_id), limit
    raise ValueError(
        "usage: /readnbt last [limit] | hotbar SLOT [limit] | item SLOT [limit] | "
        "slot WINDOW SLOT [limit] | tile X Y Z [limit] | entity ID [limit]"
    )


def parse_nbt_limit(args: list[str]) -> int:
    if len(args) > 1:
        raise ValueError("expected optional line limit")
    limit = 40 if not args else int(args[0])
    if limit < 1 or limit > 200:
        raise ValueError("limit must be between 1 and 200")
    return limit


def parse_block_args(command: str, args: list[str], state: TuiState) -> tuple[int, int, int, Direction]:
    if len(args) not in {3, 4}:
        raise ValueError(f"usage: /{command} X Y Z [down|up|north|south|west|east]")
    x, y, z = parse_world_coords(args[:3], state, mode="block")
    face = parse_direction(args[3]) if len(args) == 4 else Direction.UP
    return x, y, z, face


def parse_direction(value: str) -> Direction:
    try:
        return Direction[value.upper()]
    except KeyError:
        try:
            return Direction(int(value))
        except ValueError as exc:
            raise ValueError("face must be down, up, north, south, west, east, or 0-5") from exc


def describe_chunk(client: MinecraftClient, state: TuiState, chunk_x: int, chunk_z: int) -> None:
    chunk = client.world.chunks.get((chunk_x, chunk_z))
    if chunk is None:
        state.add_log(f"chunk ({chunk_x}, {chunk_z}) is not loaded")
        return
    non_air = sum(section.non_air_block_count for section in chunk.sections.values())
    state.add_log(
        f"chunk ({chunk_x}, {chunk_z}) sections={len(chunk.sections)} "
        f"non_air={non_air} remainder={len(chunk.raw_remainder)}"
    )
    section_ids = ", ".join(str(y) for y in sorted(chunk.sections))
    state.add_log(f"sections: {section_ids or 'none'}")


def describe_block(client: MinecraftClient, state: TuiState, x: int, y: int, z: int) -> None:
    state_id = client.get_block(x, y, z)
    if state_id is None:
        state.add_log(f"block ({x}, {y}, {z}) is not cached")
        return
    state.add_log(format_block_line(client, (x, y, z), state_id))


def show_nearby_blocks(client: MinecraftClient, state: TuiState, radius: int, limit: int) -> None:
    blocks = client.get_nearby_blocks(radius=radius)
    state.add_log(f"nearby cached blocks radius={radius}: {len(blocks)}")
    for position, state_id in blocks[:limit]:
        state.add_log(format_block_line(client, position, state_id))
    if len(blocks) > limit:
        state.add_log(f"... {len(blocks) - limit} more blocks")


def find_blocks(
    client: MinecraftClient,
    state: TuiState,
    block: int | str,
    radius: int,
    limit: int,
) -> None:
    matches = client.find_blocks(block, radius=radius)
    state.add_log(f"matches for {block!r} radius={radius}: {len(matches)}")
    for position in matches[:limit]:
        state_id = client.get_block(*position)
        if state_id is None:
            state.add_log(f"{position}: no longer cached")
        else:
            state.add_log(format_block_line(client, position, state_id))
    if len(matches) > limit:
        state.add_log(f"... {len(matches) - limit} more matches")


def format_block_line(
    client: MinecraftClient,
    position: tuple[int, int, int],
    state_id: int,
) -> str:
    info = client.world.block_registry.by_state_id(state_id)
    if info is None:
        label = "unknown"
    else:
        label = f"minecraft:{info.name} ({info.display_name})"
    return f"block {position}: state={state_id} {label}"


def hotbar_slot_from_window_slot(window_id: int, slot: int) -> int | None:
    if window_id != 0:
        return None
    if 36 <= slot <= 44:
        return slot - 36
    if 0 <= slot <= 8:
        return slot
    return None


def show_hotbar(state: TuiState) -> None:
    with state.lock:
        selected_slot = state.selected_slot
        hotbar = dict(state.hotbar)
        window_zero = state.window_items.get(0)
    state.add_log("hotbar:")
    for slot in range(9):
        marker = "*" if slot == selected_slot else " "
        item = hotbar.get(slot)
        if item is None:
            state.add_log(f"{marker} {slot}: unknown")
        else:
            state.add_log(f"{marker} {slot}: {format_raw_item(item.raw_item)}")
    if not hotbar and window_zero is not None:
        state.add_log(
            "window 0 content was received, but per-slot item decoding is not available yet "
            f"(raw={len(window_zero)} bytes)"
        )


def show_items(state: TuiState, limit: int) -> None:
    with state.lock:
        items = sorted(state.items.items())
        windows = {window_id: len(raw) for window_id, raw in state.window_items.items()}
    state.add_log(f"cached item slots: {len(items)}")
    for (window_id, slot), item in items[:limit]:
        state.add_log(f"window={window_id} slot={slot}: {format_raw_item(item.raw_item)}")
    if len(items) > limit:
        state.add_log(f"... {len(items) - limit} more item slots")
    if windows:
        summary = ", ".join(f"{window_id}:{size}b" for window_id, size in sorted(windows.items()))
        state.add_log(f"raw window_items packets: {summary}")


def show_nbt(state: TuiState, target: tuple[str, object], limit: int) -> None:
    source_type, source_value = target
    with state.lock:
        if source_type == "last":
            cached = state.last_nbt
            raw = None if cached is None else cached.raw_nbt
            label = "last" if cached is None else cached.source
        elif source_type == "hotbar":
            item = state.hotbar.get(int(source_value))
            raw = None if item is None else item.raw_item
            label = f"hotbar {source_value}"
        elif source_type == "item":
            window_id, slot = source_value  # type: ignore[misc]
            item = state.items.get((int(window_id), int(slot)))
            raw = None if item is None else item.raw_item
            label = f"item window {window_id} slot {slot}"
        elif source_type == "entity":
            raw = state.entity_nbt.get(int(source_value))
            label = f"entity {source_value}"
        else:
            position = source_value
            raw = state.tile_nbt.get(position)  # type: ignore[arg-type]
            label = f"tile {position}"

    if raw is None:
        state.add_log(f"{label}: no cached raw data")
        if source_type == "tile":
            state.add_log("tile NBT only exists for block entities such as chests, signs, and furnaces")
        elif source_type in {"hotbar", "item"}:
            state.add_log("try /items or /hotbar first; some servers only sent a window_items packet so far")
        elif source_type == "entity":
            state.add_log("entity data comes from cached entity_metadata packets; full entity NBT is not sent live")
        return
    state.add_log(f"{label}: {len(raw)} bytes")
    for line in render_nbt_or_hex(raw, limit):
        state.add_log(line)


def format_raw_item(raw_item: bytes) -> str:
    if not raw_item:
        return "empty raw=0 bytes"
    return parse_item_stack(raw_item).summary()


def is_non_empty_raw_item(raw_item: bytes) -> bool:
    return not parse_item_stack(raw_item).is_empty


def render_nbt_or_hex(raw: bytes, limit: int) -> list[str]:
    if not raw:
        return ["empty"]
    external_lines = render_with_external_nbt_editor(raw)
    if external_lines is not None:
        if len(external_lines) > limit:
            return [*external_lines[:limit], f"... {len(external_lines) - limit} more lines"]
        return external_lines

    try:
        reader = NbtReader(raw)
        name, value = reader.read_named_root()
        lines = [f"fallback parser root={name!r}"]
        lines.extend(format_nbt_value(value))
        if reader.remaining():
            lines.append(f"... {reader.remaining()} trailing bytes")
    except ValueError as exc:
        external_error = NBT_EDITOR_ERROR or "external parser could not parse this byte stream"
        lines = [f"nbt parse failed: {external_error}; fallback: {exc}", f"hex: {raw[:128].hex(' ')}"]
        ascii_preview = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in raw[:128])
        lines.append(f"ascii: {ascii_preview}")
    if len(lines) > limit:
        return [*lines[:limit], f"... {len(lines) - limit} more lines"]
    return lines


def render_with_external_nbt_editor(raw: bytes) -> list[str] | None:
    editor = load_external_nbt_editor()
    if editor is None:
        return None

    for offset in candidate_nbt_offsets(raw):
        try:
            reader_cls = getattr(editor, "NBTReader")
            tag = reader_cls(raw[offset:]).read()
            snbt = tag.to_snbt()
        except Exception:
            continue

        prefix = "minecraft_nbt_editor"
        if offset:
            prefix += f" offset={offset}"
        lines = [f"{prefix}: parsed {len(raw) - offset} bytes"]
        lines.extend(snbt.splitlines() or [snbt])
        return lines
    return None


def load_external_nbt_editor() -> object | None:
    global NBT_EDITOR_ERROR, NBT_EDITOR_MODULE
    if NBT_EDITOR_MODULE is not None:
        return NBT_EDITOR_MODULE
    if NBT_EDITOR_ERROR is not None:
        return None
    if not NBT_EDITOR_PATH.exists():
        NBT_EDITOR_ERROR = f"{NBT_EDITOR_PATH} does not exist"
        return None

    try:
        spec = importlib.util.spec_from_file_location("minecraft_nbt_editor", NBT_EDITOR_PATH)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load spec for {NBT_EDITOR_PATH}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:
        NBT_EDITOR_ERROR = str(exc)
        return None

    NBT_EDITOR_MODULE = module
    return module


def candidate_nbt_offsets(raw: bytes) -> list[int]:
    offsets = [0]
    offsets.extend(index for index, value in enumerate(raw[:128]) if value == 10 and index != 0)
    return offsets


def format_nbt_value(value: object, *, indent: int = 0) -> list[str]:
    prefix = "  " * indent
    if isinstance(value, dict):
        lines: list[str] = []
        for key, child in value.items():
            if isinstance(child, dict):
                lines.append(f"{prefix}{key}: compound")
                lines.extend(format_nbt_value(child, indent=indent + 1))
            elif isinstance(child, list):
                lines.append(f"{prefix}{key}: list[{len(child)}]")
                lines.extend(format_nbt_sequence(child, indent=indent + 1))
            else:
                lines.append(f"{prefix}{key}: {child!r}")
        return lines or [f"{prefix}compound empty"]
    if isinstance(value, list):
        return format_nbt_sequence(value, indent=indent)
    return [f"{prefix}{value!r}"]


def format_nbt_sequence(values: list[object], *, indent: int) -> list[str]:
    prefix = "  " * indent
    lines = []
    for index, child in enumerate(values[:16]):
        if isinstance(child, (dict, list)):
            lines.append(f"{prefix}[{index}]")
            lines.extend(format_nbt_value(child, indent=indent + 1))
        else:
            lines.append(f"{prefix}[{index}] {child!r}")
    if len(values) > 16:
        lines.append(f"{prefix}... {len(values) - 16} more")
    return lines


class NbtReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def remaining(self) -> int:
        return len(self.data) - self.offset

    def read_named_root(self) -> tuple[str, object]:
        tag_id = self.read_u8()
        if tag_id == 0:
            return "", {}
        name = self.read_string()
        return name, self.read_payload(tag_id)

    def read_payload(self, tag_id: int) -> object:
        if tag_id == 0:
            return None
        if tag_id == 1:
            return self.read_i8()
        if tag_id == 2:
            return self.read_i16()
        if tag_id == 3:
            return self.read_i32()
        if tag_id == 4:
            return self.read_i64()
        if tag_id == 5:
            return self.read_f32()
        if tag_id == 6:
            return self.read_f64()
        if tag_id == 7:
            return list(self.read(self.read_i32()))
        if tag_id == 8:
            return self.read_string()
        if tag_id == 9:
            child_tag = self.read_u8()
            length = self.read_i32()
            if length < 0:
                raise ValueError("negative NBT list length")
            return [self.read_payload(child_tag) for _ in range(length)]
        if tag_id == 10:
            values: dict[str, object] = {}
            while True:
                child_tag = self.read_u8()
                if child_tag == 0:
                    return values
                name = self.read_string()
                values[name] = self.read_payload(child_tag)
        if tag_id == 11:
            length = self.read_i32()
            if length < 0:
                raise ValueError("negative NBT int array length")
            return [self.read_i32() for _ in range(length)]
        if tag_id == 12:
            length = self.read_i32()
            if length < 0:
                raise ValueError("negative NBT long array length")
            return [self.read_i64() for _ in range(length)]
        raise ValueError(f"unsupported NBT tag {tag_id}")

    def read(self, length: int) -> bytes:
        if length < 0 or self.offset + length > len(self.data):
            raise ValueError("unexpected end of NBT data")
        value = self.data[self.offset : self.offset + length]
        self.offset += length
        return value

    def read_u8(self) -> int:
        return self.read(1)[0]

    def read_i8(self) -> int:
        return struct.unpack(">b", self.read(1))[0]

    def read_i16(self) -> int:
        return struct.unpack(">h", self.read(2))[0]

    def read_i32(self) -> int:
        return struct.unpack(">i", self.read(4))[0]

    def read_i64(self) -> int:
        return struct.unpack(">q", self.read(8))[0]

    def read_f32(self) -> float:
        return struct.unpack(">f", self.read(4))[0]

    def read_f64(self) -> float:
        return struct.unpack(">d", self.read(8))[0]

    def read_string(self) -> str:
        length = self.read_i16()
        if length < 0:
            raise ValueError("negative NBT string length")
        return self.read(length).decode("utf-8")


def chunk_coord(value: int) -> int:
    return value // 16


def format_position(position: tuple[float, float, float] | None) -> str:
    if position is None:
        return "?"
    x, y, z = position
    return f"({x:.2f},{y:.2f},{z:.2f})"


def format_optional(value: object | None) -> str:
    return "?" if value is None else str(value)


def add_line(
    stdscr: curses.window,
    row: int,
    col: int,
    text: str,
    width: int,
    attrs: int = 0,
) -> None:
    if row < 0:
        return
    try:
        stdscr.addnstr(row, col, text, max(0, width - col - 1), attrs)
    except curses.error:
        pass


if __name__ == "__main__":
    main()
