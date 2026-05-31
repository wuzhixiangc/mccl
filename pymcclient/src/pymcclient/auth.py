"""Authentication helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from uuid import UUID


@dataclass(frozen=True, slots=True)
class OfflineProfile:
    """Offline-mode profile compatible with the Notchian UUID derivation."""

    username: str
    uuid: UUID

    @classmethod
    def from_username(cls, username: str) -> OfflineProfile:
        if not 1 <= len(username) <= 16:
            raise ValueError("Minecraft usernames must be 1-16 characters")
        digest = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
        digest[6] = (digest[6] & 0x0F) | 0x30
        digest[8] = (digest[8] & 0x3F) | 0x80
        return cls(username=username, uuid=UUID(bytes=bytes(digest)))
