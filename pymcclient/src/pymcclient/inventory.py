"""Inventory and item stack helpers for Minecraft 1.21.11 packets."""

from __future__ import annotations

from dataclasses import dataclass, field

from pymcclient.item_registry import item_info
from pymcclient.nbt import NBTParseError, parse_nbt
from pymcclient.protocol.types import BufferReader, ProtocolError


PLAYER_INVENTORY_WINDOW_ID = 0
OFFHAND_SLOT = 45
PLAYER_INVENTORY_ITEM_SLOTS = tuple(range(9, 45))
ARMOR_SLOTS_BY_NAME = {
    "helmet": 5,
    "chestplate": 6,
    "leggings": 7,
    "boots": 8,
}
ARMOR_SLOT_NAMES = {slot: name for name, slot in ARMOR_SLOTS_BY_NAME.items()}


@dataclass(frozen=True, slots=True)
class ItemStack:
    raw: bytes
    count: int
    item_id: int | None = None
    item_name: str | None = None
    display_name: str | None = None
    added_components: int = 0
    removed_components: int = 0
    component_types: tuple[int, ...] = ()
    parse_note: str = ""

    @property
    def is_empty(self) -> bool:
        return self.count <= 0

    def summary(self) -> str:
        if self.is_empty:
            return "empty"
        item_label = self.item_name or f"raw:{self.item_id}"
        details = f"item={item_label} id={self.item_id} count={self.count}"
        if self.added_components or self.removed_components:
            details += f" components=+{self.added_components}/-{self.removed_components}"
        if self.component_types:
            details += f" types={list(self.component_types)}"
        if self.parse_note:
            details += f" ({self.parse_note})"
        details += f" raw={len(self.raw)}b hex={self.raw[:24].hex(' ')}"
        return details


@dataclass(frozen=True, slots=True)
class InventorySlot:
    window_id: int
    slot: int
    item: ItemStack

    @property
    def is_empty(self) -> bool:
        return self.item.is_empty

    @property
    def raw_item(self) -> bytes:
        return self.item.raw


@dataclass(frozen=True, slots=True)
class InventoryView:
    """mcclient-style split view of container, inventory, and hotbar slots."""

    hotbar: list[InventorySlot]
    inventory: list[InventorySlot]
    container: list[InventorySlot]

    def non_empty_items(self) -> list[InventorySlot]:
        return [slot for slot in [*self.inventory, *self.hotbar] if not slot.is_empty]

    def non_empty_container(self) -> list[InventorySlot]:
        return [slot for slot in self.container if not slot.is_empty]


@dataclass(slots=True)
class InventorySnapshot:
    current_window_id: int | None = None
    current_window_state_id: int = 0
    selected_hotbar_slot: int = 0
    slots: dict[tuple[int, int], InventorySlot] = field(default_factory=dict)
    raw_window_items: dict[int, bytes] = field(default_factory=dict)
    parse_notes: dict[int, str] = field(default_factory=dict)
    window_player_inventory_starts: dict[int, int] = field(default_factory=dict)

    def reset(self) -> None:
        self.current_window_id = None
        self.current_window_state_id = 0
        self.slots.clear()
        self.raw_window_items.clear()
        self.parse_notes.clear()
        self.window_player_inventory_starts.clear()

    def open_window(self, window_id: int) -> None:
        self.current_window_id = window_id
        self.current_window_state_id = 0
        self.clear_window(window_id)

    def clear_window(self, window_id: int | None = None) -> None:
        if window_id is None:
            self.slots.clear()
            self.raw_window_items.clear()
            self.parse_notes.clear()
            return
        for key in [key for key in self.slots if key[0] == window_id]:
            del self.slots[key]
        self.raw_window_items.pop(window_id, None)
        self.parse_notes.pop(window_id, None)
        self.window_player_inventory_starts.pop(window_id, None)

    def close_window(self, window_id: int) -> None:
        if window_id == PLAYER_INVENTORY_WINDOW_ID:
            self.current_window_id = None
            self.current_window_state_id = 0
            return
        if self.current_window_id in {None, window_id}:
            self.current_window_id = None
            self.current_window_state_id = 0
            self.clear_window(window_id)

    def update_window_items(self, window_id: int, state_id: int, raw_items: bytes) -> dict[int, InventorySlot]:
        if window_id == PLAYER_INVENTORY_WINDOW_ID:
            self.current_window_state_id = state_id
        else:
            self.current_window_id = window_id
            self.current_window_state_id = state_id
        self.raw_window_items[window_id] = raw_items
        raw_slots, note = parse_window_items_slots(raw_items)
        parsed = {}
        if note:
            self.parse_notes[window_id] = note
        else:
            self.parse_notes.pop(window_id, None)
        if note and not raw_slots:
            return {}
        self.clear_window(window_id)
        if note:
            self.parse_notes[window_id] = note
        if window_id != PLAYER_INVENTORY_WINDOW_ID:
            self.current_window_id = window_id
            self.current_window_state_id = state_id
        else:
            self.current_window_state_id = state_id
        self.raw_window_items[window_id] = raw_items
        self.window_player_inventory_starts.pop(window_id, None)
        if window_id != PLAYER_INVENTORY_WINDOW_ID and not note and len(raw_slots) >= 36:
            self.window_player_inventory_starts[window_id] = len(raw_slots) - 36
        for slot, raw_item in raw_slots.items():
            parsed[slot] = self.update_slot(window_id, state_id, slot, raw_item)
        return parsed

    def update_slot(self, window_id: int, state_id: int, slot: int, raw_item: bytes) -> InventorySlot:
        if window_id == PLAYER_INVENTORY_WINDOW_ID:
            self.current_window_state_id = state_id
        else:
            self.current_window_id = window_id
            self.current_window_state_id = state_id
        inventory_slot = InventorySlot(window_id, slot, parse_item_stack(raw_item))
        self.slots[(window_id, slot)] = inventory_slot
        if window_id != PLAYER_INVENTORY_WINDOW_ID:
            player_slot = self._container_slot_to_player_window_slot(window_id, slot)
            if player_slot is not None:
                self.slots[(PLAYER_INVENTORY_WINDOW_ID, player_slot)] = InventorySlot(
                    PLAYER_INVENTORY_WINDOW_ID,
                    player_slot,
                    inventory_slot.item,
                )
        return inventory_slot

    def update_player_inventory_slot(self, slot: int, raw_item: bytes) -> InventorySlot | None:
        window_slot = player_inventory_slot_to_window_slot(slot)
        if window_slot is None:
            return None
        return self.update_slot(PLAYER_INVENTORY_WINDOW_ID, self.current_window_state_id, window_slot, raw_item)

    def set_selected_hotbar_slot(self, slot: int) -> None:
        if not 0 <= slot <= 8:
            raise ValueError("Hotbar slot must be between 0 and 8")
        self.selected_hotbar_slot = slot

    def get_inventory_slots(self, window_id: int = PLAYER_INVENTORY_WINDOW_ID) -> dict[int, InventorySlot]:
        return {
            slot: inventory_slot
            for (stored_window_id, slot), inventory_slot in sorted(self.slots.items())
            if stored_window_id == window_id
        }

    def non_empty_slots(self, window_id: int = PLAYER_INVENTORY_WINDOW_ID) -> dict[int, InventorySlot]:
        return {
            slot: inventory_slot
            for slot, inventory_slot in self.get_inventory_slots(window_id).items()
            if not inventory_slot.is_empty
        }

    def non_empty_inventory_item_slots(self) -> dict[int, InventorySlot]:
        return {
            slot: inventory_slot
            for slot, inventory_slot in self.non_empty_slots(PLAYER_INVENTORY_WINDOW_ID).items()
            if slot in PLAYER_INVENTORY_ITEM_SLOTS
        }

    def find_item_slots(self, item_id: int, window_id: int = PLAYER_INVENTORY_WINDOW_ID) -> list[InventorySlot]:
        candidates = (
            self.non_empty_inventory_item_slots()
            if window_id == PLAYER_INVENTORY_WINDOW_ID
            else self.non_empty_slots(window_id)
        )
        return [
            inventory_slot
            for inventory_slot in candidates.values()
            if inventory_slot.item.item_id == item_id
        ]

    def find_item_slots_by_name(self, item_name: str, window_id: int = PLAYER_INVENTORY_WINDOW_ID) -> list[InventorySlot]:
        wanted = item_name if ":" in item_name else f"minecraft:{item_name}"
        candidates = (
            self.non_empty_inventory_item_slots()
            if window_id == PLAYER_INVENTORY_WINDOW_ID
            else self.non_empty_slots(window_id)
        )
        return [
            inventory_slot
            for inventory_slot in candidates.values()
            if inventory_slot.item.item_name == wanted
        ]

    def get_open_window_slots(self) -> dict[int, InventorySlot]:
        if self.current_window_id is None:
            return {}
        return self.get_inventory_slots(self.current_window_id)

    def view(self) -> InventoryView:
        if self.current_window_id is not None and self.current_window_id > 0:
            window_slots = self.get_inventory_slots(self.current_window_id)
            if window_slots:
                total_slots = max(window_slots) + 1
                if total_slots > 36:
                    player_start = max(0, total_slots - 36)
                    return InventoryView(
                        hotbar=self._slots_for_range(self.current_window_id, player_start + 27, 9),
                        inventory=self._slots_for_range(self.current_window_id, player_start, 27),
                        container=self._slots_for_range(self.current_window_id, 0, player_start),
                    )
        return InventoryView(
            hotbar=self._slots_for_range(PLAYER_INVENTORY_WINDOW_ID, 36, 9),
            inventory=self._slots_for_range(PLAYER_INVENTORY_WINDOW_ID, 9, 27),
            container=[],
        )

    def get_hotbar(self) -> dict[int, InventorySlot]:
        return {
            slot: item
            for slot in range(9)
            if (item := self.get_hotbar_slot(slot)) is not None
        }

    def get_hotbar_slot(self, slot: int) -> InventorySlot | None:
        if not 0 <= slot <= 8:
            raise ValueError("Hotbar slot must be between 0 and 8")
        return self.slots.get((PLAYER_INVENTORY_WINDOW_ID, slot + 36))

    def get_selected_item(self) -> InventorySlot | None:
        return self.get_hotbar_slot(self.selected_hotbar_slot)

    def get_offhand(self) -> InventorySlot | None:
        return self.slots.get((PLAYER_INVENTORY_WINDOW_ID, OFFHAND_SLOT))

    def _container_slot_to_player_window_slot(self, window_id: int, slot: int) -> int | None:
        start = self.window_player_inventory_starts.get(window_id)
        if start is None or slot < start:
            return None
        player_index = slot - start
        if 0 <= player_index <= 26:
            return player_index + 9
        if 27 <= player_index <= 35:
            return player_index - 27 + 36
        return None

    def _slots_for_range(self, window_id: int, start_slot: int, size: int) -> list[InventorySlot]:
        return [
            self.slots.get((window_id, slot), InventorySlot(window_id, slot, ItemStack(b"\x00", 0)))
            for slot in range(start_slot, start_slot + size)
        ]


def parse_item_stack(raw_item: bytes) -> ItemStack:
    if not raw_item:
        return ItemStack(raw_item, 0, parse_note="no raw bytes")
    reader = BufferReader(raw_item)
    try:
        count = reader.read_varint()
        if count <= 0:
            return ItemStack(raw_item, count)
        item_id = reader.read_varint()
        info = item_info(item_id)
        added_components = reader.read_varint()
        removed_components = reader.read_varint()
        component_types = []
        for _ in range(added_components):
            component_type = reader.read_varint()
            component_types.append(component_type)
            skip_data_component(reader, component_type)
        for _ in range(removed_components):
            component_types.append(reader.read_varint())
        note = f"{reader.remaining()} trailing bytes" if reader.remaining() else ""
        return ItemStack(
            raw=raw_item,
            count=count,
            item_id=item_id,
            item_name=None if info is None else info.name,
            display_name=None if info is None else info.display_name,
            added_components=added_components,
            removed_components=removed_components,
            component_types=tuple(component_types),
            parse_note=note,
        )
    except (ProtocolError, UnicodeDecodeError, ValueError, NBTParseError) as exc:
        return _parse_item_stack_header(raw_item, f"component parse failed: {exc}")


def parse_window_items_slots(raw_items: bytes) -> tuple[dict[int, bytes], str]:
    reader = BufferReader(raw_items)
    slots: dict[int, bytes] = {}
    try:
        slot_count = reader.read_varint()
        for slot in range(slot_count):
            start = reader.offset
            skip_slot_data(reader)
            slots[slot] = raw_items[start:reader.offset]
        return slots, ""
    except (ProtocolError, UnicodeDecodeError, ValueError, NBTParseError) as exc:
        return slots, f"stopped after {len(slots)} slots: {exc}"


def is_hotbar_window_slot(window_id: int, slot: int) -> bool:
    return window_id == PLAYER_INVENTORY_WINDOW_ID and 36 <= slot <= 44


def player_inventory_slot_to_window_slot(slot: int) -> int | None:
    """Map Set Player Inventory item indices to player window slot numbers."""

    if 0 <= slot <= 8:
        return slot + 36
    if 9 <= slot <= 35:
        return slot
    return None


def skip_data_component(reader: BufferReader, component_type: int) -> None:
    if component_type in {4, 20, 22, 34, 35, 36, 37, 38, 39, 40}:
        return
    if component_type in {
        1,
        2,
        3,
        8,
        12,
        19,
        30,
        31,
        43,
        44,
        46,
        61,
        71,
        79,
        80,
        81,
        82,
        83,
        84,
        85,
        86,
        87,
        88,
        89,
        90,
        91,
        92,
        93,
        94,
        95,
        96,
        97,
        98,
        99,
        100,
        101,
        102,
        103,
    }:
        reader.read_varint()
        return
    if component_type == 7:
        reader.read_f32()
        return
    if component_type in {6, 9}:
        skip_text_component(reader)
        return
    if component_type == 10:
        reader.read_string()
        return
    if component_type == 11:
        for _ in range(reader.read_varint()):
            skip_text_component(reader)
        return
    if component_type in {13, 41}:
        skip_enchantments(reader)
        return
    if component_type == 17:
        skip_custom_model_data(reader)
        return
    if component_type == 18:
        skip_tooltip_display(reader)
        return
    if component_type == 21:
        reader.read_bool()
        return
    if component_type == 23:
        reader.read_varint()
        reader.read_f32()
        return
    if component_type == 25:
        skip_slot_data(reader)
        return
    if component_type == 27:
        reader.read_string()
        return
    if component_type == 42:
        reader.read_i32()
        return
    if component_type in {47, 48}:
        for _ in range(reader.read_varint()):
            skip_slot_data(reader)
        return
    if component_type == 51:
        for _ in range(reader.read_varint()):
            reader.read_varint()
            reader.read_varint()
        return
    if component_type in {56, 57, 58}:
        skip_nbt(reader)
        return
    if component_type == 64:
        skip_string_array(reader)
        return
    if component_type == 66:
        skip_firework_explosion(reader)
        return
    if component_type == 67:
        reader.read_varint()
        for _ in range(reader.read_varint()):
            skip_firework_explosion(reader)
        return
    if component_type == 70:
        for _ in range(reader.read_varint()):
            reader.read_varint()
            reader.read_varint()
        return
    if component_type == 72:
        skip_pot_decorations(reader)
        return
    if component_type == 73:
        skip_container_items(reader)
        return
    if component_type == 74:
        skip_block_state_component(reader)
        return
    if component_type in {
        0,
        5,
        14,
        15,
        16,
        24,
        26,
        28,
        29,
        32,
        33,
        49,
        50,
        52,
        53,
        54,
        55,
        59,
        60,
        62,
        63,
        65,
        68,
        69,
        75,
        76,
        77,
        78,
    }:
        skip_nbt(reader)
        return
    raise ProtocolError(f"Unsupported item component type {component_type}")


def skip_nbt(reader: BufferReader) -> None:
    parsed = parse_nbt(reader.data[reader.offset :], named_root=False, require_all=False)
    if parsed.consumed <= 0:
        raise NBTParseError("NBT parser consumed no bytes")
    reader.offset += parsed.consumed


def _parse_item_stack_header(raw_item: bytes, note: str) -> ItemStack:
    reader = BufferReader(raw_item)
    try:
        count = reader.read_varint()
        if count <= 0:
            return ItemStack(raw_item, count, parse_note=note)
        item_id = reader.read_varint()
        info = item_info(item_id)
        return ItemStack(
            raw=raw_item,
            count=count,
            item_id=item_id,
            item_name=None if info is None else info.name,
            display_name=None if info is None else info.display_name,
            added_components=reader.read_varint(),
            removed_components=reader.read_varint(),
            parse_note=note,
        )
    except (ProtocolError, UnicodeDecodeError, ValueError) as exc:
        return ItemStack(raw_item, -1, parse_note=f"could not parse basic slot fields: {exc}")


def skip_slot_data(reader: BufferReader) -> None:
    count = reader.read_varint()
    if count <= 0:
        return
    reader.read_varint()
    added_components = reader.read_varint()
    removed_components = reader.read_varint()
    for _ in range(added_components):
        skip_data_component(reader, reader.read_varint())
    for _ in range(removed_components):
        reader.read_varint()


def skip_text_component(reader: BufferReader) -> None:
    skip_nbt(reader)


def skip_enchantments(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_varint()
        reader.read_varint()


def skip_int_array(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_i32()


def skip_string_array(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_string()


def skip_float_array(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_f32()


def skip_bool_array(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_bool()


def skip_custom_model_data(reader: BufferReader) -> None:
    skip_float_array(reader)
    skip_bool_array(reader)
    skip_string_array(reader)
    skip_int_array(reader)


def skip_tooltip_display(reader: BufferReader) -> None:
    reader.read_bool()
    for _ in range(reader.read_varint()):
        reader.read_varint()


def skip_firework_explosion(reader: BufferReader) -> None:
    reader.read_varint()
    skip_int_array(reader)
    skip_int_array(reader)
    reader.read_bool()
    reader.read_bool()


def skip_container_items(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_varint()
        skip_slot_data(reader)


def skip_block_state_component(reader: BufferReader) -> None:
    for _ in range(reader.read_varint()):
        reader.read_string()
        reader.read_string()


def skip_pot_decorations(reader: BufferReader) -> None:
    for _ in range(4):
        reader.read_varint()
