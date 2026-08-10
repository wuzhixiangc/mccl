from __future__ import annotations

import gzip
import hashlib
import json

import pytest

from pymcclient import MinecraftClient
from pymcclient.entities import TrackedEntity

from botc.minecraft import BotC, BotConfig, BotTaskController, ChatCommand, ChildBotRunner
from botc.structures.builder import StructureBuildTask, _dig_tool_family, _preferred_dig_tool
from botc.structures.materials import plan_materials
from botc.structures.model import StructureManifest
from botc.structures.planner import plan_build
from botc.structures.storage import StructureRepository
import botc.minecraft as minecraft
import botc.structures.storage as structure_storage


def manifest_dict(
    *,
    name: str = "minecraft:test_house",
    block_name: str = "minecraft:stone",
    state_id: int = 1,
    placement_item: str = "minecraft:stone",
) -> dict:
    return {
        "schema": "botc.structure.v1",
        "name": name,
        "data_version": 4325,
        "minecraft_version": "1.21.11",
        "size": [1, 1, 1],
        "palette": [
            {
                "name": block_name,
                "properties": {},
                "runtime_state_id": state_id,
                "placement_item": placement_item,
                "support": "placeable",
                "unsupported_reason": "",
            }
        ],
        "blocks": [{"pos": [0, 0, 0], "state": 0}],
        "entities": [],
        "recipes": [],
        "metadata": {},
    }


def store_manifest(repository: StructureRepository, payload: dict, *, token_hash: str = "abc123", owner: str = "Alice"):
    compressed = gzip.compress(json.dumps(payload).encode())
    return repository.store(
        token_hash=token_hash,
        owner=owner,
        name=payload["name"],
        compressed=compressed,
        expected_sha256=hashlib.sha256(compressed).hexdigest(),
    )


def test_manifest_validation_and_owner_storage(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())

    assert record.block_count == 1
    assert repository.load(token_hash="abc123", name="test_house").palette[0].runtime_state_id == 1
    assert repository.get_record_for_owner(owner="alice", name="test_house").token_hash == "abc123"
    with pytest.raises(KeyError):
        repository.get_record_for_owner(owner="Bob", name="test_house")


def test_structure_repository_enforces_per_token_quota(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    monkeypatch.setattr(structure_storage, "MAX_STRUCTURES_PER_TOKEN", 1)
    store_manifest(repository, manifest_dict(name="minecraft:first"))

    with pytest.raises(ValueError, match="quota"):
        store_manifest(repository, manifest_dict(name="minecraft:second"))


def test_material_plan_expands_oak_stairs_to_logs() -> None:
    payload = manifest_dict(block_name="minecraft:oak_stairs", state_id=123, placement_item="minecraft:oak_stairs")
    payload["blocks"] = [{"pos": [0, 0, 0], "state": 0} for _ in range(4)]
    payload["size"] = [4, 1, 1]
    for index, block in enumerate(payload["blocks"]):
        block["pos"] = [index, 0, 0]
    manifest = StructureManifest.from_dict(payload)

    ready = plan_materials(manifest, {"minecraft:oak_log": 2})
    missing = plan_materials(manifest, {"minecraft:oak_log": 1})

    assert ready.ready
    assert [(batch.recipe.output, batch.crafts) for batch in ready.craft_batches] == [
        ("minecraft:oak_planks", 2),
        ("minecraft:oak_stairs", 1),
    ]
    assert missing.missing_raw == {"minecraft:oak_log": 1}


def test_material_plan_crafts_stone_bricks_from_stone_without_manifest_recipe() -> None:
    payload = manifest_dict(
        block_name="minecraft:stone_bricks",
        state_id=1891,
        placement_item="minecraft:stone_bricks",
    )
    payload["blocks"] = [{"pos": [index, 0, 0], "state": 0} for index in range(4)]
    payload["size"] = [4, 1, 1]
    payload["recipes"] = []
    manifest = StructureManifest.from_dict(payload)

    ready = plan_materials(manifest, {"minecraft:stone": 4})
    missing = plan_materials(manifest, {"minecraft:stone": 3})

    assert ready.ready
    assert [(batch.recipe.output, batch.crafts) for batch in ready.craft_batches] == [
        ("minecraft:stone_bricks", 1),
    ]
    assert missing.missing_raw == {"minecraft:stone": 1}


def test_planner_orders_support_before_attached_blocks() -> None:
    payload = manifest_dict()
    payload["size"] = [2, 1, 1]
    payload["palette"].append(
        {
            "name": "minecraft:oak_button",
            "properties": {"face": "wall", "facing": "east"},
            "runtime_state_id": 999,
            "placement_item": "minecraft:oak_button",
            "support": "placeable",
            "unsupported_reason": "",
        }
    )
    payload["blocks"] = [{"pos": [1, 0, 0], "state": 1}, {"pos": [0, 0, 0], "state": 0}]
    steps = plan_build(StructureManifest.from_dict(payload), (10, 64, 10))

    assert [step.palette.name for step in steps] == ["minecraft:stone", "minecraft:oak_button"]
    assert steps[0].world_pos == (10, 64, 10)


def test_builder_waits_for_materials_and_persists_checkpoint(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (0.0, 64.0, 0.0)
    client.world.set_block(0, 64, 0, 0)
    client.world.set_block(0, 63, 0, 1)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))

    task.tick(client, lambda _target, _stop: True)
    task.tick(client, lambda _target, _stop: True)

    assert task.status == "WAITING_MATERIALS"
    assert task.status_dict()["missing_materials"] == {"minecraft:stone": 1}
    checkpoint = repository.load_latest_checkpoint(owner="Alice", child="botAlice", structure_name=manifest.name)
    assert checkpoint is not None
    assert checkpoint["origin"] == (0, 64, 0)
    assert checkpoint["status"] == "WAITING_MATERIALS"


def test_builder_moves_to_reachable_stand_before_placing(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (0.5, 64.0, 0.5)
    for x in range(-2, 7):
        for z in range(-2, 3):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (4, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    movements: list[tuple[tuple[int, int, int], float]] = []

    task.tick(client, lambda target, stop: movements.append((target, stop)) or False)

    assert movements
    stand, stop = movements[0]
    assert stand != (4, 64, 0)
    assert stop == pytest.approx(0.05)
    client.position = (stand[0] + 0.5, float(stand[1]), stand[2] + 0.5)
    assert task._can_place_from_current_position(client, (4, 63, 0), (0.5, 1.0, 0.5))


def test_builder_moves_out_of_its_own_target_collision_box(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (0.5, 64.0, 0.5)
    for x in range(-3, 4):
        for z in range(-3, 4):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    movements: list[tuple[tuple[int, int, int], float]] = []

    task.tick(client, lambda target, stop: movements.append((target, stop)) or False)

    assert movements
    assert movements[0][0] != (0, 64, 0)
    stand = movements[0][0]
    assert not task._player_intersects_block(
        (stand[0] + 0.5, float(stand[1]), stand[2] + 0.5),
        (0, 64, 0),
    )


def test_builder_keeps_selected_stand_while_crossing_block_boundary(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (-849.896, 68.0, -724.5)
    for x in range(-854, -846):
        for z in range(-728, -721):
            client.world.set_block(x, 67, z, 1)
            client.world.set_block(x, 68, z, 0)
            client.world.set_block(x, 69, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (-850, 68, -725))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    movements: list[tuple[int, int, int]] = []

    task.tick(client, lambda target, _stop: movements.append(target) or False)
    first_stand = movements[-1]
    target_x = task.steps[0].world_pos[0]
    crossed_x = first_stand[0] + (0.974 if first_stand[0] < target_x else 0.026)
    client.position = (crossed_x, float(first_stand[1]), first_stand[2] + 0.5)
    task.tick(client, lambda target, _stop: movements.append(target) or False)

    assert movements == [first_stand, first_stand]
    assert task.placement_stand == first_stand


def test_builder_rejects_arrived_stand_that_cannot_place(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (0.5, 64.0, 0.5)
    for x in range(-3, 4):
        for z in range(-3, 4):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    monkeypatch.setattr(
        StructureBuildTask,
        "_can_place_from_current_position",
        lambda _self, _client, _support, _cursor, **_kwargs: False,
    )
    movements: list[tuple[int, int, int]] = []

    task.tick(client, lambda target, _stop: movements.append(target) or True)
    rejected = next(iter(task._rejected_stands.values()))
    first_stand = movements[-1]
    assert first_stand in rejected
    assert task.placement_stand is None

    task.tick(client, lambda target, _stop: movements.append(target) or False)
    assert movements[-1] != first_stand


def test_runner_resets_navigation_when_structure_retry_target_changes(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (-849.896, 68.0, -724.5)
    for x in range(-854, -846):
        for z in range(-728, -721):
            client.world.set_block(x, 67, z, 1)
            client.world.set_block(x, 68, z, 0)
            client.world.set_block(x, 69, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (-850, 68, -725))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    runner.structure_task = task
    controller = BotTaskController()
    controller.path_state.path = [(99, 68, 99)]
    controller.path_state.target = (99, 68, 99)
    reset_calls: list[str] = []

    def fake_reset(self, reason, *args):
        reset_calls.append(reason % args if args else reason)
        self.path_state.reset()
        self.physics.reset_navigation()

    monkeypatch.setattr(BotTaskController, "_reset_navigation", fake_reset)
    monkeypatch.setattr(BotTaskController, "_path_step_towards", lambda *_args, **_kwargs: False)

    runner._tick_structure_task(client, controller)
    assert len(reset_calls) == 1
    assert controller.path_state.path == []

    task.retries[0] = 1
    runner._tick_structure_task(client, controller)
    assert len(reset_calls) == 2


def test_builder_aims_at_support_face_before_placing(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (2.5, 64.0, 0.5)
    for x in range(-2, 4):
        for z in range(-2, 3):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    monkeypatch.setattr(StructureBuildTask, "_select_item", lambda _self, _client, _item: 0)
    look_calls: list[tuple[float, float]] = []
    use_calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(MinecraftClient, "look", lambda _self, yaw, pitch, **_kwargs: look_calls.append((yaw, pitch)))
    monkeypatch.setattr(MinecraftClient, "select_hotbar_slot", lambda _self, _slot: None)
    monkeypatch.setattr(
        MinecraftClient,
        "use_block",
        lambda _self, *args, **kwargs: use_calls.append((*args, kwargs)),
    )

    task.tick(client, lambda _target, _stop: True)

    assert task.status == "AIMING"
    assert look_calls[0][0] == pytest.approx(90.0)
    assert look_calls[0][1] > 0.0
    assert use_calls == []

    task._aim_deadline = 0.0
    task.tick(client, lambda _target, _stop: True)

    assert task.status == "VERIFYING"
    assert len(use_calls) == 1


def test_builder_stands_on_correct_side_for_horizontal_facing_block(tmp_path, monkeypatch) -> None:
    payload = manifest_dict(
        block_name="minecraft:stone_stairs",
        state_id=999,
        placement_item="minecraft:stone_stairs",
    )
    payload["palette"][0]["properties"] = {
        "facing": "east",
        "half": "bottom",
        "shape": "straight",
        "waterlogged": "false",
    }
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(payload)
    client = MinecraftClient("localhost")
    client.position = (2.5, 64.0, 0.5)
    client.rotation = (0.0, 0.0)
    for x in range(-5, 6):
        for z in range(-5, 6):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    monkeypatch.setattr(StructureBuildTask, "_select_item", lambda _self, _client, _item: 0)
    monkeypatch.setattr(MinecraftClient, "select_hotbar_slot", lambda _self, _slot: None)
    looks: list[tuple[float, float]] = []
    uses: list[tuple[object, ...]] = []

    def record_look(instance, yaw, pitch, **_kwargs):
        looks.append((yaw, pitch))
        instance.rotation = (yaw, pitch)

    monkeypatch.setattr(MinecraftClient, "look", record_look)
    monkeypatch.setattr(
        MinecraftClient,
        "use_block",
        lambda _self, *args, **kwargs: uses.append((*args, kwargs)),
    )
    movements: list[tuple[int, int, int]] = []

    # Bot starts east of the target; a stair facing east requires the player to
    # face east, so it must relocate to a stand west of the click point.
    task.tick(client, lambda target, _stop: movements.append(target) or False)

    assert task.placement_rule == "horizontal_facing"
    assert task.placement_yaw == pytest.approx(-90.0)
    assert movements
    stand = movements[-1]
    assert stand[0] < 0

    client.position = (stand[0] + 0.5, float(stand[1]), stand[2] + 0.5)
    task.tick(client, lambda _target, _stop: True)

    assert task.status == "AIMING"
    look_yaw = looks[-1][0]
    assert abs((look_yaw - (-90.0) + 180.0) % 360.0 - 180.0) <= 40.0

    task._aim_deadline = 0.0
    task.tick(client, lambda _target, _stop: True)

    assert len(uses) == 1
    assert task.status == "VERIFYING"


def test_preflight_reports_neighbor_derived_stair_shape_as_unsupported(tmp_path) -> None:
    payload = manifest_dict(
        block_name="minecraft:stone_stairs",
        state_id=999,
        placement_item="minecraft:stone_stairs",
    )
    payload["palette"][0]["properties"] = {
        "facing": "north",
        "half": "bottom",
        "shape": "inner_left",
        "waterlogged": "false",
    }
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(payload)
    client = MinecraftClient("localhost")
    client.position = (0.5, 64.0, 0.5)
    client.world.set_block(0, 63, 0, 1)
    client.world.set_block(0, 64, 0, 0)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))

    task.tick(client, lambda _target, _stop: True)

    assert "neighbor-derived shape=inner_left" in task.unsupported["block:0"]


def test_builder_digs_wrong_existing_block_with_tool_then_places(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (2.5, 64.0, 0.5)
    planks_state = min(client.world.block_registry.states_for_name("minecraft:oak_planks"))
    for x in range(-3, 4):
        for z in range(-3, 4):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    client.world.set_block(0, 64, 0, planks_state)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    monkeypatch.setattr(
        "botc.structures.builder.inventory_counts",
        lambda _client: {"minecraft:iron_axe": 1, "minecraft:stone": 4},
    )
    selected_items: list[str] = []

    def fake_select_item(_self, _client, item):
        selected_items.append(item)
        return 0

    monkeypatch.setattr(StructureBuildTask, "_select_item", fake_select_item)
    monkeypatch.setattr(MinecraftClient, "select_hotbar_slot", lambda _self, _slot: None)
    monkeypatch.setattr(
        MinecraftClient,
        "look",
        lambda instance, yaw, pitch, **_kwargs: setattr(instance, "rotation", (yaw, pitch)),
    )
    digs: list[tuple[int, int, int]] = []
    stops: list[tuple[int, int, int]] = []
    swings: list[bool] = []
    monkeypatch.setattr(
        MinecraftClient, "start_digging", lambda _self, *pos, **_kwargs: digs.append(pos)
    )
    monkeypatch.setattr(
        MinecraftClient, "stop_digging", lambda _self, *pos, **_kwargs: stops.append(pos)
    )
    monkeypatch.setattr(
        MinecraftClient, "swing", lambda _self, *_args, **_kwargs: swings.append(True)
    )

    task.tick(client, lambda _target, _stop: True)

    assert task.status == "REMOVING_MISPLACED"
    assert digs == [(0, 64, 0)]
    assert selected_items[0] == "minecraft:iron_axe"
    assert task.status_dict()["dig_tool"] == "minecraft:iron_axe"
    assert swings

    task._dig_wait_until = 0.0
    task.tick(client, lambda _target, _stop: True)
    assert stops == [(0, 64, 0)]
    assert len(swings) >= 2

    client.world.set_block(0, 64, 0, 0)
    task.tick(client, lambda _target, _stop: True)
    assert task.status == "BUILDING"
    assert task.blocked == {}


def _top_half_stair_task(tmp_path, *, helper_items: tuple[str, ...]) -> tuple[StructureBuildTask, MinecraftClient]:
    payload = manifest_dict(
        block_name="minecraft:oak_stairs",
        state_id=999,
        placement_item="minecraft:oak_stairs",
    )
    payload["palette"][0]["properties"] = {
        "facing": "east",
        "half": "top",
        "shape": "straight",
        "waterlogged": "false",
    }
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(payload)
    client = MinecraftClient("localhost")
    client.position = (2.5, 64.0, 0.5)
    for x in range(-4, 5):
        for z in range(-4, 5):
            client.world.set_block(x, 63, z, 1)
            for y in range(64, 68):
                client.world.set_block(x, y, z, 0)
    task = StructureBuildTask(
        repository,
        "abc123",
        "Alice",
        "botAlice",
        manifest,
        (0, 64, 0),
        helper_items=helper_items,
    )
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    return task, client


def test_top_half_block_never_clicks_the_top_face_and_plans_side_helpers(tmp_path) -> None:
    task, client = _top_half_stair_task(tmp_path, helper_items=("minecraft:dirt",))

    # The only solid neighbor is the ground below; clicking its top face can
    # never produce half=top, so no direct placement context may exist.
    assert task._placement_context(client, task.steps[0]) is None

    task.tick(client, lambda _target, _stop: True)

    assert task.status == "PLACING_HELPERS"
    assert task.helper_plan == [(-1, 64, 0)]


def test_top_half_block_without_helpers_reports_helper_hint(tmp_path) -> None:
    task, client = _top_half_stair_task(tmp_path, helper_items=())

    task.tick(client, lambda _target, _stop: True)

    assert "declare helpers=" in task.blocked[0]


def test_top_half_block_uses_side_helper_with_upper_cursor(tmp_path) -> None:
    task, client = _top_half_stair_task(tmp_path, helper_items=("minecraft:dirt",))
    dirt_state = min(client.world.block_registry.states_for_name("minecraft:dirt"))
    client.world.set_block(-1, 64, 0, dirt_state)

    context = task._placement_context(client, task.steps[0])

    assert context is not None
    assert context.support == (-1, 64, 0)
    assert context.cursor[1] == pytest.approx(0.8)


def test_dig_tool_family_prefers_axe_for_wooden_variants() -> None:
    assert _dig_tool_family("minecraft:oak_stairs") == "axe"
    assert _dig_tool_family("minecraft:dark_oak_slab") == "axe"
    assert _dig_tool_family("minecraft:stone_stairs") == "pickaxe"
    assert _dig_tool_family("minecraft:dirt") == "shovel"
    inventory = {"minecraft:iron_pickaxe": 1, "minecraft:iron_axe": 1}
    assert _preferred_dig_tool(inventory, "minecraft:oak_stairs") == "minecraft:iron_axe"
    assert _preferred_dig_tool(inventory, "minecraft:cobblestone") == "minecraft:iron_pickaxe"


def test_preflight_plans_breakable_obstruction_but_blocks_bedrock(tmp_path) -> None:
    payload = manifest_dict()
    payload["size"] = [2, 1, 1]
    payload["palette"].append({**payload["palette"][0], "runtime_state_id": 2})
    payload["blocks"] = [{"pos": [0, 0, 0], "state": 0}, {"pos": [1, 0, 0], "state": 1}]
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(payload)
    client = MinecraftClient("localhost")
    client.position = (0.5, 64.0, 0.5)
    planks_state = min(client.world.block_registry.states_for_name("minecraft:oak_planks"))
    bedrock_state = min(client.world.block_registry.states_for_name("minecraft:bedrock"))
    client.world.set_block(0, 63, 0, 1)
    client.world.set_block(1, 63, 0, 1)
    client.world.set_block(0, 64, 0, planks_state)
    client.world.set_block(1, 64, 0, bedrock_state)
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))

    task.tick(client, lambda _target, _stop: True)

    assert 0 in task.planned
    assert "existing unbreakable block bedrock" in task.blocked[1]


def test_helper_planner_builds_minimal_vertical_support_chain(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (1.5, 64.0, 0.5)
    for y in range(64, 68):
        client.world.set_block(0, y, 0, 0)
    client.world.set_block(0, 63, 0, 1)
    task = StructureBuildTask(
        repository,
        "abc123",
        "Alice",
        "botAlice",
        manifest,
        (0, 66, 0),
        helper_items=("minecraft:dirt",),
    )

    assert task._plan_helper_chain(client, (0, 66, 0)) == [(0, 64, 0), (0, 65, 0)]


def test_builder_plans_access_ramp_instead_of_two_block_jump(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (2.5, 64.0, 0.5)
    for x in range(-4, 5):
        for z in range(-4, 5):
            client.world.set_block(x, 63, z, 1)
            for y in range(64, 69):
                client.world.set_block(x, y, z, 0)
    # Existing structure block below the target makes y=66 a valid standing
    # surface, but it is not directly reachable from y=64.
    client.world.set_block(0, 65, 0, 1)
    task = StructureBuildTask(
        repository,
        "abc123",
        "Alice",
        "botAlice",
        manifest,
        (0, 66, 0),
        helper_items=("minecraft:dirt",),
    )
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    monkeypatch.setattr(
        StructureBuildTask,
        "_can_place_from_current_position",
        lambda _self, _client, _support, _cursor, **_kwargs: False,
    )
    monkeypatch.setattr(
        StructureBuildTask,
        "_placement_stand_target",
        lambda _self, _client, _support, _cursor, **_kwargs: (0, 66, 0),
    )
    navigation: list[tuple[int, int, int]] = []

    task.tick(client, lambda target, _stop: navigation.append(target) or False)

    assert task.status == "PLACING_HELPERS"
    assert navigation == []
    assert len(task.helper_plan) == 1
    ramp = task.helper_plan[0]
    assert ramp[1] == 64
    assert abs(ramp[0]) + abs(ramp[2]) == 1


def test_helper_planner_never_uses_structure_coordinates(tmp_path) -> None:
    payload = manifest_dict()
    payload["size"] = [1, 3, 1]
    payload["blocks"] = [
        {"pos": [0, 1, 0], "state": 0},
        {"pos": [0, 2, 0], "state": 0},
    ]
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(payload)
    client = MinecraftClient("localhost")
    client.position = (1.5, 64.0, 0.5)
    for x in range(-1, 2):
        client.world.set_block(x, 63, 0, 1)
        for y in range(64, 67):
            client.world.set_block(x, y, 0, 0)
    task = StructureBuildTask(
        repository,
        "abc123",
        "Alice",
        "botAlice",
        manifest,
        (0, 64, 0),
        helper_items=("minecraft:dirt",),
    )

    chain = task._plan_helper_chain(client, (0, 66, 0))

    assert chain
    assert (0, 65, 0) not in chain
    assert (0, 66, 0) not in chain


def test_helper_placement_waits_for_full_declared_material_budget(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (1.5, 64.0, 0.5)
    task = StructureBuildTask(
        repository,
        "abc123",
        "Alice",
        "botAlice",
        manifest,
        (0, 66, 0),
        helper_items=("minecraft:dirt",),
    )
    task.helper_plan = [(0, 64, 0), (0, 65, 0)]
    task.status = "PLACING_HELPERS"
    monkeypatch.setattr("botc.structures.builder.inventory_counts", lambda _client: {"minecraft:dirt": 1})

    task.tick(client, lambda _target, _stop: True)

    assert task.status == "WAITING_MATERIALS"
    assert task.status_dict()["missing_materials"] == {"minecraft:dirt": 1}


def test_helper_lifecycle_places_checkpoints_and_removes_owned_block(tmp_path, monkeypatch) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (1.5, 64.0, 0.5)
    client.world.set_block(0, 63, 0, 1)
    client.world.set_block(0, 64, 0, 0)
    dirt_state = min(client.world.block_registry.states_for_name("minecraft:dirt"))
    task = StructureBuildTask(
        repository,
        "abc123",
        "Alice",
        "botAlice",
        manifest,
        (0, 66, 0),
        helper_items=("minecraft:dirt",),
    )
    task.steps = ()
    task.helper_plan = [(0, 64, 0)]
    task.status = "PLACING_HELPERS"
    monkeypatch.setattr("botc.structures.builder.inventory_counts", lambda _client: {"minecraft:dirt": 2})
    monkeypatch.setattr(StructureBuildTask, "_select_item", lambda _self, _client, _item: 0)
    monkeypatch.setattr(MinecraftClient, "select_hotbar_slot", lambda _self, _slot: None)
    monkeypatch.setattr(
        MinecraftClient,
        "look",
        lambda instance, yaw, pitch, **_kwargs: setattr(instance, "rotation", (yaw, pitch)),
    )
    monkeypatch.setattr(
        MinecraftClient,
        "use_block",
        lambda _self, *_args, **_kwargs: client.world.set_block(0, 64, 0, dirt_state),
    )
    monkeypatch.setattr(MinecraftClient, "start_digging", lambda _self, *_args, **_kwargs: None)
    monkeypatch.setattr(MinecraftClient, "stop_digging", lambda _self, *_args, **_kwargs: None)
    monkeypatch.setattr(MinecraftClient, "swing", lambda _self, *_args, **_kwargs: None)

    task.tick(client, lambda _target, _stop: True)
    task._aim_deadline = 0.0
    task.tick(client, lambda _target, _stop: True)
    task.tick(client, lambda _target, _stop: True)

    assert task.helpers_placed == [((0, 64, 0), "minecraft:dirt")]
    checkpoint = task.checkpoint_state()
    restored = StructureBuildTask.from_checkpoint(
        repository,
        manifest,
        {
            "token_hash": "abc123",
            "owner": "Alice",
            "child": "botAlice",
            "origin": (0, 66, 0),
            "run_id": task.run_id,
            "state": checkpoint,
        },
    )
    assert restored.helper_items == ("minecraft:dirt",)
    assert restored.helpers_placed == [((0, 64, 0), "minecraft:dirt")]

    task.tick(client, lambda _target, _stop: True)
    task._helper_dig_started_at = 0.0
    task.tick(client, lambda _target, _stop: True)
    client.world.set_block(0, 64, 0, 0)
    task.tick(client, lambda _target, _stop: True)
    task.tick(client, lambda _target, _stop: True)

    assert task.helpers_placed == []
    assert task.status == "COMPLETED"


def test_planner_marks_upper_multiblock_state_as_verification_only() -> None:
    payload = manifest_dict(block_name="minecraft:oak_door", state_id=100, placement_item="minecraft:oak_door")
    payload["size"] = [1, 2, 1]
    payload["palette"][0]["properties"] = {"half": "lower", "facing": "north", "hinge": "left", "open": "false"}
    payload["palette"].append(
        {
            **payload["palette"][0],
            "runtime_state_id": 101,
            "properties": {"half": "upper", "facing": "north", "hinge": "left", "open": "false"},
        }
    )
    payload["blocks"] = [{"pos": [0, 0, 0], "state": 0}, {"pos": [0, 1, 0], "state": 1}]

    steps = plan_build(StructureManifest.from_dict(payload), (0, 64, 0))

    assert [step.requires_placement for step in steps] == [True, False]


def test_builder_waits_instead_of_placing_through_entity(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    manifest = StructureManifest.from_dict(manifest_dict())
    client = MinecraftClient("localhost")
    client.position = (2.5, 64.0, 0.5)
    for x in range(-2, 4):
        for z in range(-2, 3):
            client.world.set_block(x, 63, z, 1)
            client.world.set_block(x, 64, z, 0)
            client.world.set_block(x, 65, z, 0)
    client.entities.entities[7] = TrackedEntity(
        entity_id=7,
        uuid=None,
        entity_type=130,
        position=(0.5, 64.0, 0.5),
        type_name="minecraft:cow",
        type_kind="animal",
        category="Passive mobs",
    )
    task = StructureBuildTask(repository, "abc123", "Alice", "botAlice", manifest, (0, 64, 0))
    task.planned.add(0)
    task.steps = plan_build(manifest, task.origin, include_indices=task.planned)
    task.status = "BUILDING"
    movements = []

    task.tick(client, lambda target, stop: movements.append((target, stop)) or False)

    assert task.status == "WAITING_ENTITY"
    assert task._entity_wait_description == "minecraft:cow"
    assert movements == []


def test_root_structure_control_enforces_child_owner(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    bot = BotC(BotConfig(username="root"))
    bot.set_structure_repository(repository)
    child = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    bot._managed_bots["botalice"] = child

    message = bot._control_structure(
        ChatCommand("load_structure", "botAlice test_house", "Alice", "<Alice> !load_structure botAlice test_house")
    )

    queued = child.actions.get_nowait()
    assert message == "Queued load_structure for botAlice."
    assert queued.kind == "load_structure"
    assert queued.message == f"{record.token_hash} minecraft:test_house"
    bot._control_structure(
        ChatCommand("load_structure", "botAlice test_house fresh", "Alice", "")
    )
    fresh = child.actions.get_nowait()
    assert fresh.message == f"{record.token_hash} minecraft:test_house fresh"
    bot._control_structure(
        ChatCommand("load_structure", "botAlice test_house speed=0.12", "Alice", "")
    )
    speed = child.actions.get_nowait()
    assert speed.message == f"{record.token_hash} minecraft:test_house speed=0.12"
    with pytest.raises(PermissionError):
        bot._control_structure(
            ChatCommand("load_structure", "botAlice test_house", "Bob", "<Bob> !load_structure botAlice test_house")
        )


def test_child_starts_structure_at_current_feet(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    client = MinecraftClient("localhost")
    client.position = (12.9, 70.0, -3.1)
    controller = BotTaskController()
    command = ChatCommand(
        "load_structure",
        f"{record.token_hash} {record.name}",
        "Alice",
        "",
        prefix="structure_internal",
    )

    result = runner._execute_structure_action(client, command, controller)

    assert "started" in result
    assert runner.structure_task is not None
    assert runner.structure_task.origin == (12, 70, -4)
    assert controller.physics_enabled is True

    status = runner._execute_structure_action(
        client,
        ChatCommand("load_structure_status", "", "Alice", "", prefix="structure_internal"),
        controller,
    )
    stopped = runner._execute_structure_action(
        client,
        ChatCommand("load_structure_stop", "", "Alice", "", prefix="structure_internal"),
        controller,
    )
    assert "state=PREFLIGHT" in status
    assert "stop requested" in stopped
    assert runner.structure_task.stop_requested


def test_child_applies_structure_movement_speed(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    client = MinecraftClient("localhost")
    client.position = (0.5, 64.0, 0.5)
    controller = BotTaskController()

    result = runner._execute_structure_action(
        client,
        ChatCommand(
            "load_structure",
            f"{record.token_hash} {record.name} speed=0.12",
            "Alice",
            "",
            prefix="structure_internal",
        ),
        controller,
    )

    assert controller.walk_speed == 0.12
    assert controller.fly_speed == 0.12
    assert "speed=0.12" in result


def test_structure_audit_records_start_and_runtime_state(tmp_path, monkeypatch) -> None:
    audit_path = tmp_path / "structure_audit.ndjson"
    monkeypatch.setenv("BOTC_STRUCTURE_AUDIT", "1")
    monkeypatch.setattr(minecraft, "STRUCTURE_AUDIT_LOG_PATH", audit_path)
    monkeypatch.setattr(minecraft, "DEFAULT_STRUCTURE_AUDIT_LOG_PATH", audit_path)
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    client = MinecraftClient("localhost")
    client.position = (12.9, 70.0, -3.1)
    controller = BotTaskController()

    runner._execute_structure_action(
        client,
        ChatCommand(
            "load_structure",
            f"{record.token_hash} {record.name} fresh",
            "Alice",
            "",
            prefix="structure_internal",
        ),
        controller,
    )
    minecraft.flush_hot_path_audit()

    records = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert records[-1]["event"] == "task_started"
    assert records[-1]["run_id"] == runner.structure_task.run_id
    assert records[-1]["client_position"] == [12.9, 70.0, -3.1]
    assert records[-1]["fresh"] is True


def test_child_resumes_noncompleted_checkpoint_at_original_origin(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    repository.save_checkpoint(
        run_id="old-run",
        token_hash=record.token_hash,
        owner="Alice",
        child="botAlice",
        structure_name=record.name,
        origin=(1, 64, 2),
        state={"placed": [], "already_correct": [], "blocked": {}, "unsupported": {}},
        status="STOPPED",
    )
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    client = MinecraftClient("localhost")
    client.position = (100.0, 80.0, 100.0)

    result = runner._execute_structure_action(
        client,
        ChatCommand(
            "load_structure",
            f"{record.token_hash} {record.name}",
            "Alice",
            "",
            prefix="structure_internal",
        ),
        BotTaskController(),
    )

    assert "resumed" in result
    assert runner.structure_task is not None
    assert runner.structure_task.run_id == "old-run"
    assert runner.structure_task.origin == (1, 64, 2)


def test_child_retries_completed_checkpoint_that_contains_blocked_positions(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    repository.save_checkpoint(
        run_id="blocked-run",
        token_hash=record.token_hash,
        owner="Alice",
        child="botAlice",
        structure_name=record.name,
        origin=(1, 64, 2),
        state={
            "placed": [],
            "already_correct": [],
            "blocked": {"0": "placement verification failed"},
            "unsupported": {},
        },
        status="COMPLETED",
    )
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    client = MinecraftClient("localhost")
    client.position = (100.0, 80.0, 100.0)

    result = runner._execute_structure_action(
        client,
        ChatCommand(
            "load_structure",
            f"{record.token_hash} {record.name}",
            "Alice",
            "",
            prefix="structure_internal",
        ),
        BotTaskController(),
    )

    assert "resumed" in result
    assert runner.structure_task is not None
    assert runner.structure_task.run_id == "blocked-run"
    assert runner.structure_task.origin == (1, 64, 2)


def test_fresh_structure_run_ignores_checkpoint_and_uses_current_feet(tmp_path) -> None:
    repository = StructureRepository(tmp_path / "botc.sqlite3")
    record = store_manifest(repository, manifest_dict())
    repository.save_checkpoint(
        run_id="old-run",
        token_hash=record.token_hash,
        owner="Alice",
        child="botAlice",
        structure_name=record.name,
        origin=(1, 64, 2),
        state={"placed": [], "already_correct": [], "blocked": {}, "unsupported": {}},
        status="STOPPED",
    )
    runner = ChildBotRunner("botAlice", "Alice", BotConfig(username="botAlice"), structure_repository=repository)
    client = MinecraftClient("localhost")
    client.position = (20.9, 72.0, -8.1)

    result = runner._execute_structure_action(
        client,
        ChatCommand(
            "load_structure",
            f"{record.token_hash} {record.name} fresh",
            "Alice",
            "",
            prefix="structure_internal",
        ),
        BotTaskController(),
    )

    assert "started" in result
    assert runner.structure_task is not None
    assert runner.structure_task.run_id != "old-run"
    assert runner.structure_task.origin == (20, 72, -9)
