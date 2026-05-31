"""Configuration state packet definitions used by the client core."""

from __future__ import annotations

from dataclasses import dataclass

from pymcclient.packets.registry import PacketDefinition, PacketDirection, ProtocolState
from pymcclient.packets.play import Transfer, decode_transfer, encode_transfer
from pymcclient.protocol.types import BufferReader, BufferWriter


@dataclass(frozen=True, slots=True)
class KeepAlive:
    keep_alive_id: int


@dataclass(frozen=True, slots=True)
class Ping:
    ping_id: int


@dataclass(frozen=True, slots=True)
class ConfigDisconnect:
    reason: bytes


@dataclass(frozen=True, slots=True)
class CustomPayload:
    channel: str
    data: bytes


@dataclass(frozen=True, slots=True)
class ClientSettings:
    locale: str = "en_us"
    view_distance: int = 10
    chat_flags: int = 0
    chat_colors: bool = True
    skin_parts: int = 0x7F
    main_hand: int = 1
    enable_text_filtering: bool = False
    enable_server_listing: bool = True
    particle_status: int = 0


@dataclass(frozen=True, slots=True)
class KnownPack:
    namespace: str
    pack_id: str
    version: str


@dataclass(frozen=True, slots=True)
class SelectKnownPacks:
    packs: list[KnownPack]


@dataclass(frozen=True, slots=True)
class CookieRequest:
    key: str


@dataclass(frozen=True, slots=True)
class CookieResponse:
    key: str
    value: bytes | None = None


def encode_empty(_writer: BufferWriter, _packet: object = None) -> None:
    return None


def encode_settings(writer: BufferWriter, packet: ClientSettings | None = None) -> None:
    settings = packet or ClientSettings()
    writer.write_string(settings.locale, max_chars=16)
    writer.write_i8(settings.view_distance)
    writer.write_varint(settings.chat_flags)
    writer.write_bool(settings.chat_colors)
    writer.write_u8(settings.skin_parts)
    writer.write_varint(settings.main_hand)
    writer.write_bool(settings.enable_text_filtering)
    writer.write_bool(settings.enable_server_listing)
    writer.write_varint(settings.particle_status)


def encode_keep_alive(writer: BufferWriter, packet: KeepAlive | int) -> None:
    value = packet.keep_alive_id if isinstance(packet, KeepAlive) else int(packet)
    writer.write_i64(value)


def encode_pong(writer: BufferWriter, packet: Ping | int) -> None:
    value = packet.ping_id if isinstance(packet, Ping) else int(packet)
    writer.write_i32(value)


def encode_custom_payload(writer: BufferWriter, packet: CustomPayload) -> None:
    writer.write_string(packet.channel)
    writer.write(packet.data)


def encode_select_known_packs(writer: BufferWriter, packet: SelectKnownPacks | None = None) -> None:
    packs = packet.packs if packet is not None else []
    writer.write_varint(len(packs))
    for known_pack in packs:
        writer.write_string(known_pack.namespace)
        writer.write_string(known_pack.pack_id)
        writer.write_string(known_pack.version)


def encode_cookie_response(writer: BufferWriter, packet: CookieResponse) -> None:
    writer.write_string(packet.key)
    writer.write_bool(packet.value is not None)
    if packet.value is not None:
        writer.write_byte_array(packet.value)


def decode_disconnect(reader: BufferReader) -> ConfigDisconnect:
    return ConfigDisconnect(reason=reader.read(reader.remaining()))


def decode_keep_alive(reader: BufferReader) -> KeepAlive:
    return KeepAlive(keep_alive_id=reader.read_i64())


def decode_ping(reader: BufferReader) -> Ping:
    return Ping(ping_id=reader.read_i32())


def decode_custom_payload(reader: BufferReader) -> CustomPayload:
    channel = reader.read_string()
    return CustomPayload(channel=channel, data=reader.read(reader.remaining()))


def decode_select_known_packs(reader: BufferReader) -> SelectKnownPacks:
    packs = []
    for _ in range(reader.read_varint()):
        packs.append(
            KnownPack(
                namespace=reader.read_string(),
                pack_id=reader.read_string(),
                version=reader.read_string(),
            )
        )
    return SelectKnownPacks(packs=packs)


def decode_cookie_request(reader: BufferReader) -> CookieRequest:
    return CookieRequest(key=reader.read_string())


CONFIGURATION_CLIENTBOUND_NAMES = {
    0x00: "cookie_request",
    0x01: "custom_payload",
    0x02: "disconnect",
    0x03: "finish_configuration",
    0x04: "keep_alive",
    0x05: "ping",
    0x06: "reset_chat",
    0x07: "registry_data",
    0x08: "remove_resource_pack",
    0x09: "add_resource_pack",
    0x0A: "store_cookie",
    0x0B: "transfer",
    0x0C: "feature_flags",
    0x0D: "tags",
    0x0E: "select_known_packs",
    0x0F: "custom_report_details",
    0x10: "server_links",
    0x11: "clear_dialog",
    0x12: "show_dialog",
    0x13: "code_of_conduct",
}

CONFIGURATION_SERVERBOUND_NAMES = {
    0x00: "settings",
    0x01: "cookie_response",
    0x02: "custom_payload",
    0x03: "finish_configuration",
    0x04: "keep_alive",
    0x05: "pong",
    0x06: "resource_pack_receive",
    0x07: "select_known_packs",
    0x08: "custom_click_action",
    0x09: "accept_code_of_conduct",
}


def _definition_for_clientbound(packet_id: int, name: str) -> PacketDefinition:
    decoders = {
        "cookie_request": decode_cookie_request,
        "custom_payload": decode_custom_payload,
        "disconnect": decode_disconnect,
        "finish_configuration": lambda _reader: None,
        "keep_alive": decode_keep_alive,
        "ping": decode_ping,
        "transfer": decode_transfer,
        "select_known_packs": decode_select_known_packs,
    }
    encoders = {
        "transfer": encode_transfer,
    }
    return PacketDefinition(
        packet_id=packet_id,
        name=name,
        state=ProtocolState.CONFIGURATION,
        direction=PacketDirection.TO_CLIENT,
        encoder=encoders.get(name),
        decoder=decoders.get(name),
    )


def _definition_for_serverbound(packet_id: int, name: str) -> PacketDefinition:
    encoders = {
        "settings": encode_settings,
        "cookie_response": encode_cookie_response,
        "custom_payload": encode_custom_payload,
        "finish_configuration": encode_empty,
        "keep_alive": encode_keep_alive,
        "pong": encode_pong,
        "transfer": encode_transfer,
        "select_known_packs": encode_select_known_packs,
    }
    return PacketDefinition(
        packet_id=packet_id,
        name=name,
        state=ProtocolState.CONFIGURATION,
        direction=PacketDirection.TO_SERVER,
        encoder=encoders.get(name),
    )


CONFIGURATION_PACKETS = [
    *[
        _definition_for_clientbound(packet_id, name)
        for packet_id, name in CONFIGURATION_CLIENTBOUND_NAMES.items()
    ],
    *[
        _definition_for_serverbound(packet_id, name)
        for packet_id, name in CONFIGURATION_SERVERBOUND_NAMES.items()
    ],
]
