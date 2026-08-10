"""Idempotent, tick-driven survival structure build task."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import dist
import math
import time
from typing import Any, Callable
from uuid import uuid4

from pymcclient.packets.play import Direction
from pymcclient.world_helpers import is_passable, is_passable_name, is_solid_floor

from botc.structures.crafting import CraftingCoordinator
from botc.structures.materials import MaterialPlan, inventory_counts, plan_materials
from botc.structures.model import StructureManifest
from botc.structures.planner import BuildStep, plan_build, plan_helper_chain
from botc.structures.storage import StructureRepository


NavigateCallback = Callable[[tuple[int, int, int], float], bool]
MAX_PLACE_REACH = 4.25
PLACE_STAND_STOP_DISTANCE = 0.05
ENTITY_WAIT_SECONDS = 2.0
MAX_ENTITY_DEFERRALS = 3
MAX_PLACE_RETRIES = 3
MAX_ORIENTED_PLACE_RETRIES = 8
# Vanilla horizontal facing comes from the player's yaw quadrant (+-45 deg);
# stands are filtered a little tighter so server-side rounding cannot flip it.
PLACEMENT_YAW_TOLERANCE = 40.0
MAX_DIG_ATTEMPTS = 3
DIG_STAND_STOP_DISTANCE = 3.0
MAX_HELPER_BLOCKS = 128
MAX_HELPER_DEPTH = 32
SAFE_HELPER_ITEMS = frozenset({
    "minecraft:dirt",
    "minecraft:cobblestone",
    "minecraft:netherrack",
    "minecraft:stone",
    "minecraft:cobbled_deepslate",
})


@dataclass(frozen=True, slots=True)
class PlacementContext:
    support: tuple[int, int, int]
    face: Direction
    cursor: tuple[float, float, float]
    rule: str = "click_face"
    placement_yaw: float | None = None


@dataclass(slots=True)
class StructureBuildTask:
    repository: StructureRepository
    token_hash: str
    owner: str
    child: str
    manifest: StructureManifest
    origin: tuple[int, int, int]
    helper_items: tuple[str, ...] = ()
    run_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "PREFLIGHT"
    preflight_cursor: int = 0
    planned: set[int] = field(default_factory=set)
    placed: set[int] = field(default_factory=set)
    already_correct: set[int] = field(default_factory=set)
    blocked: dict[int, str] = field(default_factory=dict)
    unsupported: dict[str, str] = field(default_factory=dict)
    current_step_index: int = 0
    current_target: tuple[int, int, int] | None = None
    placement_stand: tuple[int, int, int] | None = None
    retries: dict[int, int] = field(default_factory=dict)
    placement_deadline: float = 0.0
    swap_deadline: float = 0.0
    stop_requested: bool = False
    error: str = ""
    material_plan: MaterialPlan | None = None
    crafting: CraftingCoordinator | None = None
    steps: tuple[BuildStep, ...] = ()
    _last_checkpoint_at: float = 0.0
    _last_checkpoint_signature: tuple[Any, ...] | None = None
    _dig_target: tuple[int, int, int] | None = None
    _dig_wait_until: float = 0.0
    _dig_finish_sent: bool = False
    _dig_verify_until: float = 0.0
    _dig_attempt: int = 0
    _dig_tool: str = ""
    _entity_wait_started_at: float = 0.0
    _entity_wait_target: tuple[int, int, int] | None = None
    _entity_wait_description: str = ""
    _entity_deferrals: dict[int, int] = field(default_factory=dict)
    _placement_stand_key: tuple[int, int] | None = None
    _rejected_stands: dict[tuple[int, int], set[tuple[int, int, int]]] = field(default_factory=dict)
    _aim_key: tuple[object, ...] | None = None
    _aim_deadline: float = 0.0
    placement_look: tuple[float, float] | None = None
    placement_rule: str = ""
    placement_yaw: float | None = None
    helper_plan: list[tuple[int, int, int]] = field(default_factory=list)
    helpers_placed: list[tuple[tuple[int, int, int], str]] = field(default_factory=list)
    helper_missing: dict[str, int] = field(default_factory=dict)
    _helper_target: tuple[int, int, int] | None = None
    _helper_item: str = ""
    _helper_deadline: float = 0.0
    _helper_retries: int = 0
    _helper_cleanup_target: tuple[int, int, int] | None = None
    _helper_dig_started_at: float = 0.0
    _helper_dig_stopped: bool = False

    @classmethod
    def from_checkpoint(
        cls,
        repository: StructureRepository,
        manifest: StructureManifest,
        checkpoint: dict[str, Any],
    ) -> "StructureBuildTask":
        task = cls(
            repository=repository,
            token_hash=str(checkpoint["token_hash"]),
            owner=str(checkpoint["owner"]),
            child=str(checkpoint["child"]),
            manifest=manifest,
            origin=tuple(checkpoint["origin"]),
            helper_items=tuple(str(item) for item in checkpoint.get("state", {}).get("helper_items", [])),
            run_id=str(checkpoint["run_id"]),
        )
        state = checkpoint.get("state", {})
        task.placed = {int(index) for index in state.get("placed", [])}
        task.already_correct = {int(index) for index in state.get("already_correct", [])}
        task.blocked = {int(index): str(reason) for index, reason in state.get("blocked", {}).items()}
        task.unsupported = {str(index): str(reason) for index, reason in state.get("unsupported", {}).items()}
        task.helpers_placed = [
            (tuple(entry["pos"]), str(entry["item"]))
            for entry in state.get("helpers_placed", [])
            if isinstance(entry, dict) and isinstance(entry.get("pos"), list) and len(entry["pos"]) == 3
        ]
        task.helper_plan = [
            tuple(pos) for pos in state.get("helper_plan", [])
            if isinstance(pos, list) and len(pos) == 3
        ]
        # Always rerun preflight against the current world after reconnect.
        task.status = "PREFLIGHT"
        return task

    @property
    def terminal(self) -> bool:
        return self.status in {"COMPLETED", "COMPLETED_WITH_ISSUES", "STOPPED", "FAILED"}

    def request_stop(self) -> None:
        self.stop_requested = True

    def reset_for_reconnect(self) -> None:
        """Force an idempotent world comparison after a network reconnect."""

        if self.terminal:
            return
        self.status = "PREFLIGHT"
        self.preflight_cursor = 0
        self.planned.clear()
        self.blocked.clear()
        self.current_step_index = 0
        self.current_target = None
        self._clear_placement_stand()
        self.material_plan = None
        self.crafting = None
        self._entity_wait_started_at = 0.0
        self._entity_wait_target = None
        self._entity_wait_description = ""
        self._reset_dig()
        self._clear_aim()

    def tick(self, client: object, navigate: NavigateCallback) -> None:
        if self.terminal:
            return
        if self.stop_requested:
            self.status = "STOPPED"
            self._checkpoint(force=True)
            return
        if getattr(client, "position", None) is None:
            self.status = "WAITING_WORLD"
            return
        if self.status == "WAITING_WORLD":
            self.status = "PREFLIGHT"

        if self.status == "PREFLIGHT":
            self._preflight_tick(client)
        elif self.status == "MATERIALS":
            self._materials_tick(client)
        elif self.status == "WAITING_MATERIALS" and self.helper_plan:
            self._helper_placement_tick(client, navigate)
        elif self.status in {"WAITING_MATERIALS", "WAITING_WORKBENCH", "CRAFTING"}:
            self._crafting_tick(client, navigate)
        elif self.status in {
            "BUILDING", "AIMING", "VERIFYING", "SWAPPING", "REMOVING_MISPLACED",
            "WAITING_ENTITY", "PLACING_HELPERS", "REMOVING_HELPERS",
        }:
            self._building_tick(client, navigate)
        self._checkpoint()

    def _preflight_tick(self, client: object) -> None:
        end = min(len(self.manifest.blocks), self.preflight_cursor + 512)
        for index in range(self.preflight_cursor, end):
            block = self.manifest.blocks[index]
            palette = self.manifest.palette[block.state]
            world_pos = self._world_pos(block.pos)
            if self._matches(client, world_pos, palette):
                self.already_correct.add(index)
                self.placed.discard(index)
                self.blocked.pop(index, None)
                continue
            self.placed.discard(index)
            if palette.support == "ignored":
                continue
            if palette.support != "placeable" or not palette.placement_item:
                self.unsupported[f"block:{index}"] = palette.unsupported_reason or f"{palette.name} is unsupported"
                continue
            unsupported_reason = _exact_placement_unsupported_reason(palette)
            if unsupported_reason:
                self.unsupported[f"block:{index}"] = unsupported_reason
                continue
            current_name = self._block_name(client, world_pos)
            if current_name is None:
                # Large structures may extend beyond the initial view distance.
                # Plan the entry and re-check it after navigation loads the chunk.
                self.blocked.pop(index, None)
                self.planned.add(index)
                continue
            if not _is_replaceable_name(current_name) and not _is_breakable_name(current_name):
                self.blocked[index] = f"existing unbreakable block {current_name}"
                continue
            self.blocked.pop(index, None)
            self.planned.add(index)
            if block.nbt is not None:
                self.unsupported[f"nbt:{index}"] = "block entity NBT is preserved but not reproduced automatically"
        self.preflight_cursor = end
        if end < len(self.manifest.blocks):
            return
        for index, entity in enumerate(self.manifest.entities):
            self.unsupported[f"entity:{index}"] = entity.unsupported_reason
        self.steps = plan_build(self.manifest, self.origin, include_indices=self.planned)
        self.current_step_index = 0
        self.status = "MATERIALS"

    def _materials_tick(self, client: object) -> None:
        remaining = {
            step.block_index
            for step in self.steps
            if step.requires_placement
            if step.block_index not in self.placed and step.block_index not in self.already_correct
        }
        self.material_plan = plan_materials(self.manifest, inventory_counts(client), remaining)
        if self.material_plan.missing_raw:
            self.status = "WAITING_MATERIALS"
            return
        if self.material_plan.craft_batches:
            self.crafting = CraftingCoordinator(self.material_plan)
            self.status = "CRAFTING"
            return
        self.status = "BUILDING"

    def _crafting_tick(self, client: object, navigate: NavigateCallback) -> None:
        # Re-check inventory while waiting so adding materials resumes the task.
        if self.status == "WAITING_MATERIALS":
            self.status = "MATERIALS"
            return
        if self.crafting is None:
            self.status = "MATERIALS"
            return
        self.crafting.tick(client, navigate)
        if self.crafting.done:
            self.status = "BUILDING"
        elif self.crafting.state == "WAITING_TABLE":
            self.status = "WAITING_WORKBENCH"
        elif self.status == "WAITING_WORKBENCH" and self.crafting.state != "WAITING_TABLE":
            self.status = "CRAFTING"
        elif self.crafting.state == "WAITING_MATERIALS":
            self.status = "WAITING_MATERIALS"
        elif self.crafting.failed:
            self.status = "FAILED"
            self.error = self.crafting.error
        else:
            self.status = "CRAFTING"

    def _building_tick(self, client: object, navigate: NavigateCallback) -> None:
        now = time.monotonic()
        if self.status == "PLACING_HELPERS":
            self._helper_placement_tick(client, navigate)
            return
        if self.status == "REMOVING_HELPERS":
            self._helper_cleanup_tick(client, navigate)
            return
        if self.helper_plan:
            self.status = "PLACING_HELPERS"
            self._helper_placement_tick(client, navigate)
            return
        step = self._next_step()
        if step is None:
            if self.helpers_placed:
                self.status = "REMOVING_HELPERS"
                self._helper_cleanup_tick(client, navigate)
                return
            self.status = "COMPLETED_WITH_ISSUES" if self.blocked or self.unsupported or self.error else "COMPLETED"
            self.current_target = None
            self._clear_placement_stand()
            self._checkpoint(force=True)
            return
        self.current_target = step.world_pos
        retries = self.retries.get(step.block_index, 0)
        stand_key = (step.block_index, retries)
        if self._placement_stand_key is not None and self._placement_stand_key != stand_key:
            self._clear_placement_stand()
            self._clear_aim()

        if self._matches(client, step.world_pos, step.palette):
            self.placed.add(step.block_index)
            self.current_step_index += 1
            self._clear_placement_stand()
            self._reset_dig()
            self.status = "BUILDING"
            return
        if not step.requires_placement:
            self.blocked[step.block_index] = "secondary multi-block state was not generated by its primary placement"
            self.current_step_index += 1
            self._clear_placement_stand()
            self.status = "BUILDING"
            return

        if self.status == "VERIFYING":
            if now < self.placement_deadline:
                return
            attempts = self.retries.get(step.block_index, 0) + 1
            self.retries[step.block_index] = attempts
            current_name = self._block_name(client, step.world_pos)
            max_attempts = _max_placement_attempts(step.palette)
            if current_name == step.palette.name.removeprefix("minecraft:") and attempts < max_attempts:
                self.status = "BUILDING"
                self._begin_dig(client, navigate, step.world_pos, current_name, now)
                return
            if attempts >= max_attempts:
                self.blocked[step.block_index] = (
                    f"placement verification failed; wanted {step.palette.name}"
                    f" state={step.palette.runtime_state_id}, got {current_name}"
                )
                self.current_step_index += 1
                self._clear_placement_stand()
            self.status = "BUILDING"
            return

        if self.status == "REMOVING_MISPLACED":
            pos = self._dig_target or step.world_pos
            if not self._dig_finish_sent:
                # Keep swinging while mining so the action is visible and
                # matches what a vanilla client sends during block breaking.
                if hasattr(client, "swing"):
                    client.swing()
                if now < self._dig_wait_until:
                    return
                client.stop_digging(*pos)
                self._dig_finish_sent = True
                self._dig_verify_until = now + 1.5
                return
            dug_name = self._block_name(client, pos)
            if dug_name is None or _is_replaceable_name(dug_name):
                self._reset_dig()
                self.status = "BUILDING"
                return
            if now < self._dig_verify_until:
                return
            self._dig_attempt += 1
            if self._dig_attempt >= MAX_DIG_ATTEMPTS:
                self.blocked[step.block_index] = f"could not dig existing {dug_name} at {pos}"
                self.current_step_index += 1
                self._reset_dig()
                self._clear_placement_stand()
                self.status = "BUILDING"
                return
            self.status = "BUILDING"
            self._begin_dig(client, navigate, pos, dug_name, now)
            return

        if self.status == "SWAPPING":
            if now < self.swap_deadline:
                return
            self.status = "BUILDING"

        current_name = self._block_name(client, step.world_pos)
        if current_name is None:
            # Move close enough to load the target chunk before classifying it.
            navigate(step.world_pos, 2.25)
            return
        if not _is_replaceable_name(current_name):
            if _is_breakable_name(current_name):
                self._begin_dig(client, navigate, step.world_pos, current_name, now)
                return
            self.blocked[step.block_index] = f"existing unbreakable block {current_name}"
            self.current_step_index += 1
            self._clear_placement_stand()
            return

        blocking_entities = self._blocking_entities(client, step.world_pos)
        if blocking_entities:
            description = ", ".join(blocking_entities[:4])
            if self._entity_wait_target != step.world_pos:
                self._entity_wait_target = step.world_pos
                self._entity_wait_started_at = now
            self._entity_wait_description = description
            self.status = "WAITING_ENTITY"
            if now - self._entity_wait_started_at < ENTITY_WAIT_SECONDS:
                return
            attempts = self._entity_deferrals.get(step.block_index, 0) + 1
            self._entity_deferrals[step.block_index] = attempts
            self._entity_wait_started_at = now
            if attempts >= MAX_ENTITY_DEFERRALS:
                self.blocked[step.block_index] = f"placement occupied by entity: {description}"
                self.current_step_index += 1
            else:
                self._defer_current_step()
            self._clear_placement_stand()
            self.status = "BUILDING"
            return
        if self.status == "WAITING_ENTITY":
            self.status = "BUILDING"
            self._entity_wait_target = None
            self._entity_wait_started_at = 0.0
            self._entity_wait_description = ""

        context = self._placement_context(client, step)
        if context is None:
            half = step.palette.properties.get("half") or step.palette.properties.get("type")
            helper_plan = self._plan_helper_chain(
                client, step.world_pos, include_below=half != "top"
            )
            if helper_plan:
                self.helper_plan = helper_plan
                self._reset_helper_action()
                self.status = "PLACING_HELPERS"
                return
            self.blocked[step.block_index] = (
                "no legal support face for exact placement"
                + ("" if self.helper_items else "; declare helpers= materials to build temporary supports")
            )
            self.current_step_index += 1
            self._clear_placement_stand()
            return
        support, face, cursor = context.support, context.face, context.cursor
        self.placement_rule = context.rule
        self.placement_yaw = context.placement_yaw
        # Horizontal facing is controlled by standing on the correct side of the
        # click point, so the natural look-at-cursor yaw lands in the desired
        # quadrant. Look-only packets proved unreliable on live servers.
        required_yaw = context.placement_yaw if context.rule == "horizontal_facing" else None
        player_inside_target = self._player_intersects_block(getattr(client, "position", None), step.world_pos)
        placement_reachable = self._can_place_from_current_position(
            client, support, cursor, required_yaw=required_yaw
        )
        force_reposition = retries > 0
        if player_inside_target or not placement_reachable or force_reposition:
            if self._placement_stand_key == stand_key and self.placement_stand is not None:
                stand = self.placement_stand
            else:
                position = getattr(client, "position", None)
                current_stand = (
                    None
                    if position is None or retries <= 0
                    else (math.floor(position[0]), math.floor(position[1]), math.floor(position[2]))
                )
                stand = self._placement_stand_target(
                    client,
                    support,
                    cursor,
                    avoid_block=step.world_pos,
                    avoid_stand=current_stand,
                    avoid_stands=self._rejected_stands.get(stand_key, set()),
                    required_yaw=required_yaw,
                )
                self.placement_stand = stand
                self._placement_stand_key = stand_key if stand is not None else None
            if stand is None:
                if player_inside_target or not placement_reachable:
                    reason = (
                        "no stand position clears the player collision box"
                        if player_inside_target
                        else "no reachable standing position within block placement reach"
                    )
                    self.blocked[step.block_index] = reason
                    self.current_step_index += 1
                    self._clear_placement_stand()
                    return
            else:
                position = getattr(client, "position", None)
                current_y = None if position is None else math.floor(position[1])
                if current_y is not None and stand[1] > current_y + 1:
                    access_plan = self._plan_access_ramp(client, stand, current_y=current_y)
                    if access_plan is not None:
                        if access_plan:
                            self.helper_plan = access_plan
                            self._reset_helper_action()
                            self._clear_placement_stand()
                            self._clear_aim()
                            self.status = "PLACING_HELPERS"
                            return
                        # An existing terrain/owned-helper ramp already makes
                        # this stand reachable; let navigation use it.
                    else:
                        # Do not feed a known two-block jump back into navigation.
                        # Reject it so the next tick can select a lower stand.
                        self._rejected_stands.setdefault(stand_key, set()).add(stand)
                        self._clear_placement_stand()
                        self._clear_aim()
                        self.status = "BUILDING"
                        return
                if not navigate(stand, PLACE_STAND_STOP_DISTANCE):
                    self._clear_aim()
                    self.status = "BUILDING"
                    return
                if not self._can_place_from_current_position(
                    client, support, cursor, required_yaw=required_yaw
                ):
                    self._rejected_stands.setdefault(stand_key, set()).add(stand)
                    self._clear_placement_stand()
                    self._clear_aim()
                    self.status = "BUILDING"
                    return
        else:
            self._clear_placement_stand()

        try:
            hotbar_slot = self._select_item(client, step.palette.placement_item)
        except ValueError:
            self.status = "WAITING_MATERIALS"
            self.error = f"missing placement item {step.palette.placement_item}"
            return
        if hotbar_slot is None:
            self.status = "SWAPPING"
            self.swap_deadline = now + 0.4
            return

        client.select_hotbar_slot(hotbar_slot)
        position = getattr(client, "position", None)
        if position is None:
            return
        eye = (float(position[0]), float(position[1]) + 1.62, float(position[2]))
        click = tuple(float(support[axis]) + cursor[axis] for axis in range(3))
        yaw, pitch = _yaw_pitch_to_position(eye, click)
        if context.rule == "standing_rotation" and context.placement_yaw is not None:
            # Sign/skull rotation has 22.5-degree granularity that a standing
            # position cannot reliably reach; keep the exact-yaw look for those.
            yaw = context.placement_yaw
        aim_key = (step.block_index, retries, support, int(face), cursor, context.rule, yaw)
        if self.status != "AIMING" or self._aim_key != aim_key:
            client.look(yaw, pitch)
            self.placement_look = (yaw, pitch)
            self._aim_key = aim_key
            self._aim_deadline = now + 0.10
            self.status = "AIMING"
            return
        if now < self._aim_deadline:
            return

        support_name = self._block_name(client, support)
        sneak = _support_requires_sneak(support_name)
        if sneak and hasattr(client, "set_sneaking"):
            client.set_sneaking(True)
        try:
            client.use_block(*support, face=face, cursor=cursor)
        finally:
            if sneak and hasattr(client, "set_sneaking"):
                client.set_sneaking(False)
        self.status = "VERIFYING"
        self.placement_deadline = now + 2.5
        self._clear_aim()

    def _plan_helper_chain(
        self,
        client: object,
        target: tuple[int, int, int],
        *,
        include_below: bool = True,
    ) -> list[tuple[int, int, int]]:
        if not self.helper_items:
            return []
        reserved = {self._world_pos(block.pos) for block in self.manifest.blocks}
        available = MAX_HELPER_BLOCKS - len(self.helpers_placed)
        return list(
            plan_helper_chain(
                target,
                reserved=reserved,
                block_name=lambda pos: self._block_name(client, pos),
                is_replaceable=_is_replaceable_name,
                max_depth=MAX_HELPER_DEPTH,
                max_blocks=available,
                include_below=include_below,
            )
        )

    def _plan_access_ramp(
        self,
        client: object,
        stand: tuple[int, int, int],
        *,
        current_y: int,
    ) -> list[tuple[int, int, int]] | None:
        """Build a solid staircase when a selected stand is two+ blocks higher."""

        rise = stand[1] - current_y
        if rise <= 1:
            return []
        step_count = rise - 1
        reserved = {self._world_pos(block.pos) for block in self.manifest.blocks}
        owned = {pos for pos, _item in self.helpers_placed}
        position = getattr(client, "position", None)
        if position is None:
            return []
        player_block = (math.floor(position[0]), current_y, math.floor(position[2]))
        candidates: list[tuple[float, list[tuple[int, int, int]]]] = []
        directions = (
            (1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (1, -1), (-1, 1), (-1, -1),
        )
        for dx, dz in directions:
            plan: list[tuple[int, int, int]] = []
            valid = True
            # Low step is furthest from the stand; each following column is
            # one block taller and one block closer, forming climbable stairs.
            for step_index in range(step_count):
                distance_from_stand = step_count - step_index
                column_x = stand[0] + dx * distance_from_stand
                column_z = stand[2] + dz * distance_from_stand
                top_y = current_y + step_index
                for block_y in range(current_y, top_y + 1):
                    pos = (column_x, block_y, column_z)
                    if pos == player_block:
                        valid = False
                        break
                    name = self._block_name(client, pos)
                    if name is None:
                        valid = False
                        break
                    if pos in owned or not _is_replaceable_name(name):
                        continue
                    if pos in reserved or not self.helper_items:
                        valid = False
                        break
                    plan.append(pos)
                if not valid:
                    break
                feet_y = top_y + 1
                for body_y in (feet_y, feet_y + 1):
                    body_pos = (column_x, body_y, column_z)
                    if body_pos in reserved:
                        valid = False
                        break
                    body_name = self._block_name(client, body_pos)
                    if body_name is None or not _is_replaceable_name(body_name):
                        valid = False
                        break
                if not valid:
                    break
            if not valid:
                continue
            if len(plan) + len(self.helpers_placed) > MAX_HELPER_BLOCKS:
                continue
            low_x = stand[0] + dx * step_count + 0.5
            low_z = stand[2] + dz * step_count + 0.5
            approach = math.hypot(float(position[0]) - low_x, float(position[2]) - low_z)
            candidates.append((approach + len(plan) * 0.1, plan))
        return min(candidates, key=lambda entry: entry[0])[1] if candidates else None

    def _helper_placement_tick(self, client: object, navigate: NavigateCallback) -> None:
        if not self.helper_plan:
            self.helper_missing.clear()
            self._reset_helper_action()
            self._clear_placement_stand()
            self.status = "BUILDING"
            return
        counts = inventory_counts(client)
        available = sum(counts.get(item, 0) for item in self.helper_items)
        if available < len(self.helper_plan):
            missing_item = self.helper_items[0]
            self.helper_missing = {missing_item: len(self.helper_plan) - available}
            self.status = "WAITING_MATERIALS"
            return
        self.helper_missing.clear()
        now = time.monotonic()
        target = self.helper_plan[0]
        self.current_target = target
        current_name = self._block_name(client, target)
        expected_name = self._helper_item.removeprefix("minecraft:") if self._helper_item else ""
        if self._helper_target == target and expected_name and current_name == expected_name:
            self.helpers_placed.append((target, self._helper_item))
            self.helper_plan.pop(0)
            self._reset_helper_action()
            self._clear_placement_stand()
            self.status = "PLACING_HELPERS" if self.helper_plan else "BUILDING"
            return
        if self._helper_target == target and self._helper_deadline:
            if now < self._helper_deadline:
                return
            self._helper_retries += 1
            if self._helper_retries >= MAX_PLACE_RETRIES:
                self._fail_helper_step(f"helper placement verification failed at {target}")
                return
            self._helper_target = None
            self._helper_item = ""
            self._helper_deadline = 0.0
        if current_name is None:
            navigate(target, 2.25)
            return
        if not _is_replaceable_name(current_name):
            self._fail_helper_step(f"helper target {target} became occupied by {current_name}")
            return
        blocking_entities = self._blocking_entities(client, target)
        if blocking_entities:
            self._fail_helper_step(
                f"helper target {target} occupied by entity: {', '.join(blocking_entities[:4])}"
            )
            return
        context = self._placement_context_for_position(client, target)
        if context is None:
            self._fail_helper_step(f"helper target {target} has no support")
            return
        support, face, cursor = context.support, context.face, context.cursor
        stand_key = (-1, len(self.helpers_placed))
        reachable = self._can_place_from_current_position(client, support, cursor)
        inside = self._player_intersects_block(getattr(client, "position", None), target)
        if not reachable or inside:
            if self._placement_stand_key != stand_key or self.placement_stand is None:
                self.placement_stand = self._placement_stand_target(
                    client,
                    support,
                    cursor,
                    avoid_block=target,
                )
                self._placement_stand_key = stand_key if self.placement_stand is not None else None
            if self.placement_stand is None:
                self._fail_helper_step(f"helper target {target} has no reachable stand")
                return
            if not navigate(self.placement_stand, PLACE_STAND_STOP_DISTANCE):
                return
            if not self._can_place_from_current_position(client, support, cursor):
                self._clear_placement_stand()
                return
        item = next((name for name in self.helper_items if counts.get(name, 0) > 0), "")
        if not item:
            self.helper_missing = {self.helper_items[0]: 1}
            self.status = "WAITING_MATERIALS"
            return
        try:
            hotbar_slot = self._select_item(client, item)
        except ValueError:
            self.helper_missing = {item: 1}
            self.status = "WAITING_MATERIALS"
            return
        if hotbar_slot is None:
            return
        client.select_hotbar_slot(hotbar_slot)
        position = getattr(client, "position", None)
        if position is None:
            return
        eye = (float(position[0]), float(position[1]) + 1.62, float(position[2]))
        click = tuple(float(support[axis]) + cursor[axis] for axis in range(3))
        yaw, pitch = _yaw_pitch_to_position(eye, click)
        aim_key = ("helper", target, support, int(face), cursor)
        if self._aim_key != aim_key:
            client.look(yaw, pitch)
            self.placement_look = (yaw, pitch)
            self.placement_rule = "helper"
            self._aim_key = aim_key
            self._aim_deadline = now + 0.10
            return
        if now < self._aim_deadline:
            return
        client.use_block(*support, face=face, cursor=cursor)
        self._helper_target = target
        self._helper_item = item
        self._helper_deadline = now + 2.5
        self._clear_aim()

    def _helper_cleanup_tick(self, client: object, navigate: NavigateCallback) -> None:
        if not self.helpers_placed:
            self._reset_helper_cleanup()
            self.status = "COMPLETED_WITH_ISSUES" if self.blocked or self.unsupported or self.error else "COMPLETED"
            self.current_target = None
            self._checkpoint(force=True)
            return
        target, item = self.helpers_placed[-1]
        expected_name = item.removeprefix("minecraft:")
        current_name = self._block_name(client, target)
        if current_name is None:
            navigate(target, 2.25)
            return
        if current_name != expected_name:
            self.helpers_placed.pop()
            self._reset_helper_cleanup()
            return
        self.current_target = target
        if not navigate(target, 2.5):
            return
        now = time.monotonic()
        if self._helper_cleanup_target != target:
            position = getattr(client, "position", None)
            if position is not None:
                yaw, pitch = _yaw_pitch_to_position(
                    (float(position[0]), float(position[1]) + 1.62, float(position[2])),
                    (target[0] + 0.5, target[1] + 0.5, target[2] + 0.5),
                )
                client.look(yaw, pitch)
                self.placement_look = (yaw, pitch)
            client.start_digging(*target)
            if hasattr(client, "swing"):
                client.swing()
            self._helper_cleanup_target = target
            self._helper_dig_started_at = now
            self._helper_dig_stopped = False
            return
        if not self._helper_dig_stopped:
            if hasattr(client, "swing"):
                client.swing()
        if not self._helper_dig_stopped and now - self._helper_dig_started_at >= _helper_break_seconds(item):
            client.stop_digging(*target)
            self._helper_dig_stopped = True
            self._helper_deadline = now + 2.5
            return
        if self._helper_dig_stopped and _is_replaceable_name(current_name):
            self.helpers_placed.pop()
            self._reset_helper_cleanup()
            return
        if self._helper_dig_stopped and now >= self._helper_deadline:
            self.error = f"failed to remove helper {item} at {target}"
            self.helpers_placed.pop()
            self._reset_helper_cleanup()

    def _placement_context_for_position(
        self,
        client: object,
        target: tuple[int, int, int],
    ) -> PlacementContext | None:
        x, y, z = target
        candidates = (
            ((x, y - 1, z), Direction.UP, (0.5, 1.0, 0.5)),
            ((x - 1, y, z), Direction.EAST, (1.0, 0.5, 0.5)),
            ((x + 1, y, z), Direction.WEST, (0.0, 0.5, 0.5)),
            ((x, y, z - 1), Direction.SOUTH, (0.5, 0.5, 1.0)),
            ((x, y, z + 1), Direction.NORTH, (0.5, 0.5, 0.0)),
        )
        for support, face, cursor in candidates:
            support_name = self._block_name(client, support)
            if support_name is not None and not is_passable_name(support_name):
                return PlacementContext(support, face, cursor, "helper")
        return None

    def _reset_helper_action(self) -> None:
        self._helper_target = None
        self._helper_item = ""
        self._helper_deadline = 0.0
        self._helper_retries = 0
        self._clear_aim()

    def _fail_helper_step(self, reason: str) -> None:
        self.error = reason
        step = self._next_step()
        if step is not None:
            self.blocked[step.block_index] = reason
            self.current_step_index += 1
        self.helper_plan.clear()
        self.helper_missing.clear()
        self._reset_helper_action()
        self._clear_placement_stand()
        self.status = "BUILDING"

    def _reset_helper_cleanup(self) -> None:
        self._helper_cleanup_target = None
        self._helper_dig_started_at = 0.0
        self._helper_dig_stopped = False
        self._helper_deadline = 0.0
        self._clear_aim()

    def _next_step(self) -> BuildStep | None:
        while self.current_step_index < len(self.steps):
            step = self.steps[self.current_step_index]
            if (
                step.block_index in self.placed
                or step.block_index in self.already_correct
                or step.block_index in self.blocked
            ):
                self.current_step_index += 1
                continue
            return step
        return None

    def _defer_current_step(self) -> None:
        if self.current_step_index >= len(self.steps):
            return
        reordered = list(self.steps)
        step = reordered.pop(self.current_step_index)
        reordered.append(step)
        self.steps = tuple(reordered)

    def _begin_dig(
        self,
        client: object,
        navigate: NavigateCallback,
        pos: tuple[int, int, int],
        block_name: str,
        now: float,
    ) -> None:
        """Walk into reach, hold the best tool (or bare hand), and start digging."""

        if self._dig_target != pos:
            self._dig_target = pos
            self._dig_attempt = 0
        if not navigate(pos, DIG_STAND_STOP_DISTANCE):
            return
        tool = _preferred_dig_tool(inventory_counts(client), block_name)
        if tool:
            try:
                hotbar_slot = self._select_item(client, tool)
            except ValueError:
                hotbar_slot = None
                tool = ""
            if tool and hotbar_slot is None:
                # The tool was moved to the hotbar this tick; retry next tick.
                return
            if tool and hotbar_slot is not None:
                client.select_hotbar_slot(hotbar_slot)
        self._dig_tool = tool or ""
        position = getattr(client, "position", None)
        if position is not None:
            eye = (float(position[0]), float(position[1]) + 1.62, float(position[2]))
            center = (pos[0] + 0.5, pos[1] + 0.5, pos[2] + 0.5)
            yaw, pitch = _yaw_pitch_to_position(eye, center)
            client.look(yaw, pitch)
            self.placement_look = (yaw, pitch)
        client.start_digging(*pos)
        if hasattr(client, "swing"):
            client.swing()
        self._dig_finish_sent = False
        self._dig_wait_until = now + _dig_wait_seconds(block_name, bool(tool), self._dig_attempt)
        self.status = "REMOVING_MISPLACED"

    def _reset_dig(self) -> None:
        self._dig_target = None
        self._dig_wait_until = 0.0
        self._dig_finish_sent = False
        self._dig_verify_until = 0.0
        self._dig_attempt = 0
        self._dig_tool = ""

    def _clear_placement_stand(self) -> None:
        self.placement_stand = None
        self._placement_stand_key = None
        self.placement_rule = ""
        self.placement_yaw = None

    def _clear_aim(self) -> None:
        self._aim_key = None
        self._aim_deadline = 0.0
        self.placement_look = None

    def _can_place_from_current_position(
        self,
        client: object,
        support: tuple[int, int, int],
        cursor: tuple[float, float, float],
        *,
        required_yaw: float | None = None,
    ) -> bool:
        position = getattr(client, "position", None)
        if position is None:
            return False
        eye = (float(position[0]), float(position[1]) + 1.62, float(position[2]))
        click = tuple(float(support[axis]) + cursor[axis] for axis in range(3))
        if dist(eye, click) > MAX_PLACE_REACH or not self._line_of_sight_clear(client, eye, click, support):
            return False
        if required_yaw is not None:
            click_yaw, _ = _yaw_pitch_to_position(eye, click)
            if abs(_angle_delta(click_yaw, required_yaw)) > PLACEMENT_YAW_TOLERANCE:
                return False
        return True

    def _placement_stand_target(
        self,
        client: object,
        support: tuple[int, int, int],
        cursor: tuple[float, float, float],
        *,
        avoid_block: tuple[int, int, int] | None = None,
        avoid_stand: tuple[int, int, int] | None = None,
        avoid_stands: set[tuple[int, int, int]] | None = None,
        required_yaw: float | None = None,
    ) -> tuple[int, int, int] | None:
        position = getattr(client, "position", None)
        if position is None:
            return None
        click = tuple(float(support[axis]) + cursor[axis] for axis in range(3))
        center_y = math.floor(position[1])
        target_y = math.floor(click[1])
        rejected = avoid_stands or set()
        candidates: list[tuple[float, tuple[int, int, int]]] = []
        for y in range(min(center_y - 2, target_y - 4), max(center_y + 2, target_y + 2) + 1):
            for dx in range(-4, 5):
                for dz in range(-4, 5):
                    x = math.floor(click[0]) + dx
                    z = math.floor(click[2]) + dz
                    candidate = (x, y, z)
                    if avoid_stand == candidate or candidate in rejected:
                        continue
                    if not is_passable(client.world, x, y, z) or not is_passable(client.world, x, y + 1, z):
                        continue
                    if not is_solid_floor(client.world, x, y - 1, z):
                        continue
                    feet = (x + 0.5, float(y), z + 0.5)
                    if avoid_block is not None and self._player_intersects_block(feet, avoid_block):
                        continue
                    eye = (feet[0], feet[1] + 1.62, feet[2])
                    reach = dist(eye, click)
                    if reach > MAX_PLACE_REACH:
                        continue
                    if not self._line_of_sight_clear(client, eye, click, support):
                        continue
                    yaw_penalty = 0.0
                    if required_yaw is not None:
                        candidate_yaw, _ = _yaw_pitch_to_position(eye, click)
                        yaw_error = abs(_angle_delta(candidate_yaw, required_yaw))
                        if yaw_error > PLACEMENT_YAW_TOLERANCE:
                            continue
                        yaw_penalty = yaw_error * 0.01
                    movement = dist(tuple(float(value) for value in position), feet)
                    candidates.append((movement + reach * 0.02 + yaw_penalty, candidate))
        return min(candidates, key=lambda entry: entry[0])[1] if candidates else None

    @staticmethod
    def _player_intersects_block(
        feet: tuple[float, float, float] | None,
        block: tuple[int, int, int],
    ) -> bool:
        if feet is None:
            return False
        player_min = (feet[0] - 0.3, feet[1], feet[2] - 0.3)
        player_max = (feet[0] + 0.3, feet[1] + 1.8, feet[2] + 0.3)
        block_min = tuple(float(value) for value in block)
        block_max = tuple(float(value + 1) for value in block)
        return all(player_min[axis] < block_max[axis] and player_max[axis] > block_min[axis] for axis in range(3))

    def _blocking_entities(self, client: object, block: tuple[int, int, int]) -> list[str]:
        tracker = getattr(client, "entities", None)
        entities = getattr(tracker, "entities", {}) if tracker is not None else {}
        own_entity_id = getattr(client, "entity_id", None)
        blockers: list[str] = []
        for entity in entities.values():
            if entity.dead or entity.entity_id == own_entity_id or not self._entity_blocks_placement(entity):
                continue
            x, y, z = entity.position
            half_width, height = self._entity_collision_size(entity)
            entity_min = (x - half_width, y, z - half_width)
            entity_max = (x + half_width, y + height, z + half_width)
            block_min = tuple(float(value) for value in block)
            block_max = tuple(float(value + 1) for value in block)
            if all(entity_min[axis] < block_max[axis] and entity_max[axis] > block_min[axis] for axis in range(3)):
                label = entity.name or entity.type_name or f"entity:{entity.entity_id}"
                blockers.append(label)
        return blockers

    @staticmethod
    def _entity_blocks_placement(entity: object) -> bool:
        name = str(getattr(entity, "type_name", "")).removeprefix("minecraft:")
        kind = str(getattr(entity, "type_kind", ""))
        category = str(getattr(entity, "category", ""))
        non_blocking = {
            "item", "experience_orb", "area_effect_cloud", "marker", "interaction",
            "lightning_bolt", "fishing_bobber", "item_display", "block_display", "text_display",
        }
        projectile_suffixes = (
            "_arrow", "_fireball", "_rocket", "_projectile", "_potion", "_snowball",
            "_pearl", "_trident", "_spit", "_fangs",
        )
        if name in non_blocking or name.endswith(projectile_suffixes):
            return False
        return kind in {"player", "mob", "animal"} or category == "Vehicles" or name in {
            "armor_stand", "end_crystal",
        }

    @staticmethod
    def _entity_collision_size(entity: object) -> tuple[float, float]:
        if bool(getattr(entity, "is_player", False)):
            return 0.3, 1.8
        category = str(getattr(entity, "category", ""))
        name = str(getattr(entity, "type_name", ""))
        if category == "Vehicles":
            return 0.75, 1.0
        if name.endswith("end_crystal"):
            return 1.0, 2.0
        return 0.5, 2.0

    def _line_of_sight_clear(
        self,
        client: object,
        start: tuple[float, float, float],
        end: tuple[float, float, float],
        support: tuple[int, int, int],
    ) -> bool:
        length = dist(start, end)
        samples = max(1, math.ceil(length / 0.2))
        for index in range(1, samples):
            fraction = index / samples
            sample = tuple(start[axis] + (end[axis] - start[axis]) * fraction for axis in range(3))
            block_pos = tuple(math.floor(value) for value in sample)
            if block_pos == support:
                continue
            name = self._block_name(client, block_pos)  # type: ignore[arg-type]
            if name is None or not is_passable_name(name):
                return False
        return True

    def _select_item(self, client: object, item_name: str | None) -> int | None:
        if not item_name:
            raise ValueError("palette has no placement item")
        player_slot = client.find_inventory_item_slot(item_name)
        if 36 <= player_slot <= 44:
            return player_slot - 36
        hotbar_slot = client._preferred_hotbar_slot_for_swap()
        client.move_inventory_slot_to_hotbar(player_slot, hotbar_slot)
        return None

    def _placement_context(
        self,
        client: object,
        step: BuildStep,
    ) -> PlacementContext | None:
        x, y, z = step.world_pos
        candidates = [
            ((x, y - 1, z), Direction.UP, (0.5, 1.0, 0.5)),
            ((x - 1, y, z), Direction.EAST, (1.0, 0.5, 0.5)),
            ((x + 1, y, z), Direction.WEST, (0.0, 0.5, 0.5)),
            ((x, y, z - 1), Direction.SOUTH, (0.5, 0.5, 1.0)),
            ((x, y, z + 1), Direction.NORTH, (0.5, 0.5, 0.0)),
            ((x, y + 1, z), Direction.DOWN, (0.5, 0.0, 0.5)),
        ]
        facing_support = {
            "east": 1,
            "west": 2,
            "south": 3,
            "north": 4,
        }
        block_path = step.palette.name.removeprefix("minecraft:")
        face = step.palette.properties.get("face")
        attachment = step.palette.properties.get("attachment")
        facing = step.palette.properties.get("facing")
        axis = step.palette.properties.get("axis")
        wall_attached = (
            face == "wall"
            or block_path.startswith("wall_")
            or "_wall_" in block_path
            or block_path.endswith(("_ladder", "_wall_sign", "_wall_banner", "_wall_torch"))
        )
        if (wall_attached or block_path == "ladder") and facing in facing_support:
            preferred = facing_support[facing]
            candidates = [candidates[preferred], *candidates[:preferred], *candidates[preferred + 1:]]
        elif face == "ceiling" or attachment in {"ceiling", "double_wall"}:
            candidates = [candidates[5], *candidates[:5]]
        elif face == "floor":
            pass
        elif axis == "x":
            candidates = [candidates[1], candidates[2], *candidates[:1], *candidates[3:]]
        elif axis == "z":
            candidates = [candidates[3], candidates[4], *candidates[:3], candidates[5]]
        half = step.palette.properties.get("half") or step.palette.properties.get("type")
        attempts = self.retries.get(step.block_index, 0)
        if attempts and not wall_attached and face not in {"ceiling", "floor"}:
            shift = attempts % len(candidates)
            candidates = [*candidates[shift:], *candidates[:shift]]
        for support, face, cursor in candidates:
            # Vanilla derives the vertical half from the clicked face: the top
            # face always yields the bottom half and the bottom face always
            # yields the top half, so the wrong one can never be exact.
            if half == "top" and face is Direction.UP:
                continue
            if half == "bottom" and face is Direction.DOWN:
                continue
            support_name = self._block_name(client, support)
            if support_name is None or is_passable_name(support_name):
                continue
            if half == "top" and face not in {Direction.UP, Direction.DOWN}:
                cursor = (cursor[0], 0.8, cursor[2])
            elif half == "bottom" and face not in {Direction.UP, Direction.DOWN}:
                cursor = (cursor[0], 0.2, cursor[2])
            cursor = _oriented_cursor(cursor, face, step.palette.properties, attempts)
            rule, placement_yaw = _placement_orientation(step.palette, wall_attached, attempts)
            return PlacementContext(support, face, cursor, rule, placement_yaw)
        return None

    def _matches(self, client: object, pos: tuple[int, int, int], palette: object) -> bool:
        state_id = getattr(palette, "runtime_state_id", None)
        name = getattr(palette, "name", None)
        return client.block_state_matches(*pos, state_id=state_id, name=None if state_id is not None else name)

    def _block_name(self, client: object, pos: tuple[int, int, int]) -> str | None:
        state = client.get_block(*pos)
        if state is None:
            return None
        info = client.world.block_registry.by_state_id(state)
        return None if info is None else info.name.removeprefix("minecraft:")

    def _world_pos(self, local: tuple[int, int, int]) -> tuple[int, int, int]:
        return tuple(self.origin[axis] + local[axis] for axis in range(3))  # type: ignore[return-value]

    def status_dict(self) -> dict[str, Any]:
        missing = (
            dict(self.helper_missing)
            if self.helper_missing
            else ({} if self.material_plan is None else self.material_plan.missing_raw)
        )
        return {
            "run_id": self.run_id,
            "status": self.status,
            "structure": self.manifest.name,
            "owner": self.owner,
            "child": self.child,
            "origin": self.origin,
            "planned": len(self.steps) if self.steps else len(self.planned),
            "placed": len(self.placed),
            "already_correct": len(self.already_correct),
            "blocked": len(self.blocked),
            "unsupported": len(self.unsupported),
            "missing_materials": missing,
            "current_target": self.current_target,
            "placement_stand": self.placement_stand,
            "placement_look": self.placement_look,
            "placement_rule": self.placement_rule,
            "placement_yaw": self.placement_yaw,
            "digging": self._dig_target,
            "dig_tool": self._dig_tool,
            "helper_items": self.helper_items,
            "helpers_placed": len(self.helpers_placed),
            "helpers_pending": len(self.helper_plan),
            "blocking_entity": self._entity_wait_description,
            "error": self.error,
            "crafting": None if self.crafting is None else self.crafting.status_dict(),
        }

    def checkpoint_state(self) -> dict[str, Any]:
        return {
            "placed": sorted(self.placed),
            "already_correct": sorted(self.already_correct),
            "blocked": {str(index): reason for index, reason in self.blocked.items()},
            "unsupported": dict(self.unsupported),
            "status": self.status,
            "current_step": self.current_step_index,
            "retries": {str(index): count for index, count in self.retries.items()},
            "crafting": None if self.crafting is None else self.crafting.status_dict(),
            "helper_items": list(self.helper_items),
            "helper_plan": [list(pos) for pos in self.helper_plan],
            "helpers_placed": [
                {"pos": list(pos), "item": item}
                for pos, item in self.helpers_placed
            ],
            "error": self.error,
        }

    def _checkpoint(self, *, force: bool = False) -> None:
        now = time.monotonic()
        crafting_signature = (
            None
            if self.crafting is None
            else (self.crafting.state, self.crafting.batch_index, self.crafting.craft_index)
        )
        signature = (
            self.status,
            len(self.placed),
            len(self.already_correct),
            len(self.blocked),
            len(self.unsupported),
            self.current_step_index,
            crafting_signature,
            self._entity_wait_target,
            self._entity_wait_description,
            len(self.helper_plan),
            len(self.helpers_placed),
            tuple(sorted(self.helper_missing.items())),
        )
        if not force and signature == self._last_checkpoint_signature and now - self._last_checkpoint_at < 5.0:
            return
        self.repository.save_checkpoint(
            run_id=self.run_id,
            token_hash=self.token_hash,
            owner=self.owner,
            child=self.child,
            structure_name=self.manifest.name,
            origin=self.origin,
            state=self.checkpoint_state(),
            status=self.status,
        )
        self._last_checkpoint_signature = signature
        self._last_checkpoint_at = now


_SAME_PLAYER_FACING_SUFFIXES = (
    "_stairs", "_door", "_trapdoor", "_fence_gate", "_bed",
)
_MUTABLE_TRUE_PROPERTIES = {
    "open", "powered", "lit", "triggered", "extended", "occupied", "unstable",
}
_CARDINAL_YAWS = {
    "south": 0.0,
    "west": 90.0,
    "north": 180.0,
    "east": -90.0,
}
_OPPOSITE_CARDINAL = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
}


def _placement_orientation(
    palette: object,
    wall_attached: bool,
    attempts: int,
) -> tuple[str, float | None]:
    properties = getattr(palette, "properties", {})
    block_path = str(getattr(palette, "name", "")).removeprefix("minecraft:")
    rotation = properties.get("rotation")
    if rotation is not None and block_path.endswith(("_sign", "_banner", "_head", "_skull")):
        try:
            rotation_index = int(rotation) % 16
        except (TypeError, ValueError):
            return "click_face", None
        base_yaw = _normalize_angle(rotation_index * 22.5 - 180.0)
        offsets = (0.0, 180.0, 90.0, -90.0, 22.5, -22.5, 45.0, -45.0)
        return "standing_rotation", _normalize_angle(base_yaw + offsets[attempts % len(offsets)])
    facing = properties.get("facing")
    if facing not in _CARDINAL_YAWS:
        axis = properties.get("axis")
        if axis:
            return f"axis_{axis}", None
        return "click_face", None
    if wall_attached:
        return "wall_attached", None
    player_facing = (
        facing
        if block_path.endswith(_SAME_PLAYER_FACING_SUFFIXES)
        else _OPPOSITE_CARDINAL[facing]
    )
    base_yaw = _CARDINAL_YAWS[player_facing]
    offsets = (0.0, 180.0, 90.0, -90.0)
    return "horizontal_facing", _normalize_angle(base_yaw + offsets[attempts % len(offsets)])


def _oriented_cursor(
    cursor: tuple[float, float, float],
    face: Direction,
    properties: dict[str, str],
    attempts: int,
) -> tuple[float, float, float]:
    if properties.get("half") != "lower" or properties.get("hinge") not in {"left", "right"}:
        return cursor
    if face not in {Direction.UP, Direction.DOWN}:
        return cursor
    facing = properties.get("facing")
    hinge = properties["hinge"]
    low = hinge == "left"
    if (attempts // 4) % 2:
        low = not low
    edge = 0.25 if low else 0.75
    if facing in {"north", "south"}:
        return (edge, cursor[1], cursor[2])
    if facing in {"east", "west"}:
        return (cursor[0], cursor[1], edge)
    return cursor


def _exact_placement_unsupported_reason(palette: object) -> str:
    properties = getattr(palette, "properties", {})
    block_name = str(getattr(palette, "name", "unknown"))
    facing = properties.get("facing")
    if facing in {"up", "down"}:
        return f"{block_name} vertical facing is not yet reproducible exactly"
    shape = properties.get("shape")
    if shape is not None and shape != "straight":
        return f"{block_name} neighbor-derived shape={shape} is not yet reproducible exactly"
    for key in _MUTABLE_TRUE_PROPERTIES:
        if properties.get(key) == "true":
            return f"{block_name} property {key}=true requires a post-placement interaction"
    return ""


def _max_placement_attempts(palette: object) -> int:
    properties = getattr(palette, "properties", {})
    facing = properties.get("facing")
    if facing in _CARDINAL_YAWS or "rotation" in properties:
        return MAX_ORIENTED_PLACE_RETRIES
    return MAX_PLACE_RETRIES


def _helper_break_seconds(item: str) -> float:
    if item == "minecraft:dirt":
        return 1.0
    if item == "minecraft:netherrack":
        return 2.5
    return 10.0


def _normalize_angle(value: float) -> float:
    return (value + 180.0) % 360.0 - 180.0


def _angle_delta(current: float, target: float) -> float:
    return _normalize_angle(target - current)


def _yaw_pitch_to_position(
    origin: tuple[float, float, float],
    target: tuple[float, float, float],
) -> tuple[float, float]:
    dx = target[0] - origin[0]
    dy = target[1] - origin[1]
    dz = target[2] - origin[2]
    horizontal = math.hypot(dx, dz)
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = -math.degrees(math.atan2(dy, horizontal))
    return yaw, pitch


def _is_replaceable_name(name: str | None) -> bool:
    normalized = None if name is None else name.removeprefix("minecraft:")
    if normalized is None:
        return False
    replaceable = {
        "air", "cave_air", "void_air", "water", "lava", "short_grass", "tall_grass",
        "grass", "fern", "large_fern", "dead_bush", "seagrass", "tall_seagrass",
        "kelp", "kelp_plant", "vine", "weeping_vines", "twisting_vines",
        "crimson_roots", "warped_roots", "nether_sprouts", "fire", "soul_fire",
        "snow", "glow_lichen", "hanging_roots",
    }
    replaceable_suffixes = ("_flower", "_sapling", "_mushroom", "_roots", "_crop")
    return normalized in replaceable or normalized.endswith(replaceable_suffixes)


_UNBREAKABLE_BLOCKS = {
    "bedrock", "barrier", "light", "moving_piston", "piston_head",
    "command_block", "chain_command_block", "repeating_command_block",
    "structure_block", "structure_void", "jigsaw",
    "end_portal", "end_portal_frame", "end_gateway", "nether_portal",
    "reinforced_deepslate", "water", "lava",
}

_SHOVEL_BLOCKS = {
    "dirt", "coarse_dirt", "rooted_dirt", "grass_block", "dirt_path", "farmland",
    "podzol", "mycelium", "mud", "muddy_mangrove_roots", "clay", "gravel",
    "sand", "red_sand", "soul_sand", "soul_soil", "snow", "snow_block", "powder_snow",
}

_AXE_BLOCK_SUFFIXES = (
    "_log", "_wood", "_planks", "_stem", "_hyphae", "_fence", "_fence_gate",
    "_door", "_trapdoor", "_sign", "_wall_sign",
)
_AXE_BLOCKS = {
    "crafting_table", "chest", "trapped_chest", "barrel", "bookshelf",
    "chiseled_bookshelf", "lectern", "composter", "ladder", "bamboo_block",
    "campfire", "soul_campfire", "note_block", "jukebox", "beehive", "bee_nest",
}

_WOOD_FAMILY_PREFIXES = (
    "oak_", "spruce_", "birch_", "jungle_", "acacia_", "dark_oak_",
    "mangrove_", "cherry_", "pale_oak_", "crimson_", "warped_", "bamboo_",
)

_TOOL_TIERS = ("netherite", "diamond", "iron", "stone", "golden", "wooden")


def _is_breakable_name(name: str | None) -> bool:
    if name is None:
        return False
    return name.removeprefix("minecraft:") not in _UNBREAKABLE_BLOCKS


def _dig_tool_family(block_name: str) -> str | None:
    path = block_name.removeprefix("minecraft:")
    if path in _SHOVEL_BLOCKS or path.endswith("_concrete_powder"):
        return "shovel"
    if path.startswith(_WOOD_FAMILY_PREFIXES) and not path.endswith("_leaves"):
        # Covers wooden stairs, slabs, buttons, and every other family variant.
        return "axe"
    if path in _AXE_BLOCKS or path.endswith(_AXE_BLOCK_SUFFIXES):
        return "axe"
    if path.endswith("_wool") or path.endswith("_carpet") or path == "cobweb":
        return None
    # Stone-like blocks and the remaining hard materials default to a pickaxe.
    return "pickaxe"


def _preferred_dig_tool(inventory: dict[str, int], block_name: str) -> str:
    family = _dig_tool_family(block_name)
    if family is None:
        return ""
    for tier in _TOOL_TIERS:
        item = f"minecraft:{tier}_{family}"
        if inventory.get(item, 0) > 0:
            return item
    return ""


def _dig_wait_seconds(block_name: str, has_tool: bool, attempt: int) -> float:
    base = 3.0 if has_tool else 9.0
    path = block_name.removeprefix("minecraft:")
    if path in {"obsidian", "crying_obsidian", "ancient_debris"}:
        base = 12.0 if has_tool else 25.0
    return min(base * (2.0 ** attempt), 30.0)


def _support_requires_sneak(name: str | None) -> bool:
    normalized = "" if name is None else name.removeprefix("minecraft:")
    exact = {
        "crafting_table", "enchanting_table", "anvil", "chipped_anvil", "damaged_anvil",
        "lever", "stonecutter", "loom", "cartography_table", "smithing_table",
        "grindstone", "bell", "jukebox", "note_block", "respawn_anchor",
    }
    suffixes = (
        "chest", "barrel", "furnace", "smoker", "blast_furnace", "shulker_box",
        "door", "trapdoor", "fence_gate", "button", "bed", "candle", "cake",
    )
    return normalized in exact or normalized.endswith(suffixes)
