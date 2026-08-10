"""Material closure and conservative 3x3 crafting plans."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import ceil
from typing import Iterable, Mapping

from botc.structures.model import StructureManifest, StructureRecipe


@dataclass(frozen=True, slots=True)
class CraftBatch:
    recipe: StructureRecipe
    crafts: int

    @property
    def produced(self) -> int:
        return self.recipe.count * self.crafts


@dataclass(frozen=True, slots=True)
class MaterialPlan:
    final_items: dict[str, int]
    raw_items: dict[str, int]
    missing_raw: dict[str, int]
    craft_batches: tuple[CraftBatch, ...]
    direct_only: dict[str, int]

    @property
    def ready(self) -> bool:
        return not self.missing_raw


def required_placement_items(
    manifest: StructureManifest,
    block_indices: Iterable[int] | None = None,
) -> Counter[str]:
    selected = range(len(manifest.blocks)) if block_indices is None else block_indices
    required: Counter[str] = Counter()
    for index in selected:
        block = manifest.blocks[index]
        palette = manifest.palette[block.state]
        if palette.support == "placeable" and palette.placement_item:
            required[palette.placement_item] += 1
    return required


def plan_materials(
    manifest: StructureManifest,
    inventory: Mapping[str, int],
    block_indices: Iterable[int] | None = None,
) -> MaterialPlan:
    final_items = required_placement_items(manifest, block_indices)
    recipes = {recipe.output: recipe for recipe in manifest.recipes if recipe.kind in {"crafting_shaped", "crafting_shapeless"}}
    for output in final_items:
        recipes.update(_builtin_recipe_closure(output))

    available = Counter({normalize_item(name): max(0, int(count)) for name, count in inventory.items()})
    raw_required: Counter[str] = Counter()
    direct_only: Counter[str] = Counter()
    batches_by_output: dict[str, CraftBatch] = {}
    visiting: set[str] = set()

    def satisfy(item: str, count: int) -> None:
        item = normalize_item(item)
        from_inventory = min(count, available[item])
        available[item] -= from_inventory
        count -= from_inventory
        if count <= 0:
            return
        recipe = recipes.get(item)
        if recipe is None:
            raw_required[item] += count
            direct_only[item] += count
            return
        if item in visiting:
            raw_required[item] += count
            direct_only[item] += count
            return
        crafts = ceil(count / recipe.count)
        previous = batches_by_output.get(item)
        batches_by_output[item] = CraftBatch(recipe, crafts + (previous.crafts if previous else 0))
        visiting.add(item)
        ingredient_counts = Counter(ingredient for ingredient in recipe.ingredients if ingredient)
        for ingredient, per_craft in ingredient_counts.items():
            satisfy(ingredient, per_craft * crafts)
        visiting.remove(item)
        surplus = crafts * recipe.count - count
        if surplus:
            available[item] += surplus

    for item, count in final_items.items():
        satisfy(item, count)

    missing = {item: count for item, count in raw_required.items() if count > 0}
    batches = tuple(
        batches_by_output[item]
        for item in _topological_outputs(batches_by_output)
    )
    return MaterialPlan(
        final_items=dict(final_items),
        raw_items=dict(raw_required),
        missing_raw=missing,
        craft_batches=batches,
        direct_only=dict(direct_only),
    )


def inventory_counts(client: object) -> dict[str, int]:
    inventory = getattr(client, "inventory", None)
    if inventory is None:
        return {}
    counts: Counter[str] = Counter()
    for slot in inventory.non_empty_inventory_item_slots().values():
        if slot.item.item_name:
            counts[slot.item.item_name] += slot.item.count
    return dict(counts)


def _topological_outputs(batches: Mapping[str, CraftBatch]) -> list[str]:
    ordered: list[str] = []
    visited: set[str] = set()

    def visit(output: str) -> None:
        if output in visited:
            return
        visited.add(output)
        batch = batches[output]
        for ingredient in batch.recipe.ingredients:
            if ingredient in batches:
                visit(ingredient)
        ordered.append(output)

    for output in batches:
        visit(output)
    return ordered


def _builtin_recipe_closure(output: str) -> dict[str, StructureRecipe]:
    output = normalize_item(output)
    recipes: dict[str, StructureRecipe] = {}
    queue = [output]
    while queue:
        item = queue.pop()
        if item in recipes:
            continue
        recipe = _builtin_recipe(item)
        if recipe is None:
            continue
        recipes[item] = recipe
        queue.extend(ingredient for ingredient in recipe.ingredients if ingredient)
    return recipes


def _builtin_recipe(output: str) -> StructureRecipe | None:
    path = output.removeprefix("minecraft:")
    wood_families = (
        "oak", "spruce", "birch", "jungle", "acacia", "dark_oak",
        "mangrove", "cherry", "pale_oak", "crimson", "warped",
    )
    for family in wood_families:
        base = f"minecraft:{family}_planks"
        if path == f"{family}_planks":
            source = (
                f"minecraft:{family}_stem"
                if family in {"crimson", "warped"}
                else f"minecraft:{family}_log"
            )
            return _recipe(output, 4, 1, 1, [source])
        if path == f"{family}_stairs":
            return _recipe(output, 4, 3, 3, [base, None, None, base, base, None, base, base, base])
        if path == f"{family}_slab":
            return _recipe(output, 6, 3, 1, [base, base, base])
        if path == f"{family}_door":
            return _recipe(output, 3, 2, 3, [base] * 6)
        if path == f"{family}_trapdoor":
            return _recipe(output, 2, 3, 2, [base] * 6)
        if path == f"{family}_pressure_plate":
            return _recipe(output, 1, 2, 1, [base, base])
        if path == f"{family}_button":
            return _recipe(output, 1, 1, 1, [base])
        if path == f"{family}_fence":
            stick = "minecraft:stick"
            return _recipe(output, 3, 3, 2, [base, stick, base, base, stick, base])
        if path == f"{family}_fence_gate":
            stick = "minecraft:stick"
            return _recipe(output, 1, 3, 2, [stick, base, stick, stick, base, stick])

    stone_bases = {
        "stone": "stone",
        "cobblestone": "cobblestone",
        "mossy_cobblestone": "mossy_cobblestone",
        "stone_brick": "stone_bricks",
        "mossy_stone_brick": "mossy_stone_bricks",
        "brick": "bricks",
        "nether_brick": "nether_bricks",
        "sandstone": "sandstone",
        "red_sandstone": "red_sandstone",
        "quartz": "quartz_block",
        "purpur": "purpur_block",
        "prismarine": "prismarine",
        "dark_prismarine": "dark_prismarine",
        "deepslate_brick": "deepslate_bricks",
        "deepslate_tile": "deepslate_tiles",
        "polished_deepslate": "polished_deepslate",
        "blackstone": "blackstone",
        "polished_blackstone": "polished_blackstone",
        "polished_blackstone_brick": "polished_blackstone_bricks",
        "end_stone_brick": "end_stone_bricks",
    }
    for prefix, base_path in stone_bases.items():
        base = f"minecraft:{base_path}"
        if path == f"{prefix}_stairs":
            return _recipe(output, 4, 3, 3, [base, None, None, base, base, None, base, base, base])
        if path == f"{prefix}_slab":
            return _recipe(output, 6, 3, 1, [base, base, base])
        if path == f"{prefix}_wall":
            return _recipe(output, 6, 3, 2, [base] * 6)

    simple = {
        "minecraft:stone_bricks": _recipe(
            "minecraft:stone_bricks", 4, 2, 2, ["minecraft:stone"] * 4
        ),
        "minecraft:stick": _recipe("minecraft:stick", 4, 1, 2, ["minecraft:oak_planks", "minecraft:oak_planks"]),
        "minecraft:crafting_table": _recipe("minecraft:crafting_table", 1, 2, 2, ["minecraft:oak_planks"] * 4),
        "minecraft:chest": _recipe(
            "minecraft:chest", 1, 3, 3,
            ["minecraft:oak_planks", "minecraft:oak_planks", "minecraft:oak_planks",
             "minecraft:oak_planks", None, "minecraft:oak_planks",
             "minecraft:oak_planks", "minecraft:oak_planks", "minecraft:oak_planks"],
        ),
        "minecraft:ladder": _recipe(
            "minecraft:ladder", 3, 3, 3,
            ["minecraft:stick", None, "minecraft:stick", "minecraft:stick", "minecraft:stick",
             "minecraft:stick", "minecraft:stick", None, "minecraft:stick"],
        ),
        "minecraft:glass_pane": _recipe("minecraft:glass_pane", 16, 3, 2, ["minecraft:glass"] * 6),
        "minecraft:iron_bars": _recipe("minecraft:iron_bars", 16, 3, 2, ["minecraft:iron_ingot"] * 6),
    }
    return simple.get(output)


def _recipe(
    output: str,
    count: int,
    width: int,
    height: int,
    ingredients: list[str | None],
) -> StructureRecipe:
    return StructureRecipe(
        output=normalize_item(output),
        count=count,
        width=width,
        height=height,
        ingredients=tuple(None if item is None else normalize_item(item) for item in ingredients),
    )


def normalize_item(value: str) -> str:
    return value if ":" in value else f"minecraft:{value}"
