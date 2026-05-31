"""Minecraft connection flow and chat command handling for BotC."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
import json
import logging
import math
import queue
import re
import shlex
import socket
import sys
import threading
import time
from typing import Any

from pymcclient import MinecraftClient, entity_info, get_compute_bridge
from pymcclient.packets.registry import RawPacket
from pymcclient.protocol.types import BufferReader, ProtocolError
from pymcclient.world_helpers import is_passable, is_solid_floor

from botc.deepseek import DeepSeekClient, minecraft_safe_reply
from botc.movement import AStarPathState, BlockPos, BotAStarPathfinder, MovementNavigator, MovementPhysicsState


CommandKind = str

LOGGER = logging.getLogger(__name__)
COLOR_CODE_RE = re.compile(r"(?i)\u00a7[0-9a-fklmnor]")
COMMAND_RE = re.compile(r"(?:^|(?<=[\s:>\u00bb]))!(?P<kind>[a-z_]+)(?:\s+(?P<message>.*))?", re.IGNORECASE)
AMP_COMMAND_RE = re.compile(r"(?:^|(?<=[\s:>\u00bb]))&(?P<kind>[a-z_]+)(?:\s+(?P<message>.*))?", re.IGNORECASE)
PLAYER_NAME_RE = re.compile(r"[A-Za-z0-9_]{1,16}")
PLAYER_NAME_FULL_RE = re.compile(r"^[A-Za-z0-9_]{1,16}$")
CHAT_NAME_PATTERN = r"[^\s:><\u00bb\[\]()]{1,32}"
CHAT_NAME_RE = re.compile(CHAT_NAME_PATTERN)
CHAT_NAME_FULL_RE = re.compile(rf"^{CHAT_NAME_PATTERN}$")
PRIVATE_TELL_SENDER_PATTERNS = (
    re.compile(rf"(?P<sender>{CHAT_NAME_PATTERN})\s+(?:whispers?|tells?\s+you|msgs?\s+you|悄悄地对你说|对你说|私聊你)\b.*[:：]\s*$", re.IGNORECASE),
    re.compile(rf"(?:from|来自)\s+(?P<sender>{CHAT_NAME_PATTERN}).*(?:whispers?|tell|msg|私聊|悄悄话).*[:：]\s*$", re.IGNORECASE),
    re.compile(rf"(?P<sender>{CHAT_NAME_PATTERN})\s*(?:->|=>|»)\s*(?:me|you|你|我|bot[A-Za-z0-9_]*)\s*[]:：>]?\s*$", re.IGNORECASE),
)
SENDER_PATTERNS = (
    re.compile(rf"<(?P<sender>{CHAT_NAME_PATTERN})>\s*$"),
    re.compile(rf"(?P<sender>{CHAT_NAME_PATTERN})\s*(?:[:>\u00bb]|->|=>)\s*$"),
)
RESERVED_HELP_LABELS = {
    "ai",
    "history",
    "entity",
    "use",
    "block",
    "container",
    "common",
    "recognized",
    "local",
    "help",
    "multibot",
    "owner",
    "op",
    "childbot",
    "examples",
}
AI_COMMANDS = {"chat", "tell"}
HISTORY_COMMANDS = {"appendhistory", "clearhistory", "system"}
ROOT_CONTROL_COMMANDS = {"create_bot", "create_rbot", "ctrl_bot", "connect_fabric", "squad"}
CHILD_CONTROL_COMMANDS = {"logout", "auto", "switch"}
FUNCTION_COMMANDS = {"function", "function_stop", "function_force_stop"}
TASK_COMMANDS = {
    "goto",
    "follow",
    "follow_entity",
    "unfollow",
    "debug",
    "show_logs",
    "allowfly",
    "physics",
    "set_speed",
    "fly",
    "stop",
    "collect",
    "transfer",
    "antiafk",
    "cpvp",
    "cpvp_stop",
    "pve",
    "pve_stop",
}
BOT_ACTION_COMMANDS = {
    "help",
    "attack",
    "attackid",
    "attack_entity",
    "interact",
    "interact_entity",
    "lookat",
    "look_at",
    "use",
    "use_once",
    "throw_item",
    "start_use",
    "use_for",
    "hold_use",
    "charge_item",
    "useblock",
    "use_block",
    "use_held_item_on_block",
    "specialblock",
    "getitem_from_container",
    "getitem_from_containter",
    "clickcontainer",
    "click_container",
    "quick_move",
    "move_slot",
    "swap_with_hotbar",
    "move_to_hotbar",
    "item_to_hotbar",
    "equip_armor",
    "wear_armor",
    "inventory_items",
    "items",
    "drop_window_slot",
    "closecontainer",
    "close_container",
    "respawn",
    "slot",
    "drop",
    "dropone",
    "drop_one",
    "releaseuse",
    "release_use",
    "offhand",
    "dig",
    "swing",
    "request_inventory",
    "inventory",
    "window",
    "list",
    "players",
    "info",
    "status",
    "command",
    "botchat",
    "say",
}
UNSUPPORTED_MC_COMMANDS = {
    "create",
    "login",
    "api",
    "attach",
    "attachmulti",
    "control",
    "inventory_ui",
}
OWNER_BLOCKED_MC_COMMANDS = FUNCTION_COMMANDS
OP_COMMANDS = HISTORY_COMMANDS | ROOT_CONTROL_COMMANDS | BOT_ACTION_COMMANDS | TASK_COMMANDS | FUNCTION_COMMANDS | UNSUPPORTED_MC_COMMANDS
KNOWN_COMMANDS = AI_COMMANDS | OP_COMMANDS
OWNER_ACTION_COMMANDS = (BOT_ACTION_COMMANDS | TASK_COMMANDS | UNSUPPORTED_MC_COMMANDS | CHILD_CONTROL_COMMANDS) - OWNER_BLOCKED_MC_COMMANDS
MESSAGE_REQUIRED_COMMANDS = {
    "chat",
    "tell",
    "appendhistory",
    "system",
    "command",
    "botchat",
    "say",
    "create_bot",
    "create_rbot",
    "ctrl_bot",
    "connect_fabric",
    "squad",
    "auto",
}
MAX_AUTOMATION_SOURCE_LENGTH = 600
MAX_AUTOMATION_STEPS = 24
MAX_AUTOMATION_NAME_LENGTH = 24
MAX_AUTOMATION_REPEAT = 25
MAX_AUTOMATION_WAIT_SECONDS = 30.0
DEFAULT_WALK_SPEED = 0.20
DEFAULT_FLY_SPEED = 0.32
MAX_MOVE_HORIZONTAL = 0.36
MAX_MOVE_VERTICAL = 0.60
MAX_SAFE_FOLLOW_DISTANCE = 500.0
MAX_SAFE_VERTICAL_DELTA = 256.0
MAX_TURN_DEGREES_PER_TICK = 30.0
FOLLOW_ENTITY_MISSING_SECONDS = 2.0
MOVEMENT_SYNC_PAUSE_SECONDS = 0.25
PATH_REPLAN_SECONDS = 1.0
MOVEMENT_TICK_SECONDS = 0.05
AUTOMATION_ACTION_COMMANDS = BOT_ACTION_COMMANDS - {
    "help",
    "command",
    "botchat",
    "say",
    "use_for",
    "hold_use",
    "charge_item",
}
PVE_ATTACKABLE_ENTITY_KINDS = {"hostile", "mob", "animal", "passive", "ambient"}
PVE_INVALID_ATTACK_NAME_HINTS = {
    "experience_orb",
    "xp_orb",
    "item",
    "item_entity",
    "display",
    "projectile",
    "arrow",
    "fireball",
    "boat",
    "minecart",
}


@dataclass(frozen=True, slots=True)
class BotConfig:
    host: str = "lblt.xyz"
    port: int = 25565
    username: str = "bot751225"
    password: str = "751225"
    timeout: float = 10.0
    poll_timeout: float = 0.25
    login_delay: float = 1.0
    post_login_delay: float = 1.5
    menu_timeout: float = 15.0
    menu_slot: int = 13
    hotbar_slot: int = 3
    reconnect_delay: float = 5.0
    debug: bool = False
    use_srv: bool = True
    login_as_chat: bool = False
    once: bool = False
    entry_flow: str = "lblt"
    operators: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChatCommand:
    kind: CommandKind
    message: str
    sender: str | None
    original_text: str
    prefix: str = "!"
    aim_target: AimTarget | None = None


@dataclass(frozen=True, slots=True)
class BotReply:
    command: ChatCommand
    text: str


@dataclass(frozen=True, slots=True)
class PendingServerCommand:
    command: ChatCommand
    sent_at: float
    server_command: str


@dataclass(frozen=True, slots=True)
class AutomationStep:
    kind: str
    message: str = ""


@dataclass(slots=True)
class AutomationProgram:
    name: str
    steps: list[AutomationStep]
    source: str = ""


@dataclass(slots=True)
class AutomationRun:
    program: AutomationProgram
    repeat_remaining: int
    step_index: int = 0
    wait_until: float = 0.0


SQUAD_ROLES = {"leader", "fighter", "guard", "support"}


@dataclass(slots=True)
class SquadMemberState:
    name: str
    role: str = "fighter"
    current_target: int | None = None
    last_action: str = ""
    last_error: str = ""
    last_command_at: float = 0.0


@dataclass(slots=True)
class SquadState:
    name: str
    members: dict[str, SquadMemberState] = field(default_factory=dict)
    mode: str = "idle"
    leader: str | None = None
    guard_target: str | None = None
    forced_target: int | str | None = None
    radius: float = 32.0
    max_attackers_per_target: int = 2
    rejected_targets: dict[int, float] = field(default_factory=dict)

    def member_names(self) -> list[str]:
        return sorted(self.members)


@dataclass(frozen=True, slots=True)
class AimTarget:
    x: int
    y: int
    z: int
    face: int
    hit_position: tuple[float, float, float]


@dataclass(slots=True)
class BotTaskController:
    task: str | None = None
    target: tuple[float, float, float] | None = None
    target_entity_id: int | None = None
    follow_player: str | None = None
    stop_distance: float = 0.45
    walk_speed: float = DEFAULT_WALK_SPEED
    fly_speed: float = DEFAULT_FLY_SPEED
    allow_fly: bool = False
    physics_enabled: bool = False
    antiafk_enabled: bool = False
    debug_enabled: bool = False
    show_logs_enabled: bool = False
    combat_mode: str | None = None
    collect_radius: float = 8.0
    ignore_names: set[str] = field(default_factory=set)
    last_attack: float = 0.0
    last_antiafk: float = 0.0
    path_state: AStarPathState = field(default_factory=AStarPathState)
    physics: MovementPhysicsState = field(default_factory=MovementPhysicsState)
    navigator: MovementNavigator = field(default_factory=MovementNavigator)

    def handle(self, client: MinecraftClient, command: ChatCommand) -> str:
        kind = command.kind
        args = parse_args(command.message)
        if kind == "stop":
            self.clear()
            return "Stopped active BotC task."
        if kind == "unfollow":
            self.clear()
            return "Stopped follow/goto task."
        if kind == "goto":
            x, y, z = xyz_or_aim_required(client, args, command.aim_target)
            stop = float_arg(args, 1 if args and args[0].lower() == "aim" else 3, 0.45)
            self._set_movement("goto", (x, y, z), stop=stop)
            return f"Goto target set to {x:.1f} {y:.1f} {z:.1f}."
        if kind == "fly":
            x, y, z = xyz_or_aim_required(client, args, command.aim_target)
            self.allow_fly = True
            self._set_movement("fly", (x, y, z), stop=0.8)
            return f"Fly target set to {x:.1f} {y:.1f} {z:.1f}."
        if kind == "follow":
            player = args[0] if args else (command.sender or "")
            if not player:
                raise ValueError("usage: follow <player>")
            self.clear()
            self.task = "follow"
            self.follow_player = player.lower()
            self.stop_distance = float_arg(args, 1, 3.0)
            self._debug_log("follow target set player=%s stop=%.2f sender=%s", player, self.stop_distance, command.sender)
            return f"Following player {player}."
        if kind == "follow_entity":
            entity_id = int_required(args, 0, "entity_id")
            self.clear()
            self.task = "follow_entity"
            self.target_entity_id = entity_id
            self.stop_distance = float_arg(args, 1, 3.0)
            self._debug_log("follow_entity target set entity_id=%s stop=%.2f sender=%s", entity_id, self.stop_distance, command.sender)
            return f"Following entity {entity_id}."
        if kind == "allowfly":
            self.allow_fly = bool_setting(args, True)
            if not self.allow_fly and self.task == "fly":
                self.clear()
            return "Allowfly " + ("enabled." if self.allow_fly else "disabled.")
        if kind == "physics":
            self.physics_enabled = bool_setting(args, True)
            return "Physics " + ("enabled." if self.physics_enabled else "disabled.")
        if kind == "set_speed":
            speed = float_arg(args, 0, self.walk_speed)
            speed = max(0.03, min(0.34, speed))
            self.walk_speed = speed
            self.fly_speed = speed
            return f"Speed set to {speed:.2f}."
        if kind == "debug":
            self.debug_enabled = bool_setting(args, True)
            self._debug_log("debug toggled enabled=%s", self.debug_enabled)
            return "Move debug " + ("enabled." if self.debug_enabled else "disabled.")
        if kind == "show_logs":
            self.show_logs_enabled = bool_setting(args, True)
            self._debug_log("show_logs toggled enabled=%s", self.show_logs_enabled)
            return "Task logs " + ("enabled." if self.show_logs_enabled else "disabled.")
        if kind == "antiafk":
            self.antiafk_enabled = bool_setting(args, True)
            return "AntiAFK " + ("enabled." if self.antiafk_enabled else "disabled.")
        if kind == "collect":
            radius = max(1.0, min(32.0, float_arg(args, 0, 8.0)))
            self.clear()
            self.task = "collect"
            self.collect_radius = radius
            return f"Collect task enabled within {radius:.1f} blocks."
        if kind == "cpvp":
            self._set_combat("cpvp", command.message)
            return "CPvP task enabled."
        if kind == "pve":
            self._set_combat("pve", command.message)
            return "PVE task enabled."
        if kind in {"cpvp_stop", "pve_stop"}:
            self.combat_mode = None
            if self.task in {"cpvp", "pve"}:
                self.clear()
            return "Combat task stopped."
        if kind == "transfer":
            client.command("server")
            return "Transfer/server command requested."
        raise ValueError(f"Unsupported task command: {kind}")

    def clear(self) -> None:
        self.task = None
        self.target = None
        self.target_entity_id = None
        self.follow_player = None
        self.combat_mode = None
        self.path_state.reset()
        self.physics.reset_motion()

    def note_server_position(self, client: MinecraftClient, position: tuple[float, float, float] | None) -> None:
        if position is None:
            return
        previous = self.physics.last_position
        self.physics.last_position = position
        self.physics.pause_until = time.monotonic() + MOVEMENT_SYNC_PAUSE_SECONDS
        self.path_state.reset()
        self.physics.reset_navigation()
        pathfinder = BotAStarPathfinder(client)
        ground_y = pathfinder.physics_ground_y(*position) if pathfinder.available() else None
        self.physics.on_ground = ground_y is not None and abs(position[1] - float(ground_y)) <= 0.08
        self.physics.vy = 0.0
        LOGGER.debug("server position sync previous=%s position=%s grounded=%s", previous, position, self.physics.on_ground)

    def tick(self, client: MinecraftClient) -> None:
        self._debug_tick_summary(client)
        if self.antiafk_enabled:
            self._tick_antiafk(client)
        if self.combat_mode is not None:
            self._tick_combat(client)
            return
        if self.task == "collect":
            self._tick_collect(client)
            return
        if self.task in {"goto", "fly"} and self.target is not None:
            if self.task == "fly":
                self._step_towards(client, self.target, self.stop_distance, fly=True)
            else:
                self._path_step_towards(client, self.target, self.stop_distance, clear_on_arrival=True)
            return
        if self.task == "follow_entity" and self.target_entity_id is not None:
            entity = entity_by_id(client, self.target_entity_id)
            if entity is not None:
                self.physics.follow_entity_missing_since = 0.0
                self._debug_log(
                    "follow_entity resolved id=%s pos=%s bot_pos=%s stop=%.2f",
                    self.target_entity_id,
                    getattr(entity, "position", None),
                    client.position,
                    self.stop_distance,
                )
                self._path_step_towards(client, entity.position, self.stop_distance)
            else:
                self._debug_log("follow_entity missing id=%s seen=%s", self.target_entity_id, entity_debug_summary(client))
                self._tick_missing_follow_entity()
            return
        if self.task == "follow" and self.follow_player:
            entity = entity_by_name(client, self.follow_player)
            if entity is not None:
                self._debug_log(
                    "follow resolved player=%s entity_id=%s name=%r pos=%s bot_pos=%s stop=%.2f",
                    self.follow_player,
                    getattr(entity, "entity_id", None),
                    getattr(entity, "name", ""),
                    getattr(entity, "position", None),
                    client.position,
                    self.stop_distance,
                )
                self._path_step_towards(client, entity.position, self.stop_distance)
            else:
                self._debug_log("follow unresolved player=%s seen=%s", self.follow_player, entity_debug_summary(client))
                self._physics_idle_tick(client, "follow_player_missing")
            return
        self._physics_idle_tick(client, "idle")

    def _set_movement(self, task: str, target: tuple[float, float, float], *, stop: float) -> None:
        self.clear()
        self.task = task
        self.target = target
        self.stop_distance = max(0.1, float(stop))
        self.path_state.reset()
        self.physics.last_step_time = time.monotonic()

    def _set_combat(self, mode: str, ignore_text: str) -> None:
        self.clear()
        self.task = mode
        self.combat_mode = mode
        self.ignore_names = {part.lower() for part in parse_args(ignore_text) if part.lower() not in {"aggressive", "ignore"}}

    def _step_towards(
        self,
        client: MinecraftClient,
        target: tuple[float, float, float],
        stop_distance: float,
        *,
        fly: bool = False,
        clear_task_on_arrival: bool = True,
    ) -> bool:
        origin = self.navigator.origin(client)
        if origin is None:
            return False
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= stop_distance:
            if clear_task_on_arrival and self.task in {"goto", "fly"}:
                self.clear()
            return True
        if fly and self.allow_fly:
            return self._fly_step_to(client, target, stop_distance, clear_task_on_arrival=clear_task_on_arrival)
        sent = self._direct_step_to(client, target, fly=fly)
        if self.debug_enabled:
            LOGGER.info("task %s direct moving distance=%.2f target=%s sent=%s", self.task, distance, target, sent)
        return sent

    def _path_step_towards(
        self,
        client: MinecraftClient,
        target: tuple[float, float, float],
        stop_distance: float,
        *,
        clear_on_arrival: bool = False,
    ) -> bool:
        now = time.monotonic()
        if now < self.physics.pause_until:
            self._debug_log("movement paused by server sync remaining=%.3fs", self.physics.pause_until - now)
            self._physics_idle_tick(client, "sync_pause")
            return False
        origin = self.navigator.origin(client)
        if origin is None:
            self._debug_log("path step skipped: bot position unknown")
            return False
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        pathfinder_available = BotAStarPathfinder(client).available()
        if distance > MAX_SAFE_FOLLOW_DISTANCE or abs(dy) > MAX_SAFE_VERTICAL_DELTA:
            self._reset_navigation(f"target unsafe or too far distance={distance:.2f} dy={dy:.2f}")
            return False
        if distance <= stop_distance and self._arrival_is_stable(client, origin, target, stop_distance, clear_on_arrival):
            self._debug_log("path task arrived distance=%.2f stop=%.2f clear=%s", distance, stop_distance, clear_on_arrival)
            self.path_state.reset()
            self.physics.reset_navigation()
            if clear_on_arrival:
                self.clear()
            return True
        if distance <= stop_distance:
            self._debug_log(
                "arrival candidate not stable distance=%.2f stop=%.2f origin=%s target=%s ground=%s",
                distance,
                stop_distance,
                origin,
                target,
                BotAStarPathfinder(client).physics_ground_y(origin[0], origin[1], origin[2]),
            )
        waypoint = self._next_astar_waypoint(client, origin, target, stop_distance)
        if waypoint is None:
            if pathfinder_available:
                if self._target_outside_loaded_chunks(client, target):
                    self._debug_log(
                        "A* no path because target is outside loaded chunks; direct fallback target=%s chunks=%s",
                        target,
                        len(getattr(getattr(client, "world", None), "chunks", {})),
                    )
                    return self._step_towards(client, target, stop_distance)
                self._reset_navigation(
                    "A* no path start=%s target=%s chunks=%s",
                    (math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2])),
                    (math.floor(target[0]), math.floor(target[1]), math.floor(target[2])),
                    len(getattr(getattr(client, "world", None), "chunks", {})),
                )
                self._physics_idle_tick(client, "astar_no_path")
                return False
            self._debug_log("A* unavailable; direct fallback world=%s", getattr(client, "world", None) is not None)
            return self._step_towards(client, target, stop_distance)
        wx, wy, wz = waypoint
        step_dx = wx - origin[0]
        step_dy = wy - origin[1]
        step_dz = wz - origin[2]
        step_distance = max(0.001, math.sqrt(step_dx * step_dx + step_dy * step_dy + step_dz * step_dz))
        if abs(step_dx) > 1.8 or abs(step_dz) > 1.8 or step_dy > 1.2 or step_dy < -4.2:
            self._reset_navigation(
                "waypoint anomaly waypoint=%s delta=(%.2f,%.2f,%.2f)",
                waypoint,
                step_dx,
                step_dy,
                step_dz,
            )
            return False

        progress_key = (math.floor(wx), math.floor(wy), math.floor(wz))
        if self.physics.progress_key != progress_key:
            self.physics.progress_key = progress_key
            self.physics.progress_distance = step_distance
            self.physics.progress_time = now
        elif self.physics.progress_distance is None or step_distance < self.physics.progress_distance - 0.04:
            self.physics.progress_distance = step_distance
            self.physics.progress_time = now
        else:
            current_yaw = getattr(client, "rotation", (0.0, 0.0))[0]
            target_yaw = math.degrees(math.atan2(step_dz, step_dx)) - 90.0
            if abs(wrap_degrees(target_yaw - current_yaw)) > 60.0:
                self.physics.progress_time = now
            elif now - self.physics.progress_time > 1.8:
                self._reset_navigation(
                    "movement stuck progress_key=%s distance=%.2f previous=%.2f",
                    progress_key,
                    step_distance,
                    self.physics.progress_distance or -1.0,
                )
                return False

        pathfinder = BotAStarPathfinder(client)
        self._debug_log(
            "path step target=%s waypoint=%s distance=%.2f step_distance=%.2f path_len=%d physics=%s chunks=%s",
            target,
            waypoint,
            distance,
            step_distance,
            len(self.path_state.path),
            self.physics_enabled and pathfinder.available(),
            len(getattr(getattr(client, "world", None), "chunks", {})),
        )
        if self.physics_enabled and pathfinder.available():
            return self._physics_step_to(client, pathfinder, waypoint, step_distance, len(self.path_state.path), progress_key)
        return self._step_towards(client, waypoint, 0.35, clear_task_on_arrival=False)

    def _target_outside_loaded_chunks(self, client: MinecraftClient, target: tuple[float, float, float]) -> bool:
        return self.navigator.target_outside_loaded_chunks(client, target)

    def _arrival_is_stable(
        self,
        client: MinecraftClient,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        stop_distance: float,
        clear_on_arrival: bool,
    ) -> bool:
        return self.navigator.arrival_is_stable(
            client,
            self.physics,
            target,
            stop_distance,
            clear_on_arrival,
        )

    def _next_astar_waypoint(
        self,
        client: MinecraftClient,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        stop_distance: float,
    ) -> tuple[float, float, float] | None:
        pathfinder = BotAStarPathfinder(client)
        if not pathfinder.available():
            self._debug_log("A* unavailable: world=%s chunks=%s", pathfinder.world is not None, len(getattr(pathfinder.world, "chunks", {})))
            return None
        start = (math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2]))
        goal = (math.floor(target[0]), math.floor(target[1]), math.floor(target[2]))
        now = time.monotonic()
        goal_tolerance = 2 if stop_distance >= 2.0 else 0
        if self.path_state.target != goal or now - self.path_state.planned_at > 1.0 or not self.path_state.path:
            self.path_state.target = goal
            self.path_state.planned_at = now
            self.path_state.path = pathfinder.find_path(start, goal, goal_tolerance=goal_tolerance)
            self._debug_log(
                "A* planned start=%s goal=%s tolerance=%d path_len=%d chunks=%d",
                start,
                goal,
                goal_tolerance,
                len(self.path_state.path),
                len(getattr(pathfinder.world, "chunks", {})),
            )

        path = self.path_state.path
        if not path:
            far_goal = (
                abs(goal[0] - start[0]) > pathfinder.options.horizontal_limit
                or abs(goal[2] - start[2]) > pathfinder.options.horizontal_limit
            )
            if far_goal or self._target_outside_loaded_chunks(client, target):
                self._debug_log(
                    "A* empty path for far/unloaded target; skipping local recovery start=%s goal=%s far=%s",
                    start,
                    goal,
                    far_goal,
                )
                return None
        while path:
            wx, wy, wz = path[0]
            horizontal_sq = (origin[0] - (wx + 0.5)) ** 2 + (origin[2] - (wz + 0.5)) ** 2
            lower_waypoint = float(wy) < origin[1] - 0.45
            current_floor_solid = pathfinder.world is not None and is_solid_floor(
                pathfinder.world,
                math.floor(origin[0]),
                math.floor(origin[1]) - 1,
                math.floor(origin[2]),
            )
            if horizontal_sq < 0.18 and (abs(origin[1] - float(wy)) < 0.45 or (lower_waypoint and current_floor_solid)):
                self._debug_log("A* pop waypoint=%s horizontal_sq=%.3f lower=%s floor_solid=%s", path[0], horizontal_sq, lower_waypoint, current_floor_solid)
                path.pop(0)
                continue
            break

        if path:
            wx, wy, wz = path[0]
            sx, sy, sz = math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2])
            if abs(wx - sx) == 1 and abs(wz - sz) == 1 and self.physics.on_ground:
                center_x, center_z = sx + 0.5, sz + 0.5
                center_offset_sq = (origin[0] - center_x) ** 2 + (origin[2] - center_z) ** 2
                center_dx = center_x - origin[0]
                center_dz = center_z - origin[2]
                target_dx = target[0] - origin[0]
                target_dz = target[2] - origin[2]
                center_moves_toward_waypoint = center_dx * target_dx + center_dz * target_dz > 0.0
                if (
                    center_offset_sq > 0.04
                    and center_moves_toward_waypoint
                    and pathfinder.movement_segment_clear(origin[0], origin[1], origin[2], center_x, origin[1], center_z)
                ):
                    self._debug_log("A* diagonal center step center=(%.2f,%.2f) waypoint=%s", center_x, center_z, path[0])
                    return (center_x, origin[1], center_z)
            return (wx + 0.5, float(wy), wz + 0.5)

        recovery = pathfinder.local_recovery_waypoint(origin, target)
        if recovery is None:
            self._debug_log("A* no path and no local recovery start=%s goal=%s", start, goal)
            return None
        wx, wy, wz = recovery
        self._debug_log("A* local recovery waypoint=%s", recovery)
        return (wx + 0.5, float(wy), wz + 0.5)

    def _terrain_step_position(
        self,
        client: MinecraftClient,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        next_x: float,
        next_z: float,
    ) -> tuple[float, float, float, bool, bool]:
        pathfinder = BotAStarPathfinder(client)
        if not pathfinder.available():
            return next_x, origin[1], next_z, True, False
        px, py, pz = origin
        pending = self.physics.terrain_step_target
        if pending is not None:
            phase = self.physics.terrain_step_phase
            pending_origin = self.physics.terrain_step_origin
            same_origin = pending_origin is None or (
                abs(px - pending_origin[0]) <= 0.08
                and abs(pz - pending_origin[2]) <= 0.08
                and abs(py - pending_origin[1]) <= 1.10
            )
            if not same_origin:
                self.physics.reset_navigation()
                return next_x, py, next_z, True, False
            if phase == "vertical":
                self.physics.terrain_step_phase = "horizontal"
                return px, pending[1], pz, False, True
            if phase == "horizontal":
                self.physics.terrain_step_target = None
                self.physics.terrain_step_origin = None
                self.physics.terrain_step_phase = ""
                return pending[0], pending[1], pending[2], True, True
        sx, sy, sz = math.floor(px), math.floor(py), math.floor(pz)
        tx, ty, tz = math.floor(target[0]), math.floor(target[1]), math.floor(target[2])
        target_stand_y = pathfinder.stand_y(math.floor(target[0]), math.floor(target[1]), math.floor(target[2]))
        target_is_adjacent = max(abs(tx - sx), abs(tz - sz)) <= 1
        can_snap_to_target = (
            target_stand_y is not None
            and target_is_adjacent
            and abs(float(target_stand_y) - py) <= 1.05
            and pathfinder.movement_clear(sx, sy, sz, tx, target_stand_y, tz)
        )
        if can_snap_to_target and abs(float(target_stand_y) - py) > 0.15:
            self.physics.terrain_step_target = (tx + 0.5, float(target_stand_y), tz + 0.5)
            self.physics.terrain_step_origin = origin
            self.physics.terrain_step_phase = "horizontal"
            return px, float(target_stand_y), pz, False, True
        ground_y = pathfinder.physics_ground_y(next_x, py + 0.08, next_z)
        if ground_y is not None and float(ground_y) < py - 0.08 and float(ground_y) >= py - 1.05:
            next_y = max(float(ground_y), py - 0.50)
            return next_x, next_y, next_z, abs(next_y - float(ground_y)) <= 0.08, False
        return next_x, py, next_z, True, False

    def _direct_step_to(self, client: MinecraftClient, target: tuple[float, float, float], *, fly: bool = False) -> bool:
        origin = self.navigator.origin(client)
        if origin is None:
            return False
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= 1e-6:
            return True
        speed = self._movement_step_budget(self.fly_speed if fly else self.walk_speed)
        if speed <= 0.0:
            self._debug_log("direct step budget empty target=%s", target)
            return False
        scale = min(speed, distance) / distance
        next_x = origin[0] + dx * scale
        next_z = origin[2] + dz * scale
        on_ground = not fly
        next_y = origin[1] + dy * scale if fly else origin[1]
        terrain_snap = False
        if not fly:
            if self.physics_enabled:
                if dy > 0.15:
                    next_y = origin[1] + min(0.42, dy)
                    on_ground = False
                elif dy < -0.25:
                    next_y = origin[1] + max(-0.5, dy)
                    on_ground = False
            else:
                next_x, next_y, next_z, on_ground, terrain_snap = self._terrain_step_position(client, origin, target, next_x, next_z)
        yaw, pitch = yaw_pitch_to_position(origin, target)
        next_position = (next_x, next_y, next_z)
        return self._safe_move_and_look(
            client,
            next_position[0],
            next_y,
            next_position[2],
            yaw,
            pitch,
            on_ground=on_ground,
            max_horizontal=1.6 if terrain_snap else MAX_MOVE_HORIZONTAL,
            max_vertical=1.2 if terrain_snap else MAX_MOVE_VERTICAL,
        )

    def _fly_step_to(
        self,
        client: MinecraftClient,
        target: tuple[float, float, float],
        stop_distance: float,
        *,
        clear_task_on_arrival: bool,
    ) -> bool:
        origin = self.navigator.origin(client)
        if origin is None:
            return False
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= max(0.35, stop_distance):
            self.physics.vy = 0.0
            if clear_task_on_arrival and self.task == "fly":
                self.clear()
            return True
        budget = self._movement_step_budget(self.fly_speed)
        if budget <= 0.0:
            self._debug_log("fly step budget empty target=%s", target)
            return False
        step = min(budget, distance)
        yaw = math.degrees(math.atan2(dz, dx)) - 90.0
        pitch = getattr(client, "rotation", (0.0, 0.0))[1]
        return self._safe_move_and_look(
            client,
            origin[0] + dx / distance * step,
            origin[1] + dy / distance * step,
            origin[2] + dz / distance * step,
            yaw,
            pitch,
            on_ground=False,
        )

    def _physics_step_to(
        self,
        client: MinecraftClient,
        pathfinder: BotAStarPathfinder,
        target: tuple[float, float, float],
        distance: float,
        path_len: int,
        waypoint: BlockPos,
    ) -> bool:
        origin = self.navigator.origin(client)
        if origin is None:
            return False
        px, py, pz = origin
        tx, ty, tz = target
        dx = tx - px
        dy = ty - py
        dz = tz - pz
        horizontal = math.sqrt(dx * dx + dz * dz)
        if horizontal < 0.01 and abs(dy) < 0.01:
            return True

        current_yaw, current_pitch = getattr(client, "rotation", (0.0, 0.0))
        target_yaw = math.degrees(math.atan2(dz, dx)) - 90.0 if horizontal >= 0.01 else current_yaw
        yaw_error = abs(wrap_degrees(target_yaw - current_yaw))
        yaw = approach_angle(current_yaw, target_yaw, MAX_TURN_DEGREES_PER_TICK)

        ground_y = pathfinder.physics_ground_y(px, py, pz)
        grounded = ground_y is not None and abs(py - float(ground_y)) <= 0.08
        self.physics.on_ground = grounded
        if grounded and self.physics.vy < 0.0:
            py = float(ground_y)
            self.physics.vy = 0.0

        wants_jump = ty > py + 0.15
        if wants_jump and grounded:
            wx = waypoint[0]
            wz = waypoint[2]
            step_y = math.floor(py)
            can_jump = (
                pathfinder.world is not None
                and is_solid_floor(pathfinder.world, wx, step_y, wz)
                and is_passable(pathfinder.world, wx, step_y + 1, wz)
                and is_passable(pathfinder.world, wx, step_y + 2, wz)
                and is_passable(pathfinder.world, math.floor(px), step_y + 2, math.floor(pz))
            )
            if can_jump and horizontal < 1.35:
                self.physics.vy = 0.42
                self.physics.on_ground = False
                grounded = False

        if not grounded:
            next_y = py + self.physics.vy
            self.physics.vy = (self.physics.vy - 0.08) * 0.98
        else:
            next_y = py

        landing_y = pathfinder.physics_ground_y(px, next_y, pz)
        if landing_y is not None and next_y <= float(landing_y):
            next_y = float(landing_y)
            self.physics.vy = 0.0
            self.physics.on_ground = True
            grounded = True

        step_budget = self._movement_step_budget(self.walk_speed)
        if step_budget <= 0.0:
            self._debug_log("physics step budget empty target=%s", target)
            return False
        step = step_budget if grounded else step_budget * 0.75
        if grounded and yaw_error > 45.0:
            step *= 0.65
        if grounded and yaw_error > 110.0:
            step *= 0.35
        if horizontal <= 0.01:
            next_x, next_z = px, pz
        else:
            next_x = px + dx / horizontal * min(step, horizontal)
            next_z = pz + dz / horizontal * min(step, horizontal)

        if grounded and not wants_jump:
            next_ground_y = pathfinder.physics_ground_y(next_x, next_y, next_z)
            target_is_lower = ty < py - 0.45
            if next_ground_y is None or (not target_is_lower and float(next_ground_y) < py - 0.55):
                self.physics.blocked_ticks += 1
                self._debug_log(
                    "physics blocked unsupported step next=(%.2f,%.2f,%.2f) next_ground=%s py=%.2f target=%s blocked_ticks=%d",
                    next_x,
                    next_y,
                    next_z,
                    next_ground_y,
                    py,
                    target,
                    self.physics.blocked_ticks,
                )
                if self.physics.blocked_ticks >= 3:
                    self._reset_navigation("physics unsupported step blocked_ticks=%d", self.physics.blocked_ticks)
                return False

        if wants_jump and not grounded and next_y < ty + 0.08:
            next_x = px
            next_z = pz

        moved_horizontally = (next_x - px) * (next_x - px) + (next_z - pz) * (next_z - pz)
        if not pathfinder.movement_segment_clear(px, py, pz, next_x, next_y, next_z):
            if not grounded and pathfinder.physics_clear_at(px, next_y, pz):
                next_x = px
                next_z = pz
                moved_horizontally = 0.0
                if abs(next_y - py) > 0.02:
                    self.physics.no_progress_ticks = 0
                else:
                    self.physics.no_progress_ticks += 1
                if self.physics.no_progress_ticks >= 8:
                    self._reset_navigation("jump blocked no_progress=%d", self.physics.no_progress_ticks)
                    return False
            else:
                self.physics.blocked_ticks += 1
                self._debug_log(
                    "physics collision probe blocked next=(%.2f,%.2f,%.2f) blocked_ticks=%d grounded=%s",
                    next_x,
                    next_y,
                    next_z,
                    self.physics.blocked_ticks,
                    grounded,
                )
                if self.physics.blocked_ticks >= 3:
                    self._reset_navigation("physics collision blocked_ticks=%d", self.physics.blocked_ticks)
                return False
        else:
            self.physics.blocked_ticks = 0
            vertical_progress = abs(next_y - py) > 0.02 or (wants_jump and not grounded)
            if horizontal > 0.35 and moved_horizontally < 0.0025 and yaw_error <= 110.0 and not vertical_progress:
                self.physics.no_progress_ticks += 1
                if self.physics.no_progress_ticks >= 10:
                    self._reset_navigation("no movement progress ticks=%d", self.physics.no_progress_ticks)
                    return False
            else:
                self.physics.no_progress_ticks = 0

        sent = self._safe_move_and_look(client, next_x, next_y, next_z, yaw, current_pitch, on_ground=self.physics.on_ground)
        if self.debug_enabled:
            LOGGER.info(
                "physics step task=%s distance=%.2f path=%d wp=%s vy=%.2f ground=%s yaw_err=%.1f sent=%s",
                self.task,
                distance,
                path_len,
                waypoint,
                self.physics.vy,
                self.physics.on_ground,
                yaw_error,
                sent,
            )
        return sent

    def _physics_idle_tick(self, client: MinecraftClient, reason: str) -> None:
        if not self.physics_enabled:
            return
        pathfinder = BotAStarPathfinder(client)
        if not pathfinder.available():
            return
        origin = self.navigator.origin(client)
        if origin is None:
            return
        px, py, pz = origin
        ground_y = pathfinder.physics_ground_y(px, py, pz)
        grounded = ground_y is not None and abs(py - float(ground_y)) <= 0.08
        current_yaw, current_pitch = getattr(client, "rotation", (0.0, 0.0))
        if grounded:
            self.physics.vy = 0.0
            self.physics.on_ground = True
            if abs(py - float(ground_y)) > 0.001:
                self._safe_move_and_look(client, px, float(ground_y), pz, current_yaw, current_pitch, on_ground=True)
            return
        if ground_y is None and self.physics.on_ground and abs(py - round(py)) <= 0.08:
            self.physics.vy = 0.0
            return
        if self.physics.on_ground and self.physics.vy >= 0.0:
            self.physics.vy = -0.08
        next_y = py + self.physics.vy
        self.physics.vy = (self.physics.vy - 0.08) * 0.98
        landing_y = pathfinder.physics_ground_y(px, next_y, pz)
        if landing_y is not None and next_y <= float(landing_y):
            next_y = float(landing_y)
            self.physics.vy = 0.0
            self.physics.on_ground = True
        else:
            self.physics.on_ground = False
        if self.debug_enabled:
            LOGGER.info("physics idle reason=%s y=%.2f next_y=%.2f vy=%.2f", reason, py, next_y, self.physics.vy)
        self._safe_move_and_look(client, px, next_y, pz, current_yaw, current_pitch, on_ground=self.physics.on_ground)

    def _safe_move_and_look(
        self,
        client: MinecraftClient,
        x: float,
        y: float,
        z: float,
        yaw: float,
        pitch: float,
        *,
        on_ground: bool,
        max_horizontal: float = MAX_MOVE_HORIZONTAL,
        max_vertical: float = MAX_MOVE_VERTICAL,
    ) -> bool:
        origin = self.navigator.origin(client)
        if origin is None:
            return False
        dx, dy, dz = x - origin[0], y - origin[1], z - origin[2]
        horizontal = math.sqrt(dx * dx + dz * dz)
        if horizontal > max_horizontal or abs(dy) > max_vertical:
            LOGGER.debug("movement blocked: single step too large dx=%.2f dy=%.2f dz=%.2f", dx, dy, dz)
            return False
        if hasattr(client, "move_and_look"):
            client.move_and_look(x, y, z, yaw, pitch, on_ground=on_ground)
        else:
            client.move_to(x, y, z, on_ground=on_ground)
            client.look(yaw, pitch, on_ground=on_ground)
        self.physics.on_ground = on_ground
        return True

    def _movement_step_budget(self, configured_speed: float) -> float:
        return self.navigator.step_budget(self.physics, configured_speed, tick_seconds=MOVEMENT_TICK_SECONDS)

    def _reset_navigation(self, reason: str, *args: Any) -> None:
        message = reason % args if args else reason
        self._debug_log("reset movement navigation task=%s reason=%s", self.task, message)
        self.path_state.reset()
        self.physics.reset_navigation()

    def _tick_missing_follow_entity(self) -> None:
        now = time.monotonic()
        if self.physics.follow_entity_missing_since <= 0.0:
            self.physics.follow_entity_missing_since = now
            self._debug_log("follow_entity missing timer started id=%s", self.target_entity_id)
            return
        if now - self.physics.follow_entity_missing_since > FOLLOW_ENTITY_MISSING_SECONDS:
            self._debug_log("follow_entity missing timeout id=%s missing_for=%.2f", self.target_entity_id, now - self.physics.follow_entity_missing_since)
            self.clear()

    def _debug_tick_summary(self, client: MinecraftClient) -> None:
        if not self._debug_enabled():
            return
        now = time.monotonic()
        if now - self.physics.last_debug_log < 1.0:
            return
        self.physics.last_debug_log = now
        LOGGER.info(
            "movement debug task=%s bot_pos=%s target=%s follow_player=%s follow_entity=%s stop=%.2f path_len=%d path_target=%s physics=%s ground=%s vy=%.2f chunks=%s entities=%s",
            self.task,
            client.position,
            self.target,
            self.follow_player,
            self.target_entity_id,
            self.stop_distance,
            len(self.path_state.path),
            self.path_state.target,
            self.physics_enabled,
            self.physics.on_ground,
            self.physics.vy,
            len(getattr(getattr(client, "world", None), "chunks", {})),
            entity_debug_summary(client),
        )

    def _debug_log(self, message: str, *args: Any) -> None:
        if self._debug_enabled():
            LOGGER.info("movement debug " + message, *args)

    def _debug_enabled(self) -> bool:
        return self.debug_enabled or self.show_logs_enabled

    def _tick_antiafk(self, client: MinecraftClient) -> None:
        now = time.monotonic()
        if now - self.last_antiafk < 10.0:
            return
        self.last_antiafk = now
        try:
            client.swing()
        except Exception:
            LOGGER.debug("antiafk swing failed", exc_info=True)

    def _tick_collect(self, client: MinecraftClient) -> None:
        origin = client.position
        if origin is None:
            return
        entity = nearest_collectible_entity(client, origin, self.collect_radius)
        if entity is None:
            return
        self._path_step_towards(client, entity.position, 1.0)

    def _tick_combat(self, client: MinecraftClient) -> None:
        origin = client.position
        if origin is None:
            return
        if self._tick_java_combat(client, origin):
            return
        if self.combat_mode == "cpvp":
            crystal = nearest_crystal_entity(client, origin, 6.0)
            if crystal is not None:
                self._attack_entity(client, crystal.entity_id)
                return
            target = nearest_player_entity(client, origin, ignore_names=self.ignore_names, max_distance=32.0)
        else:
            target = nearest_non_player_entity(client, origin, max_distance=32.0)
        if target is None:
            return
        if target.distance_to(origin) > 3.2:
            self._path_step_towards(client, target.position, 3.0)
            return
        yaw, pitch = yaw_pitch_to_position(origin, target.position)
        client.look(yaw, pitch)
        self._attack_entity(client, target.entity_id)

    def _attack_entity(self, client: MinecraftClient, entity_id: int) -> None:
        now = time.monotonic()
        if now - self.last_attack < 0.6:
            return
        self.last_attack = now
        client.attack(entity_id)

    def _tick_java_combat(self, client: MinecraftClient, origin: tuple[float, float, float]) -> bool:
        action = get_compute_bridge().next_combat_action(client, mode=self.combat_mode or "pve", aggressive=self.combat_mode == "cpvp")
        if action is None or action.kind == "none":
            return False
        self._debug_log("java combat action kind=%s entity=%s target=%s reason=%s", action.kind, action.entity_id, action.target, action.reason)
        if action.kind == "attack_entity" and action.entity_id >= 0:
            target = entity_by_id(client, action.entity_id)
            if self.combat_mode == "pve" and not is_pve_attackable_entity(target):
                self._debug_log("ignored java pve invalid attack target entity=%s", action.entity_id)
                return False
            self._attack_entity(client, action.entity_id)
            return True
        if action.kind == "move_to" and action.target is not None:
            self._path_step_towards(client, action.target, 3.0)
            return True
        return False


@dataclass(slots=True)
class ChildBotRunner:
    name: str
    owner: str
    config: BotConfig
    status_queue: queue.Queue[BotReply] = field(default_factory=queue.Queue)
    root_stop_event: threading.Event = field(default_factory=threading.Event)
    actions: queue.Queue[ChatCommand] = field(default_factory=queue.Queue)
    stop_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    ready: bool = False
    last_error: str = ""
    programs: dict[str, AutomationProgram] = field(default_factory=dict)
    active_program: AutomationRun | None = None
    current_client: MinecraftClient | None = None

    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            raise RuntimeError(f"child bot already running: {self.name}")
        LOGGER.debug(
            "create_bot debug child start requested name=%s owner=%s existing_thread=%s stop_set=%s root_stop_set=%s",
            self.name,
            self.owner,
            self.thread is not None,
            self.stop_event.is_set(),
            self.root_stop_event.is_set(),
        )
        self.thread = threading.Thread(target=self.run, name=f"botc-child-{self.name}", daemon=True)
        self.thread.start()
        LOGGER.debug(
            "create_bot debug child thread started name=%s owner=%s thread=%s alive=%s",
            self.name,
            self.owner,
            self.thread.name,
            self.thread.is_alive(),
        )

    def enqueue(self, command: ChatCommand) -> None:
        self.actions.put(command)
        LOGGER.info(
            "queued child bot action bot=%s owner=%s op=%s args=%s queue_size=%d ready=%s last_error=%s",
            self.name,
            self.owner,
            command.kind,
            command.message,
            self.actions.qsize(),
            self.ready,
            self.last_error or "none",
        )

    def run(self) -> None:
        while not self.root_stop_event.is_set() and not self.stop_event.is_set():
            try:
                self._run_session()
            except Exception as exc:
                self.ready = False
                self.last_error = f"{type(exc).__name__}: {exc}"
                LOGGER.exception("child bot session crashed name=%s owner=%s", self.name, self.owner)
                self._emit_owner_status(f"{self.name}: session crashed: {self.last_error}")
            if self.root_stop_event.is_set() or self.stop_event.is_set():
                return
            LOGGER.info("child bot %s reconnecting in %.1fs", self.name, self.config.reconnect_delay)
            self.stop_event.wait(self.config.reconnect_delay)

    def _run_session(self) -> None:
        auth_state = AuthState()
        client = MinecraftClient(
            self.config.host,
            self.config.port,
            timeout=self.config.timeout,
            use_srv=self.config.use_srv,
            debug=self.config.debug,
        )
        self.current_client = client
        self._register_handlers(client, auth_state)
        try:
            LOGGER.info(
                "child bot %s connecting to %s:%s for owner %s",
                self.name,
                self.config.host,
                self.config.port,
                self.owner,
            )
            client.connect(self.config.username)
            LOGGER.info("child bot %s connected", self.name)
            if self.config.entry_flow == "direct":
                LOGGER.info("child bot %s using direct entry flow; skipping login/menu", self.name)
            else:
                self._pump_for(client, self.config.login_delay)
                self._perform_auth_flow(client, auth_state)
                self._open_server_menu(client)
                self._wait_for_menu_and_click(client)
            set_client_poll_timeout(client, self.config.poll_timeout)
            self.ready = True
            self.last_error = ""
            task_controller = BotTaskController()
            client.on("position", lambda packet: task_controller.note_server_position(client, (packet.x, packet.y, packet.z)))
            self._emit_owner_status(f"{self.name}: ready.")
            LOGGER.info("child bot %s entry flow complete", self.name)
            while not self.root_stop_event.is_set() and not self.stop_event.is_set():
                self._run_pending_actions(client, task_controller)
                self._tick_automation(client)
                tick_task_controller(task_controller, client, f"child bot {self.name}")
                try:
                    client.poll()
                except TimeoutError:
                    pass
                self._run_pending_actions(client, task_controller)
                self._tick_automation(client)
                tick_task_controller(task_controller, client, f"child bot {self.name}")
        finally:
            self.ready = False
            self.current_client = None
            disconnect_client(client, f"child bot {self.name}")

    def _register_handlers(self, client: MinecraftClient, auth_state: AuthState) -> None:
        def on_chat_packet(packet: Any) -> None:
            texts = extract_chat_texts(packet)
            update_auth_state(auth_state, texts)

        for event_name in ("system_chat", "player_chat", "profileless_chat"):
            client.on(event_name, on_chat_packet)
        client.on("server_switch", lambda _event: LOGGER.info("child bot %s server switch detected", self.name))
        client.on("transfer", lambda event: LOGGER.info("child bot %s transfer to %s:%s", self.name, event.host, event.port))
        client.on("window_opened", lambda event: LOGGER.info("child bot %s window opened id=%s", self.name, event.window_id))

    def _perform_auth_flow(self, client: MinecraftClient, auth_state: AuthState) -> None:
        if auth_state.needs_register:
            LOGGER.info("register prompt detected for child bot %s; registering before login", self.name)
            self._send_register(client)
            auth_state.register_attempted = True
            self._pump_for(client, self.config.post_login_delay)
            self._send_login(client)
            self._pump_for(client, self.config.post_login_delay)
            return

        self._send_login(client)
        self._pump_for(client, self.config.post_login_delay)
        if auth_state.needs_register and not auth_state.register_attempted:
            LOGGER.info("register prompt detected after login attempt for child bot %s", self.name)
            self._send_register(client)
            auth_state.register_attempted = True
            self._pump_for(client, self.config.post_login_delay)
            self._send_login(client)
            self._pump_for(client, self.config.post_login_delay)

    def _send_login(self, client: MinecraftClient) -> None:
        if self.config.login_as_chat:
            client.chat(f"/login {self.config.password}")
            LOGGER.info("child bot %s sent login as chat", self.name)
        else:
            client.command(f"login {self.config.password}")
            LOGGER.info("child bot %s sent login command", self.name)

    def _send_register(self, client: MinecraftClient) -> None:
        command = f"reg {self.config.password} {self.config.password}"
        if self.config.login_as_chat:
            client.chat(f"/{command}")
            LOGGER.info("child bot %s sent register as chat", self.name)
        else:
            client.command(command)
            LOGGER.info("child bot %s sent register command", self.name)

    def _open_server_menu(self, client: MinecraftClient) -> None:
        client.select_hotbar_slot(self.config.hotbar_slot)
        LOGGER.info("child bot %s selected hotbar slot %s", self.name, self.config.hotbar_slot)
        self._pump_for(client, 0.2)
        client.use_item()
        LOGGER.info("child bot %s used selected hotbar item", self.name)

    def _wait_for_menu_and_click(self, client: MinecraftClient) -> None:
        deadline = time.monotonic() + self.config.menu_timeout
        while time.monotonic() < deadline and not self.root_stop_event.is_set() and not self.stop_event.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass
            if not has_clickable_menu_window(client):
                continue
            slot = choose_menu_slot(client.get_open_window_slots(), self.config.menu_slot)
            client.click_menu_slot(slot)
            LOGGER.info("child bot %s clicked menu slot %s in window %s", self.name, slot, client.current_window_id)
            self._pump_for(client, 1.0)
            return
        LOGGER.warning("child bot %s menu did not open within %.1fs; continuing anyway", self.name, self.config.menu_timeout)

    def _pump_for(self, client: MinecraftClient, seconds: float) -> None:
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline and not self.root_stop_event.is_set() and not self.stop_event.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass

    def _run_pending_actions(self, client: MinecraftClient, task_controller: BotTaskController) -> None:
        while True:
            try:
                command = self.actions.get_nowait()
            except queue.Empty:
                return
            if command.kind == "auto":
                self._handle_auto_command(command)
                continue
            self._execute_action(client, command, task_controller)

    def _handle_auto_command(self, command: ChatCommand) -> None:
        try:
            args = parse_args(command.message)
            if not args:
                raise ValueError("usage: auto <save|run|stop|list|show|delete> ...")
            subcommand = args[0].lower()
            if subcommand == "save":
                if len(args) < 3:
                    raise ValueError("usage: auto save <name> <step>; <step>; ...")
                name = validate_automation_name(args[1])
                source = command.message.split(maxsplit=2)[2]
                program = parse_automation_program(name, source)
                self.programs[name.lower()] = program
                message = f"{self.name}: saved auto {name} with {len(program.steps)} step(s)."
            elif subcommand == "run":
                if len(args) not in {2, 3}:
                    raise ValueError("usage: auto run <name> [times]")
                name = validate_automation_name(args[1])
                program = self.programs.get(name.lower())
                if program is None:
                    raise ValueError(f"unknown auto program: {name}")
                repeat = int(args[2]) if len(args) == 3 else 1
                if not 1 <= repeat <= MAX_AUTOMATION_REPEAT:
                    raise ValueError(f"repeat must be 1-{MAX_AUTOMATION_REPEAT}")
                self.active_program = AutomationRun(program=program, repeat_remaining=repeat)
                message = f"{self.name}: running auto {program.name} x{repeat}."
            elif subcommand == "stop":
                self.active_program = None
                message = f"{self.name}: stopped active auto."
            elif subcommand == "list":
                names = ", ".join(sorted(program.name for program in self.programs.values())) or "(none)"
                message = f"{self.name}: autos: {names}"
            elif subcommand == "show":
                if len(args) != 2:
                    raise ValueError("usage: auto show <name>")
                name = validate_automation_name(args[1])
                program = self.programs.get(name.lower())
                if program is None:
                    raise ValueError(f"unknown auto program: {name}")
                message = f"{self.name}: auto {program.name}: {program.source}"
            elif subcommand in {"delete", "del", "remove"}:
                if len(args) != 2:
                    raise ValueError("usage: auto delete <name>")
                name = validate_automation_name(args[1])
                if self.programs.pop(name.lower(), None) is None:
                    raise ValueError(f"unknown auto program: {name}")
                if self.active_program is not None and self.active_program.program.name.lower() == name.lower():
                    self.active_program = None
                message = f"{self.name}: deleted auto {name}."
            else:
                raise ValueError(f"unknown auto subcommand: {subcommand}")
        except Exception as exc:
            LOGGER.warning("auto command failed bot=%s args=%s error=%s", self.name, command.message, exc)
            message = f"{self.name}: auto failed: {exc}"
        self.status_queue.put(BotReply(command, minecraft_safe_reply(message)))

    def _tick_automation(self, client: MinecraftClient) -> None:
        run = self.active_program
        if run is None:
            return
        now = time.monotonic()
        if run.wait_until > now:
            return
        if run.step_index >= len(run.program.steps):
            run.repeat_remaining -= 1
            if run.repeat_remaining <= 0:
                self.active_program = None
                self._emit_owner_status(f"{self.name}: auto {run.program.name} finished.")
                return
            run.step_index = 0

        step = run.program.steps[run.step_index]
        run.step_index += 1
        if step.kind == "wait":
            seconds = float(step.message)
            run.wait_until = now + seconds
            LOGGER.debug("child bot %s auto %s waiting %.3fs", self.name, run.program.name, seconds)
            return

        command = ChatCommand(step.kind, step.message, self.owner, step.message, prefix="auto")
        try:
            message = execute_bot_action(client, command)
            LOGGER.debug("child bot %s auto %s step %s result=%s", self.name, run.program.name, step.kind, debug_text(message))
        except Exception as exc:
            LOGGER.exception("child bot %s auto %s failed at step %s", self.name, run.program.name, step.kind)
            self.active_program = None
            self._emit_owner_status(f"{self.name}: auto {run.program.name} failed at {step.kind}: {exc}")

    def _execute_action(self, client: MinecraftClient, command: ChatCommand, task_controller: BotTaskController) -> None:
        started = time.monotonic()
        try:
            LOGGER.info(
                "executing child bot action bot=%s owner=%s op=%s args=%s",
                self.name,
                self.owner,
                command.kind,
                command.message,
            )
            if command.kind == "help":
                message = child_bot_help_text()
            else:
                message = execute_bot_action(client, command, task_controller)
            if command.kind in TASK_COMMANDS:
                LOGGER.info(
                    "started child bot task bot=%s op=%s elapsed=%.3fs result=%s",
                    self.name,
                    command.kind,
                    time.monotonic() - started,
                    debug_text(message),
                )
            else:
                LOGGER.info(
                    "completed child bot action bot=%s op=%s elapsed=%.3fs result=%s",
                    self.name,
                    command.kind,
                    time.monotonic() - started,
                    debug_text(message),
                )
        except Exception as exc:
            LOGGER.exception("child bot %s action failed: %s%s %s", self.name, command.prefix, command.kind, command.message)
            message = f"{self.name}: {command.prefix}{command.kind} failed: {exc}"

        self.status_queue.put(BotReply(command, minecraft_safe_reply(f"{self.name}: {message}")))

    def _emit_owner_status(self, text: str) -> None:
        command = ChatCommand("ctrl_bot", "", self.owner, text, prefix="!")
        self.status_queue.put(BotReply(command, minecraft_safe_reply(text)))


class SquadController:
    def __init__(self, owner: BotC) -> None:
        self.owner = owner
        self.squads: dict[str, SquadState] = {}

    def handle_command(self, command: ChatCommand, root_client: MinecraftClient) -> str:
        args = parse_args(command.message)
        if not args:
            raise ValueError("usage: !squad <create|add|remove|disband|status|role|target|stop|pve> ...")
        subcommand = args[0].lower()
        if subcommand == "create":
            return self._create(args[1:])
        if subcommand == "add":
            return self._add(args[1:])
        if subcommand == "remove":
            return self._remove(args[1:])
        if subcommand == "disband":
            return self._disband(args[1:])
        if subcommand == "status":
            return self._status(args[1:])
        if subcommand == "role":
            return self._role(args[1:])
        if subcommand == "target":
            return self._target(args[1:])
        if subcommand == "stop":
            return self._stop(args[1:])
        if subcommand == "pve":
            return self._pve(args[1:], root_client)
        raise ValueError(f"unknown squad command: {subcommand}")

    def tick(self, root_client: MinecraftClient) -> None:
        for squad in self.squads.values():
            if squad.mode == "pve":
                self._tick_pve(squad, root_client)

    def _create(self, args: list[str]) -> str:
        if len(args) < 2:
            raise ValueError("usage: !squad create <name> <bot1> <bot2> ...")
        name = validate_automation_name(args[0]).lower()
        if name in self.squads:
            raise ValueError(f"squad already exists: {name}")
        squad = SquadState(name=name)
        for bot_name in args[1:]:
            self._require_bot(bot_name)
            key = bot_name.lower()
            role = "leader" if squad.leader is None else "fighter"
            squad.members[key] = SquadMemberState(name=bot_name, role=role)
            if squad.leader is None:
                squad.leader = key
        self.squads[name] = squad
        return f"Created squad {name}: {', '.join(squad.member_names())}."

    def _add(self, args: list[str]) -> str:
        if len(args) < 2:
            raise ValueError("usage: !squad add <name> <bot>")
        squad = self._squad(args[0])
        bot_name = args[1]
        self._require_bot(bot_name)
        key = bot_name.lower()
        if key in squad.members:
            return f"{bot_name} is already in squad {squad.name}."
        squad.members[key] = SquadMemberState(name=bot_name, role="fighter")
        if squad.leader is None:
            squad.leader = key
            squad.members[key].role = "leader"
        return f"Added {bot_name} to squad {squad.name}."

    def _remove(self, args: list[str]) -> str:
        if len(args) < 2:
            raise ValueError("usage: !squad remove <name> <bot>")
        squad = self._squad(args[0])
        key = args[1].lower()
        if squad.members.pop(key, None) is None:
            raise ValueError(f"{args[1]} is not in squad {squad.name}")
        if squad.leader == key:
            squad.leader = next(iter(squad.members), None)
            if squad.leader is not None:
                squad.members[squad.leader].role = "leader"
        return f"Removed {args[1]} from squad {squad.name}."

    def _disband(self, args: list[str]) -> str:
        if len(args) != 1:
            raise ValueError("usage: !squad disband <name>")
        name = args[0].lower()
        if self.squads.pop(name, None) is None:
            raise ValueError(f"unknown squad: {args[0]}")
        return f"Disbanded squad {name}."

    def _status(self, args: list[str]) -> str:
        if len(args) != 1:
            raise ValueError("usage: !squad status <name>")
        squad = self._squad(args[0])
        parts = []
        for key in squad.member_names():
            member = squad.members[key]
            managed = self.owner._managed_bots.get(key)
            ready = "ready" if managed is not None and managed.ready else "not-ready"
            target = "-" if member.current_target is None else str(member.current_target)
            parts.append(f"{member.name}:{member.role}:{ready}:target={target}")
        return (
            f"Squad {squad.name} mode={squad.mode} leader={squad.leader or '-'} "
            f"guard={squad.guard_target or '-'} target={squad.forced_target or '-'} members=" + "; ".join(parts)
        )

    def _role(self, args: list[str]) -> str:
        if len(args) != 3:
            raise ValueError("usage: !squad role <name> <bot> <leader|fighter|guard|support>")
        squad = self._squad(args[0])
        key = args[1].lower()
        role = args[2].lower()
        if role not in SQUAD_ROLES:
            raise ValueError(f"role must be one of: {', '.join(sorted(SQUAD_ROLES))}")
        member = self._member(squad, key)
        if role == "leader":
            if squad.leader in squad.members:
                squad.members[squad.leader].role = "fighter"
            squad.leader = key
        member.role = role
        return f"Set {member.name} role={role} in squad {squad.name}."

    def _target(self, args: list[str]) -> str:
        if len(args) != 2:
            raise ValueError("usage: !squad target <name> <entityId|nearest|playerName>")
        squad = self._squad(args[0])
        target = args[1]
        squad.forced_target = int(target) if target.isdigit() else target
        return f"Squad {squad.name} target set to {squad.forced_target}."

    def _stop(self, args: list[str]) -> str:
        if len(args) != 1:
            raise ValueError("usage: !squad stop <name>")
        squad = self._squad(args[0])
        squad.mode = "idle"
        squad.forced_target = None
        for member in squad.members.values():
            member.current_target = None
        for key in squad.member_names():
            managed = self.owner._managed_bots.get(key)
            if managed is not None:
                managed.enqueue(ChatCommand("stop", "", "squad", "!squad stop", prefix="squad"))
        return f"Stopped squad {squad.name}."

    def _pve(self, args: list[str], root_client: MinecraftClient) -> str:
        if not args:
            raise ValueError("usage: !squad pve <name> [guard:<player>|follow:<player>|radius:<n>|target:<id|nearest>]")
        squad = self._squad(args[0])
        for option in args[1:]:
            key, sep, value = option.partition(":")
            key = key.lower()
            if not sep:
                continue
            if key in {"guard", "follow"}:
                squad.guard_target = value
            elif key == "radius":
                squad.radius = max(4.0, float(value))
            elif key == "target":
                squad.forced_target = int(value) if value.isdigit() else value
        squad.mode = "pve"
        self._tick_pve(squad, root_client)
        return f"Squad {squad.name} PVE enabled with {len(squad.members)} member(s)."

    def _tick_pve(self, squad: SquadState, root_client: MinecraftClient) -> None:
        now = time.monotonic()
        squad.rejected_targets = {
            entity_id: until
            for entity_id, until in squad.rejected_targets.items()
            if until > now
        }
        targets = self._pve_targets(squad, root_client)
        ready_members = [
            (key, squad.members[key], self.owner._managed_bots.get(key))
            for key in squad.member_names()
            if key in squad.members
        ]
        ready_members = [
            (key, member, managed)
            for key, member, managed in ready_members
            if managed is not None and managed.ready
        ]
        if not targets or not ready_members:
            return
        assigned_count: dict[int, int] = {}
        target_index = 0
        for _key, member, managed in ready_members:
            if member.role not in SQUAD_ROLES:
                member.role = "fighter"
            target = self._next_target(targets, assigned_count, squad.max_attackers_per_target, target_index)
            if target is None:
                return
            target_index += 1
            assigned_count[int(target.entity_id)] = assigned_count.get(int(target.entity_id), 0) + 1
            self._assign_member(member, managed, target, now)

    def _pve_targets(self, squad: SquadState, root_client: MinecraftClient) -> list[Any]:
        origin = self._squad_origin(squad, root_client)
        if origin is None:
            return []
        forced = self._forced_target_entity(squad, root_client)
        if forced is not None:
            return [forced] if is_pve_attackable_entity(forced) else []
        targets = [
            entity
            for entity in tracked_entities(root_client)
            if is_pve_attackable_entity(entity)
            and int(getattr(entity, "entity_id", -1)) not in squad.rejected_targets
            and entity.distance_to(origin) <= squad.radius
        ]
        return sorted(targets, key=lambda entity: entity.distance_to(origin))

    def _squad_origin(self, squad: SquadState, root_client: MinecraftClient) -> tuple[float, float, float] | None:
        if squad.guard_target:
            guarded = entity_by_name(root_client, squad.guard_target)
            if guarded is not None:
                return guarded.position
        return root_client.position

    def _forced_target_entity(self, squad: SquadState, root_client: MinecraftClient) -> Any | None:
        target = squad.forced_target
        if target is None or target == "nearest":
            return None
        if isinstance(target, int):
            return entity_by_id(root_client, target)
        return entity_by_name(root_client, str(target))

    @staticmethod
    def _next_target(targets: list[Any], assigned_count: dict[int, int], max_attackers: int, start: int) -> Any | None:
        for offset in range(len(targets)):
            target = targets[(start + offset) % len(targets)]
            entity_id = int(target.entity_id)
            if assigned_count.get(entity_id, 0) < max_attackers:
                return target
        return None

    def _assign_member(self, member: SquadMemberState, managed: ChildBotRunner, target: Any, now: float) -> None:
        target_id = int(target.entity_id)
        client = managed.current_client
        member.current_target = target_id
        if now - member.last_command_at < 0.8 and member.last_action:
            return
        member.last_command_at = now
        if client is not None and client.position is not None and target.distance_to(client.position) <= 3.2:
            command = ChatCommand("attack_entity", str(target_id), "squad", f"!attack_entity {target_id}", prefix="squad")
            member.last_action = "attack"
        else:
            command = ChatCommand("follow_entity", f"{target_id} 2.7", "squad", f"!follow_entity {target_id} 2.7", prefix="squad")
            member.last_action = "follow"
        managed.enqueue(command)

    def _squad(self, name: str) -> SquadState:
        squad = self.squads.get(name.lower())
        if squad is None:
            raise ValueError(f"unknown squad: {name}")
        return squad

    def _member(self, squad: SquadState, bot_name: str) -> SquadMemberState:
        member = squad.members.get(bot_name.lower())
        if member is None:
            raise ValueError(f"{bot_name} is not in squad {squad.name}")
        return member

    def _require_bot(self, bot_name: str) -> ChildBotRunner:
        return self.owner._managed_bot(bot_name)


@dataclass(slots=True)
class AuthState:
    needs_register: bool = False
    saw_login_prompt: bool = False
    register_attempted: bool = False
    texts: list[str] = field(default_factory=list)


class BotC:
    def __init__(
        self,
        config: BotConfig | None = None,
        *,
        deepseek: DeepSeekClient | None = None,
    ) -> None:
        self.config = config or BotConfig()
        self.deepseek = deepseek or DeepSeekClient()
        self._incoming: queue.Queue[ChatCommand] = queue.Queue()
        self._actions: queue.Queue[ChatCommand] = queue.Queue()
        self._outgoing: queue.Queue[BotReply] = queue.Queue()
        self._stop = threading.Event()
        self._operators: set[str] = {operator.lower() for operator in self.config.operators}
        self._operators_lock = threading.Lock()
        self._managed_bots: dict[str, ChildBotRunner] = {}
        self._owner_active_bot: dict[str, str] = {}
        self._managed_lock = threading.Lock()
        self._squads = SquadController(self)
        self._fabric_commands: queue.Queue[ChatCommand] = queue.Queue()
        self._fabric_lock = threading.Lock()
        self._fabric_socket: socket.socket | None = None
        self._fabric_reader: threading.Thread | None = None
        self._recent_outbound: list[tuple[float, str]] = []
        self._recent_outbound_lock = threading.Lock()
        self._pending_server_commands: list[PendingServerCommand] = []
        self._pending_server_commands_lock = threading.Lock()
        self._context_lock = threading.Lock()
        self._online_players_context = ""
        self._shutdown_lock = threading.Lock()
        self._shutdown_started = False
        self._worker = threading.Thread(target=self._reply_worker, name="botc-deepseek", daemon=True)
        self._console_worker = threading.Thread(target=self._console_loop, name="botc-console", daemon=True)

    def run(self) -> None:
        self._worker.start()
        self._console_worker.start()
        try:
            while not self._stop.is_set():
                try:
                    self._run_session()
                except KeyboardInterrupt:
                    LOGGER.info("keyboard interrupt received; shutting down")
                    self._stop.set()
                    break
                except Exception:
                    LOGGER.exception("session crashed")
                if self.config.once:
                    return
                LOGGER.info("reconnecting in %.1fs", self.config.reconnect_delay)
                self._stop.wait(self.config.reconnect_delay)
        finally:
            self.shutdown()

    def _run_session(self) -> None:
        LOGGER.debug(
            "starting session host=%s port=%s username=%s menu_slot=%s hotbar_slot=%s timeout=%.1f",
            self.config.host,
            self.config.port,
            self.config.username,
            self.config.menu_slot,
            self.config.hotbar_slot,
            self.config.timeout,
        )
        client = MinecraftClient(
            self.config.host,
            self.config.port,
            timeout=self.config.timeout,
            use_srv=self.config.use_srv,
            debug=self.config.debug,
        )
        self._register_handlers(client)
        try:
            LOGGER.info("connecting to %s:%s as %s", self.config.host, self.config.port, self.config.username)
            client.connect(self.config.username)
            LOGGER.info("connected")
            if self.config.entry_flow == "direct":
                LOGGER.info("using direct entry flow; skipping /login, hotbar item, and menu click")
            else:
                self._pump_for(client, self.config.login_delay)
                self._perform_root_login(client)
                self._open_server_menu(client)
                self._wait_for_menu_and_click(client)
            set_client_poll_timeout(client, self.config.poll_timeout)
            task_controller = BotTaskController()
            client.on("position", lambda packet: task_controller.note_server_position(client, (packet.x, packet.y, packet.z)))
            self._log_usage()
            LOGGER.info("entry flow complete; listening for !chat and !tell")
            while not self._stop.is_set():
                self._update_runtime_context(client)
                self._drain_fabric_commands(client)
                self._run_pending_actions(client, task_controller)
                self._flush_replies(client)
                tick_task_controller(task_controller, client, "root bot")
                self._squads.tick(client)
                try:
                    client.poll()
                except TimeoutError:
                    pass
                self._update_runtime_context(client)
                self._drain_fabric_commands(client)
                self._run_pending_actions(client, task_controller)
                self._flush_replies(client)
                tick_task_controller(task_controller, client, "root bot")
                self._squads.tick(client)
        finally:
            disconnect_client(client, "root bot")

    def _maybe_report_connect_fabric_parse_issue(self, text: str) -> None:
        clean = normalize_chat_text(text)
        match = COMMAND_RE.search(clean)
        if match is None or match.group("kind").lower() != "connect_fabric":
            return
        sender = extract_sender(clean[: match.start()], strict=False, allow_fallback=True)
        raw_message = (match.group("message") or "").strip()
        if not raw_message:
            message = "Saw !connect_fabric, but it is missing <host:port>. Example: !connect_fabric 127.0.0.1:8765"
        else:
            message = "Saw !connect_fabric, but could not parse a strict sender. Use chat like <YourName> !connect_fabric 127.0.0.1:8765 or run it in the BotC terminal."
        command = ChatCommand("connect_fabric", match.group("message") or "", sender, clean)
        self._outgoing.put(BotReply(command, minecraft_safe_reply(message)))
        LOGGER.warning("fabric bridge debug parse issue text=%s sender=%s", debug_text(clean), sender)

    def _register_handlers(
        self,
        client: MinecraftClient,
        auth_state: AuthState | None = None,
    ) -> None:
        def on_chat_packet(packet: Any) -> None:
            commands = []
            seen: set[tuple[str, str | None, str]] = set()
            texts = extract_chat_texts(packet)
            LOGGER.debug("chat packet %s yielded %d text candidate(s)", type(packet).__name__, len(texts))
            if auth_state is not None:
                update_auth_state(auth_state, texts)
            self._handle_server_command_feedback(texts)
            for text in command_candidate_texts(texts):
                LOGGER.debug("chat candidate: %s", debug_text(text))
                if "connect_fabric" in normalize_chat_text(text):
                    LOGGER.info("fabric bridge debug saw connect_fabric candidate: %s", debug_text(text))
                if self._is_recent_outbound_echo(text):
                    LOGGER.debug("ignored outbound echo: %s", debug_text(text))
                    continue
                command = parse_chat_command(
                    text,
                    allow_op_without_sender=self._is_direct_control_mode(),
                ) or parse_owner_command(text)
                if command is not None and command.kind == "connect_fabric":
                    LOGGER.info("fabric bridge debug parsed command sender=%s message=%s original=%s", command.sender, debug_text(command.message), debug_text(command.original_text))
                if command is None:
                    self._maybe_report_connect_fabric_parse_issue(text)
                    if "!" in text or "&" in text:
                        LOGGER.debug("ignored non-command text containing bang: %s", debug_text(text))
                    continue
                if command.sender == self.config.username:
                    LOGGER.debug("ignored self command !%s from %s", command.kind, command.sender)
                    continue
                key = (command.kind, command.sender, command.message)
                if key in seen:
                    LOGGER.debug("ignored duplicate command !%s sender=%s message=%s", command.kind, command.sender, debug_text(command.message))
                    continue
                seen.add(key)
                commands.append(command)
            for command in commands:
                if is_truncated_duplicate_command(command, commands):
                    LOGGER.debug(
                        "ignored truncated command candidate !%s sender=%s message=%s",
                        command.kind,
                        command.sender,
                        debug_text(command.message),
                    )
                    continue
                LOGGER.info(
                    "received %s%s from %s: %s",
                    command.prefix,
                    command.kind,
                    command.sender or "unknown",
                    command.message,
                )
                if command.prefix == "&":
                    self._route_owner_command(command)
                elif command.kind in BOT_ACTION_COMMANDS or command.kind in TASK_COMMANDS or command.kind in FUNCTION_COMMANDS or command.kind in UNSUPPORTED_MC_COMMANDS or command.kind in ROOT_CONTROL_COMMANDS:
                    if command.kind == "create_bot":
                        LOGGER.debug(
                            "create_bot debug dispatch from chat sender=%s message=%s original=%s",
                            command.sender,
                            debug_text(command.message),
                            debug_text(command.original_text),
                        )
                    if command.kind == "connect_fabric":
                        LOGGER.info(
                            "fabric bridge debug dispatch from chat sender=%s message=%s original=%s",
                            command.sender,
                            debug_text(command.message),
                            debug_text(command.original_text),
                        )
                    self._handle_bot_action_command(client, command)
                else:
                    self._update_runtime_context(client)
                    self._incoming.put(command)
                    LOGGER.debug("queued AI/history command !%s incoming_size=%d", command.kind, self._incoming.qsize())

        for event_name in ("system_chat", "player_chat", "profileless_chat"):
            client.on(event_name, on_chat_packet)
        client.on("server_switch", lambda _event: LOGGER.info("server switch detected"))
        client.on("transfer", lambda event: LOGGER.info("transfer to %s:%s", event.host, event.port))
        client.on("window_opened", lambda event: LOGGER.info("window opened id=%s", event.window_id))
        client.on(
            "window_items",
            lambda event: LOGGER.info(
                "window items id=%s state=%s slots=%s",
                event.window_id,
                event.state_id,
                len(client.get_open_window_slots()),
            ),
        )

    def _send_login(self, client: MinecraftClient, config: BotConfig | None = None) -> None:
        config = config or self.config
        if config.login_as_chat:
            client.chat(f"/login {config.password}")
            LOGGER.info("sent login as chat")
        else:
            client.command(f"login {config.password}")
            LOGGER.info("sent login command")

    def _send_register(self, client: MinecraftClient, config: BotConfig) -> None:
        command = f"reg {config.password} {config.password}"
        if config.login_as_chat:
            client.chat(f"/{command}")
            LOGGER.info("sent register as chat")
        else:
            client.command(command)
            LOGGER.info("sent register command")

    def _perform_root_login(self, client: MinecraftClient) -> None:
        self._send_login(client, self.config)
        self._pump_for(client, self.config.post_login_delay)

    def _log_usage(self) -> None:
        LOGGER.info("用法: 游戏内输入 !chat <消息> 让 AI 公开回复；!tell <消息> 让 AI 私聊回复。")
        LOGGER.info("用法: 终端输入 chat <消息> 由 root bot 公开发言；tell <玩家> <消息> 由 root bot 私聊。")

    def _perform_auth_flow(
        self,
        client: MinecraftClient,
        config: BotConfig,
        auth_state: AuthState,
        pump: Any,
    ) -> None:
        if auth_state.needs_register:
            LOGGER.info("register prompt detected for %s; registering before login", config.username)
            self._send_register(client, config)
            auth_state.register_attempted = True
            pump(config.post_login_delay)
            self._send_login(client, config)
            pump(config.post_login_delay)
            return

        self._send_login(client, config)
        pump(config.post_login_delay)
        if auth_state.needs_register and not auth_state.register_attempted:
            LOGGER.info("register prompt detected after login attempt for %s; registering then logging in", config.username)
            self._send_register(client, config)
            auth_state.register_attempted = True
            pump(config.post_login_delay)
            self._send_login(client, config)
            pump(config.post_login_delay)

    def _open_server_menu(self, client: MinecraftClient, config: BotConfig | None = None) -> None:
        config = config or self.config
        client.select_hotbar_slot(config.hotbar_slot)
        LOGGER.info("selected hotbar slot %s", config.hotbar_slot)
        self._pump_for(client, 0.2)
        client.use_item()
        LOGGER.info("used selected hotbar item")

    def _wait_for_menu_and_click(self, client: MinecraftClient) -> None:
        deadline = time.monotonic() + self.config.menu_timeout
        while time.monotonic() < deadline and not self._stop.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass
            self._run_pending_actions(client, BotTaskController())
            self._flush_replies(client)
            if not has_clickable_menu_window(client):
                continue
            self._run_pending_actions(client, BotTaskController())
            slot = choose_menu_slot(client.get_open_window_slots(), self.config.menu_slot)
            client.click_menu_slot(slot)
            LOGGER.info("clicked menu slot %s in window %s", slot, client.current_window_id)
            self._pump_for(client, 1.0)
            return
        LOGGER.warning("menu did not open within %.1fs; continuing anyway", self.config.menu_timeout)

    def _pump_for(self, client: MinecraftClient, seconds: float) -> None:
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline and not self._stop.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass
            self._run_pending_actions(client, BotTaskController())
            self._flush_replies(client)

    def _reply_worker(self) -> None:
        while not self._stop.is_set():
            try:
                command = self._incoming.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                LOGGER.debug("reply worker handling !%s sender=%s message=%s", command.kind, command.sender, debug_text(command.message))
                if command.kind in {"appendhistory", "clearhistory", "system"}:
                    self._handle_history_command(command)
                    continue
                started = time.monotonic()
                runtime_context = self._deepseek_runtime_context()
                reply = self.deepseek.complete(command.message, sender=command.sender, runtime_context=runtime_context)
                LOGGER.debug("deepseek completed !%s in %.3fs reply_len=%d", command.kind, time.monotonic() - started, len(reply))
                self._outgoing.put(BotReply(command, minecraft_safe_reply(reply)))
            except Exception as exc:
                LOGGER.exception("DeepSeek reply failed")
                self._outgoing.put(
                    BotReply(command, minecraft_safe_reply(f"AI reply failed: {type(exc).__name__}"))
                )

    def _flush_replies(self, client: MinecraftClient) -> None:
        self._flush_reply_queue(client, self._outgoing)

    def _update_runtime_context(self, client: MinecraftClient) -> None:
        context = deepseek_online_players_context(client)
        with self._context_lock:
            self._online_players_context = context

    def _deepseek_runtime_context(self) -> str:
        with self._context_lock:
            return self._online_players_context

    def _flush_reply_queue(self, client: MinecraftClient, replies: queue.Queue[BotReply]) -> None:
        while True:
            try:
                reply = replies.get_nowait()
            except queue.Empty:
                return
            private_reply_kinds = {"tell"} | OP_COMMANDS
            try:
                self._remember_outbound(reply.text)
                LOGGER.debug(
                    "sending reply kind=%s target=%s len=%d text=%s",
                    reply.command.kind,
                    reply.command.sender if reply.command.kind in private_reply_kinds else "public",
                    len(reply.text),
                    debug_text(reply.text),
                )
                if reply.command.kind in private_reply_kinds and reply.command.sender:
                    client.command(f"tell {reply.command.sender} {reply.text}")
                    LOGGER.info("sent private reply to %s", reply.command.sender)
                elif reply.command.kind in private_reply_kinds:
                    LOGGER.warning("cannot private-reply without sender; sending public fallback")
                    client.chat(reply.text)
                else:
                    client.chat(reply.text)
                    LOGGER.info("sent public reply")
            except Exception:
                LOGGER.exception("failed to send reply for !%s", reply.command.kind)

    def _drain_fabric_commands(self, client: MinecraftClient) -> None:
        while True:
            try:
                command = self._fabric_commands.get_nowait()
            except queue.Empty:
                return
            LOGGER.info(
                "fabric bridge dispatch command sender=%s prefix=%s kind=%s message=%s aim=%s",
                command.sender,
                command.prefix,
                command.kind,
                debug_text(command.message),
                command.aim_target is not None,
            )
            if command.prefix == "&":
                self._route_owner_command(command)
            elif command.kind in BOT_ACTION_COMMANDS or command.kind in TASK_COMMANDS or command.kind in FUNCTION_COMMANDS or command.kind in UNSUPPORTED_MC_COMMANDS or command.kind in ROOT_CONTROL_COMMANDS:
                self._handle_bot_action_command(client, command)
            else:
                self._update_runtime_context(client)
                self._incoming.put(command)

    def _handle_history_command(self, command: ChatCommand) -> None:
        if not self._is_direct_control_mode() and not self._is_operator(command.sender):
            self._outgoing.put(BotReply(command, "Only local-op players can change bot history."))
            LOGGER.warning("rejected !%s from non-op %s", command.kind, command.sender or "unknown")
            return

        LOGGER.debug("authorized history command !%s from %s message=%s", command.kind, command.sender, debug_text(command.message))
        if command.kind == "appendhistory":
            self.deepseek.append_history(command.message, sender=command.sender)
            self._outgoing.put(BotReply(command, "History appended."))
            LOGGER.info("history appended by %s", command.sender)
        elif command.kind == "clearhistory":
            self.deepseek.clear_history()
            self._outgoing.put(BotReply(command, "History cleared."))
            LOGGER.info("history cleared by %s", command.sender)
        elif command.kind == "system":
            self.deepseek.append_system_prompt(command.message, sender=command.sender)
            self._outgoing.put(BotReply(command, "System prompt appended."))
            LOGGER.info("system prompt appended by %s", command.sender)

    def _handle_bot_action_command(self, client: MinecraftClient, command: ChatCommand) -> None:
        if not self._is_direct_control_mode() and not self._is_operator(command.sender):
            if command.kind == "create_bot":
                with self._operators_lock:
                    operators = sorted(self._operators)
                LOGGER.warning(
                    "create_bot debug rejected before queue sender=%s known_ops=%s message=%s original=%s",
                    command.sender or "unknown",
                    operators,
                    debug_text(command.message),
                    debug_text(command.original_text),
                )
            if command.kind == "connect_fabric":
                with self._operators_lock:
                    operators = sorted(self._operators)
                LOGGER.warning(
                    "fabric bridge debug rejected before queue sender=%s known_ops=%s message=%s original=%s",
                    command.sender or "unknown",
                    operators,
                    debug_text(command.message),
                    debug_text(command.original_text),
                )
            denial = "Only local-op players can control BotC."
            if command.kind == "connect_fabric":
                denial = "Only local-op players can use !connect_fabric. Add op in the BotC terminal first."
                self._send_immediate_private_ack(client, command, denial)
            self._outgoing.put(BotReply(command, denial))
            LOGGER.warning("rejected !%s from non-op %s", command.kind, command.sender or "unknown")
            return
        self._actions.put(command)
        if command.kind == "create_bot":
            LOGGER.info(
                "create_bot debug queued sender=%s message=%s queue_size=%d",
                command.sender,
                debug_text(command.message),
                self._actions.qsize(),
            )
        if command.kind == "connect_fabric":
            LOGGER.info(
                "fabric bridge debug queued sender=%s message=%s queue_size=%d",
                command.sender,
                debug_text(command.message),
                self._actions.qsize(),
            )
        LOGGER.debug("queued bot action !%s sender=%s actions_size=%d", command.kind, command.sender, self._actions.qsize())

    def _is_direct_control_mode(self) -> bool:
        return self.config.entry_flow == "direct"

    def _run_pending_actions(self, client: MinecraftClient, task_controller: BotTaskController | None = None) -> None:
        task_controller = task_controller or BotTaskController()
        while True:
            try:
                command = self._actions.get_nowait()
            except queue.Empty:
                return
            if command.kind in {"create_bot", "create_rbot"}:
                LOGGER.info(
                    "create_bot debug dequeued sender=%s message=%s remaining_actions=%d",
                    command.sender,
                    debug_text(command.message),
                    self._actions.qsize(),
                )
            if command.kind == "connect_fabric":
                LOGGER.info(
                    "fabric bridge debug dequeued sender=%s message=%s remaining_actions=%d",
                    command.sender,
                    debug_text(command.message),
                    self._actions.qsize(),
                )
            LOGGER.debug("dequeued bot action !%s sender=%s remaining_actions=%d", command.kind, command.sender, self._actions.qsize())
            self._execute_bot_action_command(client, command, task_controller)

    def _execute_bot_action_command(
        self,
        client: MinecraftClient,
        command: ChatCommand,
        task_controller: BotTaskController | None = None,
    ) -> None:
        task_controller = task_controller or BotTaskController()
        started = time.monotonic()
        try:
            LOGGER.debug("executing bot action !%s args=%s", command.kind, debug_text(command.message))
            if command.kind in {"create_bot", "create_rbot"}:
                LOGGER.info(
                    "create_bot debug execute start sender=%s message=%s prefix=%s",
                    command.sender,
                    debug_text(command.message),
                    command.prefix,
                )
                message = self._create_managed_bot(command)
            elif command.kind == "connect_fabric":
                self._send_immediate_private_ack(client, command, "Fabric bridge command received; attempting connection...")
                message = self._connect_fabric(command)
            elif command.kind == "ctrl_bot":
                message = self._control_managed_bot(command)
            elif command.kind == "squad":
                message = self._squads.handle_command(command, client)
            else:
                message = execute_bot_action(client, command, task_controller)
            if command.kind == "command":
                self._remember_server_command(command)
            LOGGER.debug("bot action !%s completed in %.3fs result=%s", command.kind, time.monotonic() - started, debug_text(message))
        except Exception as exc:
            LOGGER.exception("bot action failed: !%s %s", command.kind, command.message)
            message = f"!{command.kind} failed: {exc}"
        if command.prefix == "console":
            if command.kind == "help":
                for chunk in split_minecraft_messages(message):
                    LOGGER.info("console help: %s", chunk)
            elif command.kind in TASK_COMMANDS:
                LOGGER.info("console task %s started: %s", command.kind, message)
            else:
                LOGGER.info("console command %s result: %s", command.kind, message)
            return
        if command.kind == "help":
            for chunk in split_minecraft_messages(message):
                self._outgoing.put(BotReply(command, chunk))
        else:
            self._outgoing.put(BotReply(command, minecraft_safe_reply(message)))

    def _send_immediate_private_ack(self, client: MinecraftClient, command: ChatCommand, text: str) -> None:
        safe_text = minecraft_safe_reply(text)
        if command.sender:
            try:
                client.command(f"tell {command.sender} {safe_text}")
                self._remember_outbound(safe_text)
                LOGGER.info("sent immediate private ack to %s for !%s", command.sender, command.kind)
                return
            except Exception:
                LOGGER.exception("failed immediate private ack for !%s", command.kind)
        self._outgoing.put(BotReply(command, safe_text))

    def _remember_server_command(self, command: ChatCommand) -> None:
        pending = PendingServerCommand(command, time.monotonic(), command.message.lstrip("/"))
        with self._pending_server_commands_lock:
            self._pending_server_commands = [
                entry
                for entry in self._pending_server_commands
                if pending.sent_at - entry.sent_at <= 5.0
            ]
            self._pending_server_commands.append(pending)
        LOGGER.debug("remembered pending server command: %s", debug_text(pending.server_command))

    def _handle_server_command_feedback(self, texts: list[str]) -> None:
        normalized = [normalize_chat_text(text) for text in texts]
        if not any("command.unknown.command" in text for text in normalized):
            return
        now = time.monotonic()
        with self._pending_server_commands_lock:
            self._pending_server_commands = [
                entry
                for entry in self._pending_server_commands
                if now - entry.sent_at <= 5.0
            ]
            pending = self._pending_server_commands.pop(0) if self._pending_server_commands else None
        if pending is None:
            LOGGER.warning("server reported unknown command with no pending BotC command context: %s", normalized)
            return
        message = f"Server command failed: unknown command ({pending.server_command})."
        LOGGER.warning("server rejected command: %s", debug_text(pending.server_command))
        if pending.command.prefix != "console":
            self._outgoing.put(BotReply(pending.command, minecraft_safe_reply(message)))

    def _create_managed_bot(self, command: ChatCommand) -> str:
        args = parse_args(command.message)
        LOGGER.debug(
            "create_bot debug parsed args sender=%s argc=%d args=%s original=%s",
            command.sender,
            len(args),
            args,
            debug_text(command.original_text),
        )
        operator_bot = command.kind == "create_rbot"
        expected_args = 1 if operator_bot else 2
        if len(args) != expected_args:
            LOGGER.warning("create_bot debug invalid usage sender=%s message=%s args=%s", command.sender, debug_text(command.message), args)
            raise ValueError("usage: !create_rbot <name>" if operator_bot else "usage: !create_bot <name> <owner>")
        name = args[0]
        owner = "" if operator_bot else args[1]
        LOGGER.debug("create_bot debug validating name=%s owner=%s sender=%s", name, owner, command.sender)
        validate_player_name(name, "bot name")
        if not operator_bot:
            validate_owner_name(owner)
        key = name.lower()
        owner_key = owner.lower()
        if key == self.config.username.lower():
            LOGGER.warning("create_bot debug rejected root-name collision name=%s root=%s", name, self.config.username)
            raise ValueError("child bot name must differ from root bot username")

        with self._managed_lock:
            LOGGER.debug(
                "create_bot debug lock acquired key=%s owner_key=%s existing_bots=%s active_owners=%s",
                key,
                owner_key,
                sorted(self._managed_bots),
                sorted(self._owner_active_bot),
            )
            if key in self._managed_bots:
                LOGGER.warning("create_bot debug rejected duplicate bot name=%s existing_bots=%s", name, sorted(self._managed_bots))
                raise ValueError(f"bot already exists: {name}")
            config = replace(self.config, username=name, once=False)
            managed = ChildBotRunner(
                name=name,
                owner=owner,
                config=config,
                status_queue=self._outgoing,
                root_stop_event=self._stop,
            )
            self._managed_bots[key] = managed
            if not operator_bot:
                self._owner_active_bot[owner_key] = key
            LOGGER.info(
                "create_bot debug registered managed bot name=%s owner=%s key=%s managed_count=%d active_owner_bot=%s",
                name,
                owner,
                key,
                len(self._managed_bots),
                self._owner_active_bot.get(owner_key),
            )
            managed.start()
            LOGGER.info(
                "create_bot debug start returned name=%s owner=%s ready=%s last_error=%s thread_alive=%s",
                name,
                owner,
                managed.ready,
                managed.last_error or "none",
                managed.thread.is_alive() if managed.thread is not None else False,
            )
        LOGGER.info("created managed bot name=%s owner=%s operator_only=%s", name, owner, operator_bot)
        if operator_bot:
            return f"Created operator bot {name}. Use !ctrl_bot {name} <operation>."
        return f"Created bot {name} for owner {owner}."

    def _connect_fabric(self, command: ChatCommand) -> str:
        args = parse_args(command.message)
        if len(args) != 1:
            raise ValueError("usage: !connect_fabric <host:port>")
        host, port = parse_host_port(args[0], default_port=8765)
        if host not in {"127.0.0.1", "localhost", "::1"}:
            LOGGER.warning("fabric bridge connecting to non-loopback address %s:%s", host, port)
        LOGGER.info("fabric bridge debug connecting host=%s port=%s", host, port)
        sock, connected_host = connect_fabric_socket(host, port, timeout=5.0)
        sock.settimeout(None)
        with self._fabric_lock:
            old_socket = self._fabric_socket
            self._fabric_socket = sock
            self._fabric_reader = threading.Thread(
                target=self._fabric_reader_loop,
                args=(sock,),
                name="botc-fabric-bridge",
                daemon=True,
            )
            self._fabric_reader.start()
        if old_socket is not None:
            try:
                old_socket.close()
            except OSError:
                LOGGER.debug("failed to close old fabric bridge socket", exc_info=True)
        LOGGER.info("fabric bridge connected to %s:%s requested=%s:%s", connected_host, port, host, port)
        return f"Connected Fabric bridge {connected_host}:{port}."

    def _fabric_reader_loop(self, sock: socket.socket) -> None:
        LOGGER.info("fabric bridge reader started")
        try:
            with sock.makefile("r", encoding="utf-8", newline="\n") as stream:
                for line in stream:
                    if self._stop.is_set():
                        return
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        payload = json.loads(line)
                    except json.JSONDecodeError:
                        LOGGER.warning("fabric bridge ignored malformed JSON: %s", debug_text(line))
                        continue
                    if self._enqueue_fabric_payload(payload):
                        self._send_fabric_reply(sock, True, "queued")
                    else:
                        self._send_fabric_reply(sock, False, "ignored")
        except OSError:
            LOGGER.info("fabric bridge reader stopped")
        finally:
            with self._fabric_lock:
                if self._fabric_socket is sock:
                    self._fabric_socket = None

    def _send_fabric_reply(self, sock: socket.socket, ok: bool, message: str) -> None:
        try:
            payload = json.dumps({"type": "reply", "ok": ok, "message": message}, ensure_ascii=False) + "\n"
            sock.sendall(payload.encode("utf-8"))
        except OSError:
            LOGGER.debug("fabric bridge reply failed", exc_info=True)

    def _enqueue_fabric_payload(self, payload: Any) -> bool:
        command = fabric_payload_to_command(payload)
        if command is None:
            LOGGER.warning("fabric bridge ignored payload: %s", debug_text(payload))
            return False
        self._fabric_commands.put(command)
        LOGGER.info(
            "fabric bridge queued command sender=%s prefix=%s kind=%s message=%s aim=%s queue=%d",
            command.sender,
            command.prefix,
            command.kind,
            debug_text(command.message),
            command.aim_target is not None,
            self._fabric_commands.qsize(),
        )
        return True

    def _control_managed_bot(self, command: ChatCommand) -> str:
        args = parse_args(command.message)
        if len(args) < 2:
            raise ValueError("usage: !ctrl_bot <botname> <operation> args...")
        bot_name, operation = args[0], args[1].lower().lstrip("!&")
        action_message = " ".join(args[2:])
        managed = self._managed_bot(bot_name)
        if operation not in OWNER_ACTION_COMMANDS:
            raise ValueError(f"unsupported managed bot operation: {operation}")
        if operation == "logout":
            return self._logout_managed_bot(managed)
        action = ChatCommand(operation, action_message, command.sender, command.original_text, prefix="!ctrl_bot", aim_target=command.aim_target)
        managed.enqueue(action)
        LOGGER.info("queued ctrl_bot operation bot=%s op=%s sender=%s", managed.name, operation, command.sender)
        return f"Queued {operation} for {managed.name}."

    def _route_owner_command(self, command: ChatCommand) -> None:
        if command.sender is None:
            LOGGER.debug("ignored owner command without sender kind=%s", command.kind)
            return
        if command.kind == "switch":
            message = self._switch_owner_active_bot(command)
            self._outgoing.put(BotReply(command, message))
            return
        sender_key = command.sender.lower()
        with self._managed_lock:
            bot_key = self._owner_active_bot.get(sender_key)
            managed = self._managed_bots.get(bot_key or "")
            known_bots = sorted(bot.name for bot in self._managed_bots.values())
        if managed is None:
            self._outgoing.put(BotReply(command, "You do not have an active BotC child bot."))
            LOGGER.warning(
                "owner command has no active bot sender=%s kind=%s active_key=%s known_bots=%s",
                command.sender,
                command.kind,
                bot_key,
                known_bots,
            )
            return
        if managed.owner and managed.owner.lower() != sender_key:
            self._outgoing.put(BotReply(command, f"You do not own {managed.name}."))
            LOGGER.warning(
                "owner command owner mismatch sender=%s bot=%s owner=%s",
                command.sender,
                managed.name,
                managed.owner,
            )
            return
        if command.kind == "logout":
            message = self._logout_managed_bot(managed)
            self._outgoing.put(BotReply(command, message))
            LOGGER.info("owner %s requested logout for child bot %s", command.sender, managed.name)
            return
        managed.enqueue(command)
        self._outgoing.put(BotReply(command, f"Queued {command.kind} for {managed.name}."))
        LOGGER.info(
            "queued owner operation bot=%s owner=%s op=%s args=%s ready=%s queue_size=%d last_error=%s",
            managed.name,
            command.sender,
            command.kind,
            command.message,
            managed.ready,
            managed.actions.qsize(),
            managed.last_error or "none",
        )

    def _switch_owner_active_bot(self, command: ChatCommand) -> str:
        args = parse_args(command.message)
        if len(args) != 1:
            raise ValueError("usage: &switch <botname>")
        assert command.sender is not None
        sender_key = command.sender.lower()
        bot_name = args[0]
        key = bot_name.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is None:
                raise ValueError(f"unknown bot: {bot_name}")
            if not managed.owner:
                return f"{managed.name} is operator-only; use !ctrl_bot {managed.name} <operation>."
            if managed.owner and managed.owner.lower() != sender_key:
                return f"You do not own {managed.name}."
            self._owner_active_bot[sender_key] = key
        LOGGER.info("owner %s switched active bot to %s", command.sender, managed.name)
        return f"Switched active bot to {managed.name}."

    def _managed_bot(self, name: str) -> ChildBotRunner:
        key = name.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
        if managed is None:
            raise ValueError(f"unknown bot: {name}")
        return managed

    def _logout_managed_bot(self, managed: ChildBotRunner) -> str:
        key = managed.name.lower()
        with self._managed_lock:
            self._managed_bots.pop(key, None)
            for owner_key, bot_key in list(self._owner_active_bot.items()):
                if bot_key == key:
                    self._owner_active_bot.pop(owner_key, None)
        managed.stop_event.set()
        managed.ready = False
        LOGGER.info("logout requested for child bot %s owner=%s", managed.name, managed.owner)
        return f"Logout requested for {managed.name}."

    def shutdown(self) -> None:
        with self._shutdown_lock:
            if self._shutdown_started:
                return
            self._shutdown_started = True
        LOGGER.info("shutdown requested")
        self._stop.set()
        self._close_fabric_bridge()
        self._stop_child_bots()

    def _close_fabric_bridge(self) -> None:
        with self._fabric_lock:
            sock = self._fabric_socket
            self._fabric_socket = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                LOGGER.debug("failed to close fabric bridge socket", exc_info=True)

    def _stop_child_bots(self) -> None:
        with self._managed_lock:
            managed_bots = list(self._managed_bots.values())
        for managed in managed_bots:
            managed.stop_event.set()
        current = threading.current_thread()
        for managed in managed_bots:
            thread = managed.thread
            if thread is not None and thread is not current and thread.is_alive():
                thread.join(timeout=2.0)

    def _is_operator(self, sender: str | None) -> bool:
        if sender is None:
            LOGGER.debug("operator check failed: sender missing")
            return False
        with self._operators_lock:
            allowed = sender.lower() in self._operators
        LOGGER.debug("operator check sender=%s allowed=%s", sender, allowed)
        return allowed

    def _console_loop(self) -> None:
        LOGGER.info("type 'op <playername>' in this terminal to allow history/system commands")
        while not self._stop.is_set():
            line = sys.stdin.readline()
            if not line:
                return
            self._handle_console_command(line.strip())

    def _handle_console_command(self, line: str) -> None:
        if not line:
            return
        parts = line.split()
        command = parts[0].lower()
        if command == "op" and len(parts) == 2:
            player = parts[1]
            with self._operators_lock:
                self._operators.add(player.lower())
            LOGGER.info("operator added: %s", player)
            LOGGER.debug("operators now: %s", sorted(self._operators))
            return
        if command == "deop" and len(parts) == 2:
            player = parts[1]
            with self._operators_lock:
                self._operators.discard(player.lower())
            LOGGER.info("operator removed: %s", player)
            LOGGER.debug("operators now: %s", sorted(self._operators))
            return
        if command == "ops":
            with self._operators_lock:
                operators = ", ".join(sorted(self._operators)) or "(none)"
            LOGGER.info("operators: %s", operators)
            return
        if command in {"shutdown", "quit", "exit"}:
            self.shutdown()
            return
        if command == "logout":
            self.shutdown()
            return
        if command == "logout_child_bot" and len(parts) == 2:
            try:
                message = self._logout_managed_bot(self._managed_bot(parts[1]))
            except Exception:
                LOGGER.exception("console logout_child_bot failed for %s", parts[1])
            else:
                LOGGER.info(message)
            return
        if command == "chat" and len(parts) >= 2:
            self._queue_console_action("botchat", line.partition(" ")[2])
            return
        if command == "tell" and len(parts) >= 3:
            target = parts[1]
            try:
                validate_player_name(target, "tell target")
            except ValueError as exc:
                LOGGER.warning("console tell rejected: %s", exc)
                return
            message = line.split(maxsplit=2)[2]
            self._queue_console_action("command", f"tell {target} {message}")
            return
        if command == "connect_fabric" and len(parts) == 2:
            self._queue_console_action("connect_fabric", parts[1])
            return
        if command in ROOT_CONTROL_COMMANDS or command in BOT_ACTION_COMMANDS or command in TASK_COMMANDS or command in FUNCTION_COMMANDS or command in UNSUPPORTED_MC_COMMANDS:
            message = line.partition(" ")[2]
            self._queue_console_action(command, message)
            return
        LOGGER.warning(
            "unknown console command %r; use op/deop/ops, shutdown/logout, logout_child_bot <name>, "
            "chat <msg>, tell <target> <msg>, or a mcclient command such as respawn/slot/attack",
            line,
        )

    def _queue_console_action(self, kind: str, message: str) -> None:
        command = ChatCommand(kind, message.strip(), None, message.strip(), prefix="console")
        self._actions.put(command)
        LOGGER.info("queued console command %s %s", kind, debug_text(message))

    def _remember_outbound(self, text: str) -> None:
        normalized = normalize_chat_text(text)
        if len(normalized) < 12:
            return
        now = time.monotonic()
        with self._recent_outbound_lock:
            self._recent_outbound = [
                (created, value)
                for created, value in self._recent_outbound
                if now - created <= 90.0
            ]
            self._recent_outbound.append((now, normalized))
            LOGGER.debug("remembered outbound echo guard entries=%d text=%s", len(self._recent_outbound), debug_text(normalized))

    def _is_recent_outbound_echo(self, text: str) -> bool:
        normalized = normalize_chat_text(text)
        if len(normalized) < 12:
            return False
        now = time.monotonic()
        with self._recent_outbound_lock:
            self._recent_outbound = [
                (created, value)
                for created, value in self._recent_outbound
                if now - created <= 90.0
            ]
            for _created, value in self._recent_outbound:
                if value in normalized or normalized in value:
                    LOGGER.debug("outbound echo matched stored=%s incoming=%s", debug_text(value), debug_text(normalized))
                    return True
        return False


def debug_text(value: object, *, limit: int = 180) -> str:
    text = normalize_chat_text(str(value))
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def set_client_poll_timeout(client: MinecraftClient, timeout: float) -> None:
    socket_obj = getattr(getattr(client, "connection", None), "_socket", None)
    if socket_obj is None:
        return
    try:
        socket_obj.settimeout(timeout)
        LOGGER.debug("set client poll timeout to %.3fs", timeout)
    except OSError:
        LOGGER.exception("failed to set client poll timeout")


def parse_host_port(value: str, *, default_port: int) -> tuple[str, int]:
    if value.startswith("[") and "]" in value:
        host, _, tail = value[1:].partition("]")
        port = int(tail[1:]) if tail.startswith(":") else default_port
        return host, port
    if ":" in value:
        host, port_text = value.rsplit(":", 1)
        return host or "127.0.0.1", int(port_text)
    return value or "127.0.0.1", default_port


def connect_fabric_socket(host: str, port: int, *, timeout: float) -> tuple[socket.socket, str]:
    candidates = fabric_connect_candidates(host)
    errors: list[str] = []
    for candidate in candidates:
        try:
            LOGGER.info("fabric bridge debug attempting socket connect host=%s port=%s", candidate, port)
            return socket.create_connection((candidate, port), timeout=timeout), candidate
        except OSError as exc:
            errors.append(f"{candidate}: {exc}")
            LOGGER.warning("fabric bridge debug connect attempt failed host=%s port=%s error=%s", candidate, port, exc)
    raise ConnectionError("could not connect to Fabric bridge; tried " + "; ".join(errors))


def fabric_connect_candidates(host: str) -> list[str]:
    if host in {"127.0.0.1", "localhost", "::1"}:
        return list(dict.fromkeys([host, "localhost", "::1", "127.0.0.1"]))
    return [host]


def fabric_payload_to_command(payload: Any) -> ChatCommand | None:
    if not isinstance(payload, dict) or payload.get("type") != "command":
        return None
    sender = str(payload.get("sender") or "").strip()
    command_text = str(payload.get("command") or "").strip()
    if not sender or not command_text:
        return None
    if not command_text.startswith(("!", "&")):
        command_text = "!" + command_text
    aim_target = fabric_aim_to_target(payload.get("aim"))
    synthetic_text = f"<{sender}> {command_text}"
    command = parse_chat_command(synthetic_text) or parse_owner_command(synthetic_text)
    if command is None:
        return None
    return ChatCommand(
        command.kind,
        command.message,
        sender,
        synthetic_text,
        prefix=command.prefix,
        aim_target=aim_target,
    )


def is_truncated_duplicate_command(command: ChatCommand, commands: list[ChatCommand]) -> bool:
    command_text = normalize_chat_text(command.original_text)
    for other in commands:
        if other is command:
            continue
        if command.sender != other.sender or command.prefix != other.prefix:
            continue
        other_text = normalize_chat_text(other.original_text)
        if len(other_text) > len(command_text) and other_text.startswith(command_text):
            return True
        if command.kind != other.kind:
            continue
        if command.message and len(other.message) > len(command.message) and other.message.startswith(command.message):
            return True
    return False


def fabric_aim_to_target(value: Any) -> AimTarget | None:
    if not isinstance(value, dict):
        return None
    try:
        return AimTarget(
            int(value["blockX"]),
            int(value["blockY"]),
            int(value["blockZ"]),
            int(value.get("face", 1)),
            (
                float(value.get("x", value["blockX"])),
                float(value.get("y", value["blockY"])),
                float(value.get("z", value["blockZ"])),
            ),
        )
    except (KeyError, TypeError, ValueError):
        LOGGER.warning("fabric bridge ignored invalid aim payload: %s", debug_text(value))
        return None


def disconnect_client(client: MinecraftClient, label: str = "client") -> None:
    try:
        client.command("logout")
        LOGGER.info("sent /logout before disconnect for %s", label)
    except Exception:
        LOGGER.debug("could not send /logout before disconnect for %s", label, exc_info=True)
    try:
        client.close()
        LOGGER.info("closed connection for %s", label)
    except Exception:
        LOGGER.exception("failed to close connection for %s", label)


def choose_menu_slot(open_slots: dict[int, Any], default_slot: int) -> int:
    slot = open_slots.get(default_slot)
    if slot is None:
        LOGGER.warning("choose menu slot: configured slot %s missing from parsed slots; clicking configured slot anyway", default_slot)
    elif getattr(slot, "is_empty", False):
        LOGGER.warning("choose menu slot: configured slot %s appears empty; clicking configured slot anyway", default_slot)
    else:
        LOGGER.debug("choose menu slot: using configured slot %s", default_slot)
    return default_slot


def has_clickable_menu_window(client: MinecraftClient) -> bool:
    window_id = getattr(client, "current_window_id", None)
    if window_id is None or window_id == 0:
        return False
    if any(slot < 54 and not getattr(inventory_slot, "is_empty", True) for slot, inventory_slot in client.get_open_window_slots().items()):
        return True
    if getattr(client, "raw_window_items", b""):
        LOGGER.warning("menu window %s has raw items but no parsed non-empty slots; clicking configured slot anyway", window_id)
        return True
    return bool(getattr(client, "window_slots", {}))


def execute_bot_action(
    client: MinecraftClient,
    command: ChatCommand,
    task_controller: BotTaskController | None = None,
) -> str:
    kind = command.kind
    args = parse_args(command.message)
    LOGGER.debug("execute_bot_action kind=%s parsed_args=%s", kind, args)

    if kind == "help":
        return bot_help_text()
    if kind in FUNCTION_COMMANDS:
        return f"{command.prefix}{kind} is disabled in BotC for security."
    if kind in TASK_COMMANDS:
        if task_controller is None:
            raise ValueError(f"{command.prefix}{kind} requires an active bot session")
        return task_controller.handle(client, command)
    if kind in UNSUPPORTED_MC_COMMANDS:
        return f"!{kind} is a mcclientmod-only command and is not available in standalone BotC."
    if kind == "command":
        require_message(command)
        client.command(command.message.lstrip("/"))
        return "Server command sent."
    if kind in {"botchat", "say"}:
        require_message(command)
        client.chat(command.message)
        return "Chat sent."
    if kind == "attack":
        max_range = float_arg(args, 0, 5.0)
        entity_id = nearest_entity_id(client, max_range)
        client.attack(entity_id)
        return f"Attacked nearest entity {entity_id} within {max_range:.1f} blocks."
    if kind in {"attackid", "attack_entity"}:
        entity_id = int_required(args, 0, "entity_id")
        client.attack(entity_id)
        return f"Attacked entity {entity_id}."
    if kind in {"interact", "interact_entity"}:
        entity_id = int_required(args, 0, "entity_id")
        client.interact_entity(entity_id)
        return f"Interacted with entity {entity_id}."
    if kind in {"lookat", "look_at"}:
        x, y, z = xyz_or_aim_required(client, args, command.aim_target)
        yaw, pitch = yaw_pitch_to(client, x, y, z)
        client.look(yaw, pitch)
        return f"Looking at {x:.1f} {y:.1f} {z:.1f}."
    if kind == "use":
        client.use_item()
        return "Used selected item."
    if kind == "use_once":
        client.use_item_once()
        return "Used selected item once."
    if kind == "throw_item":
        client.throw_held_item()
        return "Threw held item."
    if kind == "start_use":
        client.start_using_item()
        return "Started using selected item."
    if kind == "use_for":
        seconds = float_arg(args, 0, 1.0)
        client.use_item_for(seconds=seconds, poll=False)
        return f"Used selected item for {seconds:.2f}s."
    if kind == "hold_use":
        seconds = float_arg(args, 0, 1.0)
        client.use_item_for(seconds=seconds, release=False, poll=False)
        return f"Held use for {seconds:.2f}s."
    if kind == "charge_item":
        ticks = int_arg(args, 0, 20)
        client.use_item_for(ticks=ticks, release=True, poll=False)
        return f"Charged item for {ticks} ticks."
    if kind in {"useblock", "use_block", "use_held_item_on_block", "specialblock"}:
        x, y, z, face = block_xyz_face_or_aim_required(client, args, command.aim_target)
        client.use_held_item_on_block(x, y, z, face=face)
        return f"Used block {x} {y} {z} face={face}."
    if kind in {"getitem_from_container", "getitem_from_containter", "quick_move"}:
        slot = int_required(args, 0, "slot")
        client.quick_move_slot(slot)
        return f"Quick-moved container slot {slot}."
    if kind in {"clickcontainer", "click_container"}:
        slot = int_required(args, 0, "slot")
        button = int_arg(args, 1, 0)
        mode = int_arg(args, 2, 0)
        client.click_window_slot(slot, button=button, mode=mode)
        return f"Clicked container slot {slot} button={button} mode={mode}."
    if kind == "move_slot":
        source = int_required(args, 0, "source_slot")
        target = int_required(args, 1, "target_slot")
        client.move_slot(source, target)
        return f"Moved slot {source} to {target}."
    if kind == "swap_with_hotbar":
        slot = int_required(args, 0, "slot")
        hotbar_slot = int_required(args, 1, "hotbar_slot")
        client.swap_with_hotbar(slot, hotbar_slot)
        return f"Swapped slot {slot} with hotbar {hotbar_slot}."
    if kind == "move_to_hotbar":
        source = int_required(args, 0, "source_slot")
        hotbar_slot = int_required(args, 1, "hotbar_slot")
        client.move_inventory_slot_to_hotbar(source, hotbar_slot)
        return f"Moved inventory slot {source} to hotbar {hotbar_slot}."
    if kind == "item_to_hotbar":
        item_id = int_required(args, 0, "item_id")
        hotbar_slot = int_required(args, 1, "hotbar_slot")
        source = client.move_item_to_hotbar(item_id, hotbar_slot)
        return f"Moved item_id {item_id} from slot {source} to hotbar {hotbar_slot}."
    if kind in {"equip_armor", "wear_armor"}:
        if not args:
            raise ValueError(f"usage: {kind} <source_slot|item_id|minecraft:item_id> [helmet|chestplate|leggings|boots]")
        source_arg = args[0]
        source: int | str = int(source_arg) if source_arg.lstrip("-").isdigit() else source_arg
        armor = args[1] if len(args) > 1 else None
        source_slot = client.equip_armor_slot(source, armor)
        hint = "" if armor is None else f" hint={armor}"
        return f"Equipped armor from slot {source_slot} using server equipment logic{hint}."
    if kind == "drop_window_slot":
        slot = int_required(args, 0, "slot")
        entire_stack = bool_arg(args, 1, False)
        client.drop_window_slot(slot, entire_stack=entire_stack)
        return f"Dropped window slot {slot}."
    if kind in {"closecontainer", "close_container"}:
        client.close_container(client.current_window_id or 0)
        return "Closed current container."
    if kind == "respawn":
        client.respawn()
        return "Respawn requested."
    if kind == "slot":
        slot = int_required(args, 0, "slot")
        client.select_hotbar_slot(slot)
        return f"Selected hotbar slot {slot}."
    if kind == "drop":
        client.drop_stack()
        return "Dropped selected stack."
    if kind in {"dropone", "drop_one"}:
        client.drop_item()
        return "Dropped one selected item."
    if kind in {"releaseuse", "release_use"}:
        client.release_use_item()
        return "Released use item."
    if kind == "offhand":
        client.swap_offhand()
        return "Swapped offhand."
    if kind == "dig":
        return execute_dig_action(client, args, command.aim_target)
    if kind == "swing":
        client.swing()
        return "Swung hand."
    if kind == "request_inventory":
        return inventory_summary(client)
    if kind in {"inventory_items", "items"}:
        return inventory_items_summary(client)
    if kind in {"inventory", "info", "status"}:
        return inventory_summary(client)
    if kind == "window":
        return window_summary(client)
    if kind in {"list", "players"}:
        return online_players_summary(client)
    raise ValueError(f"Unsupported BotC command: !{kind}")


def execute_dig_action(client: MinecraftClient, args: list[str], aim_target: AimTarget | None = None) -> str:
    if len(args) < 2:
        raise ValueError("usage: !dig <start|stop|abort> <x> <y> <z>|aim [face]")
    action = args[0].lower()
    x, y, z, face = block_xyz_face_or_aim_required(client, args[1:], aim_target)
    if action == "start":
        client.start_digging(x, y, z, face=face)
    elif action == "stop":
        client.stop_digging(x, y, z, face=face)
    elif action == "abort":
        client.abort_digging(x, y, z, face=face)
    else:
        raise ValueError("dig action must be start, stop, or abort")
    return f"Dig {action} {x} {y} {z} face={face}."


def bot_help_text() -> str:
    return (
        "BotC help: !chat/!tell; root supports mcclient-style !operation args; "
        "op: !create_bot/!ctrl_bot/!squad; owner uses &operation args; "
        "function is disabled everywhere."
    )


def child_bot_help_text() -> str:
    return (
        "Child controls: &logout | &slot <0-8> | &start_use | &release_use | &use | &respawn | "
        "&attack [range] | &goto/&follow/&fly/&stop | &cpvp/&pve | &inventory/&list | "
        "&auto save/run/stop/list/show/delete | function is disabled."
    )


def split_minecraft_messages(text: str, *, limit: int = 220) -> list[str]:
    chunks: list[str] = []
    for line in text.splitlines():
        remaining = line.strip()
        while len(remaining) > limit:
            split_at = remaining.rfind(" | ", 0, limit)
            if split_at < limit // 2:
                split_at = remaining.rfind(" ", 0, limit)
            if split_at < limit // 2:
                split_at = limit
            chunks.append(remaining[:split_at].strip())
            remaining = remaining[split_at:].lstrip(" |")
        if remaining:
            chunks.append(remaining)
    result = chunks or [""]
    LOGGER.debug("split minecraft message into %d chunk(s) limit=%d", len(result), limit)
    return result


def nearest_entity_id(client: MinecraftClient, max_range: float) -> int:
    origin = client.position
    if origin is None:
        raise ValueError("bot position is unknown")
    entities = getattr(getattr(client, "entities", None), "entities", {})
    candidates = [
        entity
        for entity in entities.values()
        if not getattr(entity, "dead", False) and entity.distance_to(origin) <= max_range
    ]
    if not candidates:
        raise ValueError(f"no entity within {max_range:.1f} blocks")
    selected = min(candidates, key=lambda entity: entity.distance_to(origin))
    LOGGER.debug(
        "nearest entity selected id=%s distance=%.3f candidates=%d",
        selected.entity_id,
        selected.distance_to(origin),
        len(candidates),
    )
    return int(selected.entity_id)


def yaw_pitch_to(client: MinecraftClient, x: float, y: float, z: float) -> tuple[float, float]:
    origin = client.position
    if origin is None:
        raise ValueError("bot position is unknown")
    return yaw_pitch_to_position(origin, (x, y, z))


def yaw_pitch_to_position(
    origin: tuple[float, float, float],
    target: tuple[float, float, float],
) -> tuple[float, float]:
    x, y, z = target
    dx = x - origin[0]
    dy = y - origin[1]
    dz = z - origin[2]
    horizontal = math.hypot(dx, dz)
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = -math.degrees(math.atan2(dy, horizontal))
    LOGGER.debug("computed look target %.3f %.3f %.3f -> yaw=%.3f pitch=%.3f", target[0], target[1], target[2], yaw, pitch)
    return yaw, pitch


def wrap_degrees(value: float) -> float:
    wrapped = (value + 180.0) % 360.0 - 180.0
    return 180.0 if wrapped == -180.0 else wrapped


def approach_angle(current: float, target: float, step: float) -> float:
    delta = wrap_degrees(target - current)
    if abs(delta) <= step:
        return target
    return current + step * (1.0 if delta > 0 else -1.0)


def direction_from_rotation(yaw: float, pitch: float) -> tuple[float, float, float]:
    yaw_rad = math.radians(yaw)
    pitch_rad = math.radians(pitch)
    horizontal = math.cos(pitch_rad)
    return (
        -math.sin(yaw_rad) * horizontal,
        -math.sin(pitch_rad),
        math.cos(yaw_rad) * horizontal,
    )


def resolve_aim_target(
    client: MinecraftClient,
    *,
    max_distance: float = 6.0,
    step: float = 0.1,
    aim_target: AimTarget | None = None,
) -> AimTarget:
    if aim_target is not None:
        return aim_target
    position = client.position
    if position is None:
        raise ValueError("aim requires bot position")
    world = getattr(client, "world", None)
    if world is None:
        raise ValueError("aim requires cached world")
    yaw, pitch = getattr(client, "rotation", (0.0, 0.0))
    dx, dy, dz = direction_from_rotation(float(yaw), float(pitch))
    eye = (position[0], position[1] + 1.62, position[2])
    previous_block = (math.floor(eye[0]), math.floor(eye[1]), math.floor(eye[2]))
    samples = max(1, int(math.ceil(max_distance / step)))
    for index in range(1, samples + 1):
        distance = min(max_distance, index * step)
        hit_position = (
            eye[0] + dx * distance,
            eye[1] + dy * distance,
            eye[2] + dz * distance,
        )
        block = (math.floor(hit_position[0]), math.floor(hit_position[1]), math.floor(hit_position[2]))
        if block == previous_block:
            continue
        info = world.get_block_info(*block)
        if info is not None and not is_passable(world, *block):
            return AimTarget(*block, face_from_step(previous_block, block), hit_position)
        previous_block = block
    raise ValueError(f"aim found no cached block within {max_distance:.1f} blocks")


def face_from_step(previous_block: BlockPos, hit_block: BlockPos) -> int:
    dx = hit_block[0] - previous_block[0]
    dy = hit_block[1] - previous_block[1]
    dz = hit_block[2] - previous_block[2]
    if dx > 0:
        return 4
    if dx < 0:
        return 5
    if dy > 0:
        return 0
    if dy < 0:
        return 1
    if dz > 0:
        return 2
    if dz < 0:
        return 3
    return 1


def bool_setting(args: list[str], default: bool) -> bool:
    if not args:
        return default
    value = args[0].lower()
    if value in {"1", "true", "yes", "on", "enable", "enabled"}:
        return True
    if value in {"0", "false", "no", "off", "disable", "disabled"}:
        return False
    raise ValueError(f"expected on/off, got {args[0]!r}")


def tick_task_controller(task_controller: BotTaskController, client: MinecraftClient, label: str) -> None:
    try:
        task_controller.tick(client)
    except Exception:
        LOGGER.exception("task controller tick failed for %s", label)
        task_controller.clear()


def tracked_entities(client: MinecraftClient) -> list[Any]:
    entities = getattr(getattr(client, "entities", None), "entities", {})
    return [entity for entity in entities.values() if not getattr(entity, "dead", False)]


def entity_by_id(client: MinecraftClient, entity_id: int) -> Any | None:
    entities = getattr(getattr(client, "entities", None), "entities", {})
    return entities.get(int(entity_id))


def entity_by_name(client: MinecraftClient, name: str) -> Any | None:
    wanted = name.lower()
    entities_tracker = getattr(client, "entities", None)
    for entity in tracked_entities(client):
        if getattr(entity, "name", "").lower() == wanted:
            return entity
    history = getattr(entities_tracker, "player_history", {})
    for entity in history.values():
        if getattr(entity, "dead", False):
            continue
        if getattr(entity, "name", "").lower() == wanted:
            return entity
    names_by_uuid = getattr(entities_tracker, "player_names_by_uuid", {})
    for uuid_text, player_name in names_by_uuid.items():
        if player_name.lower() != wanted:
            continue
        by_uuid = getattr(entities_tracker, "by_uuid", None)
        if callable(by_uuid):
            entity = by_uuid(uuid_text)
            if entity is not None and not getattr(entity, "dead", False):
                return entity
    return None


def entity_debug_summary(client: MinecraftClient, *, limit: int = 8) -> str:
    entities_tracker = getattr(client, "entities", None)
    entities = tracked_entities(client)
    players = [
        entity
        for entity in entities
        if getattr(entity, "is_player", False)
    ]
    parts = []
    for entity in players[:limit]:
        parts.append(
            f"id={getattr(entity, 'entity_id', '?')} name={getattr(entity, 'name', '')!r} "
            f"uuid={str(getattr(entity, 'uuid', ''))[:8]} pos={tuple(round(v, 1) for v in getattr(entity, 'position', (0, 0, 0)))}"
        )
    names_by_uuid = getattr(entities_tracker, "player_names_by_uuid", {})
    mapped_names = ",".join(sorted(set(names_by_uuid.values()))[:limit])
    if not parts:
        parts.append("no tracked players")
    return f"players={len(players)}/{len(entities)} [{'; '.join(parts)}] mapped_names=[{mapped_names}]"


def nearest_player_entity(
    client: MinecraftClient,
    origin: tuple[float, float, float],
    *,
    ignore_names: set[str] | None = None,
    max_distance: float | None = None,
) -> Any | None:
    ignore_names = ignore_names or set()
    candidates = [
        entity
        for entity in tracked_entities(client)
        if getattr(entity, "is_player", False)
        and getattr(entity, "name", "").lower() not in ignore_names
        and (max_distance is None or entity.distance_to(origin) <= max_distance)
    ]
    return min(candidates, key=lambda entity: entity.distance_to(origin), default=None)


def nearest_non_player_entity(
    client: MinecraftClient,
    origin: tuple[float, float, float],
    *,
    max_distance: float | None = None,
) -> Any | None:
    candidates = [
        entity
        for entity in tracked_entities(client)
        if not getattr(entity, "is_player", False)
        and not getattr(entity, "is_crystal", False)
        and is_pve_attackable_entity(entity)
        and (max_distance is None or entity.distance_to(origin) <= max_distance)
    ]
    return min(candidates, key=lambda entity: entity.distance_to(origin), default=None)


def nearest_crystal_entity(client: MinecraftClient, origin: tuple[float, float, float], max_distance: float) -> Any | None:
    candidates = [
        entity
        for entity in tracked_entities(client)
        if getattr(entity, "is_crystal", False) and entity.distance_to(origin) <= max_distance
    ]
    return min(candidates, key=lambda entity: entity.distance_to(origin), default=None)


def is_pve_attackable_entity(entity: Any | None) -> bool:
    if entity is None or getattr(entity, "dead", False):
        return False
    entity_type = getattr(entity, "entity_type", None)
    info = None
    try:
        info = entity_info(int(entity_type)) if entity_type is not None else None
    except (TypeError, ValueError):
        info = None
    type_name = str(getattr(entity, "type_name", "") or (info.name if info is not None else "") or getattr(entity, "name", "") or "").lower()
    if any(hint in type_name for hint in PVE_INVALID_ATTACK_NAME_HINTS):
        return False
    type_kind = str(getattr(entity, "type_kind", "") or (info.type if info is not None else "") or "").lower()
    return type_kind in PVE_ATTACKABLE_ENTITY_KINDS


def nearest_collectible_entity(client: MinecraftClient, origin: tuple[float, float, float], max_distance: float) -> Any | None:
    candidates = [
        entity
        for entity in tracked_entities(client)
        if not getattr(entity, "is_player", False)
        and not getattr(entity, "is_crystal", False)
        and entity.distance_to(origin) <= max_distance
    ]
    return min(candidates, key=lambda entity: entity.distance_to(origin), default=None)


def inventory_summary(client: MinecraftClient) -> str:
    view = client.get_inventory_view()
    return (
        f"BotC predicted_pos={client.position} server_pos={getattr(client, 'server_position', None)} "
        f"last_move={getattr(client, 'last_move_sent_at', 0.0):.3f} last_sync={getattr(client, 'last_server_position_at', 0.0):.3f} "
        f"hp={client.health} food={client.food} "
        f"hotbar={count_non_empty(view.hotbar)} inventory={count_non_empty(view.inventory)} "
        f"window={client.current_window_id} container={count_non_empty(view.container)}"
    )


def inventory_items_summary(client: MinecraftClient, *, limit: int = 18) -> str:
    items = client.get_inventory_view().non_empty_items()
    if not items:
        return "Inventory items: (none known)"
    parts = [
        f"{slot.slot}:{slot.item.item_name or ('id=' + str(slot.item.item_id))}({slot.item.item_id})x{slot.item.count}"
        for slot in items[:limit]
    ]
    suffix = f" ... +{len(items) - limit} more" if len(items) > limit else ""
    return f"Inventory items ({len(items)}): " + ", ".join(parts) + suffix


def window_summary(client: MinecraftClient) -> str:
    view = client.get_inventory_view()
    return (
        f"window={client.current_window_id} state={client.current_window_state_id} "
        f"slots={len(view.container)} non_empty={count_non_empty(view.container)}"
    )


def online_players_summary(client: MinecraftClient) -> str:
    tracker = getattr(client, "entities", None)
    if tracker is None or not hasattr(tracker, "online_players"):
        return "Online players: tracker unavailable."
    names = tracker.online_players()
    if not names:
        return "Online players (0): (none seen yet)"
    return f"Online players ({len(names)}): {', '.join(names)}"


def deepseek_online_players_context(client: MinecraftClient) -> str:
    tracker = getattr(client, "entities", None)
    if tracker is None or not hasattr(tracker, "online_players"):
        return "Online players: unknown."
    names = tracker.online_players()
    if not names:
        return "Online players (0): none seen yet."
    return f"Online players ({len(names)}): {', '.join(names)}."


def count_non_empty(slots: dict[int, Any] | list[Any]) -> int:
    values = slots.values() if isinstance(slots, dict) else slots
    return sum(1 for slot in values if not getattr(slot, "is_empty", True))


def parse_args(message: str) -> list[str]:
    try:
        args = shlex.split(message)
        LOGGER.debug("parsed args message=%s args=%s", debug_text(message), args)
        return args
    except ValueError as exc:
        LOGGER.debug("argument parsing failed message=%s error=%s", debug_text(message), exc)
        raise ValueError(f"invalid arguments: {exc}") from exc


def validate_automation_name(name: str) -> str:
    if len(name) > MAX_AUTOMATION_NAME_LENGTH or PLAYER_NAME_FULL_RE.fullmatch(name) is None:
        raise ValueError(f"invalid auto name: {name!r}")
    return name


def parse_automation_program(name: str, source: str) -> AutomationProgram:
    validate_automation_name(name)
    source = source.strip()
    if not source:
        raise ValueError("automation program is empty")
    if len(source) > MAX_AUTOMATION_SOURCE_LENGTH:
        raise ValueError(f"automation program is too long; max {MAX_AUTOMATION_SOURCE_LENGTH} chars")

    step_sources = [part.strip() for part in source.split(";") if part.strip()]
    if not step_sources:
        raise ValueError("automation program has no steps")
    if len(step_sources) > MAX_AUTOMATION_STEPS:
        raise ValueError(f"automation program has too many steps; max {MAX_AUTOMATION_STEPS}")

    steps = [parse_automation_step(step_source) for step_source in step_sources]
    return AutomationProgram(name=name, steps=steps, source="; ".join(step_sources))


def parse_automation_step(source: str) -> AutomationStep:
    args = parse_args(source)
    if not args:
        raise ValueError("empty automation step")
    kind = args[0].lower().lstrip("!&")
    message = " ".join(args[1:])
    if kind == "wait":
        if len(args) != 2:
            raise ValueError("usage: wait <seconds>")
        seconds = float(args[1])
        if not math.isfinite(seconds) or seconds < 0 or seconds > MAX_AUTOMATION_WAIT_SECONDS:
            raise ValueError(f"wait must be 0-{MAX_AUTOMATION_WAIT_SECONDS:.0f}s")
        return AutomationStep("wait", f"{seconds:g}")
    if kind not in AUTOMATION_ACTION_COMMANDS:
        raise ValueError(f"automation action not allowed: {kind}")
    return AutomationStep(kind, message)


def require_message(command: ChatCommand) -> None:
    if not command.message.strip():
        raise ValueError(f"usage: !{command.kind} <message>")


def int_required(args: list[str], index: int, name: str) -> int:
    if len(args) <= index:
        raise ValueError(f"missing {name}")
    return int(args[index])


def int_arg(args: list[str], index: int, default: int) -> int:
    return int(args[index]) if len(args) > index else default


def float_arg(args: list[str], index: int, default: float) -> float:
    return float(args[index]) if len(args) > index else default


def bool_arg(args: list[str], index: int, default: bool) -> bool:
    if len(args) <= index:
        return default
    return args[index].lower() in {"1", "true", "yes", "on", "stack", "all"}


def xyz_or_aim_required(client: MinecraftClient, args: list[str], aim_target: AimTarget | None = None) -> tuple[float, float, float]:
    if args and args[0].lower() == "aim":
        target = resolve_aim_target(client, aim_target=aim_target)
        return float(target.x), float(target.y), float(target.z)
    return xyz_required(args)


def xyz_required(args: list[str]) -> tuple[float, float, float]:
    if len(args) < 3:
        raise ValueError("missing x y z")
    return float(args[0]), float(args[1]), float(args[2])


def block_xyz_face_or_aim_required(client: MinecraftClient, args: list[str], aim_target: AimTarget | None = None) -> tuple[int, int, int, int]:
    if args and args[0].lower() == "aim":
        target = resolve_aim_target(client, aim_target=aim_target)
        face = int_arg(args, 1, target.face)
        return target.x, target.y, target.z, face
    x, y, z = block_xyz_required(args)
    face = int_arg(args, 3, 1)
    return x, y, z, face


def block_xyz_required(args: list[str]) -> tuple[int, int, int]:
    if len(args) < 3:
        raise ValueError("missing x y z")
    return int(args[0]), int(args[1]), int(args[2])


def validate_player_name(name: str, label: str) -> None:
    if PLAYER_NAME_FULL_RE.fullmatch(name) is None:
        raise ValueError(f"invalid {label}: {name!r}")


def validate_owner_name(name: str) -> None:
    if CHAT_NAME_FULL_RE.fullmatch(name) is None or name.startswith(("/", "!", "&")):
        raise ValueError(f"invalid owner: {name!r}")


def update_auth_state(auth_state: AuthState, texts: Iterable[str]) -> None:
    for text in texts:
        clean = normalize_chat_text(text)
        if not clean:
            continue
        auth_state.texts.append(clean)
        if text_indicates_register_prompt(clean):
            auth_state.needs_register = True
            LOGGER.debug("auth register prompt detected: %s", debug_text(clean))
        if text_indicates_login_prompt(clean):
            auth_state.saw_login_prompt = True
            LOGGER.debug("auth login prompt detected: %s", debug_text(clean))


def text_indicates_register_prompt(text: str) -> bool:
    lower = text.lower()
    if "already registered" in lower or "has registered" in lower:
        return False
    return (
        "/reg" in lower
        or "/register" in lower
        or " register" in f" {lower}"
        or "注册" in text
    )


def text_indicates_login_prompt(text: str) -> bool:
    lower = text.lower()
    return "/login" in lower or " login" in f" {lower}" or "登录" in text or "登陆" in text


def parse_chat_command(text: str, *, allow_op_without_sender: bool = False) -> ChatCommand | None:
    clean = normalize_chat_text(text)
    if not clean:
        LOGGER.debug("parse command skipped empty text")
        return None

    command_match = COMMAND_RE.search(clean)
    if command_match is None:
        LOGGER.debug("parse command found no command in text=%s", debug_text(clean))
        return None

    kind = command_match.group("kind").lower()
    if kind not in KNOWN_COMMANDS:
        LOGGER.debug("parse command ignored unknown kind=%s text=%s", kind, debug_text(clean))
        return None
    raw_message = command_match.group("message") or ""
    message = raw_message.strip()
    if kind in MESSAGE_REQUIRED_COMMANDS and not message:
        LOGGER.debug("parse command ignored missing message kind=%s text=%s", kind, debug_text(clean))
        return None

    sender = extract_sender(
        clean[: command_match.start()],
        strict=kind in OP_COMMANDS and not allow_op_without_sender,
    )
    if kind in OP_COMMANDS and sender is None and not allow_op_without_sender:
        LOGGER.debug("parse command ignored op command without strict sender kind=%s prefix=%s", kind, debug_text(clean[: command_match.start()]))
        return None
    LOGGER.debug("parse command accepted kind=%s sender=%s message=%s", kind, sender, debug_text(message))
    if kind == "chat":
        return ChatCommand("chat", message, sender, clean)
    if kind == "tell":
        return ChatCommand("tell", message, sender, clean)
    if kind == "appendhistory":
        return ChatCommand("appendhistory", message, sender, clean)
    if kind == "clearhistory":
        return ChatCommand("clearhistory", message, sender, clean)
    if kind == "system":
        return ChatCommand("system", message, sender, clean)
    if kind in OP_COMMANDS:
        return ChatCommand(kind, message, sender, clean)
    return None


def parse_owner_command(text: str) -> ChatCommand | None:
    clean = normalize_chat_text(text)
    if not clean:
        return None
    command_match = AMP_COMMAND_RE.search(clean)
    if command_match is None:
        return None
    kind = command_match.group("kind").lower()
    if kind not in OWNER_ACTION_COMMANDS:
        LOGGER.debug("owner command ignored unsupported kind=%s text=%s", kind, debug_text(clean))
        return None
    raw_message = command_match.group("message") or ""
    message = raw_message.strip()
    if kind in MESSAGE_REQUIRED_COMMANDS and not message:
        LOGGER.debug("owner command ignored missing message kind=%s text=%s", kind, debug_text(clean))
        return None
    sender = extract_sender(clean[: command_match.start()], strict=True, allow_fallback=True)
    if sender is None:
        LOGGER.debug("owner command ignored without strict sender kind=%s prefix=%s", kind, debug_text(clean[: command_match.start()]))
        return None
    LOGGER.debug("owner command accepted kind=%s sender=%s message=%s", kind, sender, debug_text(message))
    return ChatCommand(kind, message, sender, clean, prefix="&")


def extract_sender(prefix: str, *, strict: bool = False, allow_fallback: bool = False) -> str | None:
    prefix = normalize_chat_text(prefix)
    if not prefix:
        LOGGER.debug("extract sender: empty prefix strict=%s", strict)
        return None

    for pattern in PRIVATE_TELL_SENDER_PATTERNS:
        match = pattern.search(prefix)
        if match:
            sender = match.group("sender")
            if strict and sender.lower() in RESERVED_HELP_LABELS:
                LOGGER.debug("extract sender rejected reserved tell label sender=%s prefix=%s", sender, debug_text(prefix))
                return None
            LOGGER.debug("extract sender matched private tell sender=%s strict=%s prefix=%s", sender, strict, debug_text(prefix))
            return sender

    for pattern in SENDER_PATTERNS:
        match = pattern.search(prefix)
        if match:
            sender = match.group("sender")
            if strict and sender.lower() in RESERVED_HELP_LABELS:
                LOGGER.debug("extract sender rejected reserved label sender=%s prefix=%s", sender, debug_text(prefix))
                return None
            LOGGER.debug("extract sender matched sender=%s strict=%s prefix=%s", sender, strict, debug_text(prefix))
            return sender

    without_ranks = re.sub(r"\[[^\]]+\]", " ", prefix)
    without_ranks = re.sub(r"\([^)]*\)", " ", without_ranks)
    names = CHAT_NAME_RE.findall(without_ranks)

    if strict and allow_fallback:
        fallback_prefix = normalize_chat_text(without_ranks)
        sender = fallback_prefix if CHAT_NAME_FULL_RE.fullmatch(fallback_prefix) else None
        if sender is None or sender.lower() in RESERVED_HELP_LABELS:
            LOGGER.debug("extract sender strict fallback rejected sender=%s prefix=%s", sender, debug_text(prefix))
            return None
        LOGGER.debug("extract sender strict fallback sender=%s prefix=%s", sender, debug_text(prefix))
        return sender

    if strict:
        LOGGER.debug("extract sender strict mode no match prefix=%s", debug_text(prefix))
        return None
    sender = names[-1] if names else None
    LOGGER.debug("extract sender fallback sender=%s prefix=%s", sender, debug_text(prefix))
    return sender


def normalize_chat_text(text: str) -> str:
    text = COLOR_CODE_RE.sub("", text)
    text = text.replace("\x00", " ")
    return " ".join(text.split())


def extract_chat_texts(packet: Any) -> list[str]:
    if isinstance(packet, RawPacket):
        texts = list(dict.fromkeys(_texts_from_payload(packet.payload)))
        LOGGER.debug("extracted %d text(s) from raw packet %s payload=%d", len(texts), packet.name, len(packet.payload))
        return texts
    values = _walk_object(packet)
    texts = [value for value in dict.fromkeys(values) if isinstance(value, str)]
    LOGGER.debug("extracted %d text(s) from decoded packet %s", len(texts), type(packet).__name__)
    return texts


def command_candidate_texts(texts: list[str]) -> list[str]:
    candidates: list[str] = []
    previous_text: str | None = None
    for text in texts:
        clean = normalize_chat_text(text)
        if not clean:
            continue
        if previous_text is not None and (clean.startswith("!") or clean.startswith("&")):
            sender = extract_sender(previous_text, strict=True, allow_fallback=True)
            if sender is not None:
                candidates.append(f"{sender}: {clean}")
        candidates.append(clean)
        previous_text = clean
    return list(dict.fromkeys(candidates))


def _texts_from_payload(payload: bytes) -> Iterable[str]:
    yield from _varint_strings(payload)
    decoded = payload.decode("utf-8", errors="ignore")
    for text in _json_texts(decoded):
        yield text
    for text in _printable_runs(decoded):
        yield text


def _varint_strings(payload: bytes) -> Iterable[str]:
    for offset in range(len(payload)):
        reader = BufferReader(payload[offset:])
        try:
            length = reader.read_varint()
            if length <= 0 or length > reader.remaining() or length > 4096:
                continue
            raw = reader.read(length)
            text = raw.decode("utf-8")
        except (ProtocolError, UnicodeDecodeError, ValueError):
            continue
        if _looks_like_text(text):
            yield text
            yield from _json_texts(text)


def _json_texts(text: str) -> Iterable[str]:
    for match in re.finditer(r"\{.*?\}", text):
        candidate = match.group(0)
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        yield from _walk_json_text(data)


def _walk_json_text(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        if _looks_like_text(value):
            yield value
        return
    if isinstance(value, list):
        for item in value:
            yield from _walk_json_text(item)
        return
    if isinstance(value, dict):
        for key in ("text", "content", "translate", "with"):
            if key in value:
                yield from _walk_json_text(value[key])
        for item in value.values():
            if isinstance(item, (dict, list)):
                yield from _walk_json_text(item)


def _printable_runs(text: str) -> Iterable[str]:
    for match in re.finditer(r"[ -~\u00a0-\uffff]{4,}", text):
        candidate = normalize_chat_text(match.group(0))
        if _looks_like_text(candidate):
            yield candidate


def _walk_object(value: Any) -> list[str]:
    strings: list[str] = []
    if isinstance(value, str):
        strings.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            strings.extend(_walk_object(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            strings.extend(_walk_object(item))
    elif hasattr(value, "__dict__"):
        strings.extend(_walk_object(vars(value)))
    return strings


def _looks_like_text(text: str) -> bool:
    clean = normalize_chat_text(text)
    if len(clean) < 2:
        return False
    control_count = sum(1 for char in clean if ord(char) < 32)
    return control_count == 0
