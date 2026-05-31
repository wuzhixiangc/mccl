"""Item registry helpers for Minecraft Java 1.21.11."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from importlib import resources


@dataclass(frozen=True, slots=True)
class ItemInfo:
    id: int
    name: str
    display_name: str


@lru_cache(maxsize=1)
def _items_by_id() -> dict[int, ItemInfo]:
    data_path = resources.files("pymcclient.data").joinpath("items_1_21_11.json")
    raw = json.loads(data_path.read_text(encoding="utf-8"))
    return {
        int(item_id): ItemInfo(
            id=int(item_id),
            name=str(value["name"]),
            display_name=str(value.get("displayName") or value["name"]),
        )
        for item_id, value in raw.items()
    }


def item_info(item_id: int | None) -> ItemInfo | None:
    if item_id is None:
        return None
    return _items_by_id().get(int(item_id))


def item_name(item_id: int | None) -> str | None:
    info = item_info(item_id)
    return None if info is None else info.name
