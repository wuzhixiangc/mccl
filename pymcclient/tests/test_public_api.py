from __future__ import annotations

import pymcclient
from pymcclient import BlockRegistry
from pymcclient.protocol import DATA_VERSION, is_supported_minecraft_version, require_supported_minecraft_version


def test_public_api_exports_supported_1_21_11_version_info() -> None:
    assert pymcclient.MINECRAFT_VERSION == "1.21.11"
    assert pymcclient.PROTOCOL_VERSION == 774
    assert pymcclient.DATA_VERSION == 4671
    assert DATA_VERSION == 4671
    assert "1.21.11" in pymcclient.SUPPORTED_MINECRAFT_VERSIONS
    assert 774 in pymcclient.SUPPORTED_PROTOCOL_VERSIONS
    assert is_supported_minecraft_version("1.21.11")
    assert require_supported_minecraft_version("1.21.11") == "1.21.11"


def test_block_registry_load_default_validates_version() -> None:
    registry = BlockRegistry.load_default("1.21.11")

    assert registry.by_state_id(1).name == "stone"

    try:
        BlockRegistry.load_default("1.21.10")
    except ValueError as exc:
        assert "Unsupported Minecraft version" in str(exc)
        assert "1.21.11" in str(exc)
    else:
        raise AssertionError("Expected unsupported version to raise ValueError")
