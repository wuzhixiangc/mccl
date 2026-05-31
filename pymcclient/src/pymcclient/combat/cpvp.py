"""Small CPVP controller primitives.

This module intentionally keeps orchestration state separate from the Java
bridge. The bridge can still own movement, while targeting and item ids live in
testable Python code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import time

from pymcclient.entities import EntityTracker, TrackedEntity
from pymcclient.items import ITEM_IDS_1_21_11, ItemIds, select_hotbar_item_id
from pymcclient.world_helpers import block_name, is_passable, is_solid_floor, normalize_block_name


BlockPos = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class TargetingResult:
    target: TrackedEntity | None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class ChaseAction:
    target: TrackedEntity
    stop_distance: float


@dataclass(frozen=True, slots=True)
class CrystalAction:
    target: TrackedEntity
    reason: str
    base: BlockPos | None = None
    expected_damage: float = 0.0


@dataclass(frozen=True, slots=True)
class AnchorAction:
    target: TrackedEntity
    reason: str
    anchor: BlockPos | None = None
    expected_damage: float = 0.0


@dataclass(slots=True)
class CombatOptions:
    aggressive: bool = False
    ignored_uuids: set[str] = field(default_factory=set)
    target_range: float = 96.0
    chase_stop_distance: float = 4.2
    melee_range: float = 3.1
    place_range: float = 4.8
    min_damage: float = 4.0
    max_self_damage: float = 14.0


@dataclass(slots=True)
class CombatController:
    client: object
    options: CombatOptions = field(default_factory=CombatOptions)
    item_ids: ItemIds = ITEM_IDS_1_21_11
    enabled: bool = False
    target_id: int | None = None
    last_target_time: float = 0.0

    @property
    def tracker(self) -> EntityTracker:
        return self.client.entities

    def start(self, *, aggressive: bool = False, ignored_uuids: set[str] | None = None) -> None:
        self.options.aggressive = aggressive
        self.options.ignored_uuids = set(ignored_uuids or set())
        self.enabled = True
        self.target_id = None

    def stop(self) -> None:
        self.enabled = False
        self.target_id = None

    def choose_target(self) -> TrackedEntity | None:
        return self.choose_target_result().target

    def choose_target_result(self) -> TargetingResult:
        position = getattr(self.client, "position", None)
        if position is None:
            return TargetingResult(None, "missing_client_position")
        current = self.tracker.entities.get(self.target_id) if self.target_id is not None else None
        if (
            current is not None
            and not current.dead
            and current.is_player
            and str(current.uuid) not in self.options.ignored_uuids
            and current.distance_to(position) <= self.options.target_range
        ):
            return TargetingResult(current, "current")
        target = self.tracker.nearest_player(
            position,
            ignore_uuids=self.options.ignored_uuids,
            max_distance=self.options.target_range,
        )
        self.target_id = None if target is None else target.entity_id
        self.last_target_time = time.time()
        return TargetingResult(target, "nearest" if target is not None else "no_live_player")

    def next_action(self) -> ChaseAction | CrystalAction | AnchorAction | None:
        result = self.choose_target_result()
        target = result.target
        if target is None:
            return None
        position = getattr(self.client, "position", None)
        if position is None:
            return None
        distance = target.distance_to(position)
        if distance > self.options.place_range + 1.8:
            return ChaseAction(target, self.options.chase_stop_distance)
        if distance > self.options.melee_range:
            return ChaseAction(target, self.options.melee_range * 0.9)
        if not hasattr(self.client, "world"):
            return AnchorAction(target, "aggressive_close_range") if self.options.aggressive else CrystalAction(target, "close_range")
        if self.crystals_near_target(target):
            return CrystalAction(target, "break_existing_crystal")
        if self.options.aggressive:
            anchor = self.find_anchor_pos(target)
            if anchor is not None:
                return AnchorAction(target, "aggressive_close_range", anchor, self.explosion_damage(anchor_center(anchor), target.position, radius=10.0))
        base = self.find_crystal_base(target)
        return CrystalAction(
            target,
            "close_range" if base is not None else "no_crystal_base",
            base,
            0.0 if base is None else self.explosion_damage(crystal_explosion_pos(base), target.position),
        )

    def select_crystal(self) -> bool:
        return select_hotbar_item_id(self.client, self.item_ids.end_crystal)

    def select_obsidian(self) -> bool:
        return select_hotbar_item_id(self.client, self.item_ids.obsidian)

    def select_anchor(self) -> bool:
        return select_hotbar_item_id(self.client, self.item_ids.respawn_anchor)

    def select_glowstone(self) -> bool:
        return select_hotbar_item_id(self.client, self.item_ids.glowstone)

    def block_name(self, position: BlockPos) -> str | None:
        if not hasattr(self.client, "world"):
            return None
        return block_name(self.client.world, *position)

    def block_entity_clear(self, position: BlockPos, *, ignore_entity_id: int | None = None) -> bool:
        x, y, z = position
        for entity in self.tracker.entities.values():
            if ignore_entity_id is not None and entity.entity_id == ignore_entity_id:
                continue
            if entity.is_crystal:
                continue
            ex, ey, ez = entity.position
            if abs(ex - (x + 0.5)) < 0.8 and abs(ey - y) < 1.2 and abs(ez - (z + 0.5)) < 0.8:
                return False
        return True

    def can_place_crystal(self, base: BlockPos) -> bool:
        x, y, z = base
        base_name = normalize_block_name(self.block_name(base))
        if base_name not in {"obsidian", "bedrock"}:
            return False
        return (
            is_passable(self.client.world, x, y + 1, z)
            and is_passable(self.client.world, x, y + 2, z)
            and self.block_entity_clear((x, y + 1, z))
        )

    def can_place_block(self, position: BlockPos, *, ignore_entity_id: int | None = None) -> bool:
        x, y, z = position
        if not hasattr(self.client, "world"):
            return False
        return (
            is_passable(self.client.world, x, y, z)
            and is_solid_floor(self.client.world, x, y - 1, z)
            and self.block_entity_clear(position, ignore_entity_id=ignore_entity_id)
        )

    def find_crystal_base(self, target: TrackedEntity) -> BlockPos | None:
        player_pos = getattr(self.client, "position", None)
        if player_pos is None:
            return None
        px, py, pz = (math.floor(value) for value in player_pos)
        place_range = int(math.ceil(self.options.place_range))
        best: BlockPos | None = None
        best_score = -1.0e9
        for dx in range(-place_range, place_range + 1):
            for dz in range(-place_range, place_range + 1):
                for dy in range(-5, 6):
                    base = (px + dx, py + dy, pz + dz)
                    if not self.can_place_crystal(base):
                        continue
                    explosion = crystal_explosion_pos(base)
                    if squared_distance(explosion, player_pos) > self.options.place_range * self.options.place_range:
                        continue
                    target_damage = self.explosion_damage(explosion, target.position)
                    self_damage = self.self_damage(explosion, player_pos)
                    if target_damage < self.options.min_damage or self_damage > self.options.max_self_damage:
                        continue
                    horizontal = math.hypot(explosion[0] - target.position[0], explosion[2] - target.position[2])
                    score = target_damage - self_damage * 0.5 + max(0.0, 3.0 - horizontal)
                    if score > best_score:
                        best_score = score
                        best = base
        return best

    def find_anchor_pos(self, target: TrackedEntity) -> BlockPos | None:
        player_pos = getattr(self.client, "position", None)
        if player_pos is None:
            return None
        tx, ty, tz = (math.floor(value) for value in target.position)
        best: BlockPos | None = None
        best_score = -1.0e9
        for x in range(tx - 4, tx + 5):
            for z in range(tz - 4, tz + 5):
                for y in range(ty - 5, ty + 6):
                    anchor = (x, y, z)
                    if not self.can_place_block(anchor):
                        continue
                    explosion = anchor_center(anchor)
                    if squared_distance(explosion, player_pos) > self.options.place_range * self.options.place_range:
                        continue
                    target_damage = self.explosion_damage(explosion, target.position, radius=10.0)
                    self_damage = self.self_damage(explosion, player_pos, shielded=True, radius=10.0) * 0.67
                    if target_damage < self.options.min_damage or self_damage > self.options.max_self_damage:
                        continue
                    target_dist = math.sqrt(squared_distance(explosion, target.position))
                    score = target_damage - self_damage * 0.5 - target_dist * 0.3
                    if score > best_score:
                        best_score = score
                        best = anchor
        return best

    def crystals_near_target(self, target: TrackedEntity, *, radius: float = 7.0) -> list[TrackedEntity]:
        position = getattr(self.client, "position", None)
        if position is None:
            return []
        return [
            crystal
            for crystal in self.tracker.crystals()
            if crystal.distance_to(position) <= self.options.place_range
            and crystal.distance_to(target.position) <= radius
        ]

    @staticmethod
    def explosion_damage(explosion: tuple[float, float, float], target_pos: tuple[float, float, float], *, radius: float = 12.0) -> float:
        dist = math.sqrt(squared_distance(explosion, target_pos))
        if dist >= radius:
            return 0.0
        impact = 1.0 - dist / radius
        return max(0.0, (impact * impact + impact) / 2.0 * 7.0 * radius + 1.0)

    def self_damage(self, explosion: tuple[float, float, float], player_pos: tuple[float, float, float], *, shielded: bool = False, radius: float = 12.0) -> float:
        damage = self.explosion_damage(explosion, player_pos, radius=radius)
        return damage * (0.3 if shielded else 1.0)


def squared_distance(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return sum((float(a[i]) - float(b[i])) ** 2 for i in range(3))


def crystal_explosion_pos(base: BlockPos) -> tuple[float, float, float]:
    return (base[0] + 0.5, base[1] + 1.0, base[2] + 0.5)


def anchor_center(anchor: BlockPos) -> tuple[float, float, float]:
    return (anchor[0] + 0.5, anchor[1] + 0.5, anchor[2] + 0.5)
