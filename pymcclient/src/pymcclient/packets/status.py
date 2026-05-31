"""Status state packets."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from pymcclient.packets.registry import PacketDefinition, PacketDirection, ProtocolState
from pymcclient.protocol.types import BufferReader, BufferWriter


@dataclass(frozen=True, slots=True)
class StatusResponse:
    raw: str
    data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Ping:
    time: int


def encode_empty(_writer: BufferWriter, _packet: object = None) -> None:
    return None


def encode_ping(writer: BufferWriter, packet: Ping | int) -> None:
    value = packet.time if isinstance(packet, Ping) else int(packet)
    writer.write_i64(value)


def decode_server_info(reader: BufferReader) -> StatusResponse:
    raw = reader.read_string()
    return StatusResponse(raw=raw, data=json.loads(raw))


def decode_ping(reader: BufferReader) -> Ping:
    return Ping(time=reader.read_i64())


STATUS_PACKETS = [
    PacketDefinition(
        packet_id=0x00,
        name="server_info",
        state=ProtocolState.STATUS,
        direction=PacketDirection.TO_CLIENT,
        decoder=decode_server_info,
    ),
    PacketDefinition(
        packet_id=0x01,
        name="ping",
        state=ProtocolState.STATUS,
        direction=PacketDirection.TO_CLIENT,
        decoder=decode_ping,
    ),
    PacketDefinition(
        packet_id=0x00,
        name="ping_start",
        state=ProtocolState.STATUS,
        direction=PacketDirection.TO_SERVER,
        encoder=encode_empty,
    ),
    PacketDefinition(
        packet_id=0x01,
        name="ping",
        state=ProtocolState.STATUS,
        direction=PacketDirection.TO_SERVER,
        encoder=encode_ping,
    ),
]
