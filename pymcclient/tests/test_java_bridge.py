from __future__ import annotations

from uuid import UUID

from pymcclient.entities import END_CRYSTAL_ENTITY_TYPE, PLAYER_ENTITY_TYPE, EntityTracker
from pymcclient.java_bridge import McClientComputeBridge, build_player_snapshot, build_world_snapshot
from pymcclient.packets.play import SpawnEntity
from pymcclient.world import WorldCache


class FakeWorldSnapshot:
    def __init__(self, xs, ys, zs, names) -> None:
        self.xs = list(xs)
        self.ys = list(ys)
        self.zs = list(zs)
        self.names = list(names)


class FakeVec3d:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.values = (x, y, z)


class FakePlayerSnapshot:
    def __init__(self, position, rotation, on_ground: bool, health: float, selected_slot: int) -> None:
        self.position = position
        self.rotation = rotation
        self.on_ground = on_ground
        self.health = health
        self.selected_slot = selected_slot


def block_state_id(world: WorldCache, name: str) -> int:
    return min(world.block_registry.states_for_name(name))


def test_bridge_is_unavailable_without_jar() -> None:
    bridge = McClientComputeBridge("")

    assert not bridge.available
    assert "MCCLIENT_COMPUTE_JAR" in bridge.status.reason


def test_build_world_snapshot_collects_cached_blocks() -> None:
    class Client:
        def __init__(self) -> None:
            self.world = WorldCache()
            self.world.set_block(1, 64, 2, block_state_id(self.world, "stone"))

    snapshot = build_world_snapshot(Client(), FakeWorldSnapshot)

    assert (1, 64, 2, "stone") in set(zip(snapshot.xs, snapshot.ys, snapshot.zs, snapshot.names, strict=True))


def test_build_player_snapshot_defaults_health() -> None:
    class Client:
        position = (1.0, 64.0, 2.0)
        rotation = (90.0, 10.0)
        on_ground = False
        health = None
        selected_hotbar_slot = 4

    snapshot = build_player_snapshot(Client(), FakePlayerSnapshot, FakeVec3d)

    assert snapshot.position.values == (1.0, 64.0, 2.0)
    assert snapshot.rotation.values == (90.0, 10.0, 0.0)
    assert not snapshot.on_ground
    assert snapshot.health == 20.0
    assert snapshot.selected_slot == 4


def test_entity_tracker_data_is_suitable_for_bridge_snapshots() -> None:
    tracker = EntityTracker()
    player_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    crystal_uuid = UUID("61294e50-c6fe-4b7a-b133-b1a93d8d06c3")

    tracker.handle(SpawnEntity(1, player_uuid, PLAYER_ENTITY_TYPE, 1.0, 64.0, 2.0, None, None, None, None, None, b""))
    tracker.handle(SpawnEntity(2, crystal_uuid, END_CRYSTAL_ENTITY_TYPE, 2.0, 64.0, 2.0, None, None, None, None, None, b""))

    assert tracker.entities[1].is_player
    assert tracker.entities[2].is_crystal
