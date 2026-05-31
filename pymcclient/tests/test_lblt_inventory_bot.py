from __future__ import annotations

from pymcclient.item_registry import item_name
from pymcclient.inventory import InventorySnapshot, parse_window_items_slots
from pymcclient.protocol.types import BufferWriter


def test_parse_window_items_slots_populates_hotbar_slot_three() -> None:
    raw_items = make_window_items_with_slot(46, 39, count=1, item_id=1234)
    parsed, note = parse_window_items_slots(raw_items)

    assert note == ""
    assert len(parsed) == 46

    inventory = InventorySnapshot()
    inventory.update_window_items(0, 0, raw_items)
    hotbar_three = inventory.get_hotbar_slot(3)
    view = inventory.view()

    assert hotbar_three is not None
    assert hotbar_three.item.count == 1
    assert hotbar_three.item.item_id == 1234
    assert hotbar_three.item.item_name == item_name(1234)
    assert view.hotbar[3].item.item_id == 1234
    assert view.inventory[0].slot == 9


def test_parse_window_items_slots_skips_supported_component_and_keeps_alignment() -> None:
    raw_items = make_window_items_with_slot(
        46,
        39,
        count=1,
        item_id=1234,
        components=[(21, b"\x01")],
        extra_filled_slots={41: (1, 4321, [])},
    )
    parsed, note = parse_window_items_slots(raw_items)

    assert note == ""
    assert len(parsed) == 46

    inventory = InventorySnapshot()
    inventory.update_window_items(0, 0, raw_items)
    hotbar_three = inventory.get_hotbar_slot(3)
    hotbar_five = inventory.get_hotbar_slot(5)

    assert hotbar_three is not None
    assert hotbar_three.item.count == 1
    assert hotbar_three.item.item_id == 1234
    assert hotbar_three.item.added_components == 1
    assert hotbar_five is not None
    assert hotbar_five.item.count == 1
    assert hotbar_five.item.item_id == 4321


def test_parse_window_items_slots_skips_1_21_11_components() -> None:
    raw_items = make_window_items_with_slot(
        46,
        39,
        count=1,
        item_id=1234,
        components=[
            (10, string_payload("minecraft:diamond")),
            (13, enchantments_payload()),
            (17, custom_model_data_payload()),
            (73, container_payload()),
        ],
        extra_filled_slots={40: (1, 4321, [])},
    )
    parsed, note = parse_window_items_slots(raw_items)

    assert note == ""
    assert len(parsed) == 46

    inventory = InventorySnapshot()
    inventory.update_window_items(0, 0, raw_items)
    assert inventory.get_hotbar_slot(3).item.item_id == 1234
    assert inventory.get_hotbar_slot(4).item.item_id == 4321


def test_hotbar_lookup_ignores_armor_slots() -> None:
    raw_items = make_window_items_with_slot(
        46,
        5,
        count=1,
        item_id=4321,
        extra_filled_slots={45: (1, 9999, [])},
    )
    inventory = InventorySnapshot()
    inventory.update_window_items(0, 0, raw_items)

    hotbar_five = inventory.get_hotbar_slot(5)

    assert hotbar_five is not None
    assert hotbar_five.is_empty
    assert inventory.get_inventory_slots()[5].item.item_id == 4321
    assert inventory.get_offhand().item.item_id == 9999
    assert inventory.non_empty_inventory_item_slots() == {}


def test_inventory_view_splits_open_container_like_mcclient_inventory_ui() -> None:
    raw_items = make_window_items_with_slot(63, 57, count=1, item_id=7777)
    inventory = InventorySnapshot()
    inventory.open_window(4)
    inventory.update_window_items(4, 1, raw_items)

    view = inventory.view()

    assert len(view.container) == 27
    assert len(view.inventory) == 27
    assert len(view.hotbar) == 9
    assert view.hotbar[3].slot == 57
    assert view.hotbar[3].item.item_id == 7777
    assert inventory.get_hotbar_slot(3).item.item_id == 7777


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
            writer.write_varint(item_count)
            writer.write_varint(item_id_value)
            writer.write_varint(len(item_components))
            writer.write_varint(0)
            for component_type, payload in item_components:
                writer.write_varint(component_type)
                writer.write(payload)
        else:
            writer.write_varint(0)
    writer.write_varint(0)  # carried item
    return writer.bytes()


def string_payload(value: str) -> bytes:
    writer = BufferWriter.create()
    writer.write_string(value)
    return writer.bytes()


def enchantments_payload() -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(1)
    writer.write_varint(0)
    writer.write_varint(1)
    return writer.bytes()


def custom_model_data_payload() -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(1)
    writer.write_f32(1.0)
    writer.write_varint(1)
    writer.write_bool(True)
    writer.write_varint(1)
    writer.write_string("minecraft:test")
    writer.write_varint(1)
    writer.write_i32(0x112233)
    return writer.bytes()


def container_payload() -> bytes:
    writer = BufferWriter.create()
    writer.write_varint(1)
    writer.write_varint(0)
    writer.write_varint(1)
    writer.write_varint(5)
    writer.write_varint(0)
    writer.write_varint(0)
    return writer.bytes()
