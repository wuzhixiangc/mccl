"""Packet-level proxy primitives and decrypted MITM scaffolding."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from math import floor
import select
import socket
import threading
import time
from typing import Any, Callable

from pymcclient.blocks import BlockInfo
from pymcclient.inventory import InventorySlot, InventorySnapshot, PLAYER_INVENTORY_WINDOW_ID
from pymcclient.packets.all import create_default_registry
from pymcclient.packets.handshaking import Handshake
from pymcclient.packets.login import SetCompression
from pymcclient.packets.play import (
    ArmAnimation,
    BlockChange,
    BlockDig,
    BlockPlace,
    ChatCommand,
    ChatMessage,
    ChangedSlot,
    ClientboundHeldItemSlot,
    ClientCommand,
    ClientCommandAction,
    ClickMode,
    CloseWindow,
    DigAction,
    Direction,
    EntityInteraction,
    Hand,
    HashedSlot,
    HeldItemSlot,
    LoginPlay,
    MapChunk,
    MovementFlags,
    MultiBlockChange,
    OpenWindow,
    PlayPosition,
    ServerboundFlying,
    ServerboundLook,
    ServerboundPosition,
    ServerboundPositionLook,
    SetSlot,
    SetPlayerInventory,
    TileEntityData,
    Transfer,
    UnloadChunk,
    UpdateHealth,
    UseEntity,
    UseItem,
    WindowClick,
    WindowItems,
)
from pymcclient.packets.registry import PacketDirection, PacketRegistry, ProtocolState, RawPacket
from pymcclient.protocol.constants import DEFAULT_SERVER_PORT, MAX_PACKET_LENGTH
from pymcclient.protocol.framing import PacketFrame, PacketFramer
from pymcclient.protocol.types import ProtocolError, decode_varint_from
from pymcclient.srv import resolve_minecraft_address
from pymcclient.world import WorldCache


class MitmDirection(str, Enum):
    CLIENT_TO_SERVER = "client_to_server"
    SERVER_TO_CLIENT = "server_to_client"

    def packet_direction(self) -> PacketDirection:
        return (
            PacketDirection.TO_SERVER
            if self == MitmDirection.CLIENT_TO_SERVER
            else PacketDirection.TO_CLIENT
        )


@dataclass(frozen=True, slots=True)
class MitmRawPacket:
    packet_id: int
    payload: bytes


@dataclass(slots=True)
class MitmPacketEvent:
    direction: MitmDirection
    state: ProtocolState
    packet_id: int
    payload: bytes
    decoded: Any
    name: str
    context: MitmConnectionContext | None = None

    def as_raw(self) -> MitmRawPacket:
        return MitmRawPacket(self.packet_id, self.payload)


@dataclass(slots=True)
class MitmConnectionContext:
    id: int
    client_address: tuple[str, int]
    remote_address: tuple[str, int]
    connected_at: float = field(default_factory=time.time)
    client_state: ProtocolState = ProtocolState.HANDSHAKING
    server_state: ProtocolState = ProtocolState.HANDSHAKING
    bytes_from_client: int = 0
    bytes_from_server: int = 0
    packets_from_client: int = 0
    packets_from_server: int = 0
    closed_at: float | None = None
    error: BaseException | None = None
    transfer_target: tuple[str, int] | None = None
    transfer_public_address: tuple[str, int] | None = None
    transfer_intent: bool = False
    last_packets: list[MitmTraceEvent] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class MitmTraceEvent:
    direction: MitmDirection
    state: ProtocolState
    packet_id: int
    name: str
    payload_length: int
    raw_frame_length: int
    modified: bool
    forwarded: bool


@dataclass(slots=True)
class MitmActiveSession:
    context: MitmConnectionContext
    server_socket: Any
    server_write_framer: PacketFramer
    registry: PacketRegistry
    state: ProtocolState = ProtocolState.PLAY
    world: WorldCache = field(default_factory=WorldCache)
    position: tuple[float, float, float] | None = None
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
    inventory: InventorySnapshot = field(default_factory=InventorySnapshot)
    sequence: int = 0

    def send_named(self, name: str, value: Any = None) -> None:
        if self.state != ProtocolState.PLAY:
            raise RuntimeError(f"Cannot inject play packet {name!r} while in {self.state.value}")
        packet_id, payload = self.registry.encode(
            ProtocolState.PLAY,
            PacketDirection.TO_SERVER,
            name,
            value,
        )
        self.server_socket.sendall(self.server_write_framer.encode(packet_id, payload))

    def next_sequence(self) -> int:
        self.sequence += 1
        return self.sequence


PacketCallback = Callable[[MitmPacketEvent], MitmPacketEvent | MitmRawPacket | Any | bytes | None]
EventCallback = Callable[[MitmConnectionContext], None]


@dataclass(slots=True)
class PacketCallbackRouter:
    _client_id_callbacks: dict[int, list[PacketCallback]] = field(default_factory=dict)
    _server_id_callbacks: dict[int, list[PacketCallback]] = field(default_factory=dict)
    _client_name_callbacks: dict[str, list[PacketCallback]] = field(default_factory=dict)
    _server_name_callbacks: dict[str, list[PacketCallback]] = field(default_factory=dict)

    def on_client_packet_id(self, packet_id: int, callback: PacketCallback) -> None:
        self._client_id_callbacks.setdefault(packet_id, []).append(callback)

    def on_server_packet_id(self, packet_id: int, callback: PacketCallback) -> None:
        self._server_id_callbacks.setdefault(packet_id, []).append(callback)

    def on_client_packet(self, name: str, callback: PacketCallback) -> None:
        self._client_name_callbacks.setdefault(name, []).append(callback)

    def on_server_packet(self, name: str, callback: PacketCallback) -> None:
        self._server_name_callbacks.setdefault(name, []).append(callback)

    def dispatch(self, event: MitmPacketEvent) -> MitmPacketEvent | MitmRawPacket | Any | bytes | None:
        current: MitmPacketEvent | MitmRawPacket | Any | bytes | None = event
        for callback in self._callbacks_for(event):
            if current is None:
                return None
            callback_event = current if isinstance(current, MitmPacketEvent) else event
            current = callback(callback_event)
        return current

    def has_callbacks_for(self, event: MitmPacketEvent) -> bool:
        return bool(self._callbacks_for(event))

    def _callbacks_for(self, event: MitmPacketEvent) -> list[PacketCallback]:
        if event.direction == MitmDirection.CLIENT_TO_SERVER:
            return [
                *self._client_id_callbacks.get(event.packet_id, []),
                *self._client_name_callbacks.get(event.name, []),
            ]
        return [
            *self._server_id_callbacks.get(event.packet_id, []),
            *self._server_name_callbacks.get(event.name, []),
        ]


@dataclass(slots=True)
class DecryptedPacketBridge:
    """Decode, dispatch, and re-encode decrypted Minecraft packet frames."""

    registry: PacketRegistry = field(default_factory=create_default_registry)
    callbacks: PacketCallbackRouter = field(default_factory=PacketCallbackRouter)

    def process(
        self,
        frame: PacketFrame,
        *,
        direction: MitmDirection,
        state: ProtocolState,
        context: MitmConnectionContext | None = None,
    ) -> MitmRawPacket | None:
        packet, _modified, _event = self.process_with_status(
            frame,
            direction=direction,
            state=state,
            context=context,
        )
        return packet

    def process_with_status(
        self,
        frame: PacketFrame,
        *,
        direction: MitmDirection,
        state: ProtocolState,
        context: MitmConnectionContext | None = None,
    ) -> tuple[MitmRawPacket | None, bool, MitmPacketEvent]:
        packet_direction = direction.packet_direction()
        definition = self.registry.get_by_id(state, packet_direction, frame.packet_id)
        name = definition.name if definition is not None else f"unknown_0x{frame.packet_id:02x}"
        event = MitmPacketEvent(
            direction=direction,
            state=state,
            packet_id=frame.packet_id,
            payload=frame.payload,
            decoded=RawPacket(frame.packet_id, name, frame.payload, state, packet_direction),
            name=name,
            context=context,
        )
        if not self.callbacks.has_callbacks_for(event):
            return MitmRawPacket(frame.packet_id, frame.payload), False, event
        decoded = self._decode_or_raw(state, packet_direction, frame)
        if isinstance(decoded, RawPacket):
            name = decoded.name
        else:
            name = definition.name if definition is not None else _camel_to_snake(type(decoded).__name__)
        event = MitmPacketEvent(
            direction=direction,
            state=state,
            packet_id=frame.packet_id,
            payload=frame.payload,
            decoded=decoded,
            name=name,
            context=context,
        )
        result = self.callbacks.dispatch(event)
        return self._to_raw_packet(result, event), True, event

    def _decode_or_raw(
        self,
        state: ProtocolState,
        direction: PacketDirection,
        frame: PacketFrame,
    ) -> Any:
        try:
            return self.registry.decode(state, direction, frame.packet_id, frame.payload)
        except Exception as exc:
            definition = self.registry.get_by_id(state, direction, frame.packet_id)
            name = definition.name if definition is not None else f"unknown_0x{frame.packet_id:02x}"
            return RawPacket(
                packet_id=frame.packet_id,
                name=f"{name}_decode_error",
                payload=frame.payload,
                state=state,
                direction=direction,
            )

    def encode_result(
        self,
        result: MitmPacketEvent | MitmRawPacket | Any | bytes | None,
        original: MitmPacketEvent,
    ) -> MitmRawPacket | None:
        return self._to_raw_packet(result, original)

    def _to_raw_packet(
        self,
        result: MitmPacketEvent | MitmRawPacket | Any | bytes | None,
        original: MitmPacketEvent,
    ) -> MitmRawPacket | None:
        if result is None:
            return None
        if isinstance(result, MitmRawPacket):
            return result
        if isinstance(result, MitmPacketEvent):
            return MitmRawPacket(result.packet_id, result.payload)
        if isinstance(result, bytes):
            return MitmRawPacket(original.packet_id, result)

        packet_direction = original.direction.packet_direction()
        name = original.name
        try:
            packet_id, payload = self.registry.encode(original.state, packet_direction, name, result)
        except Exception:
            return MitmRawPacket(original.packet_id, original.payload)
        return MitmRawPacket(packet_id, payload)


@dataclass(slots=True)
class MinecraftMitmProxy:
    """Decrypted packet proxy core.

    The current network implementation supports offline/decrypted streams. Full
    online-mode use additionally requires the auth/encryption primitives in
    `crypto.py` and `online_auth.py` to be wired with a real account token.
    """

    listen_host: str = "127.0.0.1"
    listen_port: int = 25567
    remote_host: str = "127.0.0.1"
    remote_port: int = DEFAULT_SERVER_PORT
    timeout: float = 10.0
    cache_world: bool = False
    use_srv: bool = True
    follow_transfers: bool = True
    public_host: str | None = None
    public_port: int | None = None
    registry: PacketRegistry = field(default_factory=create_default_registry)
    callbacks: PacketCallbackRouter = field(default_factory=PacketCallbackRouter)
    _event_callbacks: dict[str, list[EventCallback]] = field(default_factory=dict, init=False)
    _stop_event: threading.Event = field(default_factory=threading.Event, init=False)
    _listening_event: threading.Event = field(default_factory=threading.Event, init=False)
    _server_socket: socket.socket | None = field(default=None, init=False)
    _thread: threading.Thread | None = field(default=None, init=False)
    _next_connection_id: int = field(default=1, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _active_session: MitmActiveSession | None = field(default=None, init=False)
    _pending_transfer_target: tuple[str, int] | None = field(default=None, init=False)

    def on_client_packet_id(self, packet_id: int, callback: PacketCallback) -> None:
        self.callbacks.on_client_packet_id(packet_id, callback)

    def on_server_packet_id(self, packet_id: int, callback: PacketCallback) -> None:
        self.callbacks.on_server_packet_id(packet_id, callback)

    def on_client_packet(self, name: str, callback: PacketCallback) -> None:
        self.callbacks.on_client_packet(name, callback)

    def on_server_packet(self, name: str, callback: PacketCallback) -> None:
        self.callbacks.on_server_packet(name, callback)

    def on_event(self, event_name: str, callback: EventCallback) -> None:
        self._event_callbacks.setdefault(event_name, []).append(callback)

    @property
    def active_session(self) -> MitmActiveSession | None:
        return self._active_session

    @property
    def local_address(self) -> tuple[str, int]:
        if self._server_socket is None:
            return self.listen_host, self.listen_port
        host, port = self._server_socket.getsockname()[:2]
        return str(host), int(port)

    @property
    def public_transfer_address(self) -> tuple[str, int]:
        host = self.public_host if self.public_host is not None else self.listen_host
        port = self.public_port if self.public_port is not None else self.listen_port
        return host, port

    def start(self) -> MinecraftMitmProxy:
        if self._thread is not None and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._listening_event.clear()
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()
        if not self._listening_event.wait(self.timeout):
            raise TimeoutError("MITM listener did not start")
        return self

    def serve_forever(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
            server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_socket.bind((self.listen_host, self.listen_port))
            server_socket.listen()
            server_socket.settimeout(0.2)
            self._server_socket = server_socket
            self._listening_event.set()
            try:
                while not self._stop_event.is_set():
                    try:
                        client_socket, client_address = server_socket.accept()
                    except TimeoutError:
                        continue
                    except OSError:
                        if self._stop_event.is_set():
                            break
                        raise
                    threading.Thread(
                        target=self._serve_connection,
                        args=(client_socket, client_address),
                        daemon=True,
                    ).start()
            finally:
                self._server_socket = None

    def stop(self) -> None:
        self._stop_event.set()
        if self._server_socket is not None:
            try:
                self._server_socket.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=self.timeout)

    def close(self) -> None:
        self.stop()

    def respawn(self) -> None:
        self._send_play("client_command", ClientCommand(ClientCommandAction.PERFORM_RESPAWN))

    def move_to(
        self,
        x: float,
        y: float,
        z: float,
        *,
        on_ground: bool = True,
        horizontal_collision: bool = False,
    ) -> None:
        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("position", ServerboundPosition(x, y, z, flags))
        self._set_movement_state((x, y, z), self._session().rotation, flags)

    def look(
        self,
        yaw: float,
        pitch: float,
        *,
        on_ground: bool = True,
        horizontal_collision: bool = False,
    ) -> None:
        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("look", ServerboundLook(yaw, pitch, flags))
        self._set_movement_state(self._session().position, (yaw, pitch), flags)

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
        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("position_look", ServerboundPositionLook(x, y, z, yaw, pitch, flags))
        self._set_movement_state((x, y, z), (yaw, pitch), flags)

    def flying(self, *, on_ground: bool = True, horizontal_collision: bool = False) -> None:
        flags = MovementFlags(on_ground, horizontal_collision)
        self._send_play("flying", ServerboundFlying(flags))
        self._set_movement_state(self._session().position, self._session().rotation, flags)

    def chat(self, message: str) -> None:
        self._send_play("chat_message", ChatMessage(message=message, timestamp=int(time.time() * 1000)))

    def command(self, command: str) -> None:
        self._send_play("chat_command", ChatCommand(command.lstrip("/")))

    def close_window(self, window_id: int = 0) -> None:
        self._send_play("close_window", CloseWindow(window_id))

    def close_container(self, window_id: int = 0) -> None:
        self.close_window(window_id)

    def view_inventory(self) -> InventorySnapshot:
        return self._session().inventory

    def open_inventory(self) -> InventorySnapshot:
        return self.view_inventory()

    def get_inventory_slots(self, window_id: int = 0) -> dict[int, InventorySlot]:
        return self._session().inventory.get_inventory_slots(window_id)

    def get_open_window_slots(self) -> dict[int, InventorySlot]:
        return self._session().inventory.get_open_window_slots()

    def get_hotbar(self) -> dict[int, InventorySlot]:
        return self._session().inventory.get_hotbar()

    def get_hotbar_slot(self, slot: int) -> InventorySlot | None:
        return self._session().inventory.get_hotbar_slot(slot)

    def get_selected_item(self) -> InventorySlot | None:
        return self._session().inventory.get_selected_item()

    def get_offhand(self) -> InventorySlot | None:
        return self._session().inventory.get_offhand()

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
        session = self._session()
        resolved_window_id = self._resolve_window_id(session, window_id)
        resolved_state_id = session.current_window_state_id if state_id is None else state_id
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
        self.click_window_slot(slot, **kwargs)

    def click_menu_slot(self, slot: int) -> None:
        self.click_window_slot(slot)

    def move_slot(self, source_slot: int, target_slot: int, *, window_id: int | None = None) -> None:
        self.click_window_slot(source_slot, window_id=window_id)
        self.click_window_slot(target_slot, window_id=window_id)

    def quick_move_slot(self, slot: int, *, window_id: int | None = None) -> None:
        self.click_window_slot(slot, window_id=window_id, mode=ClickMode.QUICK_MOVE)

    def swap_with_hotbar(self, slot: int, hotbar_slot: int, *, window_id: int | None = None) -> None:
        if not 0 <= hotbar_slot <= 8:
            raise ValueError("hotbar_slot must be between 0 and 8")
        self.click_window_slot(slot, window_id=window_id, button=hotbar_slot, mode=ClickMode.SWAP)

    def drop_window_slot(
        self,
        slot: int,
        *,
        window_id: int | None = None,
        entire_stack: bool = False,
    ) -> None:
        self.click_window_slot(
            slot,
            window_id=window_id,
            button=1 if entire_stack else 0,
            mode=ClickMode.THROW,
        )

    def attack(self, entity_id: int, *, sneaking: bool = False, swing: bool = True) -> None:
        self._send_play("use_entity", UseEntity(entity_id, EntityInteraction.ATTACK, sneaking=sneaking))
        if swing:
            self.swing()

    def interact_entity(
        self,
        entity_id: int,
        *,
        hand: Hand | int = Hand.MAIN,
        sneaking: bool = False,
    ) -> None:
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
        yaw, pitch = self._session().rotation
        self._send_play("use_item", UseItem(Hand(hand), self._next_sequence(), yaw, pitch))

    def use_item_once(self, *, hand: Hand | int = Hand.MAIN) -> None:
        self.use_item(hand=hand)

    def throw_held_item(self, *, hand: Hand | int = Hand.MAIN) -> None:
        self.use_item_once(hand=hand)

    def start_using_item(self, *, hand: Hand | int = Hand.MAIN) -> None:
        self.use_item(hand=hand)

    def use_item_for(
        self,
        *,
        ticks: int | None = None,
        seconds: float | None = None,
        hand: Hand | int = Hand.MAIN,
        release: bool = True,
        poll: bool = False,
    ) -> None:
        duration = self._duration_from_ticks_or_seconds(ticks=ticks, seconds=seconds)
        self.start_using_item(hand=hand)
        if duration > 0:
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
        self.use_item_for(ticks=ticks, seconds=seconds, hand=hand, release=False)

    def charge_item(self, *, ticks: int = 20, hand: Hand | int = Hand.MAIN) -> None:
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
        self._player_action(DigAction.DROP_ITEM)

    def drop_stack(self) -> None:
        self._player_action(DigAction.DROP_ALL_ITEMS)

    def release_use_item(self) -> None:
        self._player_action(DigAction.RELEASE_USE_ITEM)

    def swap_offhand(self) -> None:
        self._player_action(DigAction.SWAP_ITEM_WITH_OFFHAND)

    def start_digging(self, x: int, y: int, z: int, *, face: Direction | int = Direction.UP) -> None:
        self._player_action(DigAction.START_DESTROY_BLOCK, (x, y, z), Direction(face))

    def abort_digging(self, x: int, y: int, z: int, *, face: Direction | int = Direction.UP) -> None:
        self._player_action(DigAction.ABORT_DESTROY_BLOCK, (x, y, z), Direction(face))

    def stop_digging(self, x: int, y: int, z: int, *, face: Direction | int = Direction.UP) -> None:
        self._player_action(DigAction.STOP_DESTROY_BLOCK, (x, y, z), Direction(face))

    def select_hotbar_slot(self, slot: int) -> None:
        if not 0 <= slot <= 8:
            raise ValueError("slot must be between 0 and 8")
        self._send_play("held_item_slot", HeldItemSlot(slot))
        session = self._session()
        session.selected_hotbar_slot = slot
        session.inventory.set_selected_hotbar_slot(slot)

    def swing(self, hand: Hand | int = Hand.MAIN) -> None:
        self._send_play("arm_animation", ArmAnimation(Hand(hand)))

    def get_block(self, x: int, y: int, z: int) -> int | None:
        return self._session().world.get_block(x, y, z)

    def get_block_info(self, x: int, y: int, z: int) -> BlockInfo | None:
        return self._session().world.get_block_info(x, y, z)

    def get_block_under_player(self) -> int | None:
        session = self._session()
        if session.position is None:
            return None
        x, y, z = session.position
        return self.get_block(floor(x), floor(y) - 1, floor(z))

    def find_blocks(self, block: int | str, *, radius: int = 8) -> list[tuple[int, int, int]]:
        session = self._session()
        origin = None
        if session.position is not None:
            x, y, z = session.position
            origin = (floor(x), floor(y), floor(z))
        return session.world.find_blocks(block, origin=origin, radius=radius if origin is not None else None)

    def get_nearby_blocks(self, *, radius: int = 4) -> list[tuple[tuple[int, int, int], int]]:
        session = self._session()
        if session.position is None:
            return []
        x, y, z = session.position
        return list(session.world.get_nearby_blocks(floor(x), floor(y), floor(z), radius=radius))

    def is_chunk_loaded(self, chunk_x: int, chunk_z: int) -> bool:
        return self._session().world.is_chunk_loaded(chunk_x, chunk_z)

    def _session(self) -> MitmActiveSession:
        session = self._active_session
        if session is None or session.state != ProtocolState.PLAY:
            raise RuntimeError("No active MITM play session is available for client actions")
        return session

    def _send_play(self, name: str, value: Any = None) -> None:
        self._session().send_named(name, value)

    def _next_sequence(self) -> int:
        return self._session().next_sequence()

    def _set_movement_state(
        self,
        position: tuple[float, float, float] | None,
        rotation: tuple[float, float],
        flags: MovementFlags,
    ) -> None:
        session = self._session()
        session.position = position
        session.rotation = rotation
        session.on_ground = flags.on_ground
        session.has_horizontal_collision = flags.has_horizontal_collision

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

    def _serve_connection(
        self,
        client_socket: socket.socket,
        client_address: tuple[str, int],
    ) -> None:
        server_socket: socket.socket | None = None
        context = MitmConnectionContext(
            id=self._take_connection_id(),
            client_address=(client_address[0], int(client_address[1])),
            remote_address=(self.remote_host, self.remote_port),
        )
        try:
            bridge = DecryptedPacketBridge(self.registry, self.callbacks)
            client_read_framer = PacketFramer()
            client_write_framer = PacketFramer()
            server_read_framer = PacketFramer()
            server_write_framer = PacketFramer()
            client_socket.settimeout(self.timeout)
            initial_frame, initial_raw = _read_framed_packet(client_socket, client_read_framer)
            remote_host, remote_port = self._remote_for_initial_handshake(context, initial_frame)
            resolved = resolve_minecraft_address(
                remote_host,
                remote_port,
                use_srv=self.use_srv,
                timeout=min(self.timeout, 2.0),
            )
            context.remote_address = (resolved.connect_host, resolved.connect_port)
            server_socket = socket.create_connection((resolved.connect_host, resolved.connect_port), self.timeout)
            client_socket.settimeout(0.2)
            server_socket.settimeout(0.2)
            self._emit("connected", context)
            self._forward_initial_frame(
                initial_frame,
                initial_raw,
                server_socket,
                server_write_framer,
                bridge,
                context,
                client_read_framer,
                client_write_framer,
                server_read_framer,
            )
            while not self._stop_event.is_set():
                readable, _writable, _errored = select.select(
                    [client_socket, server_socket],
                    [],
                    [],
                    0.05,
                )
                if client_socket in readable:
                    self._forward_once(
                        client_socket,
                        server_socket,
                        client_read_framer,
                        server_write_framer,
                        bridge,
                        context,
                        MitmDirection.CLIENT_TO_SERVER,
                        server_socket,
                        server_write_framer,
                        [client_read_framer, client_write_framer, server_read_framer, server_write_framer],
                    )
                if server_socket in readable:
                    self._forward_once(
                        server_socket,
                        client_socket,
                        server_read_framer,
                        client_write_framer,
                        bridge,
                        context,
                        MitmDirection.SERVER_TO_CLIENT,
                        server_socket,
                        server_write_framer,
                        [client_read_framer, client_write_framer, server_read_framer, server_write_framer],
                    )
        except BaseException as exc:
            context.error = exc
            self._emit("error", context)
        finally:
            context.closed_at = time.time()
            if self._active_session is not None and self._active_session.context is context:
                self._active_session = None
            self._emit("closed", context)
            _close_socket(client_socket)
            if server_socket is not None:
                _close_socket(server_socket)

    def _remote_for_initial_handshake(
        self,
        context: MitmConnectionContext,
        frame: PacketFrame,
    ) -> tuple[str, int]:
        try:
            decoded = self.registry.decode(
                ProtocolState.HANDSHAKING,
                PacketDirection.TO_SERVER,
                frame.packet_id,
                frame.payload,
            )
        except Exception:
            return self.remote_host, self.remote_port
        if not isinstance(decoded, Handshake) or decoded.next_state != 3:
            return self.remote_host, self.remote_port
        context.transfer_intent = True
        with self._lock:
            target = self._pending_transfer_target
            self._pending_transfer_target = None
        if target is None:
            return self.remote_host, self.remote_port
        context.transfer_target = target
        return target

    def _forward_initial_frame(
        self,
        frame: PacketFrame,
        raw_frame: bytes,
        server_socket: socket.socket,
        server_write_framer: PacketFramer,
        bridge: DecryptedPacketBridge,
        context: MitmConnectionContext,
        client_read_framer: PacketFramer,
        client_write_framer: PacketFramer,
        server_read_framer: PacketFramer,
    ) -> None:
        context.packets_from_client += 1
        packet, modified, event = bridge.process_with_status(
            frame,
            direction=MitmDirection.CLIENT_TO_SERVER,
            state=context.client_state,
            context=context,
        )
        self._record_trace(context, event, len(raw_frame), modified, packet is not None)
        if packet is not None:
            encoded = server_write_framer.encode(packet.packet_id, packet.payload) if modified else raw_frame
            server_socket.sendall(encoded)
            context.bytes_from_client += len(encoded)
        self._update_state_and_compression(
            frame,
            ProtocolState.HANDSHAKING,
            MitmDirection.CLIENT_TO_SERVER,
            client_read_framer,
            server_write_framer,
            context,
            bridge,
            server_socket,
            server_write_framer,
            [client_read_framer, client_write_framer, server_read_framer, server_write_framer],
        )

    def _forward_once(
        self,
        source: socket.socket,
        target: socket.socket,
        read_framer: PacketFramer,
        write_framer: PacketFramer,
        bridge: DecryptedPacketBridge,
        context: MitmConnectionContext,
        direction: MitmDirection,
        server_socket: socket.socket,
        server_write_framer: PacketFramer,
        compression_framers: list[PacketFramer],
    ) -> bool:
        try:
            frame, raw_frame = _read_framed_packet(source, read_framer)
        except TimeoutError:
            return False
        if direction == MitmDirection.CLIENT_TO_SERVER:
            context.packets_from_client += 1
            state = context.client_state
        else:
            context.packets_from_server += 1
            state = context.server_state
            self._handle_server_packet(state, frame)
        packet, modified, event = bridge.process_with_status(
            frame,
            direction=direction,
            state=state,
            context=context,
        )
        if (
            direction == MitmDirection.SERVER_TO_CLIENT
            and state in {ProtocolState.CONFIGURATION, ProtocolState.PLAY}
            and packet is not None
        ):
            rewritten = self._rewrite_transfer_packet(context, state, packet)
            if rewritten is not packet:
                packet = rewritten
                modified = True
                event = MitmPacketEvent(
                    direction=direction,
                    state=state,
                    packet_id=packet.packet_id,
                    payload=packet.payload,
                    decoded=Transfer(*context.transfer_public_address)
                    if context.transfer_public_address is not None
                    else event.decoded,
                    name="transfer",
                    context=context,
                )
        self._record_trace(context, event, len(raw_frame), modified, packet is not None)
        if packet is not None:
            encoded = write_framer.encode(packet.packet_id, packet.payload) if modified else raw_frame
            target.sendall(encoded)
            if direction == MitmDirection.CLIENT_TO_SERVER:
                context.bytes_from_client += len(encoded)
            else:
                context.bytes_from_server += len(encoded)
        self._update_state_and_compression(
            frame,
            state,
            direction,
            read_framer,
            write_framer,
            context,
            bridge,
            server_socket,
            server_write_framer,
            compression_framers,
        )
        return True

    def _rewrite_transfer_packet(
        self,
        context: MitmConnectionContext,
        state: ProtocolState,
        packet: MitmRawPacket,
    ) -> MitmRawPacket:
        transfer_packet_ids = {
            ProtocolState.CONFIGURATION: 0x0B,
            ProtocolState.PLAY: 0x7F,
        }
        if not self.follow_transfers or packet.packet_id != transfer_packet_ids.get(state):
            return packet
        try:
            decoded = self.registry.decode(state, PacketDirection.TO_CLIENT, packet.packet_id, packet.payload)
        except Exception:
            return packet
        if not isinstance(decoded, Transfer):
            return packet
        target = (decoded.host, decoded.port)
        public_address = self.public_transfer_address
        context.transfer_target = target
        context.transfer_public_address = public_address
        with self._lock:
            self._pending_transfer_target = target
        self._emit("transfer", context)
        packet_id, payload = self.registry.encode(
            state,
            PacketDirection.TO_CLIENT,
            "transfer",
            Transfer(*public_address),
        )
        return MitmRawPacket(packet_id, payload)

    def _record_trace(
        self,
        context: MitmConnectionContext,
        event: MitmPacketEvent,
        raw_frame_length: int,
        modified: bool,
        forwarded: bool,
    ) -> None:
        trace = MitmTraceEvent(
            direction=event.direction,
            state=event.state,
            packet_id=event.packet_id,
            name=event.name,
            payload_length=len(event.payload),
            raw_frame_length=raw_frame_length,
            modified=modified,
            forwarded=forwarded,
        )
        context.last_packets.append(trace)
        del context.last_packets[:-20]
        self._emit("packet", context)

    def _update_state_and_compression(
        self,
        frame: PacketFrame,
        state: ProtocolState,
        direction: MitmDirection,
        read_framer: PacketFramer,
        write_framer: PacketFramer,
        context: MitmConnectionContext,
        bridge: DecryptedPacketBridge,
        server_socket: socket.socket,
        server_write_framer: PacketFramer,
        compression_framers: list[PacketFramer] | None = None,
    ) -> None:
        try:
            decoded = self.registry.decode(state, direction.packet_direction(), frame.packet_id, frame.payload)
        except Exception:
            return
        if isinstance(decoded, Handshake) and direction == MitmDirection.CLIENT_TO_SERVER:
            next_state = ProtocolState.STATUS if decoded.next_state == 1 else ProtocolState.LOGIN
            context.client_state = next_state
            context.server_state = next_state
        elif isinstance(decoded, SetCompression) and direction == MitmDirection.SERVER_TO_CLIENT:
            for framer in compression_framers or [read_framer, write_framer]:
                framer.enable_compression(decoded.threshold)
        elif state == ProtocolState.LOGIN and frame.packet_id == 0x03 and direction == MitmDirection.CLIENT_TO_SERVER:
            context.client_state = ProtocolState.CONFIGURATION
            context.server_state = ProtocolState.CONFIGURATION
        elif state == ProtocolState.CONFIGURATION and frame.packet_id == 0x03 and direction == MitmDirection.CLIENT_TO_SERVER:
            context.client_state = ProtocolState.PLAY
            context.server_state = ProtocolState.PLAY
            self._set_active_session(context, server_socket, server_write_framer)
        elif state == ProtocolState.PLAY and frame.packet_id == 0x0F and direction == MitmDirection.CLIENT_TO_SERVER:
            context.client_state = ProtocolState.CONFIGURATION
            context.server_state = ProtocolState.CONFIGURATION
            self._emit("configuration_started", context)

    def _handle_server_packet(self, state: ProtocolState, frame: PacketFrame) -> None:
        session = self._active_session
        if session is None or state != ProtocolState.PLAY:
            return
        if frame.packet_id == 0x2C and not self.cache_world:
            return
        try:
            packet = self.registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, frame.packet_id, frame.payload)
        except Exception:
            return
        if isinstance(packet, LoginPlay):
            session.world.chunks.clear()
            session.current_window_id = None
            session.current_window_state_id = 0
            session.window_slots.clear()
            session.raw_window_items = b""
            session.position = None
            session.inventory.reset()
            self._emit("server_switch", session.context)
        elif isinstance(packet, PlayPosition):
            session.position = (packet.x, packet.y, packet.z)
            session.rotation = (packet.yaw, packet.pitch)
        elif isinstance(packet, UpdateHealth):
            session.health = packet.health
            session.food = packet.food
            session.food_saturation = packet.food_saturation
        elif isinstance(packet, ClientboundHeldItemSlot):
            session.selected_hotbar_slot = packet.slot
            session.inventory.set_selected_hotbar_slot(packet.slot)
        elif isinstance(packet, SetPlayerInventory):
            session.inventory.update_player_inventory_slot(packet.slot, packet.raw_item)
        elif isinstance(packet, OpenWindow):
            session.current_window_id = packet.window_id
            session.current_window_state_id = 0
            session.window_slots.clear()
            session.raw_window_items = b""
            session.inventory.open_window(packet.window_id)
            self._emit("window_opened", session.context)
        elif isinstance(packet, WindowItems):
            if packet.window_id == PLAYER_INVENTORY_WINDOW_ID:
                session.current_window_state_id = packet.state_id
            else:
                session.current_window_id = packet.window_id
                session.current_window_state_id = packet.state_id
            session.raw_window_items = packet.raw_items
            session.inventory.update_window_items(packet.window_id, packet.state_id, packet.raw_items)
            self._emit("window_items", session.context)
        elif isinstance(packet, SetSlot):
            if packet.window_id == PLAYER_INVENTORY_WINDOW_ID:
                session.current_window_state_id = packet.state_id
                session.inventory.update_slot(packet.window_id, packet.state_id, packet.slot, packet.raw_item)
            elif packet.window_id == -2:
                session.inventory.update_slot(
                    PLAYER_INVENTORY_WINDOW_ID,
                    session.current_window_state_id,
                    packet.slot,
                    packet.raw_item,
                )
            elif packet.window_id > 0:
                session.current_window_id = packet.window_id
                session.current_window_state_id = packet.state_id
                session.window_slots[packet.slot] = packet.raw_item
                session.inventory.update_slot(packet.window_id, packet.state_id, packet.slot, packet.raw_item)
            self._emit("slot_updated", session.context)
        elif isinstance(packet, CloseWindow):
            if session.current_window_id in {None, packet.window_id} or packet.window_id == 0:
                session.current_window_id = None
                session.current_window_state_id = 0
                session.window_slots.clear()
                session.raw_window_items = b""
            session.inventory.close_window(packet.window_id)
            self._emit("window_closed", session.context)
        elif isinstance(packet, MapChunk) and self.cache_world:
            session.world.load_chunk(
                packet.chunk_x,
                packet.chunk_z,
                packet.chunk_data,
                heightmaps=packet.heightmaps,
                block_entities=packet.block_entities,
                raw_tail=packet.raw_tail,
                raw_light_data=packet.raw_light_data,
            )
        elif isinstance(packet, BlockChange):
            x, y, z = packet.location
            session.world.set_block(x, y, z, packet.block_state_id)
        elif isinstance(packet, MultiBlockChange):
            section_x, section_y, section_z = packet.section
            for record in packet.records:
                session.world.set_block(
                    section_x * 16 + record.x,
                    section_y * 16 + record.y,
                    section_z * 16 + record.z,
                    record.block_state_id,
                )
        elif isinstance(packet, UnloadChunk):
            session.world.unload_chunk(packet.chunk_x, packet.chunk_z)
        elif isinstance(packet, TileEntityData):
            x, y, z = packet.location
            session.world.set_block_entity(x, y, z, packet.action, packet.raw_nbt)

    def _set_active_session(
        self,
        context: MitmConnectionContext,
        server_socket: socket.socket,
        server_write_framer: PacketFramer,
    ) -> None:
        self._active_session = MitmActiveSession(
            context=context,
            server_socket=server_socket,
            server_write_framer=server_write_framer,
            registry=self.registry,
        )
        self._emit("play_ready", context)

    @staticmethod
    def _resolve_window_id(session: MitmActiveSession, window_id: int | None) -> int:
        if window_id is not None:
            return window_id
        if session.current_window_id is None:
            raise RuntimeError("No open container window is tracked")
        return session.current_window_id

    def _emit(self, event_name: str, context: MitmConnectionContext) -> None:
        for callback in self._event_callbacks.get(event_name, []):
            callback(context)

    def _take_connection_id(self) -> int:
        with self._lock:
            value = self._next_connection_id
            self._next_connection_id += 1
            return value


def _read_frame(sock: socket.socket, framer: PacketFramer) -> PacketFrame:
    frame, _raw_frame = _read_framed_packet(sock, framer)
    return frame


def _read_framed_packet(sock: socket.socket, framer: PacketFramer) -> tuple[PacketFrame, bytes]:
    length_bytes = bytearray()

    def read_byte() -> int:
        data = sock.recv(1)
        if not data:
            raise EOFError("Connection closed")
        length_bytes.extend(data)
        return data[0]

    length = decode_varint_from(read_byte)
    if length < 0 or length > MAX_PACKET_LENGTH:
        raise ProtocolError("Invalid packet length")
    body = _recv_exact(sock, length)
    return framer.decode_body(body), bytes(length_bytes) + body


def _recv_one(sock: socket.socket) -> int:
    data = sock.recv(1)
    if not data:
        raise EOFError("Connection closed")
    return data[0]


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < length:
        chunk = sock.recv(length - len(chunks))
        if not chunk:
            raise EOFError("Connection closed")
        chunks.extend(chunk)
    return bytes(chunks)


def _close_socket(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


def _camel_to_snake(value: str) -> str:
    import re

    return re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower()
