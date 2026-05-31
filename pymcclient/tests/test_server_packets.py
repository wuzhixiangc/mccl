from __future__ import annotations

from uuid import UUID

from pymcclient.client import MinecraftClient
from pymcclient.packets.all import create_default_registry
from pymcclient.packets.play import (
    BlockChange,
    EntityDestroy,
    EntityMetadata,
    SetSlot,
    SpawnEntity,
    UpdateHealth,
)
from pymcclient.packets.registry import PacketDirection, ProtocolState
from pymcclient.protocol.types import BufferWriter


def decode_clientbound(packet_id: int, payload: bytes):
    return create_default_registry().decode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        packet_id,
        payload,
    )


def test_decode_spawn_entity() -> None:
    writer = BufferWriter.create()
    uuid = UUID("12345678-1234-5678-1234-567812345678")
    writer.write_varint(7)
    writer.write_uuid(uuid)
    writer.write_varint(99)
    writer.write_f64(1.0)
    writer.write_f64(2.0)
    writer.write_f64(3.0)
    writer.write_i16(4)
    writer.write_i16(5)
    writer.write_i16(6)
    writer.write_i8(10)
    writer.write_i8(20)
    writer.write_i8(30)
    writer.write_varint(42)

    packet = decode_clientbound(0x01, writer.bytes())

    assert isinstance(packet, SpawnEntity)
    assert packet.entity_id == 7
    assert packet.object_uuid == uuid
    assert packet.entity_type == 99
    assert packet.velocity == (4, 5, 6)


def test_decode_health_and_block_change() -> None:
    health = BufferWriter.create()
    health.write_f32(18.5)
    health.write_varint(20)
    health.write_f32(4.0)

    block = BufferWriter.create()
    block.write_position(1, 64, -2)
    block.write_varint(1234)

    health_packet = decode_clientbound(0x66, health.bytes())
    block_packet = decode_clientbound(0x08, block.bytes())

    assert isinstance(health_packet, UpdateHealth)
    assert health_packet.health == 18.5
    assert health_packet.food == 20
    assert isinstance(block_packet, BlockChange)
    assert block_packet.location == (1, 64, -2)
    assert block_packet.block_state_id == 1234


def test_decode_entity_destroy() -> None:
    writer = BufferWriter.create()
    writer.write_varint(3)
    writer.write_varint(1)
    writer.write_varint(2)
    writer.write_varint(3)

    packet = decode_clientbound(0x4B, writer.bytes())

    assert isinstance(packet, EntityDestroy)
    assert packet.entity_ids == [1, 2, 3]


def test_raw_preserving_complex_packets() -> None:
    slot = BufferWriter.create()
    slot.write_varint(0)
    slot.write_varint(12)
    slot.write_i16(5)
    slot.write(b"raw-slot")

    metadata = BufferWriter.create()
    metadata.write_varint(42)
    metadata.write(b"raw-metadata")

    slot_packet = decode_clientbound(0x14, slot.bytes())
    metadata_packet = decode_clientbound(0x61, metadata.bytes())

    assert isinstance(slot_packet, SetSlot)
    assert slot_packet.window_id == 0
    assert slot_packet.slot == 5
    assert slot_packet.raw_item == b"raw-slot"
    assert isinstance(metadata_packet, EntityMetadata)
    assert metadata_packet.entity_id == 42
    assert metadata_packet.raw_metadata == b"raw-metadata"


def test_decoded_packets_emit_protocol_event_name() -> None:
    client = MinecraftClient("localhost")
    seen = []
    packet = BlockChange((1, 2, 3), 4)

    client.on("block_change", lambda event: seen.append(event))
    for event_name in client._packet_event_names(packet):
        client.emit(event_name, packet)

    assert seen == [packet]
