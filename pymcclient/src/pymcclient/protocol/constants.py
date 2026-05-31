"""Protocol constants and version support for Minecraft Java Edition."""

MINECRAFT_VERSION = "1.21.11"
PROTOCOL_VERSION = 774
DATA_VERSION = 4671
DEFAULT_SERVER_PORT = 25565

SUPPORTED_MINECRAFT_VERSIONS = frozenset({MINECRAFT_VERSION})
SUPPORTED_PROTOCOL_VERSIONS = frozenset({PROTOCOL_VERSION})

MAX_PACKET_LENGTH = 2_097_151
MAX_VARINT_BYTES = 5
MAX_VARLONG_BYTES = 10


def is_supported_minecraft_version(version: str) -> bool:
    """Return whether bundled packet/data tables support a Minecraft version."""

    return version in SUPPORTED_MINECRAFT_VERSIONS


def require_supported_minecraft_version(version: str) -> str:
    """Validate a Minecraft version string and return it unchanged."""

    if is_supported_minecraft_version(version):
        return version
    supported = ", ".join(sorted(SUPPORTED_MINECRAFT_VERSIONS))
    raise ValueError(f"Unsupported Minecraft version {version!r}; supported versions: {supported}")
