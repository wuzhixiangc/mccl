"""Authenticated structure storage and survival-build support for BotC."""

from botc.structures.model import (
    StructureBlock,
    StructureEntity,
    StructureManifest,
    StructurePaletteEntry,
    StructureRecipe,
    normalize_structure_name,
)
from botc.structures.storage import StructureRecord, StructureRepository

__all__ = [
    "StructureBlock",
    "StructureEntity",
    "StructureManifest",
    "StructurePaletteEntry",
    "StructureRecipe",
    "StructureRecord",
    "StructureRepository",
    "normalize_structure_name",
]
