from __future__ import annotations

from typing import Any

from pymcclient import MinecraftClient
from pymcclient.packets.all import create_default_registry
from pymcclient.packets.play import (
    CloseWindow,
    Direction,
    Hand,
    LoginPlay,
    OpenWindow,
    PlayPosition,
    SetPlayerInventory,
    SetSlot,
    SpawnInfo,
    Transfer,
    UpdateHealth,
    WindowItems,
)
from pymcclient.packets.registry import PacketDirection, ProtocolState, RawPacket
from pymcclient.protocol.types import BufferWriter


class FakeConnection:
    def __init__(self) -> None:
        self.state = ProtocolState.PLAY
        self.sent: list[tuple[str, Any]] = []
        self.raw_sent: list[tuple[int, bytes]] = []
        self.registry = create_default_registry()

    def send_named(self, name: str, value: Any = None) -> None:
        self.sent.append((name, value))

    def send_packet(self, packet_id: int, payload: bytes = b"") -> None:
        self.raw_sent.append((packet_id, payload))


def client_with_fake_connection() -> tuple[MinecraftClient, FakeConnection]:
    client = MinecraftClient("localhost")
    fake = FakeConnection()
    client.connection = fake  # type: ignore[assignment]
    return client, fake


def test_movement_actions_update_state_and_send_packets() -> None:
    client, fake = client_with_fake_connection()

    client.move_and_look(1.0, 2.0, 3.0, 90.0, 45.0, horizontal_collision=True)
    client.look(180.0, 10.0)
    client.move_to(4.0, 5.0, 6.0)

    assert [name for name, _ in fake.sent] == ["position_look", "look", "position"]
    assert client.position == (4.0, 5.0, 6.0)
    assert client.rotation == (180.0, 10.0)
    assert client.on_ground is True


def test_chat_combat_and_item_actions_send_expected_packets() -> None:
    client, fake = client_with_fake_connection()

    client.chat("hello")
    client.command("/list")
    client.close_container(7)
    client.current_window_id = 7
    client.current_window_state_id = 3
    client.click_menu_slot(12)
    client.attack(42)
    client.interact_entity(43, hand=Hand.OFF)
    client.select_hotbar_slot(2)
    client.drop_item()

    assert [name for name, _ in fake.sent] == [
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
    assert client.selected_hotbar_slot == 2
    assert fake.sent[2][1].window_id == 7
    assert fake.sent[3][1].window_id == 7
    assert fake.sent[3][1].state_id == 3
    assert fake.sent[3][1].slot == 12


def test_block_and_use_item_actions_increment_sequence() -> None:
    client, fake = client_with_fake_connection()
    client.rotation = (20.0, 30.0)

    client.use_block(1, 64, 2, face=Direction.UP)
    client.use_item()
    client.swap_offhand()

    assert [name for name, _ in fake.sent] == ["block_place", "use_item", "block_dig"]
    assert fake.sent[0][1].sequence == 1
    assert fake.sent[1][1].sequence == 2
    assert fake.sent[1][1].yaw == 20.0
    assert fake.sent[2][1].sequence == 3


def test_respawn_and_auto_respawn_send_client_command() -> None:
    client, fake = client_with_fake_connection()

    client.respawn()
    client.auto_respawn = True
    client._handle_common_packet(UpdateHealth(0.0, 10, 1.0))

    assert [name for name, _ in fake.sent] == ["client_command", "client_command"]
    assert client.health == 0.0
    assert client.food == 10


def test_player_loaded_is_sent_once_after_first_position_sync() -> None:
    client, fake = client_with_fake_connection()

    client._handle_common_packet(PlayPosition(1, 1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 90.0, 45.0, 0))
    client._handle_common_packet(PlayPosition(2, 2.0, 2.0, 3.0, 0.0, 0.0, 0.0, 90.0, 45.0, 0))

    assert [name for name, _value in fake.sent] == ["player_loaded"]
    assert client.server_position == (2.0, 2.0, 3.0)
    assert client.last_server_position_at > 0.0


def test_container_state_cache_updates_from_server_packets() -> None:
    client, _fake = client_with_fake_connection()

    client._handle_common_packet(OpenWindow(4, 2, b"title"))
    raw_items = make_window_items_with_slot(46, 39, count=1, item_id=1234)
    raw_item = make_item_stack(1, 4321)
    client._handle_common_packet(WindowItems(4, 8, raw_items))
    client._handle_common_packet(SetSlot(4, 9, 12, raw_item))

    assert client.current_window_id == 4
    assert client.current_window_state_id == 9
    assert client.raw_window_items == raw_items
    assert client.window_slots[12] == raw_item
    assert client.get_open_window_slots()[39].item.item_id == 1234
    assert client.get_open_window_slots()[12].item.item_id == 4321

    client._handle_common_packet(OpenWindow(5, 2, b"title"))
    assert client.current_window_id == 5
    assert client.window_slots == {}

    client._handle_common_packet(CloseWindow(5))
    assert client.current_window_id is None
    assert client.current_window_state_id == 0


def test_container_player_inventory_slots_are_mirrored_to_player_cache() -> None:
    client, _fake = client_with_fake_connection()
    client._handle_common_packet(OpenWindow(4, 2, b"title"))
    raw_items = make_window_items_with_slot(63, 57, count=1, item_id=7777)

    client._handle_common_packet(WindowItems(4, 8, raw_items))
    client._handle_common_packet(CloseWindow(4))

    hotbar_three = client.get_hotbar_slot(3)
    assert hotbar_three is not None
    assert hotbar_three.item.item_id == 7777


def test_client_handles_transfer_after_menu_click(monkeypatch) -> None:
    client, fake = client_with_fake_connection()
    transfers = []

    def fake_follow(self, packet):
        transfers.append(packet)

    monkeypatch.setattr(MinecraftClient, "_follow_transfer", fake_follow)

    client.current_window_id = 7
    client.current_window_state_id = 3
    client.click_menu_slot(12)
    client._handle_common_packet(Transfer("target.example", 25570))

    assert fake.sent[0][0] == "window_click"
    assert fake.sent[0][1].window_id == 7
    assert fake.sent[0][1].slot == 12
    assert transfers == [Transfer("target.example", 25570)]


def test_inventory_query_helpers_read_cached_player_slots() -> None:
    client, _fake = client_with_fake_connection()
    raw_items = make_window_items_with_slot(
        46,
        39,
        count=1,
        item_id=1234,
        extra_filled_slots={45: (1, 2222, [])},
    )

    client._handle_common_packet(WindowItems(0, 5, raw_items))
    client.select_hotbar_slot(3)

    assert client.current_window_id is None
    assert client.current_window_state_id == 5
    hotbar_three = client.get_hotbar_slot(3)
    assert hotbar_three is not None
    assert hotbar_three.item.item_id == 1234
    assert client.get_selected_item() == hotbar_three
    assert client.get_offhand() is not None
    assert client.get_offhand().item.item_id == 2222
    assert client.view_inventory() is client.open_inventory()


def test_set_player_inventory_maps_player_indices_to_window_slots() -> None:
    client, _fake = client_with_fake_connection()

    client._handle_common_packet(SetPlayerInventory(0, make_item_stack(1, 1000)))
    client._handle_common_packet(SetPlayerInventory(10, make_item_stack(2, 1001)))
    client._handle_common_packet(SetPlayerInventory(36, make_item_stack(1, 1002)))
    client._handle_common_packet(SetPlayerInventory(39, make_item_stack(1, 1003)))
    client._handle_common_packet(SetPlayerInventory(40, make_item_stack(1, 1004)))

    assert client.get_hotbar_slot(0).item.item_id == 1000
    assert client.get_inventory_slots()[10].item.item_id == 1001
    assert 5 not in client.get_inventory_slots()
    assert 8 not in client.get_inventory_slots()
    assert client.get_offhand() is None
    assert [slot.slot for slot in client.list_inventory_items()] == [10, 36]


def test_player_inventory_slot_updates_preserve_open_window_and_state() -> None:
    client, _fake = client_with_fake_connection()
    client.current_window_id = 4
    client.current_window_state_id = 7

    client._handle_common_packet(SetSlot(0, 9, 36, make_item_stack(1, 4321)))
    client._handle_common_packet(SetSlot(-2, 0, 10, make_item_stack(1, 9999)))

    assert client.current_window_id == 4
    assert client.current_window_state_id == 9
    assert client.get_hotbar_slot(0).item.item_id == 4321
    assert client.get_inventory_slots()[10].item.item_id == 9999


def test_player_inventory_set_slot_does_not_open_menu_window() -> None:
    client, _fake = client_with_fake_connection()
    raw_item = make_item_stack(1, 4321)

    client._handle_common_packet(SetSlot(0, 9, 39, raw_item))

    assert client.current_window_id is None
    assert client.current_window_state_id == 9
    assert client.get_open_window_slots() == {}
    assert client.get_inventory_slots()[39].item.item_id == 4321

    client._handle_common_packet(CloseWindow(0))

    assert client.get_inventory_slots()[39].item.item_id == 4321


def test_select_hotbar_slot_validates_before_sending_packet() -> None:
    client, fake = client_with_fake_connection()

    try:
        client.select_hotbar_slot(9)
    except ValueError as exc:
        assert "slot must be between 0 and 8" in str(exc)
    else:
        raise AssertionError("Expected invalid hotbar slot to raise ValueError")

    assert fake.sent == []
    assert client.selected_hotbar_slot == 0


def test_inventory_action_helpers_send_click_modes() -> None:
    client, fake = client_with_fake_connection()
    client.current_window_id = 7
    client.current_window_state_id = 3

    client.move_slot(1, 2)
    client.quick_move_slot(3)
    client.swap_with_hotbar(4, 5)
    client.drop_window_slot(6, entire_stack=True)

    clicks = [value for name, value in fake.sent if name == "window_click"]
    assert [click.slot for click in clicks] == [1, 2, 3, 4, 6]
    assert clicks[2].mode == 1
    assert clicks[3].mode == 2
    assert clicks[3].mouse_button == 5
    assert clicks[4].mode == 4
    assert clicks[4].mouse_button == 1


def test_inventory_hotbar_and_armor_helpers() -> None:
    client, fake = client_with_fake_connection()
    raw_items = make_window_items_with_slot(
        46,
        10,
        count=1,
        item_id=4321,
        extra_filled_slots={11: (2, 9999, [])},
    )
    client._handle_common_packet(WindowItems(0, 5, raw_items))

    assert [slot.slot for slot in client.list_inventory_items()] == [10, 11]

    client.move_inventory_slot_to_hotbar(10, 2)
    source = client.move_item_to_hotbar(9999, 3)
    client.equip_armor_slot(10)
    client.equip_armor_slot(11, "helmet")
    try:
        client.equip_armor_slot(11, "helme")
    except ValueError as exc:
        assert "armor must be" in str(exc)
    else:
        raise AssertionError("Expected invalid armor name to fail")

    clicks = [value for name, value in fake.sent if name == "window_click"]
    assert clicks[0].slot == 10
    assert clicks[0].state_id == 5
    assert clicks[0].mode == 2
    assert clicks[0].mouse_button == 2
    assert source == 11
    assert clicks[1].slot == 11
    assert clicks[1].mode == 2
    assert clicks[1].mouse_button == 3
    assert clicks[2].slot == 10
    assert clicks[2].mode == 2
    assert clicks[2].mouse_button == 0
    assert clicks[3].slot == 11
    assert clicks[3].mode == 2
    assert clicks[3].mouse_button == 0
    assert [name for name, _value in fake.sent][-6:] == [
        "window_click",
        "held_item_slot",
        "use_item",
        "window_click",
        "held_item_slot",
        "use_item",
    ]
    assert [name for name, _value in fake.sent if name == "use_item"] == ["use_item", "use_item"]


def test_equip_armor_accepts_namespaced_item_id() -> None:
    client, fake = client_with_fake_connection()
    raw_items = make_window_items_with_slot(46, 10, count=1, item_id=1282)
    client._handle_common_packet(WindowItems(0, 5, raw_items))
    item_name = client.get_inventory_slots()[10].item.item_name

    assert item_name is not None
    source = client.equip_armor_slot(item_name)

    clicks = [value for name, value in fake.sent if name == "window_click"]
    assert source == 10
    assert clicks[-1].slot == 10
    assert clicks[-1].mode == 2
    assert [name for name, _value in fake.sent][-2:] == ["held_item_slot", "use_item"]


def test_client_resets_cached_play_state_on_play_login() -> None:
    client, _fake = client_with_fake_connection()
    switches = []
    client.on("server_switch", switches.append)
    client.current_window_id = 4
    client.current_window_state_id = 9
    client.window_slots[12] = b"raw-item"
    client.raw_window_items = b"raw-items"
    client.world.set_block(1, 2, 3, 4)
    client.position = (1.0, 2.0, 3.0)

    packet = make_login_play()
    client._handle_common_packet(packet)

    assert switches == [packet]
    assert client.current_window_id is None
    assert client.current_window_state_id == 0
    assert client.window_slots == {}
    assert client.raw_window_items == b""
    assert client.world.loaded_chunks() == []
    assert client.position is None


def test_client_enters_configuration_from_play_start_configuration(monkeypatch) -> None:
    client, fake = client_with_fake_connection()
    started = []
    client.on("configuration_started", lambda event: started.append(event))

    def fake_run_configuration(self):
        return None

    monkeypatch.setattr(MinecraftClient, "_run_configuration", fake_run_configuration)

    client._handle_common_packet(
        RawPacket(0x74, "start_configuration", b"", ProtocolState.PLAY, PacketDirection.TO_CLIENT)
    )

    assert fake.sent == [("configuration_acknowledged", None)]
    assert fake.state == ProtocolState.CONFIGURATION
    assert started == [None]


def test_structured_entity_packets_emit_once() -> None:
    from pymcclient.packets.play import EntityStatus, SyncEntityPosition

    client, _fake = client_with_fake_connection()
    statuses = []
    syncs = []
    client.on("entity_status", statuses.append)
    client.on("sync_entity_position", syncs.append)
    status = EntityStatus(1, 3)
    sync = SyncEntityPosition(1, (1.0, 2.0, 3.0), (0.0, 0.0, 0.0), 90.0, 0.0, True)

    client._handle_common_packet(status)
    client.emit(type(status).__name__, status)
    for event_name in client._packet_event_names(status):
        client.emit(event_name, status)
    client._handle_common_packet(sync)
    client.emit(type(sync).__name__, sync)
    for event_name in client._packet_event_names(sync):
        client.emit(event_name, sync)

    assert statuses == [status]
    assert syncs == [sync]


def test_special_item_helpers_send_expected_sequences() -> None:
    client, fake = client_with_fake_connection()

    client.throw_held_item()
    client.charge_item(ticks=0)
    client.hold_item_use(ticks=0)
    client.use_held_item_on_block(1, 64, 2)

    assert [name for name, _ in fake.sent] == [
        "use_item",
        "use_item",
        "block_dig",
        "use_item",
        "block_place",
    ]


def test_use_item_for_can_sleep_without_polling() -> None:
    client, fake = client_with_fake_connection()

    client.use_item_for(seconds=0, poll=False)

    assert [name for name, _ in fake.sent] == ["use_item", "block_dig"]


def make_login_play() -> LoginPlay:
    return LoginPlay(
        entity_id=1,
        is_hardcore=False,
        world_names=["minecraft:overworld"],
        max_players=100,
        view_distance=10,
        simulation_distance=10,
        reduced_debug_info=False,
        enable_respawn_screen=True,
        do_limited_crafting=False,
        world_state=SpawnInfo(
            dimension=0,
            name="minecraft:overworld",
            hashed_seed=0,
            gamemode=0,
            previous_gamemode=255,
            is_debug=False,
            is_flat=False,
            death=None,
            portal_cooldown=0,
        ),
        enforces_secure_chat=False,
    )


def make_item_stack(count: int, item_id: int, components: list[tuple[int, bytes]] | None = None) -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(count)
    if count > 0:
        writer.write_varint(item_id)
        writer.write_varint(len(components or []))
        writer.write_varint(0)
        for component_type, payload in components or []:
            writer.write_varint(component_type)
            writer.write(payload)
    return writer.bytes()


def make_window_items_with_slot(
    slot_count: int,
    filled_slot: int,
    *,
    count: int,
    item_id: int,
    components: list[tuple[int, bytes]] | None = None,
    extra_filled_slots: dict[int, tuple[int, int, list[tuple[int, bytes]]]] | None = None,
) -> bytes:
    filled_slots = {
        filled_slot: (count, item_id, components or []),
        **(extra_filled_slots or {}),
    }
    writer = BufferWriter.create()
    writer.write_varint(slot_count)
    for slot in range(slot_count):
        item = filled_slots.get(slot)
        if item is not None:
            item_count, item_id_value, item_components = item
            writer.write(make_item_stack(item_count, item_id_value, item_components))
        else:
            writer.write_varint(0)
    writer.write_varint(0)
    return writer.bytes()


def test_use_item_duration_validation() -> None:
    client, _fake = client_with_fake_connection()

    try:
        client.use_item_for(ticks=1, seconds=1)
    except ValueError as exc:
        assert "either ticks or seconds" in str(exc)
    else:
        raise AssertionError("Expected ValueError for mixed duration inputs")
