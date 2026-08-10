from __future__ import annotations

import math
import shlex
from dataclasses import dataclass
from typing import Any


class ActionValidationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ChildAction:
    kind: str
    message: str = ""


class _Params:
    def __init__(self, value: Any) -> None:
        if value is None:
            value = {}
        if not isinstance(value, dict):
            raise ActionValidationError("params must be an object")
        self.value = value
        self.used: set[str] = set()

    def finish(self) -> None:
        unknown = sorted(set(self.value) - self.used)
        if unknown:
            raise ActionValidationError(
                "unknown parameter(s): " + ", ".join(unknown)
            )

    def string(
        self,
        name: str,
        *,
        required: bool = True,
        default: str = "",
        max_length: int = 128,
    ) -> str:
        self.used.add(name)
        value = self.value.get(name, default)
        if not isinstance(value, str) or (required and not value.strip()):
            raise ActionValidationError(f"{name} must be a non-empty string")
        if len(value) > max_length:
            raise ActionValidationError(f"{name} is too long")
        return value.strip()

    def number(
        self,
        name: str,
        *,
        required: bool = True,
        default: float = 0.0,
        minimum: float = -30_000_000.0,
        maximum: float = 30_000_000.0,
    ) -> float:
        self.used.add(name)
        if required and name not in self.value:
            raise ActionValidationError(f"{name} is required")
        value = self.value.get(name, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ActionValidationError(f"{name} must be a number")
        result = float(value)
        if not math.isfinite(result) or not minimum <= result <= maximum:
            raise ActionValidationError(
                f"{name} must be between {minimum:g} and {maximum:g}"
            )
        return result

    def integer(
        self,
        name: str,
        *,
        required: bool = True,
        default: int = 0,
        minimum: int = -30_000_000,
        maximum: int = 30_000_000,
    ) -> int:
        self.used.add(name)
        if required and name not in self.value:
            raise ActionValidationError(f"{name} is required")
        value = self.value.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ActionValidationError(f"{name} must be an integer")
        if not minimum <= value <= maximum:
            raise ActionValidationError(
                f"{name} must be between {minimum} and {maximum}"
            )
        return value

    def boolean(self, name: str, *, default: bool = False) -> bool:
        self.used.add(name)
        value = self.value.get(name, default)
        if not isinstance(value, bool):
            raise ActionValidationError(f"{name} must be a boolean")
        return value

    def choice(
        self,
        name: str,
        choices: set[str],
        *,
        required: bool = True,
        default: str = "",
    ) -> str:
        value = self.string(name, required=required, default=default)
        value = value.lower()
        if value not in choices:
            raise ActionValidationError(
                f"{name} must be one of: {', '.join(sorted(choices))}"
            )
        return value

    def strings(
        self,
        name: str,
        *,
        max_items: int = 64,
        max_length: int = 64,
    ) -> list[str]:
        self.used.add(name)
        value = self.value.get(name, [])
        if not isinstance(value, list) or len(value) > max_items:
            raise ActionValidationError(
                f"{name} must be an array with at most {max_items} items"
            )
        result: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip() or len(item) > max_length:
                raise ActionValidationError(
                    f"{name} entries must be non-empty strings"
                )
            result.append(item.strip())
        return result


def format_child_action(domain: str, body: Any) -> ChildAction:
    if not isinstance(body, dict):
        raise ActionValidationError("request body must be an object")
    unknown = sorted(set(body) - {"action", "params"})
    if unknown:
        raise ActionValidationError(
            "unknown field(s): " + ", ".join(unknown)
        )
    action = body.get("action")
    if not isinstance(action, str) or not action.strip():
        raise ActionValidationError("action must be a non-empty string")
    params = _Params(body.get("params", {}))
    formatter = {
        "movement": _movement,
        "combat": _combat,
        "inventory": _inventory,
        "container": _container,
        "automation": _automation,
    }.get(domain)
    if formatter is None:
        raise ActionValidationError(f"unknown action domain: {domain}")
    result = formatter(action.strip().lower(), params)
    params.finish()
    return result


def _xyz(params: _Params, *, integer: bool = False) -> tuple[float | int, ...]:
    getter = params.integer if integer else params.number
    return getter("x"), getter("y"), getter("z")


def _join(*values: Any) -> str:
    return " ".join(str(value) for value in values)


def _movement(action: str, params: _Params) -> ChildAction:
    if action in {"goto", "fly", "move", "look_at"}:
        coordinates = _xyz(params)
        if action == "goto":
            stop = params.number(
                "stop_distance",
                required=False,
                default=0.45,
                minimum=0.0,
                maximum=64.0,
            )
            return ChildAction("goto", _join(*coordinates, stop))
        return ChildAction(
            {"look_at": "look_at"}.get(action, action),
            _join(*coordinates),
        )
    if action == "follow":
        player = params.string("player", max_length=64)
        stop = params.number(
            "stop_distance",
            required=False,
            default=3.0,
            minimum=0.0,
            maximum=64.0,
        )
        return ChildAction("follow", _join(shlex.quote(player), stop))
    if action == "follow_entity":
        entity_id = params.integer("entity_id", minimum=0)
        stop = params.number(
            "stop_distance",
            required=False,
            default=3.0,
            minimum=0.0,
            maximum=64.0,
        )
        return ChildAction("follow_entity", _join(entity_id, stop))
    if action in {"stop", "unfollow"}:
        return ChildAction(action)
    if action == "speed":
        speed = params.number("value", minimum=0.03, maximum=0.34)
        return ChildAction("set_speed", str(speed))
    if action in {"physics", "allow_fly"}:
        enabled = params.boolean("enabled", default=True)
        return ChildAction(
            "allowfly" if action == "allow_fly" else action,
            "on" if enabled else "off",
        )
    raise ActionValidationError(f"unknown movement action: {action}")


def _combat(action: str, params: _Params) -> ChildAction:
    if action == "attack":
        max_range = params.number(
            "max_range",
            required=False,
            default=5.0,
            minimum=0.1,
            maximum=64.0,
        )
        return ChildAction("attack", str(max_range))
    if action in {"attack_entity", "interact"}:
        entity_id = params.integer("entity_id", minimum=0)
        return ChildAction(action, str(entity_id))
    if action in {"dig", "use_block"}:
        operation = (
            params.choice("operation", {"start", "stop", "abort"})
            if action == "dig"
            else ""
        )
        coordinates = _xyz(params, integer=True)
        face = params.integer(
            "face",
            required=False,
            default=1,
            minimum=0,
            maximum=5,
        )
        prefix = (operation,) if operation else ()
        return ChildAction(action, _join(*prefix, *coordinates, face))
    if action in {"pve", "cpvp"}:
        ignored = params.strings("ignore")
        aggressive = params.boolean("aggressive", default=False)
        words = (["aggressive"] if aggressive else []) + ignored
        return ChildAction(action, " ".join(shlex.quote(word) for word in words))
    if action == "dashca":
        ignored = params.strings("ignore")
        target = params.string(
            "target",
            required=False,
            default="",
            max_length=64,
        )
        speed = params.number(
            "speed",
            required=False,
            default=1.0,
            minimum=0.25,
            maximum=10.0,
        )
        target_range = params.number(
            "target_range",
            required=False,
            default=64.0,
            minimum=4.0,
            maximum=96.0,
        )
        place_range = params.number(
            "place_range",
            required=False,
            default=5.0,
            minimum=1.0,
            maximum=8.0,
        )
        max_self_damage = params.number(
            "max_self_damage",
            required=False,
            default=8.0,
            minimum=1.0,
            maximum=40.0,
        )
        min_damage = params.number(
            "min_damage",
            required=False,
            default=4.0,
            minimum=0.0,
            maximum=40.0,
        )
        scramble = params.boolean("scramble", default=False)
        words = [
            f"speed:{speed}",
            f"range:{target_range}",
            f"place:{place_range}",
            f"maxself:{max_self_damage}",
            f"mindamage:{min_damage}",
            f"scramble:{str(scramble).lower()}",
        ]
        if target:
            words.append(f"target:{target}")
        if ignored:
            words.append("ignore:" + ",".join(ignored))
        return ChildAction("dashca", " ".join(shlex.quote(word) for word in words))
    stop_actions = {
        "stop": "stop",
        "stop_pve": "pve_stop",
        "stop_cpvp": "cpvp_stop",
        "stop_dashca": "dashca_stop",
    }
    if action in stop_actions:
        return ChildAction(stop_actions[action])
    raise ActionValidationError(f"unknown combat action: {action}")


def _inventory(action: str, params: _Params) -> ChildAction:
    if action == "slot":
        return ChildAction("slot", str(params.integer("slot", minimum=0, maximum=8)))
    if action == "use":
        mode = params.choice(
            "mode",
            {"default", "once", "start", "release", "for", "hold", "charge"},
            required=False,
            default="default",
        )
        if mode in {"for", "hold"}:
            seconds = params.number(
                "seconds",
                required=False,
                default=1.0,
                minimum=0.0,
                maximum=30.0,
            )
            return ChildAction("use_for" if mode == "for" else "hold_use", str(seconds))
        if mode == "charge":
            ticks = params.integer(
                "ticks",
                required=False,
                default=20,
                minimum=0,
                maximum=600,
            )
            return ChildAction("charge_item", str(ticks))
        return ChildAction(
            {
                "default": "use",
                "once": "use_once",
                "start": "start_use",
                "release": "release_use",
            }[mode]
        )
    if action == "drop":
        entire_stack = params.boolean("entire_stack", default=True)
        return ChildAction("drop" if entire_stack else "drop_one")
    if action == "offhand":
        return ChildAction("offhand")
    if action == "equip":
        source = params.value.get("source")
        params.used.add("source")
        if isinstance(source, bool) or not isinstance(source, (int, str)):
            raise ActionValidationError("source must be an inventory slot or item id")
        source_text = str(source).strip()
        if not source_text or len(source_text) > 128:
            raise ActionValidationError("source must be an inventory slot or item id")
        armor = params.string(
            "armor",
            required=False,
            default="",
            max_length=16,
        ).lower()
        if armor and armor not in {"helmet", "chestplate", "leggings", "boots"}:
            raise ActionValidationError(
                "armor must be helmet, chestplate, leggings, or boots"
            )
        message = shlex.quote(source_text)
        if armor:
            message += " " + armor
        return ChildAction("equip_armor", message)
    simple = {
        "items": "items",
        "status": "status",
        "players": "players",
        "inventory": "inventory",
        "window": "window",
        "respawn": "respawn",
        "swing": "swing",
    }
    if action in simple:
        return ChildAction(simple[action])
    raise ActionValidationError(f"unknown inventory action: {action}")


def _container(action: str, params: _Params) -> ChildAction:
    if action == "click":
        slot = params.integer("slot", minimum=0, maximum=1024)
        button = params.integer(
            "button", required=False, default=0, minimum=0, maximum=2
        )
        mode = params.integer(
            "mode", required=False, default=0, minimum=0, maximum=6
        )
        return ChildAction("click_container", _join(slot, button, mode))
    if action == "quick_move":
        return ChildAction(
            "quick_move",
            str(params.integer("slot", minimum=0, maximum=1024)),
        )
    if action == "move":
        source = params.integer("source_slot", minimum=0, maximum=1024)
        target = params.integer("target_slot", minimum=0, maximum=1024)
        return ChildAction("move_slot", _join(source, target))
    if action == "swap":
        slot = params.integer("slot", minimum=0, maximum=1024)
        hotbar = params.integer("hotbar_slot", minimum=0, maximum=8)
        return ChildAction("swap_with_hotbar", _join(slot, hotbar))
    if action == "drop":
        slot = params.integer("slot", minimum=0, maximum=1024)
        entire_stack = params.boolean("entire_stack", default=False)
        return ChildAction(
            "drop_window_slot",
            _join(slot, str(entire_stack).lower()),
        )
    if action == "close":
        return ChildAction("close_container")
    raise ActionValidationError(f"unknown container action: {action}")


def _automation(action: str, params: _Params) -> ChildAction:
    if action == "save":
        name = params.string("name", max_length=24)
        source = params.string("source", max_length=600)
        return ChildAction(
            "auto",
            f"save {shlex.quote(name)} {source}",
        )
    if action == "run":
        name = params.string("name", max_length=24)
        repeat = params.integer(
            "repeat",
            required=False,
            default=1,
            minimum=1,
            maximum=25,
        )
        return ChildAction("auto", f"run {shlex.quote(name)} {repeat}")
    if action in {"show", "delete"}:
        name = params.string("name", max_length=24)
        return ChildAction("auto", f"{action} {shlex.quote(name)}")
    if action in {"stop", "list"}:
        return ChildAction("auto", action)
    raise ActionValidationError(f"unknown automation action: {action}")
