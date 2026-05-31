"""High-level Minecraft client API."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import floor
import re
import time
from typing import Any, Callable

from pymcclient.auth import OfflineProfile
from pymcclient.blocks import BlockInfo
from pymcclient.connection import Connection
from pymcclient.entities import EntityTracker
from pymcclient.inventory import ARMOR_SLOTS_BY_NAME, InventorySlot, InventorySnapshot, InventoryView, PLAYER_INVENTORY_WINDOW_ID
from pymcclient.packets.configuration import (
    ClientSettings,
    ConfigDisconnect,
    CookieRequest,
    CookieResponse,
    KeepAlive as ConfigKeepAlive,
    Ping as ConfigPing,
    SelectKnownPacks,
)
from pymcclient.packets.handshaking import Handshake
from pymcclient.packets.login import (
    EncryptionRequest,
    LoginDisconnect,
    LoginStart,
    LoginSuccess,
    SetCompression,
)
from pymcclient.packets.play import (
    ArmAnimation,
    BlockChange,
    BlockDig,
    BlockPlace,
    ChatMessage,
    ChatCommand,
    ChangedSlot,
    ClientboundHeldItemSlot,
    ClientCommand,
    ClientCommandAction,
    ClickMode,
    CloseWindow,
    DigAction,
    Direction,
    EntityInteraction,
    EntityStatus,
    Hand,
    HashedSlot,
    HeldItemSlot,
    LoginPlay,
    MovementFlags,
    MapChunk,
    MultiBlockChange,
    OpenWindow,
    PlayKeepAlive,
    PlayPosition,
    ServerboundFlying,
    ServerboundLook,
    ServerboundPosition,
    ServerboundPositionLook,
    SetSlot,
    SetPlayerInventory,
    SyncEntityPosition,
    TileEntityData,
    Transfer,
    UseEntity,
    UseItem,
    UnloadChunk,
    UpdateHealth,
    WindowClick,
    WindowItems,
)
from pymcclient.packets.registry import PacketDirection, ProtocolState, RawPacket
from pymcclient.packets.status import Ping, StatusResponse
from pymcclient.protocol.constants import DEFAULT_SERVER_PORT
from pymcclient.world import WorldCache

EventHandler = Callable[[Any], None]

_PACKET_EVENT_ALIASES = {
    "ClientboundHeldItemSlot": "held_item_slot",
    "LoginPlay": "login",
    "PlayKeepAlive": "keep_alive",
    "PlayerInfoUpdate": "player_info",
    "PlayPosition": "position",
}


def _camel_to_snake(value: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower()


@dataclass(frozen=True, slots=True)
class StatusResult:
    status: dict[str, Any]
    latency_ms: float | None


@dataclass(slots=True)
class MinecraftClient:
    host: str
    port: int = DEFAULT_SERVER_PORT
    timeout: float = 10.0
    use_srv: bool = True
    debug: bool = False
    profile: OfflineProfile | None = None
    auto_respawn: bool = False
    connection: Connection = field(init=False)
    world: WorldCache = field(default_factory=WorldCache, init=False)
    position: tuple[float, float, float] | None = None
    server_position: tuple[float, float, float] | None = None
    last_move_sent_at: float = 0.0
    last_server_position_at: float = 0.0
    rotation: tuple[float, float] = (0.0, 0.0)
    on_ground: bool = True
    has_horizontal_collision: bool = False
    selected_hotbar_slot: int = 0
    health: float | None = None
    food: int | None = None
    food_saturation: float | None = None
    current_window_id: int | None = None
    current_window_state_id: int = 0
    window_slots: dict[int, bytes] = field(default_factory=dict)
    raw_window_items: bytes = b""
    inventory: InventorySnapshot = field(default_factory=InventorySnapshot, init=False)
    entities: EntityTracker = field(default_factory=EntityTracker, init=False)
    _sequence: int = 0
    _player_loaded_sent: bool = False
    _handlers: dict[str, list[EventHandler]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.connection = Connection(
            self.host,
            self.port,
            self.timeout,
            use_srv=self.use_srv,
            debug_callback=self._debug,
        )
        self.entities.attach(self)

    def close(self) -> None:
        self.connection.close()

    def on(self, event_name: str, handler: EventHandler) -> None:
        self._handlers.setdefault(event_name, []).append(handler)

    def emit(self, event_name: str, value: Any) -> None:
        for handler in self._handlers.get(event_name, []):
            handler(value)

    def status(self) -> StatusResult:
        """Query server list status and measure ping latency."""

        with Connection(
            self.host,
            self.port,
            self.timeout,
            use_srv=self.use_srv,
            debug_callback=self._debug,
        ) as conn:
            conn.send_named(
                "set_protocol",
                Handshake(self.host, self.port, next_state=1),
            )
            conn.state = ProtocolState.STATUS
            conn.send_named("ping_start")
            response = conn.read_named()
            if not isinstance(response, StatusResponse):
                raise RuntimeError(f"Expected status response, got {response!r}")

            nonce = time.time_ns()
            started = time.perf_counter()
            conn.send_named("ping", Ping(nonce))
            pong = conn.read_named()
            latency = None
            if isinstance(pong, Ping) and pong.time == nonce:
                latency = (time.perf_counter() - started) * 1000
            return StatusResult(status=response.data, latency_ms=latency)

    def connect(self, username: str | None = None) -> None:
        """Connect and run the offline-mode login/configuration path."""

        if self.profile is None:
            self.profile = OfflineProfile.from_username(username or "Player")
        self.connection.connect()
        self._send_handshake_and_login(next_state=2)
        self._run_login()
        self._run_configuration()

    def _send_handshake_and_login(self, *, next_state: int) -> None:
        self.connection.send_named(
            "set_protocol",
            Handshake(self.host, self.port, next_state=next_state),
        )
        self.connection.state = ProtocolState.LOGIN
        self.connection.send_named(
            "login_start",
            LoginStart(self.profile.username, self.profile.uuid),
        )

    def poll(self) -> Any:
        """Read and dispatch one packet in the current state."""

        packet = self.connection.read_named()
        self._handle_common_packet(packet)
        self.emit(type(packet).__name__, packet)
        for event_name in self._packet_event_names(packet):
            self.emit(event_name, packet)
        return packet

    def run_forever(self, *, stop_after: float | None = None) -> None:
        """Keep the client online by continuously polling server packets."""

        started = time.monotonic()
        while True:
            if stop_after is not None and time.monotonic() - started >= stop_after:
                return
            try:
                self.poll()
            except TimeoutError:
                # A quiet server may not send packets for longer than the socket timeout.
                continue

    def respawn(self) -> None:
        """Request respawn after dying in survival or adventure mode."""

        self._send_play(
            "client_command",
            ClientCommand(ClientCommandAction.PERFORM_RESPAWN),
        )

    def move_to(
        self,
        x: float,
        y: float,
        z: float,
        *,
        on_ground: bool = True,
        horizontal_collision: bool = False,
    ) -> None:
        """Send an absolute player position update."""

        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("position", ServerboundPosition(x, y, z, flags))
        self._set_movement_state((x, y, z), self.rotation, flags)

    def look(
        self,
        yaw: float,
        pitch: float,
        *,
        on_ground: bool = True,
        horizontal_collision: bool = False,
    ) -> None:
        """Send a player rotation update."""

        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("look", ServerboundLook(yaw, pitch, flags))
        self._set_movement_state(self.position, (yaw, pitch), flags)

    def move_and_look(
        self,
        x: float,
        y: float,
        z: float,
        yaw: float,
        pitch: float,
        *,
        on_ground: bool = True,
        horizontal_collision: bool = False,
    ) -> None:
        """Send an absolute position and rotation update."""

        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("position_look", ServerboundPositionLook(x, y, z, yaw, pitch, flags))
        self._set_movement_state((x, y, z), (yaw, pitch), flags)

    def flying(
        self,
        *,
        on_ground: bool = True,
        horizontal_collision: bool = False,
    ) -> None:
        """Send a movement flags-only update."""

        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("flying", ServerboundFlying(flags))
        self._set_movement_state(self.position, self.rotation, flags)

    def chat(self, message: str) -> None:
        """Send an unsigned chat message."""

        self._send_play(
            "chat_message",
            ChatMessage(message=message, timestamp=int(time.time() * 1000)),
        )

    def command(self, command: str) -> None:
        """Run a server command without a leading slash."""

        self._send_play("chat_command", ChatCommand(command.lstrip("/")))

    def close_window(self, window_id: int = 0) -> None:
        """Close an open container window. Window 0 is the player inventory."""

        self._send_play("close_window", CloseWindow(window_id))

    def close_container(self, window_id: int = 0) -> None:
        """Alias for closing a container window."""

        self.close_window(window_id)

    def view_inventory(self) -> InventorySnapshot:
        """Return the local cached inventory/window snapshot."""

        return self.inventory

    def open_inventory(self) -> InventorySnapshot:
        """Return cached inventory data; this client has no graphical inventory UI."""

        return self.view_inventory()

    def get_inventory_view(self) -> InventoryView:
        """Return a mcclient-style split view of container, inventory, and hotbar."""

        return self.inventory.view()

    def get_inventory_slots(self, window_id: int = 0) -> dict[int, InventorySlot]:
        return self.inventory.get_inventory_slots(window_id)

    def get_open_window_slots(self) -> dict[int, InventorySlot]:
        return self.inventory.get_open_window_slots()

    def get_hotbar(self) -> dict[int, InventorySlot]:
        return self.inventory.get_hotbar()

    def get_hotbar_slot(self, slot: int) -> InventorySlot | None:
        return self.inventory.get_hotbar_slot(slot)

    def get_selected_item(self) -> InventorySlot | None:
        return self.inventory.get_selected_item()

    def get_offhand(self) -> InventorySlot | None:
        return self.inventory.get_offhand()

    def list_inventory_items(self, window_id: int = PLAYER_INVENTORY_WINDOW_ID) -> list[InventorySlot]:
        """Return all known non-empty inventory slots for a window."""

        if window_id == PLAYER_INVENTORY_WINDOW_ID:
            return self.get_inventory_view().non_empty_items()
        return list(self.inventory.non_empty_slots(window_id).values())

    def click_window_slot(
        self,
        slot: int,
        *,
        window_id: int | None = None,
        state_id: int | None = None,
        button: int = 0,
        mode: ClickMode | int = ClickMode.PICKUP,
        changed_slots: list[ChangedSlot] | None = None,
        carried_item: HashedSlot | None = None,
    ) -> None:
        """Click a slot in an open container window."""

        resolved_window_id = self._resolve_window_id(window_id)
        resolved_state_id = self.current_window_state_id if state_id is None else state_id
        self._send_play(
            "window_click",
            WindowClick(
                window_id=resolved_window_id,
                state_id=resolved_state_id,
                slot=slot,
                mouse_button=button,
                mode=ClickMode(mode),
                changed_slots=changed_slots or [],
                cursor_item=carried_item,
            ),
        )

    def click_container_slot(self, slot: int, **kwargs: Any) -> None:
        """Alias for clicking a slot in a container."""

        self.click_window_slot(slot, **kwargs)

    def click_menu_slot(self, slot: int) -> None:
        """Click a server menu slot using the current window and empty item changes."""

        self.click_window_slot(slot)

    def move_slot(
        self,
        source_slot: int,
        target_slot: int,
        *,
        window_id: int | None = None,
    ) -> None:
        """Move an item by picking up the source slot and placing it in the target slot."""

        self.click_window_slot(source_slot, window_id=window_id)
        self.click_window_slot(target_slot, window_id=window_id)

    def quick_move_slot(self, slot: int, *, window_id: int | None = None) -> None:
        """Shift-click a slot between the open container and player inventory."""

        self.click_window_slot(slot, window_id=window_id, mode=ClickMode.QUICK_MOVE)

    def swap_with_hotbar(
        self,
        slot: int,
        hotbar_slot: int,
        *,
        window_id: int | None = None,
    ) -> None:
        """Swap an open-window slot with a hotbar slot using number-key semantics."""

        if not 0 <= hotbar_slot <= 8:
            raise ValueError("hotbar_slot must be between 0 and 8")
        self.click_window_slot(slot, window_id=window_id, button=hotbar_slot, mode=ClickMode.SWAP)

    def move_inventory_slot_to_hotbar(self, source_slot: int, hotbar_slot: int) -> None:
        """Swap a player inventory slot into a hotbar slot using number-key semantics."""

        if not 0 <= hotbar_slot <= 8:
            raise ValueError("hotbar_slot must be between 0 and 8")
        self.swap_with_hotbar(source_slot, hotbar_slot, window_id=PLAYER_INVENTORY_WINDOW_ID)

    def move_item_to_hotbar(self, item_id: int, hotbar_slot: int) -> int:
        """Move the first matching cached item id into a hotbar slot.

        Returns the source window slot used.
        """

        if not 0 <= hotbar_slot <= 8:
            raise ValueError("hotbar_slot must be between 0 and 8")
        target_window_slot = 36 + hotbar_slot
        candidates = [
            slot
            for slot in self.inventory.find_item_slots(item_id, PLAYER_INVENTORY_WINDOW_ID)
            if slot.slot != target_window_slot and not (0 <= slot.slot <= 8)
        ]
        if not candidates:
            raise ValueError(f"item_id {item_id} is not present outside hotbar slot {hotbar_slot}")
        source_slot = candidates[0].slot
        self.move_inventory_slot_to_hotbar(source_slot, hotbar_slot)
        return source_slot

    def find_inventory_item_slot(self, item: int | str) -> int:
        """Return the first player inventory slot matching a numeric or namespaced item id."""

        if isinstance(item, int) or (isinstance(item, str) and item.isdigit()):
            candidates = self.inventory.find_item_slots(int(item), PLAYER_INVENTORY_WINDOW_ID)
        else:
            candidates = self.inventory.find_item_slots_by_name(str(item), PLAYER_INVENTORY_WINDOW_ID)
        if not candidates:
            raise ValueError(f"item {item!r} is not present in known inventory/hotbar slots")
        return candidates[0].slot

    def equip_armor_slot(self, source_slot: int | str, armor: str | int | None = None) -> int:
        """Equip an armor item from a player inventory slot.

        Minecraft 1.21.11 tracks equipment through EquipmentSlot/EntityEquipment,
        so armor is equipped by using the item in hand. If the source is not
        already on the hotbar, it is swapped into a hotbar slot first.

        Returns the source window slot clicked.
        """

        if armor is not None:
            normalized = str(armor).lower()
            legacy_slot_targets = {str(slot) for slot in ARMOR_SLOTS_BY_NAME.values()}
            if normalized not in ARMOR_SLOTS_BY_NAME and normalized not in legacy_slot_targets:
                raise ValueError("armor must be helmet, chestplate, leggings, boots, or legacy slot 5-8")
        if isinstance(source_slot, str) and not source_slot.lstrip("-").isdigit():
            source_slot = self.find_inventory_item_slot(source_slot)
        else:
            source_slot = int(source_slot)
        if 36 <= source_slot <= 44:
            hotbar_slot = source_slot - 36
        else:
            hotbar_slot = self._preferred_hotbar_slot_for_swap()
            self.swap_with_hotbar(source_slot, hotbar_slot, window_id=PLAYER_INVENTORY_WINDOW_ID)
        self.select_hotbar_slot(hotbar_slot)
        self.use_item()
        return source_slot

    def _preferred_hotbar_slot_for_swap(self) -> int:
        for hotbar_slot in range(9):
            slot = self.get_hotbar_slot(hotbar_slot)
            if slot is None or slot.is_empty:
                return hotbar_slot
        return self.selected_hotbar_slot

    def drop_window_slot(
        self,
        slot: int,
        *,
        window_id: int | None = None,
        entire_stack: bool = False,
    ) -> None:
        """Drop one item or the whole stack from a window slot."""

        self.click_window_slot(
            slot,
            window_id=window_id,
            button=1 if entire_stack else 0,
            mode=ClickMode.THROW,
        )

    def attack(self, entity_id: int, *, sneaking: bool = False, swing: bool = True) -> None:
        """Attack an entity by runtime entity id."""

        self._send_play(
            "use_entity",
            UseEntity(entity_id, EntityInteraction.ATTACK, sneaking=sneaking),
        )
        if swing:
            self.swing()

    def interact_entity(
        self,
        entity_id: int,
        *,
        hand: Hand | int = Hand.MAIN,
        sneaking: bool = False,
    ) -> None:
        """Right-click an entity."""

        self._send_play(
            "use_entity",
            UseEntity(entity_id, EntityInteraction.INTERACT, sneaking=sneaking, hand=Hand(hand)),
        )

    def interact_entity_at(
        self,
        entity_id: int,
        x: float,
        y: float,
        z: float,
        *,
        hand: Hand | int = Hand.MAIN,
        sneaking: bool = False,
    ) -> None:
        """Right-click an entity at a hit vector relative to the entity."""

        self._send_play(
            "use_entity",
            UseEntity(
                entity_id,
                EntityInteraction.INTERACT_AT,
                sneaking=sneaking,
                hand=Hand(hand),
                x=x,
                y=y,
                z=z,
            ),
        )

    def use_block(
        self,
        x: int,
        y: int,
        z: int,
        *,
        face: Direction | int = Direction.UP,
        hand: Hand | int = Hand.MAIN,
        cursor: tuple[float, float, float] = (0.5, 0.5, 0.5),
        inside_block: bool = False,
        world_border_hit: bool = False,
    ) -> None:
        """Use the item in hand on a block position."""

        self._send_play(
            "block_place",
            BlockPlace(
                hand=Hand(hand),
                location=(x, y, z),
                direction=Direction(face),
                cursor=cursor,
                inside_block=inside_block,
                world_border_hit=world_border_hit,
                sequence=self._next_sequence(),
            ),
        )

    def use_item(self, *, hand: Hand | int = Hand.MAIN) -> None:
        """Use the currently held item in air."""

        yaw, pitch = self.rotation
        self._send_play("use_item", UseItem(Hand(hand), self._next_sequence(), yaw, pitch))

    def use_item_once(self, *, hand: Hand | int = Hand.MAIN) -> None:
        """Use an instant item such as wind charge, snowball, egg, or ender pearl."""

        self.use_item(hand=hand)

    def throw_held_item(self, *, hand: Hand | int = Hand.MAIN) -> None:
        """Alias for one-shot throwable items, including wind charge."""

        self.use_item_once(hand=hand)

    def start_using_item(self, *, hand: Hand | int = Hand.MAIN) -> None:
        """Start using the held item without releasing it."""

        self.use_item(hand=hand)

    def use_item_for(
        self,
        *,
        ticks: int | None = None,
        seconds: float | None = None,
        hand: Hand | int = Hand.MAIN,
        release: bool = True,
        poll: bool = True,
    ) -> None:
        """Use an item for a duration, optionally sending release afterward.

        Charged items such as bows, crossbows, tridents, and spears generally
        want `release=True`. Continuous-use items such as shields can set
        `release=False` if the caller wants to keep holding use.
        """

        duration = self._duration_from_ticks_or_seconds(ticks=ticks, seconds=seconds)
        self.start_using_item(hand=hand)
        if poll:
            self.run_forever(stop_after=duration)
        elif duration > 0:
            time.sleep(duration)
        if release:
            self.release_use_item()

    def hold_item_use(
        self,
        *,
        ticks: int | None = None,
        seconds: float | None = None,
        hand: Hand | int = Hand.MAIN,
    ) -> None:
        """Hold use for items like shields, food, potions, or milk buckets."""

        self.use_item_for(ticks=ticks, seconds=seconds, hand=hand, release=False)

    def charge_item(
        self,
        *,
        ticks: int = 20,
        hand: Hand | int = Hand.MAIN,
    ) -> None:
        """Charge and release the held item, for bows, tridents, or spears."""

        self.use_item_for(ticks=ticks, hand=hand, release=True)

    def use_held_item_on_block(
        self,
        x: int,
        y: int,
        z: int,
        *,
        face: Direction | int = Direction.UP,
        hand: Hand | int = Hand.MAIN,
        cursor: tuple[float, float, float] = (0.5, 0.5, 0.5),
        inside_block: bool = False,
        world_border_hit: bool = False,
    ) -> None:
        """Alias for tools, boats, minecarts, spawn eggs, and block-use items."""

        self.use_block(
            x,
            y,
            z,
            face=face,
            hand=hand,
            cursor=cursor,
            inside_block=inside_block,
            world_border_hit=world_border_hit,
        )

    def drop_item(self) -> None:
        """Drop one item from the selected stack."""

        self._player_action(DigAction.DROP_ITEM)

    def drop_stack(self) -> None:
        """Drop the whole selected stack."""

        self._player_action(DigAction.DROP_ALL_ITEMS)

    def release_use_item(self) -> None:
        """Release a charged item such as a bow or spear."""

        self._player_action(DigAction.RELEASE_USE_ITEM)

    def swap_offhand(self) -> None:
        """Swap selected item with the offhand slot."""

        self._player_action(DigAction.SWAP_ITEM_WITH_OFFHAND)

    def start_digging(
        self,
        x: int,
        y: int,
        z: int,
        *,
        face: Direction | int = Direction.UP,
    ) -> None:
        self._player_action(DigAction.START_DESTROY_BLOCK, (x, y, z), Direction(face))

    def abort_digging(
        self,
        x: int,
        y: int,
        z: int,
        *,
        face: Direction | int = Direction.UP,
    ) -> None:
        self._player_action(DigAction.ABORT_DESTROY_BLOCK, (x, y, z), Direction(face))

    def stop_digging(
        self,
        x: int,
        y: int,
        z: int,
        *,
        face: Direction | int = Direction.UP,
    ) -> None:
        self._player_action(DigAction.STOP_DESTROY_BLOCK, (x, y, z), Direction(face))

    def select_hotbar_slot(self, slot: int) -> None:
        """Select a hotbar slot from 0 to 8."""

        if not 0 <= slot <= 8:
            raise ValueError("slot must be between 0 and 8")
        self._send_play("held_item_slot", HeldItemSlot(slot))
        self.selected_hotbar_slot = slot
        self.inventory.set_selected_hotbar_slot(slot)

    def swing(self, hand: Hand | int = Hand.MAIN) -> None:
        """Play the hand swing animation."""

        self._send_play("arm_animation", ArmAnimation(Hand(hand)))

    def get_block(self, x: int, y: int, z: int) -> int | None:
        """Return the cached block state id at a world position."""

        return self.world.get_block(x, y, z)

    def get_block_info(self, x: int, y: int, z: int) -> BlockInfo | None:
        """Return block metadata for the cached block at a world position."""

        return self.world.get_block_info(x, y, z)

    def get_block_under_player(self) -> int | None:
        """Return the cached block state id directly below the player."""

        if self.position is None:
            return None
        x, y, z = self.position
        return self.get_block(floor(x), floor(y) - 1, floor(z))

    def find_blocks(self, block: int | str, *, radius: int = 8) -> list[tuple[int, int, int]]:
        """Find cached blocks by state id or name near the player when possible."""

        origin = None
        if self.position is not None:
            x, y, z = self.position
            origin = (floor(x), floor(y), floor(z))
        return self.world.find_blocks(block, origin=origin, radius=radius if origin is not None else None)

    def get_nearby_blocks(
        self,
        *,
        radius: int = 4,
    ) -> list[tuple[tuple[int, int, int], int]]:
        """Return cached block positions and state ids around the player."""

        if self.position is None:
            return []
        x, y, z = self.position
        return list(self.world.get_nearby_blocks(floor(x), floor(y), floor(z), radius=radius))

    def is_chunk_loaded(self, chunk_x: int, chunk_z: int) -> bool:
        return self.world.is_chunk_loaded(chunk_x, chunk_z)

    def _run_login(self) -> None:
        while self.connection.state == ProtocolState.LOGIN:
            packet = self.connection.read_named()
            if isinstance(packet, SetCompression):
                self.connection.enable_compression(packet.threshold)
                continue
            if isinstance(packet, LoginSuccess):
                self.emit("login_success", packet)
                self.connection.send_named("login_acknowledged")
                self.connection.state = ProtocolState.CONFIGURATION
                self.connection.send_named("settings", ClientSettings())
                return
            if isinstance(packet, LoginDisconnect):
                raise RuntimeError(f"Login disconnected: {packet.reason}")
            if isinstance(packet, EncryptionRequest):
                raise NotImplementedError(
                    "Online-mode encryption is not implemented yet; use an offline-mode server."
                )
            self.emit("login_packet", packet)

    def _run_configuration(self) -> None:
        while self.connection.state == ProtocolState.CONFIGURATION:
            packet = self.connection.read_named()
            if isinstance(packet, ConfigKeepAlive):
                self.connection.send_named("keep_alive", packet)
                continue
            if isinstance(packet, ConfigPing):
                self.connection.send_named("pong", packet)
                continue
            if isinstance(packet, SelectKnownPacks):
                self.connection.send_named("select_known_packs", SelectKnownPacks([]))
                continue
            if isinstance(packet, CookieRequest):
                self.connection.send_named("cookie_response", CookieResponse(packet.key))
                continue
            if isinstance(packet, Transfer):
                self._follow_transfer(packet)
                return
            if isinstance(packet, ConfigDisconnect):
                raise RuntimeError(f"Configuration disconnected: {packet.reason!r}")
            if packet is None:
                self.connection.send_named("finish_configuration")
                self.connection.state = ProtocolState.PLAY
                self.emit("play_ready", None)
                return
            self.emit("configuration_packet", packet)

    def _handle_common_packet(self, packet: Any) -> None:
        if isinstance(packet, PlayKeepAlive):
            self.connection.send_named("keep_alive", packet)
        elif isinstance(packet, LoginPlay):
            self._reset_play_session_state()
            self.emit("server_switch", packet)
        elif isinstance(packet, PlayPosition):
            self.position = (packet.x, packet.y, packet.z)
            self.server_position = self.position
            self.last_server_position_at = time.monotonic()
            self.rotation = (packet.yaw, packet.pitch)
            packet_id, payload = self.connection.registry.encode(
                ProtocolState.PLAY,
                PacketDirection.TO_SERVER,
                "teleport_confirm",
                packet.teleport_id,
            )
            self.connection.send_packet(packet_id, payload)
            if not self._player_loaded_sent:
                self.connection.send_named("player_loaded")
                self._player_loaded_sent = True
        elif isinstance(packet, UpdateHealth):
            self.health = packet.health
            self.food = packet.food
            self.food_saturation = packet.food_saturation
            if self.auto_respawn and packet.health <= 0:
                self.respawn()
        elif isinstance(packet, ClientboundHeldItemSlot):
            self.selected_hotbar_slot = packet.slot
            self.inventory.set_selected_hotbar_slot(packet.slot)
        elif isinstance(packet, SetPlayerInventory):
            self.inventory.update_player_inventory_slot(packet.slot, packet.raw_item)
        elif isinstance(packet, OpenWindow):
            self.current_window_id = packet.window_id
            self.current_window_state_id = 0
            self.window_slots.clear()
            self.raw_window_items = b""
            self.inventory.open_window(packet.window_id)
            self.emit("window_opened", packet)
        elif isinstance(packet, WindowItems):
            if packet.window_id == 0:
                self.current_window_state_id = packet.state_id
            else:
                self.current_window_id = packet.window_id
                self.current_window_state_id = packet.state_id
            self.raw_window_items = packet.raw_items
            self.inventory.update_window_items(packet.window_id, packet.state_id, packet.raw_items)
            self.emit("window_items", packet)
        elif isinstance(packet, SetSlot):
            if packet.window_id == 0:
                self.current_window_state_id = packet.state_id
                self.inventory.update_slot(packet.window_id, packet.state_id, packet.slot, packet.raw_item)
            elif packet.window_id == -2:
                self.inventory.update_slot(0, self.current_window_state_id, packet.slot, packet.raw_item)
            elif packet.window_id > 0:
                self.current_window_id = packet.window_id
                self.current_window_state_id = packet.state_id
                self.window_slots[packet.slot] = packet.raw_item
                self.inventory.update_slot(packet.window_id, packet.state_id, packet.slot, packet.raw_item)
            self.emit("slot_updated", packet)
        elif isinstance(packet, CloseWindow):
            if self.current_window_id in {None, packet.window_id} or packet.window_id == 0:
                self.current_window_id = None
                self.current_window_state_id = 0
                self.window_slots.clear()
                self.raw_window_items = b""
            self.inventory.close_window(packet.window_id)
            self.emit("window_closed", packet)
        elif isinstance(packet, Transfer):
            self._follow_transfer(packet)
        elif isinstance(packet, RawPacket) and packet.name == "start_configuration":
            self._start_configuration_from_play()
        elif isinstance(packet, MapChunk):
            chunk = self.world.load_chunk(
                packet.chunk_x,
                packet.chunk_z,
                packet.chunk_data,
                heightmaps=packet.heightmaps,
                block_entities=packet.block_entities,
                raw_tail=packet.raw_tail,
                raw_light_data=packet.raw_light_data,
            )
            self.emit("chunk_loaded", chunk)
        elif isinstance(packet, BlockChange):
            x, y, z = packet.location
            self.world.set_block(x, y, z, packet.block_state_id)
            self.emit("block_updated", {"position": packet.location, "block_state_id": packet.block_state_id})
        elif isinstance(packet, MultiBlockChange):
            updates = []
            section_x, section_y, section_z = packet.section
            for record in packet.records:
                position = (
                    section_x * 16 + record.x,
                    section_y * 16 + record.y,
                    section_z * 16 + record.z,
                )
                self.world.set_block(*position, record.block_state_id)
                updates.append({"position": position, "block_state_id": record.block_state_id})
            self.emit("blocks_updated", updates)
        elif isinstance(packet, UnloadChunk):
            chunk = self.world.unload_chunk(packet.chunk_x, packet.chunk_z)
            self.emit("chunk_unloaded", {"chunk_x": packet.chunk_x, "chunk_z": packet.chunk_z, "chunk": chunk})
        elif isinstance(packet, TileEntityData):
            x, y, z = packet.location
            entity = self.world.set_block_entity(x, y, z, packet.action, packet.raw_nbt)
            self.emit("block_entity_updated", entity)

    def _packet_event_names(self, packet: Any) -> list[str]:
        if isinstance(packet, RawPacket):
            return [packet.name]
        class_name = type(packet).__name__
        event_name = _PACKET_EVENT_ALIASES.get(class_name, _camel_to_snake(class_name))
        return [] if event_name == class_name else [event_name]

    def _send_play(self, name: str, value: Any = None) -> None:
        if self.connection.state != ProtocolState.PLAY:
            raise RuntimeError(f"Cannot send play packet {name!r} while in {self.connection.state.value}")
        self.connection.send_named(name, value)

    def _start_configuration_from_play(self) -> None:
        self.emit("configuration_started", None)
        self.connection.send_named("configuration_acknowledged")
        self.connection.state = ProtocolState.CONFIGURATION
        self._run_configuration()

    def _debug(self, message: str) -> None:
        self.emit("debug", message)
        if self.debug:
            print(f"[pymcclient] {message}")

    def _resolve_window_id(self, window_id: int | None) -> int:
        if window_id is not None:
            return window_id
        if self.current_window_id is None:
            raise RuntimeError("No open container window is tracked")
        return self.current_window_id

    def _follow_transfer(self, packet: Transfer) -> None:
        self.emit("transfer", packet)
        self.close()
        self.host = packet.host
        self.port = packet.port
        self.connection = Connection(
            self.host,
            self.port,
            self.timeout,
            use_srv=self.use_srv,
            debug_callback=self._debug,
        )
        self.current_window_id = None
        self.current_window_state_id = 0
        self.window_slots.clear()
        self.raw_window_items = b""
        self.inventory.reset()
        self.connection.connect()
        self._send_handshake_and_login(next_state=3)
        self._run_login()
        self._run_configuration()

    def _reset_play_session_state(self) -> None:
        self.world.chunks.clear()
        self.current_window_id = None
        self.current_window_state_id = 0
        self.window_slots.clear()
        self.raw_window_items = b""
        self.inventory.reset()
        self.position = None
        self.server_position = None
        self.last_move_sent_at = 0.0
        self.last_server_position_at = 0.0
        self._player_loaded_sent = False

    def _set_movement_state(
        self,
        position: tuple[float, float, float] | None,
        rotation: tuple[float, float],
        flags: MovementFlags,
    ) -> None:
        self.position = position
        self.last_move_sent_at = time.monotonic()
        self.rotation = rotation
        self.on_ground = flags.on_ground
        self.has_horizontal_collision = flags.has_horizontal_collision

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    @staticmethod
    def _duration_from_ticks_or_seconds(
        *,
        ticks: int | None,
        seconds: float | None,
    ) -> float:
        if ticks is not None and seconds is not None:
            raise ValueError("Pass either ticks or seconds, not both")
        if ticks is not None:
            if ticks < 0:
                raise ValueError("ticks must be non-negative")
            return ticks / 20
        if seconds is not None:
            if seconds < 0:
                raise ValueError("seconds must be non-negative")
            return seconds
        return 0

    def _player_action(
        self,
        action: DigAction,
        location: tuple[int, int, int] = (0, 0, 0),
        face: Direction = Direction.DOWN,
    ) -> None:
        self._send_play(
            "block_dig",
            BlockDig(action, location=location, face=face, sequence=self._next_sequence()),
        )
