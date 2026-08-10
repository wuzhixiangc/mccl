"""Navigation helpers that keep BotC movement tied to server-visible state."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any, Callable

from botc.movement.motor import MovementPhysicsState
from botc.movement.pathfinder import BotAStarPathfinder

Position = tuple[float, float, float]


def distance_3d(a: Position, b: Position) -> float:
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


@dataclass(frozen=True, slots=True)
class MovementObservation:
    """Snapshot of the three positions used to judge movement progress."""

    predicted: Position | None
    server: Position | None
    observer: Position | None = None

    @property
    def visible(self) -> Position | None:
        return self.observer or self.server

    @property
    def best_effort(self) -> Position | None:
        return self.predicted or self.visible

    def visible_distance_to(self, target: Position) -> float | None:
        return None if self.visible is None else distance_3d(self.visible, target)

    def best_effort_distance_to(self, target: Position) -> float | None:
        return None if self.best_effort is None else distance_3d(self.best_effort, target)


class MovementNavigator:
    """Small interface for movement math shared by BotTaskController and tests."""

    def observation(self, client: Any, observer_position: Position | None = None) -> MovementObservation:
        return MovementObservation(
            predicted=getattr(client, "position", None),
            server=getattr(client, "server_position", None),
            observer=observer_position,
        )

    def origin(self, client: Any) -> Position | None:
        """Use commanded position for continuous movement between server corrections.

        Minecraft servers usually do not echo every accepted player move. A stale
        ``server_position`` is still useful for corrections, but using it as the
        step origin replays the same absolute move forever.
        """

        return self.observation(client).best_effort

    def arrival_origin(self, client: Any) -> Position | None:
        observation = self.observation(client)
        last_move = float(getattr(client, "last_move_sent_at", 0.0) or 0.0)
        last_sync = float(getattr(client, "last_server_position_at", 0.0) or 0.0)
        if observation.server is not None and last_sync >= last_move:
            return observation.server
        return observation.predicted or observation.server

    def target_distance(self, client: Any, target: Position) -> float | None:
        origin = self.arrival_origin(client)
        return None if origin is None else distance_3d(origin, target)

    def target_outside_loaded_chunks(self, client: Any, target: Position) -> bool:
        world = getattr(client, "world", None)
        chunks = getattr(world, "chunks", None)
        if world is None or not chunks:
            return True
        chunk_x = math.floor(target[0]) // 16
        chunk_z = math.floor(target[2]) // 16
        if hasattr(world, "is_chunk_loaded") and world.is_chunk_loaded(chunk_x, chunk_z):
            return False
        loaded = list(chunks)
        return all(abs(chunk_x - cx) > 1 or abs(chunk_z - cz) > 1 for cx, cz in loaded)

    def arrival_is_stable(
        self,
        client: Any,
        physics: MovementPhysicsState,
        target: Position,
        stop_distance: float,
        clear_on_arrival: bool,
        *,
        pathfinder_factory: Callable[[Any], BotAStarPathfinder] = BotAStarPathfinder,
    ) -> bool:
        if not clear_on_arrival:
            observation = self.observation(client)
            if observation.server is not None and distance_3d(observation.server, target) > stop_distance + 0.5:
                return False
            return True
        origin = self.arrival_origin(client)
        if origin is None or distance_3d(origin, target) > stop_distance:
            return False
        vertical_delta = abs(target[1] - origin[1])
        if vertical_delta <= min(0.25, max(0.1, stop_distance)):
            return True
        pathfinder = pathfinder_factory(client)
        if not pathfinder.available():
            return physics.on_ground
        ground_y = pathfinder.physics_ground_y(origin[0], origin[1], origin[2])
        stable = ground_y is not None and abs(origin[1] - float(ground_y)) <= 0.08
        if not stable:
            return False
        return abs(float(ground_y) - target[1]) <= max(0.35, stop_distance)

    def step_budget(
        self,
        physics: MovementPhysicsState,
        configured_speed: float,
        *,
        tick_seconds: float,
        now: float | None = None,
    ) -> float:
        now = time.monotonic() if now is None else now
        previous = physics.last_step_time
        if previous <= 0.0:
            physics.last_step_time = now
            return 0.0
        elapsed = now - previous
        if elapsed < tick_seconds:
            return 0.0
        physics.last_step_time = now
        elapsed = min(elapsed, tick_seconds)
        budget = configured_speed * (elapsed / tick_seconds)
        return 0.0 if budget < 0.005 else budget


from pymcclient.movement import (  # noqa: E402
    MovementNavigator as MovementNavigator,
    MovementObservation as MovementObservation,
    distance_3d as distance_3d,
)
