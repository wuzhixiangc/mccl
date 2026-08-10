"""Versioned structure manifest shared by mcclientmod and BotC."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any


SCHEMA = "botc.structure.v1"
MAX_DIMENSION = 512
MAX_BLOCKS = 250_000
MAX_ENTITIES = 10_000
STRUCTURE_NAME_RE = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")


def normalize_structure_name(value: str) -> str:
    name = str(value or "").strip().lower()
    if ":" not in name:
        name = f"minecraft:{name}"
    if not STRUCTURE_NAME_RE.fullmatch(name) or ".." in name or name.endswith("/"):
        raise ValueError("structure name must be namespace:path using lowercase safe characters")
    return name


def _vec3(value: Any, label: str) -> tuple[int, int, int]:
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{label} must contain three integers")
    result = tuple(int(part) for part in value)
    return result  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class StructurePaletteEntry:
    name: str
    properties: dict[str, str] = field(default_factory=dict)
    runtime_state_id: int | None = None
    placement_item: str | None = None
    support: str = "placeable"
    unsupported_reason: str = ""

    @classmethod
    def from_dict(cls, value: Any) -> "StructurePaletteEntry":
        if not isinstance(value, dict):
            raise ValueError("palette entry must be an object")
        name = str(value.get("name", "")).strip().lower()
        if not name or ":" not in name:
            raise ValueError("palette block name must be namespaced")
        raw_properties = value.get("properties", {})
        if not isinstance(raw_properties, dict):
            raise ValueError("palette properties must be an object")
        properties = {str(key): str(item) for key, item in raw_properties.items()}
        placement_item = value.get("placement_item")
        return cls(
            name=name,
            properties=properties,
            runtime_state_id=None if value.get("runtime_state_id") is None else int(value["runtime_state_id"]),
            placement_item=None if placement_item in (None, "") else str(placement_item),
            support=str(value.get("support", "placeable")),
            unsupported_reason=str(value.get("unsupported_reason", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "properties": dict(self.properties),
            "runtime_state_id": self.runtime_state_id,
            "placement_item": self.placement_item,
            "support": self.support,
            "unsupported_reason": self.unsupported_reason,
        }


@dataclass(frozen=True, slots=True)
class StructureBlock:
    pos: tuple[int, int, int]
    state: int
    nbt: Any | None = None

    @classmethod
    def from_dict(cls, value: Any, palette_size: int) -> "StructureBlock":
        if not isinstance(value, dict):
            raise ValueError("block entry must be an object")
        state = int(value.get("state", -1))
        if not 0 <= state < palette_size:
            raise ValueError("block state index is outside palette")
        return cls(pos=_vec3(value.get("pos"), "block pos"), state=state, nbt=value.get("nbt"))

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"pos": list(self.pos), "state": self.state}
        if self.nbt is not None:
            result["nbt"] = self.nbt
        return result


@dataclass(frozen=True, slots=True)
class StructureEntity:
    pos: tuple[float, float, float]
    block_pos: tuple[int, int, int]
    nbt: Any
    support: str = "unsupported"
    unsupported_reason: str = "entity NBT cannot be reproduced exactly in survival"

    @classmethod
    def from_dict(cls, value: Any) -> "StructureEntity":
        if not isinstance(value, dict):
            raise ValueError("entity entry must be an object")
        raw_pos = value.get("pos")
        if not isinstance(raw_pos, list) or len(raw_pos) != 3:
            raise ValueError("entity pos must contain three numbers")
        return cls(
            pos=(float(raw_pos[0]), float(raw_pos[1]), float(raw_pos[2])),
            block_pos=_vec3(value.get("block_pos"), "entity block_pos"),
            nbt=value.get("nbt"),
            support=str(value.get("support", "unsupported")),
            unsupported_reason=str(
                value.get("unsupported_reason", "entity NBT cannot be reproduced exactly in survival")
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "pos": list(self.pos),
            "block_pos": list(self.block_pos),
            "nbt": self.nbt,
            "support": self.support,
            "unsupported_reason": self.unsupported_reason,
        }


@dataclass(frozen=True, slots=True)
class StructureRecipe:
    output: str
    count: int
    width: int
    height: int
    ingredients: tuple[str | None, ...]
    kind: str = "crafting_shaped"

    @classmethod
    def from_dict(cls, value: Any) -> "StructureRecipe":
        if not isinstance(value, dict):
            raise ValueError("recipe must be an object")
        ingredients = value.get("ingredients", [])
        if not isinstance(ingredients, list):
            raise ValueError("recipe ingredients must be an array")
        width = int(value.get("width", 0))
        height = int(value.get("height", 0))
        if not 1 <= width <= 3 or not 1 <= height <= 3 or len(ingredients) != width * height:
            raise ValueError("recipe dimensions/ingredients are invalid")
        return cls(
            output=str(value.get("output", "")),
            count=max(1, int(value.get("count", 1))),
            width=width,
            height=height,
            ingredients=tuple(None if item in (None, "") else str(item) for item in ingredients),
            kind=str(value.get("kind", "crafting_shaped")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "output": self.output,
            "count": self.count,
            "width": self.width,
            "height": self.height,
            "ingredients": list(self.ingredients),
            "kind": self.kind,
        }


@dataclass(frozen=True, slots=True)
class StructureManifest:
    name: str
    data_version: int
    minecraft_version: str
    size: tuple[int, int, int]
    palette: tuple[StructurePaletteEntry, ...]
    blocks: tuple[StructureBlock, ...]
    entities: tuple[StructureEntity, ...] = ()
    recipes: tuple[StructureRecipe, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    schema: str = SCHEMA

    @classmethod
    def from_dict(cls, value: Any) -> "StructureManifest":
        if not isinstance(value, dict):
            raise ValueError("structure manifest must be an object")
        if value.get("schema") != SCHEMA:
            raise ValueError(f"unsupported structure schema: {value.get('schema')!r}")
        name = normalize_structure_name(str(value.get("name", "")))
        size = _vec3(value.get("size"), "structure size")
        if any(part < 0 or part > MAX_DIMENSION for part in size):
            raise ValueError(f"structure dimensions must be between 0 and {MAX_DIMENSION}")
        raw_palette = value.get("palette")
        if not isinstance(raw_palette, list) or not raw_palette:
            raise ValueError("structure palette must be a non-empty array")
        palette = tuple(StructurePaletteEntry.from_dict(entry) for entry in raw_palette)
        raw_blocks = value.get("blocks", [])
        raw_entities = value.get("entities", [])
        raw_recipes = value.get("recipes", [])
        if not isinstance(raw_blocks, list) or len(raw_blocks) > MAX_BLOCKS:
            raise ValueError(f"structure blocks must be an array with at most {MAX_BLOCKS} entries")
        if not isinstance(raw_entities, list) or len(raw_entities) > MAX_ENTITIES:
            raise ValueError(f"structure entities must be an array with at most {MAX_ENTITIES} entries")
        if not isinstance(raw_recipes, list):
            raise ValueError("structure recipes must be an array")
        blocks = tuple(StructureBlock.from_dict(entry, len(palette)) for entry in raw_blocks)
        for block in blocks:
            if any(part < 0 or part >= size[index] for index, part in enumerate(block.pos)):
                raise ValueError(f"block position {block.pos!r} is outside structure bounds {size!r}")
        metadata = value.get("metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError("structure metadata must be an object")
        return cls(
            name=name,
            data_version=int(value.get("data_version", 0)),
            minecraft_version=str(value.get("minecraft_version", "")),
            size=size,
            palette=palette,
            blocks=blocks,
            entities=tuple(StructureEntity.from_dict(entry) for entry in raw_entities),
            recipes=tuple(StructureRecipe.from_dict(entry) for entry in raw_recipes),
            metadata=dict(metadata),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "name": self.name,
            "data_version": self.data_version,
            "minecraft_version": self.minecraft_version,
            "size": list(self.size),
            "palette": [entry.to_dict() for entry in self.palette],
            "blocks": [entry.to_dict() for entry in self.blocks],
            "entities": [entry.to_dict() for entry in self.entities],
            "recipes": [entry.to_dict() for entry in self.recipes],
            "metadata": dict(self.metadata),
        }
