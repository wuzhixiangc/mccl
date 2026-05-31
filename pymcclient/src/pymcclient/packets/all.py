"""Default packet registry for Minecraft Java 1.21.11."""

from pymcclient.packets.configuration import CONFIGURATION_PACKETS
from pymcclient.packets.handshaking import HANDSHAKING_PACKETS
from pymcclient.packets.login import LOGIN_PACKETS
from pymcclient.packets.play import PLAY_PACKETS
from pymcclient.packets.registry import PacketRegistry
from pymcclient.packets.status import STATUS_PACKETS


def create_default_registry() -> PacketRegistry:
    registry = PacketRegistry()
    registry.register_many(HANDSHAKING_PACKETS)
    registry.register_many(STATUS_PACKETS)
    registry.register_many(LOGIN_PACKETS)
    registry.register_many(CONFIGURATION_PACKETS)
    registry.register_many(PLAY_PACKETS)
    return registry
