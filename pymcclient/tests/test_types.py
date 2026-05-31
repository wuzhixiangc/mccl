from __future__ import annotations

from uuid import UUID

import pytest

from pymcclient.auth import OfflineProfile
from pymcclient.protocol.types import BufferReader, BufferWriter, ProtocolError


@pytest.mark.parametrize(
    "value,encoded",
    [
        (0, b"\x00"),
        (1, b"\x01"),
        (127, b"\x7f"),
        (128, b"\x80\x01"),
        (255, b"\xff\x01"),
        (2_147_483_647, b"\xff\xff\xff\xff\x07"),
        (-1, b"\xff\xff\xff\xff\x0f"),
    ],
)
def test_varint_round_trip(value: int, encoded: bytes) -> None:
    writer = BufferWriter.create()
    writer.write_varint(value)
    assert writer.bytes() == encoded
    assert BufferReader(encoded).read_varint() == value


def test_string_uuid_and_position_round_trip() -> None:
    writer = BufferWriter.create()
    uuid = UUID("12345678-1234-5678-1234-567812345678")
    writer.write_string("hello")
    writer.write_uuid(uuid)
    writer.write_position(-12, 64, 35)

    reader = BufferReader(writer.bytes())
    assert reader.read_string() == "hello"
    assert reader.read_uuid() == uuid
    assert reader.read_position() == (-12, 64, 35)


def test_reader_rejects_truncated_values() -> None:
    with pytest.raises(ProtocolError):
        BufferReader(b"\x80\x80\x80\x80\x80\x00").read_varint()


def test_offline_uuid_matches_notchian_algorithm() -> None:
    assert str(OfflineProfile.from_username("Notch").uuid) == "b50ad385-829d-3141-a216-7e7d7539ba7f"
