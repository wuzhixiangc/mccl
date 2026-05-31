from __future__ import annotations

import hashlib

from pymcclient import DecryptedPacketBridge, MitmDirection, MitmPacketEvent, MitmRawPacket
from pymcclient.crypto import AesCfb8Stream, RsaKeyPair, minecraft_server_hash
from pymcclient.packets.handshaking import Handshake
from pymcclient.packets.play import Transfer
from pymcclient.packets.registry import PacketDirection, ProtocolState, RawPacket
from pymcclient.protocol.framing import PacketFrame
from pymcclient.protocol.types import BufferWriter


def test_packet_callbacks_drop_by_packet_id() -> None:
    bridge = DecryptedPacketBridge()
    bridge.callbacks.on_client_packet_id(0x00, lambda event: None)
    packet_id, payload = bridge.registry.encode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        "set_protocol",
        Handshake("localhost", 25565, next_state=2),
    )

    result = bridge.process(
        PacketFrame(packet_id, payload),
        direction=MitmDirection.CLIENT_TO_SERVER,
        state=ProtocolState.HANDSHAKING,
    )

    assert result is None


def test_packet_callbacks_replace_by_packet_name() -> None:
    bridge = DecryptedPacketBridge()
    seen = []

    def replace(event: MitmPacketEvent):
        seen.append(event.name)
        return Handshake("rewritten.local", 25566, next_state=2)

    bridge.callbacks.on_client_packet("set_protocol", replace)
    packet_id, payload = bridge.registry.encode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        "set_protocol",
        Handshake("localhost", 25565, next_state=2),
    )

    result = bridge.process(
        PacketFrame(packet_id, payload),
        direction=MitmDirection.CLIENT_TO_SERVER,
        state=ProtocolState.HANDSHAKING,
    )
    assert isinstance(result, MitmRawPacket)
    decoded = bridge.registry.decode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        result.packet_id,
        result.payload,
    )

    assert seen == ["set_protocol"]
    assert decoded.server_host == "rewritten.local"
    assert decoded.server_port == 25566


def test_packet_callbacks_can_replace_raw_payload() -> None:
    bridge = DecryptedPacketBridge()
    replacement = BufferWriter.create()
    replacement.write_varint(774)
    replacement.write_string("raw.local")
    replacement.write_u16(25567)
    replacement.write_varint(2)
    bridge.callbacks.on_client_packet("set_protocol", lambda _event: replacement.bytes())
    packet_id, payload = bridge.registry.encode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        "set_protocol",
        Handshake("localhost", 25565, next_state=2),
    )

    result = bridge.process(
        PacketFrame(packet_id, payload),
        direction=MitmDirection.CLIENT_TO_SERVER,
        state=ProtocolState.HANDSHAKING,
    )
    assert isinstance(result, MitmRawPacket)
    decoded = bridge.registry.decode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        result.packet_id,
        result.payload,
    )

    assert decoded.server_host == "raw.local"
    assert decoded.server_port == 25567


def test_decode_errors_forward_raw_packet() -> None:
    bridge = DecryptedPacketBridge()
    seen = []
    bridge.callbacks.on_server_packet_id(0x46, lambda event: seen.append(event) or event)

    result = bridge.process(
        PacketFrame(0x46, b"\x01"),
        direction=MitmDirection.SERVER_TO_CLIENT,
        state=ProtocolState.PLAY,
    )

    assert isinstance(result, MitmRawPacket)
    assert result.packet_id == 0x46
    assert result.payload == b"\x01"
    assert seen[0].name == "position_decode_error"


def test_bridge_reports_unmodified_without_callbacks() -> None:
    bridge = DecryptedPacketBridge()
    packet_id, payload = bridge.registry.encode(
        ProtocolState.HANDSHAKING,
        PacketDirection.TO_SERVER,
        "set_protocol",
        Handshake("localhost", 25565, next_state=2),
    )

    result, modified, event = bridge.process_with_status(
        PacketFrame(packet_id, payload),
        direction=MitmDirection.CLIENT_TO_SERVER,
        state=ProtocolState.HANDSHAKING,
    )

    assert isinstance(result, MitmRawPacket)
    assert modified is False
    assert result.packet_id == packet_id
    assert result.payload == payload
    assert event.name == "set_protocol"


def test_transfer_callback_receives_decoded_packet() -> None:
    bridge = DecryptedPacketBridge()
    seen = []
    packet_id, payload = bridge.registry.encode(
        ProtocolState.PLAY,
        PacketDirection.TO_CLIENT,
        "transfer",
        Transfer("target.example", 25570),
    )

    def capture(event: MitmPacketEvent) -> MitmPacketEvent:
        seen.append(event.decoded)
        return event

    bridge.callbacks.on_server_packet("transfer", capture)
    result, modified, event = bridge.process_with_status(
        PacketFrame(packet_id, payload),
        direction=MitmDirection.SERVER_TO_CLIENT,
        state=ProtocolState.PLAY,
    )

    assert isinstance(result, MitmRawPacket)
    assert modified is True
    assert event.name == "transfer"
    assert seen == [Transfer("target.example", 25570)]


def test_raw_packet_callback_by_newly_registered_name() -> None:
    bridge = DecryptedPacketBridge()
    seen = []
    bridge.callbacks.on_server_packet("profileless_chat", lambda event: seen.append(event) or event)

    result, modified, event = bridge.process_with_status(
        PacketFrame(0x21, b"raw-chat"),
        direction=MitmDirection.SERVER_TO_CLIENT,
        state=ProtocolState.PLAY,
    )

    assert isinstance(result, MitmRawPacket)
    assert modified is True
    assert event.name == "profileless_chat"
    assert isinstance(seen[0].decoded, RawPacket)
    assert seen[0].payload == b"raw-chat"


def test_crypto_helpers_round_trip_and_server_hash() -> None:
    key_pair = RsaKeyPair.generate()
    ciphertext = key_pair.encrypt_with_public_key(b"hello")
    assert key_pair.decrypt_pkcs1v15(ciphertext) == b"hello"

    stream_a = AesCfb8Stream(b"0123456789abcdef")
    stream_b = AesCfb8Stream(b"0123456789abcdef")
    encrypted = stream_a.encrypt(b"minecraft")
    assert stream_b.decrypt(encrypted) == b"minecraft"

    expected_digest = hashlib.sha1(b"" + b"secret" + b"public").digest()
    expected = format(int.from_bytes(expected_digest, "big", signed=True), "x")
    assert minecraft_server_hash("", b"secret", b"public") == expected
