"""Entity registry helpers for Minecraft Java 1.21.11."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from importlib import resources


@dataclass(frozen=True, slots=True)
class EntityInfo:
    id: int
    name: str
    display_name: str
    type: str
    category: str


@lru_cache(maxsize=1)
def _entities_by_id() -> dict[int, EntityInfo]:
    data_path = resources.files("pymcclient.data").joinpath("entities_1_21_11.json")
    raw = json.loads(data_path.read_text(encoding="utf-8"))
    return {
        int(entity_id): EntityInfo(
            id=int(entity_id),
            name=str(value["name"]),
            display_name=str(value.get("displayName") or value["name"]),
            type=str(value.get("type") or ""),
            category=str(value.get("category") or ""),
        )
        for entity_id, value in raw.items()
    }


def entity_info(entity_id: int | None) -> EntityInfo | None:
    if entity_id is None:
        return None
    return _entities_by_id().get(int(entity_id))
