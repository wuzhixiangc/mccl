"""Packet framing with optional Minecraft compression."""

from __future__ import annotations

from dataclasses import dataclass
import zlib

from pymcclient.protocol.constants import MAX_PACKET_LENGTH
from pymcclient.protocol.types import (
    BufferReader,
    BufferWriter,
    ProtocolError,
    encode_varint,
)


@dataclass(frozen=True, slots=True)
class PacketFrame:
    """A decoded packet frame."""

    packet_id: int
    payload: bytes


@dataclass(slots=True)
class PacketFramer:
    """Encode and decode packet frames for a connection."""

    compression_threshold: int | None = None

    @property
    def compression_enabled(self) -> bool:
        return self.compression_threshold is not None and self.compression_threshold >= 0

    def enable_compression(self, threshold: int) -> None:
        self.compression_threshold = threshold

    def disable_compression(self) -> None:
        self.compression_threshold = None

    def encode(self, packet_id: int, payload: bytes = b"") -> bytes:
        packet = encode_varint(packet_id) + payload
        if not self.compression_enabled:
            return encode_varint(len(packet)) + packet

        assert self.compression_threshold is not None
        if len(packet) >= self.compression_threshold:
            body = encode_varint(len(packet)) + zlib.compress(packet)
        else:
            body = encode_varint(0) + packet
        return encode_varint(len(body)) + body

    def decode_body(self, body: bytes) -> PacketFrame:
        if len(body) > MAX_PACKET_LENGTH:
            raise ProtocolError("Packet body exceeds maximum length")

        if self.compression_enabled:
            reader = BufferReader(body)
            data_length = reader.read_varint()
            compressed_or_plain = reader.read(reader.remaining())
            if data_length:
                packet_data = zlib.decompress(compressed_or_plain)
                if len(packet_data) != data_length:
                    raise ProtocolError("Compressed packet length mismatch")
            else:
                packet_data = compressed_or_plain
        else:
            packet_data = body

        reader = BufferReader(packet_data)
        packet_id = reader.read_varint()
        return PacketFrame(packet_id=packet_id, payload=reader.read(reader.remaining()))

    @staticmethod
    def payload(*writers: bytes) -> bytes:
        out = BufferWriter.create()
        for writer in writers:
            out.write(writer)
        return out.bytes()
