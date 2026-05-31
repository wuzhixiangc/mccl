from __future__ import annotations

from pymcclient.protocol.framing import PacketFramer


def test_uncompressed_packet_frame_round_trip() -> None:
    framer = PacketFramer()
    encoded = framer.encode(0x2A, b"payload")
    frame = framer.decode_body(encoded[1:])
    assert frame.packet_id == 0x2A
    assert frame.payload == b"payload"


def test_compressed_packet_frame_round_trip() -> None:
    framer = PacketFramer(compression_threshold=1)
    encoded = framer.encode(0x01, b"hello world" * 10)
    packet_length = encoded[0]
    frame = framer.decode_body(encoded[1 : 1 + packet_length])
    assert frame.packet_id == 0x01
    assert frame.payload == b"hello world" * 10


def test_below_threshold_packet_stays_plain_inside_compressed_framing() -> None:
    framer = PacketFramer(compression_threshold=100)
    encoded = framer.encode(0x01, b"small")
    body = encoded[1:]
    assert body[0] == 0
    frame = framer.decode_body(body)
    assert frame.packet_id == 0x01
    assert frame.payload == b"small"
