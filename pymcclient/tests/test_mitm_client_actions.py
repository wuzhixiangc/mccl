from __future__ import annotations

from typing import Any

from pymcclient import MinecraftMitmProxy
from pymcclient.mitm import MitmActiveSession, MitmConnectionContext, MitmDirection, MitmRawPacket
from pymcclient.packets.all import create_default_registry
from pymcclient.packets.handshaking import Handshake
from pymcclient.packets.play import CloseWindow, Direction, Hand, MapChunk, OpenWindow, SetSlot, Transfer, WindowItems
from pymcclient.packets.registry import PacketDirection, ProtocolState
from pymcclient.protocol.framing import PacketFramer
from pymcclient.protocol.types import BufferReader, BufferWriter
from pymcclient.world import WorldCache


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)


def proxy_with_session() -> tuple[MinecraftMitmProxy, FakeSocket]:
    proxy = MinecraftMitmProxy()
    fake_socket = FakeSocket()
    proxy._active_session = MitmActiveSession(
        context=MitmConnectionContext(1, ("127.0.0.1", 1234), ("127.0.0.1", 25565)),
        server_socket=fake_socket,
        server_write_framer=PacketFramer(),
        registry=proxy.registry,
        world=WorldCache(min_section_y=0),
    )
    return proxy, fake_socket


def test_mitm_actions_inject_expected_packets() -> None:
    proxy, fake_socket = proxy_with_session()

    proxy.move_and_look(1.0, 2.0, 3.0, 90.0, 45.0, horizontal_collision=True)
    proxy.chat("hello")
    proxy.command("/list")
    proxy.close_window(7)
    proxy.active_session.current_window_id = 7
    proxy.active_session.current_window_state_id = 3
    proxy.click_menu_slot(12)
    proxy.attack(42)
    proxy.interact_entity(43, hand=Hand.OFF)
    proxy.select_hotbar_slot(2)
    proxy.drop_item()

    names = [decode_sent_name(proxy, data) for data in fake_socket.sent]
    assert names == [
        "position_look",
        "chat_message",
        "chat_command",
        "close_window",
        "window_click",
        "use_entity",
        "arm_animation",
        "use_entity",
        "held_item_slot",
        "block_dig",
    ]
    assert proxy.active_session.position == (1.0, 2.0, 3.0)
    assert proxy.active_session.rotation == (90.0, 45.0)
    assert proxy.active_session.selected_hotbar_slot == 2
    window_click = decode_raw_frame(fake_socket.sent[4])
    assert window_click.payload == b"\x07\x03\x00\x0c\x00\x00\x00\x00"


def test_mitm_sequence_methods_match_client_behavior() -> None:
    proxy, fake_socket = proxy_with_session()
    proxy.active_session.rotation = (20.0, 30.0)

    proxy.use_block(1, 64, 2, face=Direction.UP)
    proxy.use_item()
    proxy.swap_offhand()

    decoded = [decode_sent_packet(proxy, data) for data in fake_socket.sent]
    assert [name for name, _packet in decoded] == ["block_place", "use_item", "block_dig"]
    assert block_place_sequence(decoded[0][1].payload) == 1
    assert use_item_sequence_and_yaw(decoded[1][1].payload) == (2, 20.0)
    assert block_dig_sequence(decoded[2][1].payload) == 3


def test_mitm_actions_require_active_play_session() -> None:
    proxy = MinecraftMitmProxy()

    try:
        proxy.chat("hello")
    except RuntimeError as exc:
        assert "No active MITM play session" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError without an active session")


def test_mitm_world_query_helpers_use_session_cache() -> None:
    proxy, _fake_socket = proxy_with_session()
    session = proxy.active_session
    session.world.load_chunk(0, 0, make_single_section_chunk(1))
    session.world.set_block(1, 2, 3, 2)
    session.position = (1.0, 3.0, 3.0)

    assert proxy.get_block(0, 0, 0) == 1
    assert proxy.get_block_info(0, 0, 0).name == "stone"
    assert proxy.get_block_under_player() == 2
    assert (1, 2, 3) in proxy.find_blocks(2)
    assert proxy.is_chunk_loaded(0, 0)


def test_mitm_server_packet_handler_updates_session_state_and_world() -> None:
    proxy, _fake_socket = proxy_with_session()
    proxy.cache_world = True
    position_id, position_payload = 0x46, make_position_payload()
    block_id, block_payload = 0x08, make_block_change_payload((1, 2, 3), 4)
    chunk = MapChunk(0, 0, [], make_single_section_chunk(1), b"")

    proxy.active_session.world.load_chunk(chunk.chunk_x, chunk.chunk_z, chunk.chunk_data)
    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(position_id, position_payload))
    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(block_id, block_payload))

    assert proxy.active_session.position == (4.0, 5.0, 6.0)
    assert proxy.active_session.rotation == (90.0, 45.0)
    assert proxy.get_block(1, 2, 3) == 4


def test_mitm_server_packet_handler_updates_container_state() -> None:
    proxy, _fake_socket = proxy_with_session()
    session = proxy.active_session

    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(0x39, make_open_window_payload(4, 2)))
    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(0x12, make_window_items_payload(4, 8)))
    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(0x14, make_set_slot_payload(4, 9, 12)))

    assert session.current_window_id == 4
    assert session.current_window_state_id == 9
    assert session.raw_window_items.endswith(b"raw-items")
    assert session.window_slots[12] == b"raw-item"

    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(0x11, make_close_window_payload(4)))
    assert session.current_window_id is None
    assert session.current_window_state_id == 0


def test_mitm_inventory_query_and_action_helpers() -> None:
    proxy, fake_socket = proxy_with_session()
    session = proxy.active_session
    raw_items = make_valid_window_items_payload(0, 6, 46, 39, count=1, item_id=1234)

    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(0x12, raw_items))
    proxy._handle_server_packet(
        ProtocolState.PLAY,
        frame_from_payload(0x6A, make_set_player_inventory_payload(0, 2, 2222)),
    )
    proxy.select_hotbar_slot(3)
    proxy.quick_move_slot(3, window_id=0)
    proxy.swap_with_hotbar(4, 5, window_id=0)
    proxy.drop_window_slot(6, window_id=0, entire_stack=True)

    assert session.current_window_id is None
    assert session.current_window_state_id == 6
    hotbar_three = proxy.get_hotbar_slot(3)
    assert hotbar_three is not None
    assert hotbar_three.item.item_id == 1234
    assert proxy.get_selected_item() == hotbar_three
    assert proxy.get_hotbar_slot(0).item.item_id == 2222
    assert proxy.view_inventory() is session.inventory
    names = [decode_sent_name(proxy, data) for data in fake_socket.sent]
    assert names == ["held_item_slot", "window_click", "window_click", "window_click"]
    first_click = decode_raw_frame(fake_socket.sent[1])
    assert window_click_window_and_state(first_click.payload) == (0, 6)


def test_mitm_select_hotbar_slot_validates_before_sending_packet() -> None:
    proxy, fake_socket = proxy_with_session()

    try:
        proxy.select_hotbar_slot(9)
    except ValueError as exc:
        assert "slot must be between 0 and 8" in str(exc)
    else:
        raise AssertionError("Expected invalid hotbar slot to raise ValueError")

    assert fake_socket.sent == []
    assert proxy.active_session.selected_hotbar_slot == 0


def test_mitm_server_packet_handler_resets_state_on_play_login() -> None:
    proxy, _fake_socket = proxy_with_session()
    session = proxy.active_session
    switches = []
    proxy.on_event("server_switch", lambda ctx: switches.append(ctx))
    session.current_window_id = 4
    session.current_window_state_id = 9
    session.window_slots[12] = b"raw-item"
    session.raw_window_items = b"raw-items"
    session.world.set_block(1, 2, 3, 4)
    session.position = (1.0, 2.0, 3.0)

    proxy._handle_server_packet(ProtocolState.PLAY, frame_from_payload(0x30, make_login_play_payload()))

    assert switches == [session.context]
    assert session.current_window_id is None
    assert session.current_window_state_id == 0
    assert session.window_slots == {}
    assert session.raw_window_items == b""
    assert session.world.loaded_chunks() == []
    assert session.position is None


def test_mitm_state_transitions_wait_for_login_ack_before_configuration() -> None:
    proxy, _fake_socket = proxy_with_session()
    proxy._active_session = None
    context = MitmConnectionContext(1, ("127.0.0.1", 1234), ("127.0.0.1", 25565))
    context.client_state = ProtocolState.LOGIN
    context.server_state = ProtocolState.LOGIN
    read_framer = PacketFramer()
    write_framer = PacketFramer()
    fake_socket = FakeSocket()

    proxy._update_state_and_compression(
        frame_from_payload(0x02, make_login_success_payload()),
        ProtocolState.LOGIN,
        MitmDirection.SERVER_TO_CLIENT,
        read_framer,
        write_framer,
        context,
        None,  # type: ignore[arg-type]
        fake_socket,  # type: ignore[arg-type]
        write_framer,
    )
    assert context.client_state == ProtocolState.LOGIN
    assert proxy.active_session is None

    context.client_state = ProtocolState.LOGIN
    context.server_state = ProtocolState.LOGIN
    proxy._update_state_and_compression(
        frame_from_payload(0x03, b""),
        ProtocolState.LOGIN,
        MitmDirection.CLIENT_TO_SERVER,
        read_framer,
        write_framer,
        context,
        None,  # type: ignore[arg-type]
        fake_socket,  # type: ignore[arg-type]
        write_framer,
    )
    assert context.client_state == ProtocolState.CONFIGURATION
    assert proxy.active_session is None

    proxy._update_state_and_compression(
        frame_from_payload(0x03, b""),
        ProtocolState.CONFIGURATION,
        MitmDirection.CLIENT_TO_SERVER,
        read_framer,
        write_framer,
        context,
        None,  # type: ignore[arg-type]
        fake_socket,  # type: ignore[arg-type]
        write_framer,
    )
    assert context.client_state == ProtocolState.PLAY
    assert proxy.active_session is not None


def test_mitm_enters_configuration_after_play_configuration_acknowledged() -> None:
    proxy, _fake_socket = proxy_with_session()
    context = MitmConnectionContext(1, ("127.0.0.1", 1234), ("127.0.0.1", 25565))
    context.client_state = ProtocolState.PLAY
    context.server_state = ProtocolState.PLAY
    started = []
    proxy.on_event("configuration_started", lambda ctx: started.append(ctx))

    proxy._update_state_and_compression(
        frame_from_payload(0x74, b""),
        ProtocolState.PLAY,
        MitmDirection.SERVER_TO_CLIENT,
        PacketFramer(),
        PacketFramer(),
        context,
        None,  # type: ignore[arg-type]
        FakeSocket(),  # type: ignore[arg-type]
        PacketFramer(),
    )
    assert context.client_state == ProtocolState.PLAY
    assert context.server_state == ProtocolState.PLAY

    proxy._update_state_and_compression(
        frame_from_payload(0x0F, b""),
        ProtocolState.PLAY,
        MitmDirection.CLIENT_TO_SERVER,
        PacketFramer(),
        PacketFramer(),
        context,
        None,  # type: ignore[arg-type]
        FakeSocket(),  # type: ignore[arg-type]
        PacketFramer(),
    )

    assert context.client_state == ProtocolState.CONFIGURATION
    assert context.server_state == ProtocolState.CONFIGURATION
    assert started == [context]


def test_mitm_rewrites_transfer_to_public_proxy_address() -> None:
    proxy = MinecraftMitmProxy(
        listen_host="127.0.0.1",
        listen_port=25565,
        public_host="proxy.example",
        public_port=25566,
    )
    context = MitmConnectionContext(1, ("127.0.0.1", 1234), ("origin.example", 25565))
    packet_id, payload = proxy.registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        "transfer",
        Transfer("target.example", 25570),
    )
    transfers = []
    proxy.on_event("transfer", lambda ctx: transfers.append(ctx.transfer_target))

    rewritten = proxy._rewrite_transfer_packet(context, ProtocolState.PLAY, MitmRawPacket(packet_id, payload))
    decoded = proxy.registry.decode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        rewritten.packet_id,
        rewritten.payload,
    )

    assert decoded == Transfer("proxy.example", 25566)
    assert context.transfer_target == ("target.example", 25570)
    assert context.transfer_public_address == ("proxy.example", 25566)
    assert transfers == [("target.example", 25570)]


def test_mitm_can_preserve_transfer_when_following_disabled() -> None:
    proxy = MinecraftMitmProxy(follow_transfers=False)
    context = MitmConnectionContext(1, ("127.0.0.1", 1234), ("origin.example", 25565))
    packet_id, payload = proxy.registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        "transfer",
        Transfer("target.example", 25570),
    )
    original = MitmRawPacket(packet_id, payload)

    rewritten = proxy._rewrite_transfer_packet(context, ProtocolState.PLAY, original)

    assert rewritten is original
    assert context.transfer_target is None


def test_mitm_rewrites_configuration_transfer_to_public_proxy_address() -> None:
    proxy = MinecraftMitmProxy(public_host="proxy.example", public_port=25566)
    context = MitmConnectionContext(1, ("127.0.0.1", 1234), ("origin.example", 25565))
    packet_id, payload = proxy.registry.encode(
        ProtocolState.CONFIGURATION,
        PacketDirection.TO_CLIENT,
        "transfer",
        Transfer("target.example", 25570),
    )

    rewritten = proxy._rewrite_transfer_packet(context, ProtocolState.CONFIGURATION, MitmRawPacket(packet_id, payload))
    decoded = proxy.registry.decode(
        ProtocolState.CONFIGURATION,
        PacketDirection.TO_CLIENT,
        rewritten.packet_id,
        rewritten.payload,
    )

    assert rewritten.packet_id == 0x0B
    assert decoded == Transfer("proxy.example", 25566)
    assert context.transfer_target == ("target.example", 25570)


def test_mitm_transfer_intent_uses_recorded_target_once() -> None:
    proxy = MinecraftMitmProxy(remote_host="origin.example", remote_port=25565)
    context = MitmConnectionContext(1, ("127.0.0.1", 1234), ("origin.example", 25565))
    proxy._pending_transfer_target = ("target.example", 25570)
    packet_id, payload = proxy.registry.encode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        "set_protocol",
        Handshake("proxy.example", 25566, next_state=3),
    )

    target = proxy._remote_for_initial_handshake(context, frame_from_payload(packet_id, payload))
    fallback = proxy._remote_for_initial_handshake(context, frame_from_payload(packet_id, payload))

    assert target == ("target.example", 25570)
    assert fallback == ("origin.example", 25565)
    assert context.transfer_intent is True
    assert context.transfer_target == ("target.example", 25570)


def decode_sent_name(proxy: MinecraftMitmProxy, raw_frame: bytes) -> str:
    name, _packet = decode_sent_packet(proxy, raw_frame)
    return name


def decode_sent_packet(proxy: MinecraftMitmProxy, raw_frame: bytes) -> tuple[str, Any]:
    frame = decode_raw_frame(raw_frame)
    definition = proxy.registry.get_by_id(ProtocolState.PLAY, PacketDirection.TO_SERVER, frame.packet_id)
    assert definition is not None
    return definition.name, proxy.registry.decode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        frame.packet_id,
        frame.payload,
    )


def decode_raw_frame(raw_frame: bytes):
    reader = BufferReader(raw_frame)
    length = reader.read_varint()
    body = reader.read(length)
    return PacketFramer().decode_body(body)


def frame_from_payload(packet_id: int, payload: bytes):
    from pymcclient.protocol.framing import PacketFrame

    return PacketFrame(packet_id, payload)


def block_place_sequence(payload: bytes) -> int:
    reader = BufferReader(payload)
    reader.read_varint()
    reader.read_position()
    reader.read_varint()
    reader.read_f32()
    reader.read_f32()
    reader.read_f32()
    reader.read_bool()
    reader.read_bool()
    return reader.read_varint()


def use_item_sequence_and_yaw(payload: bytes) -> tuple[int, float]:
    reader = BufferReader(payload)
    reader.read_varint()
    sequence = reader.read_varint()
    yaw = reader.read_f32()
    return sequence, yaw


def block_dig_sequence(payload: bytes) -> int:
    reader = BufferReader(payload)
    reader.read_varint()
    reader.read_position()
    reader.read_i8()
    return reader.read_varint()


def make_position_payload() -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(1)
    writer.write_f64(4.0)
    writer.write_f64(5.0)
    writer.write_f64(6.0)
    writer.write_f64(0.0)
    writer.write_f64(0.0)
    writer.write_f64(0.0)
    writer.write_f32(90.0)
    writer.write_f32(45.0)
    writer.write_i32(0)
    return writer.bytes()


def make_block_change_payload(position: tuple[int, int, int], state_id: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_position(*position)
    writer.write_varint(state_id)
    return writer.bytes()


def make_open_window_payload(window_id: int, inventory_type: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(window_id)
    writer.write_varint(inventory_type)
    writer.write(b"raw-title")
    return writer.bytes()


def make_window_items_payload(window_id: int, state_id: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(window_id)
    writer.write_varint(state_id)
    writer.write(b"raw-items")
    return writer.bytes()


def make_valid_window_items_payload(
    window_id: int,
    state_id: int,
    slot_count: int,
    filled_slot: int,
    *,
    count: int,
    item_id: int,
) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(window_id)
    writer.write_varint(state_id)
    writer.write_varint(slot_count)
    for slot in range(slot_count):
        if slot == filled_slot:
            writer.write_varint(count)
            writer.write_varint(item_id)
            writer.write_varint(0)
            writer.write_varint(0)
        else:
            writer.write_varint(0)
    writer.write_varint(0)
    return writer.bytes()


def make_set_player_inventory_payload(slot: int, count: int, item_id: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(slot)
    writer.write_varint(count)
    writer.write_varint(item_id)
    writer.write_varint(0)
    writer.write_varint(0)
    return writer.bytes()


def make_set_slot_payload(window_id: int, state_id: int, slot: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(window_id)
    writer.write_varint(state_id)
    writer.write_i16(slot)
    writer.write(b"raw-item")
    return writer.bytes()


def window_click_window_and_state(payload: bytes) -> tuple[int, int]:
    reader = BufferReader(payload)
    return reader.read_varint(), reader.read_varint()


def make_close_window_payload(window_id: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(window_id)
    return writer.bytes()


def make_login_play_payload() -> bytes:
    writer = BufferWriter.create()
    writer.write_i32(1)
    writer.write_bool(False)
    writer.write_varint(1)
    writer.write_string("minecraft:overworld")
    writer.write_varint(100)
    writer.write_varint(10)
    writer.write_varint(10)
    writer.write_bool(False)
    writer.write_bool(True)
    writer.write_bool(False)
    writer.write_varint(0)
    writer.write_string("minecraft:overworld")
    writer.write_i64(0)
    writer.write_i8(0)
    writer.write_u8(255)
    writer.write_bool(False)
    writer.write_bool(False)
    writer.write_bool(False)
    writer.write_varint(0)
    writer.write_bool(False)
    return writer.bytes()


def make_login_success_payload() -> bytes:
    import uuid

    writer = BufferWriter.create()
    writer.write_uuid(uuid.UUID("12345678-1234-5678-1234-567812345678"))
    writer.write_string("ProxyBot")
    writer.write_varint(0)
    return writer.bytes()


def make_single_section_chunk(block_state: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_i16(4096 if block_state else 0)
    writer.write_u8(0)
    writer.write_varint(block_state)
    writer.write_u8(0)
    writer.write_varint(0)
    return writer.bytes()
