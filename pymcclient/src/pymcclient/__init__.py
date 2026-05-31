"""Python client framework for the Minecraft Java Edition network protocol."""

from pymcclient.auth import OfflineProfile
from pymcclient.blocks import DEFAULT_BLOCK_REGISTRY, BlockInfo, BlockRegistry
from pymcclient.client import MinecraftClient, StatusResult
from pymcclient.combat import CombatController, CombatOptions
from pymcclient.entity_registry import EntityInfo, entity_info
from pymcclient.entities import EntityTracker, TrackedEntity
from pymcclient.inventory import ARMOR_SLOT_NAMES, ARMOR_SLOTS_BY_NAME, InventorySlot, InventorySnapshot, InventoryView, ItemStack
from pymcclient.items import ITEM_IDS_1_21_11, ItemIds, hotbar_slot_with_item_id, select_hotbar_item_id
from pymcclient.java_bridge import JavaBridgeStatus, JavaCombatAction, McClientComputeBridge, get_compute_bridge
from pymcclient.mitm import (
    DecryptedPacketBridge,
    MinecraftMitmProxy,
    MitmConnectionContext,
    MitmDirection,
    MitmPacketEvent,
    MitmRawPacket,
    MitmTraceEvent,
)
from pymcclient.nbt import NBTParseError, ParsedNBT, parse_nbt, raw_nbt_to_snbt, try_raw_nbt_to_snbt
from pymcclient.packets.play import (
    ChangedSlot,
    ClickMode,
    HashedSlot,
    PlayerInfoEntry,
    PlayerRemove,
    PlayerInfoUpdate,
    Transfer,
    WindowClick,
    decode_player_info_update_payload,
)
from pymcclient.proxy import MinecraftProxy, ProxyConnectionContext, ProxyDirection
from pymcclient.protocol.constants import (
    DATA_VERSION,
    MINECRAFT_VERSION,
    PROTOCOL_VERSION,
    SUPPORTED_MINECRAFT_VERSIONS,
    SUPPORTED_PROTOCOL_VERSIONS,
    is_supported_minecraft_version,
    require_supported_minecraft_version,
)
from pymcclient.srv import MinecraftServerAddress, lookup_minecraft_srv, resolve_minecraft_address
from pymcclient.world import BlockEntity, Chunk, WorldCache
from pymcclient.world_helpers import is_passable_name, is_solid_floor_name, normalize_block_name

__all__ = [
    "MINECRAFT_VERSION",
    "PROTOCOL_VERSION",
    "DATA_VERSION",
    "SUPPORTED_MINECRAFT_VERSIONS",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "DEFAULT_BLOCK_REGISTRY",
    "ARMOR_SLOT_NAMES",
    "ARMOR_SLOTS_BY_NAME",
    "BlockEntity",
    "BlockInfo",
    "BlockRegistry",
    "ChangedSlot",
    "Chunk",
    "ClickMode",
    "CombatController",
    "CombatOptions",
    "EntityTracker",
    "EntityInfo",
    "HashedSlot",
    "InventorySlot",
    "InventorySnapshot",
    "InventoryView",
    "ItemStack",
    "ITEM_IDS_1_21_11",
    "ItemIds",
    "JavaBridgeStatus",
    "JavaCombatAction",
    "McClientComputeBridge",
    "MinecraftClient",
    "MinecraftMitmProxy",
    "MitmConnectionContext",
    "MitmDirection",
    "MitmPacketEvent",
    "MitmRawPacket",
    "MitmTraceEvent",
    "MinecraftProxy",
    "MinecraftServerAddress",
    "NBTParseError",
    "OfflineProfile",
    "PlayerInfoEntry",
    "PlayerRemove",
    "PlayerInfoUpdate",
    "ParsedNBT",
    "ProxyConnectionContext",
    "ProxyDirection",
    "StatusResult",
    "Transfer",
    "TrackedEntity",
    "WindowClick",
    "DecryptedPacketBridge",
    "WorldCache",
    "decode_player_info_update_payload",
    "entity_info",
    "get_compute_bridge",
    "hotbar_slot_with_item_id",
    "is_passable_name",
    "is_supported_minecraft_version",
    "is_solid_floor_name",
    "lookup_minecraft_srv",
    "parse_nbt",
    "raw_nbt_to_snbt",
    "require_supported_minecraft_version",
    "resolve_minecraft_address",
    "select_hotbar_item_id",
    "normalize_block_name",
    "try_raw_nbt_to_snbt",
]
