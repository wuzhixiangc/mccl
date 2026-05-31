"""Small block semantics used by bot navigation and combat."""

from __future__ import annotations

from pymcclient.world import WorldCache


def normalize_block_name(name: str | None) -> str | None:
    if name is None:
        return None
    return name.split(":", 1)[1] if ":" in name else name


def is_passable_name(name: str | None) -> bool:
    name = normalize_block_name(name)
    if name is None:
        return False
    passable_exact = {
        "air", "cave_air", "void_air", "water", "seagrass", "tall_seagrass",
        "kelp", "kelp_plant", "short_grass", "tall_grass", "fern",
        "large_fern", "dead_bush", "sweet_berry_bush", "crimson_roots",
        "warped_roots", "nether_sprouts", "vine", "weeping_vines",
        "twisting_vines", "cobweb", "tripwire", "rail", "grass",
    }
    passable_suffixes = (
        "_torch", "_button", "_lever", "_sign", "_wall_sign", "_hanging_sign",
        "_wall_hanging_sign", "_banner", "_wall_banner", "_rail", "_carpet",
        "_flower", "_sapling", "_mushroom", "_pressure_plate", "_coral",
        "_coral_fan", "_coral_wall_fan",
    )
    return name in passable_exact or name.endswith(passable_suffixes)


def is_solid_floor_name(name: str | None) -> bool:
    name = normalize_block_name(name)
    if name is None or is_passable_name(name):
        return False
    unsafe_exact = {"lava", "fire", "soul_fire", "cactus", "powder_snow"}
    return name not in unsafe_exact and "campfire" not in name


def block_name(world: WorldCache, x: int, y: int, z: int) -> str | None:
    info = world.get_block_info(x, y, z)
    return None if info is None else info.name


def is_passable(world: WorldCache, x: int, y: int, z: int) -> bool:
    return is_passable_name(block_name(world, x, y, z))


def is_solid_floor(world: WorldCache, x: int, y: int, z: int) -> bool:
    return is_solid_floor_name(block_name(world, x, y, z))
