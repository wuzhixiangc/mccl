"""Login state packets."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from pymcclient.packets.registry import PacketDefinition, PacketDirection, ProtocolState
from pymcclient.protocol.types import BufferReader, BufferWriter


@dataclass(frozen=True, slots=True)
class LoginStart:
    username: str
    player_uuid: UUID


@dataclass(frozen=True, slots=True)
class LoginSuccess:
    uuid: UUID
    username: str
    properties: list[dict[str, str | None]]


@dataclass(frozen=True, slots=True)
class SetCompression:
    threshold: int


@dataclass(frozen=True, slots=True)
class LoginDisconnect:
    reason: str


@dataclass(frozen=True, slots=True)
class EncryptionRequest:
    server_id: str
    public_key: bytes
    verify_token: bytes
    should_authenticate: bool


def encode_login_start(writer: BufferWriter, packet: LoginStart) -> None:
    writer.write_string(packet.username, max_chars=16)
    writer.write_uuid(packet.player_uuid)


def encode_empty(_writer: BufferWriter, _packet: object = None) -> None:
    return None


def decode_disconnect(reader: BufferReader) -> LoginDisconnect:
    return LoginDisconnect(reason=reader.read_string())


def decode_encryption_request(reader: BufferReader) -> EncryptionRequest:
    return EncryptionRequest(
        server_id=reader.read_string(max_chars=20),
        public_key=reader.read_byte_array(),
        verify_token=reader.read_byte_array(),
        should_authenticate=reader.read_bool(),
    )


def decode_success(reader: BufferReader) -> LoginSuccess:
    properties = []
    uuid = reader.read_uuid()
    username = reader.read_string(max_chars=16)
    for _ in range(reader.read_varint()):
        name = reader.read_string()
        value = reader.read_string()
        signature = reader.read_string() if reader.read_bool() else None
        properties.append({"name": name, "value": value, "signature": signature})
    return LoginSuccess(uuid=uuid, username=username, properties=properties)


def decode_compress(reader: BufferReader) -> SetCompression:
    return SetCompression(threshold=reader.read_varint())


LOGIN_CLIENTBOUND_NAMES = {
    0x00: "disconnect",
    0x01: "encryption_begin",
    0x02: "success",
    0x03: "compress",
    0x04: "login_plugin_request",
    0x05: "cookie_request",
}

LOGIN_SERVERBOUND_NAMES = {
    0x00: "login_start",
    0x01: "encryption_begin",
    0x02: "login_plugin_response",
    0x03: "login_acknowledged",
    0x04: "cookie_response",
}


def _definition_for_clientbound(packet_id: int, name: str) -> PacketDefinition:
    decoders = {
        "disconnect": decode_disconnect,
        "encryption_begin": decode_encryption_request,
        "success": decode_success,
        "compress": decode_compress,
    }
    return PacketDefinition(
        packet_id=packet_id,
        name=name,
        state=ProtocolState.LOGIN,
        direction=PacketDirection.TO_CLIENT,
        decoder=decoders.get(name),
    )


def _definition_for_serverbound(packet_id: int, name: str) -> PacketDefinition:
    encoders = {
        "login_start": encode_login_start,
        "login_acknowledged": encode_empty,
    }
    return PacketDefinition(
        packet_id=packet_id,
        name=name,
        state=ProtocolState.LOGIN,
        direction=PacketDirection.TO_SERVER,
        encoder=encoders.get(name),
    )


LOGIN_PACKETS = [
    *[
        _definition_for_clientbound(packet_id, name)
        for packet_id, name in LOGIN_CLIENTBOUND_NAMES.items()
    ],
    *[
        _definition_for_serverbound(packet_id, name)
        for packet_id, name in LOGIN_SERVERBOUND_NAMES.items()
    ],
]
