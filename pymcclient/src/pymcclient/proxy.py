"""Transparent TCP proxy for Minecraft connections."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import socket
import threading
import time
from typing import Callable

from pymcclient.protocol.constants import DEFAULT_SERVER_PORT
from pymcclient.srv import resolve_minecraft_address


class ProxyDirection(str, Enum):
    CLIENT_TO_SERVER = "client_to_server"
    SERVER_TO_CLIENT = "server_to_client"


@dataclass(slots=True)
class ProxyConnectionContext:
    id: int
    client_address: tuple[str, int]
    remote_address: tuple[str, int]
    connected_at: float = field(default_factory=time.time)
    bytes_from_client: int = 0
    bytes_from_server: int = 0
    closed_at: float | None = None
    error: BaseException | None = None

    @property
    def closed(self) -> bool:
        return self.closed_at is not None


ByteCallback = Callable[[bytes, ProxyConnectionContext], bytes | None]
EventCallback = Callable[[ProxyConnectionContext], None]


@dataclass(slots=True)
class MinecraftProxy:
    """Forward an official client to a real server without decrypting traffic.

    This is useful for online-mode transparent proxying. Because encrypted
    online-mode traffic is opaque, callbacks operate on arbitrary TCP byte
    chunks rather than decoded Minecraft packets.
    """

    listen_host: str = "127.0.0.1"
    listen_port: int = 25566
    remote_host: str = "127.0.0.1"
    remote_port: int = DEFAULT_SERVER_PORT
    timeout: float = 10.0
    buffer_size: int = 65536
    use_srv: bool = True
    _client_callbacks: list[ByteCallback] = field(default_factory=list, init=False)
    _server_callbacks: list[ByteCallback] = field(default_factory=list, init=False)
    _event_callbacks: dict[str, list[EventCallback]] = field(default_factory=dict, init=False)
    _stop_event: threading.Event = field(default_factory=threading.Event, init=False)
    _listening_event: threading.Event = field(default_factory=threading.Event, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _server_socket: socket.socket | None = field(default=None, init=False)
    _thread: threading.Thread | None = field(default=None, init=False)
    _sockets: list[socket.socket] = field(default_factory=list, init=False)
    _next_connection_id: int = field(default=1, init=False)

    def on_client_bytes(self, callback: ByteCallback) -> None:
        """Register a client-to-server byte callback."""

        self._client_callbacks.append(callback)

    def on_server_bytes(self, callback: ByteCallback) -> None:
        """Register a server-to-client byte callback."""

        self._server_callbacks.append(callback)

    def on_event(self, event_name: str, callback: EventCallback) -> None:
        """Register an event callback: connected, closed, or error."""

        self._event_callbacks.setdefault(event_name, []).append(callback)

    @property
    def local_address(self) -> tuple[str, int]:
        if self._server_socket is None:
            return self.listen_host, self.listen_port
        host, port = self._server_socket.getsockname()[:2]
        return str(host), int(port)

    def start(self) -> MinecraftProxy:
        """Start serving in a background thread."""

        if self._thread is not None and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._listening_event.clear()
        self._thread = threading.Thread(target=self.serve_forever, name="pymcclient-proxy", daemon=True)
        self._thread.start()
        if not self._listening_event.wait(self.timeout):
            raise TimeoutError("Proxy listener did not start")
        return self

    def serve_forever(self) -> None:
        """Serve until `stop()` is called."""

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
            server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_socket.bind((self.listen_host, self.listen_port))
            server_socket.listen()
            server_socket.settimeout(0.2)
            self._server_socket = server_socket
            self._listening_event.set()
            try:
                while not self._stop_event.is_set():
                    try:
                        client_socket, client_address = server_socket.accept()
                    except TimeoutError:
                        continue
                    except OSError:
                        if self._stop_event.is_set():
                            break
                        raise
                    self._start_connection(client_socket, client_address)
            finally:
                self._server_socket = None
                self._listening_event.set()

    def stop(self) -> None:
        """Stop accepting new clients and close active sockets."""

        self._stop_event.set()
        with self._lock:
            sockets = list(self._sockets)
            listener = self._server_socket
        if listener is not None:
            self._close_socket(listener)
        for sock in sockets:
            self._close_socket(sock)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=self.timeout)

    def close(self) -> None:
        self.stop()

    def _start_connection(
        self,
        client_socket: socket.socket,
        client_address: tuple[str, int],
    ) -> None:
        try:
            resolved = resolve_minecraft_address(
                self.remote_host,
                self.remote_port,
                use_srv=self.use_srv,
                timeout=min(self.timeout, 2.0),
            )
            server_socket = socket.create_connection((resolved.connect_host, resolved.connect_port), self.timeout)
            client_socket.settimeout(0.2)
            server_socket.settimeout(0.2)
        except Exception:
            self._close_socket(client_socket)
            raise

        context = ProxyConnectionContext(
            id=self._take_connection_id(),
            client_address=(client_address[0], int(client_address[1])),
            remote_address=(resolved.connect_host, resolved.connect_port),
        )
        with self._lock:
            self._sockets.extend([client_socket, server_socket])
        self._emit("connected", context)

        threading.Thread(
            target=self._pump,
            args=(
                client_socket,
                server_socket,
                context,
                ProxyDirection.CLIENT_TO_SERVER,
                self._client_callbacks,
            ),
            name=f"pymcclient-proxy-{context.id}-c2s",
            daemon=True,
        ).start()
        threading.Thread(
            target=self._pump,
            args=(
                server_socket,
                client_socket,
                context,
                ProxyDirection.SERVER_TO_CLIENT,
                self._server_callbacks,
            ),
            name=f"pymcclient-proxy-{context.id}-s2c",
            daemon=True,
        ).start()

    def _pump(
        self,
        source: socket.socket,
        target: socket.socket,
        context: ProxyConnectionContext,
        direction: ProxyDirection,
        callbacks: list[ByteCallback],
    ) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    data = source.recv(self.buffer_size)
                except TimeoutError:
                    continue
                except OSError:
                    break
                if not data:
                    break

                if direction == ProxyDirection.CLIENT_TO_SERVER:
                    context.bytes_from_client += len(data)
                else:
                    context.bytes_from_server += len(data)

                forwarded = self._apply_callbacks(data, context, callbacks)
                if forwarded is not None and len(forwarded) > 0:
                    target.sendall(forwarded)
        except BaseException as exc:
            context.error = exc
            self._emit("error", context)
        finally:
            self._close_pair(source, target, context)

    def _apply_callbacks(
        self,
        data: bytes,
        context: ProxyConnectionContext,
        callbacks: list[ByteCallback],
    ) -> bytes | None:
        current: bytes | None = data
        for callback in callbacks:
            if current is None:
                return None
            current = callback(current, context)
            if current is not None and not isinstance(current, bytes):
                current = bytes(current)
        return current

    def _close_pair(
        self,
        left: socket.socket,
        right: socket.socket,
        context: ProxyConnectionContext,
    ) -> None:
        self._close_socket(left)
        self._close_socket(right)
        with self._lock:
            self._sockets = [sock for sock in self._sockets if sock not in (left, right)]
        if context.closed_at is None:
            context.closed_at = time.time()
            self._emit("closed", context)

    def _close_socket(self, sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def _emit(self, event_name: str, context: ProxyConnectionContext) -> None:
        for callback in self._event_callbacks.get(event_name, []):
            callback(context)

    def _take_connection_id(self) -> int:
        with self._lock:
            connection_id = self._next_connection_id
            self._next_connection_id += 1
            return connection_id
