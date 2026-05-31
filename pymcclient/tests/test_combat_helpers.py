from uuid import UUID

import pymcclient
from pymcclient.entities import END_CRYSTAL_ENTITY_TYPE, PLAYER_ENTITY_TYPE, EntityTracker
from pymcclient.inventory import InventorySnapshot
from pymcclient.items import ITEM_IDS_1_21_11, hotbar_slot_with_item_id
from pymcclient.combat import CombatController
from pymcclient.combat.cpvp import AnchorAction, ChaseAction, CrystalAction
from pymcclient.packets.play import (
    EntityDestroy,
    EntityStatus,
    PlayerInfoEntry,
    PlayerRemove,
    PlayerInfoUpdate,
    RelEntityMove,
    SpawnEntity,
)
from pymcclient.world_helpers import is_passable_name, is_solid_floor_name


class TinyWorld:
    def __init__(self) -> None:
        self.blocks: dict[tuple[int, int, int], str] = {}

    def get_block_info(self, x: int, y: int, z: int):
        name = self.blocks.get((x, y, z), "minecraft:air")
        return type("BlockInfo", (), {"name": name})()


def test_entity_tracker_tracks_players_and_crystals() -> None:
    tracker = EntityTracker()
    player_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    crystal_uuid = UUID("61294e50-c6fe-4b7a-b133-b1a93d8d06c3")

    tracker.handle(PlayerInfoUpdate(0x01, [PlayerInfoEntry(player_uuid, name="lojic")]))
    tracker.handle(SpawnEntity(1, player_uuid, PLAYER_ENTITY_TYPE, 1.0, 2.0, 3.0, None, None, None, None, None, b""))
    tracker.handle(SpawnEntity(2, crystal_uuid, END_CRYSTAL_ENTITY_TYPE, 4.0, 2.0, 3.0, None, None, None, None, None, b""))
    tracker.handle(RelEntityMove(1, 4096, 0, 0, True))

    assert tracker.players()[0].name == "lojic"
    assert tracker.players()[0].position == (2.0, 2.0, 3.0)
    assert tracker.crystals()[0].entity_id == 2
    assert tracker.nearest_player((0.0, 2.0, 3.0)).entity_id == 1

    tracker.handle(EntityStatus(1, 3))
    assert tracker.players() == []
    assert tracker.players(include_dead=True)[0].dead
    tracker.handle(EntityDestroy([2]))
    assert tracker.crystals() == []


def test_entity_tracker_tracks_online_player_list() -> None:
    tracker = EntityTracker()
    first_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    second_uuid = UUID("b56d23b8-32c3-3bcf-84de-54980f4cdd28")

    tracker.handle(PlayerInfoUpdate(0x09, [
        PlayerInfoEntry(first_uuid, name="Steve", listed=True),
        PlayerInfoEntry(second_uuid, name="Alex", listed=True),
    ]))

    assert tracker.online_players() == ["Alex", "Steve"]

    tracker.handle(PlayerRemove([first_uuid]))

    assert tracker.online_players() == ["Alex"]


def test_entity_tracker_keeps_entities_during_configuration_start() -> None:
    class Client:
        def __init__(self) -> None:
            self.handlers = {}

        def on(self, name, handler):
            self.handlers.setdefault(name, []).append(handler)

        def emit(self, name, packet):
            for handler in self.handlers.get(name, []):
                handler(packet)

    client = Client()
    tracker = EntityTracker()
    tracker.attach(client)
    player_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    tracker.handle(SpawnEntity(1, player_uuid, PLAYER_ENTITY_TYPE, 1.0, 2.0, 3.0, None, None, None, None, None, b""))

    client.emit("configuration_started", None)

    assert tracker.players()[0].entity_id == 1
    client.emit("server_switch", None)
    assert tracker.players() == []


def test_entity_tracker_receives_player_info_alias_from_client() -> None:
    class Client:
        def __init__(self) -> None:
            self.handlers = {}

        def on(self, name, handler):
            self.handlers.setdefault(name, []).append(handler)

        def emit(self, name, packet):
            for handler in self.handlers.get(name, []):
                handler(packet)

    client = Client()
    tracker = EntityTracker()
    tracker.attach(client)
    player_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")

    client.emit("player_info", PlayerInfoUpdate(0x09, [PlayerInfoEntry(player_uuid, name="Steve", listed=True)]))

    assert tracker.online_players() == ["Steve"]


def test_item_and_world_semantics_are_public() -> None:
    inventory = InventorySnapshot()
    inventory.update_slot(0, 0, 36, b"\x01\x82\x0a\x00\x00")

    assert hotbar_slot_with_item_id(inventory, ITEM_IDS_1_21_11.end_crystal) == 0
    assert pymcclient.hotbar_slot_with_item_id(inventory, ITEM_IDS_1_21_11.end_crystal) == 0
    assert is_passable_name("minecraft:air")
    assert not is_passable_name("minecraft:obsidian")
    assert is_solid_floor_name("minecraft:obsidian")


def test_combat_controller_selects_non_ignored_player() -> None:
    class Client:
        position = (0.0, 0.0, 0.0)

        def __init__(self) -> None:
            self.entities = EntityTracker()

    client = Client()
    ignored_uuid = UUID("b56d23b8-32c3-3bcf-84de-54980f4cdd28")
    target_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    client.entities.handle(SpawnEntity(1, ignored_uuid, PLAYER_ENTITY_TYPE, 1.0, 0.0, 0.0, None, None, None, None, None, b""))
    client.entities.handle(SpawnEntity(2, target_uuid, PLAYER_ENTITY_TYPE, 3.0, 0.0, 0.0, None, None, None, None, None, b""))

    controller = CombatController(client)
    controller.start(ignored_uuids={str(ignored_uuid)})

    assert controller.choose_target().entity_id == 2
    assert isinstance(controller.next_action(), CrystalAction | AnchorAction | ChaseAction)


def test_combat_controller_recommends_chase_then_anchor() -> None:
    class Client:
        def __init__(self, position: tuple[float, float, float]) -> None:
            self.position = position
            self.entities = EntityTracker()

    client = Client((0.0, 0.0, 0.0))
    target_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    client.entities.handle(SpawnEntity(2, target_uuid, PLAYER_ENTITY_TYPE, 20.0, 0.0, 0.0, None, None, None, None, None, b""))
    controller = CombatController(client)
    controller.start(aggressive=True)

    assert isinstance(controller.next_action(), ChaseAction)
    client.entities.entities[2].position = (1.0, 0.0, 0.0)
    assert isinstance(controller.next_action(), AnchorAction)


def test_combat_controller_finds_crystal_and_anchor_positions() -> None:
    class Client:
        def __init__(self) -> None:
            self.position = (-3.0, 1.0, 0.0)
            self.entities = EntityTracker()
            self.world = TinyWorld()
            for x in range(-6, 7):
                for z in range(-6, 7):
                    self.world.blocks[(x, 0, z)] = "minecraft:obsidian"

    client = Client()
    target_uuid = UUID("db3c7962-ee43-3762-9f57-58ead5938af4")
    client.entities.handle(SpawnEntity(2, target_uuid, PLAYER_ENTITY_TYPE, 2.5, 1.0, 0.0, None, None, None, None, None, b""))
    controller = CombatController(client)
    controller.start(aggressive=True)
    controller.options.max_self_damage = 80.0
    action = controller.next_action()

    assert isinstance(action, ChaseAction)
    assert controller.find_crystal_base(client.entities.entities[2]) is not None
    assert controller.find_anchor_pos(client.entities.entities[2]) is not None
