from __future__ import annotations

from pymcclient.blocks import DEFAULT_BLOCK_REGISTRY
from pymcclient.chunk import decode_chunk_sections, pack_block_state_record
from pymcclient.client import MinecraftClient
from pymcclient.packets.all import create_default_registry
from pymcclient.packets.play import BlockChange, MapChunk, MultiBlockChange, UnloadChunk
from pymcclient.packets.registry import PacketDirection, ProtocolState
from pymcclient.protocol.types import BufferWriter
from pymcclient.world import WorldCache, chunk_coord, section_y


def test_default_block_registry_maps_state_ids_and_names() -> None:
    stone = DEFAULT_BLOCK_REGISTRY.by_state_id(1)

    assert stone is not None
    assert stone.name == "stone"
    assert 1 in DEFAULT_BLOCK_REGISTRY.states_for_name("stone")
    assert 1 in DEFAULT_BLOCK_REGISTRY.states_for_name("minecraft:stone")


def test_decode_single_value_chunk_section() -> None:
    decoded = decode_chunk_sections(make_single_section_chunk(1), min_section_y=0)

    assert sorted(decoded.sections) == [0]
    assert decoded.sections[0].get_block(0, 0, 0) == 1
    assert decoded.sections[0].get_block(15, 15, 15) == 1


def test_world_cache_load_set_unload_and_queries() -> None:
    world = WorldCache(min_section_y=0)
    world.load_chunk(0, 0, make_single_section_chunk(1))
    world.set_block(1, 2, 3, 2)

    assert chunk_coord(-1) == -1
    assert section_y(-1) == -1
    assert world.get_block(0, 0, 0) == 1
    assert world.get_block(1, 2, 3) == 2
    assert world.get_block_info(0, 0, 0).name == "stone"
    assert (1, 2, 3) in world.find_blocks(2)
    assert world.is_chunk_loaded(0, 0)
    assert world.unload_chunk(0, 0) is not None
    assert not world.is_chunk_loaded(0, 0)


def test_decode_map_chunk_unload_and_multi_block_change_packets() -> None:
    registry = create_default_registry()
    map_payload = BufferWriter.create()
    map_payload.write_i32(3)
    map_payload.write_i32(-2)
    map_payload.write_varint(0)
    map_payload.write_byte_array(make_single_section_chunk(1))
    map_payload.write(b"tail")

    unload_payload = BufferWriter.create()
    unload_payload.write_i32(-2)
    unload_payload.write_i32(3)

    multi_payload = BufferWriter.create()
    multi_payload.write_u64(0)
    multi_payload.write_varint(1)
    multi_payload.write_varint(pack_block_state_record(1, 2, 3, 4))

    chunk = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x2C, map_payload.bytes())
    unload = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x25, unload_payload.bytes())
    multi = registry.decode(ProtocolState.PLAY, PacketDirection.TO_CLIENT, 0x52, multi_payload.bytes())

    assert isinstance(chunk, MapChunk)
    assert chunk.chunk_x == 3
    assert chunk.chunk_z == -2
    assert chunk.raw_tail == b"tail"
    assert isinstance(unload, UnloadChunk)
    assert (unload.chunk_x, unload.chunk_z) == (3, -2)
    assert isinstance(multi, MultiBlockChange)
    assert multi.records[0].block_state_id == 4
    assert (multi.records[0].x, multi.records[0].y, multi.records[0].z) == (1, 2, 3)


def test_client_world_updates_emit_events() -> None:
    client = MinecraftClient("localhost")
    loaded = []
    updates = []
    unloaded = []
    client.on("chunk_loaded", lambda chunk: loaded.append(chunk))
    client.on("block_updated", lambda event: updates.append(event))
    client.on("chunk_unloaded", lambda event: unloaded.append(event))

    client._handle_common_packet(MapChunk(0, 0, [], make_single_section_chunk(1), b""))
    client._handle_common_packet(BlockChange((1, 2, 3), 4))
    client._handle_common_packet(UnloadChunk(0, 0))

    assert len(loaded) == 1
    assert updates == [{"position": (1, 2, 3), "block_state_id": 4}]
    assert unloaded[0]["chunk_x"] == 0


def make_single_section_chunk(block_state: int) -> bytes:
    writer = BufferWriter.create()
    writer.write_i16(4096 if block_state else 0)
    write_single_value_container(writer, block_state)
    write_single_value_container(writer, 0)
    return writer.bytes()


def write_single_value_container(writer: BufferWriter, value: int) -> None:
    writer.write_u8(0)
    writer.write_varint(value)
