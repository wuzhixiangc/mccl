"""Helpers for rendering raw Minecraft NBT bytes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pymcclient.vendor.minecraft_nbt_editor import NBTReader, NBTTagType


class NBTParseError(ValueError):
    """Raised when raw bytes cannot be decoded as NBT."""


@dataclass(frozen=True, slots=True)
class ParsedNBT:
    tag: Any | None
    consumed: int

    def to_snbt(self) -> str:
        return "null" if self.tag is None else self.tag.to_snbt()


def parse_nbt(
    raw: bytes,
    *,
    named_root: bool | None = None,
    require_all: bool = True,
) -> ParsedNBT:
    """Parse NBT bytes using the vendored `minecraft_nbt_editor` reader.

    `named_root=None` tries both file-style named root NBT and network-style
    anonymous NBT. Network optional NBT may be a single TAG_End byte, returned
    as `ParsedNBT(tag=None, consumed=1)`.
    """

    if not raw:
        raise NBTParseError("No NBT bytes to parse")

    modes = [named_root] if named_root is not None else [False, True]
    errors: list[Exception] = []
    for mode in modes:
        try:
            parsed = _parse_once(raw, named_root=mode)
            if require_all and parsed.consumed != len(raw):
                raise NBTParseError(
                    f"NBT parser consumed {parsed.consumed} of {len(raw)} bytes"
                )
            return parsed
        except Exception as exc:  # vendored parser raises several builtins
            errors.append(exc)
    raise NBTParseError("; ".join(str(error) for error in errors))


def raw_nbt_to_snbt(
    raw: bytes,
    *,
    named_root: bool | None = None,
    require_all: bool = True,
) -> str:
    return parse_nbt(raw, named_root=named_root, require_all=require_all).to_snbt()


def try_raw_nbt_to_snbt(
    raw: bytes,
    *,
    named_root: bool | None = None,
    require_all: bool = True,
) -> str | None:
    try:
        return raw_nbt_to_snbt(raw, named_root=named_root, require_all=require_all)
    except NBTParseError:
        return None


def _parse_once(raw: bytes, *, named_root: bool) -> ParsedNBT:
    reader = NBTReader(raw)
    if named_root:
        tag = reader.read()
        return ParsedNBT(tag=tag, consumed=reader.buffer.tell())

    tag_id = reader.read_ubyte()
    if tag_id == NBTTagType.TAG_End:
        return ParsedNBT(tag=None, consumed=reader.buffer.tell())
    tag = reader.read_tag(NBTTagType(tag_id), with_name=False)
    return ParsedNBT(tag=tag, consumed=reader.buffer.tell())
