"""Play state packet ids and lightweight event decoders."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from uuid import UUID

from pymcclient.chunk import unpack_block_state_record
from pymcclient.nbt import NBTParseError, parse_nbt, raw_nbt_to_snbt, try_raw_nbt_to_snbt
from pymcclient.packets.registry import PacketDefinition, PacketDirection, ProtocolState
from pymcclient.protocol.types import BufferReader, BufferWriter, ProtocolError


class Hand(IntEnum):
    MAIN = 0
    OFF = 1


class Direction(IntEnum):
    DOWN = 0
    UP = 1
    NORTH = 2
    SOUTH = 3
    WEST = 4
    EAST = 5


class DigAction(IntEnum):
    START_DESTROY_BLOCK = 0
    ABORT_DESTROY_BLOCK = 1
    STOP_DESTROY_BLOCK = 2
    DROP_ALL_ITEMS = 3
    DROP_ITEM = 4
    RELEASE_USE_ITEM = 5
    SWAP_ITEM_WITH_OFFHAND = 6
    STAB = 7


class EntityInteraction(IntEnum):
    INTERACT = 0
    ATTACK = 1
    INTERACT_AT = 2


class ClientCommandAction(IntEnum):
    PERFORM_RESPAWN = 0
    REQUEST_STATS = 1


class ClickMode(IntEnum):
    PICKUP = 0
    QUICK_MOVE = 1
    SWAP = 2
    CLONE = 3
    THROW = 4
    QUICK_CRAFT = 5
    PICKUP_ALL = 6


@dataclass(frozen=True, slots=True)
class PlayKeepAlive:
    keep_alive_id: int


@dataclass(frozen=True, slots=True)
class MovementFlags:
    on_ground: bool = True
    has_horizontal_collision: bool = False

    def to_byte(self) -> int:
        return (1 if self.on_ground else 0) | (2 if self.has_horizontal_collision else 0)


@dataclass(frozen=True, slots=True)
class PlayPosition:
    teleport_id: int
    x: float
    y: float
    z: float
    dx: float
    dy: float
    dz: float
    yaw: float
    pitch: float
    flags: int


@dataclass(frozen=True, slots=True)
class GlobalPosition:
    dimension: str
    position: tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class SpawnInfo:
    dimension: int
    name: str
    hashed_seed: int
    gamemode: int
    previous_gamemode: int
    is_debug: bool
    is_flat: bool
    death: GlobalPosition | None
    portal_cooldown: int


@dataclass(frozen=True, slots=True)
class LoginPlay:
    entity_id: int
    is_hardcore: bool
    world_names: list[str]
    max_players: int
    view_distance: int
    simulation_distance: int
    reduced_debug_info: bool
    enable_respawn_screen: bool
    do_limited_crafting: bool
    world_state: SpawnInfo
    enforces_secure_chat: bool


@dataclass(frozen=True, slots=True)
class Respawn:
    world_state: SpawnInfo
    copy_metadata: int


@dataclass(frozen=True, slots=True)
class UpdateHealth:
    health: float
    food: int
    food_saturation: float


@dataclass(frozen=True, slots=True)
class Experience:
    experience_bar: float
    level: int
    total_experience: int


@dataclass(frozen=True, slots=True)
class SpawnEntity:
    entity_id: int
    object_uuid: UUID
    entity_type: int
    x: float
    y: float
    z: float
    velocity: tuple[int, int, int] | None
    pitch: int | None
    yaw: int | None
    head_pitch: int | None
    object_data: int | None
    raw_tail: bytes

    def raw_tail_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_tail)


@dataclass(frozen=True, slots=True)
class EntityDestroy:
    entity_ids: list[int]


@dataclass(frozen=True, slots=True)
class RelEntityMove:
    entity_id: int
    dx: int
    dy: int
    dz: int
    on_ground: bool


@dataclass(frozen=True, slots=True)
class EntityMoveLook:
    entity_id: int
    dx: int
    dy: int
    dz: int
    yaw: int
    pitch: int
    on_ground: bool


@dataclass(frozen=True, slots=True)
class EntityLook:
    entity_id: int
    yaw: int
    pitch: int
    on_ground: bool


@dataclass(frozen=True, slots=True)
class EntityTeleport:
    entity_id: int
    x: float
    y: float
    z: float
    yaw: int
    pitch: int
    on_ground: bool


@dataclass(frozen=True, slots=True)
class EntityHeadRotation:
    entity_id: int
    head_yaw: int


@dataclass(frozen=True, slots=True)
class EntityVelocity:
    entity_id: int
    velocity: tuple[int, int, int] | None
    raw_velocity: bytes

    def raw_velocity_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_velocity)


@dataclass(frozen=True, slots=True)
class EntityMetadata:
    entity_id: int
    raw_metadata: bytes

    def raw_metadata_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_metadata)


@dataclass(frozen=True, slots=True)
class EntityStatus:
    entity_id: int
    status: int


@dataclass(frozen=True, slots=True)
class SyncEntityPosition:
    entity_id: int
    position: tuple[float, float, float]
    velocity: tuple[float, float, float]
    yaw: float
    pitch: float
    on_ground: bool


@dataclass(frozen=True, slots=True)
class PlayerInfoEntry:
    player_uuid: UUID
    name: str | None = None
    game_mode: int | None = None
    listed: bool | None = None
    latency: int | None = None
    display_name_snbt: str | None = None
    list_priority: int | None = None
    hat_visible: bool | None = None


@dataclass(frozen=True, slots=True)
class PlayerInfoUpdate:
    actions: int
    entries: list[PlayerInfoEntry]


@dataclass(frozen=True, slots=True)
class PlayerRemove:
    player_uuids: list[UUID]


@dataclass(frozen=True, slots=True)
class OpenWindow:
    window_id: int
    inventory_type: int
    raw_title: bytes

    def raw_title_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_title)


@dataclass(frozen=True, slots=True)
class CloseWindow:
    window_id: int


@dataclass(frozen=True, slots=True)
class SetSlot:
    window_id: int
    state_id: int
    slot: int
    raw_item: bytes

    def raw_item_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_item)


@dataclass(frozen=True, slots=True)
class WindowItems:
    window_id: int
    state_id: int
    raw_items: bytes

    def raw_items_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_items)


@dataclass(frozen=True, slots=True)
class ClientboundHeldItemSlot:
    slot: int


@dataclass(frozen=True, slots=True)
class SetPlayerInventory:
    slot: int
    raw_item: bytes

    def raw_item_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_item)


@dataclass(frozen=True, slots=True)
class HashedSlot:
    item_id: int
    item_count: int
    components: list[tuple[int, int]] = field(default_factory=list)
    removed_components: list[int] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ChangedSlot:
    slot: int
    item: HashedSlot | None = None


@dataclass(frozen=True, slots=True)
class WindowClick:
    window_id: int
    state_id: int
    slot: int
    mouse_button: int = 0
    mode: ClickMode = ClickMode.PICKUP
    changed_slots: list[ChangedSlot] = field(default_factory=list)
    cursor_item: HashedSlot | None = None


@dataclass(frozen=True, slots=True)
class BlockChange:
    location: tuple[int, int, int]
    block_state_id: int


@dataclass(frozen=True, slots=True)
class MultiBlockChangeRecord:
    x: int
    y: int
    z: int
    block_state_id: int


@dataclass(frozen=True, slots=True)
class MultiBlockChange:
    section: tuple[int, int, int]
    records: list[MultiBlockChangeRecord]
    raw_records: list[int]


@dataclass(frozen=True, slots=True)
class Heightmap:
    heightmap_type: int
    data: list[int]


@dataclass(frozen=True, slots=True)
class MapChunk:
    chunk_x: int
    chunk_z: int
    heightmaps: list[Heightmap]
    chunk_data: bytes
    raw_tail: bytes
    block_entities: list[ChunkBlockEntity] = field(default_factory=list)
    raw_light_data: bytes = b""

    def raw_tail_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_tail)

    def raw_light_data_to_snbt(self) -> str | None:
        return try_raw_nbt_to_snbt(self.raw_light_data)


@dataclass(frozen=True, slots=True)
class UnloadChunk:
    chunk_x: int
    chunk_z: int


@dataclass(frozen=True, slots=True)
class ChunkBlockEntity:
    x: int
    y: int
    z: int
    block_entity_type: int
    raw_nbt: bytes

    def raw_nbt_to_snbt(self) -> str:
        return raw_nbt_to_snbt(self.raw_nbt, named_root=False)


@dataclass(frozen=True, slots=True)
class BlockAction:
    location: tuple[int, int, int]
    byte1: int
    byte2: int
    block_id: int


@dataclass(frozen=True, slots=True)
class BlockBreakAnimation:
    entity_id: int
    location: tuple[int, int, int]
    destroy_stage: int


@dataclass(frozen=True, slots=True)
class TileEntityData:
    location: tuple[int, int, int]
    action: int
    raw_nbt: bytes

    def raw_nbt_to_snbt(self) -> str:
        return raw_nbt_to_snbt(self.raw_nbt, named_root=False)


@dataclass(frozen=True, slots=True)
class UpdateTime:
    age: int
    time: int
    tick_day_time: bool


@dataclass(frozen=True, slots=True)
class Transfer:
    host: str
    port: int


@dataclass(frozen=True, slots=True)
class ServerboundPosition:
    x: float
    y: float
    z: float
    flags: MovementFlags = MovementFlags()


@dataclass(frozen=True, slots=True)
class ServerboundPositionLook:
    x: float
    y: float
    z: float
    yaw: float
    pitch: float
    flags: MovementFlags = MovementFlags()


@dataclass(frozen=True, slots=True)
class ServerboundLook:
    yaw: float
    pitch: float
    flags: MovementFlags = MovementFlags()


@dataclass(frozen=True, slots=True)
class ServerboundFlying:
    flags: MovementFlags = MovementFlags()


@dataclass(frozen=True, slots=True)
class ChatMessage:
    message: str
    timestamp: int
    salt: int = 0
    signature: bytes | None = None
    offset: int = 0
    acknowledged: bytes = b"\x00\x00\x00"
    checksum: int = 0


@dataclass(frozen=True, slots=True)
class ChatCommand:
    command: str


@dataclass(frozen=True, slots=True)
class UseEntity:
    target: int
    mouse: EntityInteraction
    sneaking: bool = False
    hand: Hand = Hand.MAIN
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


@dataclass(frozen=True, slots=True)
class BlockDig:
    status: DigAction
    location: tuple[int, int, int] = (0, 0, 0)
    face: Direction = Direction.DOWN
    sequence: int = 0


@dataclass(frozen=True, slots=True)
class HeldItemSlot:
    slot_id: int


@dataclass(frozen=True, slots=True)
class ArmAnimation:
    hand: Hand = Hand.MAIN


@dataclass(frozen=True, slots=True)
class BlockPlace:
    hand: Hand
    location: tuple[int, int, int]
    direction: Direction
    cursor: tuple[float, float, float] = (0.5, 0.5, 0.5)
    inside_block: bool = False
    world_border_hit: bool = False
    sequence: int = 0


@dataclass(frozen=True, slots=True)
class UseItem:
    hand: Hand = Hand.MAIN
    sequence: int = 0
    yaw: float = 0.0
    pitch: float = 0.0


@dataclass(frozen=True, slots=True)
class ClientCommand:
    action_id: ClientCommandAction


def encode_empty(_writer: BufferWriter, _packet: object = None) -> None:
    return None


def encode_keep_alive(writer: BufferWriter, packet: PlayKeepAlive | int) -> None:
    value = packet.keep_alive_id if isinstance(packet, PlayKeepAlive) else int(packet)
    writer.write_i64(value)


def encode_teleport_confirm(writer: BufferWriter, teleport_id: int) -> None:
    writer.write_varint(teleport_id)


def encode_movement_flags(writer: BufferWriter, flags: MovementFlags) -> None:
    writer.write_u8(flags.to_byte())


def encode_position(writer: BufferWriter, packet: ServerboundPosition) -> None:
    writer.write_f64(packet.x)
    writer.write_f64(packet.y)
    writer.write_f64(packet.z)
    encode_movement_flags(writer, packet.flags)


def encode_position_look(writer: BufferWriter, packet: ServerboundPositionLook) -> None:
    writer.write_f64(packet.x)
    writer.write_f64(packet.y)
    writer.write_f64(packet.z)
    writer.write_f32(packet.yaw)
    writer.write_f32(packet.pitch)
    encode_movement_flags(writer, packet.flags)


def encode_look(writer: BufferWriter, packet: ServerboundLook) -> None:
    writer.write_f32(packet.yaw)
    writer.write_f32(packet.pitch)
    encode_movement_flags(writer, packet.flags)


def encode_flying(writer: BufferWriter, packet: ServerboundFlying) -> None:
    encode_movement_flags(writer, packet.flags)


def encode_chat_message(writer: BufferWriter, packet: ChatMessage) -> None:
    writer.write_string(packet.message, max_chars=256)
    writer.write_i64(packet.timestamp)
    writer.write_i64(packet.salt)
    writer.write_bool(packet.signature is not None)
    if packet.signature is not None:
        if len(packet.signature) != 256:
            raise ValueError("Chat signatures must be exactly 256 bytes")
        writer.write(packet.signature)
    writer.write_varint(packet.offset)
    if len(packet.acknowledged) != 3:
        raise ValueError("Acknowledged chat bitset must be exactly 3 bytes")
    writer.write(packet.acknowledged)
    writer.write_u8(packet.checksum)


def encode_chat_command(writer: BufferWriter, packet: ChatCommand | str) -> None:
    command = packet.command if isinstance(packet, ChatCommand) else packet
    writer.write_string(command.lstrip("/"))


def encode_use_entity(writer: BufferWriter, packet: UseEntity) -> None:
    writer.write_varint(packet.target)
    writer.write_varint(packet.mouse)
    if packet.mouse == EntityInteraction.INTERACT_AT:
        writer.write_f32(packet.x)
        writer.write_f32(packet.y)
        writer.write_f32(packet.z)
    if packet.mouse in {EntityInteraction.INTERACT, EntityInteraction.INTERACT_AT}:
        writer.write_varint(packet.hand)
    writer.write_bool(packet.sneaking)


def encode_block_dig(writer: BufferWriter, packet: BlockDig) -> None:
    writer.write_varint(packet.status)
    writer.write_position(*packet.location)
    writer.write_i8(packet.face)
    writer.write_varint(packet.sequence)


def encode_held_item_slot(writer: BufferWriter, packet: HeldItemSlot | int) -> None:
    slot_id = packet.slot_id if isinstance(packet, HeldItemSlot) else int(packet)
    if not 0 <= slot_id <= 8:
        raise ValueError("Hotbar slot must be between 0 and 8")
    writer.write_i16(slot_id)


def encode_arm_animation(writer: BufferWriter, packet: ArmAnimation | Hand | int) -> None:
    hand = packet.hand if isinstance(packet, ArmAnimation) else int(packet)
    writer.write_varint(hand)


def encode_block_place(writer: BufferWriter, packet: BlockPlace) -> None:
    writer.write_varint(packet.hand)
    writer.write_position(*packet.location)
    writer.write_varint(packet.direction)
    writer.write_f32(packet.cursor[0])
    writer.write_f32(packet.cursor[1])
    writer.write_f32(packet.cursor[2])
    writer.write_bool(packet.inside_block)
    writer.write_bool(packet.world_border_hit)
    writer.write_varint(packet.sequence)


def encode_use_item(writer: BufferWriter, packet: UseItem) -> None:
    writer.write_varint(packet.hand)
    writer.write_varint(packet.sequence)
    writer.write_f32(packet.yaw)
    writer.write_f32(packet.pitch)


def encode_client_command(writer: BufferWriter, packet: ClientCommand | ClientCommandAction | int) -> None:
    action_id = packet.action_id if isinstance(packet, ClientCommand) else int(packet)
    writer.write_varint(action_id)


def encode_close_window(writer: BufferWriter, packet: CloseWindow | int) -> None:
    window_id = packet.window_id if isinstance(packet, CloseWindow) else int(packet)
    writer.write_varint(window_id)


def encode_hashed_slot_option(writer: BufferWriter, item: HashedSlot | None) -> None:
    writer.write_bool(item is not None)
    if item is None:
        return
    writer.write_varint(item.item_id)
    writer.write_varint(item.item_count)
    writer.write_varint(len(item.components))
    for component_type, component_hash in item.components:
        writer.write_varint(component_type)
        writer.write_i32(component_hash)
    writer.write_varint(len(item.removed_components))
    for component_type in item.removed_components:
        writer.write_varint(component_type)


def encode_window_click(writer: BufferWriter, packet: WindowClick) -> None:
    writer.write_varint(packet.window_id)
    writer.write_varint(packet.state_id)
    writer.write_i16(packet.slot)
    writer.write_i8(packet.mouse_button)
    writer.write_varint(packet.mode)
    writer.write_varint(len(packet.changed_slots))
    for changed_slot in packet.changed_slots:
        writer.write_i16(changed_slot.slot)
        encode_hashed_slot_option(writer, changed_slot.item)
    encode_hashed_slot_option(writer, packet.cursor_item)


def encode_transfer(writer: BufferWriter, packet: Transfer) -> None:
    writer.write_string(packet.host)
    writer.write_varint(packet.port)


def decode_keep_alive(reader: BufferReader) -> PlayKeepAlive:
    return PlayKeepAlive(keep_alive_id=reader.read_i64())


def decode_global_position(reader: BufferReader) -> GlobalPosition:
    return GlobalPosition(dimension=reader.read_string(), position=reader.read_position())


def decode_spawn_info(reader: BufferReader) -> SpawnInfo:
    dimension = reader.read_varint()
    name = reader.read_string()
    hashed_seed = reader.read_i64()
    gamemode = reader.read_i8()
    previous_gamemode = reader.read_u8()
    is_debug = reader.read_bool()
    is_flat = reader.read_bool()
    death = decode_global_position(reader) if reader.read_bool() else None
    return SpawnInfo(
        dimension=dimension,
        name=name,
        hashed_seed=hashed_seed,
        gamemode=gamemode,
        previous_gamemode=previous_gamemode,
        is_debug=is_debug,
        is_flat=is_flat,
        death=death,
        portal_cooldown=reader.read_varint(),
    )


def decode_login_play(reader: BufferReader) -> LoginPlay:
    entity_id = reader.read_i32()
    is_hardcore = reader.read_bool()
    world_names = [reader.read_string() for _ in range(reader.read_varint())]
    return LoginPlay(
        entity_id=entity_id,
        is_hardcore=is_hardcore,
        world_names=world_names,
        max_players=reader.read_varint(),
        view_distance=reader.read_varint(),
        simulation_distance=reader.read_varint(),
        reduced_debug_info=reader.read_bool(),
        enable_respawn_screen=reader.read_bool(),
        do_limited_crafting=reader.read_bool(),
        world_state=decode_spawn_info(reader),
        enforces_secure_chat=reader.read_bool(),
    )


def decode_respawn(reader: BufferReader) -> Respawn:
    return Respawn(world_state=decode_spawn_info(reader), copy_metadata=reader.read_u8())


def decode_update_health(reader: BufferReader) -> UpdateHealth:
    return UpdateHealth(
        health=reader.read_f32(),
        food=reader.read_varint(),
        food_saturation=reader.read_f32(),
    )


def decode_experience(reader: BufferReader) -> Experience:
    return Experience(
        experience_bar=reader.read_f32(),
        level=reader.read_varint(),
        total_experience=reader.read_varint(),
    )


def decode_spawn_entity(reader: BufferReader) -> SpawnEntity:
    entity_id = reader.read_varint()
    object_uuid = reader.read_uuid()
    entity_type = reader.read_varint()
    x = reader.read_f64()
    y = reader.read_f64()
    z = reader.read_f64()
    tail = reader.read_remaining()
    tail_reader = BufferReader(tail)
    velocity = None
    pitch = None
    yaw = None
    head_pitch = None
    object_data = None

    # `lpVec3` is a protocol-native type in minecraft-data. Decode the common
    # shape when present, but keep the raw tail so unusual entity variants still
    # produce an event instead of breaking the read loop.
    if tail_reader.remaining() >= 9:
        velocity = tail_reader.read_lp_vec3()
        pitch = tail_reader.read_i8()
        yaw = tail_reader.read_i8()
        head_pitch = tail_reader.read_i8()
        if tail_reader.remaining() > 0:
            object_data = tail_reader.read_varint()

    return SpawnEntity(
        entity_id=entity_id,
        object_uuid=object_uuid,
        entity_type=entity_type,
        x=x,
        y=y,
        z=z,
        velocity=velocity,
        pitch=pitch,
        yaw=yaw,
        head_pitch=head_pitch,
        object_data=object_data,
        raw_tail=tail,
    )


def decode_entity_destroy(reader: BufferReader) -> EntityDestroy:
    return EntityDestroy(entity_ids=[reader.read_varint() for _ in range(reader.read_varint())])


def decode_rel_entity_move(reader: BufferReader) -> RelEntityMove:
    return RelEntityMove(
        entity_id=reader.read_varint(),
        dx=reader.read_i16(),
        dy=reader.read_i16(),
        dz=reader.read_i16(),
        on_ground=reader.read_bool(),
    )


def decode_entity_move_look(reader: BufferReader) -> EntityMoveLook:
    return EntityMoveLook(
        entity_id=reader.read_varint(),
        dx=reader.read_i16(),
        dy=reader.read_i16(),
        dz=reader.read_i16(),
        yaw=reader.read_i8(),
        pitch=reader.read_i8(),
        on_ground=reader.read_bool(),
    )


def decode_entity_look(reader: BufferReader) -> EntityLook:
    return EntityLook(
        entity_id=reader.read_varint(),
        yaw=reader.read_i8(),
        pitch=reader.read_i8(),
        on_ground=reader.read_bool(),
    )


def decode_entity_teleport(reader: BufferReader) -> EntityTeleport:
    return EntityTeleport(
        entity_id=reader.read_varint(),
        x=reader.read_f64(),
        y=reader.read_f64(),
        z=reader.read_f64(),
        yaw=reader.read_i8(),
        pitch=reader.read_i8(),
        on_ground=reader.read_bool(),
    )


def decode_entity_head_rotation(reader: BufferReader) -> EntityHeadRotation:
    return EntityHeadRotation(entity_id=reader.read_varint(), head_yaw=reader.read_i8())


def decode_entity_velocity(reader: BufferReader) -> EntityVelocity:
    entity_id = reader.read_varint()
    raw_velocity = reader.read_remaining()
    velocity = None
    if len(raw_velocity) >= 6:
        velocity_reader = BufferReader(raw_velocity)
        velocity = velocity_reader.read_lp_vec3()
    return EntityVelocity(entity_id=entity_id, velocity=velocity, raw_velocity=raw_velocity)


def decode_entity_metadata(reader: BufferReader) -> EntityMetadata:
    return EntityMetadata(entity_id=reader.read_varint(), raw_metadata=reader.read_remaining())


def decode_entity_status(reader: BufferReader) -> EntityStatus:
    return EntityStatus(entity_id=reader.read_i32(), status=reader.read_u8())


def decode_sync_entity_position(reader: BufferReader) -> SyncEntityPosition:
    payload = reader.read_remaining()
    try:
        return _decode_sync_entity_position_payload(payload, id_is_varint=True)
    except (ProtocolError, ValueError):
        return _decode_sync_entity_position_payload(payload, id_is_varint=False)


def _decode_sync_entity_position_payload(payload: bytes, *, id_is_varint: bool) -> SyncEntityPosition:
    reader = BufferReader(payload)
    entity_id = reader.read_varint() if id_is_varint else reader.read_i32()
    if reader.remaining() != 57:
        raise ProtocolError("unexpected sync_entity_position payload size")
    position = (reader.read_f64(), reader.read_f64(), reader.read_f64())
    velocity = (reader.read_f64(), reader.read_f64(), reader.read_f64())
    yaw = reader.read_f32()
    pitch = reader.read_f32()
    on_ground = reader.read_bool()
    if reader.remaining() != 0:
        raise ProtocolError("trailing sync_entity_position bytes")
    return SyncEntityPosition(
        entity_id=entity_id,
        position=position,
        velocity=velocity,
        yaw=yaw,
        pitch=pitch,
        on_ground=on_ground,
    )


def decode_player_info_update_payload(payload: bytes) -> PlayerInfoUpdate:
    """Decode the 1.21.11 Player Info Update payload."""

    return decode_player_info_update(BufferReader(payload))


def decode_player_info_update(reader: BufferReader) -> PlayerInfoUpdate:
    actions = reader.read_u8()
    entries: list[PlayerInfoEntry] = []
    for _ in range(reader.read_varint()):
        player_uuid = reader.read_uuid()
        name = None
        game_mode = None
        listed = None
        latency = None
        display_name_snbt = None
        list_priority = None
        hat_visible = None

        if actions & 0x01:
            name = reader.read_string(16)
            for _prop in range(reader.read_varint()):
                reader.read_string(64)
                reader.read_string()
                if reader.read_bool():
                    reader.read_string(1024)
        if actions & 0x02 and reader.read_bool():
            reader.read_uuid()
            reader.read_i64()
            reader.read_byte_array()
            reader.read_byte_array()
        if actions & 0x04:
            game_mode = reader.read_varint()
        if actions & 0x08:
            listed = reader.read_bool()
        if actions & 0x10:
            latency = reader.read_varint()
        if actions & 0x20 and reader.read_bool():
            parsed = parse_nbt(reader.data[reader.offset:], require_all=False)
            display_name_snbt = parsed.to_snbt()
            reader.read(parsed.consumed)
        if actions & 0x40:
            list_priority = reader.read_varint()
        if actions & 0x80:
            hat_visible = reader.read_bool()

        entries.append(
            PlayerInfoEntry(
                player_uuid=player_uuid,
                name=name,
                game_mode=game_mode,
                listed=listed,
                latency=latency,
                display_name_snbt=display_name_snbt,
                list_priority=list_priority,
                hat_visible=hat_visible,
            )
        )
    return PlayerInfoUpdate(actions=actions, entries=entries)


def decode_player_remove(reader: BufferReader) -> PlayerRemove:
    return PlayerRemove([reader.read_uuid() for _ in range(reader.read_varint())])


def decode_open_window(reader: BufferReader) -> OpenWindow:
    return OpenWindow(
        window_id=reader.read_varint(),
        inventory_type=reader.read_varint(),
        raw_title=reader.read_remaining(),
    )


def decode_close_window(reader: BufferReader) -> CloseWindow:
    return CloseWindow(window_id=reader.read_varint())


def decode_set_slot(reader: BufferReader) -> SetSlot:
    return SetSlot(
        window_id=reader.read_varint(),
        state_id=reader.read_varint(),
        slot=reader.read_i16(),
        raw_item=reader.read_remaining(),
    )


def decode_window_items(reader: BufferReader) -> WindowItems:
    return WindowItems(
        window_id=reader.read_varint(),
        state_id=reader.read_varint(),
        raw_items=reader.read_remaining(),
    )


def decode_clientbound_held_item_slot(reader: BufferReader) -> ClientboundHeldItemSlot:
    return ClientboundHeldItemSlot(slot=reader.read_varint())


def decode_set_player_inventory(reader: BufferReader) -> SetPlayerInventory:
    return SetPlayerInventory(slot=reader.read_varint(), raw_item=reader.read_remaining())


def decode_block_change(reader: BufferReader) -> BlockChange:
    return BlockChange(location=reader.read_position(), block_state_id=reader.read_varint())


def decode_map_chunk(reader: BufferReader) -> MapChunk:
    chunk_x = reader.read_i32()
    chunk_z = reader.read_i32()
    heightmaps = []
    for _ in range(reader.read_varint()):
        heightmaps.append(
            Heightmap(
                heightmap_type=reader.read_varint(),
                data=[reader.read_i64() for _ in range(reader.read_varint())],
            )
        )
    chunk_data = reader.read_byte_array()
    raw_tail = reader.read_remaining()
    block_entities, raw_light_data = _decode_chunk_tail(chunk_x, chunk_z, raw_tail)
    return MapChunk(
        chunk_x=chunk_x,
        chunk_z=chunk_z,
        heightmaps=heightmaps,
        chunk_data=chunk_data,
        raw_tail=raw_tail,
        block_entities=block_entities,
        raw_light_data=raw_light_data,
    )


def decode_unload_chunk(reader: BufferReader) -> UnloadChunk:
    chunk_z = reader.read_i32()
    chunk_x = reader.read_i32()
    return UnloadChunk(chunk_x=chunk_x, chunk_z=chunk_z)


def decode_multi_block_change(reader: BufferReader) -> MultiBlockChange:
    raw_section = reader.read_u64()
    section_x = _to_signed(raw_section >> 42, 22)
    section_z = _to_signed((raw_section >> 20) & 0x3FFFFF, 22)
    section_y = _to_signed(raw_section & 0xFFFFF, 20)
    raw_records = [reader.read_varint() for _ in range(reader.read_varint())]
    records = [
        MultiBlockChangeRecord(x=x, y=y, z=z, block_state_id=state_id)
        for x, y, z, state_id in (unpack_block_state_record(record) for record in raw_records)
    ]
    return MultiBlockChange(section=(section_x, section_y, section_z), records=records, raw_records=raw_records)


def decode_block_action(reader: BufferReader) -> BlockAction:
    return BlockAction(
        location=reader.read_position(),
        byte1=reader.read_u8(),
        byte2=reader.read_u8(),
        block_id=reader.read_varint(),
    )


def decode_block_break_animation(reader: BufferReader) -> BlockBreakAnimation:
    return BlockBreakAnimation(
        entity_id=reader.read_varint(),
        location=reader.read_position(),
        destroy_stage=reader.read_i8(),
    )


def decode_tile_entity_data(reader: BufferReader) -> TileEntityData:
    return TileEntityData(
        location=reader.read_position(),
        action=reader.read_varint(),
        raw_nbt=reader.read_remaining(),
    )


def decode_update_time(reader: BufferReader) -> UpdateTime:
    return UpdateTime(age=reader.read_i64(), time=reader.read_i64(), tick_day_time=reader.read_bool())


def decode_transfer(reader: BufferReader) -> Transfer:
    return Transfer(host=reader.read_string(), port=reader.read_varint())


def _to_signed(value: int, bits: int) -> int:
    sign_bit = 1 << (bits - 1)
    return value - (1 << bits) if value & sign_bit else value


def _decode_chunk_tail(
    chunk_x: int,
    chunk_z: int,
    raw_tail: bytes,
) -> tuple[list[ChunkBlockEntity], bytes]:
    reader = BufferReader(raw_tail)
    try:
        block_entities = []
        for _ in range(reader.read_varint()):
            packed_xz = reader.read_u8()
            y = reader.read_i16()
            block_entity_type = reader.read_varint()
            raw_nbt = _read_anonymous_nbt_bytes(reader)
            block_entities.append(
                ChunkBlockEntity(
                    x=chunk_x * 16 + (packed_xz >> 4),
                    y=y,
                    z=chunk_z * 16 + (packed_xz & 0xF),
                    block_entity_type=block_entity_type,
                    raw_nbt=raw_nbt,
                )
            )
        return block_entities, reader.read_remaining()
    except (ProtocolError, NBTParseError, ValueError, IndexError):
        return [], raw_tail


def _read_anonymous_nbt_bytes(reader: BufferReader) -> bytes:
    start = reader.offset
    parsed = parse_nbt(reader.data[start:], named_root=False, require_all=False)
    reader.offset = start + parsed.consumed
    return reader.data[start : reader.offset]


def decode_position(reader: BufferReader) -> PlayPosition:
    return PlayPosition(
        teleport_id=reader.read_varint(),
        x=reader.read_f64(),
        y=reader.read_f64(),
        z=reader.read_f64(),
        dx=reader.read_f64(),
        dy=reader.read_f64(),
        dz=reader.read_f64(),
        yaw=reader.read_f32(),
        pitch=reader.read_f32(),
        flags=reader.read_u32(),
    )


PLAY_CLIENTBOUND_NAMES = {
    0x00: "bundle_delimiter",
    0x01: "spawn_entity",
    0x02: "animation",
    0x03: "statistics",
    0x04: "acknowledge_player_digging",
    0x05: "block_break_animation",
    0x06: "tile_entity_data",
    0x07: "block_action",
    0x08: "block_change",
    0x09: "boss_bar",
    0x0A: "difficulty",
    0x0B: "chunk_batch_finished",
    0x0C: "chunk_batch_start",
    0x0D: "chunk_biomes",
    0x0E: "clear_titles",
    0x0F: "tab_complete",
    0x10: "declare_commands",
    0x11: "close_window",
    0x12: "window_items",
    0x13: "craft_progress_bar",
    0x14: "set_slot",
    0x15: "cookie_request",
    0x16: "set_cooldown",
    0x17: "chat_suggestions",
    0x18: "custom_payload",
    0x19: "damage_event",
    0x1A: "debug_block_value",
    0x1B: "debug_chunk_value",
    0x1C: "debug_entity_value",
    0x1D: "debug_event",
    0x1E: "debug_sample",
    0x1F: "hide_message",
    0x20: "kick_disconnect",
    0x21: "profileless_chat",
    0x22: "entity_status",
    0x23: "sync_entity_position",
    0x24: "explosion",
    0x25: "unload_chunk",
    0x26: "game_state_change",
    0x27: "game_test_highlight_pos",
    0x28: "open_horse_window",
    0x29: "hurt_animation",
    0x2A: "initialize_world_border",
    0x2B: "keep_alive",
    0x2C: "map_chunk",
    0x2D: "world_event",
    0x2E: "world_particles",
    0x2F: "update_light",
    0x30: "login",
    0x31: "map",
    0x32: "trade_list",
    0x33: "rel_entity_move",
    0x34: "entity_move_look",
    0x35: "move_minecart",
    0x36: "entity_look",
    0x37: "vehicle_move",
    0x38: "open_book",
    0x39: "open_window",
    0x3A: "open_sign_entity",
    0x3B: "ping",
    0x3C: "ping_response",
    0x3D: "craft_recipe_response",
    0x3E: "abilities",
    0x3F: "player_chat",
    0x40: "end_combat_event",
    0x41: "enter_combat_event",
    0x42: "death_combat_event",
    0x43: "player_remove",
    0x44: "player_info",
    0x45: "face_player",
    0x46: "position",
    0x47: "player_rotation",
    0x48: "recipe_book_add",
    0x49: "recipe_book_remove",
    0x4A: "recipe_book_settings",
    0x4B: "entity_destroy",
    0x4C: "remove_entity_effect",
    0x4D: "reset_score",
    0x4E: "remove_resource_pack",
    0x4F: "add_resource_pack",
    0x50: "respawn",
    0x51: "entity_head_rotation",
    0x52: "multi_block_change",
    0x53: "select_advancement_tab",
    0x54: "server_data",
    0x55: "action_bar",
    0x56: "world_border_center",
    0x57: "world_border_lerp_size",
    0x58: "world_border_size",
    0x59: "world_border_warning_delay",
    0x5A: "world_border_warning_reach",
    0x5B: "camera",
    0x5C: "update_view_position",
    0x5D: "update_view_distance",
    0x5E: "set_cursor_item",
    0x5F: "spawn_position",
    0x60: "scoreboard_display_objective",
    0x61: "entity_metadata",
    0x62: "attach_entity",
    0x63: "entity_velocity",
    0x64: "entity_equipment",
    0x65: "experience",
    0x66: "update_health",
    0x67: "held_item_slot",
    0x68: "scoreboard_objective",
    0x69: "set_passengers",
    0x6A: "set_player_inventory",
    0x6B: "teams",
    0x6C: "scoreboard_score",
    0x6D: "simulation_distance",
    0x6E: "set_title_subtitle",
    0x6F: "update_time",
    0x70: "set_title_text",
    0x71: "set_title_time",
    0x72: "entity_sound_effect",
    0x73: "sound_effect",
    0x74: "start_configuration",
    0x75: "stop_sound",
    0x76: "store_cookie",
    0x77: "system_chat",
    0x78: "playerlist_header",
    0x79: "nbt_query_response",
    0x7A: "collect",
    0x7B: "entity_teleport",
    0x7C: "test_instance_block_status",
    0x7D: "set_ticking_state",
    0x7E: "step_tick",
    0x7F: "transfer",
    0x80: "advancements",
    0x81: "entity_update_attributes",
    0x82: "entity_effect",
    0x83: "declare_recipes",
    0x84: "tags",
    0x85: "set_projectile_power",
    0x86: "custom_report_details",
    0x87: "server_links",
    0x88: "tracked_waypoint",
    0x89: "clear_dialog",
    0x8A: "show_dialog",
}

PLAY_SERVERBOUND_NAMES = {
    0x00: "teleport_confirm",
    0x01: "query_block_nbt",
    0x02: "select_bundle_item",
    0x03: "set_difficulty",
    0x04: "change_gamemode",
    0x05: "message_acknowledgement",
    0x06: "chat_command",
    0x07: "chat_command_signed",
    0x08: "chat_message",
    0x09: "chat_session_update",
    0x0A: "chunk_batch_received",
    0x0B: "client_command",
    0x0C: "tick_end",
    0x0D: "settings",
    0x0E: "tab_complete",
    0x0F: "configuration_acknowledged",
    0x10: "enchant_item",
    0x11: "window_click",
    0x12: "close_window",
    0x13: "set_slot_state",
    0x14: "cookie_response",
    0x15: "custom_payload",
    0x16: "debug_subscription_request",
    0x17: "edit_book",
    0x18: "query_entity_nbt",
    0x19: "use_entity",
    0x1A: "generate_structure",
    0x1B: "keep_alive",
    0x1C: "lock_difficulty",
    0x1D: "position",
    0x1E: "position_look",
    0x1F: "look",
    0x20: "flying",
    0x21: "vehicle_move",
    0x22: "steer_boat",
    0x23: "pick_item_from_block",
    0x24: "pick_item_from_entity",
    0x25: "ping_request",
    0x26: "craft_recipe_request",
    0x27: "abilities",
    0x28: "block_dig",
    0x29: "entity_action",
    0x2A: "player_input",
    0x2B: "player_loaded",
    0x2C: "pong",
    0x2D: "recipe_book",
    0x2E: "displayed_recipe",
    0x2F: "name_item",
    0x30: "resource_pack_receive",
    0x31: "advancement_tab",
    0x32: "select_trade",
    0x33: "set_beacon_effect",
    0x34: "held_item_slot",
    0x35: "update_command_block",
    0x36: "update_command_block_minecart",
    0x37: "set_creative_slot",
    0x38: "update_jigsaw_block",
    0x39: "update_structure_block",
    0x3A: "set_test_block",
    0x3B: "update_sign",
    0x3C: "arm_animation",
    0x3D: "spectate",
    0x3E: "test_instance_block_action",
    0x3F: "block_place",
    0x40: "use_item",
    0x41: "custom_click_action",
}


def _definition_for_clientbound(packet_id: int, name: str) -> PacketDefinition:
    decoder = None
    decoders = {
        "bundle_delimiter": lambda _reader: None,
        "spawn_entity": decode_spawn_entity,
        "block_break_animation": decode_block_break_animation,
        "tile_entity_data": decode_tile_entity_data,
        "block_action": decode_block_action,
        "block_change": decode_block_change,
        "unload_chunk": decode_unload_chunk,
        "close_window": decode_close_window,
        "window_items": decode_window_items,
        "set_slot": decode_set_slot,
        "set_player_inventory": decode_set_player_inventory,
        "map_chunk": decode_map_chunk,
        "login": decode_login_play,
        "rel_entity_move": decode_rel_entity_move,
        "entity_move_look": decode_entity_move_look,
        "entity_look": decode_entity_look,
        "position": decode_position,
        "entity_destroy": decode_entity_destroy,
        "respawn": decode_respawn,
        "entity_head_rotation": decode_entity_head_rotation,
        "multi_block_change": decode_multi_block_change,
        "entity_metadata": decode_entity_metadata,
        "entity_velocity": decode_entity_velocity,
        "entity_status": decode_entity_status,
        "player_remove": decode_player_remove,
        "sync_entity_position": decode_sync_entity_position,
        "player_info": decode_player_info_update,
        "experience": decode_experience,
        "update_health": decode_update_health,
        "held_item_slot": decode_clientbound_held_item_slot,
        "update_time": decode_update_time,
        "transfer": decode_transfer,
        "entity_teleport": decode_entity_teleport,
        "keep_alive": decode_keep_alive,
        "open_window": decode_open_window,
    }
    decoder = decoders.get(name)
    encoder = encode_transfer if name == "transfer" else None
    return PacketDefinition(
        packet_id=packet_id,
        name=name,
        state=ProtocolState.PLAY,
        direction=PacketDirection.TO_CLIENT,
        encoder=encoder,
        decoder=decoder,
    )


def _definition_for_serverbound(packet_id: int, name: str) -> PacketDefinition:
    encoder = None
    if name == "keep_alive":
        encoder = encode_keep_alive
    elif name == "teleport_confirm":
        encoder = encode_teleport_confirm
    elif name == "configuration_acknowledged":
        encoder = encode_empty
    elif name == "player_loaded":
        encoder = encode_empty
    elif name == "chat_command":
        encoder = encode_chat_command
    elif name == "chat_message":
        encoder = encode_chat_message
    elif name == "client_command":
        encoder = encode_client_command
    elif name == "close_window":
        encoder = encode_close_window
    elif name == "window_click":
        encoder = encode_window_click
    elif name == "use_entity":
        encoder = encode_use_entity
    elif name == "position":
        encoder = encode_position
    elif name == "position_look":
        encoder = encode_position_look
    elif name == "look":
        encoder = encode_look
    elif name == "flying":
        encoder = encode_flying
    elif name == "block_dig":
        encoder = encode_block_dig
    elif name == "held_item_slot":
        encoder = encode_held_item_slot
    elif name == "arm_animation":
        encoder = encode_arm_animation
    elif name == "block_place":
        encoder = encode_block_place
    elif name == "use_item":
        encoder = encode_use_item
    return PacketDefinition(
        packet_id=packet_id,
        name=name,
        state=ProtocolState.PLAY,
        direction=PacketDirection.TO_SERVER,
        encoder=encoder,
    )


PLAY_PACKETS = [
    *[
        _definition_for_clientbound(packet_id, name)
        for packet_id, name in PLAY_CLIENTBOUND_NAMES.items()
    ],
    *[
        _definition_for_serverbound(packet_id, name)
        for packet_id, name in PLAY_SERVERBOUND_NAMES.items()
    ],
]
