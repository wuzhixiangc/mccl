"""Binary readers and writers for Minecraft's protocol primitives."""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Callable
from uuid import UUID

from pymcclient.protocol.constants import MAX_VARINT_BYTES, MAX_VARLONG_BYTES


class ProtocolError(ValueError):
    """Raised when bytes do not match the Minecraft wire format."""


def _to_signed(value: int, bits: int) -> int:
    sign_bit = 1 << (bits - 1)
    return value - (1 << bits) if value & sign_bit else value


def encode_varint(value: int) -> bytes:
    """Encode a signed 32-bit Minecraft VarInt."""

    value &= 0xFFFFFFFF
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def encode_varlong(value: int) -> bytes:
    """Encode a signed 64-bit Minecraft VarLong."""

    value &= 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def decode_varint_from(read_byte: Callable[[], int]) -> int:
    """Decode a signed VarInt from a callback returning one byte as an int."""

    result = 0
    for shift in range(0, MAX_VARINT_BYTES * 7, 7):
        byte = read_byte()
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return _to_signed(result, 32)
    raise ProtocolError("VarInt is too long")


def decode_varlong_from(read_byte: Callable[[], int]) -> int:
    """Decode a signed VarLong from a callback returning one byte as an int."""

    result = 0
    for shift in range(0, MAX_VARLONG_BYTES * 7, 7):
        byte = read_byte()
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return _to_signed(result, 64)
    raise ProtocolError("VarLong is too long")


@dataclass(slots=True)
class BufferReader:
    """Cursor-based reader for packet payloads."""

    data: bytes
    offset: int = 0

    def remaining(self) -> int:
        return len(self.data) - self.offset

    def read_remaining(self) -> bytes:
        return self.read(self.remaining())

    def read(self, length: int) -> bytes:
        if length < 0:
            raise ProtocolError("Cannot read a negative byte count")
        end = self.offset + length
        if end > len(self.data):
            raise ProtocolError("Unexpected end of packet")
        chunk = self.data[self.offset:end]
        self.offset = end
        return chunk

    def read_bool(self) -> bool:
        return self.read_u8() != 0

    def read_i8(self) -> int:
        return struct.unpack(">b", self.read(1))[0]

    def read_u8(self) -> int:
        return struct.unpack(">B", self.read(1))[0]

    def read_i16(self) -> int:
        return struct.unpack(">h", self.read(2))[0]

    def read_u16(self) -> int:
        return struct.unpack(">H", self.read(2))[0]

    def read_i32(self) -> int:
        return struct.unpack(">i", self.read(4))[0]

    def read_u32(self) -> int:
        return struct.unpack(">I", self.read(4))[0]

    def read_i64(self) -> int:
        return struct.unpack(">q", self.read(8))[0]

    def read_u64(self) -> int:
        return struct.unpack(">Q", self.read(8))[0]

    def read_f32(self) -> float:
        return struct.unpack(">f", self.read(4))[0]

    def read_f64(self) -> float:
        return struct.unpack(">d", self.read(8))[0]

    def read_varint(self) -> int:
        return decode_varint_from(self.read_u8)

    def read_varlong(self) -> int:
        return decode_varlong_from(self.read_u8)

    def read_byte_array(self) -> bytes:
        length = self.read_varint()
        return self.read(length)

    def read_string(self, max_chars: int = 32767) -> str:
        raw = self.read_byte_array()
        value = raw.decode("utf-8")
        if len(value) > max_chars:
            raise ProtocolError("String exceeds maximum character length")
        return value

    def read_uuid(self) -> UUID:
        return UUID(bytes=self.read(16))

    def read_position(self) -> tuple[int, int, int]:
        value = self.read_u64()
        x = _to_signed(value >> 38, 26)
        z = _to_signed((value >> 12) & 0x3FFFFFF, 26)
        y = _to_signed(value & 0xFFF, 12)
        return x, y, z

    def read_lp_vec3(self) -> tuple[int, int, int]:
        return self.read_i16(), self.read_i16(), self.read_i16()


@dataclass(slots=True)
class BufferWriter:
    """Mutable packet payload writer."""

    data: bytearray

    @classmethod
    def create(cls) -> BufferWriter:
        return cls(bytearray())

    def bytes(self) -> bytes:
        return bytes(self.data)

    def write(self, value: bytes) -> None:
        self.data.extend(value)

    def write_bool(self, value: bool) -> None:
        self.write_u8(1 if value else 0)

    def write_i8(self, value: int) -> None:
        self.write(struct.pack(">b", value))

    def write_u8(self, value: int) -> None:
        self.write(struct.pack(">B", value))

    def write_i16(self, value: int) -> None:
        self.write(struct.pack(">h", value))

    def write_u16(self, value: int) -> None:
        self.write(struct.pack(">H", value))

    def write_i32(self, value: int) -> None:
        self.write(struct.pack(">i", value))

    def write_u32(self, value: int) -> None:
        self.write(struct.pack(">I", value))

    def write_i64(self, value: int) -> None:
        self.write(struct.pack(">q", value))

    def write_u64(self, value: int) -> None:
        self.write(struct.pack(">Q", value))

    def write_f32(self, value: float) -> None:
        self.write(struct.pack(">f", value))

    def write_f64(self, value: float) -> None:
        self.write(struct.pack(">d", value))

    def write_varint(self, value: int) -> None:
        self.write(encode_varint(value))

    def write_varlong(self, value: int) -> None:
        self.write(encode_varlong(value))

    def write_byte_array(self, value: bytes) -> None:
        self.write_varint(len(value))
        self.write(value)

    def write_string(self, value: str, max_chars: int = 32767) -> None:
        if len(value) > max_chars:
            raise ProtocolError("String exceeds maximum character length")
        self.write_byte_array(value.encode("utf-8"))

    def write_uuid(self, value: UUID) -> None:
        self.write(value.bytes)

    def write_position(self, x: int, y: int, z: int) -> None:
        packed = ((x & 0x3FFFFFF) << 38) | ((z & 0x3FFFFFF) << 12) | (y & 0xFFF)
        self.write_u64(packed)
