"""Item id helpers for Minecraft Java 1.21.11."""

from __future__ import annotations

from dataclasses import dataclass

from pymcclient.inventory import InventorySlot, InventorySnapshot


@dataclass(frozen=True, slots=True)
class ItemIds:
    obsidian: int = 321
    respawn_anchor: int = 367
    end_crystal: int = 1282
    glowstone: int = 1397


ITEM_IDS_1_21_11 = ItemIds()


def hotbar_slot_with_item_id(inventory: InventorySnapshot, item_id: int) -> int | None:
    for hotbar_slot, slot in inventory.get_hotbar().items():
        if slot.item.item_id == item_id and slot.item.count > 0:
            return hotbar_slot
    return None


def select_hotbar_item_id(client: object, item_id: int) -> bool:
    inventory = getattr(client, "inventory", None)
    if inventory is None:
        return False
    hotbar_slot = hotbar_slot_with_item_id(inventory, item_id)
    if hotbar_slot is None:
        return False
    client.select_hotbar_slot(hotbar_slot)
    return True


def selected_item_id(client: object) -> int | None:
    get_selected_item = getattr(client, "get_selected_item", None)
    if get_selected_item is None:
        return None
    selected: InventorySlot | None = get_selected_item()
    if selected is None or selected.is_empty:
        return None
    return selected.item.item_id
