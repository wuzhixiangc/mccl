"""Block state metadata for Minecraft Java 1.21.11."""

from __future__ import annotations

from dataclasses import dataclass
import json
from importlib.resources import files
from typing import Iterable

from pymcclient.protocol.constants import MINECRAFT_VERSION, require_supported_minecraft_version


@dataclass(frozen=True, slots=True)
class BlockInfo:
    id: int
    name: str
    display_name: str
    default_state: int
    min_state_id: int
    max_state_id: int


class BlockRegistry:
    """Lookup table from block state ids and names to block metadata."""

    def __init__(self, blocks: Iterable[BlockInfo]) -> None:
        self._by_state: dict[int, BlockInfo] = {}
        self._by_name: dict[str, list[BlockInfo]] = {}
        for block in blocks:
            for state_id in range(block.min_state_id, block.max_state_id + 1):
                self._by_state[state_id] = block
            self._by_name.setdefault(block.name, []).append(block)
            self._by_name.setdefault(f"minecraft:{block.name}", []).append(block)

    @classmethod
    def load_default(cls, version: str = MINECRAFT_VERSION) -> BlockRegistry:
        """Load bundled block metadata for a supported Minecraft version."""

        require_supported_minecraft_version(version)
        data_path = files("pymcclient.data").joinpath(f"blocks_{version.replace('.', '_')}.json")
        raw_blocks = json.loads(data_path.read_text())
        return cls(
            BlockInfo(
                id=block["id"],
                name=block["name"],
                display_name=block["displayName"],
                default_state=block["defaultState"],
                min_state_id=block["minStateId"],
                max_state_id=block["maxStateId"],
            )
            for block in raw_blocks
        )

    def by_state_id(self, state_id: int) -> BlockInfo | None:
        return self._by_state.get(state_id)

    def states_for_name(self, name: str) -> set[int]:
        return {
            state_id
            for block in self._by_name.get(name, [])
            for state_id in range(block.min_state_id, block.max_state_id + 1)
        }


DEFAULT_BLOCK_REGISTRY = BlockRegistry.load_default()
