"""Chunk section decoding for Minecraft Java 1.21.11."""

from __future__ import annotations

from dataclasses import dataclass, field

from pymcclient.protocol.types import BufferReader, ProtocolError

SECTION_VOLUME = 16 * 16 * 16
BIOME_VOLUME = 4 * 4 * 4


@dataclass(frozen=True, slots=True)
class PalettedContainer:
    bits_per_entry: int
    palette: list[int] | None
    values: list[int]
    raw_data: list[int]


@dataclass(slots=True)
class ChunkSection:
    y: int
    non_air_block_count: int
    block_states: list[int]
    biomes: list[int] | None = None
    raw_biome_data: bytes = b""

    def index(self, x: int, y: int, z: int) -> int:
        return (y << 8) | (z << 4) | x

    def get_block(self, x: int, y: int, z: int) -> int:
        return self.block_states[self.index(x, y, z)]

    def set_block(self, x: int, y: int, z: int, state_id: int) -> None:
        self.block_states[self.index(x, y, z)] = state_id


@dataclass(slots=True)
class DecodedChunkData:
    sections: dict[int, ChunkSection] = field(default_factory=dict)
    raw_remainder: bytes = b""


def decode_paletted_container(
    reader: BufferReader,
    *,
    entries: int,
    direct_bits_threshold: int,
) -> PalettedContainer:
    bits_per_entry = reader.read_u8()
    palette: list[int] | None = None

    if bits_per_entry == 0:
        value = reader.read_varint()
        return PalettedContainer(bits_per_entry, [value], [value] * entries, [])

    if bits_per_entry <= direct_bits_threshold:
        palette = [reader.read_varint() for _ in range(reader.read_varint())]

    data = _read_long_array(reader, bits_per_entry=bits_per_entry, entries=entries)
    raw_values = _unpack_bit_storage(data, bits_per_entry, entries)
    if palette is None:
        values = raw_values
    else:
        values = [palette[value] if value < len(palette) else 0 for value in raw_values]
    return PalettedContainer(bits_per_entry, palette, values, data)


def decode_chunk_sections(
    chunk_data: bytes,
    *,
    min_section_y: int = -4,
    max_sections: int = 24,
) -> DecodedChunkData:
    reader = BufferReader(chunk_data)
    sections: dict[int, ChunkSection] = {}
    section_y = min_section_y

    while reader.remaining() > 0 and len(sections) < max_sections:
        start = reader.offset
        try:
            non_air = reader.read_i16()
            blocks = decode_paletted_container(
                reader,
                entries=SECTION_VOLUME,
                direct_bits_threshold=8,
            )
            biome_start = reader.offset
            biomes: list[int] | None = None
            raw_biome_data = b""
            try:
                biome_container = decode_paletted_container(
                    reader,
                    entries=BIOME_VOLUME,
                    direct_bits_threshold=3,
                )
                biomes = biome_container.values
                raw_biome_data = chunk_data[biome_start : reader.offset]
            except (ProtocolError, IndexError, ValueError):
                reader.offset = biome_start
                raw_biome_data = reader.read_remaining()

            sections[section_y] = ChunkSection(
                y=section_y,
                non_air_block_count=non_air,
                block_states=blocks.values,
                biomes=biomes,
                raw_biome_data=raw_biome_data,
            )
            section_y += 1
        except (ProtocolError, IndexError, ValueError):
            reader.offset = start
            return DecodedChunkData(sections=sections, raw_remainder=reader.read_remaining())

    return DecodedChunkData(sections=sections, raw_remainder=reader.read_remaining())


def _read_long_array(reader: BufferReader, *, bits_per_entry: int, entries: int) -> list[int]:
    values_per_long = 64 // bits_per_entry
    length = (entries + values_per_long - 1) // values_per_long
    return [reader.read_i64() for _ in range(length)]


def _unpack_bit_storage(data: list[int], bits_per_entry: int, entries: int) -> list[int]:
    if bits_per_entry <= 0:
        raise ValueError("bits_per_entry must be positive")
    mask = (1 << bits_per_entry) - 1
    values_per_long = 64 // bits_per_entry
    values = []
    for index in range(entries):
        long_index = index // values_per_long
        bit_offset = (index % values_per_long) * bits_per_entry
        if long_index >= len(data):
            values.append(0)
            continue
        current = data[long_index] & 0xFFFFFFFFFFFFFFFF
        value = (current >> bit_offset) & mask
        values.append(value)
    return values


def pack_block_state_record(x: int, y: int, z: int, state_id: int) -> int:
    return (state_id << 12) | ((x & 0xF) << 8) | ((z & 0xF) << 4) | (y & 0xF)


def unpack_block_state_record(record: int) -> tuple[int, int, int, int]:
    state_id = record >> 12
    x = (record >> 8) & 0xF
    z = (record >> 4) & 0xF
    y = record & 0xF
    return x, y, z, state_id
