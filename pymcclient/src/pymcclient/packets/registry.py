"""Packet registry and connection state declarations."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

from pymcclient.protocol.types import BufferReader, BufferWriter

PacketEncoder = Callable[[BufferWriter, Any], None]
PacketDecoder = Callable[[BufferReader], Any]


class ProtocolState(str, Enum):
    HANDSHAKING = "handshaking"
    STATUS = "status"
    LOGIN = "login"
    CONFIGURATION = "configuration"
    PLAY = "play"


class PacketDirection(str, Enum):
    TO_CLIENT = "to_client"
    TO_SERVER = "to_server"


@dataclass(frozen=True, slots=True)
class PacketDefinition:
    packet_id: int
    name: str
    state: ProtocolState
    direction: PacketDirection
    encoder: PacketEncoder | None = None
    decoder: PacketDecoder | None = None


@dataclass(frozen=True, slots=True)
class RawPacket:
    packet_id: int
    name: str
    payload: bytes
    state: ProtocolState
    direction: PacketDirection


class PacketRegistry:
    """Lookup table for packet names and ids."""

    def __init__(self) -> None:
        self._by_name: dict[tuple[ProtocolState, PacketDirection, str], PacketDefinition] = {}
        self._by_id: dict[tuple[ProtocolState, PacketDirection, int], PacketDefinition] = {}

    def register(self, definition: PacketDefinition) -> None:
        name_key = (definition.state, definition.direction, definition.name)
        id_key = (definition.state, definition.direction, definition.packet_id)
        self._by_name[name_key] = definition
        self._by_id[id_key] = definition

    def register_many(self, definitions: list[PacketDefinition]) -> None:
        for definition in definitions:
            self.register(definition)

    def get_by_name(
        self,
        state: ProtocolState,
        direction: PacketDirection,
        name: str,
    ) -> PacketDefinition:
        return self._by_name[(state, direction, name)]

    def get_by_id(
        self,
        state: ProtocolState,
        direction: PacketDirection,
        packet_id: int,
    ) -> PacketDefinition | None:
        return self._by_id.get((state, direction, packet_id))

    def encode(
        self,
        state: ProtocolState,
        direction: PacketDirection,
        name: str,
        value: Any = None,
    ) -> tuple[int, bytes]:
        definition = self.get_by_name(state, direction, name)
        if definition.encoder is None:
            raise KeyError(f"Packet {state.value}/{direction.value}/{name} is not encodable")
        writer = BufferWriter.create()
        definition.encoder(writer, value)
        return definition.packet_id, writer.bytes()

    def decode(
        self,
        state: ProtocolState,
        direction: PacketDirection,
        packet_id: int,
        payload: bytes,
    ) -> Any:
        definition = self.get_by_id(state, direction, packet_id)
        if definition is None or definition.decoder is None:
            name = f"unknown_0x{packet_id:02x}" if definition is None else definition.name
            return RawPacket(packet_id, name, payload, state, direction)
        return definition.decoder(BufferReader(payload))
