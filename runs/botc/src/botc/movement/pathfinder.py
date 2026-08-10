"""A* pathfinding helpers for BotC movement."""

from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import math
import os
from typing import Any

from pymcclient import get_compute_bridge
from pymcclient.world_helpers import is_passable, is_solid_floor


BlockPos = tuple[int, int, int]
ENABLE_JAVA_PATHFINDING_ENV = "BOTC_ENABLE_JAVA_PATHFINDING"


def center_feet(position: BlockPos) -> tuple[float, float, float]:
    return position[0] + 0.5, float(position[1]), position[2] + 0.5


@dataclass(slots=True)
class AStarPathState:
    path: list[BlockPos] = field(default_factory=list)
    target: BlockPos | None = None
    planned_at: float = 0.0

    def reset(self) -> None:
        self.path = []
        self.target = None
        self.planned_at = 0.0


@dataclass(frozen=True, slots=True)
class AStarOptions:
    max_nodes: int = 1800
    horizontal_limit: int = 48
    vertical_resolve_range: int = 8


class BotAStarPathfinder:
    """Small translation of mcclient's stand-space A* for pymcclient world caches."""

    def __init__(self, client: Any, options: AStarOptions | None = None) -> None:
        self.client = client
        self.options = options or AStarOptions()
        self.world = getattr(client, "world", None)

    def available(self) -> bool:
        chunks = getattr(self.world, "chunks", None)
        return self.world is not None and bool(chunks)

    def find_path(
        self,
        start: BlockPos,
        goal: BlockPos,
        *,
        goal_tolerance: int = 0,
    ) -> list[BlockPos]:
        if os.environ.get(ENABLE_JAVA_PATHFINDING_ENV, "").lower() in {"1", "true", "yes", "on"}:
            java_path = get_compute_bridge().find_path(
                self.client,
                center_feet(start),
                center_feet(goal),
                goal_tolerance=goal_tolerance,
                max_nodes=self.options.max_nodes,
                horizontal_limit=self.options.horizontal_limit,
                vertical_resolve_range=self.options.vertical_resolve_range,
            )
            if java_path is not None:
                return [(math.floor(x), math.floor(y), math.floor(z)) for x, y, z in java_path]
        if not self.available():
            return []
        start_y = self.stand_y(*start)
        resolved_goal = self.nearest_stand_y(*goal)
        if start_y is None or resolved_goal is None:
            return []

        sx, _sy, sz = start
        start = (sx, start_y, sz)
        goal = resolved_goal
        gx, gy, gz = goal

        def heuristic(node: BlockPos) -> float:
            return abs(node[0] - gx) + abs(node[1] - gy) * 1.5 + abs(node[2] - gz)

        open_set: list[tuple[float, float, BlockPos]] = [(heuristic(start), 0.0, start)]
        came_from: dict[BlockPos, BlockPos] = {}
        cost = {start: 0.0}
        best = start
        best_h = heuristic(start)
        visited = 0
        reached_goal = False

        while open_set and visited < max(100, self.options.max_nodes):
            _priority, current_cost, current = heapq.heappop(open_set)
            if current_cost != cost.get(current):
                continue
            visited += 1
            h = heuristic(current)
            if h < best_h:
                best = current
                best_h = h
            if h <= goal_tolerance:
                best = current
                reached_goal = True
                break

            cx, cy, cz = current
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, nz = cx + dx, cz + dz
                if abs(nx - start[0]) > self.options.horizontal_limit or abs(nz - start[2]) > self.options.horizontal_limit:
                    continue
                for ny in (cy, cy + 1, cy - 1, cy - 2, cy - 3, cy - 4):
                    if dx != 0 and dz != 0 and (not self.can_stand_at(cx + dx, ny, cz) or not self.can_stand_at(cx, ny, cz + dz)):
                        continue
                    if not self.movement_clear(cx, cy, cz, nx, ny, nz):
                        continue
                    step = 1.42 if dx != 0 and dz != 0 else 1.0
                    vertical_cost = max(0, ny - cy) * 1.2 + max(0, cy - ny) * 0.25
                    next_node = (nx, ny, nz)
                    next_cost = current_cost + step + vertical_cost
                    if next_cost >= cost.get(next_node, 1.0e9):
                        continue
                    cost[next_node] = next_cost
                    came_from[next_node] = current
                    heapq.heappush(open_set, (next_cost + heuristic(next_node), next_cost, next_node))

        if not reached_goal and abs(goal[0] - start[0]) <= self.options.horizontal_limit and abs(goal[2] - start[2]) <= self.options.horizontal_limit:
            return []

        path: list[BlockPos] = []
        cursor = best
        while cursor != start:
            path.append(cursor)
            cursor = came_from.get(cursor)
            if cursor is None:
                return []
        path.reverse()
        return path

    def local_recovery_waypoint(
        self,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
    ) -> BlockPos | None:
        if not self.available():
            return None
        px, py, pz = origin
        tx, ty, tz = target
        sx, sy, sz = math.floor(px), math.floor(py), math.floor(pz)
        goal = (math.floor(tx), math.floor(ty), math.floor(tz))
        current_dist = abs(sx - goal[0]) + abs(sy - goal[1]) * 1.2 + abs(sz - goal[2])
        best: BlockPos | None = None
        best_score = 1.0e9
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx == 0 and dz == 0:
                    continue
                nx, nz = sx + dx, sz + dz
                if dx != 0 and dz != 0:
                    if not any(self.can_stand_at(sx + dx, yy, sz) for yy in (sy, sy + 1, sy - 1, sy - 2, sy - 3)):
                        continue
                    if not any(self.can_stand_at(sx, yy, sz + dz) for yy in (sy, sy + 1, sy - 1, sy - 2, sy - 3)):
                        continue
                for ny in (sy, sy + 1, sy - 1, sy - 2, sy - 3, sy - 4):
                    if not self.movement_clear(sx, sy, sz, nx, ny, nz):
                        continue
                    score = abs(nx - goal[0]) + abs(ny - goal[1]) * 1.2 + abs(nz - goal[2])
                    if score > current_dist + 1.0:
                        continue
                    if score < best_score:
                        best_score = score
                        best = (nx, ny, nz)
        return best


    def nearest_stand_y(self, x: int, y: int, z: int, *, radius: int = 3) -> BlockPos | None:
        best: BlockPos | None = None
        best_dist = 1.0e9
        for r in range(radius + 1):
            for ox in range(-r, r + 1):
                for oz in range(-r, r + 1):
                    if max(abs(ox), abs(oz)) != r:
                        continue
                    sy = self.stand_y(x + ox, y, z + oz)
                    if sy is None:
                        continue
                    dist = ox * ox + oz * oz + abs(sy - y) * 0.5
                    if dist < best_dist:
                        best_dist = dist
                        best = (x + ox, sy, z + oz)
            if best is not None:
                return best
        return None

    def surface_stand_y(self, x: int, z: int) -> int | None:
        """Highest standable level of the column (the walkable surface)."""
        for yy in range(320, -65, -1):
            if self.can_stand_at(x, yy, z):
                return yy
        return None

    def stand_y(self, x: int, y: int, z: int) -> int | None:
        for yy in (y, y + 1, y - 1, y + 2, y - 2, y - 3, y - 4, y - 5):
            if self.can_stand_at(x, yy, z):
                return yy
        return None

    def can_stand_at(self, x: int, y: int, z: int) -> bool:
        return (
            self.world is not None
            and is_solid_floor(self.world, x, y - 1, z)
            and is_passable(self.world, x, y, z)
            and is_passable(self.world, x, y + 1, z)
        )

    def movement_clear(self, from_x: int, from_y: int, from_z: int, to_x: int, to_y: int, to_z: int) -> bool:
        if not self.can_stand_at(to_x, to_y, to_z):
            return False
        if to_y > from_y:
            if to_y - from_y > 1:
                return False
            if self.world is None or not is_passable(self.world, from_x, from_y + 2, from_z):
                return False
        return to_y >= from_y - 4

    def body_clear_at(self, x: float, y: float, z: float) -> bool:
        if self.world is None:
            return False
        return is_passable(self.world, math.floor(x), math.floor(y), math.floor(z)) and is_passable(
            self.world,
            math.floor(x),
            math.floor(y) + 1,
            math.floor(z),
        )

    # Player half-width. Samples must reach the true bounding-box edge: a probe
    # radius of 0.29 let descending moves clip ~7mm into step blocks, which the
    # server rejects with a position correction (rubber-band on step-down).
    PLAYER_HALF_WIDTH = 0.3

    def physics_clear_at(self, x: float, y: float, z: float) -> bool:
        r = self.PLAYER_HALF_WIDTH
        for ox, oz in (
            (0.0, 0.0),
            (r, 0.0), (-r, 0.0), (0.0, r), (0.0, -r),
            (r, r), (r, -r), (-r, r), (-r, -r),
        ):
            if not self.body_clear_at(x + ox, y, z + oz):
                return False
        return True

    def movement_segment_clear(
        self,
        from_x: float,
        from_y: float,
        from_z: float,
        to_x: float,
        to_y: float,
        to_z: float,
    ) -> bool:
        if not self.physics_clear_at(to_x, to_y, to_z):
            return False
        distance = math.sqrt((to_x - from_x) ** 2 + (to_y - from_y) ** 2 + (to_z - from_z) ** 2)
        if distance <= 0.24:
            return True
        steps = max(1, math.ceil(distance / 0.08))
        for index in range(1, steps + 1):
            t = index / steps
            x = from_x + (to_x - from_x) * t
            y = from_y + (to_y - from_y) * t
            z = from_z + (to_z - from_z) * t
            if not self.body_clear_at(x, y, z):
                return False
        return True

    def physics_ground_y(self, x: float, y: float, z: float) -> int | None:
        """Highest standable level under any part of the player's bounding box.

        Sampling only the centre column lets the bot "fall" beside a wall its
        own bounding box is resting on; the probe then rejects every move and
        navigation deadlocks. Vanilla supports the player on any overlapped
        block, so sample the box corners too.
        """

        best: int | None = None
        r = self.PLAYER_HALF_WIDTH
        columns = {(math.floor(x + ox), math.floor(z + oz)) for ox, oz in ((0.0, 0.0), (r, r), (r, -r), (-r, r), (-r, -r))}
        for cx, cz in columns:
            for yy in range(math.floor(y), math.floor(y) - 9, -1):
                sy = self.stand_y(cx, yy, cz)
                if sy is not None and float(sy) <= y + 0.08:
                    if best is None or sy > best:
                        best = sy
                    break
        return best


# Public compatibility names now resolve to pymcclient's maintained movement
# implementation. The legacy definitions remain in this file so existing
# source references and monkeypatch paths continue to resolve.
from pymcclient.movement.pathfinder import (  # noqa: E402
    AStarOptions as AStarOptions,
    AStarPathState as AStarPathState,
    AStarPathfinder as BotAStarPathfinder,
    BlockPos as BlockPos,
    center_feet as center_feet,
)
