from __future__ import annotations

from pymcclient.protocol.constants import DEFAULT_SERVER_PORT
from pymcclient.srv import resolve_minecraft_address


def test_resolve_minecraft_address_uses_srv_on_default_port(monkeypatch) -> None:
    monkeypatch.setattr(
        "pymcclient.srv.lookup_minecraft_srv",
        lambda host, *, timeout=1.0: ("srv.example", 25570) if host == "example.com" else None,
    )

    resolved = resolve_minecraft_address("example.com", DEFAULT_SERVER_PORT)

    assert resolved.host == "example.com"
    assert resolved.port == DEFAULT_SERVER_PORT
    assert resolved.connect_host == "srv.example"
    assert resolved.connect_port == 25570
    assert resolved.srv_record == ("srv.example", 25570)


def test_resolve_minecraft_address_skips_srv_for_explicit_port(monkeypatch) -> None:
    monkeypatch.setattr(
        "pymcclient.srv.lookup_minecraft_srv",
        lambda host, *, timeout=1.0: ("srv.example", 25570),
    )

    resolved = resolve_minecraft_address("example.com", 25566)

    assert resolved.connect_host == "example.com"
    assert resolved.connect_port == 25566
    assert resolved.srv_record is None


def test_resolve_minecraft_address_skips_srv_for_ip(monkeypatch) -> None:
    monkeypatch.setattr(
        "pymcclient.srv.lookup_minecraft_srv",
        lambda host, *, timeout=1.0: ("srv.example", 25570),
    )

    resolved = resolve_minecraft_address("127.0.0.1", DEFAULT_SERVER_PORT)

    assert resolved.connect_host == "127.0.0.1"
    assert resolved.connect_port == DEFAULT_SERVER_PORT
    assert resolved.srv_record is None
