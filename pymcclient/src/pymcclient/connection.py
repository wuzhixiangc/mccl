"""Synchronous TCP connection for Minecraft packet IO."""

from __future__ import annotations

from dataclasses import dataclass, field
import socket
from typing import Any, Callable

from pymcclient.packets.all import create_default_registry
from pymcclient.packets.registry import PacketDirection, PacketRegistry, ProtocolState
from pymcclient.protocol.constants import DEFAULT_SERVER_PORT, MAX_PACKET_LENGTH
from pymcclient.protocol.framing import PacketFrame, PacketFramer
from pymcclient.protocol.types import ProtocolError, decode_varint_from
from pymcclient.srv import MinecraftServerAddress, resolve_minecraft_address


@dataclass(slots=True)
class Connection:
    host: str
    port: int = DEFAULT_SERVER_PORT
    timeout: float = 10.0
    use_srv: bool = True
    debug_callback: Callable[[str], None] | None = None
    registry: PacketRegistry = field(default_factory=create_default_registry)
    state: ProtocolState = ProtocolState.HANDSHAKING
    framer: PacketFramer = field(default_factory=PacketFramer)
    resolved_address: MinecraftServerAddress | None = None
    _socket: socket.socket | None = None

    def connect(self) -> None:
        if self._socket is not None:
            return
        self.resolved_address = resolve_minecraft_address(
            self.host,
            self.port,
            use_srv=self.use_srv,
            timeout=min(self.timeout, 2.0),
        )
        if self.resolved_address.srv_record is not None:
            self._debug(
                f"SRV {self.host}:{self.port} -> "
                f"{self.resolved_address.connect_host}:{self.resolved_address.connect_port}"
            )
        self._socket = socket.create_connection(
            (self.resolved_address.connect_host, self.resolved_address.connect_port),
            self.timeout,
        )
        self._socket.settimeout(self.timeout)

    def close(self) -> None:
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def __enter__(self) -> Connection:
        self.connect()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    def enable_compression(self, threshold: int) -> None:
        self.framer.enable_compression(threshold)

    def send_packet(self, packet_id: int, payload: bytes = b"") -> None:
        sock = self._require_socket()
        sock.sendall(self.framer.encode(packet_id, payload))
        self._debug(f"C->S {self.state.value} 0x{packet_id:02x} payload={len(payload)}")

    def send_named(self, name: str, value: Any = None) -> None:
        packet_id, payload = self.registry.encode(
            self.state,
            PacketDirection.TO_SERVER,
            name,
            value,
        )
        self.send_packet(packet_id, payload)

    def read_frame(self) -> PacketFrame:
        length = self._read_varint()
        if length < 0 or length > MAX_PACKET_LENGTH:
            raise ProtocolError("Invalid packet length")
        body = self._recv_exact(length)
        return self.framer.decode_body(body)

    def read_named(self) -> Any:
        frame = self.read_frame()
        definition = self.registry.get_by_id(self.state, PacketDirection.TO_CLIENT, frame.packet_id)
        name = definition.name if definition is not None else f"unknown_0x{frame.packet_id:02x}"
        self._debug(f"S->C {self.state.value} 0x{frame.packet_id:02x} {name} payload={len(frame.payload)}")
        return self.registry.decode(
            self.state,
            PacketDirection.TO_CLIENT,
            frame.packet_id,
            frame.payload,
        )

    def _require_socket(self) -> socket.socket:
        if self._socket is None:
            raise RuntimeError("Connection is not open")
        return self._socket

    def _read_varint(self) -> int:
        sock = self._require_socket()

        def read_byte() -> int:
            data = sock.recv(1)
            if not data:
                raise EOFError("Connection closed while reading VarInt")
            return data[0]

        return decode_varint_from(read_byte)

    def _recv_exact(self, length: int) -> bytes:
        sock = self._require_socket()
        chunks = bytearray()
        while len(chunks) < length:
            chunk = sock.recv(length - len(chunks))
            if not chunk:
                raise EOFError("Connection closed while reading packet")
            chunks.extend(chunk)
        return bytes(chunks)

    def _debug(self, message: str) -> None:
        if self.debug_callback is not None:
            self.debug_callback(message)
