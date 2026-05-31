from __future__ import annotations

import socket
import threading
import time
from typing import Callable

from pymcclient import MinecraftProxy


def test_proxy_forwards_bidirectional_bytes() -> None:
    received = []
    server = MockTcpServer(lambda conn: _echo_once(conn, received)).start()
    proxy = MinecraftProxy(listen_port=0, remote_host="127.0.0.1", remote_port=server.port, timeout=1).start()
    connected = []
    closed = []
    proxy.on_event("connected", lambda ctx: connected.append(ctx))
    proxy.on_event("closed", lambda ctx: closed.append(ctx))

    try:
        with socket.create_connection(proxy.local_address, timeout=1) as client:
            client.sendall(b"ping")
            assert client.recv(1024) == b"echo:ping"
    finally:
        proxy.stop()
        server.stop()

    assert received == [b"ping"]
    assert wait_for(lambda: len(connected) == 1)
    assert wait_for(lambda: len(closed) >= 1)
    assert connected[0].bytes_from_client == 4
    assert connected[0].bytes_from_server == 9


def test_proxy_callbacks_can_replace_bytes() -> None:
    received = []
    server = MockTcpServer(lambda conn: _echo_once(conn, received)).start()
    proxy = MinecraftProxy(listen_port=0, remote_host="127.0.0.1", remote_port=server.port, timeout=1)
    proxy.on_client_bytes(lambda data, _ctx: data.upper())
    proxy.on_server_bytes(lambda data, _ctx: data.replace(b"echo", b"reply"))
    proxy.start()

    try:
        with socket.create_connection(proxy.local_address, timeout=1) as client:
            client.sendall(b"ping")
            assert client.recv(1024) == b"reply:PING"
    finally:
        proxy.stop()
        server.stop()

    assert received == [b"PING"]


def test_proxy_callbacks_can_drop_bytes() -> None:
    received = []
    done = threading.Event()

    def handler(conn: socket.socket) -> None:
        conn.settimeout(0.2)
        try:
            received.append(conn.recv(1024))
        except TimeoutError:
            pass
        finally:
            done.set()

    server = MockTcpServer(handler).start()
    proxy = MinecraftProxy(listen_port=0, remote_host="127.0.0.1", remote_port=server.port, timeout=1)
    proxy.on_client_bytes(lambda _data, _ctx: None)
    proxy.start()

    try:
        with socket.create_connection(proxy.local_address, timeout=1) as client:
            client.sendall(b"drop-me")
            assert done.wait(1)
    finally:
        proxy.stop()
        server.stop()

    assert received == []


def test_proxy_stop_closes_listener() -> None:
    server = MockTcpServer(lambda _conn: None).start()
    proxy = MinecraftProxy(listen_port=0, remote_host="127.0.0.1", remote_port=server.port, timeout=1).start()
    address = proxy.local_address

    proxy.stop()
    server.stop()

    try:
        socket.create_connection(address, timeout=0.2)
    except OSError:
        pass
    else:
        raise AssertionError("proxy listener accepted a connection after stop")


class MockTcpServer:
    def __init__(self, handler: Callable[[socket.socket], None]) -> None:
        self.handler = handler
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._listening = threading.Event()
        self.port = 0

    def start(self) -> MockTcpServer:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._listening.wait(1)
        return self

    def stop(self) -> None:
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1)

    def _run(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            sock.settimeout(1)
            self._socket = sock
            self.port = sock.getsockname()[1]
            self._listening.set()
            try:
                conn, _addr = sock.accept()
            except OSError:
                return
            with conn:
                self.handler(conn)


def _echo_once(conn: socket.socket, received: list[bytes]) -> None:
    data = conn.recv(1024)
    received.append(data)
    conn.sendall(b"echo:" + data)


def wait_for(predicate: Callable[[], bool], timeout: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()
