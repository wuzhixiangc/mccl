"""Handshaking state packets."""

from __future__ import annotations

from dataclasses import dataclass

from pymcclient.packets.registry import PacketDefinition, PacketDirection, ProtocolState
from pymcclient.protocol.constants import DEFAULT_SERVER_PORT, PROTOCOL_VERSION
from pymcclient.protocol.types import BufferReader, BufferWriter


@dataclass(frozen=True, slots=True)
class Handshake:
    server_host: str
    server_port: int = DEFAULT_SERVER_PORT
    next_state: int = 2
    protocol_version: int = PROTOCOL_VERSION


def encode_set_protocol(writer: BufferWriter, packet: Handshake) -> None:
    writer.write_varint(packet.protocol_version)
    writer.write_string(packet.server_host, max_chars=255)
    writer.write_u16(packet.server_port)
    writer.write_varint(packet.next_state)


def decode_set_protocol(reader: BufferReader) -> Handshake:
    return Handshake(
        protocol_version=reader.read_varint(),
        server_host=reader.read_string(max_chars=255),
        server_port=reader.read_u16(),
        next_state=reader.read_varint(),
    )


HANDSHAKING_PACKETS = [
    PacketDefinition(
        packet_id=0x00,
        name="set_protocol",
        state=ProtocolState.HANDSHAKING,
        direction=PacketDirection.TO_SERVER,
        encoder=encode_set_protocol,
        decoder=decode_set_protocol,
    ),
]
