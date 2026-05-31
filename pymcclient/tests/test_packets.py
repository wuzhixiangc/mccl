from __future__ import annotations

from pymcclient.packets.all import create_default_registry
from pymcclient.packets.configuration import ClientSettings, Ping as ConfigPing
from pymcclient.packets.handshaking import Handshake
from pymcclient.packets.login import LOGIN_CLIENTBOUND_NAMES, LOGIN_SERVERBOUND_NAMES
from pymcclient.packets.play import (
    BlockDig,
    BlockPlace,
    ChatCommand,
    ChatMessage,
    ClickMode,
    ClientCommand,
    ClientCommandAction,
    CloseWindow,
    DigAction,
    Direction,
    EntityStatus,
    EntityInteraction,
    Hand,
    MovementFlags,
    PlayerInfoUpdate,
    ServerboundPositionLook,
    SetPlayerInventory,
    SyncEntityPosition,
    Transfer,
    UseEntity,
    UseItem,
    WindowClick,
    PLAY_CLIENTBOUND_NAMES,
    PLAY_SERVERBOUND_NAMES,
)
from pymcclient.packets.registry import PacketDirection, ProtocolState, RawPacket
from pymcclient.packets.status import Ping


def test_handshake_packet_encoding() -> None:
    registry = create_default_registry()
    packet_id, payload = registry.encode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        "set_protocol",
        Handshake("localhost", 25565, next_state=2),
    )
    assert packet_id == 0x00
    assert payload == b"\x86\x06\tlocalhostc\xdd\x02"


def test_status_ping_decode() -> None:
    registry = create_default_registry()
    packet = registry.decode(
        ProtocolState.STATUS,
        PacketDirection.TO_CLIENT,
        0x01,
        b"\x00\x00\x00\x00\x00\x00\x00{",
    )
    assert packet == Ping(123)


def test_transfer_packet_decode_encode() -> None:
    registry = create_default_registry()
    packet_id, payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        "transfer",
        Transfer("target.example", 25570),
    )

    assert packet_id == 0x7F
    packet = registry.decode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        packet_id,
        payload,
    )
    assert packet == Transfer("target.example", 25570)

    config_packet_id, config_payload = registry.encode(
        ProtocolState.CONFIGURATION,
        PacketDirection.TO_CLIENT,
        "transfer",
        Transfer("target.example", 25570),
    )
    assert config_packet_id == 0x0B
    assert registry.decode(
        ProtocolState.CONFIGURATION,
        PacketDirection.TO_CLIENT,
        config_packet_id,
        config_payload,
    ) == Transfer("target.example", 25570)


def test_close_window_packet_encoding() -> None:
    registry = create_default_registry()
    packet_id, payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "close_window",
        CloseWindow(7),
    )

    assert packet_id == 0x12
    assert payload == b"\x07"


def test_window_click_packet_encoding_for_empty_menu_click() -> None:
    registry = create_default_registry()
    packet_id, payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "window_click",
        WindowClick(2, 5, 10, mode=ClickMode.PICKUP),
    )

    assert packet_id == 0x11
    assert payload == b"\x02\x05\x00\x0a\x00\x00\x00\x00"


def test_unknown_play_packet_is_raw() -> None:
    registry = create_default_registry()
    packet = registry.decode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        0x8B,
        b"abc",
    )
    assert isinstance(packet, RawPacket)
    assert packet.name == "unknown_0x8b"
    assert packet.payload == b"abc"


def test_configuration_settings_and_pong_encoding() -> None:
    registry = create_default_registry()
    settings_id, settings_payload = registry.encode(
        ProtocolState.CONFIGURATION,
        PacketDirection.TO_SERVER,
        "settings",
        ClientSettings(),
    )
    pong_id, pong_payload = registry.encode(
        ProtocolState.CONFIGURATION,
        PacketDirection.TO_SERVER,
        "pong",
        ConfigPing(123),
    )
    assert settings_id == 0x00
    assert settings_payload.startswith(b"\x05en_us")
    assert pong_id == 0x05
    assert pong_payload == b"\x00\x00\x00{"


def test_login_packet_name_coverage_for_new_raw_packets() -> None:
    registry = create_default_registry()

    assert len(LOGIN_CLIENTBOUND_NAMES) == 6
    assert len(LOGIN_SERVERBOUND_NAMES) == 5
    packet = registry.decode(
        ProtocolState.LOGIN,
        PacketDirection.TO_CLIENT,
        0x04,
        b"\x01\x04test",
    )
    assert isinstance(packet, RawPacket)
    assert packet.name == "login_plugin_request"
    assert registry.get_by_name(ProtocolState.LOGIN, PacketDirection.TO_SERVER, "cookie_response").packet_id == 0x04


def test_configuration_packet_name_coverage_for_new_raw_packets() -> None:
    registry = create_default_registry()

    assert registry.decode(ProtocolState.CONFIGURATION, PacketDirection.TO_CLIENT, 0x07, b"").name == "registry_data"
    assert registry.decode(ProtocolState.CONFIGURATION, PacketDirection.TO_CLIENT, 0x0A, b"").name == "store_cookie"
    assert registry.get_by_id(ProtocolState.CONFIGURATION, PacketDirection.TO_CLIENT, 0x0B).name == "transfer"
    assert (
        registry.get_by_name(ProtocolState.CONFIGURATION, PacketDirection.TO_SERVER, "resource_pack_receive").packet_id
        == 0x06
    )
    assert (
        registry.get_by_name(ProtocolState.CONFIGURATION, PacketDirection.TO_SERVER, "accept_code_of_conduct").packet_id
        == 0x09
    )


def test_play_packet_name_coverage_matches_1_21_11_counts() -> None:
    registry = create_default_registry()

    assert len(PLAY_CLIENTBOUND_NAMES) == 139
    assert len(PLAY_SERVERBOUND_NAMES) == 66
    packet = registry.decode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        0x21,
        b"abc",
    )
    assert isinstance(packet, RawPacket)
    assert packet.name == "profileless_chat"
    assert packet.payload == b"abc"
    assert registry.get_by_name(ProtocolState.PLAY, PacketDirection.TO_SERVER, "custom_click_action").packet_id == 0x41


def test_player_info_update_packet_decoding() -> None:
    registry = create_default_registry()
    payload = bytes.fromhex(
        "ff02"
        "b56d23b832c33bcf84de54980f4cdd28"
        "0761776e64617764"
        "00"  # properties
        "00"  # no chat session
        "01"  # game mode
        "01"  # listed
        "00"  # latency
        "00"  # no display name
        "01"  # priority
        "01"  # hat visible
        "db3c7962ee4337629f5758ead5938af4"
        "056c6f6a6963"
        "00"
        "00"
        "01"
        "01"
        "00"
        "00"
        "01"
        "01"
    )

    packet = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x44, payload)

    assert isinstance(packet, PlayerInfoUpdate)
    assert packet.actions == 0xFF
    assert [entry.name for entry in packet.entries] == ["awndawd", "lojic"]
    assert [entry.game_mode for entry in packet.entries] == [1, 1]
    assert [entry.listed for entry in packet.entries] == [True, True]
    assert [entry.hat_visible for entry in packet.entries] == [True, True]


def test_cpvp_related_clientbound_packet_decoding() -> None:
    registry = create_default_registry()
    status = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x22, b"\x00\x00\x00*\x03")
    inventory = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x6A, b"\x24\x02\xac\x02\x00\x00")
    sync_payload = (
        b"\x2a"
        + b"\x3f\xf0\x00\x00\x00\x00\x00\x00" * 3
        + b"\x00\x00\x00\x00\x00\x00\x00\x00" * 3
        + b"\x42\xb4\x00\x00"
        + b"\x00\x00\x00\x00"
        + b"\x01"
    )
    sync = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x23, sync_payload)

    assert status == EntityStatus(entity_id=42, status=3)
    assert isinstance(inventory, SetPlayerInventory)
    assert inventory.slot == 36
    assert inventory.raw_item == b"\x02\xac\x02\x00\x00"
    assert isinstance(sync, SyncEntityPosition)
    assert sync.entity_id == 42
    assert sync.position == (1.0, 1.0, 1.0)
    assert sync.velocity == (0.0, 0.0, 0.0)
    assert sync.yaw == 90.0
    assert sync.on_ground is True


def test_movement_packet_encoding() -> None:
    registry = create_default_registry()
    packet_id, payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "position_look",
        ServerboundPositionLook(1.0, 2.0, 3.0, 90.0, 45.0, MovementFlags(True, True)),
    )
    assert packet_id == 0x1E
    assert payload.endswith(b"\x03")


def test_chat_and_command_packet_encoding() -> None:
    registry = create_default_registry()
    command_id, command_payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "chat_command",
        ChatCommand("/list"),
    )
    chat_id, chat_payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "chat_message",
        ChatMessage("hello", timestamp=123),
    )
    assert command_id == 0x06
    assert command_payload == b"\x04list"
    assert chat_id == 0x08
    assert chat_payload.startswith(b"\x05hello")


def test_entity_and_item_action_packet_encoding() -> None:
    registry = create_default_registry()
    attack_id, attack_payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "use_entity",
        UseEntity(42, EntityInteraction.ATTACK),
    )
    use_item_id, use_item_payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "use_item",
        UseItem(Hand.MAIN, sequence=7, yaw=90.0, pitch=0.0),
    )
    assert attack_id == 0x19
    assert attack_payload == b"\x2a\x01\x00"
    assert use_item_id == 0x40
    assert use_item_payload.startswith(b"\x00\x07")


def test_block_and_drop_packet_encoding() -> None:
    registry = create_default_registry()
    block_id, block_payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "block_place",
        BlockPlace(Hand.MAIN, (1, 64, 2), Direction.UP, sequence=5),
    )
    drop_id, drop_payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "block_dig",
        BlockDig(DigAction.DROP_ITEM, sequence=6),
    )
    assert block_id == 0x3F
    assert block_payload[0] == 0
    assert block_payload.endswith(b"\x05")
    assert drop_id == 0x28
    assert drop_payload[0] == DigAction.DROP_ITEM
    assert drop_payload.endswith(b"\x06")


def test_client_command_respawn_packet_encoding() -> None:
    registry = create_default_registry()
    packet_id, payload = registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_SERVER,
        "client_command",
        ClientCommand(ClientCommandAction.PERFORM_RESPAWN),
    )
    assert packet_id == 0x0B
    assert payload == b"\x00"
