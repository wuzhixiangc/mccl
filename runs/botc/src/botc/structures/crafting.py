"""Tick-driven crafting-table executor for manifest recipes."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import dist
import time
from typing import Callable

from botc.structures.materials import CraftBatch, MaterialPlan


NavigateCallback = Callable[[tuple[int, int, int], float], bool]


@dataclass(slots=True)
class CraftingCoordinator:
    plan: MaterialPlan
    state: str = "FIND_TABLE"
    table_pos: tuple[int, int, int] | None = None
    batch_index: int = 0
    craft_index: int = 0
    ingredient_index: int = 0
    wait_state_id: int | None = None
    deadline: float = 0.0
    error: str = ""
    _grid_cleared: bool = False
    _batch_start_count: int = 0

    @property
    def done(self) -> bool:
        return self.state == "DONE"

    @property
    def failed(self) -> bool:
        return self.state in {"WAITING_MATERIALS", "FAILED"}

    def tick(self, client: object, navigate: NavigateCallback) -> None:
        now = time.monotonic()
        if self.state in {"DONE", "WAITING_MATERIALS", "FAILED"}:
            return
        if self.plan.missing_raw:
            self.state = "WAITING_MATERIALS"
            self.error = "missing crafting inputs"
            return
        if not self.plan.craft_batches:
            self.state = "DONE"
            return

        if self.state == "FIND_TABLE":
            origin = getattr(client, "position", None)
            tables = client.find_blocks("minecraft:crafting_table", radius=8)
            if origin is None or not tables:
                self.state = "WAITING_TABLE"
                self.error = "no crafting table found within 8 blocks"
                return
            self.table_pos = min(tables, key=lambda pos: dist(origin, pos))
            self.state = "NAVIGATE_TABLE"

        if self.state == "WAITING_TABLE":
            tables = client.find_blocks("minecraft:crafting_table", radius=8)
            if tables:
                self.table_pos = tables[0]
                self.state = "NAVIGATE_TABLE"
            return

        if self.state == "NAVIGATE_TABLE":
            assert self.table_pos is not None
            if not navigate(self.table_pos, 3.5):
                return
            client.use_block(*self.table_pos)
            self.state = "OPENING"
            self.deadline = now + 5.0
            return

        if self.state == "OPENING":
            if getattr(client, "inventory").is_crafting_table_window():
                self.state = "CLEAR_GRID"
                return
            if now >= self.deadline:
                self.state = "FAILED"
                self.error = "crafting table did not open"
            return

        if self.state == "WAIT_UPDATE":
            state_id = int(getattr(client, "current_window_state_id", 0))
            if self.wait_state_id is not None and state_id == self.wait_state_id and now < self.deadline:
                return
            if now >= self.deadline:
                self.state = "FAILED"
                self.error = "inventory update timed out during crafting"
                return
            self.wait_state_id = None
            self.state = "FILL" if self._grid_cleared else "CLEAR_GRID"
            return

        if self.state == "CLEAR_GRID":
            occupied = [
                slot
                for slot, item in client.get_open_window_slots().items()
                if 1 <= slot <= 9 and not item.is_empty
            ]
            if occupied:
                old_state = int(client.current_window_state_id)
                client.quick_move_slot(occupied[0], window_id=client.current_window_id)
                self._wait_for_update(old_state, now)
                return
            self._grid_cleared = True
            self.ingredient_index = 0
            self.state = "FILL"

        if self.batch_index >= len(self.plan.craft_batches):
            if getattr(client, "current_window_id", None) is not None:
                client.close_container(client.current_window_id)
            self.state = "DONE"
            return

        batch = self.plan.craft_batches[self.batch_index]
        if self.state == "FILL":
            placements = _ingredient_placements(batch)
            if self.ingredient_index >= len(placements):
                self.state = "TAKE_OUTPUT"
                self.deadline = now + 5.0
                return
            grid_slot, ingredient = placements[self.ingredient_index]
            try:
                source_player_slot = client.find_inventory_item_slot(ingredient)
            except ValueError:
                self.state = "WAITING_MATERIALS"
                self.error = f"crafting ingredient disappeared: {ingredient}"
                return
            old_state = int(client.current_window_state_id)
            client.put_one_item_in_crafting_slot(source_player_slot, grid_slot)
            self.ingredient_index += 1
            self._wait_for_update(old_state, now)
            return

        if self.state == "TAKE_OUTPUT":
            output = client.get_open_window_slots().get(0)
            if output is None or output.is_empty:
                if now >= self.deadline:
                    self.state = "FAILED"
                    self.error = f"recipe produced no output: {batch.recipe.output}"
                return
            old_state = int(client.current_window_state_id)
            self._batch_start_count = client.get_item_count(batch.recipe.output)
            client.take_crafting_output(all_available=False)
            self.state = "VERIFY_OUTPUT"
            self.wait_state_id = old_state
            self.deadline = now + 5.0
            return

        if self.state == "VERIFY_OUTPUT":
            if client.get_item_count(batch.recipe.output) > self._batch_start_count:
                self.craft_index += 1
                self._grid_cleared = False
                if self.craft_index >= batch.crafts:
                    self.batch_index += 1
                    self.craft_index = 0
                self.state = "CLEAR_GRID"
                return
            if now >= self.deadline:
                self.state = "FAILED"
                self.error = f"crafted output was not received: {batch.recipe.output}"

    def status_dict(self) -> dict[str, object]:
        return {
            "state": self.state,
            "batch": self.batch_index,
            "batch_total": len(self.plan.craft_batches),
            "craft": self.craft_index,
            "error": self.error,
            "table": self.table_pos,
        }

    def _wait_for_update(self, old_state: int, now: float) -> None:
        self.state = "WAIT_UPDATE"
        self.wait_state_id = old_state
        self.deadline = now + 5.0


def _ingredient_placements(batch: CraftBatch) -> list[tuple[int, str]]:
    recipe = batch.recipe
    placements: list[tuple[int, str]] = []
    if recipe.kind == "crafting_shapeless":
        for index, ingredient in enumerate(item for item in recipe.ingredients if item):
            placements.append((index + 1, ingredient))
        return placements
    for index, ingredient in enumerate(recipe.ingredients):
        if ingredient is None:
            continue
        row, column = divmod(index, recipe.width)
        placements.append((1 + row * 3 + column, ingredient))
    return placements
