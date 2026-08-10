"""Minecraft connection flow and chat command handling for BotC."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
import json
import logging
import math
import os
from pathlib import Path
import queue
import re
import shlex
import socket
import sys
import threading
import time
from typing import Any, Iterable

from pymcclient import MINECRAFT_VERSION, MinecraftClient, entity_info, get_compute_bridge
from pymcclient.combat.dashca import DashCaAction, DashCaController, DashCaOptions
from pymcclient.items import item_ids_for_version, select_hotbar_item_id
from pymcclient.packets.registry import RawPacket
from pymcclient.protocol.types import BufferReader, ProtocolError
from pymcclient.world_helpers import is_passable, is_passable_name, is_solid_floor

from botc.deepseek import DeepSeekClient, minecraft_safe_reply
from botc.movement import (
    AStarPathState,
    BlockPos,
    BotAStarPathfinder,
    MovementController,
    MovementNavigator,
    MovementOptions,
    MovementPhysicsState,
    center_feet,
    distance_3d,
)
from botc.structures.builder import SAFE_HELPER_ITEMS, StructureBuildTask
from botc.structures.materials import normalize_item
from botc.structures.model import normalize_structure_name
from botc.structures.storage import StructureRepository
from botc.http_server import BotCHttpSettings


CommandKind = str

LOGGER = logging.getLogger(__name__)
NOISY_PYMC_PACKET_NAMES = {
    "bundle_delimiter",
    "entity_head_rotation",
    "entity_look",
    "entity_move_look",
    "entity_velocity",
    "rel_entity_move",
    "tracked_waypoint",
    "update_time",
}


def log_pymcclient_debug(message: object) -> None:
    text = str(message)
    if any(f" {packet_name} " in text for packet_name in NOISY_PYMC_PACKET_NAMES):
        return
    LOGGER.debug("pymcclient %s", text)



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
STRUCTURE_CONTROL_COMMANDS = {"load_structure", "load_structure_status", "load_structure_stop"}
ROOT_CONTROL_COMMANDS = {
    "create_bot", "create_rbot", "create_bots", "create_rbots", "ctrl_bot",
    "connect_fabric", "squad", *STRUCTURE_CONTROL_COMMANDS,
}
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
    "dashca",
    "dashca_stop",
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
    "move",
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
HTTP_CHILD_ACTION_COMMANDS = OWNER_ACTION_COMMANDS - {"logout", "switch"}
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
    "create_bots",
    "create_rbots",
    "ctrl_bot",
    "connect_fabric",
    "squad",
    "auto",
    "load_structure",
    "load_structure_status",
    "load_structure_stop",
}
MAX_AUTOMATION_SOURCE_LENGTH = 600
MAX_AUTOMATION_STEPS = 24
MAX_AUTOMATION_NAME_LENGTH = 24
MAX_AUTOMATION_REPEAT = 25
MAX_AUTOMATION_WAIT_SECONDS = 30.0
RECENT_INBOUND_COMMAND_SECONDS = 2.0
AI_COMMAND_TTL_SECONDS = 60.0
AI_AUDIT_LOG_PATH = Path(__file__).resolve().parents[2] / "tmp" / "ai_audit.ndjson"
SQUAD_AUDIT_LOG_PATH = Path(__file__).resolve().parents[2] / "tmp" / "squad_audit.ndjson"
MOVEMENT_DECISION_LOG_PATH = Path(__file__).resolve().parents[2] / "tmp" / "movement_decisions.ndjson"
DASHCA_AUDIT_LOG_PATH = Path(__file__).resolve().parents[2] / "tmp" / "dashca_audit.ndjson"
STRUCTURE_AUDIT_LOG_PATH = Path(__file__).resolve().parents[2] / "tmp" / "structure_audit.ndjson"
DEFAULT_SQUAD_AUDIT_LOG_PATH = SQUAD_AUDIT_LOG_PATH
DEFAULT_MOVEMENT_DECISION_LOG_PATH = MOVEMENT_DECISION_LOG_PATH
DEFAULT_DASHCA_AUDIT_LOG_PATH = DASHCA_AUDIT_LOG_PATH
DEFAULT_STRUCTURE_AUDIT_LOG_PATH = STRUCTURE_AUDIT_LOG_PATH
MOVEMENT_DECISION_RUN_ID = f"{int(time.time() * 1000)}"
# #region agent log
_AGENT_SENT_MOVES: list[dict[str, Any]] = []
# #endregion
DASHCA_AUDIT_RUN_ID = MOVEMENT_DECISION_RUN_ID
MOVEMENT_DECISION_LOCK = threading.Lock()
DASHCA_AUDIT_LOCK = threading.Lock()
STRUCTURE_AUDIT_LOCK = threading.Lock()
AUDIT_QUEUE_MAX_SIZE = 2048
AUDIT_DEDUPE_SECONDS = 0.20
AUDIT_ROTATE_BYTES = 8 * 1024 * 1024
AUDIT_ALL_ENV = "BOTC_AUDIT_ALL"
MOVEMENT_AUDIT_ENV = "BOTC_MOVEMENT_AUDIT"
DASHCA_AUDIT_ENV = "BOTC_DASHCA_AUDIT"
SQUAD_AUDIT_ENV = "BOTC_SQUAD_AUDIT"
STRUCTURE_AUDIT_ENV = "BOTC_STRUCTURE_AUDIT"
DEFAULT_WALK_SPEED = 0.20
DEFAULT_FLY_SPEED = 0.32
MENU_SLOT_MIDDLE = 13
MENU_SLOT_LAST = -1
MENU_SLOT_STABLE_SECONDS = 0.5
MENU_CLICK_VERIFY_SECONDS = 1.0
MENU_CLICK_MAX_ATTEMPTS = 3
MAX_MOVE_HORIZONTAL = 0.36
MAX_MOVE_VERTICAL = 0.60
MAX_SAFE_FOLLOW_DISTANCE = 500.0
MAX_SAFE_VERTICAL_DELTA = 256.0
MAX_TURN_DEGREES_PER_TICK = 30.0
MAX_DIRECT_NO_PATH_FALLBACK_DISTANCE = 8.0
DASHCA_DIRECT_MOVE_DISTANCE = 5.5
DASHCA_SERVER_SAFE_PACKET_STEP = 10.0
DASHCA_ROUTE_SAMPLE_DISTANCE = 0.50
DASHCA_WAYPOINT_REACHED_DISTANCE = 0.05
ASTAR_WAYPOINT_STOP_DISTANCE = 0.08
FOLLOW_ENTITY_MISSING_SECONDS = 2.0
MOVEMENT_SYNC_PAUSE_SECONDS = 0.25
MOVEMENT_RUBBER_BAND_MIN_SYNCS = 3
MOVEMENT_RUBBER_BAND_WINDOW_SECONDS = 1.0
MOVEMENT_RUBBER_BAND_CORRECTION_EPSILON = 0.05
MOVEMENT_RUBBER_BAND_MAX_PAUSE_SECONDS = 3.0
PATH_REPLAN_SECONDS = 1.0
DASHCA_PATH_REPLAN_SECONDS = 0.45
FOLLOW_PATH_REPLAN_SECONDS = 2.0
MOVEMENT_TICK_SECONDS = 0.05
TASK_TICK_SECONDS = MOVEMENT_TICK_SECONDS
SQUAD_TICK_SECONDS = 0.10
AUTOMATION_TICK_SECONDS = 0.05
ENABLE_JAVA_COMBAT_ENV = "BOTC_ENABLE_JAVA_COMBAT"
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
PVE_ATTACK_DISTANCE = 2.45
PVE_APPROACH_STOP_DISTANCE = 1.65
PVE_MAX_ATTACK_VERTICAL_DELTA = 1.75
ATTACK_COOLDOWN_SECONDS = 0.60
DASHCA_ATTACK_COOLDOWN_SECONDS = 0.12
DASHCA_STUCK_RECOVERY_TICKS = 6
SQUAD_ATTACK_DISTANCE = PVE_ATTACK_DISTANCE
SQUAD_FOLLOW_STOP_DISTANCE = PVE_APPROACH_STOP_DISTANCE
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


def format_optional_float(value: float | None) -> str:
    return "unknown" if value is None else f"{value:.2f}"


def movement_json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, tuple):
        return [movement_json_safe(item) for item in value]
    if isinstance(value, list):
        return [movement_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): movement_json_safe(item) for key, item in value.items()}
    return repr(value)


def env_flag_enabled(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "yes", "on"}


def env_flag_disabled(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"0", "false", "no", "off"}


class HotPathAuditWriter:
    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[Path, dict[str, Any]]] = queue.Queue(maxsize=AUDIT_QUEUE_MAX_SIZE)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_keys: dict[tuple[Any, ...], float] = {}

    def write(self, path: Path, record: dict[str, Any], *, env_name: str, default_path: Path) -> None:
        if not self._enabled(path, env_name, default_path):
            return
        safe_record = movement_json_safe(record)
        if not isinstance(safe_record, dict):
            safe_record = {"value": safe_record}
        if self._dedupe(path, safe_record):
            return
        if path != default_path and not env_flag_enabled(env_name) and not env_flag_enabled(AUDIT_ALL_ENV):
            self._write_sync(path, safe_record)
            return
        self._ensure_thread()
        try:
            self._queue.put_nowait((path, safe_record))
        except queue.Full:
            LOGGER.debug("dropped hot-path audit record because queue is full path=%s", path)

    def flush(self, timeout: float = 1.0) -> None:
        deadline = time.monotonic() + timeout
        while getattr(self._queue, "unfinished_tasks", 0) and time.monotonic() < deadline:
            time.sleep(0.005)

    def _enabled(self, path: Path, env_name: str, default_path: Path) -> bool:
        if env_flag_disabled(env_name) or env_flag_disabled(AUDIT_ALL_ENV):
            return False
        return path != default_path or env_flag_enabled(env_name) or env_flag_enabled(AUDIT_ALL_ENV) or LOGGER.isEnabledFor(logging.DEBUG)

    def _dedupe(self, path: Path, record: dict[str, Any]) -> bool:
        key = (
            str(path),
            record.get("event"),
            record.get("reason"),
            record.get("task"),
            repr(record.get("target")),
            record.get("action", {}).get("reason") if isinstance(record.get("action"), dict) else None,
        )
        now = time.monotonic()
        previous = self._last_keys.get(key)
        if previous is not None and now - previous < AUDIT_DEDUPE_SECONDS:
            return True
        self._last_keys[key] = now
        if len(self._last_keys) > 4096:
            cutoff = now - 10.0
            self._last_keys = {item_key: item_time for item_key, item_time in self._last_keys.items() if item_time >= cutoff}
        return False

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._run, name="botc-audit-writer", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while True:
            path, record = self._queue.get()
            try:
                self._write_sync(path, record)
            finally:
                self._queue.task_done()

    def _write_sync(self, path: Path, record: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._rotate_if_needed(path)
        with path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n")

    def _rotate_if_needed(self, path: Path) -> None:
        try:
            if path.exists() and path.stat().st_size >= AUDIT_ROTATE_BYTES:
                rotated = path.with_suffix(path.suffix + ".1")
                if rotated.exists():
                    rotated.unlink()
                path.replace(rotated)
        except OSError:
            LOGGER.debug("failed to rotate audit log path=%s", path, exc_info=True)


HOT_PATH_AUDIT_WRITER = HotPathAuditWriter()


def flush_hot_path_audit(timeout: float = 1.0) -> None:
    HOT_PATH_AUDIT_WRITER.flush(timeout)


def write_movement_decision(record: dict[str, Any]) -> None:
    try:
        with MOVEMENT_DECISION_LOCK:
            HOT_PATH_AUDIT_WRITER.write(
                MOVEMENT_DECISION_LOG_PATH,
                record,
                env_name=MOVEMENT_AUDIT_ENV,
                default_path=DEFAULT_MOVEMENT_DECISION_LOG_PATH,
            )
    except Exception:
        LOGGER.debug("failed to write movement decision log", exc_info=True)


def write_dashca_audit(record: dict[str, Any]) -> None:
    try:
        with DASHCA_AUDIT_LOCK:
            HOT_PATH_AUDIT_WRITER.write(
                DASHCA_AUDIT_LOG_PATH,
                record,
                env_name=DASHCA_AUDIT_ENV,
                default_path=DEFAULT_DASHCA_AUDIT_LOG_PATH,
            )
    except Exception:
        LOGGER.debug("failed to write DashCA audit log", exc_info=True)


def write_structure_audit(record: dict[str, Any]) -> None:
    try:
        with STRUCTURE_AUDIT_LOCK:
            HOT_PATH_AUDIT_WRITER.write(
                STRUCTURE_AUDIT_LOG_PATH,
                record,
                env_name=STRUCTURE_AUDIT_ENV,
                default_path=DEFAULT_STRUCTURE_AUDIT_LOG_PATH,
            )
    except Exception:
        LOGGER.debug("failed to write structure audit log", exc_info=True)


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
    menu_slot: int = MENU_SLOT_MIDDLE
    hotbar_slot: int = 3
    reconnect_delay: float = 5.0
    debug: bool = False
    use_srv: bool = True
    login_as_chat: bool = False
    once: bool = False
    entry_flow: str = "lblt"
    minecraft_version: str = MINECRAFT_VERSION
    operators: tuple[str, ...] = ()
    http: BotCHttpSettings = field(default_factory=BotCHttpSettings)


@dataclass(slots=True)
class RuntimeTickScheduler:
    next_task_tick_at: float = 0.0
    next_squad_tick_at: float = 0.0
    next_automation_tick_at: float = 0.0

    def task_due(self, now: float) -> bool:
        return self._due("next_task_tick_at", now, TASK_TICK_SECONDS)

    def squad_due(self, now: float) -> bool:
        return self._due("next_squad_tick_at", now, SQUAD_TICK_SECONDS)

    def automation_due(self, now: float) -> bool:
        return self._due("next_automation_tick_at", now, AUTOMATION_TICK_SECONDS)

    def _due(self, field_name: str, now: float, interval: float) -> bool:
        if now < getattr(self, field_name):
            return False
        setattr(self, field_name, now + interval)
        return True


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


SQUAD_ROLES = {"leader", "fighter", "guard", "support", "dasher", "anchor", "crystal"}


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
    minecraft_version: str = MINECRAFT_VERSION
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
    dashca: DashCaController = field(default_factory=DashCaController)
    dashca_stuck_signature: tuple[Any, ...] | None = None
    dashca_stuck_ticks: int = 0
    movement_controller: MovementController | None = field(default=None, init=False, repr=False)
    _last_audit_key: tuple[Any, ...] | None = None
    _last_audit_time: float = 0.0

    def handle(self, client: MinecraftClient, command: ChatCommand) -> str:
        kind = command.kind
        args = parse_args(command.message)
        if kind == "stop":
            self._audit_movement_decision(client, "task_clear", reason="stop_command")
            self.clear()
            return "Stopped active BotC task."
        if kind == "unfollow":
            self._audit_movement_decision(client, "task_clear", reason="unfollow_command")
            self.clear()
            return "Stopped follow/goto task."
        if kind == "goto":
            x, y, z = xyz_or_aim_required(client, args, command.aim_target)
            stop = float_arg(args, 1 if args and args[0].lower() == "aim" else 3, 0.45)
            self._set_movement("goto", (x, y, z), stop=stop, client=client)
            return f"Goto target set to {x:.1f} {y:.1f} {z:.1f}."
        if kind == "fly":
            x, y, z = xyz_or_aim_required(client, args, command.aim_target)
            self.allow_fly = True
            self._set_movement("fly", (x, y, z), stop=0.8, client=client)
            return f"Fly target set to {x:.1f} {y:.1f} {z:.1f}."
        if kind == "follow":
            player = args[0] if args else (command.sender or "")
            if not player:
                raise ValueError("usage: follow <player>")
            self.clear()
            self.task = "follow"
            self.follow_player = player.lower()
            self.stop_distance = float_arg(args, 1, 3.0)
            self.physics.last_step_time = time.monotonic()
            self._audit_movement_decision(client, "task_set", reason="follow_command", follow_player=self.follow_player, stop_distance=self.stop_distance)
            self._debug_log("follow target set player=%s stop=%.2f sender=%s", player, self.stop_distance, command.sender)
            return f"Following player {player}."
        if kind == "follow_entity":
            entity_id = int_required(args, 0, "entity_id")
            self.clear()
            self.task = "follow_entity"
            self.target_entity_id = entity_id
            self.stop_distance = float_arg(args, 1, 3.0)
            self.physics.last_step_time = time.monotonic()
            self._audit_movement_decision(client, "task_set", reason="follow_entity_command", target_entity_id=entity_id, stop_distance=self.stop_distance)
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
        if kind == "dashca":
            self._set_combat("dashca", command.message, client=client)
            return "DashCA task enabled."
        if kind == "pve":
            self._set_combat("pve", command.message)
            return "PVE task enabled."
        if kind in {"cpvp_stop", "pve_stop", "dashca_stop"}:
            self.combat_mode = None
            if self.task in {"cpvp", "pve", "dashca"}:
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
        self.dashca.reset()
        self.dashca_stuck_signature = None
        self.dashca_stuck_ticks = 0
        self._last_audit_key = None
        self._last_audit_time = 0.0

    def _pymc_movement(self, client: MinecraftClient) -> MovementController:
        options = MovementOptions(
            speed=max(0.03, min(0.34, self.walk_speed)),
            stop_distance=self.stop_distance,
            tick_seconds=MOVEMENT_TICK_SECONDS,
            path_replan_seconds=self._path_replan_seconds(),
            max_horizontal_step=MAX_MOVE_HORIZONTAL,
            max_vertical_step=MAX_MOVE_VERTICAL,
            max_turn_degrees_per_tick=MAX_TURN_DEGREES_PER_TICK,
            max_target_distance=MAX_SAFE_FOLLOW_DISTANCE,
            max_vertical_delta=MAX_SAFE_VERTICAL_DELTA,
        )
        if self.movement_controller is None or self.movement_controller.client is not client:
            self.movement_controller = MovementController(
                client,
                options,
                physics=self.physics,
                navigator=self.navigator,
                path_state=self.path_state,
            )
        else:
            self.movement_controller.options = options
        return self.movement_controller

    def reset_session_state(self) -> None:
        """Reset per-session transient state while keeping the active task across reconnects."""
        self.path_state.reset()
        self.physics = MovementPhysicsState()
        self.navigator = MovementNavigator()
        self.movement_controller = None
        self.dashca.reset()
        self.dashca_stuck_signature = None
        self.dashca_stuck_ticks = 0
        self.last_attack = 0.0
        self.last_antiafk = 0.0
        self._last_audit_key = None
        self._last_audit_time = 0.0

    def note_server_position(self, client: MinecraftClient, position: tuple[float, float, float] | None) -> None:
        if position is None:
            return
        previous = self.physics.last_position
        previous_grounded = self.physics.on_ground
        pathfinder = BotAStarPathfinder(client)
        ground_y = pathfinder.physics_ground_y(*position) if pathfinder.available() else None
        grounded = ground_y is not None and abs(position[1] - float(ground_y)) <= 0.08
        correction = (
            0.0
            if previous is None
            else math.sqrt(
                (position[0] - previous[0]) ** 2
                + (position[1] - previous[1]) ** 2
                + (position[2] - previous[2]) ** 2
            )
        )
        material_correction = previous is None or correction > 0.55 or (grounded != previous_grounded and correction > 0.08)
        now = time.monotonic()
        # A stream of position packets snapping the bot back to the same spot means the
        # server keeps rejecting our movement (anti-cheat/region protection). Without
        # this counter the correction distance stays ~0, no pause triggers, and the bot
        # rubber-bands forever while spamming move packets.
        rubber_band_sync = (
            previous is not None
            and correction <= MOVEMENT_RUBBER_BAND_CORRECTION_EPSILON
            and self.physics.last_sync_time > 0.0
            and now - self.physics.last_sync_time <= MOVEMENT_RUBBER_BAND_WINDOW_SECONDS
        )
        self.physics.sync_repeat_count = self.physics.sync_repeat_count + 1 if rubber_band_sync else 0
        self.physics.last_sync_time = now
        rubber_band_detected = self.physics.sync_repeat_count >= MOVEMENT_RUBBER_BAND_MIN_SYNCS
        self.physics.last_position = position
        # #region agent log
        if self.task is not None and (material_correction or rubber_band_sync):
            try:
                world = getattr(client, "world", None)
                def _blk(bx: float, by: float, bz: float) -> str | None:
                    info = world.get_block_info(math.floor(bx), math.floor(by), math.floor(bz)) if world is not None else None
                    return None if info is None else getattr(info, "name", None)
                col = {str(dy_): _blk(position[0], position[1] + dy_, position[2]) for dy_ in (-1, 0, 1)}
                with open("/Users/wuzhixiang/mccl/.cursor/debug-f57644.log", "a") as _fp:
                    _fp.write(json.dumps({"sessionId": "f57644", "runId": "descent", "hypothesisId": "H_H", "timestamp": int(time.time() * 1000), "location": "botc/minecraft.py:note_server_position", "message": "server correction", "data": {"task": self.task, "sync_pos": [round(v, 3) for v in position], "previous": None if previous is None else [round(v, 3) for v in previous], "correction": round(correction, 4), "material": material_correction, "repeats": self.physics.sync_repeat_count, "ground_y": ground_y, "blocks_at_sync": col, "recent_moves": list(_AGENT_SENT_MOVES)}}, default=str) + "\n")
            except Exception:
                pass
        # #endregion
        if material_correction:
            self.physics.pause_until = now + MOVEMENT_SYNC_PAUSE_SECONDS
            self.path_state.reset()
            self.physics.reset_navigation()
        elif rubber_band_detected:
            pause = min(
                MOVEMENT_RUBBER_BAND_MAX_PAUSE_SECONDS,
                MOVEMENT_SYNC_PAUSE_SECONDS * self.physics.sync_repeat_count,
            )
            self.physics.pause_until = max(self.physics.pause_until, now + pause)
            self.path_state.reset()
            self.physics.reset_navigation()
            LOGGER.info(
                "server keeps rejecting movement (rubber-band) position=%s repeats=%d pausing=%.2fs",
                position,
                self.physics.sync_repeat_count,
                pause,
            )
        self.physics.on_ground = ground_y is not None and abs(position[1] - float(ground_y)) <= 0.08
        if self.physics.on_ground:
            self.physics.vy = 0.0
        self._audit_movement_decision(
            client,
            "server_sync",
            position=position,
            previous=previous,
            correction=correction,
            material_correction=material_correction,
            sync_repeats=self.physics.sync_repeat_count,
            rubber_band=rubber_band_detected,
            grounded=self.physics.on_ground,
        )
        LOGGER.debug(
            "server position sync previous=%s position=%s grounded=%s sync_repeats=%d",
            previous,
            position,
            self.physics.on_ground,
            self.physics.sync_repeat_count,
        )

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
                follow_distance = None if client.position is None else entity.distance_to(client.position)
                self._audit_movement_decision(
                    client,
                    "follow_target_resolved",
                    target=getattr(entity, "position", None),
                    target_entity_id=self.target_entity_id,
                    target_name=getattr(entity, "name", ""),
                    distance=follow_distance,
                    stop_distance=self.stop_distance,
                )
                self._debug_log(
                    "follow_entity resolved id=%s pos=%s bot_pos=%s distance=%s stop=%.2f",
                    self.target_entity_id,
                    getattr(entity, "position", None),
                    client.position,
                    format_optional_float(follow_distance),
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
                follow_distance = None if client.position is None else entity.distance_to(client.position)
                self._audit_movement_decision(
                    client,
                    "follow_target_resolved",
                    target=getattr(entity, "position", None),
                    target_entity_id=getattr(entity, "entity_id", None),
                    target_name=getattr(entity, "name", ""),
                    follow_player=self.follow_player,
                    distance=follow_distance,
                    stop_distance=self.stop_distance,
                )
                self._debug_log(
                    "follow resolved player=%s entity_id=%s name=%r pos=%s bot_pos=%s distance=%s stop=%.2f",
                    self.follow_player,
                    getattr(entity, "entity_id", None),
                    getattr(entity, "name", ""),
                    getattr(entity, "position", None),
                    client.position,
                    format_optional_float(follow_distance),
                    self.stop_distance,
                )
                self._path_step_towards(client, entity.position, self.stop_distance)
            else:
                self._debug_log("follow unresolved player=%s seen=%s", self.follow_player, entity_debug_summary(client))
                self._physics_idle_tick(client, "follow_player_missing")
            return
        self._physics_idle_tick(client, "idle")

    def _set_movement(self, task: str, target: tuple[float, float, float], *, stop: float, client: MinecraftClient | None = None) -> None:
        self.clear()
        self.task = task
        self.target = target
        self.stop_distance = max(0.1, float(stop))
        self.path_state.reset()
        self.physics.last_step_time = time.monotonic()
        if client is not None:
            self._audit_movement_decision(client, "task_set", target=target, stop_distance=self.stop_distance)

    def _set_combat(self, mode: str, ignore_text: str, *, client: MinecraftClient | None = None) -> None:
        self.clear()
        self.task = mode
        self.combat_mode = mode
        if mode == "dashca":
            options = parse_dashca_options(parse_args(ignore_text))
            self.ignore_names = set(options.ignored_names)
            self.dashca.configure(options)
            if client is not None:
                self._audit_dashca(client, "mode_start", options=options)
            return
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
            self._audit_movement_decision(client, "tick_no_packet", reason="physics_origin_unknown", target=target)
            return False
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= stop_distance:
            event = "arrival_clear" if clear_task_on_arrival and self.task in {"goto", "fly"} else "tick_no_packet"
            reason = "direct_arrival_clear" if event == "arrival_clear" else "within_stop_distance"
            self._audit_movement_decision(client, event, reason=reason, target=target, distance=distance, sent=False)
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
            predicted_distance, server_distance = self._target_debug_distances(client, target)
            self._audit_movement_decision(
                client,
                "tick_no_packet",
                reason="sync_pause",
                target=target,
                pause_remaining=self.physics.pause_until - now,
                predicted_distance=predicted_distance,
                server_distance=server_distance,
            )
            self._debug_log(
                "movement paused by server sync remaining=%.3fs predicted_distance=%s server_distance=%s target=%s",
                self.physics.pause_until - now,
                format_optional_float(predicted_distance),
                format_optional_float(server_distance),
                target,
            )
            self._physics_idle_tick(client, "sync_pause")
            return False
        origin = self.navigator.origin(client)
        if origin is None:
            self._audit_movement_decision(client, "tick_no_packet", reason="origin_unknown", target=target)
            self._debug_log("path step skipped: bot position unknown")
            return False
        pathfinder = BotAStarPathfinder(client)
        pathfinder_available = pathfinder.available()
        # Arrival is measured against the standable center of the goal block:
        # A* walks to block centers, so a raw target near a block edge (or
        # hovering above ground/water) is otherwise never within stop distance.
        arrival_target = target
        if pathfinder_available:
            goal_x, goal_z = math.floor(target[0]), math.floor(target[2])
            resolved_goal = pathfinder.nearest_stand_y(goal_x, math.floor(target[1]), goal_z)
            if resolved_goal is not None and (resolved_goal[0] != goal_x or resolved_goal[2] != goal_z):
                resolved_goal = None
            if resolved_goal is None:
                # No standable level anywhere near the requested y (e.g. a deep
                # underground or high mid-air coordinate). Terminate at the
                # walkable surface of the target column instead of wandering
                # downhill/uphill forever chasing an unreachable height.
                surface_y = pathfinder.surface_stand_y(goal_x, goal_z)
                if surface_y is not None:
                    resolved_goal = (goal_x, surface_y, goal_z)
            if resolved_goal is not None:
                arrival_target = center_feet(resolved_goal)
                if abs(arrival_target[1] - target[1]) > 5.0:
                    # Steer planning toward the reachable surrogate too, so A*
                    # and local recovery stop chasing the impossible y level.
                    target = arrival_target
        dx = arrival_target[0] - origin[0]
        dy = arrival_target[1] - origin[1]
        dz = arrival_target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance > MAX_SAFE_FOLLOW_DISTANCE or abs(dy) > MAX_SAFE_VERTICAL_DELTA:
            self._audit_movement_decision(client, "tick_no_packet", reason="unsafe_target", target=target, distance=distance, dy=dy)
            self._reset_navigation(f"target unsafe or too far distance={distance:.2f} dy={dy:.2f}")
            return False
        if distance <= stop_distance and self._arrival_is_stable(client, origin, arrival_target, stop_distance, clear_on_arrival):
            self._audit_movement_decision(client, "arrival_clear", target=target, distance=distance, clear_on_arrival=clear_on_arrival)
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
                pathfinder.physics_ground_y(origin[0], origin[1], origin[2]) if pathfinder_available else None,
            )
        if (
            pathfinder_available
            and distance <= 1.25
            and abs(dy) <= 0.6
            and pathfinder.movement_segment_clear(*origin, *arrival_target)
        ):
            self._audit_movement_decision(
                client,
                "fallback_selected",
                reason="local_precise_direct",
                target=arrival_target,
                distance=distance,
            )
            return self._physics_step_to(
                client,
                pathfinder,
                arrival_target,
                distance,
                0,
                (math.floor(arrival_target[0]), math.floor(arrival_target[1]), math.floor(arrival_target[2])),
            )
        if (
            self.task == "dashca"
            and pathfinder_available
            and distance <= DASHCA_DIRECT_MOVE_DISTANCE
            and abs(dy) <= 1.1
            and pathfinder.movement_segment_clear(*origin, *target)
        ):
            self._audit_movement_decision(client, "fallback_selected", reason="dashca_direct_clear", target=target, distance=distance)
            return self._physics_step_to(
                client,
                pathfinder,
                target,
                distance,
                0,
                (math.floor(target[0]), math.floor(target[1]), math.floor(target[2])),
            )

        self._audit_path_tick(client, target, origin, distance, pathfinder_available)
        waypoint = self._next_astar_waypoint(client, pathfinder, origin, target, stop_distance)
        if waypoint is None:
            if pathfinder_available:
                if self._target_outside_loaded_chunks(client, target):
                    self._audit_movement_decision(client, "fallback_selected", reason="target_outside_loaded_chunks", target=target, distance=distance)
                    self._debug_log(
                        "A* no path because target is outside loaded chunks; direct fallback target=%s chunks=%s",
                        target,
                        len(getattr(getattr(client, "world", None), "chunks", {})),
                    )
                    return self._step_towards(client, target, stop_distance)
                if distance > stop_distance and self._nearby_direct_fallback_clear(client, pathfinder, origin, target, distance):
                    self._audit_movement_decision(client, "fallback_selected", reason="nearby_direct_clear", target=target, distance=distance)
                    self._debug_log(
                        "A* no path for nearby clear target; direct fallback distance=%.2f target=%s",
                        distance,
                        target,
                    )
                    return self._step_towards(client, target, stop_distance)
                self._audit_movement_decision(
                    client,
                    "tick_no_packet",
                    reason="astar_no_path",
                    target=target,
                    start=(math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2])),
                    goal=(math.floor(target[0]), math.floor(target[1]), math.floor(target[2])),
                    distance=distance,
                    chunks=len(getattr(getattr(client, "world", None), "chunks", {})),
                )
                self._reset_navigation(
                    "A* no path start=%s target=%s chunks=%s",
                    (math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2])),
                    (math.floor(target[0]), math.floor(target[1]), math.floor(target[2])),
                    len(getattr(getattr(client, "world", None), "chunks", {})),
                )
                self._physics_idle_tick(client, "astar_no_path")
                return False
            self._audit_movement_decision(client, "fallback_selected", reason="astar_unavailable", target=target, distance=distance)
            self._debug_log("A* unavailable; direct fallback world=%s", getattr(client, "world", None) is not None)
            return self._step_towards(client, target, stop_distance)
        wx, wy, wz = waypoint
        step_dx = wx - origin[0]
        step_dy = wy - origin[1]
        step_dz = wz - origin[2]
        step_distance = max(0.001, math.sqrt(step_dx * step_dx + step_dy * step_dy + step_dz * step_dz))
        if abs(step_dx) > 1.8 or abs(step_dz) > 1.8 or step_dy > 1.2 or step_dy < -4.2:
            self._audit_movement_decision(client, "tick_no_packet", reason="waypoint_anomaly", target=target, waypoint=waypoint, delta=(step_dx, step_dy, step_dz))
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
                self._audit_movement_decision(client, "tick_no_packet", reason="movement_stuck", target=target, waypoint=waypoint, distance=step_distance, previous_distance=self.physics.progress_distance)
                self._reset_navigation(
                    "movement stuck progress_key=%s distance=%.2f previous=%.2f",
                    progress_key,
                    step_distance,
                    self.physics.progress_distance or -1.0,
                )
                return False

        use_physics = pathfinder.available() and (self.physics_enabled or self.task in {"goto", "dashca", "follow", "follow_entity", "pve"})

        self._debug_log(
            "path step task=%s target=%s waypoint=%s distance=%.2f step_distance=%.2f path_len=%d physics=%s chunks=%s progress_key=%s progress_distance=%s",
            self.task,
            target,
            waypoint,
            distance,
            step_distance,
            len(self.path_state.path),
            use_physics,
            len(getattr(getattr(client, "world", None), "chunks", {})),
            progress_key,
            format_optional_float(self.physics.progress_distance),
        )
        self._audit_movement_decision(
            client,
            "path_waypoint_selected",
            target=target,
            waypoint=waypoint,
            distance=distance,
            step_distance=step_distance,
            path_len=len(self.path_state.path),
            use_physics=use_physics,
            progress_key=progress_key,
        )
        if use_physics:
            return self._physics_step_to(client, pathfinder, waypoint, step_distance, len(self.path_state.path), progress_key)
        return self._step_towards(client, waypoint, ASTAR_WAYPOINT_STOP_DISTANCE, clear_task_on_arrival=False)

    def _audit_path_tick(
        self,
        client: MinecraftClient,
        target: tuple[float, float, float],
        origin: tuple[float, float, float],
        distance: float,
        pathfinder_available: bool,
    ) -> None:
        if not self._debug_enabled() and not env_flag_enabled(MOVEMENT_AUDIT_ENV) and not env_flag_enabled(AUDIT_ALL_ENV):
            return
        self._audit_movement_decision(
            client,
            "path_tick",
            target=target,
            origin=origin,
            distance=distance,
            pathfinder_available=pathfinder_available,
            path_len=len(self.path_state.path),
            path_target=self.path_state.target,
            progress_key=self.physics.progress_key,
            progress_distance=self.physics.progress_distance,
            terrain_step_target=self.physics.terrain_step_target,
            terrain_step_phase=self.physics.terrain_step_phase,
            blocked_ticks=self.physics.blocked_ticks,
            no_progress_ticks=self.physics.no_progress_ticks,
        )

    def _dashca_path_step_towards(self, client: MinecraftClient, target: tuple[float, float, float]) -> bool:
        """Follow DashCA routes like mcclientmod: path points plus absolute move packets."""

        now = time.monotonic()
        if now < self.physics.pause_until:
            self._audit_movement_decision(
                client,
                "tick_no_packet",
                reason="dashca_sync_pause",
                target=target,
                pause_remaining=self.physics.pause_until - now,
            )
            return False
        origin = self.navigator.origin(client)
        if origin is None:
            self._audit_movement_decision(client, "tick_no_packet", reason="dashca_origin_unknown", target=target)
            return False

        target_distance = distance_3d(origin, target)
        if target_distance <= DASHCA_WAYPOINT_REACHED_DISTANCE:
            self.path_state.reset()
            self.physics.reset_navigation()
            self._audit_movement_decision(client, "arrival_clear", reason="dashca_exact_arrival", target=target, distance=target_distance)
            return True

        pathfinder = BotAStarPathfinder(client)
        waypoint = self._dashca_next_route_waypoint(client, pathfinder, origin, target)
        if waypoint is None:
            if not self._dashca_route_clear(client, pathfinder, origin, target):
                self._audit_movement_decision(
                    client,
                    "tick_no_packet",
                    reason="dashca_no_route",
                    target=target,
                    distance=target_distance,
                )
                self._reset_navigation("dashca no route target=%s", target)
                return False
            waypoint = target

        dx = waypoint[0] - origin[0]
        dy = waypoint[1] - origin[1]
        dz = waypoint[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= 1e-6:
            self._dashca_pop_current_waypoint()
            return True

        packet_step = min(DASHCA_SERVER_SAFE_PACKET_STEP, max(0.25, float(self.dashca.options.speed)))
        step_distance = min(distance, packet_step)
        next_position = (
            origin[0] + dx / distance * step_distance,
            origin[1] + dy / distance * step_distance,
            origin[2] + dz / distance * step_distance,
        )
        if not self._dashca_route_clear(client, pathfinder, origin, next_position):
            self._audit_movement_decision(
                client,
                "tick_no_packet",
                reason="dashca_route_blocked",
                target=target,
                waypoint=waypoint,
                next=next_position,
                distance=distance,
            )
            self._reset_navigation("dashca route blocked waypoint=%s", waypoint)
            return False

        yaw, pitch = yaw_pitch_to_position(origin, waypoint)
        on_ground = abs(next_position[1] - origin[1]) < 0.001
        sent = self._safe_move_and_look(
            client,
            next_position[0],
            next_position[1],
            next_position[2],
            yaw,
            pitch,
            on_ground=on_ground,
            max_horizontal=DASHCA_SERVER_SAFE_PACKET_STEP + 0.01,
            max_vertical=4.25,
        )
        if sent and step_distance + 0.001 >= distance:
            self._dashca_pop_current_waypoint()
        self._audit_movement_decision(
            client,
            "dashca_packet_step" if sent else "tick_no_packet",
            target=target,
            waypoint=waypoint,
            requested=next_position,
            step_distance=step_distance,
            waypoint_distance=distance,
            target_distance=target_distance,
            sent=sent,
        )
        return sent

    def _dashca_next_route_waypoint(
        self,
        client: MinecraftClient,
        pathfinder: BotAStarPathfinder,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
    ) -> tuple[float, float, float] | None:
        if not pathfinder.available():
            return target
        start = (math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2]))
        goal = (math.floor(target[0]), math.floor(target[1]), math.floor(target[2]))
        now = time.monotonic()
        if self.path_state.target != goal or now - self.path_state.planned_at > DASHCA_PATH_REPLAN_SECONDS or not self.path_state.path:
            self.path_state.target = goal
            self.path_state.planned_at = now
            self.path_state.path = pathfinder.find_path(start, goal, goal_tolerance=0)
            self._debug_log(
                "DashCA route planned start=%s goal=%s path_len=%d chunks=%d",
                start,
                goal,
                len(self.path_state.path),
                len(getattr(pathfinder.world, "chunks", {})),
            )

        while self.path_state.path:
            wx, wy, wz = self.path_state.path[0]
            waypoint = (wx + 0.5, float(wy), wz + 0.5)
            # DashCA must not pop lower stair waypoints from horizontal proximity alone.
            if distance_3d(origin, waypoint) <= DASHCA_WAYPOINT_REACHED_DISTANCE:
                self.path_state.path.pop(0)
                continue
            return waypoint
        return None

    def _dashca_pop_current_waypoint(self) -> None:
        if self.path_state.path:
            self.path_state.path.pop(0)

    def _dashca_route_clear(
        self,
        client: MinecraftClient,
        pathfinder: BotAStarPathfinder,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
    ) -> bool:
        if not pathfinder.available():
            return True
        distance = distance_3d(origin, target)
        steps = max(1, math.ceil(distance / DASHCA_ROUTE_SAMPLE_DISTANCE))
        for index in range(1, steps + 1):
            t = index / steps
            x = origin[0] + (target[0] - origin[0]) * t
            y = origin[1] + (target[1] - origin[1]) * t
            z = origin[2] + (target[2] - origin[2]) * t
            if not pathfinder.physics_clear_at(x, y, z):
                self._audit_movement_decision(
                    client,
                    "fallback_rejected",
                    reason="dashca_body_blocked",
                    target=target,
                    sample=(x, y, z),
                    sample_index=index,
                    samples=steps,
                )
                return False
        return True

    def _target_outside_loaded_chunks(self, client: MinecraftClient, target: tuple[float, float, float]) -> bool:
        return self.navigator.target_outside_loaded_chunks(client, target)

    def _nearby_direct_fallback_clear(
        self,
        client: MinecraftClient,
        pathfinder: BotAStarPathfinder,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        distance: float,
    ) -> bool:
        if distance > MAX_DIRECT_NO_PATH_FALLBACK_DISTANCE or abs(target[1] - origin[1]) > 0.75:
            self._audit_movement_decision(
                client,
                "fallback_rejected",
                reason="nearby_direct_limits",
                target=target,
                distance=distance,
                vertical_delta=target[1] - origin[1],
            )
            return False
        if not pathfinder.available():
            self._audit_movement_decision(client, "fallback_rejected", reason="pathfinder_unavailable", target=target, distance=distance)
            return False
        if pathfinder.movement_segment_clear(*origin, *target):
            return True
        clear = self._same_level_direct_lane_clear(client, origin, target)
        if not clear:
            self._audit_movement_decision(client, "fallback_rejected", reason="nearby_direct_blocked", target=target, distance=distance)
        return clear

    def _same_level_direct_lane_clear(
        self,
        client: MinecraftClient,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
    ) -> bool:
        if abs(target[1] - origin[1]) > 0.75:
            return False
        world = getattr(client, "world", None)
        if world is None:
            return False
        dx = target[0] - origin[0]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dz * dz)
        if distance <= 1e-6:
            return True
        steps = max(1, math.ceil(distance / 0.20))
        y = math.floor(origin[1])
        for index in range(1, steps + 1):
            t = index / steps
            x = math.floor(origin[0] + dx * t)
            z = math.floor(origin[2] + dz * t)
            for yy in (y, y + 1):
                info = world.get_block_info(x, yy, z) if hasattr(world, "get_block_info") else None
                if info is not None and not is_passable_name(getattr(info, "name", None)):
                    self._audit_movement_decision(
                        client,
                        "fallback_rejected",
                        reason="known_body_block",
                        target=target,
                        block=(x, yy, z),
                        block_name=getattr(info, "name", None),
                    )
                    self._debug_log("direct fallback blocked by known body block pos=(%s,%s,%s) name=%s", x, yy, z, getattr(info, "name", None))
                    return False
        return True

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
        pathfinder: BotAStarPathfinder,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        stop_distance: float,
    ) -> tuple[float, float, float] | None:
        if not pathfinder.available():
            self._debug_log("A* unavailable: world=%s chunks=%s", pathfinder.world is not None, len(getattr(pathfinder.world, "chunks", {})))
            return None
        start = (math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2]))
        goal = (math.floor(target[0]), math.floor(target[1]), math.floor(target[2]))
        now = time.monotonic()
        goal_tolerance = 2 if stop_distance >= 2.0 else 0
        replan_seconds = self._path_replan_seconds()
        if self.path_state.target != goal or now - self.path_state.planned_at > replan_seconds or not self.path_state.path:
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
            vertical_threshold = 0.12 if float(wy) < origin[1] - 0.08 else 0.45
            vertical_close = abs(origin[1] - float(wy)) < vertical_threshold
            if horizontal_sq < 0.18 and vertical_close:
                self._debug_log("A* pop waypoint=%s horizontal_sq=%.3f vertical_close=%s", path[0], horizontal_sq, vertical_close)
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
        if can_snap_to_target and float(target_stand_y) > py + 0.15:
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
            self._audit_movement_decision(client, "tick_no_packet", reason="direct_origin_unknown", target=target)
            return False
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= 1e-6:
            self._audit_movement_decision(client, "tick_no_packet", reason="direct_distance_zero", target=target, distance=distance)
            return True
        speed = self._movement_step_budget(self.fly_speed if fly else self.walk_speed)
        if speed <= 0.0:
            predicted_distance, server_distance = self._target_debug_distances(client, target)
            self._audit_movement_decision(
                client,
                "tick_no_packet",
                reason="budget_empty",
                target=target,
                predicted_distance=predicted_distance,
                server_distance=server_distance,
            )
            self._debug_log(
                "direct step budget empty target=%s predicted_distance=%s server_distance=%s",
                target,
                format_optional_float(predicted_distance),
                format_optional_float(server_distance),
            )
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
            self._audit_movement_decision(client, "tick_no_packet", reason="physics_distance_zero", target=target, waypoint=waypoint)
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

        # In water there is no ground support to jump from: float with buoyancy
        # (unless the target is clearly below us) so the bot swims near the
        # surface, above underwater banks, instead of scraping along them.
        swimming = False
        # Keep buoyancy while already ascending (vy > 0): cutting it the moment
        # the waypoint dips below eye level makes the bot bob at the surface
        # forever instead of finishing a climb out of the water.
        if pathfinder.world is not None and (ty > py - 0.4 or self.physics.vy > 0.0):
            feet_info = pathfinder.world.get_block_info(math.floor(px), math.floor(py), math.floor(pz))
            feet_name = "" if feet_info is None else (getattr(feet_info, "name", "") or "")
            if "water" in feet_name:
                swimming = True
                self.physics.vy = min(self.physics.vy + 0.08, 0.24)
                self.physics.on_ground = False
                grounded = False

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
            # Buoyancy already balances gravity while swimming; applying the
            # airborne gravity decay on top cancels the upward motion out.
            if not swimming:
                self.physics.vy = (self.physics.vy - 0.08) * 0.98
        else:
            next_y = py

        # Scan for the landing floor from the current height, not the projected
        # one: a fast fall can project below a standable level (e.g. a water
        # surface) and tunnel straight through it into solid ground.
        landing_y = pathfinder.physics_ground_y(px, max(py, next_y), pz)
        if landing_y is not None and next_y <= float(landing_y):
            next_y = float(landing_y)
            self.physics.vy = 0.0
            self.physics.on_ground = True
            grounded = True

        step_budget = self._movement_step_budget(self.walk_speed)
        if step_budget <= 0.0:
            self._audit_movement_decision(client, "tick_no_packet", reason="physics_budget_empty", target=target, waypoint=waypoint)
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
            if target_is_lower and next_ground_y is not None and float(next_ground_y) < py - 0.08:
                self.physics.vy = min(self.physics.vy, -0.08)
                self.physics.on_ground = False
                grounded = False
            if next_ground_y is None or (not target_is_lower and float(next_ground_y) < py - 0.55):
                self.physics.blocked_ticks += 1
                self._audit_movement_decision(
                    client,
                    "tick_no_packet",
                    reason="physics_unsupported_step",
                    target=target,
                    waypoint=waypoint,
                    next=(next_x, next_y, next_z),
                    next_ground_y=next_ground_y,
                    blocked_ticks=self.physics.blocked_ticks,
                )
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
            if swimming:
                # Pressed against a bank: climb toward the ledge, carrying the
                # horizontal step whenever the raised segment is clear so the
                # bot exits the water instead of bobbing in place (the vy > 0
                # buoyancy carry-over above keeps the ascent going next tick).
                for rise in (0.5, 0.42, 0.3, 0.16, 0.08):
                    ny = py + rise
                    if not pathfinder.physics_clear_at(px, ny, pz):
                        continue
                    if pathfinder.movement_segment_clear(px, ny, pz, next_x, ny, next_z):
                        cx, cz = next_x, next_z
                    else:
                        cx, cz = px, pz
                    self.physics.vy = max(self.physics.vy, 0.16)
                    self.physics.blocked_ticks = 0
                    self.physics.no_progress_ticks = 0
                    self._debug_log("swim climb out rise=%.2f next=(%.2f,%.2f,%.2f)", rise, cx, ny, cz)
                    sent = self._safe_move_and_look(client, cx, ny, cz, yaw, current_pitch, on_ground=False)
                    return sent
            if not grounded and pathfinder.physics_clear_at(px, next_y, pz):
                next_x = px
                next_z = pz
                moved_horizontally = 0.0
                if abs(next_y - py) > 0.02:
                    self.physics.no_progress_ticks = 0
                else:
                    self.physics.no_progress_ticks += 1
                if self.physics.no_progress_ticks >= 8:
                    self._audit_movement_decision(
                        client,
                        "tick_no_packet",
                        reason="jump_blocked_no_progress",
                        target=target,
                        waypoint=waypoint,
                        no_progress_ticks=self.physics.no_progress_ticks,
                    )
                    self._reset_navigation("jump blocked no_progress=%d", self.physics.no_progress_ticks)
                    return False
            else:
                # A diagonal step can clip a block corner even when both
                # endpoints are clear. Slide along one axis instead of freezing:
                # otherwise the same blocked step replays forever because no
                # packet is ever sent and the origin never changes.
                slide = None
                dx_step = next_x - px
                dz_step = next_z - pz
                if moved_horizontally > 1e-9 and abs(dx_step) > 1e-9 and abs(dz_step) > 1e-9:
                    candidates = [(px + dx_step, pz), (px, pz + dz_step)]
                    if abs(dz_step) > abs(dx_step):
                        candidates.reverse()
                    for slide_x, slide_z in candidates:
                        if pathfinder.movement_segment_clear(px, py, pz, slide_x, next_y, slide_z):
                            slide = (slide_x, slide_z)
                            break
                if slide is not None:
                    next_x, next_z = slide
                    self.physics.blocked_ticks = 0
                    self.physics.no_progress_ticks = 0
                    self._debug_log(
                        "physics collision slide next=(%.2f,%.2f,%.2f) grounded=%s",
                        next_x,
                        next_y,
                        next_z,
                        grounded,
                    )
                else:
                    self.physics.blocked_ticks += 1
                    self._audit_movement_decision(
                        client,
                        "tick_no_packet",
                        reason="physics_collision_blocked",
                        target=target,
                        waypoint=waypoint,
                        next=(next_x, next_y, next_z),
                        grounded=grounded,
                        blocked_ticks=self.physics.blocked_ticks,
                    )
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
                    self._audit_movement_decision(
                        client,
                        "tick_no_packet",
                        reason="physics_no_progress",
                        target=target,
                        waypoint=waypoint,
                        no_progress_ticks=self.physics.no_progress_ticks,
                    )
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
        if not (self.physics_enabled or self.task in {"goto", "dashca", "follow", "follow_entity", "pve"}):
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
            self._audit_movement_decision(client, "tick_no_packet", reason="safe_move_origin_unknown")
            return False
        dx, dy, dz = x - origin[0], y - origin[1], z - origin[2]
        horizontal = math.sqrt(dx * dx + dz * dz)
        if horizontal > max_horizontal or abs(dy) > max_vertical:
            self._audit_movement_decision(
                client,
                "safe_move_blocked",
                reason="single_step_too_large",
                requested=(x, y, z),
                delta=(dx, dy, dz),
                horizontal=horizontal,
                max_horizontal=max_horizontal,
                max_vertical=max_vertical,
            )
            LOGGER.debug("movement blocked: single step too large dx=%.2f dy=%.2f dz=%.2f", dx, dy, dz)
            return False

        movement = self._pymc_movement(client)
        if not movement.send_step(
            x,
            y,
            z,
            yaw,
            pitch,
            on_ground=on_ground,
            max_horizontal=max_horizontal,
            max_vertical=max_vertical,
        ):
            return False
        # #region agent log
        _AGENT_SENT_MOVES.append({"t": round(time.monotonic(), 3), "pos": (round(x, 3), round(y, 3), round(z, 3)), "on_ground": on_ground, "vy": round(self.physics.vy, 3)})
        if len(_AGENT_SENT_MOVES) > 14:
            del _AGENT_SENT_MOVES[: len(_AGENT_SENT_MOVES) - 14]
        # #endregion
        self._audit_movement_decision(
            client,
            "packet_requested",
            requested=(x, y, z),
            yaw=yaw,
            pitch=pitch,
            on_ground=on_ground,
            delta=(dx, dy, dz),
        )
        return True

    def _movement_step_budget(self, configured_speed: float) -> float:
        return self.navigator.step_budget(self.physics, configured_speed, tick_seconds=MOVEMENT_TICK_SECONDS)

    def _path_replan_seconds(self) -> float:
        if self.task == "dashca":
            return DASHCA_PATH_REPLAN_SECONDS
        if self.task in {"follow", "follow_entity"}:
            return FOLLOW_PATH_REPLAN_SECONDS
        return PATH_REPLAN_SECONDS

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
        target = self._debug_target_position(client)
        predicted_distance, server_distance = (
            self._target_debug_distances(client, target)
            if target is not None
            else (None, None)
        )
        LOGGER.info(
            "movement debug task=%s bot_pos=%s server_pos=%s target=%s predicted_distance=%s server_distance=%s follow_player=%s follow_entity=%s stop=%.2f path_len=%d path_target=%s physics=%s ground=%s vy=%.2f chunks=%s entities=%s",
            self.task,
            client.position,
            getattr(client, "server_position", None),
            target,
            format_optional_float(predicted_distance),
            format_optional_float(server_distance),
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

    def _debug_target_position(self, client: MinecraftClient) -> tuple[float, float, float] | None:
        if self.task in {"goto", "fly"}:
            return self.target
        if self.task == "follow_entity" and self.target_entity_id is not None:
            entity = entity_by_id(client, self.target_entity_id)
            return None if entity is None else getattr(entity, "position", None)
        if self.task == "follow" and self.follow_player:
            entity = entity_by_name(client, self.follow_player)
            return None if entity is None else getattr(entity, "position", None)
        return None

    @staticmethod
    def _distance_to_position(
        origin: tuple[float, float, float] | None,
        target: tuple[float, float, float] | None,
    ) -> float | None:
        if origin is None or target is None:
            return None
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        dz = target[2] - origin[2]
        return math.sqrt(dx * dx + dy * dy + dz * dz)

    def _target_debug_distances(
        self,
        client: MinecraftClient,
        target: tuple[float, float, float] | None,
    ) -> tuple[float | None, float | None]:
        predicted = self._distance_to_position(getattr(client, "position", None), target)
        server = self._distance_to_position(getattr(client, "server_position", None), target)
        return predicted, server

    def _audit_movement_decision(self, client: MinecraftClient, event: str, **data: Any) -> None:
        target = data.pop("target", None)
        if target is None:
            target = self._debug_target_position(client)
        audit_now = time.monotonic()
        if event in {"tick_no_packet", "fallback_rejected"}:
            audit_key = (event, data.get("reason"), repr(target), len(self.path_state.path), self.path_state.target)
            if audit_key == self._last_audit_key and audit_now - self._last_audit_time < 0.25:
                return
            self._last_audit_key = audit_key
            self._last_audit_time = audit_now
        else:
            self._last_audit_key = None
            self._last_audit_time = 0.0
        predicted_distance, server_distance = self._target_debug_distances(client, target)
        world = getattr(client, "world", None)
        chunks = getattr(world, "chunks", None)
        try:
            pathfinder_available = BotAStarPathfinder(client).available()
        except Exception:
            pathfinder_available = False
        record: dict[str, Any] = {
            "event": event,
            "run_id": MOVEMENT_DECISION_RUN_ID,
            "time": time.time(),
            "monotonic": audit_now,
            "task": self.task,
            "target": target,
            "origin": self.navigator.origin(client),
            "server_position": getattr(client, "server_position", None),
            "client_position": getattr(client, "position", None),
            "client_rotation": getattr(client, "rotation", None),
            "client_entity_id": getattr(client, "entity_id", None),
            "client_username": getattr(client, "username", None),
            "stop_distance": self.stop_distance,
            "predicted_distance": predicted_distance,
            "server_distance": server_distance,
            "path_len": len(self.path_state.path),
            "path_target": self.path_state.target,
            "pathfinder_available": pathfinder_available,
            "chunks": None if chunks is None else len(chunks),
            "physics_enabled": self.physics_enabled,
            "on_ground": self.physics.on_ground,
            "vy": self.physics.vy,
        }
        record.update(data)
        write_movement_decision(record)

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
        if self.combat_mode == "dashca":
            self._tick_dashca(client)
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
            target = nearest_non_player_entity(client, origin, max_distance=32.0, version=self.minecraft_version)
        if target is None:
            self._audit_movement_decision(
                client,
                "tick_no_packet",
                reason="pve_no_target",
                origin=origin,
                entity_summary=entity_debug_summary(client),
            )
            self._debug_log("pve no target origin=%s entities=%s", origin, entity_debug_summary(client))
            return
        target_distance = target.distance_to(origin)
        target_vertical_delta = abs(float(target.position[1]) - float(origin[1]))
        self._audit_movement_decision(
            client,
            "pve_target_selected",
            target=target.position,
            target_entity_id=getattr(target, "entity_id", None),
            target_name=getattr(target, "name", ""),
            target_type=getattr(target, "type_name", getattr(target, "entity_type", None)),
            distance=target_distance,
            vertical_delta=target_vertical_delta,
            attack_distance=PVE_ATTACK_DISTANCE,
            approach_stop=PVE_APPROACH_STOP_DISTANCE,
        )
        self._debug_log(
            "pve target id=%s name=%r type=%s pos=%s distance=%.2f dy=%.2f attack_dist=%.2f stop=%.2f",
            getattr(target, "entity_id", None),
            getattr(target, "name", ""),
            getattr(target, "type_name", getattr(target, "entity_type", None)),
            target.position,
            target_distance,
            target_vertical_delta,
            PVE_ATTACK_DISTANCE,
            PVE_APPROACH_STOP_DISTANCE,
        )
        if target_distance > PVE_ATTACK_DISTANCE or target_vertical_delta > PVE_MAX_ATTACK_VERTICAL_DELTA:
            self._audit_movement_decision(
                client,
                "pve_approach_requested",
                target=target.position,
                target_entity_id=getattr(target, "entity_id", None),
                distance=target_distance,
                vertical_delta=target_vertical_delta,
            )
            self._path_step_towards(client, target.position, PVE_APPROACH_STOP_DISTANCE)
            return
        yaw, pitch = yaw_pitch_to_position(origin, target.position)
        client.look(yaw, pitch)
        attacked = self._attack_entity(client, target.entity_id)
        self._audit_movement_decision(
            client,
            "pve_attack_sent" if attacked else "tick_no_packet",
            reason=None if attacked else "pve_attack_cooldown",
            target=target.position,
            target_entity_id=getattr(target, "entity_id", None),
            distance=target_distance,
            vertical_delta=target_vertical_delta,
            yaw=yaw,
            pitch=pitch,
        )
        self._debug_log("pve attack %s id=%s distance=%.2f dy=%.2f yaw=%.1f pitch=%.1f", "sent" if attacked else "cooldown", target.entity_id, target_distance, target_vertical_delta, yaw, pitch)

    def _attack_entity(self, client: MinecraftClient, entity_id: int, *, cooldown: float = ATTACK_COOLDOWN_SECONDS) -> bool:
        now = time.monotonic()
        if now - self.last_attack < cooldown:
            return False
        self.last_attack = now
        client.attack(entity_id)
        return True

    def _tick_java_combat(self, client: MinecraftClient, origin: tuple[float, float, float]) -> bool:
        if os.environ.get(ENABLE_JAVA_COMBAT_ENV, "").lower() not in {"1", "true", "yes", "on"}:
            return False
        action = get_compute_bridge().next_combat_action(client, mode=self.combat_mode or "pve", aggressive=self.combat_mode == "cpvp")
        if action is None or action.kind == "none":
            return False
        self._debug_log("java combat action kind=%s entity=%s target=%s reason=%s", action.kind, action.entity_id, action.target, action.reason)
        if action.kind == "attack_entity" and action.entity_id >= 0:
            target = entity_by_id(client, action.entity_id)
            if self.combat_mode == "pve" and not is_pve_attackable_entity(target, version=self.minecraft_version):
                self._debug_log("ignored java pve invalid attack target entity=%s", action.entity_id)
                return False
            self._attack_entity(client, action.entity_id)
            return True
        if action.kind == "move_to" and action.target is not None:
            self._path_step_towards(client, action.target, 3.0)
            return True
        return False

    def _tick_dashca(self, client: MinecraftClient) -> None:
        item_ids = item_ids_for_version(self.minecraft_version)
        action = self.dashca.next_action(client)
        self._audit_dashca(client, "action_selected", action=action)
        if action.kind == "none":
            self._note_dashca_no_progress(client, action, reason=action.reason)
            return
        if action.kind == "attack_entity" and action.entity_id is not None:
            if self._attack_entity(client, int(action.entity_id), cooldown=DASHCA_ATTACK_COOLDOWN_SECONDS):
                self._note_dashca_progress()
                self._audit_dashca(client, "action_sent", action=action)
            else:
                self._note_dashca_no_progress(client, action, reason="attack_cooldown")
                self._audit_dashca(client, "action_skipped", action=action, reason="attack_cooldown")
            return
        if action.kind == "move_to" and action.position is not None:
            sent = self._dashca_path_step_towards(client, action.position)
            if sent:
                self._note_dashca_progress()
            else:
                self._note_dashca_no_progress(client, action, reason="move_no_progress")
            self._audit_dashca(client, "move_requested", action=action)
            return
        if action.kind == "place_crystal" and action.block is not None:
            if self._dashca_place_crystal(client, action.block):
                self._note_dashca_progress()
                self._audit_dashca(client, "action_sent", action=action)
            else:
                self._note_dashca_no_progress(client, action, reason="place_crystal_failed")
            return
        if action.kind == "place_anchor" and action.block is not None:
            if self._dashca_place_block(client, action.block, item_ids.respawn_anchor):
                self._note_dashca_progress()
                self._audit_dashca(client, "action_sent", action=action)
            else:
                self.dashca.reset()
                self._note_dashca_no_progress(client, action, reason="place_anchor_failed")
            return
        if action.kind == "charge_anchor" and action.block is not None:
            if self._dashca_place_block(client, action.block, item_ids.glowstone):
                self._note_dashca_progress()
                self._audit_dashca(client, "action_sent", action=action)
            else:
                self.dashca.reset()
                self._note_dashca_no_progress(client, action, reason="charge_anchor_failed")
            return
        if action.kind == "detonate_anchor" and action.block is not None:
            x, y, z = action.block
            if client.position is not None:
                yaw, pitch = yaw_pitch_to_position(client.position, (x + 0.5, y + 0.5, z + 0.5))
                client.look(yaw, pitch)
            if not self._dashca_select_anchor_detonator(client):
                self._audit_dashca(client, "action_skipped", reason="missing_anchor_detonator", block=action.block)
                self.dashca.reset()
                self._note_dashca_no_progress(client, action, reason="missing_anchor_detonator")
                return
            client.use_block(x, y, z, face=1)
            self._note_dashca_progress()
            self._audit_dashca(client, "action_sent", action=action)
            return

    def _note_dashca_progress(self) -> None:
        self.dashca_stuck_signature = None
        self.dashca_stuck_ticks = 0

    def _note_dashca_no_progress(self, client: MinecraftClient, action: DashCaAction, *, reason: str) -> None:
        signature = (
            action.kind,
            reason,
            action.reason,
            action.entity_id,
            action.block,
            None if action.position is None else tuple(round(value, 2) for value in action.position),
        )
        if signature == self.dashca_stuck_signature:
            self.dashca_stuck_ticks += 1
        else:
            self.dashca_stuck_signature = signature
            self.dashca_stuck_ticks = 1
        if self.dashca_stuck_ticks >= DASHCA_STUCK_RECOVERY_TICKS:
            self._recover_dashca_stuck(client, action, reason=reason)

    def _recover_dashca_stuck(self, client: MinecraftClient, action: DashCaAction, *, reason: str) -> None:
        self._audit_dashca(
            client,
            "unstuck_reset",
            action=action,
            reason=reason,
            stuck_ticks=self.dashca_stuck_ticks,
            stuck_signature=self.dashca_stuck_signature,
        )
        self._reset_navigation("dashca stuck reason=%s action=%s", reason, action.kind)
        self.dashca.reset()
        self.dashca_stuck_signature = None
        self.dashca_stuck_ticks = 0

    def _dashca_place_crystal(self, client: MinecraftClient, block: tuple[int, int, int]) -> bool:
        item_ids = item_ids_for_version(self.minecraft_version)
        if not select_hotbar_item_id(client, item_ids.end_crystal):
            self._audit_dashca(client, "action_skipped", reason="missing_end_crystal", block=block)
            return False
        x, y, z = block
        look_target = (x + 0.5, y + 1.0, z + 0.5)
        if client.position is not None:
            yaw, pitch = yaw_pitch_to_position(client.position, look_target)
            client.look(yaw, pitch)
        client.use_block(x, y, z, face=1)
        return True

    def _dashca_place_block(self, client: MinecraftClient, block: tuple[int, int, int], item_id: int) -> bool:
        if not select_hotbar_item_id(client, item_id):
            self._audit_dashca(client, "action_skipped", reason="missing_item", block=block, item_id=item_id)
            return False
        x, y, z = block
        if client.position is not None:
            yaw, pitch = yaw_pitch_to_position(client.position, (x + 0.5, y + 0.5, z + 0.5))
            client.look(yaw, pitch)
        client.use_block(x, y, z, face=1)
        return True

    def _dashca_select_anchor_detonator(self, client: MinecraftClient) -> bool:
        item_ids = item_ids_for_version(self.minecraft_version)
        inventory = getattr(client, "inventory", None)
        if inventory is None:
            return False
        for hotbar_slot, slot in inventory.get_hotbar().items():
            if getattr(slot, "is_empty", True):
                continue
            item = getattr(slot, "item", None)
            if item is None or getattr(item, "count", 0) <= 0:
                continue
            if getattr(item, "item_id", None) == item_ids.glowstone:
                continue
            client.select_hotbar_slot(hotbar_slot)
            return True
        return False

    def _audit_dashca(self, client: MinecraftClient, event: str, **data: Any) -> None:
        action = data.pop("action", None)
        if isinstance(action, DashCaAction):
            data["action"] = {
                "kind": action.kind,
                "reason": action.reason,
                "entity_id": action.entity_id,
                "block": action.block,
                "position": action.position,
                "payload": action.payload,
                "expected_damage": action.expected_damage,
                "expected_self_damage": action.expected_self_damage,
                "cover_multiplier": action.cover_multiplier,
                "score": action.score,
                "target_id": None if action.target is None else getattr(action.target, "entity_id", None),
                "target_name": None if action.target is None else getattr(action.target, "name", ""),
            }
        record = {
            "ts": time.time(),
            "run_id": DASHCA_AUDIT_RUN_ID,
            "event": event,
            "task": self.task,
            "combat_mode": self.combat_mode,
            "phase": self.dashca.phase,
            "client_position": getattr(client, "position", None),
            "server_position": getattr(client, "server_position", None),
            **data,
        }
        write_dashca_audit(record)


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
    task_controller: BotTaskController | None = None
    structure_repository: StructureRepository | None = None
    structure_task: StructureBuildTask | None = None
    structure_reported_run_id: str = ""
    structure_navigation_key: tuple[object, ...] | None = None
    structure_audit_last_at: float = 0.0
    structure_audit_last_signature: tuple[object, ...] | None = None
    api_only: bool = False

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
            except TimeoutError as exc:
                self.ready = False
                self.last_error = f"{type(exc).__name__}: {exc}"
                LOGGER.warning("child bot %s session timed out; reconnecting: %s", self.name, exc)
                self._emit_owner_status(f"{self.name}: session timed out: {exc}")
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
            minecraft_version=self.config.minecraft_version,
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
            set_client_poll_timeout(client, min(self.config.poll_timeout, TASK_TICK_SECONDS))
            self.ready = True
            self.last_error = ""
            if self.task_controller is None:
                self.task_controller = BotTaskController(minecraft_version=self.config.minecraft_version)
            else:
                self.task_controller.reset_session_state()
            task_controller = self.task_controller
            if self.structure_task is not None and not self.structure_task.terminal:
                self.structure_task.reset_for_reconnect()
            self.structure_navigation_key = None
            client.on("position", lambda _packet: note_resolved_server_position(task_controller, client))
            register_death_handling(task_controller, client, f"child bot {self.name}")
            self._emit_owner_status(f"{self.name}: ready.")
            LOGGER.info("child bot %s entry flow complete", self.name)
            if task_controller.task is not None:
                LOGGER.info(
                    "child bot %s resuming task=%s combat_mode=%s after reconnect",
                    self.name,
                    task_controller.task,
                    task_controller.combat_mode,
                )
            scheduler = RuntimeTickScheduler()
            while not self.root_stop_event.is_set() and not self.stop_event.is_set():
                self._run_pending_actions(client, task_controller)
                now = time.monotonic()
                if scheduler.automation_due(now):
                    self._tick_automation(client)
                if scheduler.task_due(now):
                    if self.structure_task is not None and not self.structure_task.terminal:
                        self._tick_structure_task(client, task_controller)
                    else:
                        tick_task_controller(task_controller, client, f"child bot {self.name}")
                try:
                    client.poll()
                except TimeoutError:
                    pass
                except ProtocolError as exc:
                    LOGGER.warning("child bot %s protocol error while polling; reconnecting: %s", self.name, exc)
                    return
                self._run_pending_actions(client, task_controller)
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
        attempts = 0
        stable_since: float | None = None
        last_signature: tuple[Any, ...] | None = None
        while time.monotonic() < deadline and not self.root_stop_event.is_set() and not self.stop_event.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass
            if not has_clickable_menu_window(client):
                stable_since = None
                last_signature = None
                continue
            now = time.monotonic()
            signature = menu_slots_signature(client)
            if signature != last_signature or stable_since is None:
                last_signature = signature
                stable_since = now
                continue
            if now - stable_since < MENU_SLOT_STABLE_SECONDS and now + MENU_SLOT_STABLE_SECONDS < deadline:
                continue
            slot = choose_menu_slot(client.get_open_window_slots(), self.config.menu_slot)
            clicked_window = client.current_window_id
            client.click_menu_slot(slot)
            attempts += 1
            LOGGER.info("child bot %s clicked menu slot %s in window %s (attempt %d)", self.name, slot, clicked_window, attempts)
            self._pump_for(client, MENU_CLICK_VERIFY_SECONDS)
            if not has_clickable_menu_window(client) or client.current_window_id != clicked_window:
                return
            if attempts >= MENU_CLICK_MAX_ATTEMPTS:
                LOGGER.warning("child bot %s menu still open after %d click attempt(s); continuing anyway", self.name, attempts)
                return
            LOGGER.info("child bot %s menu window %s still open after click; retrying", self.name, client.current_window_id)
            stable_since = None
            last_signature = None
        if attempts == 0:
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

    def _tick_structure_task(self, client: MinecraftClient, task_controller: BotTaskController) -> None:
        task = self.structure_task
        if task is None or task.terminal:
            self.structure_navigation_key = None
            return

        def navigate(target: tuple[int, int, int], stop_distance: float) -> bool:
            navigation_key = (
                task.run_id,
                task.current_step_index,
                task.current_target,
                target,
                task.retries.get(task.steps[task.current_step_index].block_index, 0)
                if task.current_step_index < len(task.steps)
                else 0,
            )
            if self.structure_navigation_key != navigation_key:
                task_controller._reset_navigation(
                    "structure target changed step=%s block=%s stand=%s",
                    task.current_step_index,
                    task.current_target,
                    target,
                )
                self.structure_navigation_key = navigation_key
                self._audit_structure_task(
                    client,
                    task_controller,
                    "navigation_reset",
                    navigation_target=target,
                    stop_distance=stop_distance,
                )
            origin = task_controller.navigator.arrival_origin(client)
            centered = (target[0] + 0.5, float(target[1]), target[2] + 0.5)
            distance = None if origin is None else distance_3d(origin, centered)
            if distance is not None and distance <= stop_distance:
                self._audit_structure_task(
                    client,
                    task_controller,
                    "navigation_arrived",
                    navigation_target=target,
                    centered_target=centered,
                    arrival_origin=origin,
                    distance=distance,
                    stop_distance=stop_distance,
                )
                return True
            moved = task_controller._path_step_towards(client, centered, stop_distance, clear_on_arrival=False)
            self._audit_structure_task(
                client,
                task_controller,
                "navigation_step",
                navigation_target=target,
                centered_target=centered,
                arrival_origin=origin,
                distance=distance,
                stop_distance=stop_distance,
                movement_result=moved,
            )
            return False

        previous_status = task.status
        task.tick(client, navigate)
        now = time.monotonic()
        position = getattr(client, "position", None)
        server_position = getattr(client, "server_position", None)
        signature = (
            task.status,
            task.current_step_index,
            task.current_target,
            task.placement_stand,
            task.placement_look,
            task.placement_rule,
            task.placement_yaw,
            len(task.placed),
            len(task.blocked),
            None if position is None else tuple(round(value, 3) for value in position),
            None if server_position is None else tuple(round(value, 3) for value in server_position),
        )
        audit_due = (
            task.status != previous_status
            or task.terminal
            or now - self.structure_audit_last_at >= 1.0
            or (signature != self.structure_audit_last_signature and now - self.structure_audit_last_at >= 0.20)
        )
        if audit_due:
            self._audit_structure_task(
                client,
                task_controller,
                "task_tick",
                previous_status=previous_status,
                status_changed=task.status != previous_status,
            )
            self.structure_audit_last_at = now
            self.structure_audit_last_signature = signature
        if task.status != previous_status:
            LOGGER.info(
                "structure task state bot=%s run=%s %s->%s status=%s",
                self.name,
                task.run_id,
                previous_status,
                task.status,
                task.status_dict(),
            )
        if task.terminal and self.structure_reported_run_id != task.run_id:
            self.structure_reported_run_id = task.run_id
            self._emit_owner_status(
                f"{self.name}: {_format_structure_status(task, movement_speed=task_controller.walk_speed)}"
            )

    def _audit_structure_task(
        self,
        client: MinecraftClient,
        task_controller: BotTaskController,
        event: str,
        **details: Any,
    ) -> None:
        task = self.structure_task
        if task is None:
            return
        target = task.current_target
        block_state_id = None if target is None else client.get_block(*target)
        block_name = None if target is None else task._block_name(client, target)
        current_step = (
            task.steps[task.current_step_index]
            if task.current_step_index < len(task.steps)
            else None
        )
        write_structure_audit(
            {
                "event": event,
                "time": time.time(),
                "monotonic": time.monotonic(),
                "run_id": task.run_id,
                "bot": self.name,
                "owner": self.owner,
                "structure": task.manifest.name,
                "origin": task.origin,
                "status": task.status,
                "step_index": task.current_step_index,
                "block_index": None if current_step is None else current_step.block_index,
                "target": target,
                "stand": task.placement_stand,
                "look": task.placement_look,
                "placement_rule": task.placement_rule,
                "placement_yaw": task.placement_yaw,
                "digging": task._dig_target,
                "dig_tool": task._dig_tool,
                "helper_items": task.helper_items,
                "helpers_placed": len(task.helpers_placed),
                "helpers_pending": len(task.helper_plan),
                "retry": 0 if current_step is None else task.retries.get(current_step.block_index, 0),
                "placed": len(task.placed),
                "already_correct": len(task.already_correct),
                "blocked": len(task.blocked),
                "block_state_id": block_state_id,
                "block_name": block_name,
                "client_position": getattr(client, "position", None),
                "server_position": getattr(client, "server_position", None),
                "rotation": getattr(client, "rotation", None),
                "last_move_sent_at": getattr(client, "last_move_sent_at", None),
                "last_server_position_at": getattr(client, "last_server_position_at", None),
                "path_target": task_controller.path_state.target,
                "path": task_controller.path_state.path,
                "physics_progress_key": task_controller.physics.progress_key,
                "physics_progress_distance": task_controller.physics.progress_distance,
                "physics_blocked_ticks": task_controller.physics.blocked_ticks,
                "physics_no_progress_ticks": task_controller.physics.no_progress_ticks,
                "movement_speed": task_controller.walk_speed,
                **details,
            }
        )

    def _execute_structure_action(
        self,
        client: MinecraftClient,
        command: ChatCommand,
        task_controller: BotTaskController,
    ) -> str:
        repository = self.structure_repository
        if repository is None:
            raise RuntimeError("structure repository is unavailable; enable the BotC HTTP service")
        args = parse_args(command.message)
        if command.kind == "load_structure":
            if len(args) < 2:
                raise ValueError("invalid internal structure request")
            token_hash, name = args[:2]
            fresh, helper_items, movement_speed = _parse_structure_load_options(args[2:])
            record = repository.get_record(token_hash=token_hash, name=name)
            if record.owner.lower() != self.owner.lower():
                raise PermissionError("structure owner does not match child owner")
            if self.structure_task is not None and not self.structure_task.terminal:
                raise RuntimeError(f"structure task is already active ({self.structure_task.status})")
            manifest = repository.load(token_hash=token_hash, name=record.name)
            checkpoint = repository.load_latest_checkpoint(
                owner=self.owner,
                child=self.name,
                structure_name=record.name,
            )
            checkpoint_status = "" if checkpoint is None else str(checkpoint["status"])
            checkpoint_blocked = {} if checkpoint is None else checkpoint.get("state", {}).get("blocked", {})
            resumable_checkpoint = (
                not fresh
                and checkpoint is not None
                and checkpoint["token_hash"] == token_hash
                and (
                    checkpoint_status not in {"COMPLETED", "COMPLETED_WITH_ISSUES"}
                    or bool(checkpoint_blocked)
                )
            )
            if resumable_checkpoint:
                assert checkpoint is not None
                task = StructureBuildTask.from_checkpoint(repository, manifest, checkpoint)
                if helper_items is not None:
                    task.helper_items = helper_items
                resumed = True
            else:
                if client.position is None:
                    raise RuntimeError("child position is not known yet")
                origin = tuple(math.floor(value) for value in client.position)
                task = StructureBuildTask(
                    repository=repository,
                    token_hash=token_hash,
                    owner=self.owner,
                    child=self.name,
                    manifest=manifest,
                    origin=origin,  # type: ignore[arg-type]
                    helper_items=helper_items or (),
                )
                resumed = False
            task_controller.clear()
            task_controller.physics_enabled = True
            if movement_speed is not None:
                task_controller.walk_speed = movement_speed
                task_controller.fly_speed = movement_speed
            self.structure_task = task
            self.structure_reported_run_id = ""
            self.structure_navigation_key = None
            self.structure_audit_last_at = 0.0
            self.structure_audit_last_signature = None
            self._audit_structure_task(
                client,
                task_controller,
                "task_started",
                resumed=resumed,
                fresh=fresh,
                requested_speed=movement_speed,
            )
            return (
                f"structure {record.name} {'resumed' if resumed else 'started'} "
                f"at {task.origin}; {_format_structure_status(task, movement_speed=task_controller.walk_speed)}"
            )
        if command.kind == "load_structure_status":
            if self.structure_task is None:
                return "no structure task has been started"
            return _format_structure_status(self.structure_task, movement_speed=task_controller.walk_speed)
        if command.kind == "load_structure_stop":
            if self.structure_task is None or self.structure_task.terminal:
                return "no active structure task"
            self.structure_task.request_stop()
            return f"stop requested for structure {self.structure_task.manifest.name}; checkpoint will be kept"
        raise ValueError(f"unsupported structure action: {command.kind}")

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
            if command.kind in STRUCTURE_CONTROL_COMMANDS:
                message = self._execute_structure_action(client, command, task_controller)
            elif command.kind == "help":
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

        if command.prefix == "squad":
            LOGGER.debug("suppressed squad child status bot=%s op=%s result=%s", self.name, command.kind, debug_text(message))
            return
        self.status_queue.put(BotReply(command, minecraft_safe_reply(f"{self.name}: {message}")))

    def _emit_owner_status(self, text: str) -> None:
        command = ChatCommand("ctrl_bot", "", self.owner, text, prefix="!")
        self.status_queue.put(BotReply(command, minecraft_safe_reply(text)))


def _format_structure_status(task: StructureBuildTask, *, movement_speed: float | None = None) -> str:
    status = task.status_dict()
    missing = status["missing_materials"]
    missing_text = ""
    if isinstance(missing, dict) and missing:
        items = ", ".join(f"{name} x{count}" for name, count in list(missing.items())[:6])
        missing_text = f" missing=[{items}]"
    target = status["current_target"]
    stand = status.get("placement_stand")
    look = status.get("placement_look")
    rule = status.get("placement_rule") or "-"
    yaw = status.get("placement_yaw")
    helpers = f"{status.get('helpers_placed', 0)}/{status.get('helpers_pending', 0)}"
    entity = status.get("blocking_entity") or "-"
    speed_text = "" if movement_speed is None else f" speed={movement_speed:.2f}"
    return (
        f"structure={status['structure']} state={status['status']} "
        f"planned={status['planned']} placed={status['placed']} "
        f"already={status['already_correct']} blocked={status['blocked']} "
        f"unsupported={status['unsupported']} target={target} stand={stand} look={look} "
        f"rule={rule} yaw={yaw} helpers={helpers} entity={entity}{speed_text}{missing_text}"
    )


def _parse_structure_load_options(
    options: Iterable[str],
) -> tuple[bool, tuple[str, ...] | None, float | None]:
    fresh = False
    helper_items: tuple[str, ...] | None = None
    movement_speed: float | None = None
    for raw in options:
        value = raw.strip()
        lowered = value.lower()
        if lowered in {"fresh", "--fresh"}:
            if fresh:
                raise ValueError("fresh was specified more than once")
            fresh = True
            continue
        if lowered.startswith("helpers="):
            if helper_items is not None:
                raise ValueError("helpers was specified more than once")
            names = tuple(
                dict.fromkeys(
                    normalize_item(item.strip())
                    for item in value.split("=", 1)[1].split(",")
                    if item.strip()
                )
            )
            if not names:
                raise ValueError("helpers requires at least one block item")
            unsafe = [item for item in names if item not in SAFE_HELPER_ITEMS]
            if unsafe:
                allowed = ", ".join(sorted(SAFE_HELPER_ITEMS))
                raise ValueError(f"unsafe helper item {unsafe[0]}; allowed: {allowed}")
            helper_items = names
            continue
        if lowered.startswith("speed="):
            if movement_speed is not None:
                raise ValueError("speed was specified more than once")
            raw_speed = value.split("=", 1)[1].strip()
            try:
                movement_speed = float(raw_speed)
            except ValueError as exc:
                raise ValueError("speed must be a number from 0.03 to 0.34") from exc
            if not math.isfinite(movement_speed) or not 0.03 <= movement_speed <= 0.34:
                raise ValueError("speed must be from 0.03 to 0.34")
            continue
        raise ValueError(f"unknown load_structure option {value}")
    return fresh, helper_items, movement_speed


class SquadController:
    def __init__(self, owner: BotC) -> None:
        self.owner = owner
        self.squads: dict[str, SquadState] = {}

    def _audit(self, event: str, squad: SquadState | None = None, **data: Any) -> None:
        try:
            payload = {
                "ts": time.time(),
                "event": event,
                "squad": None if squad is None else squad.name,
                **data,
            }
            HOT_PATH_AUDIT_WRITER.write(
                SQUAD_AUDIT_LOG_PATH,
                payload,
                env_name=SQUAD_AUDIT_ENV,
                default_path=DEFAULT_SQUAD_AUDIT_LOG_PATH,
            )
        except Exception:
            LOGGER.debug("failed to write squad audit log", exc_info=True)

    def handle_command(self, command: ChatCommand, root_client: MinecraftClient) -> str:
        args = parse_args(command.message)
        if not args:
            raise ValueError("usage: !squad <create|add|remove|disband|status|role|target|stop|pve|dashca> ...")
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
        if subcommand == "dashca":
            return self._dashca(args[1:], root_client)
        raise ValueError(f"unknown squad command: {subcommand}")

    def tick(self, root_client: MinecraftClient) -> None:
        for squad in self.squads.values():
            if squad.mode == "pve":
                self._tick_pve(squad, root_client)
            elif squad.mode == "dashca":
                self._tick_dashca(squad, root_client)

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
            if managed is not None and not managed.api_only:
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

    def _dashca(self, args: list[str], root_client: MinecraftClient) -> str:
        if not args:
            raise ValueError("usage: !squad dashca <name> [target:<id|nearest|player>|radius:<n>|max:<n>|formation:<split|focus|pincer>]")
        squad = self._squad(args[0])
        for option in args[1:]:
            key, sep, value = option.partition(":")
            key = key.lower()
            if not sep:
                continue
            if key == "radius":
                squad.radius = max(4.0, float(value))
            elif key == "target":
                squad.forced_target = int(value) if value.isdigit() else value
            elif key in {"max", "attackers"}:
                squad.max_attackers_per_target = max(1, min(4, int(value)))
            elif key == "guard":
                squad.guard_target = value
        squad.mode = "dashca"
        self._tick_dashca(squad, root_client)
        return f"Squad {squad.name} DashCA enabled with {len(squad.members)} member(s)."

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
            if managed is not None and not managed.api_only and managed.ready
        ]
        if not targets or not ready_members:
            self._audit(
                "pve_skip",
                squad,
                targets=len(targets),
                ready_members=[key for key, _member, _managed in ready_members],
                root_position=getattr(root_client, "position", None),
                guard=squad.guard_target,
                radius=squad.radius,
            )

            return
        self._audit(
            "pve_tick",
            squad,
            targets=[
                {
                    "entity_id": getattr(target, "entity_id", None),
                    "type_name": getattr(target, "type_name", ""),
                    "position": getattr(target, "position", None),
                }
                for target in targets[:8]
            ],
            ready_members=[
                {
                    "name": member.name,
                    "role": member.role,
                    "client_position": None if managed is None or managed.current_client is None else getattr(managed.current_client, "position", None),
                    "queued": None if managed is None else managed.actions.qsize(),
                }
                for _key, member, managed in ready_members
            ],
        )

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

    def _tick_dashca(self, squad: SquadState, root_client: MinecraftClient) -> None:
        now = time.monotonic()
        targets = self._dashca_targets(squad, root_client)
        ready_members = [
            (key, squad.members[key], self.owner._managed_bots.get(key))
            for key in squad.member_names()
            if key in squad.members
        ]
        ready_members = [
            (key, member, managed)
            for key, member, managed in ready_members
            if managed is not None and not managed.api_only and managed.ready
        ]
        if not targets or not ready_members:
            self._audit(
                "dashca_skip",
                squad,
                targets=len(targets),
                ready_members=[key for key, _member, _managed in ready_members],
                root_position=getattr(root_client, "position", None),
                radius=squad.radius,
            )
            return
        self._audit(
            "dashca_tick",
            squad,
            targets=[
                {
                    "entity_id": getattr(target, "entity_id", None),
                    "name": getattr(target, "name", ""),
                    "position": getattr(target, "position", None),
                }
                for target in targets[:8]
            ],
            ready_members=[key for key, _member, _managed in ready_members],
        )
        assigned_count: dict[int, int] = {}
        target_index = 0
        ignored_names = ",".join(sorted({member.name.lower() for member in squad.members.values()}))
        for _key, member, managed in ready_members:
            target = self._next_target(targets, assigned_count, squad.max_attackers_per_target, target_index)
            if target is None:
                return
            target_index += 1
            assigned_count[int(target.entity_id)] = assigned_count.get(int(target.entity_id), 0) + 1
            self._assign_dashca_member(member, managed, target, now, ignored_names)

    def _pve_targets(self, squad: SquadState, root_client: MinecraftClient) -> list[Any]:
        origin = self._squad_origin(squad, root_client)
        if origin is None:
            return []
        forced = self._forced_target_entity(squad, root_client)
        version = self.owner.config.minecraft_version
        if forced is not None:
            return [forced] if is_pve_attackable_entity(forced, version=version) else []
        targets = [
            entity
            for entity in tracked_entities(root_client)
            if is_pve_attackable_entity(entity, version=version)
            and int(getattr(entity, "entity_id", -1)) not in squad.rejected_targets
            and entity.distance_to(origin) <= squad.radius
        ]
        return sorted(targets, key=lambda entity: entity.distance_to(origin))

    def _dashca_targets(self, squad: SquadState, root_client: MinecraftClient) -> list[Any]:
        origin = self._squad_origin(squad, root_client)
        if origin is None:
            return []
        forced = self._forced_target_entity(squad, root_client)
        if forced is not None:
            return [forced] if getattr(forced, "is_player", False) and not getattr(forced, "dead", False) else []
        member_names = {member.name.lower() for member in squad.members.values()}
        targets = [
            entity
            for entity in tracked_entities(root_client)
            if getattr(entity, "is_player", False)
            and not getattr(entity, "dead", False)
            and str(getattr(entity, "name", "")).lower() not in member_names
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
            self._audit(
                "member_throttled",
                None,
                member=member.name,
                bot=managed.name,
                target_id=target_id,
                last_action=member.last_action,
                since_last=now - member.last_command_at,
            )

            return
        member.last_command_at = now
        child_target = None
        child_target_source = ""
        child_candidate_count = None
        if client is not None:
            tracker = getattr(client, "entities", None)
            child_candidate_count = len(getattr(tracker, "entities", {}) or {})
            matcher = getattr(tracker, "nearest_by_uuid_or_position", None)
            if callable(matcher):
                child_target = matcher(
                    getattr(target, "uuid", None),
                    getattr(target, "position", (0.0, 0.0, 0.0)),
                    max_distance=4.0,
                    entity_type=getattr(target, "entity_type", None),
                )
                if child_target is not None:
                    child_target_source = "uuid_or_position"
            if child_target is None:
                child_target = entity_by_id(client, target_id)
                if child_target is not None:
                    child_target_source = "entity_id"
        child_target_id = int(getattr(child_target, "entity_id", target_id))
        child_distance = (
            child_target.distance_to(client.position)
            if child_target is not None and client is not None and client.position is not None
            else None
        )
        root_target_distance = target.distance_to(client.position) if client is not None and client.position is not None else None
        child_vertical_delta = (
            abs(float(child_target.position[1]) - float(client.position[1]))
            if child_target is not None and client is not None and client.position is not None
            else 0.0
        )
        if (
            child_target is not None
            and child_distance is not None
            and child_distance <= SQUAD_ATTACK_DISTANCE
            and child_vertical_delta <= PVE_MAX_ATTACK_VERTICAL_DELTA
        ):
            command = ChatCommand("attack_entity", str(child_target_id), "squad", f"!attack_entity {child_target_id}", prefix="squad")
            member.last_action = "attack"
        elif child_target is not None:
            command = ChatCommand(
                "follow_entity",
                f"{child_target_id} {SQUAD_FOLLOW_STOP_DISTANCE:.1f}",
                "squad",
                f"!follow_entity {child_target_id} {SQUAD_FOLLOW_STOP_DISTANCE:.1f}",
                prefix="squad",
            )
            member.last_action = "follow"
        else:
            tx, ty, tz = getattr(target, "position", (0.0, 0.0, 0.0))
            command = ChatCommand(
                "goto",
                f"{tx:.3f} {ty:.3f} {tz:.3f} {SQUAD_FOLLOW_STOP_DISTANCE:.1f}",
                "squad",
                f"!goto {tx:.3f} {ty:.3f} {tz:.3f} {SQUAD_FOLLOW_STOP_DISTANCE:.1f}",
                prefix="squad",
            )
            member.last_action = "follow"
        fallback_reason = ""
        if child_target is None:
            fallback_reason = "no_child_client" if client is None else "child_target_not_found"
        self._audit(
            "member_assigned",
            None,
            member=member.name,
            bot=managed.name,
            action=command.kind,
            command_message=command.message,
            target_id=target_id,
            child_target_id=child_target_id if child_target is not None else None,
            target_uuid=str(getattr(target, "uuid", "")) or None,
            target_type=getattr(target, "entity_type", None),
            target_position=getattr(target, "position", None),
            client_position=None if client is None else getattr(client, "position", None),
            child_target_found=child_target is not None,
            child_target_source=child_target_source or None,
            child_candidate_count=child_candidate_count,
            fallback_reason=fallback_reason or None,
            child_distance=child_distance,
            distance=root_target_distance,
            queue_size_before=managed.actions.qsize(),
        )

        managed.enqueue(command)

    def _assign_dashca_member(self, member: SquadMemberState, managed: ChildBotRunner, target: Any, now: float, ignored_names: str) -> None:
        target_id = int(target.entity_id)
        client = managed.current_client
        member.current_target = target_id
        if now - member.last_command_at < 0.8 and member.last_action:
            self._audit(
                "dashca_member_throttled",
                None,
                member=member.name,
                bot=managed.name,
                target_id=target_id,
                last_action=member.last_action,
                since_last=now - member.last_command_at,
            )
            return
        member.last_command_at = now
        child_target = None
        child_target_source = ""
        child_candidate_count = None
        if client is not None:
            tracker = getattr(client, "entities", None)
            child_candidate_count = len(getattr(tracker, "entities", {}) or {})
            matcher = getattr(tracker, "nearest_by_uuid_or_position", None)
            if callable(matcher):
                child_target = matcher(
                    getattr(target, "uuid", None),
                    getattr(target, "position", (0.0, 0.0, 0.0)),
                    max_distance=4.0,
                    entity_type=getattr(target, "entity_type", None),
                )
                if child_target is not None:
                    child_target_source = "uuid_or_position"
            if child_target is None:
                child_target = entity_by_id(client, target_id)
                if child_target is not None:
                    child_target_source = "entity_id"
        child_target_id = int(getattr(child_target, "entity_id", target_id))
        target_arg = f"target:{child_target_id}" if child_target is not None else "target:nearest"
        command_message = f"{target_arg} ignore:{ignored_names}".strip()
        command = ChatCommand("dashca", command_message, "squad", f"!dashca {command_message}", prefix="squad")
        member.last_action = "dashca"
        self._audit(
            "dashca_member_assigned",
            None,
            member=member.name,
            bot=managed.name,
            command_message=command.message,
            target_id=target_id,
            child_target_id=child_target_id if child_target is not None else None,
            target_uuid=str(getattr(target, "uuid", "")) or None,
            target_name=getattr(target, "name", ""),
            target_position=getattr(target, "position", None),
            child_target_found=child_target is not None,
            child_target_source=child_target_source or None,
            child_candidate_count=child_candidate_count,
            queue_size_before=managed.actions.qsize(),
        )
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
        self._recent_inbound_commands: list[tuple[float, ChatCommand]] = []
        self._recent_inbound_lock = threading.Lock()
        self._ai_command_meta: dict[int, tuple[float, str]] = {}
        self._ai_meta_lock = threading.Lock()
        self._pending_server_commands: list[PendingServerCommand] = []
        self._pending_server_commands_lock = threading.Lock()
        self._context_lock = threading.Lock()
        self._online_players_context = ""
        self._current_client: MinecraftClient | None = None
        self._task_controller = BotTaskController(minecraft_version=self.config.minecraft_version)
        self._http_runtime: Any | None = None
        self._structure_repository: StructureRepository | None = None
        self._http_replies: dict[str, queue.Queue[BotReply]] = {}
        self._shutdown_lock = threading.Lock()
        self._shutdown_started = False
        self._worker = threading.Thread(target=self._reply_worker, name="botc-deepseek", daemon=True)
        self._console_worker = threading.Thread(target=self._console_loop, name="botc-console", daemon=True)

    def run(self) -> None:
        self._start_http_server()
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
                except TimeoutError as exc:
                    LOGGER.warning("session timed out; reconnecting: %s", exc)
                except Exception:
                    LOGGER.exception("session crashed")
                if self.config.once:
                    return
                LOGGER.info("reconnecting in %.1fs", self.config.reconnect_delay)
                self._stop.wait(self.config.reconnect_delay)
        finally:
            self.shutdown()

    def _start_http_server(self) -> None:
        if not self.config.http.enabled:
            return
        if not self.config.http.admin_token:
            raise ValueError("--http-admin-token is required when --http is enabled")
        from botc.http_server import start_botc_http_server

        self._http_runtime = start_botc_http_server(self, self.config.http)

    def set_structure_repository(self, repository: StructureRepository) -> None:
        self._structure_repository = repository
        with self._managed_lock:
            for managed in self._managed_bots.values():
                managed.structure_repository = repository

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
            minecraft_version=self.config.minecraft_version,
        )
        self._current_client = client
        self._register_handlers(client)
        task_controller = self._task_controller
        task_controller.reset_session_state()
        client.on("position", lambda _packet: note_resolved_server_position(task_controller, client))
        register_death_handling(task_controller, client, "root bot")
        try:
            LOGGER.info("connecting to %s:%s as %s", self.config.host, self.config.port, self.config.username)
            client.connect(self.config.username)
            LOGGER.info("connected")
            if self.config.entry_flow == "direct":
                LOGGER.info("using direct entry flow; skipping /login, hotbar item, and menu click")
            else:
                self._pump_for(client, self.config.login_delay, task_controller)
                self._perform_root_login(client, task_controller)
                self._open_server_menu(client, task_controller)
                self._wait_for_menu_and_click(client, task_controller)
            set_client_poll_timeout(client, min(self.config.poll_timeout, TASK_TICK_SECONDS))
            self._log_usage()
            LOGGER.info("entry flow complete; listening for !chat and !tell")
            if task_controller.task is not None:
                LOGGER.info(
                    "resuming task=%s combat_mode=%s after reconnect",
                    task_controller.task,
                    task_controller.combat_mode,
                )
            scheduler = RuntimeTickScheduler()
            while not self._stop.is_set():
                self._update_runtime_context(client)
                self._drain_fabric_commands(client)
                self._run_pending_actions(client, task_controller)
                self._flush_replies(client)
                now = time.monotonic()
                if scheduler.task_due(now):
                    tick_task_controller(task_controller, client, "root bot")
                if scheduler.squad_due(now):
                    self._squads.tick(client)
                try:
                    client.poll()
                except TimeoutError:
                    pass
                except ProtocolError as exc:
                    LOGGER.warning("protocol error while polling; reconnecting: %s", exc)
                    return
                self._update_runtime_context(client)
                self._drain_fabric_commands(client)
                self._run_pending_actions(client, task_controller)
                self._flush_replies(client)
        finally:
            self._current_client = None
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
                if "connect_fabric" in normalize_chat_text(text):
                    LOGGER.info("fabric bridge debug saw connect_fabric candidate: %s", debug_text(text))
                if self._is_recent_outbound_echo(text):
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
                if self._is_recent_inbound_command(command):
                    LOGGER.debug(
                        "ignored recent duplicate command prefix=%s kind=%s sender=%s message=%s",
                        command.prefix,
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
                    self._queue_ai_command(command, source="chat_packet")
                    LOGGER.debug("queued AI/history command !%s incoming_size=%d", command.kind, self._incoming.qsize())

        for event_name in ("system_chat", "player_chat", "profileless_chat"):
            client.on(event_name, on_chat_packet)
        client.on("debug", log_pymcclient_debug)
        client.on("login_success", lambda _event: LOGGER.info("login success; entering configuration"))
        client.on("configuration_packet", lambda packet: LOGGER.debug("configuration raw packet %s", type(packet).__name__))
        client.on("play_ready", lambda _event: LOGGER.info("configuration complete; entered play state"))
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

    def _perform_root_login(self, client: MinecraftClient, task_controller: BotTaskController) -> None:
        self._send_login(client, self.config)
        self._pump_for(client, self.config.post_login_delay, task_controller)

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

    def _open_server_menu(
        self,
        client: MinecraftClient,
        task_controller: BotTaskController,
        config: BotConfig | None = None,
    ) -> None:
        config = config or self.config
        client.select_hotbar_slot(config.hotbar_slot)
        LOGGER.info("selected hotbar slot %s", config.hotbar_slot)
        self._pump_for(client, 0.2, task_controller)
        client.use_item()
        LOGGER.info("used selected hotbar item")

    def _wait_for_menu_and_click(self, client: MinecraftClient, task_controller: BotTaskController) -> None:
        deadline = time.monotonic() + self.config.menu_timeout
        attempts = 0
        stable_since: float | None = None
        last_signature: tuple[Any, ...] | None = None
        while time.monotonic() < deadline and not self._stop.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass
            self._run_pending_actions(client, task_controller)
            self._flush_replies(client)
            if not has_clickable_menu_window(client):
                stable_since = None
                last_signature = None
                continue
            now = time.monotonic()
            signature = menu_slots_signature(client)
            if signature != last_signature or stable_since is None:
                last_signature = signature
                stable_since = now
                continue
            if now - stable_since < MENU_SLOT_STABLE_SECONDS and now + MENU_SLOT_STABLE_SECONDS < deadline:
                continue
            self._run_pending_actions(client, task_controller)
            slot = choose_menu_slot(client.get_open_window_slots(), self.config.menu_slot)
            clicked_window = client.current_window_id
            client.click_menu_slot(slot)
            attempts += 1
            LOGGER.info("clicked menu slot %s in window %s (attempt %d)", slot, clicked_window, attempts)
            self._pump_for(client, MENU_CLICK_VERIFY_SECONDS, task_controller)
            if not has_clickable_menu_window(client) or client.current_window_id != clicked_window:
                return
            if attempts >= MENU_CLICK_MAX_ATTEMPTS:
                LOGGER.warning("menu still open after %d click attempt(s); continuing anyway", attempts)
                return
            LOGGER.info("menu window %s still open after click; retrying", client.current_window_id)
            stable_since = None
            last_signature = None
        if attempts == 0:
            LOGGER.warning("menu did not open within %.1fs; continuing anyway", self.config.menu_timeout)

    def _pump_for(
        self,
        client: MinecraftClient,
        seconds: float,
        task_controller: BotTaskController | None = None,
    ) -> None:
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline and not self._stop.is_set():
            try:
                client.poll()
            except TimeoutError:
                pass
            if task_controller is not None:
                self._run_pending_actions(client, task_controller)
            self._flush_replies(client)

    def _reply_worker(self) -> None:
        while not self._stop.is_set():
            try:
                command = self._incoming.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                queued_at, audit_id = self._pop_ai_command_meta(command)
                queued_age = time.monotonic() - queued_at
                self._write_ai_audit(
                    "worker_dequeued",
                    command,
                    audit_id=audit_id,
                    queued_age=queued_age,
                    incoming_size=self._incoming.qsize(),
                )
                if queued_age > AI_COMMAND_TTL_SECONDS:
                    LOGGER.warning("dropped stale AI command !%s age=%.1fs sender=%s", command.kind, queued_age, command.sender)
                    self._write_ai_audit("worker_drop_stale_before_request", command, audit_id=audit_id, queued_age=queued_age)
                    continue
                LOGGER.debug("reply worker handling !%s sender=%s message=%s", command.kind, command.sender, debug_text(command.message))
                if command.kind in {"appendhistory", "clearhistory", "system"}:
                    self._handle_history_command(command)
                    continue
                started = time.monotonic()
                runtime_context = self._deepseek_runtime_context()
                self._write_ai_audit(
                    "deepseek_request_start",
                    command,
                    audit_id=audit_id,
                    queued_age=queued_age,
                    context_len=len(runtime_context),
                )
                reply = self.deepseek.complete(command.message, sender=command.sender, runtime_context=runtime_context)
                elapsed = time.monotonic() - started
                total_age = time.monotonic() - queued_at
                LOGGER.debug("deepseek completed !%s in %.3fs reply_len=%d", command.kind, elapsed, len(reply))
                self._write_ai_audit(
                    "deepseek_request_done",
                    command,
                    audit_id=audit_id,
                    queued_age=total_age,
                    elapsed=elapsed,
                    reply_len=len(reply),
                    reply_preview=debug_text(reply, limit=260),
                )
                if total_age > AI_COMMAND_TTL_SECONDS:
                    LOGGER.warning("dropped stale AI reply !%s age=%.1fs sender=%s", command.kind, total_age, command.sender)
                    self._write_ai_audit("worker_drop_stale_after_request", command, audit_id=audit_id, queued_age=total_age)
                    continue
                self._outgoing.put(BotReply(command, minecraft_safe_reply(reply)))
                self._write_ai_audit("reply_queued", command, audit_id=audit_id, queued_age=total_age, outgoing_size=self._outgoing.qsize())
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

    def _queue_ai_command(self, command: ChatCommand, *, source: str) -> None:
        now = time.monotonic()
        audit_id = f"{int(time.time() * 1000)}-{id(command)}"
        with self._ai_meta_lock:
            self._ai_command_meta[id(command)] = (now, audit_id)
        self._incoming.put(command)
        self._write_ai_audit(
            "ai_command_queued",
            command,
            audit_id=audit_id,
            source=source,
            incoming_size=self._incoming.qsize(),
        )

    def _pop_ai_command_meta(self, command: ChatCommand) -> tuple[float, str]:
        with self._ai_meta_lock:
            meta = self._ai_command_meta.pop(id(command), None)
        if meta is not None:
            return meta
        return time.monotonic(), f"untracked-{int(time.time() * 1000)}-{id(command)}"

    def _write_ai_audit(self, event: str, command: ChatCommand, **data: Any) -> None:
        try:
            AI_AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "ts": time.time(),
                "event": event,
                "kind": command.kind,
                "prefix": command.prefix,
                "sender": command.sender,
                "message_len": len(command.message),
                "message": debug_text(command.message, limit=500),
                "original_len": len(command.original_text),
                "original": debug_text(command.original_text, limit=500),
                **data,
            }
            with AI_AUDIT_LOG_PATH.open("a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
        except Exception:
            LOGGER.debug("failed to write AI audit log", exc_info=True)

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
                if reply.command.kind in AI_COMMANDS:
                    self._write_ai_audit("reply_sending", reply.command, reply_len=len(reply.text), reply_preview=debug_text(reply.text, limit=260))
                if reply.command.kind in private_reply_kinds and reply.command.sender:
                    client.command(f"tell {reply.command.sender} {reply.text}")
                    LOGGER.info("sent private reply to %s", reply.command.sender)
                elif reply.command.kind in private_reply_kinds:
                    LOGGER.warning("cannot private-reply without sender; sending public fallback")
                    client.chat(reply.text)
                else:
                    client.chat(reply.text)
                    LOGGER.info("sent public reply")
                if reply.command.kind in AI_COMMANDS:
                    self._write_ai_audit("reply_sent", reply.command, reply_len=len(reply.text), reply_preview=debug_text(reply.text, limit=260))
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
                self._queue_ai_command(command, source="fabric")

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
        owner_structure_command = command.kind in STRUCTURE_CONTROL_COMMANDS and command.sender is not None
        if not self._is_direct_control_mode() and not self._is_operator(command.sender) and not owner_structure_command:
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
        task_controller = task_controller or self._task_controller
        while True:
            try:
                command = self._actions.get_nowait()
            except queue.Empty:
                return
            if command.kind in {"create_bot", "create_rbot", "create_bots", "create_rbots"}:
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
        task_controller = task_controller or self._task_controller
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
            elif command.kind in {"create_bots", "create_rbots"}:
                message = self._create_managed_bots(command)
            elif command.kind == "connect_fabric":
                self._send_immediate_private_ack(client, command, "Fabric bridge command received; attempting connection...")
                message = self._connect_fabric(command)
            elif command.kind == "ctrl_bot":
                message = self._control_managed_bot(command)
            elif command.kind in STRUCTURE_CONTROL_COMMANDS:
                message = self._control_structure(command)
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
        managed = self._register_managed_bot(name, owner, operator_bot=operator_bot)
        LOGGER.info("created managed bot name=%s owner=%s operator_only=%s", managed.name, managed.owner, operator_bot)
        if operator_bot:
            return f"Created operator bot {name}. Use !ctrl_bot {name} <operation>."
        return f"Created bot {name} for owner {owner}."

    def _create_managed_bots(self, command: ChatCommand) -> str:
        args = parse_args(command.message)
        operator_bot = command.kind == "create_rbots"
        if operator_bot:
            if not args:
                raise ValueError("usage: !create_rbots <name1> <name2> ...")
            owner = ""
            names = args
        else:
            if len(args) < 2:
                raise ValueError("usage: !create_bots <owner> <name1> <name2> ...")
            owner = args[0]
            names = args[1:]
            validate_owner_name(owner)
        normalized_names = [name.lower() for name in names]
        duplicates = sorted({name for name in normalized_names if normalized_names.count(name) > 1})
        if duplicates:
            raise ValueError(f"duplicate bot names in batch: {', '.join(duplicates)}")
        for name in names:
            validate_player_name(name, "bot name")
            if name.lower() == self.config.username.lower():
                raise ValueError("child bot name must differ from root bot username")
        with self._managed_lock:
            existing = sorted(name for name in normalized_names if name in self._managed_bots)
        if existing:
            raise ValueError(f"bot already exists: {', '.join(existing)}")

        created = []
        for name in names:
            managed = self._register_managed_bot(name, owner, operator_bot=operator_bot)
            created.append(managed.name)
        LOGGER.info("created managed bot batch owner=%s operator_only=%s names=%s", owner, operator_bot, created)
        if operator_bot:
            return f"Created {len(created)} operator bots: {', '.join(created)}."
        return f"Created {len(created)} bots for owner {owner}: {', '.join(created)}."

    def _register_managed_bot(self, name: str, owner: str, *, operator_bot: bool) -> ChildBotRunner:
        LOGGER.debug("create_bot debug validating name=%s owner=%s operator_only=%s", name, owner, operator_bot)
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
                structure_repository=self._structure_repository,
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
            return managed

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

    def _control_structure(self, command: ChatCommand) -> str:
        args = parse_args(command.message)
        valid_args = len(args) >= 2 if command.kind == "load_structure" else len(args) == 1
        if not valid_args:
            usage = (
                "!load_structure <child> <name> [fresh] [helpers=minecraft:dirt,minecraft:cobblestone] [speed=0.03..0.34]"
                if command.kind == "load_structure"
                else f"!{command.kind} <child>"
            )
            raise ValueError(f"usage: {usage}")
        managed = self._managed_bot(args[0])
        if not managed.owner:
            raise ValueError(f"{managed.name} is operator-only and has no owner-scoped structure store")
        authorized = self._is_direct_control_mode() or self._is_operator(command.sender)
        if command.sender is not None and managed.owner.lower() == command.sender.lower():
            authorized = True
        if not authorized:
            raise PermissionError(f"{command.sender or 'unknown'} does not own {managed.name}")
        repository = self._structure_repository
        if repository is None:
            raise RuntimeError("structure service is unavailable; start BotC with --http and an admin token")

        if command.kind == "load_structure":
            fresh, helper_items, movement_speed = _parse_structure_load_options(args[2:])
            name = normalize_structure_name(args[1])
            try:
                record = repository.get_record_for_owner(owner=managed.owner, name=name)
            except KeyError as exc:
                raise ValueError(f"structure {name} was not uploaded by {managed.owner}") from exc
            options = ["fresh"] if fresh else []
            if helper_items is not None:
                options.append(f"helpers={','.join(helper_items)}")
            if movement_speed is not None:
                options.append(f"speed={movement_speed:g}")
            suffix = "" if not options else " " + " ".join(options)
            internal_message = f"{record.token_hash} {record.name}{suffix}"
        else:
            internal_message = ""
        internal = ChatCommand(
            command.kind,
            internal_message,
            command.sender or managed.owner,
            command.original_text,
            prefix="structure_internal",
        )
        managed.enqueue(internal)
        return f"Queued {command.kind} for {managed.name}."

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
        if managed.api_only:
            self._outgoing.put(
                BotReply(
                    command,
                    f"{managed.name} is API-only and can be controlled only through HTTP/MCP.",
                )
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
            if managed.api_only:
                return (
                    f"{managed.name} is API-only and can be controlled only "
                    "through HTTP/MCP."
                )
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
        if managed.api_only:
            raise PermissionError(
                f"{managed.name} is API-only and can be controlled only through HTTP/MCP"
            )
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

    def http_root_chat(self, owner: str, message: str) -> dict[str, Any]:
        if not message.strip():
            raise ValueError("message is required")
        command = ChatCommand("botchat", message.strip(), owner, message.strip(), prefix="http")
        self._actions.put(command)
        LOGGER.info("HTTP queued root chat owner=%s queue_size=%d", owner, self._actions.qsize())
        return {"queued": True, "kind": "chat", "queue_size": self._actions.qsize()}

    def http_root_tell(self, owner: str, target: str, message: str) -> dict[str, Any]:
        validate_player_name(target, "tell target")
        if not message.strip():
            raise ValueError("message is required")
        command_text = f"tell {target} {message.strip()}"
        command = ChatCommand("command", command_text, owner, command_text, prefix="http")
        self._actions.put(command)
        LOGGER.info("HTTP queued root tell owner=%s target=%s queue_size=%d", owner, target, self._actions.qsize())
        return {"queued": True, "kind": "tell", "target": target, "queue_size": self._actions.qsize()}

    def http_start_child(self, owner: str, username: str, password: str) -> dict[str, Any]:
        validate_player_name(username, "child bot username")
        if owner:
            validate_owner_name(owner)
        key = username.lower()
        owner_key = owner.lower()
        with self._managed_lock:
            existing = self._managed_bots.get(key)
            if existing is not None:
                self._require_http_child_owner(existing, owner)
            if existing is not None and existing.thread is not None and existing.thread.is_alive():
                return self._http_child_status_locked(existing)
            if existing is not None:
                existing.stop_event.set()
                self._managed_bots.pop(key, None)
            replies = self._http_replies.setdefault(key, queue.Queue())
            while not replies.empty():
                try:
                    replies.get_nowait()
                except queue.Empty:
                    break
            config = replace(
                self.config,
                username=username,
                password=password,
                once=False,
                http=replace(self.config.http, enabled=False),
            )
            managed = ChildBotRunner(
                name=username,
                owner=owner,
                config=config,
                api_only=not owner,
                status_queue=replies,
                root_stop_event=self._stop,
                structure_repository=self._structure_repository,
            )
            self._managed_bots[key] = managed
            if owner:
                self._owner_active_bot[owner_key] = key
            managed.start()
            status = self._http_child_status_locked(managed)
        LOGGER.info("HTTP started child bot owner=%s username=%s", owner, username)
        return status

    def http_stop_child(self, owner: str, username: str) -> dict[str, Any]:
        key = username.lower()
        owner_key = owner.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is None:
                return {"name": username, "owner": owner, "running": False, "ready": False, "last_error": "not started"}
            self._require_http_child_owner(managed, owner)
            self._managed_bots.pop(key, None)
            if self._owner_active_bot.get(owner_key) == key:
                self._owner_active_bot.pop(owner_key, None)
            managed.stop_event.set()
            managed.ready = False
            status = self._http_child_status_locked(managed)
        LOGGER.info("HTTP stopped child bot owner=%s username=%s", owner, username)
        return status

    def http_enqueue_child_command(self, owner: str, username: str, kind: str, message: str = "") -> dict[str, Any]:
        operation = kind.lower().lstrip("!&")
        if operation not in HTTP_CHILD_ACTION_COMMANDS:
            raise ValueError(f"unsupported HTTP child operation: {operation}")
        key = username.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is None:
                raise ValueError(f"child bot is not started: {username}")
            self._require_http_child_owner(managed, owner)
            command = ChatCommand(operation, message, owner, message, prefix="http")
            managed.enqueue(command)
            queue_size = managed.actions.qsize()
        return {"queued": True, "bot": username, "kind": operation, "queue_size": queue_size}

    def http_child_status(self, owner: str, username: str) -> dict[str, Any]:
        key = username.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is None:
                return {"name": username, "owner": owner, "running": False, "ready": False, "last_error": "not started", "queue_size": 0, "reply_queue_size": self._http_replies.get(key, queue.Queue()).qsize() if key in self._http_replies else 0}
            self._require_http_child_owner(managed, owner)
            return self._http_child_status_locked(managed)

    def http_drain_child_replies(self, owner: str, username: str, *, limit: int = 50) -> list[dict[str, Any]]:
        key = username.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is not None:
                self._require_http_child_owner(managed, owner)
            replies = self._http_replies.setdefault(key, queue.Queue())
        result = []
        for _ in range(max(0, min(limit, 200))):
            try:
                reply = replies.get_nowait()
            except queue.Empty:
                break
            result.append({"kind": reply.command.kind, "message": reply.command.message, "text": reply.text})
        return result

    def http_child_entities(
        self,
        owner: str,
        username: str,
        *,
        include_dead: bool = False,
        max_distance: float | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        client = self._http_child_client(owner, username)
        return http_entity_snapshot(client, include_dead=include_dead, max_distance=max_distance, limit=limit)

    def http_child_snapshot(
        self,
        owner: str,
        username: str,
        *,
        entity_limit: int = 100,
        chunk_limit: int = 256,
        inventory_limit: int = 256,
    ) -> dict[str, Any]:
        client = self._http_child_client(owner, username)
        return http_protocol_snapshot(
            client,
            entity_limit=entity_limit,
            chunk_limit=chunk_limit,
            inventory_limit=inventory_limit,
        )

    def http_child_map_chunk(
        self,
        owner: str,
        username: str,
        *,
        chunk_x: int,
        chunk_z: int,
        include_blocks: bool = False,
        include_air: bool = False,
        max_blocks: int = 4096,
    ) -> dict[str, Any]:
        client = self._http_child_client(owner, username)
        return http_map_chunk_snapshot(
            client,
            chunk_x=chunk_x,
            chunk_z=chunk_z,
            include_blocks=include_blocks,
            include_air=include_air,
            max_blocks=max_blocks,
        )

    def http_child_structure(
        self,
        owner: str,
        username: str,
        *,
        token_hash: str,
        action: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        key = username.strip().lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is None:
                raise ValueError(f"unknown child bot {username}")
            self._require_http_child_owner(managed, owner)
        if managed.current_client is None:
            raise ValueError(f"child bot {managed.name} is not connected")
        action = action.strip().lower()
        if action == "load":
            name = str(body.get("name", "")).strip()
            if not name:
                raise ValueError("name is required")
            message_parts = [token_hash, name]
            options: list[str] = []
            if body.get("fresh"):
                options.append("fresh")
            helpers = body.get("helpers")
            if helpers is not None:
                if isinstance(helpers, str):
                    helper_names = [
                        item.strip() for item in helpers.split(",") if item.strip()
                    ]
                elif isinstance(helpers, (list, tuple)):
                    helper_names = [
                        str(item).strip() for item in helpers if str(item).strip()
                    ]
                else:
                    raise ValueError("helpers must be a list or comma-separated string")
                if not helper_names:
                    raise ValueError("helpers requires at least one block item")
                options.append(f"helpers={','.join(helper_names)}")
            if body.get("speed") is not None:
                options.append(f"speed={body['speed']}")
            _parse_structure_load_options(options)
            message_parts.extend(options)
            command_name = "load_structure"
            message = " ".join(message_parts)
        elif action == "status":
            command_name = "load_structure_status"
            message = ""
        elif action == "stop":
            command_name = "load_structure_stop"
            message = ""
        else:
            raise ValueError(f"unsupported structure action: {action}")
        managed.actions.put(
            ChatCommand(
                command_name,
                message,
                owner,
                message,
                prefix="http_structure",
            )
        )
        return {
            "queued": True,
            "action": action,
            "username": managed.name,
            "status": self._http_child_status_locked(managed),
        }

    def http_runtime_status(self) -> dict[str, Any]:
        with self._managed_lock:
            children = [self._http_child_status_locked(managed) for managed in self._managed_bots.values()]
        root_client = self._current_client
        root_world = getattr(root_client, "world", None)
        root_entities = getattr(root_client, "entities", None)
        return {
            "root_username": self.config.username,
            "stopping": self._stop.is_set(),
            "root_connected": root_client is not None,
            "root_position": None if root_client is None else getattr(root_client, "position", None),
            "root_loaded_chunks": 0 if root_world is None else len(root_world.chunks),
            "root_entity_count": 0 if root_entities is None else len(root_entities.entities),
            "incoming_ai_queue_size": self._incoming.qsize(),
            "root_action_queue_size": self._actions.qsize(),
            "children": children,
        }

    def _require_http_child_owner(self, managed: ChildBotRunner, owner: str) -> None:
        if managed.owner.lower() != owner.lower():
            raise ValueError(f"child bot {managed.name} is not owned by {owner}")
        if not owner and not managed.api_only:
            raise ValueError(
                f"child bot {managed.name} is not bound to an ownerless API token"
            )

    def _http_child_status_locked(self, managed: ChildBotRunner) -> dict[str, Any]:
        thread = managed.thread
        key = managed.name.lower()
        replies = self._http_replies.get(key)
        client = managed.current_client
        world = getattr(client, "world", None)
        entities = getattr(client, "entities", None)
        return {
            "name": managed.name,
            "owner": managed.owner,
            "api_only": managed.api_only,
            "running": thread is not None and thread.is_alive() and not managed.stop_event.is_set(),
            "ready": managed.ready,
            "last_error": managed.last_error,
            "position": None if client is None else getattr(client, "position", None),
            "loaded_chunks": 0 if world is None else len(world.chunks),
            "entity_count": 0 if entities is None else len(entities.entities),
            "queue_size": managed.actions.qsize(),
            "reply_queue_size": 0 if replies is None else replies.qsize(),
        }

    def _http_child_client(self, owner: str, username: str) -> MinecraftClient:
        key = username.lower()
        with self._managed_lock:
            managed = self._managed_bots.get(key)
            if managed is None:
                raise ValueError(f"child bot is not started: {username}")
            self._require_http_child_owner(managed, owner)
            client = managed.current_client
        if client is None:
            raise ValueError(f"child bot is not connected: {username}")
        return client

    def shutdown(self) -> None:
        with self._shutdown_lock:
            if self._shutdown_started:
                return
            self._shutdown_started = True
        LOGGER.info("shutdown requested")
        self._stop.set()
        self._stop_http_server()
        self._close_fabric_bridge()
        self._stop_child_bots()

    def _stop_http_server(self) -> None:
        runtime = self._http_runtime
        self._http_runtime = None
        if runtime is not None:
            try:
                runtime.stop()
            except Exception:
                LOGGER.debug("failed to stop HTTP server", exc_info=True)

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
                    return True
        return False

    def _is_recent_inbound_command(self, command: ChatCommand) -> bool:
        now = time.monotonic()
        with self._recent_inbound_lock:
            self._recent_inbound_commands = [
                (created, stored_command)
                for created, stored_command in self._recent_inbound_commands
                if now - created <= RECENT_INBOUND_COMMAND_SECONDS
            ]
            if any(self._commands_recently_equivalent(command, stored_command) for _created, stored_command in self._recent_inbound_commands):
                return True
            self._recent_inbound_commands.append((now, command))
            return False

    @staticmethod
    def _commands_recently_equivalent(command: ChatCommand, other: ChatCommand) -> bool:
        if command.prefix != other.prefix or command.kind != other.kind:
            return False
        if command.sender != other.sender and command.sender is not None and other.sender is not None:
            return False
        if command.message == other.message:
            return True
        message = normalize_chat_text(command.message)
        other_message = normalize_chat_text(other.message)
        if min(len(message), len(other_message)) >= 24 and (
            message.startswith(other_message) or other_message.startswith(message)
        ):
            return True
        original = normalize_chat_text(command.original_text)
        other_original = normalize_chat_text(other.original_text)
        return min(len(original), len(other_original)) >= 32 and (
            original.startswith(other_original) or other_original.startswith(original)
        )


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
    connection = getattr(client, "connection", None)
    state = getattr(connection, "state", None)
    state_value = getattr(state, "value", None)
    if state_value in (None, "play"):
        try:
            client.command("logout")
            LOGGER.info("sent /logout before disconnect for %s", label)
        except Exception:
            LOGGER.debug("could not send /logout before disconnect for %s", label, exc_info=True)
    else:
        LOGGER.debug("skipping /logout for %s while in %s state", label, client.connection.state.value)
    try:
        client.close()
        LOGGER.info("closed connection for %s", label)
    except Exception:
        LOGGER.exception("failed to close connection for %s", label)


def choose_menu_slot(open_slots: dict[int, Any], default_slot: int) -> int:
    if default_slot == MENU_SLOT_LAST:
        clickable_slots = [slot for slot, item in open_slots.items() if slot < 54 and not getattr(item, "is_empty", True)]
        if clickable_slots:
            selected = max(clickable_slots)
            LOGGER.debug("choose menu slot: using last non-empty menu slot %s", selected)
            return selected
        menu_slots = [slot for slot in open_slots if slot < 54]
        if menu_slots:
            selected = max(menu_slots)
            LOGGER.warning("choose menu slot: no parsed non-empty slots; clicking last parsed menu slot %s", selected)
            return selected
        LOGGER.warning("choose menu slot: no parsed menu slots; falling back to middle slot %s", MENU_SLOT_MIDDLE)
        return MENU_SLOT_MIDDLE
    slot = open_slots.get(default_slot)
    if slot is None:
        LOGGER.warning("choose menu slot: configured slot %s missing from parsed slots; clicking configured slot anyway", default_slot)
    elif getattr(slot, "is_empty", False):
        LOGGER.warning("choose menu slot: configured slot %s appears empty; clicking configured slot anyway", default_slot)
    else:
        LOGGER.debug("choose menu slot: using configured slot %s", default_slot)
    return default_slot


def menu_slots_signature(client: MinecraftClient) -> tuple[Any, ...]:
    """Snapshot of the open menu contents used to wait for slots to stop changing."""
    slots = client.get_open_window_slots()
    return (
        getattr(client, "current_window_id", None),
        tuple(sorted((slot, bool(getattr(item, "is_empty", True))) for slot, item in slots.items() if slot < 54)),
    )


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
        target = entity_by_id(client, entity_id)
        if target is not None and getattr(client, "position", None) is not None:
            yaw, pitch = yaw_pitch_to_position(client.position, target.position)
            client.look(yaw, pitch)
        client.attack(entity_id)
        return f"Attacked nearest entity {entity_id} within {max_range:.1f} blocks."
    if kind in {"attackid", "attack_entity"}:
        entity_id = int_required(args, 0, "entity_id")
        target = entity_by_id(client, entity_id)
        if target is not None and getattr(client, "position", None) is not None:
            yaw, pitch = yaw_pitch_to_position(client.position, target.position)
            client.look(yaw, pitch)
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
    if kind == "move":
        return execute_direct_move(client, args)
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


def http_entity_snapshot(
    client: MinecraftClient,
    *,
    include_dead: bool = False,
    max_distance: float | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    origin = getattr(client, "position", None)
    tracker = getattr(client, "entities", None)
    entities_by_id = getattr(tracker, "entities", {}) if tracker is not None else {}
    entities = []
    for entity in list(entities_by_id.values()):
        if getattr(entity, "dead", False) and not include_dead:
            continue
        distance = entity.distance_to(origin) if origin is not None else None
        if max_distance is not None and distance is not None and distance > max_distance:
            continue
        entities.append(
            {
                "entity_id": int(entity.entity_id),
                "uuid": None if entity.uuid is None else str(entity.uuid),
                "entity_type": entity.entity_type,
                "type_name": entity.type_name,
                "type_kind": entity.type_kind,
                "category": entity.category,
                "name": entity.name,
                "position": tuple(float(value) for value in entity.position),
                "distance": distance,
                "dead": bool(entity.dead),
                "is_player": bool(entity.is_player),
                "is_crystal": bool(entity.is_crystal),
                "last_update": float(entity.last_update),
            }
        )
    entities.sort(key=lambda item: (float("inf") if item["distance"] is None else item["distance"], item["entity_id"]))
    capped_limit = max(1, min(int(limit), 500))
    return {
        "position": origin,
        "count": len(entities),
        "truncated": len(entities) > capped_limit,
        "entities": entities[:capped_limit],
    }


def http_map_chunk_snapshot(
    client: MinecraftClient,
    *,
    chunk_x: int,
    chunk_z: int,
    include_blocks: bool = False,
    include_air: bool = False,
    max_blocks: int = 4096,
) -> dict[str, Any]:
    world = getattr(client, "world", None)
    if world is None:
        raise ValueError("client has no world cache")
    chunk = world.chunks.get((int(chunk_x), int(chunk_z)))
    if chunk is None:
        return {
            "chunk": {"x": int(chunk_x), "z": int(chunk_z)},
            "loaded": False,
            "loaded_chunks": len(world.chunks),
            "sections": [],
            "block_entities": [],
        }
    registry = world.block_registry
    sections = []
    for section_y, section in sorted(chunk.sections.items()):
        counts: dict[int, int] = {}
        for state_id in section.block_states:
            counts[int(state_id)] = counts.get(int(state_id), 0) + 1
        palette = [
            {
                "state_id": state_id,
                "name": _block_state_name(registry, state_id),
                "count": count,
            }
            for state_id, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]
        sections.append(
            {
                "section_y": int(section_y),
                "y_min": int(section_y) * 16,
                "non_air_block_count": int(section.non_air_block_count),
                "palette": palette,
            }
        )

    blocks = []
    block_limit = max(0, min(int(max_blocks), 16384))
    blocks_truncated = False
    if include_blocks and block_limit > 0:
        for section_y, section in sorted(chunk.sections.items()):
            for index, state_id in enumerate(section.block_states):
                state_id = int(state_id)
                name = _block_state_name(registry, state_id)
                if not include_air and _is_air_block_name(name):
                    continue
                lx = index & 0xF
                lz = (index >> 4) & 0xF
                ly = (index >> 8) & 0xF
                if len(blocks) >= block_limit:
                    blocks_truncated = True
                    break
                blocks.append(
                    {
                        "x": int(chunk.x) * 16 + lx,
                        "y": int(section_y) * 16 + ly,
                        "z": int(chunk.z) * 16 + lz,
                        "state_id": state_id,
                        "name": name,
                    }
                )
            if blocks_truncated:
                break

    return {
        "chunk": {"x": int(chunk.x), "z": int(chunk.z)},
        "loaded": True,
        "loaded_chunks": len(world.chunks),
        "section_count": len(chunk.sections),
        "sections": sections,
        "block_entities": [
            {
                "x": int(entity.x),
                "y": int(entity.y),
                "z": int(entity.z),
                "block_entity_type": int(entity.block_entity_type),
                "snbt": _safe_block_entity_snbt(entity),
            }
            for entity in chunk.block_entities
        ],
        "blocks": blocks,
        "blocks_truncated": blocks_truncated,
        "raw_remainder_bytes": len(chunk.raw_remainder),
        "raw_tail_bytes": len(chunk.raw_tail),
        "raw_light_data_bytes": len(chunk.raw_light_data),
    }


def http_protocol_snapshot(
    client: MinecraftClient,
    *,
    entity_limit: int = 100,
    chunk_limit: int = 256,
    inventory_limit: int = 256,
) -> dict[str, Any]:
    entity_limit = max(1, min(int(entity_limit), 500))
    chunk_limit = max(1, min(int(chunk_limit), 1024))
    inventory_limit = max(1, min(int(inventory_limit), 1024))
    position = client.position
    server_position = client.server_position
    yaw, pitch = client.rotation
    inventory = client.inventory
    slot_records = sorted(
        inventory.slots.values(),
        key=lambda record: (record.window_id, record.slot),
    )
    slots = [
        {
            "window_id": record.window_id,
            "slot": record.slot,
            "empty": record.is_empty,
            "item_id": record.item.item_id,
            "item_name": record.item.item_name,
            "display_name": record.item.display_name,
            "count": record.item.count,
            "added_components": record.item.added_components,
            "removed_components": record.item.removed_components,
            "component_types": list(record.item.component_types),
            "parse_note": record.item.parse_note or None,
        }
        for record in slot_records[:inventory_limit]
    ]
    online_players = [
        {"uuid": str(player_uuid), "name": name}
        for player_uuid, name in sorted(
            client.entities.online_player_names_by_uuid.items(),
            key=lambda item: (item[1].lower(), str(item[0])),
        )
    ]
    loaded_chunks = sorted(client.world.loaded_chunks())
    protocol_state = getattr(client.connection.state, "value", client.connection.state)
    return {
        "protocol": {
            "minecraft_version": client.minecraft_version,
            "state": str(protocol_state),
        },
        "player": {
            "username": client.profile.username,
            "uuid": (
                None if client.profile.uuid is None else str(client.profile.uuid)
            ),
            "entity_id": client.entity_id,
            "position": list(position) if position is not None else None,
            "server_position": (
                list(server_position) if server_position is not None else None
            ),
            "rotation": {"yaw": yaw, "pitch": pitch},
            "on_ground": client.on_ground,
            "horizontal_collision": client.has_horizontal_collision,
            "health": client.health,
            "food": client.food,
            "food_saturation": client.food_saturation,
            "selected_hotbar_slot": client.selected_hotbar_slot,
        },
        "inventory": {
            "current_window_id": inventory.current_window_id,
            "current_window_state_id": inventory.current_window_state_id,
            "selected_hotbar_slot": inventory.selected_hotbar_slot,
            "known_slot_count": len(slot_records),
            "returned_slot_count": len(slots),
            "truncated": len(slot_records) > len(slots),
            "parse_notes": {
                str(window_id): note
                for window_id, note in sorted(inventory.parse_notes.items())
            },
            "slots": slots,
        },
        "players": {
            "online_count": len(online_players),
            "online": online_players,
        },
        "entities": http_entity_snapshot(
            client,
            max_distance=None,
            limit=entity_limit,
        ),
        "world": {
            "loaded_chunk_count": len(loaded_chunks),
            "returned_chunk_count": min(len(loaded_chunks), chunk_limit),
            "truncated": len(loaded_chunks) > chunk_limit,
            "loaded_chunks": [
                {"chunk_x": chunk_x, "chunk_z": chunk_z}
                for chunk_x, chunk_z in loaded_chunks[:chunk_limit]
            ],
            "blocks_endpoint": "/api/child/map_chunk",
        },
    }


def _block_state_name(registry: Any, state_id: int) -> str:
    info = registry.by_state_id(int(state_id))
    return "" if info is None else info.name


def _is_air_block_name(name: str) -> bool:
    return name in {"air", "minecraft:air", "cave_air", "minecraft:cave_air", "void_air", "minecraft:void_air"}


def _safe_block_entity_snbt(entity: Any) -> str:
    try:
        return entity.raw_nbt_to_snbt()
    except Exception:
        return ""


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


def execute_direct_move(client: MinecraftClient, args: list[str]) -> str:
    if len(args) < 3:
        raise ValueError("usage: !move <x> <y> <z>")
    position = getattr(client, "position", None)
    if position is None:
        raise ValueError("Cannot !move before bot position is known.")
    x = float(args[0])
    y = float(args[1])
    z = float(args[2])
    distance = distance_3d(position, (x, y, z))
    if distance > 10.0:
        raise ValueError(f"!move target is {distance:.1f} blocks away; max is 10.0.")
    yaw, pitch = getattr(client, "rotation", (0.0, 0.0))
    if hasattr(client, "move_and_look"):
        client.move_and_look(x, y, z, yaw, pitch, on_ground=False)
    else:
        client.move_to(x, y, z, on_ground=False)
    return f"Moved to {x:.1f} {y:.1f} {z:.1f} ({distance:.1f} blocks)."


def bot_help_text() -> str:
    return (
        "BotC help: root supports mcclient-style !operation args; "
        "structure: !load_structure <child> <name> [fresh] [helpers=minecraft:dirt,...] [speed=0.03..0.34], "
        "!load_structure_status/stop <child>; owner uses &operation args; "
        "function is disabled everywhere."
    )


def child_bot_help_text() -> str:
    return (
        "Child controls: &logout | &slot <0-8> | &start_use | &release_use | &use | &respawn | "
        "&attack [range] | &goto/&follow/&fly/&stop | &cpvp/&dashca/&pve | &inventory/&list | "
        "&auto save/run/stop/list/show/delete | structure tasks are controlled through root !load_structure commands | "
        "function is disabled."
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


def parse_dashca_options(args: list[str]) -> DashCaOptions:
    options = DashCaOptions()
    ignored: set[str] = set()
    for raw in args:
        key, sep, value = raw.partition(":")
        lower = key.lower()
        if sep:
            if lower in {"ignore", "ignores"}:
                ignored.update(part.lower() for part in re.split(r"[,;]", value) if part)
            elif lower == "target":
                options.target = int(value) if value.isdigit() else value.lower()
            elif lower == "speed":
                options.speed = max(0.25, min(10.0, float(value)))
            elif lower == "scramble":
                options.scramble = value.lower() in {"1", "true", "yes", "on", "enable", "enabled"}
            elif lower in {"range", "target_range"}:
                options.target_range = max(4.0, min(96.0, float(value)))
            elif lower in {"place", "place_range"}:
                options.place_range = max(1.0, min(8.0, float(value)))
            elif lower in {"maxself", "max_self", "max_self_damage"}:
                options.max_self_damage = max(1.0, min(40.0, float(value)))
            elif lower in {"mindamage", "min_damage"}:
                options.min_damage = max(0.0, min(40.0, float(value)))
            else:
                ignored.add(raw.lower())
            continue
        if lower in {"aggressive", "dashca"}:
            continue
        if lower in {"scramble"}:
            options.scramble = True
            continue
        ignored.add(lower)
    options.ignored_names = ignored
    return options


def tick_task_controller(task_controller: BotTaskController, client: MinecraftClient, label: str) -> None:
    # #region agent log
    health = getattr(client, "health", None)
    if health is not None and health <= 0 and task_controller.task is not None:
        now = time.monotonic()
        if now - getattr(tick_task_controller, "_last_dead_log", 0.0) > 2.0:
            tick_task_controller._last_dead_log = now  # type: ignore[attr-defined]
            try:
                with open("/Users/wuzhixiang/mccl/.cursor/debug-f57644.log", "a") as _fp:
                    _fp.write(json.dumps({"sessionId": "f57644", "timestamp": int(time.time() * 1000), "location": "botc/minecraft.py:tick_task_controller", "message": "task ticking while dead", "data": {"hypothesisId": "H_B", "label": label, "task": task_controller.task, "health": health, "position": getattr(client, "position", None)}}, default=str) + "\n")
            except Exception:
                pass
    # #endregion
    if health is not None and health <= 0:
        return
    try:
        task_controller.tick(client)
    except Exception:
        LOGGER.exception("task controller tick failed for %s", label)
        task_controller.clear()


def register_death_handling(task_controller: BotTaskController, client: MinecraftClient, label: str) -> None:
    """Respawn on death and reset movement state so tasks resume cleanly."""

    state = {"dead": False}

    def on_update_health(packet: Any) -> None:
        if packet.health > 0:
            state["dead"] = False
            return
        if state["dead"]:
            return
        state["dead"] = True
        LOGGER.warning("%s died (hp=0); respawning and resetting movement state", label)
        task_controller.path_state.reset()
        task_controller.physics.reset_motion()
        # #region agent log
        try:
            with open("/Users/wuzhixiang/mccl/.cursor/debug-f57644.log", "a") as _fp:
                _fp.write(json.dumps({"sessionId": "f57644", "runId": "post-fix", "timestamp": int(time.time() * 1000), "location": "botc/minecraft.py:register_death_handling", "message": "death detected, respawning", "data": {"hypothesisId": "H_A", "label": label, "task": task_controller.task, "position": getattr(client, "position", None)}}, default=str) + "\n")
        except Exception:
            pass
        # #endregion
        try:
            client.respawn()
        except Exception:
            LOGGER.exception("respawn failed for %s", label)

    client.on("update_health", on_update_health)


def note_resolved_server_position(task_controller: BotTaskController, client: MinecraftClient) -> None:
    """Record pymcclient's resolved PlayPosition after relative flags are applied."""

    task_controller.note_server_position(client, getattr(client, "server_position", None))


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
    names_by_uuid = getattr(entities_tracker, "player_names_by_uuid", {})
    for entity in history.values():
        if getattr(entity, "dead", False):
            continue
        if getattr(entity, "name", "").lower() == wanted:
            return entity
    for uuid_text, player_name in names_by_uuid.items():
        if player_name.lower() != wanted:
            continue
        entity = history.get(uuid_text)
        if entity is not None and not getattr(entity, "dead", False):
            if not getattr(entity, "name", ""):
                setattr(entity, "name", player_name)
            return entity
    for uuid_text, player_name in names_by_uuid.items():
        if player_name.lower() != wanted:
            continue
        by_uuid = getattr(entities_tracker, "by_uuid", None)
        if callable(by_uuid):
            entity = by_uuid(uuid_text)
            if entity is not None and not getattr(entity, "dead", False):
                if not getattr(entity, "name", ""):
                    setattr(entity, "name", player_name)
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
    version: str = MINECRAFT_VERSION,
) -> Any | None:
    candidates = [
        entity
        for entity in tracked_entities(client)
        if not getattr(entity, "is_player", False)
        and not getattr(entity, "is_crystal", False)
        and is_pve_attackable_entity(entity, version=version)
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


def is_pve_attackable_entity(entity: Any | None, *, version: str = MINECRAFT_VERSION) -> bool:
    if entity is None or getattr(entity, "dead", False):
        return False
    entity_type = getattr(entity, "entity_type", None)
    info = None
    try:
        info = entity_info(int(entity_type), version=version) if entity_type is not None else None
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
