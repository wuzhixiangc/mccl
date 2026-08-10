from __future__ import annotations

import asyncio
import base64
import contextvars
import gzip
import hashlib
import json
import sqlite3
import time
import pytest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from botc.http_server import AircoinLedger, BotCHttpSettings, start_botc_http_server
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from starlette.testclient import TestClient

from scripts.botc_mcp import (
    BotCHttpClient,
    BotCTokenVerifier,
    build_mcp_server,
    main as mcp_main,
)
from scripts.botc_tmp_token import main as tmp_token_main, parse_ttl
from scripts.botc_tokens import main as tokens_main


class FakeBot:
    def __init__(self) -> None:
        self.started: list[tuple[str, str, str]] = []
        self.stopped: list[tuple[str, str]] = []
        self.child_commands: list[tuple[str, str, str, str]] = []
        self.root_chat: list[tuple[str, str]] = []
        self.root_tell: list[tuple[str, str, str]] = []
        self.entity_requests: list[tuple[str, str, bool, float | None, int]] = []
        self.snapshot_requests: list[tuple[str, str, int, int, int]] = []
        self.map_chunk_requests: list[tuple[str, str, int, int, bool, bool, int]] = []
        self.structure_requests: list[tuple[str, str, str, str, dict]] = []

    def http_runtime_status(self) -> dict:
        return {"root_username": "rootbot", "children": []}

    def http_child_status(self, owner: str, username: str) -> dict:
        return {"name": username, "owner": owner, "running": False, "ready": False}

    def http_drain_child_replies(self, owner: str, username: str, *, limit: int = 50) -> list[dict]:
        return []

    def http_start_child(self, owner: str, username: str, password: str) -> dict:
        self.started.append((owner, username, password))
        return {"name": username, "owner": owner, "running": True}

    def http_stop_child(self, owner: str, username: str) -> dict:
        self.stopped.append((owner, username))
        return {"name": username, "owner": owner, "running": False}

    def http_enqueue_child_command(self, owner: str, username: str, kind: str, message: str = "") -> dict:
        self.child_commands.append((owner, username, kind, message))
        return {"queued": True, "bot": username, "kind": kind}

    def http_root_chat(self, owner: str, message: str) -> dict:
        self.root_chat.append((owner, message))
        return {"queued": True, "kind": "chat"}

    def http_root_tell(self, owner: str, target: str, message: str) -> dict:
        self.root_tell.append((owner, target, message))
        return {"queued": True, "kind": "tell"}

    def http_child_entities(
        self,
        owner: str,
        username: str,
        *,
        include_dead: bool = False,
        max_distance: float | None = None,
        limit: int = 100,
    ) -> dict:
        self.entity_requests.append((owner, username, include_dead, max_distance, limit))
        return {"count": 1, "entities": [{"entity_id": 1, "name": "Steve"}]}

    def http_child_map_chunk(
        self,
        owner: str,
        username: str,
        *,
        chunk_x: int,
        chunk_z: int,
        include_blocks: bool = False,
        include_air: bool = False,
        max_blocks: int = 4096,
    ) -> dict:
        self.map_chunk_requests.append((owner, username, chunk_x, chunk_z, include_blocks, include_air, max_blocks))
        return {"chunk": {"x": chunk_x, "z": chunk_z}, "loaded": True}

    def http_child_snapshot(
        self,
        owner: str,
        username: str,
        *,
        entity_limit: int = 100,
        chunk_limit: int = 256,
        inventory_limit: int = 256,
    ) -> dict:
        self.snapshot_requests.append(
            (owner, username, entity_limit, chunk_limit, inventory_limit)
        )
        return {"player": {"username": username}, "world": {"loaded_chunks": []}}

    def http_child_structure(
        self,
        owner: str,
        username: str,
        *,
        token_hash: str,
        action: str,
        body: dict,
    ) -> dict:
        self.structure_requests.append(
            (owner, username, token_hash, action, body)
        )
        return {"queued": True, "action": action, "username": username}


def request_json(
    base: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    method: str | None = None,
) -> tuple[int, dict]:
    headers = {}
    data = None
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = Request(base + path, data=data, headers=headers, method=method or ("POST" if body is not None else "GET"))
    try:
        with urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def request_raw(
    base: str,
    path: str,
    body: str,
    *,
    token: str,
    content_type: str = "application/json5",
) -> tuple[int, dict]:
    request = Request(
        base + path,
        data=body.encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": content_type,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def start_fake_server(tmp_path):
    bot = FakeBot()
    runtime = start_botc_http_server(
        bot,
        BotCHttpSettings(
            enabled=True,
            host="127.0.0.1",
            port=0,
            admin_token="admin-token",
            db_path=tmp_path / "http.sqlite3",
        ),
    )
    host, port = runtime.server.server_address
    return bot, runtime, f"http://{host}:{port}"


def create_user(base: str, *, amount: int = 10) -> None:
    status, payload = request_json(
        base,
        "/api/admin/tokens",
        token="admin-token",
        body={"token": "user-token", "owner": "Alice", "username": "botAlice", "password": "pw"},
    )
    assert status == 200, payload
    status, payload = request_json(
        base,
        "/api/admin/grant",
        token="admin-token",
        body={"token": "user-token", "amount": amount},
    )
    assert status == 200, payload


def structure_upload(name: str = "minecraft:test_house") -> dict:
    manifest = {
        "schema": "botc.structure.v1",
        "name": name,
        "data_version": 4325,
        "minecraft_version": "1.21.11",
        "size": [2, 1, 1],
        "palette": [
            {
                "name": "minecraft:stone",
                "properties": {},
                "placement_item": "minecraft:stone",
                "support": "placeable",
            }
        ],
        "blocks": [{"pos": [0, 0, 0], "state": 0}, {"pos": [1, 0, 0], "state": 0}],
        "entities": [],
        "recipes": [],
        "metadata": {},
    }
    compressed = gzip.compress(json.dumps(manifest).encode("utf-8"))
    return {
        "name": name,
        "encoding": "gzip+base64",
        "sha256": hashlib.sha256(compressed).hexdigest(),
        "data": base64.b64encode(compressed).decode("ascii"),
    }


def test_http_api_rejects_missing_token(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        status, payload = request_json(base, "/api/status")
    finally:
        runtime.stop()

    assert status == 401
    assert payload["error"]["code"] == "missing_token"


def test_http_service_rejects_non_loopback_bind(tmp_path) -> None:
    with pytest.raises(ValueError, match="loopback"):
        start_botc_http_server(
            FakeBot(),
            BotCHttpSettings(
                enabled=True,
                host="0.0.0.0",
                port=0,
                admin_token="admin-token",
                db_path=tmp_path / "http.sqlite3",
            ),
        )


def test_http_settings_require_admin_token(tmp_path) -> None:
    with pytest.raises(ValueError, match="admin token"):
        start_botc_http_server(
            FakeBot(),
            BotCHttpSettings(
                enabled=True,
                port=0,
                db_path=tmp_path / "http.sqlite3",
            ),
        )


def test_aircoin_ledger_migrates_existing_token_table(tmp_path) -> None:
    db_path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE tokens (
                token_hash TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                username TEXT NOT NULL,
                password TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )

    AircoinLedger(db_path, admin_token="admin-token")

    with sqlite3.connect(db_path) as conn:
        columns = {
            str(row[1])
            for row in conn.execute("PRAGMA table_info(tokens)").fetchall()
        }
    assert {"unlimited", "parent_token_hash", "expires_at"} <= columns


def test_http_api_responses_remain_standard_json(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        request = Request(
            base + "/api/status",
            headers={"Authorization": "Bearer admin-token"},
        )
        with urlopen(request, timeout=5) as response:
            content_type = response.headers["Content-Type"]
            payload = json.loads(response.read().decode("utf-8"))
    finally:
        runtime.stop()

    assert content_type == "application/json; charset=utf-8"
    assert payload["ok"] is True


@pytest.mark.parametrize("content_type", ["application/json", "application/json5"])
def test_http_api_accepts_handwritten_json5(tmp_path, content_type: str) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        status, payload = request_raw(
            base,
            "/api/root/chat",
            """
            {
              // Comments, unquoted keys, single quotes, and trailing commas
              // are accepted for manually written requests.
              message: 'hello from JSON5',
            }
            """,
            token="admin-token",
            content_type=content_type,
        )
    finally:
        runtime.stop()

    assert status == 200, payload
    assert payload["ok"] is True
    assert bot.root_chat == [("admin", "hello from JSON5")]


def test_http_api_rejects_invalid_json5(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        status, payload = request_raw(
            base,
            "/api/root/chat",
            "{ message: }",
            token="admin-token",
        )
    finally:
        runtime.stop()

    assert status == 400
    assert payload["error"] == {
        "code": "bad_json",
        "message": "Invalid JSON/JSON5 body",
    }


def test_http_api_rejects_non_object_json5_root(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        status, payload = request_raw(
            base,
            "/api/root/chat",
            "['not', 'an', 'object',]",
            token="admin-token",
        )
    finally:
        runtime.stop()

    assert status == 400
    assert payload["error"] == {
        "code": "bad_json",
        "message": "JSON/JSON5 body must be an object",
    }


def test_admin_can_create_token_and_grant_aircoins(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        status, payload = request_json(base, "/api/status", token="user-token")
    finally:
        runtime.stop()

    assert status == 200
    assert payload["data"]["owner"] == "Alice"
    assert payload["data"]["balance"] == 10


def test_admin_can_list_get_and_revoke_tokens(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_status, created = request_json(
            base,
            "/api/admin/tokens",
            token="admin-token",
            body={
                "token": "crud-token",
                "username": "crudBot",
                "unlimited": True,
            },
        )
        token_hash = created["data"]["token_hash"]
        list_status, listed = request_json(
            base,
            "/api/admin/tokens?limit=10",
            token="admin-token",
        )
        get_status, fetched = request_json(
            base,
            f"/api/admin/tokens/{token_hash}",
            token="admin-token",
        )
        delete_status, deleted = request_json(
            base,
            f"/api/admin/tokens/{token_hash}",
            token="admin-token",
            method="DELETE",
        )
        auth_status, auth_error = request_json(
            base,
            "/api/status",
            token="crud-token",
        )
    finally:
        runtime.stop()

    assert create_status == 200
    assert created["data"]["active"] is True
    assert list_status == 200
    assert listed["data"]["tokens"] == [fetched["data"]]
    assert get_status == 200
    assert fetched["data"]["token_hash"] == token_hash
    assert fetched["data"]["owner"] == ""
    assert fetched["data"]["username"] == "crudBot"
    assert fetched["data"]["active"] is True
    assert fetched["data"]["unlimited"] is True
    assert "password" not in fetched["data"]
    assert "token" not in fetched["data"]
    assert delete_status == 200
    assert deleted["data"]["revoked"] == token_hash
    assert deleted["data"]["token"]["active"] is False
    assert auth_status == 401
    assert auth_error["error"]["code"] == "invalid_token"


def test_token_crud_cli_create_read_update_and_delete(
    tmp_path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    common = ["--base-url", base, "--admin-token", "admin-token"]
    try:
        assert tokens_main(
            [
                "create",
                *common,
                "--token",
                "cli-crud-token",
                "--username",
                "cliBot",
                "--unlimited",
            ]
        ) == 0
        created = json.loads(capsys.readouterr().out)

        assert tokens_main(["list", *common]) == 0
        listed = json.loads(capsys.readouterr().out)

        assert tokens_main(
            ["get", *common, "--token", "cli-crud-token"]
        ) == 0
        fetched = json.loads(capsys.readouterr().out)

        assert tokens_main(
            [
                "update",
                *common,
                "--token",
                "cli-crud-token",
                "--owner",
                "Alice",
                "--username",
                "renamedBot",
                "--no-unlimited",
            ]
        ) == 0
        updated = json.loads(capsys.readouterr().out)

        assert tokens_main(
            [
                "delete",
                *common,
                "--token-hash",
                created["token_hash"],
                "--yes",
            ]
        ) == 0
        deleted = json.loads(capsys.readouterr().out)
    finally:
        runtime.stop()

    assert created["username"] == "cliBot"
    assert created["unlimited"] is True
    assert listed["tokens"][0]["token_hash"] == created["token_hash"]
    assert fetched["active"] is True
    assert updated["owner"] == "Alice"
    assert updated["username"] == "renamedBot"
    assert updated["unlimited"] is False
    assert deleted["token"]["active"] is False


def test_unlimited_token_runs_paid_operations_without_balance(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        created_status, created = request_json(
            base,
            "/api/admin/tokens",
            token="admin-token",
            body={
                "token": "unlimited-token",
                "owner": "MCP",
                "username": "botMCP",
                "password": "pw",
                "unlimited": True,
            },
        )
        command_status, command = request_json(
            base,
            "/api/child/command",
            token="unlimited-token",
            body={"kind": "dashca", "message": "target:nearest"},
        )
        status_code, status = request_json(
            base,
            "/api/status",
            token="unlimited-token",
        )
    finally:
        runtime.stop()

    assert created_status == 200
    assert created["data"]["unlimited"] is True
    assert command_status == 200
    assert command["data"]["aircoins"] == {
        "spent": 0,
        "balance": 0,
        "unlimited": True,
    }
    assert status_code == 200
    assert status["data"]["unlimited"] is True
    assert bot.child_commands == [
        ("MCP", "botMCP", "dashca", "target:nearest")
    ]


def test_ownerless_unlimited_token_is_api_only_and_can_use_child_surfaces(
    tmp_path,
) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_status, created = request_json(
            base,
            "/api/admin/tokens",
            token="admin-token",
            body={
                "token": "service-token",
                "username": "serviceBot",
                "password": "pw",
                "unlimited": True,
            },
        )
        status_code, status = request_json(
            base, "/api/status", token="service-token"
        )
        start_code, _start = request_json(
            base, "/api/child/start", token="service-token", body={}
        )
        snapshot_code, snapshot = request_json(
            base,
            "/api/child/snapshot",
            token="service-token",
            body={
                "entity_limit": 12,
                "chunk_limit": 34,
                "inventory_limit": 56,
            },
        )
        structure_code, _structure = request_json(
            base,
            "/api/child/structure/load",
            token="service-token",
            body={"name": "minecraft:test_house", "fresh": True, "speed": 0.2},
        )
        chat_code, chat = request_json(
            base,
            "/api/root/chat",
            token="service-token",
            body={"message": "forbidden"},
        )
        tell_code, tell = request_json(
            base,
            "/api/root/tell",
            token="service-token",
            body={"target": "Steve", "message": "forbidden"},
        )
        ledger_code, ledger = request_json(
            base,
            "/api/admin/ledger",
            token="admin-token",
        )
    finally:
        runtime.stop()

    assert create_status == 200
    assert created["data"]["owner"] == ""
    assert created["data"]["unlimited"] is True
    assert status_code == 200
    assert status["data"]["ownerless"] is True
    assert start_code == 200
    assert bot.started == [("", "serviceBot", "pw")]
    assert snapshot_code == 200
    assert snapshot["data"]["aircoins"]["spent"] == 0
    assert bot.snapshot_requests == [("", "serviceBot", 12, 34, 56)]
    assert structure_code == 200
    assert bot.structure_requests == [
        (
            "",
            "serviceBot",
            hashlib.sha256(b"service-token").hexdigest(),
            "load",
            {"name": "minecraft:test_house", "fresh": True, "speed": 0.2},
        )
    ]
    assert chat_code == tell_code == 403
    assert chat["error"]["code"] == "ownerless_token_scope"
    assert tell["error"]["code"] == "ownerless_token_scope"
    assert bot.root_chat == []
    assert bot.root_tell == []
    assert ledger_code == 200
    service_entries = [
        entry
        for entry in ledger["data"]["ledger"]
        if entry["token_hash"] == hashlib.sha256(b"service-token").hexdigest()
    ]
    assert service_entries
    assert {entry["actor"] for entry in service_entries} == {"serviceBot"}


def test_ownerless_finite_token_still_requires_aircoins(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_status, _created = request_json(
            base,
            "/api/admin/tokens",
            token="admin-token",
            body={"token": "finite-service", "username": "finiteBot"},
        )
        command_status, command = request_json(
            base,
            "/api/child/command",
            token="finite-service",
            body={"kind": "slot", "message": "1"},
        )
        grant_status, _grant = request_json(
            base,
            "/api/admin/grant",
            token="admin-token",
            body={"token": "finite-service", "amount": 10},
        )
        funded_status, funded = request_json(
            base,
            "/api/child/command",
            token="finite-service",
            body={"kind": "slot", "message": "1"},
        )
    finally:
        runtime.stop()

    assert create_status == 200
    assert command_status == 402
    assert command["error"]["code"] == "insufficient_aircoins"
    assert grant_status == 200
    assert funded_status == 200
    assert funded["data"]["aircoins"]["spent"] > 0
    assert bot.child_commands == [("", "finiteBot", "slot", "1")]


def test_mcp_client_provisions_unlimited_token_and_registers_tools(
    tmp_path,
) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        admin = BotCHttpClient(base, "admin-token")
        created = admin.create_unlimited_token(
            owner="MCP",
            username="botMCP",
            password="pw",
            token="mcp-token",
        )
        user = BotCHttpClient(base, created["token"])
        status = user.get("/api/status")
        tools = asyncio.run(build_mcp_server(user).list_tools())
    finally:
        runtime.stop()

    assert created["unlimited"] is True
    assert status["unlimited"] is True
    assert {tool.name for tool in tools} == {
        "bot_status",
        "start_child",
        "stop_child",
        "child_command",
        "child_movement",
        "child_combat",
        "child_inventory",
        "child_container",
        "child_automation",
        "child_replies",
        "child_entities",
        "child_snapshot",
        "child_map_chunk",
        "root_chat",
        "root_tell",
        "list_structures",
        "upload_structure",
        "delete_structure",
        "load_structure",
        "structure_status",
        "stop_structure",
        "create_temp_token",
    }


def test_mcp_create_token_command_prints_generated_token(
    tmp_path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        exit_code = mcp_main(
            [
                "create-token",
                "--base-url",
                base,
                "--admin-token",
                "admin-token",
                "--owner",
                "MCP",
                "--username",
                "botMCP",
                "--password",
                "pw",
            ]
        )
    finally:
        runtime.stop()

    output = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert output["token"]
    assert output["unlimited"] is True


def test_mcp_create_token_command_allows_omitted_owner(
    tmp_path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        exit_code = mcp_main(
            [
                "create-token",
                "--base-url",
                base,
                "--admin-token",
                "admin-token",
                "--username",
                "serviceBot",
            ]
        )
    finally:
        runtime.stop()

    output = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert output["owner"] == ""
    assert output["unlimited"] is True


@pytest.mark.parametrize(
    ("transport", "expected"),
    [
        ("stdio", {"transport": "stdio"}),
        (
            "streamable-http",
            {
                "transport": "streamable-http",
                "host": "127.0.0.1",
                "port": 8766,
                "stateless_http": True,
                "json_response": True,
            },
        ),
    ],
)
def test_mcp_command_supports_both_transports(
    monkeypatch,
    transport: str,
    expected: dict,
) -> None:
    captured: list[dict] = []

    class FakeMCPServer:
        def run(self, **kwargs) -> None:
            captured.append(kwargs)

    monkeypatch.setattr(
        "scripts.botc_mcp.build_mcp_server",
        lambda _client, **_kwargs: FakeMCPServer(),
    )

    arguments = ["serve", "--token", "token", "--transport", transport]
    if transport == "streamable-http":
        arguments.extend(["--authorization-mode", "fixed"])
    assert mcp_main(arguments) == 0
    assert captured == [expected]


def test_mcp_serve_reads_transport_security_from_botc_config(
    monkeypatch,
    tmp_path,
) -> None:
    config_path = tmp_path / "botc.json5"
    config_path.write_text(
        """
        {
          mcp: {
            base_url: "http://127.0.0.1:38473",
            token: "configured-user-token",
            timeout: 12,
            transport: "streamable-http",
            authorization_mode: "fixed",
            host: "127.0.0.1",
            port: 9000,
            allowed_hosts: ["mcp.example.com", "mcp.example.com:*"],
            allowed_origins: ["https://mcp.example.com"],
          },
        }
        """,
        encoding="utf-8",
    )
    captured: list[dict] = []
    clients: list[BotCHttpClient] = []

    class FakeMCPServer:
        def run(self, **kwargs) -> None:
            captured.append(kwargs)

    def fake_build(client: BotCHttpClient, **_kwargs) -> FakeMCPServer:
        clients.append(client)
        return FakeMCPServer()

    monkeypatch.setattr("scripts.botc_mcp.build_mcp_server", fake_build)

    assert mcp_main(["serve", "--config", str(config_path)]) == 0

    security = captured[0].pop("transport_security")
    assert captured == [
        {
            "transport": "streamable-http",
            "host": "127.0.0.1",
            "port": 9000,
            "stateless_http": True,
            "json_response": True,
        }
    ]
    assert security.allowed_hosts == [
        "mcp.example.com",
        "mcp.example.com:*",
    ]
    assert security.allowed_origins == ["https://mcp.example.com"]
    assert clients[0].base_url == "http://127.0.0.1:38473"
    assert clients[0].token == "configured-user-token"
    assert clients[0].timeout == 12


def test_structure_upload_list_and_delete_are_owner_scoped(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        status, payload = request_json(
            base,
            "/api/structures/upload",
            token="user-token",
            body=structure_upload(),
        )
        list_status, listing = request_json(base, "/api/structures", token="user-token")
        delete_status, deleted = request_json(
            base,
            "/api/structures/minecraft%3Atest_house",
            token="user-token",
            method="DELETE",
        )
        empty_status, empty = request_json(base, "/api/structures", token="user-token")
    finally:
        runtime.stop()

    assert status == 200, payload
    assert payload["data"]["name"] == "minecraft:test_house"
    assert payload["data"]["block_count"] == 2
    assert list_status == 200
    assert [entry["name"] for entry in listing["data"]["structures"]] == ["minecraft:test_house"]
    assert delete_status == 200, deleted
    assert deleted["data"]["deleted"] == "minecraft:test_house"
    assert empty_status == 200
    assert empty["data"]["structures"] == []


def test_structure_upload_rejects_bad_hash_and_admin_token(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        bad = structure_upload()
        bad["sha256"] = "0" * 64
        status, payload = request_json(base, "/api/structures/upload", token="user-token", body=bad)
        admin_status, admin_payload = request_json(
            base,
            "/api/structures/upload",
            token="admin-token",
            body=structure_upload(),
        )
    finally:
        runtime.stop()

    assert status == 400
    assert payload["error"]["code"] == "invalid_structure"
    assert admin_status == 403
    assert admin_payload["error"]["code"] == "user_token_required"


def test_paid_child_command_decrements_balance_and_enqueues_bound_child(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        status, payload = request_json(base, "/api/child/command", token="user-token", body={"kind": "dashca", "message": "target:nearest"})
        status_after, payload_after = request_json(base, "/api/status", token="user-token")
    finally:
        runtime.stop()

    assert status == 200, payload
    assert payload["data"]["aircoins"]["spent"] == 5
    assert status_after == 200
    assert payload_after["data"]["balance"] == 5
    assert bot.child_commands == [("Alice", "botAlice", "dashca", "target:nearest")]


def test_entities_endpoint_decrements_balance_and_returns_snapshot(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        status, payload = request_json(
            base,
            "/api/child/entities",
            token="user-token",
            body={"include_dead": True, "max_distance": 32, "limit": 25},
        )
        status_after, payload_after = request_json(base, "/api/status", token="user-token")
    finally:
        runtime.stop()

    assert status == 200, payload
    assert payload["data"]["aircoins"]["spent"] == 2
    assert payload["data"]["result"]["entities"] == [{"entity_id": 1, "name": "Steve"}]
    assert status_after == 200
    assert payload_after["data"]["balance"] == 8
    assert bot.entity_requests == [("Alice", "botAlice", True, 32.0, 25)]


def test_map_chunk_endpoint_is_expensive_and_supports_chunk_payload(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base, amount=25)
        status, payload = request_json(
            base,
            "/api/child/map_chunk",
            token="user-token",
            body={"chunk_x": 2, "chunk_z": -3, "include_blocks": True, "max_blocks": 128},
        )
        status_after, payload_after = request_json(base, "/api/status", token="user-token")
    finally:
        runtime.stop()

    assert status == 200, payload
    assert payload["data"]["aircoins"]["spent"] == 20
    assert payload["data"]["result"]["chunk"] == {"x": 2, "z": -3}
    assert status_after == 200
    assert payload_after["data"]["balance"] == 5
    assert bot.map_chunk_requests == [("Alice", "botAlice", 2, -3, True, False, 128)]


def test_map_chunk_rejects_when_balance_below_expensive_price(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        status, payload = request_json(
            base,
            "/api/child/map_chunk",
            token="user-token",
            body={"chunk_x": 0, "chunk_z": 0},
        )
    finally:
        runtime.stop()

    assert status == 402
    assert payload["error"]["code"] == "insufficient_aircoins"
    assert bot.map_chunk_requests == []


def test_insufficient_aircoins_rejects_command(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        request_json(
            base,
            "/api/admin/tokens",
            token="admin-token",
            body={"token": "user-token", "owner": "Alice", "username": "botAlice", "password": "pw"},
        )
        status, payload = request_json(base, "/api/child/command", token="user-token", body={"kind": "dashca", "message": "target:nearest"})
    finally:
        runtime.stop()

    assert status == 402
    assert payload["error"]["code"] == "insufficient_aircoins"
    assert bot.child_commands == []


def test_temporary_token_shares_balance_structures_and_ledger(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        create_status, created = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 60},
        )
        temporary = created["data"]["token"]
        temp_hash = created["data"]["token_hash"]
        source_hash = hashlib.sha256(b"user-token").hexdigest()

        status_code, status = request_json(base, "/api/status", token=temporary)
        command_code, command = request_json(
            base,
            "/api/child/command",
            token=temporary,
            body={"kind": "slot", "message": "2"},
        )
        source_code, source = request_json(base, "/api/status", token="user-token")
        upload_code, _uploaded = request_json(
            base,
            "/api/structures/upload",
            token=temporary,
            body=structure_upload(),
        )
        list_code, listing = request_json(
            base,
            "/api/structures",
            token="user-token",
        )
        ledger_code, ledger = request_json(
            base,
            "/api/admin/ledger?limit=20",
            token="admin-token",
        )
    finally:
        runtime.stop()

    assert create_status == 200
    assert created["data"]["parent_token_hash"] == source_hash
    assert status_code == 200
    assert status["data"]["temporary"] is True
    assert status["data"]["account_token_hash"] == source_hash
    assert status["data"]["balance"] == 10
    assert command_code == 200
    assert command["data"]["aircoins"]["balance"] == 9
    assert source_code == 200
    assert source["data"]["balance"] == 9
    assert upload_code == list_code == ledger_code == 200
    assert [item["name"] for item in listing["data"]["structures"]] == [
        "minecraft:test_house"
    ]
    spend = next(
        item
        for item in ledger["data"]["ledger"]
        if item["operation"] == "child_command"
    )
    assert spend["token_hash"] == source_hash
    assert spend["meta"]["credential_token_hash"] == temp_hash


def test_temporary_token_ttl_expiry_and_delegation_rules(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        low_status, low = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 59},
        )
        high_status, high = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 86401},
        )
        create_status, created = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={},
        )
        temporary = created["data"]["token"]
        nested_status, nested = request_json(
            base,
            "/api/tokens/temp",
            token=temporary,
            body={},
        )
        with sqlite3.connect(tmp_path / "http.sqlite3") as conn:
            conn.execute(
                "UPDATE tokens SET expires_at = ? WHERE token_hash = ?",
                (time.time() - 1, created["data"]["token_hash"]),
            )
        expired_status, expired = request_json(
            base,
            "/api/status",
            token=temporary,
        )
        admin_status, token_record = request_json(
            base,
            f"/api/admin/tokens/{created['data']['token_hash']}",
            token="admin-token",
        )
    finally:
        runtime.stop()

    assert low_status == high_status == 400
    assert low["error"]["code"] == high["error"]["code"] == "bad_ttl"
    assert create_status == 200
    assert 590 <= created["data"]["expires_at"] - time.time() <= 600
    assert nested_status == 403
    assert nested["error"]["code"] == "temporary_token_delegation"
    assert expired_status == 401
    assert expired["error"]["code"] == "token_expired"
    assert admin_status == 200
    assert token_record["data"]["temporary"] is True
    assert token_record["data"]["expired"] is True


def test_temporary_and_parent_revocation_are_independent(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        _, first = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 60},
        )
        _, second = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 60},
        )
        alias_revoke, _ = request_json(
            base,
            f"/api/admin/tokens/{first['data']['token_hash']}",
            token="admin-token",
            method="DELETE",
        )
        alias_status, _ = request_json(
            base,
            "/api/status",
            token=first["data"]["token"],
        )
        source_status, _ = request_json(base, "/api/status", token="user-token")
        source_hash = hashlib.sha256(b"user-token").hexdigest()
        parent_revoke, _ = request_json(
            base,
            f"/api/admin/tokens/{source_hash}",
            token="admin-token",
            method="DELETE",
        )
        second_status, second_error = request_json(
            base,
            "/api/status",
            token=second["data"]["token"],
        )
    finally:
        runtime.stop()

    assert alias_revoke == 200
    assert alias_status == 401
    assert source_status == 200
    assert parent_revoke == 200
    assert second_status == 401
    assert second_error["error"]["code"] == "invalid_token"


@pytest.mark.parametrize(
    ("path", "body", "expected_kind", "expected_message"),
    [
        (
            "/api/child/movement",
            {"action": "goto", "params": {"x": 1, "y": 64, "z": -2}},
            "goto",
            "1.0 64.0 -2.0 0.45",
        ),
        (
            "/api/child/combat",
            {"action": "attack_entity", "params": {"entity_id": 42}},
            "attack_entity",
            "42",
        ),
        (
            "/api/child/inventory",
            {"action": "slot", "params": {"slot": 3}},
            "slot",
            "3",
        ),
        (
            "/api/child/container",
            {"action": "quick_move", "params": {"slot": 5}},
            "quick_move",
            "5",
        ),
        (
            "/api/child/automation",
            {"action": "run", "params": {"name": "eat", "repeat": 2}},
            "auto",
            "run eat 2",
        ),
    ],
)
def test_domain_routes_validate_and_queue_commands(
    tmp_path,
    path: str,
    body: dict,
    expected_kind: str,
    expected_message: str,
) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base, amount=25)
        status, payload = request_json(
            base,
            path,
            token="user-token",
            body=body,
        )
    finally:
        runtime.stop()

    assert status == 200, payload
    assert bot.child_commands == [
        ("Alice", "botAlice", expected_kind, expected_message)
    ]


def test_domain_routes_reject_unknown_and_out_of_range_params(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        unknown_status, unknown = request_json(
            base,
            "/api/child/movement",
            token="user-token",
            body={"action": "goto", "params": {"x": 1, "y": 2, "z": 3, "raw": "!op"}},
        )
        range_status, out_of_range = request_json(
            base,
            "/api/child/inventory",
            token="user-token",
            body={"action": "slot", "params": {"slot": 9}},
        )
    finally:
        runtime.stop()

    assert unknown_status == range_status == 400
    assert unknown["error"]["code"] == "invalid_action"
    assert out_of_range["error"]["code"] == "invalid_action"
    assert bot.child_commands == []


def test_botc_token_verifier_accepts_user_admin_and_rejects_expired(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        _, created = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 60},
        )
        verifier = BotCTokenVerifier(BotCHttpClient(base, "template"))
        user = asyncio.run(verifier.verify_token("user-token"))
        admin = asyncio.run(verifier.verify_token("admin-token"))
        invalid = asyncio.run(verifier.verify_token("invalid"))
        with sqlite3.connect(tmp_path / "http.sqlite3") as conn:
            conn.execute(
                "UPDATE tokens SET expires_at = ? WHERE token_hash = ?",
                (time.time() - 1, created["data"]["token_hash"]),
            )
        expired = asyncio.run(verifier.verify_token(created["data"]["token"]))
    finally:
        runtime.stop()

    assert user is not None and user.scopes == ["botc:user"]
    assert user.subject == hashlib.sha256(b"user-token").hexdigest()
    assert admin is not None and admin.scopes == ["botc:admin"]
    assert invalid is expired is None


def test_streamable_http_protocol_requires_valid_current_bearer(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        _, created = request_json(
            base,
            "/api/tokens/temp",
            token="user-token",
            body={"ttl_seconds": 60},
        )
        client_template = BotCHttpClient(base, "template")
        server = build_mcp_server(
            client_template,
            token_verifier=BotCTokenVerifier(client_template),
            auth=AuthSettings(
                issuer_url="https://issuer.example/",
                resource_server_url="http://testserver/mcp",
            ),
        )
        app = server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            host="testserver",
        )
        initialize = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1"},
            },
        }
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        with TestClient(app) as mcp:
            missing = mcp.post("/mcp", headers=headers, json=initialize)
            invalid = mcp.post(
                "/mcp",
                headers={**headers, "Authorization": "Bearer invalid"},
                json=initialize,
            )
            valid = mcp.post(
                "/mcp",
                headers={**headers, "Authorization": "Bearer user-token"},
                json=initialize,
            )
            with sqlite3.connect(tmp_path / "http.sqlite3") as conn:
                conn.execute(
                    "UPDATE tokens SET expires_at = ? WHERE token_hash = ?",
                    (time.time() - 1, created["data"]["token_hash"]),
                )
            expired = mcp.post(
                "/mcp",
                headers={
                    **headers,
                    "Authorization": f"Bearer {created['data']['token']}",
                },
                json=initialize,
            )
    finally:
        runtime.stop()

    assert missing.status_code == invalid.status_code == expired.status_code == 401
    assert valid.status_code == 200
    assert valid.json()["result"]["serverInfo"]["name"] == "BotC"


def test_mcp_request_tokens_are_context_local(monkeypatch) -> None:
    seen: list[tuple[str, str]] = []
    current: contextvars.ContextVar[AccessToken | None] = contextvars.ContextVar(
        "test_mcp_access_token",
        default=None,
    )
    client = BotCHttpClient("http://127.0.0.1:1", "fixed")

    def fake_post(self, path: str, body: dict) -> dict:
        seen.append((self.token, path))
        return {"token": self.token}

    monkeypatch.setattr(BotCHttpClient, "post", fake_post)
    monkeypatch.setattr(
        "scripts.botc_mcp.get_access_token",
        current.get,
    )
    server = build_mcp_server(client)

    async def call(raw_token: str) -> None:
        context_token = current.set(
            AccessToken(
                token=raw_token,
                client_id="test",
                scopes=["botc:user"],
            )
        )
        try:
            await asyncio.sleep(0)
            await server.call_tool(
                "child_movement",
                {"action": "stop", "params": {}},
            )
        finally:
            current.reset(context_token)

    async def run_both() -> None:
        await asyncio.gather(call("token-a"), call("token-b"))

    asyncio.run(run_both())

    assert sorted(seen) == [
        ("token-a", "/api/child/movement"),
        ("token-b", "/api/child/movement"),
    ]
    assert client.token == "fixed"


def test_admin_mcp_tools_are_opt_in_and_recheck_scope(monkeypatch) -> None:
    regular = build_mcp_server(BotCHttpClient("http://127.0.0.1:1", "user"))
    exposed = build_mcp_server(
        BotCHttpClient("http://127.0.0.1:1", "user"),
        expose_admin_tools=True,
    )
    regular_names = {tool.name for tool in asyncio.run(regular.list_tools())}
    exposed_names = {tool.name for tool in asyncio.run(exposed.list_tools())}
    monkeypatch.setattr(
        "scripts.botc_mcp.get_access_token",
        lambda: AccessToken(
            token="user",
            client_id="test",
            scopes=["botc:user"],
        ),
    )
    with pytest.raises(Exception, match="admin bearer token is required"):
        asyncio.run(exposed.call_tool("admin_ledger", {"limit": 1}))

    assert "admin_ledger" not in regular_names
    assert {
        "admin_token_create",
        "admin_token_list",
        "admin_token_get",
        "admin_token_update",
        "admin_token_revoke",
        "admin_grant",
        "admin_ledger",
    } <= exposed_names


def test_mcp_structure_temp_domain_and_admin_tools_map_to_http(monkeypatch) -> None:
    calls: list[tuple[str, str, str, dict | None]] = []

    def fake_get(self, path: str) -> dict:
        calls.append((self.token, "GET", path, None))
        return {"admin": True} if path == "/api/status" else {}

    def fake_post(self, path: str, body: dict) -> dict:
        calls.append((self.token, "POST", path, body))
        return {}

    def fake_delete(self, path: str) -> dict:
        calls.append((self.token, "DELETE", path, None))
        return {}

    monkeypatch.setattr(BotCHttpClient, "get", fake_get)
    monkeypatch.setattr(BotCHttpClient, "post", fake_post)
    monkeypatch.setattr(BotCHttpClient, "delete", fake_delete)
    monkeypatch.setattr("scripts.botc_mcp.get_access_token", lambda: None)
    server = build_mcp_server(
        BotCHttpClient("http://127.0.0.1:1", "fixed-admin"),
        expose_admin_tools=True,
    )

    async def call_tools() -> None:
        await server.call_tool(
            "child_container",
            {"action": "close", "params": {}},
        )
        await server.call_tool(
            "upload_structure",
            {"name": "minecraft:test", "data": "H4sI"},
        )
        await server.call_tool(
            "delete_structure",
            {"name": "minecraft:test"},
        )
        await server.call_tool(
            "create_temp_token",
            {"ttl_seconds": 600},
        )
        await server.call_tool(
            "admin_grant",
            {"token": "user", "amount": 5, "note": "test"},
        )

    asyncio.run(call_tools())

    assert ("fixed-admin", "POST", "/api/child/container", {"action": "close", "params": {}}) in calls
    assert any(call[2] == "/api/structures/upload" for call in calls)
    assert ("fixed-admin", "DELETE", "/api/structures/minecraft%3Atest", None) in calls
    assert ("fixed-admin", "POST", "/api/tokens/temp", {"ttl_seconds": 600}) in calls
    assert ("fixed-admin", "GET", "/api/status", None) in calls
    assert (
        "fixed-admin",
        "POST",
        "/api/admin/grant",
        {"token": "user", "amount": 5, "note": "test"},
    ) in calls


@pytest.mark.parametrize(
    ("value", "seconds"),
    [("60", 60), ("10m", 600), ("1h", 3600), ("1d", 86400)],
)
def test_temp_token_cli_ttl_parser(value: str, seconds: int) -> None:
    assert parse_ttl(value) == seconds


def test_temp_token_cli_uses_env_and_prints_only_json(
    tmp_path,
    monkeypatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        monkeypatch.setenv("BOTC_TOKEN", "user-token")
        assert tmp_token_main(["--base-url", base, "--ttl", "10m"]) == 0
    finally:
        runtime.stop()

    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["token"]
    assert payload["temporary"] is True
    assert output.err == ""


def test_temp_token_cli_uses_hidden_prompt(
    tmp_path,
    monkeypatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        monkeypatch.delenv("BOTC_TOKEN", raising=False)
        monkeypatch.setattr(
            "scripts.botc_tmp_token.getpass.getpass",
            lambda _prompt: "user-token",
        )
        assert tmp_token_main(["--base-url", base]) == 0
    finally:
        runtime.stop()

    assert json.loads(capsys.readouterr().out)["temporary"] is True


def test_root_api_only_exposes_chat_and_tell(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        create_user(base)
        status, _payload = request_json(base, "/api/root/chat", token="user-token", body={"message": "hello"})
        rejected_status, rejected = request_json(base, "/api/root/command", token="user-token", body={"message": "op Alice"})
    finally:
        runtime.stop()

    assert status == 200
    assert bot.root_chat == [("Alice", "hello")]
    assert rejected_status == 404
    assert rejected["error"]["code"] == "not_found"


def test_admin_token_can_use_root_chat_but_not_child_controls(tmp_path) -> None:
    bot, runtime, base = start_fake_server(tmp_path)
    try:
        status, payload = request_json(base, "/api/root/chat", token="admin-token", body={"message": "admin hello"})
        child_status, child_payload = request_json(base, "/api/child/start", token="admin-token", body={})
    finally:
        runtime.stop()

    assert status == 200, payload
    assert payload["data"]["aircoins"]["spent"] == 0
    assert bot.root_chat == [("admin", "admin hello")]
    assert child_status == 403
    assert child_payload["error"]["code"] == "user_token_required"


def test_html_route_returns_document(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        with urlopen(Request(base + "/"), timeout=5) as response:
            body = response.read().decode("utf-8")
            content_type = response.headers["Content-Type"]
    finally:
        runtime.stop()

    assert response.status == 200
    assert "text/html" in content_type
    assert "BotC HTTP" in body


def test_html_uses_non_conflicting_frontend_helpers(tmp_path) -> None:
    _bot, runtime, base = start_fake_server(tmp_path)
    try:
        with urlopen(Request(base + "/"), timeout=5) as response:
            body = response.read().decode("utf-8")
    finally:
        runtime.stop()

    assert "value(" not in body
    assert "function readField" in body
    assert "window.apiPost = apiPost" in body
    assert "apiPost('/api/root/chat'" in body
    assert "Mode: unknown" in body
    assert "This endpoint needs a user token" in body
