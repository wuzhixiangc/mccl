from __future__ import annotations

from pymcclient import MinecraftClient, raw_nbt_to_snbt, try_raw_nbt_to_snbt
from pymcclient.packets.all import create_default_registry
from pymcclient.packets.play import MapChunk, SetSlot, TileEntityData
from pymcclient.packets.registry import PacketDirection, ProtocolState
from pymcclient.protocol.types import BufferWriter


def test_raw_anonymous_nbt_to_snbt() -> None:
    raw = make_anonymous_compound_nbt("Name", "minecraft:chest")

    snbt = raw_nbt_to_snbt(raw, named_root=False)

    assert 'Name:"minecraft:chest"' in snbt
    assert try_raw_nbt_to_snbt(b"not nbt") is None


def test_packet_raw_nbt_output_helpers() -> None:
    raw = make_anonymous_compound_nbt("id", "minecraft:barrel")
    tile = TileEntityData((1, 2, 3), 4, raw)
    slot = SetSlot(0, 1, 2, raw)

    assert 'id:"minecraft:barrel"' in tile.raw_nbt_to_snbt()
    assert slot.raw_item_to_snbt() == tile.raw_nbt_to_snbt()


def test_map_chunk_decodes_block_entity_raw_nbt() -> None:
    registry = create_default_registry()
    raw_nbt = make_anonymous_compound_nbt("id", "minecraft:chest")
    payload = BufferWriter.create()
    payload.write_i32(3)
    payload.write_i32(-2)
    payload.write_varint(0)
    payload.write_byte_array(make_single_section_chunk(1))
    payload.write_varint(1)
    payload.write_u8((2 << 4) | 5)
    payload.write_i16(64)
    payload.write_varint(7)
    payload.write(raw_nbt)
    payload.write(b"light-data")

    packet = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x2C, payload.bytes())

    assert isinstance(packet, MapChunk)
    assert packet.raw_light_data == b"light-data"
    assert len(packet.block_entities) == 1
    entity = packet.block_entities[0]
    assert (entity.x, entity.y, entity.z) == (50, 64, -27)
    assert 'id:"minecraft:chest"' in entity.raw_nbt_to_snbt()


def test_client_tile_entity_data_updates_world_cache() -> None:
    client = MinecraftClient("localhost")
    raw = make_anonymous_compound_nbt("id", "minecraft:furnace")

    client._handle_common_packet(TileEntityData((1, 2, 3), 9, raw))

    entity = client.world.get_block_entity(1, 2, 3)
    assert entity is not None
    assert entity.block_entity_type == 9
    assert 'id:"minecraft:furnace"' in entity.raw_nbt_to_snbt()


def make_anonymous_compound_nbt(key: str, value: str) -> bytes:
    key_bytes = key.encode("utf-8")
    value_bytes = value.encode("utf-8")
    writer = BufferWriter.create()
    writer.write_u8(10)
    writer.write_u8(8)
    writer.write_u16(len(key_bytes))
    writer.write(key_bytes)
    writer.write_u16(len(value_bytes))
    writer.write(value_bytes)
    writer.write_u8(0)
    return writer.bytes()


def make_single_section_chunk(block_state: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_i16(4096 if block_state else 0)
    writer.write_u8(0)
    writer.write_varint(block_state)
    writer.write_u8(0)
    writer.write_varint(0)
    return writer.bytes()
