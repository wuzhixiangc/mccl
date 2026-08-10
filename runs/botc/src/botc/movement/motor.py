"""Low-level movement state used by BotC navigation."""

from __future__ import annotations

from dataclasses import dataclass
import time

from botc.movement.pathfinder import BlockPos


@dataclass(slots=True)
class MovementPhysicsState:
    vy: float = 0.0
    on_ground: bool = True
    blocked_ticks: int = 0
    no_progress_ticks: int = 0
    progress_key: BlockPos | None = None
    progress_distance: float | None = None
    progress_time: float = 0.0
    terrain_step_target: tuple[float, float, float] | None = None
    terrain_step_origin: tuple[float, float, float] | None = None
    terrain_step_phase: str = ""
    pause_until: float = 0.0
    last_position: tuple[float, float, float] | None = None
    last_step_time: float = 0.0
    sync_repeat_count: int = 0
    last_sync_time: float = 0.0
    follow_entity_missing_since: float = 0.0
    last_debug_log: float = 0.0

    def reset_navigation(self) -> None:
        self.blocked_ticks = 0
        self.no_progress_ticks = 0
        self.progress_key = None
        self.progress_distance = None
        self.progress_time = 0.0
        self.terrain_step_target = None
        self.terrain_step_origin = None
        self.terrain_step_phase = ""

    def reset_motion(self) -> None:
        self.vy = 0.0
        self.on_ground = True
        self.pause_until = 0.0
        self.last_position = None
        self.last_step_time = time.monotonic()
        self.sync_repeat_count = 0
        self.last_sync_time = 0.0
        self.follow_entity_missing_since = 0.0
        self.last_debug_log = 0.0
        self.reset_navigation()


from pymcclient.movement import MovementPhysicsState as MovementPhysicsState  # noqa: E402
