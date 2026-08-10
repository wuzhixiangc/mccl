"""Dependency-aware survival placement ordering."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from botc.structures.model import StructureBlock, StructureManifest, StructurePaletteEntry


GRAVITY_BLOCKS = {"sand", "red_sand", "gravel", "anvil", "chipped_anvil", "damaged_anvil"}
ATTACHED_SUFFIXES = (
    "_torch", "_button", "_pressure_plate", "_sign", "_banner", "_ladder",
    "_rail", "_vine", "_coral", "_carpet",
)
MULTIBLOCK_SUFFIXES = ("_door", "_bed")


@dataclass(frozen=True, slots=True)
class BuildStep:
    block_index: int
    block: StructureBlock
    palette: StructurePaletteEntry
    world_pos: tuple[int, int, int]
    priority: int
    requires_placement: bool = True


def plan_build(
    manifest: StructureManifest,
    origin: tuple[int, int, int],
    *,
    include_indices: set[int] | None = None,
) -> tuple[BuildStep, ...]:
    steps: list[BuildStep] = []
    for index, block in enumerate(manifest.blocks):
        if include_indices is not None and index not in include_indices:
            continue
        palette = manifest.palette[block.state]
        if palette.support != "placeable" or not palette.placement_item:
            continue
        world_pos = tuple(origin[axis] + block.pos[axis] for axis in range(3))
        requires_placement = not _generated_secondary(palette)
        steps.append(
            BuildStep(
                block_index=index,
                block=block,
                palette=palette,
                world_pos=world_pos,  # type: ignore[arg-type]
                priority=7 if not requires_placement else _priority(palette),
                requires_placement=requires_placement,
            )
        )
    steps.sort(
        key=lambda step: (
            step.priority,
            step.world_pos[1] if step.priority != 4 else -step.world_pos[1],
            step.world_pos[0],
            step.world_pos[2],
        )
    )
    return tuple(steps)


def plan_helper_chain(
    target: tuple[int, int, int],
    *,
    reserved: set[tuple[int, int, int]],
    block_name: Callable[[tuple[int, int, int]], str | None],
    is_replaceable: Callable[[str | None], bool],
    max_depth: int,
    max_blocks: int,
    include_below: bool = True,
) -> tuple[tuple[int, int, int], ...]:
    """Plan the shortest vertical helper column reaching an adjacent support.

    ``include_below=False`` restricts the plan to side columns, for blocks
    whose exact state can never come from clicking the top face below them
    (e.g. top-half stairs and slabs).
    """

    x, y, z = target
    side_tops = (
        (x - 1, y, z),
        (x + 1, y, z),
        (x, y, z - 1),
        (x, y, z + 1),
    )
    support_tops = ((x, y - 1, z), *side_tops) if include_below else side_tops
    candidates: list[tuple[tuple[int, int, int], ...]] = []
    for top_x, top_y, top_z in support_tops:
        descending: list[tuple[int, int, int]] = []
        for scan_y in range(top_y, top_y - max_depth - 1, -1):
            pos = (top_x, scan_y, top_z)
            name = block_name(pos)
            if name is None or pos in reserved:
                descending = []
                break
            if not is_replaceable(name):
                chain = tuple(reversed(descending))
                if chain and len(chain) <= max_blocks:
                    candidates.append(chain)
                break
            descending.append(pos)
    return min(candidates, key=len) if candidates else ()


def _priority(palette: StructurePaletteEntry) -> int:
    path = palette.name.removeprefix("minecraft:")
    if path in GRAVITY_BLOCKS or path.endswith("_concrete_powder"):
        return 3
    if path.endswith(MULTIBLOCK_SUFFIXES) or path.endswith(ATTACHED_SUFFIXES):
        return 4
    if palette.properties.get("waterlogged") == "true":
        return 5
    if path in {"water", "lava"}:
        return 6
    return 1


def _generated_secondary(palette: StructurePaletteEntry) -> bool:
    properties = palette.properties
    return properties.get("half") == "upper" or properties.get("part") == "head"
