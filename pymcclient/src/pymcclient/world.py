"""In-memory cache of chunks and block states."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import floor
from typing import Any, Iterable

from pymcclient.blocks import BlockInfo, BlockRegistry, DEFAULT_BLOCK_REGISTRY
from pymcclient.chunk import ChunkSection, decode_chunk_sections
from pymcclient.nbt import raw_nbt_to_snbt


@dataclass(frozen=True, slots=True)
class BlockEntity:
    x: int
    y: int
    z: int
    block_entity_type: int
    raw_nbt: bytes

    def raw_nbt_to_snbt(self) -> str:
        return raw_nbt_to_snbt(self.raw_nbt, named_root=False)


@dataclass(slots=True)
class Chunk:
    x: int
    z: int
    sections: dict[int, ChunkSection]
    heightmaps: object = None
    block_entities: list[BlockEntity] = field(default_factory=list)
    raw_tail: bytes = b""
    raw_light_data: bytes = b""
    raw_remainder: bytes = b""

    def get_section(self, y: int) -> ChunkSection | None:
        return self.sections.get(section_y(y))

    def get_block(self, x: int, y: int, z: int) -> int | None:
        section = self.get_section(y)
        if section is None:
            return None
        return section.get_block(local_coord(x), local_coord(y), local_coord(z))

    def set_block(self, x: int, y: int, z: int, state_id: int) -> None:
        sy = section_y(y)
        section = self.sections.get(sy)
        if section is None:
            section = ChunkSection(y=sy, non_air_block_count=0, block_states=[0] * 4096)
            self.sections[sy] = section
        section.set_block(local_coord(x), local_coord(y), local_coord(z), state_id)


@dataclass(slots=True)
class WorldCache:
    min_section_y: int = -4
    block_registry: BlockRegistry = DEFAULT_BLOCK_REGISTRY
    chunks: dict[tuple[int, int], Chunk] = field(default_factory=dict)

    def load_chunk(
        self,
        chunk_x: int,
        chunk_z: int,
        chunk_data: bytes,
        *,
        heightmaps: object = None,
        block_entities: Iterable[Any] = (),
        raw_tail: bytes = b"",
        raw_light_data: bytes = b"",
    ) -> Chunk:
        decoded = decode_chunk_sections(chunk_data, min_section_y=self.min_section_y)
        chunk = Chunk(
            x=chunk_x,
            z=chunk_z,
            sections=decoded.sections,
            heightmaps=heightmaps,
            block_entities=[
                BlockEntity(
                    x=entity.x,
                    y=entity.y,
                    z=entity.z,
                    block_entity_type=entity.block_entity_type,
                    raw_nbt=entity.raw_nbt,
                )
                for entity in block_entities
            ],
            raw_tail=raw_tail,
            raw_light_data=raw_light_data,
            raw_remainder=decoded.raw_remainder,
        )
        self.chunks[(chunk_x, chunk_z)] = chunk
        return chunk

    def unload_chunk(self, chunk_x: int, chunk_z: int) -> Chunk | None:
        return self.chunks.pop((chunk_x, chunk_z), None)

    def is_chunk_loaded(self, chunk_x: int, chunk_z: int) -> bool:
        return (chunk_x, chunk_z) in self.chunks

    def loaded_chunks(self) -> list[tuple[int, int]]:
        return sorted(self.chunks)

    def get_block(self, x: int, y: int, z: int) -> int | None:
        chunk = self.chunks.get((chunk_coord(x), chunk_coord(z)))
        return None if chunk is None else chunk.get_block(x, y, z)

    def set_block(self, x: int, y: int, z: int, state_id: int) -> None:
        cx = chunk_coord(x)
        cz = chunk_coord(z)
        chunk = self.chunks.get((cx, cz))
        if chunk is None:
            chunk = Chunk(cx, cz, {})
            self.chunks[(cx, cz)] = chunk
        chunk.set_block(x, y, z, state_id)

    def get_block_entity(self, x: int, y: int, z: int) -> BlockEntity | None:
        chunk = self.chunks.get((chunk_coord(x), chunk_coord(z)))
        if chunk is None:
            return None
        for entity in chunk.block_entities:
            if (entity.x, entity.y, entity.z) == (x, y, z):
                return entity
        return None

    def set_block_entity(
        self,
        x: int,
        y: int,
        z: int,
        block_entity_type: int,
        raw_nbt: bytes,
    ) -> BlockEntity:
        cx = chunk_coord(x)
        cz = chunk_coord(z)
        chunk = self.chunks.get((cx, cz))
        if chunk is None:
            chunk = Chunk(cx, cz, {})
            self.chunks[(cx, cz)] = chunk

        entity = BlockEntity(x, y, z, block_entity_type, raw_nbt)
        chunk.block_entities = [
            existing
            for existing in chunk.block_entities
            if (existing.x, existing.y, existing.z) != (x, y, z)
        ]
        chunk.block_entities.append(entity)
        return entity

    def get_block_info(self, x: int, y: int, z: int) -> BlockInfo | None:
        state_id = self.get_block(x, y, z)
        return None if state_id is None else self.block_registry.by_state_id(state_id)

    def get_nearby_blocks(
        self,
        x: int,
        y: int,
        z: int,
        *,
        radius: int = 4,
    ) -> Iterable[tuple[tuple[int, int, int], int]]:
        for by in range(y - radius, y + radius + 1):
            for bz in range(z - radius, z + radius + 1):
                for bx in range(x - radius, x + radius + 1):
                    state_id = self.get_block(bx, by, bz)
                    if state_id is not None:
                        yield (bx, by, bz), state_id

    def find_blocks(
        self,
        block: int | str,
        *,
        origin: tuple[int, int, int] | None = None,
        radius: int | None = None,
    ) -> list[tuple[int, int, int]]:
        state_ids = {block} if isinstance(block, int) else self.block_registry.states_for_name(block)
        results = []
        candidates: Iterable[tuple[tuple[int, int, int], int]]
        if origin is not None and radius is not None:
            candidates = self.get_nearby_blocks(*origin, radius=radius)
        else:
            candidates = self.iter_blocks()
        for position, state_id in candidates:
            if state_id in state_ids:
                results.append(position)
        return results

    def iter_blocks(self) -> Iterable[tuple[tuple[int, int, int], int]]:
        for (chunk_x, chunk_z), chunk in self.chunks.items():
            for sy, section in chunk.sections.items():
                for index, state_id in enumerate(section.block_states):
                    lx = index & 0xF
                    lz = (index >> 4) & 0xF
                    ly = (index >> 8) & 0xF
                    yield (
                        chunk_x * 16 + lx,
                        sy * 16 + ly,
                        chunk_z * 16 + lz,
                    ), state_id


def chunk_coord(value: int) -> int:
    return floor(value / 16)


def section_y(y: int) -> int:
    return floor(y / 16)


def local_coord(value: int) -> int:
    return value & 0xF
