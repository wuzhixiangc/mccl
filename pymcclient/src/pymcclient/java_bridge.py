"""Optional JPype bridge for mcclient compute jars.

The bridge is deliberately optional: importing this module must not require a
JVM or jpype. Callers can ask for a bridge and fall back to Python logic when it
is unavailable.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
from typing import Any


LOGGER = logging.getLogger(__name__)
DEFAULT_COMPUTE_JAR_ENV = "MCCLIENT_COMPUTE_JAR"


@dataclass(frozen=True, slots=True)
class JavaBridgeStatus:
    available: bool
    reason: str = ""


@dataclass(frozen=True, slots=True)
class JavaCombatAction:
    kind: str
    entity_id: int = -1
    target: tuple[float, float, float] | None = None
    block: tuple[int, int, int] | None = None
    score: float = 0.0
    reason: str = ""


class McClientComputeBridge:
    def __init__(self, jar_path: str | os.PathLike[str] | None = None) -> None:
        configured_path = os.environ.get(DEFAULT_COMPUTE_JAR_ENV, "") if jar_path is None else str(jar_path)
        self.jar_path = Path(configured_path).expanduser() if configured_path else None
        self._status = JavaBridgeStatus(False, "not_initialized")
        self._classes: dict[str, Any] = {}
        self._jpype: Any = None

    @property
    def status(self) -> JavaBridgeStatus:
        if self._status.reason == "not_initialized":
            self._ensure_loaded()
        return self._status

    @property
    def available(self) -> bool:
        return self.status.available

    def find_path(
        self,
        client: Any,
        start: tuple[float, float, float],
        goal: tuple[float, float, float],
        *,
        goal_tolerance: int = 0,
        max_nodes: int = 1800,
        horizontal_limit: int = 48,
        vertical_resolve_range: int = 8,
    ) -> list[tuple[float, float, float]] | None:
        if not self.available:
            return None
        try:
            world = build_world_snapshot(client, self._classes["WorldSnapshot"])
            entities = build_entity_snapshots(client, self._jpype, self._classes["EntitySnapshot"], self._classes["Vec3d"])
            player = build_player_snapshot(client, self._classes["PlayerSnapshot"], self._classes["Vec3d"])
            options = self._classes["PathOptions"](max_nodes, horizontal_limit, vertical_resolve_range, goal_tolerance)
            from_vec = self._classes["Vec3d"](*start)
            to_vec = self._classes["Vec3d"](*goal)
            result = self._classes["PathfinderService"].findPath(world, entities, player, from_vec, to_vec, options)
            return [(float(vec.x()), float(vec.y()), float(vec.z())) for vec in result]
        except Exception as exc:
            self._status = JavaBridgeStatus(False, f"path_bridge_failed:{type(exc).__name__}:{exc}")
            LOGGER.warning("mcclient compute path bridge failed; falling back to Python", exc_info=True)
            return None

    def next_combat_action(
        self,
        client: Any,
        *,
        mode: str = "pve",
        aggressive: bool = False,
    ) -> JavaCombatAction | None:
        if not self.available:
            return None
        try:
            world = build_world_snapshot(client, self._classes["WorldSnapshot"])
            entities = build_entity_snapshots(client, self._jpype, self._classes["EntitySnapshot"], self._classes["Vec3d"])
            player = build_player_snapshot(client, self._classes["PlayerSnapshot"], self._classes["Vec3d"])
            options = self._classes["CombatOptions"](aggressive or mode == "cpvp", 96.0, 4.2, 3.1, 4.8)
            action = self._classes["CombatPlanner"].nextCpvpAction(world, entities, player, options)
            return java_combat_action_to_python(action)
        except Exception as exc:
            self._status = JavaBridgeStatus(False, f"combat_bridge_failed:{type(exc).__name__}:{exc}")
            LOGGER.warning("mcclient compute combat bridge failed; falling back to Python", exc_info=True)
            return None

    def _ensure_loaded(self) -> None:
        if self.jar_path is None:
            self._status = JavaBridgeStatus(False, f"{DEFAULT_COMPUTE_JAR_ENV} not set")
            return
        if not self.jar_path.exists():
            self._status = JavaBridgeStatus(False, f"jar not found: {self.jar_path}")
            return
        try:
            import jpype  # type: ignore[import-not-found]
        except Exception as exc:
            self._status = JavaBridgeStatus(False, f"jpype unavailable: {exc}")
            return
        try:
            if not jpype.isJVMStarted():
                jpype.startJVM(classpath=[str(self.jar_path)])
            self._jpype = jpype
            for name in (
                "Vec3d",
                "EntitySnapshot",
                "PlayerSnapshot",
                "WorldSnapshot",
                "PathOptions",
                "CombatOptions",
                "PathfinderService",
                "CombatPlanner",
            ):
                self._classes[name] = jpype.JClass(f"com.mcclient.compute.{name}")
            self._status = JavaBridgeStatus(True, "loaded")
        except Exception as exc:
            self._status = JavaBridgeStatus(False, f"jvm_load_failed:{type(exc).__name__}:{exc}")


def build_world_snapshot(client: Any, world_snapshot_class: Any) -> Any:
    world = getattr(client, "world", None)
    xs: list[int] = []
    ys: list[int] = []
    zs: list[int] = []
    names: list[str] = []
    if world is not None:
        for (x, y, z), state_id in world.iter_blocks():
            info = world.block_registry.by_state_id(state_id)
            if info is None:
                continue
            xs.append(int(x))
            ys.append(int(y))
            zs.append(int(z))
            names.append(info.name)
    return world_snapshot_class(xs, ys, zs, names)


def build_entity_snapshots(client: Any, jpype: Any, entity_class: Any, vec_class: Any) -> Any:
    entities = getattr(getattr(client, "entities", None), "entities", {})
    result = []
    for entity in entities.values():
        position = getattr(entity, "position", (0.0, 0.0, 0.0))
        result.append(
            entity_class(
                int(getattr(entity, "entity_id", -1)),
                int(getattr(entity, "entity_type", -1) or -1),
                vec_class(float(position[0]), float(position[1]), float(position[2])),
                "" if getattr(entity, "uuid", None) is None else str(entity.uuid),
                str(getattr(entity, "name", "") or ""),
                bool(getattr(entity, "dead", False)),
                bool(getattr(entity, "is_player", False)),
                bool(getattr(entity, "is_crystal", False)),
            )
        )
    return jpype.JArray(entity_class)(result)


def build_player_snapshot(client: Any, player_class: Any, vec_class: Any) -> Any:
    position = getattr(client, "position", None) or (0.0, 0.0, 0.0)
    yaw, pitch = getattr(client, "rotation", (0.0, 0.0))
    health = getattr(client, "health", None)
    selected = getattr(client, "selected_hotbar_slot", 0)
    return player_class(
        vec_class(float(position[0]), float(position[1]), float(position[2])),
        vec_class(float(yaw), float(pitch), 0.0),
        bool(getattr(client, "on_ground", True)),
        float(health if health is not None else 20.0),
        int(selected),
    )


def java_combat_action_to_python(action: Any) -> JavaCombatAction:
    block = action.block()
    target = action.target()
    return JavaCombatAction(
        kind=str(action.kind()),
        entity_id=int(action.entityId()),
        block=None if block is None else (int(block.x()), int(block.y()), int(block.z())),
        target=None if target is None else (float(target.x()), float(target.y()), float(target.z())),
        score=float(action.score()),
        reason=str(action.reason()),
    )


_DEFAULT_BRIDGE: McClientComputeBridge | None = None


def get_compute_bridge() -> McClientComputeBridge:
    global _DEFAULT_BRIDGE
    if _DEFAULT_BRIDGE is None:
        _DEFAULT_BRIDGE = McClientComputeBridge()
    return _DEFAULT_BRIDGE
