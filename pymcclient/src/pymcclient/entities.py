"""Runtime entity tracking helpers for Minecraft 1.21.11."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import time
from uuid import UUID
from typing import Any

from pymcclient.entity_registry import entity_info
from pymcclient.packets.play import (
    EntityDestroy,
    EntityMoveLook,
    EntityStatus,
    EntityTeleport,
    PlayerRemove,
    PlayerInfoUpdate,
    RelEntityMove,
    SpawnEntity,
    SyncEntityPosition,
)

PLAYER_ENTITY_TYPE = 155
END_CRYSTAL_ENTITY_TYPE = 45
LEGACY_END_CRYSTAL_ENTITY_TYPES = {29, 30, 31, 32, 45, 63}


@dataclass(slots=True)
class TrackedEntity:
    entity_id: int
    uuid: UUID | None
    entity_type: int | None
    position: tuple[float, float, float]
    name: str = ""
    type_name: str = ""
    type_kind: str = ""
    category: str = ""
    dead: bool = False
    first_seen: float = field(default_factory=time.time)
    last_update: float = field(default_factory=time.time)

    @property
    def is_player(self) -> bool:
        return self.entity_type == PLAYER_ENTITY_TYPE

    @property
    def is_crystal(self) -> bool:
        return self.entity_type in LEGACY_END_CRYSTAL_ENTITY_TYPES

    def distance_to(self, position: tuple[float, float, float]) -> float:
        return math.sqrt(sum((self.position[i] - position[i]) ** 2 for i in range(3)))


@dataclass(slots=True)
class EntityTracker:
    entities: dict[int, TrackedEntity] = field(default_factory=dict)
    player_names_by_uuid: dict[str, str] = field(default_factory=dict)
    online_player_names_by_uuid: dict[str, str] = field(default_factory=dict)
    player_history: dict[str, TrackedEntity] = field(default_factory=dict)

    def attach(self, client: Any) -> None:
        client.on("spawn_entity", self.handle)
        client.on("rel_entity_move", self.handle)
        client.on("entity_move_look", self.handle)
        client.on("entity_teleport", self.handle)
        client.on("sync_entity_position", self.handle)
        client.on("entity_destroy", self.handle)
        client.on("entity_status", self.handle)
        client.on("player_info", self.handle)
        client.on("player_remove", self.handle)
        client.on("server_switch", lambda _packet: self.clear_live())

    def clear_live(self) -> None:
        self.entities.clear()
        self.online_player_names_by_uuid.clear()

    def handle(self, packet: object) -> None:
        if isinstance(packet, SpawnEntity):
            self.spawn(packet)
        elif isinstance(packet, (RelEntityMove, EntityMoveLook)):
            self.move_relative(packet.entity_id, packet.dx, packet.dy, packet.dz)
        elif isinstance(packet, EntityTeleport):
            self.set_position(packet.entity_id, (packet.x, packet.y, packet.z))
        elif isinstance(packet, SyncEntityPosition):
            self.set_position(packet.entity_id, packet.position)
        elif isinstance(packet, EntityDestroy):
            for entity_id in packet.entity_ids:
                self.entities.pop(int(entity_id), None)
        elif isinstance(packet, EntityStatus):
            if packet.status == 3 and packet.entity_id in self.entities:
                self.entities[packet.entity_id].dead = True
        elif isinstance(packet, PlayerInfoUpdate):
            self.update_player_info(packet)
        elif isinstance(packet, PlayerRemove):
            self.remove_players(packet)

    def spawn(self, packet: SpawnEntity) -> TrackedEntity:
        uuid_text = str(packet.object_uuid)
        name = self.player_names_by_uuid.get(uuid_text, "")
        info = entity_info(packet.entity_type)
        entity = TrackedEntity(
            entity_id=packet.entity_id,
            uuid=packet.object_uuid,
            entity_type=packet.entity_type,
            position=(packet.x, packet.y, packet.z),
            name=name,
            type_name="" if info is None else info.name,
            type_kind="" if info is None else info.type,
            category="" if info is None else info.category,
        )
        self.entities[packet.entity_id] = entity
        if entity.is_player:
            self.player_history[uuid_text] = entity
        return entity

    def move_relative(self, entity_id: int, dx: int, dy: int, dz: int) -> None:
        entity = self.entities.get(int(entity_id))
        if entity is None:
            return
        x, y, z = entity.position
        entity.position = (x + dx / 4096.0, y + dy / 4096.0, z + dz / 4096.0)
        entity.last_update = time.time()

    def set_position(self, entity_id: int, position: tuple[float, float, float]) -> None:
        entity = self.entities.get(int(entity_id))
        if entity is None:
            return
        entity.position = tuple(float(value) for value in position)
        entity.last_update = time.time()

    def update_player_info(self, packet: PlayerInfoUpdate) -> None:
        for entry in packet.entries:
            uuid_text = str(entry.player_uuid)
            if entry.name:
                self.player_names_by_uuid[uuid_text] = entry.name
                self.online_player_names_by_uuid[uuid_text] = entry.name
            elif entry.listed is not False and uuid_text in self.player_names_by_uuid:
                self.online_player_names_by_uuid.setdefault(uuid_text, self.player_names_by_uuid[uuid_text])
            if entity := self.by_uuid(entry.player_uuid):
                entity.name = self.player_names_by_uuid.get(uuid_text, entity.name)

    def remove_players(self, packet: PlayerRemove) -> None:
        for player_uuid in packet.player_uuids:
            uuid_text = str(player_uuid)
            self.online_player_names_by_uuid.pop(uuid_text, None)

    def online_players(self) -> list[str]:
        return sorted(set(self.online_player_names_by_uuid.values()), key=str.casefold)

    def by_uuid(self, entity_uuid: UUID | str) -> TrackedEntity | None:
        uuid_text = str(entity_uuid)
        for entity in self.entities.values():
            if str(entity.uuid) == uuid_text:
                return entity
        return None

    def players(self, *, include_dead: bool = False) -> list[TrackedEntity]:
        return [
            entity
            for entity in self.entities.values()
            if entity.is_player and (include_dead or not entity.dead)
        ]

    def crystals(self) -> list[TrackedEntity]:
        return [entity for entity in self.entities.values() if entity.is_crystal and not entity.dead]

    def nearest_player(
        self,
        origin: tuple[float, float, float],
        *,
        ignore_uuids: set[str] | None = None,
        max_distance: float | None = None,
    ) -> TrackedEntity | None:
        ignore_uuids = ignore_uuids or set()
        candidates = [
            entity
            for entity in self.players()
            if str(entity.uuid) not in ignore_uuids
            and (max_distance is None or entity.distance_to(origin) <= max_distance)
        ]
        return min(candidates, key=lambda entity: entity.distance_to(origin), default=None)
