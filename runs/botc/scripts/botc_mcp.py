#!/usr/bin/env python3
"""Provision an unlimited BotC token and expose BotC through MCP."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl

from botc.config import BotCConfigError, load_config_defaults


class BotCHttpError(RuntimeError):
    """A structured BotC HTTP API failure."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str = "",
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class BotCHttpClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("BotC base URL must be an absolute http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("BotC base URL must not contain credentials")
        if not token:
            raise ValueError("BotC bearer token is required")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def with_token(self, token: str) -> BotCHttpClient:
        return BotCHttpClient(self.base_url, token, timeout=self.timeout)

    def get(self, path: str) -> dict[str, Any]:
        return self._request("GET", path)

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", path, body)

    def delete(self, path: str) -> dict[str, Any]:
        return self._request("DELETE", path)

    def create_unlimited_token(
        self,
        *,
        owner: str,
        username: str,
        password: str,
        token: str | None = None,
    ) -> dict[str, Any]:
        return self.post(
            "/api/admin/tokens",
            {
                "token": token,
                "owner": owner,
                "username": username,
                "password": password,
                "unlimited": True,
            },
        )

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not path.startswith("/api/"):
            raise ValueError("BotC API path must start with /api/")
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = self._decode_response(response.read())
        except HTTPError as exc:
            payload = self._decode_response(exc.read())
            error = payload.get("error")
            if isinstance(error, dict):
                code = str(error.get("code", "http_error"))
                message = str(error.get("message", exc.reason))
            else:
                code = "http_error"
                message = str(exc.reason)
            raise BotCHttpError(
                f"BotC API {method} {path} failed ({exc.code} {code}): {message}",
                status=exc.code,
                code=code,
            ) from exc
        except URLError as exc:
            raise BotCHttpError(
                f"cannot reach BotC API at {self.base_url}: {exc.reason}"
            ) from exc
        if payload.get("ok") is not True:
            raise BotCHttpError(f"BotC API returned an unsuccessful response: {payload}")
        result = payload.get("data", {})
        if not isinstance(result, dict):
            raise BotCHttpError("BotC API data must be an object")
        return result

    @staticmethod
    def _decode_response(raw: bytes) -> dict[str, Any]:
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BotCHttpError("BotC API returned invalid JSON") from exc
        if not isinstance(value, dict):
            raise BotCHttpError("BotC API response must be an object")
        return value


class BotCTokenVerifier(TokenVerifier):
    """Validate each MCP bearer against BotC without caching revocation state."""

    def __init__(self, client_template: BotCHttpClient) -> None:
        self.client_template = client_template

    async def verify_token(self, token: str) -> AccessToken | None:
        client = self.client_template.with_token(token)
        try:
            status = await asyncio.to_thread(client.get, "/api/status")
        except BotCHttpError as exc:
            if exc.status == 401:
                return None
            raise
        admin = bool(status.get("admin"))
        subject = str(status.get("token_hash", ""))
        if not subject:
            subject = hashlib.sha256(token.encode("utf-8")).hexdigest()
        expires_at = status.get("expires_at")
        return AccessToken(
            token=token,
            client_id="botc-admin" if admin else "botc-user",
            scopes=["botc:admin"] if admin else ["botc:user"],
            expires_at=None if expires_at is None else int(float(expires_at)),
            subject=subject,
        )


def build_mcp_server(
    client: BotCHttpClient,
    *,
    token_verifier: TokenVerifier | None = None,
    auth: AuthSettings | None = None,
    expose_admin_tools: bool = False,
) -> MCPServer:
    server = MCPServer(
        "BotC",
        instructions=(
            "Control the token-bound child Minecraft bot and, for owner-bound "
            "tokens, the BotC root. "
            "Movement/combat calls affect the live game."
        ),
        token_verifier=token_verifier,
        auth=auth,
    )

    def _request_client() -> BotCHttpClient:
        access_token = get_access_token()
        if access_token is None:
            return client
        return client.with_token(access_token.token)

    @server.tool()
    def bot_status() -> dict[str, Any]:
        """Return root and token-bound child status."""
        return _request_client().get("/api/status")

    @server.tool()
    def start_child() -> dict[str, Any]:
        """Start the child Minecraft bot bound to this token."""
        return _request_client().post("/api/child/start", {})

    @server.tool()
    def stop_child() -> dict[str, Any]:
        """Stop the child Minecraft bot bound to this token."""
        return _request_client().post("/api/child/stop", {})

    @server.tool()
    def child_command(kind: str, message: str = "") -> dict[str, Any]:
        """Queue a supported command for the token-bound child bot."""
        return _request_client().post(
            "/api/child/command",
            {"kind": kind, "message": message},
        )

    @server.tool()
    def child_movement(
        action: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Queue a validated movement action for the token-bound child."""
        return _request_client().post(
            "/api/child/movement",
            {"action": action, "params": params or {}},
        )

    @server.tool()
    def child_combat(
        action: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Queue a validated combat action for the token-bound child."""
        return _request_client().post(
            "/api/child/combat",
            {"action": action, "params": params or {}},
        )

    @server.tool()
    def child_inventory(
        action: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run a validated inventory action for the token-bound child."""
        return _request_client().post(
            "/api/child/inventory",
            {"action": action, "params": params or {}},
        )

    @server.tool()
    def child_container(
        action: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run a validated open-container action for the token-bound child."""
        return _request_client().post(
            "/api/child/container",
            {"action": action, "params": params or {}},
        )

    @server.tool()
    def child_automation(
        action: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Save, run, inspect, or stop a child automation program."""
        return _request_client().post(
            "/api/child/automation",
            {"action": action, "params": params or {}},
        )

    @server.tool()
    def child_replies(limit: int = 50) -> dict[str, Any]:
        """Drain recent replies produced by the token-bound child bot."""
        bounded = max(1, min(limit, 200))
        return _request_client().get(f"/api/child/replies?limit={bounded}")

    @server.tool()
    def child_entities(
        include_dead: bool = False,
        max_distance: float | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Return the child bot's current entity snapshot."""
        return _request_client().post(
            "/api/child/entities",
            {
                "include_dead": include_dead,
                "max_distance": max_distance,
                "limit": limit,
            },
        )

    @server.tool()
    def child_snapshot(
        entity_limit: int = 100,
        chunk_limit: int = 256,
        inventory_limit: int = 256,
    ) -> dict[str, Any]:
        """Return structured child protocol state without raw packet history."""
        return _request_client().post(
            "/api/child/snapshot",
            {
                "entity_limit": entity_limit,
                "chunk_limit": chunk_limit,
                "inventory_limit": inventory_limit,
            },
        )

    @server.tool()
    def child_map_chunk(
        chunk_x: int,
        chunk_z: int,
        include_blocks: bool = False,
        include_air: bool = False,
        max_blocks: int = 4096,
    ) -> dict[str, Any]:
        """Return one loaded chunk from the child bot's world cache."""
        return _request_client().post(
            "/api/child/map_chunk",
            {
                "chunk_x": chunk_x,
                "chunk_z": chunk_z,
                "include_blocks": include_blocks,
                "include_air": include_air,
                "max_blocks": max_blocks,
            },
        )

    @server.tool()
    def root_chat(message: str) -> dict[str, Any]:
        """Queue a normal BotC root chat/AI request."""
        return _request_client().post("/api/root/chat", {"message": message})

    @server.tool()
    def root_tell(target: str, message: str) -> dict[str, Any]:
        """Queue a private BotC root tell/AI request."""
        return _request_client().post(
            "/api/root/tell",
            {"target": target, "message": message},
        )

    @server.tool()
    def list_structures() -> dict[str, Any]:
        """List structures owned by this token."""
        return _request_client().get("/api/structures")

    @server.tool()
    def upload_structure(
        name: str,
        data: str,
        sha256: str | None = None,
    ) -> dict[str, Any]:
        """Upload a gzip+base64 structure to this token's shared account."""
        return _request_client().post(
            "/api/structures/upload",
            {
                "name": name,
                "encoding": "gzip+base64",
                "data": data,
                "sha256": sha256,
            },
        )

    @server.tool()
    def delete_structure(name: str) -> dict[str, Any]:
        """Delete one structure from this token's shared account."""
        encoded_name = quote(name, safe="")
        return _request_client().delete(f"/api/structures/{encoded_name}")

    @server.tool()
    def load_structure(
        name: str,
        fresh: bool = False,
        helpers: list[str] | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        """Queue one of this token's structures for the child bot to build."""
        return _request_client().post(
            "/api/child/structure/load",
            {
                "name": name,
                "fresh": fresh,
                "helpers": helpers,
                "speed": speed,
            },
        )

    @server.tool()
    def structure_status() -> dict[str, Any]:
        """Queue a request for the child bot's structure-build status."""
        return _request_client().post("/api/child/structure/status", {})

    @server.tool()
    def stop_structure() -> dict[str, Any]:
        """Stop the child bot's active structure build."""
        return _request_client().post("/api/child/structure/stop", {})

    @server.tool()
    def create_temp_token(ttl_seconds: int = 600) -> dict[str, Any]:
        """Create an expiring alias of the current permanent user token."""
        return _request_client().post(
            "/api/tokens/temp",
            {"ttl_seconds": ttl_seconds},
        )

    def _require_admin_scope() -> BotCHttpClient:
        request_client = _request_client()
        access_token = get_access_token()
        if access_token is not None:
            if "botc:admin" not in access_token.scopes:
                raise PermissionError("BotC admin bearer token is required")
            return request_client
        if not bool(request_client.get("/api/status").get("admin")):
            raise PermissionError("BotC admin bearer token is required")
        return request_client

    if expose_admin_tools:

        @server.tool()
        def admin_token_create(
            username: str,
            owner: str = "",
            password: str = "",
            unlimited: bool = False,
            token: str | None = None,
        ) -> dict[str, Any]:
            """Create a BotC user token. The raw token is returned once."""
            return _require_admin_scope().post(
                "/api/admin/tokens",
                {
                    "token": token,
                    "owner": owner,
                    "username": username,
                    "password": password,
                    "unlimited": unlimited,
                },
            )

        @server.tool()
        def admin_token_list(limit: int = 100) -> dict[str, Any]:
            """List BotC token metadata without raw credentials."""
            bounded = max(1, min(limit, 500))
            return _require_admin_scope().get(
                f"/api/admin/tokens?limit={bounded}"
            )

        @server.tool()
        def admin_token_get(token_hash: str) -> dict[str, Any]:
            """Return one BotC token record by SHA-256 hash."""
            return _require_admin_scope().get(
                f"/api/admin/tokens/{quote(token_hash, safe='')}"
            )

        @server.tool()
        def admin_token_update(
            token: str,
            username: str,
            owner: str = "",
            password: str = "",
            unlimited: bool = False,
        ) -> dict[str, Any]:
            """Update and reactivate a BotC token using its raw credential."""
            return _require_admin_scope().post(
                "/api/admin/tokens",
                {
                    "token": token,
                    "owner": owner,
                    "username": username,
                    "password": password,
                    "unlimited": unlimited,
                },
            )

        @server.tool()
        def admin_token_revoke(token_hash: str) -> dict[str, Any]:
            """Revoke one BotC token by SHA-256 hash."""
            return _require_admin_scope().delete(
                f"/api/admin/tokens/{quote(token_hash, safe='')}"
            )

        @server.tool()
        def admin_grant(
            token: str,
            amount: int,
            note: str = "",
        ) -> dict[str, Any]:
            """Grant aircoins to a user token's shared account."""
            return _require_admin_scope().post(
                "/api/admin/grant",
                {"token": token, "amount": amount, "note": note},
            )

        @server.tool()
        def admin_ledger(limit: int = 100) -> dict[str, Any]:
            """Return recent BotC account ledger entries."""
            bounded = max(1, min(limit, 500))
            return _require_admin_scope().get(
                f"/api/admin/ledger?limit={bounded}"
            )

    return server


def build_parser(
    mcp_defaults: dict[str, Any] | None = None,
) -> argparse.ArgumentParser:
    mcp_defaults = mcp_defaults or {}
    parser = argparse.ArgumentParser(
        description="Provision an unlimited BotC token and run a BotC MCP server."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser(
        "create-token",
        help="create or update an unlimited BotC user token through the admin API",
    )
    _add_base_url(create)
    create.add_argument(
        "--admin-token",
        default=os.environ.get("BOTC_ADMIN_TOKEN", ""),
    )
    create.add_argument("--owner", default=os.environ.get("BOTC_OWNER", ""))
    create.add_argument("--username", default=os.environ.get("BOTC_USERNAME", ""))
    create.add_argument("--password", default=os.environ.get("BOTC_PASSWORD", ""))
    create.add_argument(
        "--token",
        default=os.environ.get("BOTC_TOKEN") or None,
        help="desired user token; omit to generate one",
    )

    serve = subparsers.add_parser("serve", help="run MCP backed by a BotC user token")
    serve.add_argument(
        "--config",
        type=Path,
        default=None,
        help="read MCP defaults from the mcp section of a BotC JSON5 config",
    )
    _add_base_url(
        serve,
        base_url_default=os.environ.get(
            "BOTC_HTTP_URL",
            str(mcp_defaults.get("base_url", "http://127.0.0.1:38473")),
        ),
        timeout_default=float(mcp_defaults.get("timeout", 30.0)),
    )
    serve.add_argument(
        "--token",
        default=os.environ.get(
            "BOTC_TOKEN",
            str(mcp_defaults.get("token", "")),
        ),
    )
    serve.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=str(mcp_defaults.get("transport", "stdio")),
    )
    serve.add_argument(
        "--host",
        default=str(mcp_defaults.get("host", "127.0.0.1")),
    )
    serve.add_argument(
        "--port",
        type=int,
        default=int(mcp_defaults.get("port", 8766)),
    )
    serve.add_argument(
        "--allowed-host",
        dest="allowed_hosts",
        action="append",
        default=list(mcp_defaults.get("allowed_hosts", [])),
        help="allowed HTTP Host header; repeat for multiple values",
    )
    serve.add_argument(
        "--allowed-origin",
        dest="allowed_origins",
        action="append",
        default=list(mcp_defaults.get("allowed_origins", [])),
        help="allowed browser Origin header; repeat for multiple values",
    )
    serve.add_argument(
        "--authorization-mode",
        choices=["client-token", "fixed"],
        default=mcp_defaults.get("authorization_mode"),
        help=(
            "Streamable HTTP defaults to per-request client-token auth; "
            "stdio defaults to fixed"
        ),
    )
    serve.add_argument(
        "--resource-server-url",
        default=str(mcp_defaults.get("resource_server_url", "")),
    )
    serve.add_argument(
        "--issuer-url",
        default=str(mcp_defaults.get("issuer_url", "")),
        help="OAuth issuer metadata URL used by MCP clients",
    )
    serve.add_argument(
        "--expose-admin-tools",
        action=argparse.BooleanOptionalAction,
        default=bool(mcp_defaults.get("expose_admin_tools", False)),
    )
    return parser


def _add_base_url(
    parser: argparse.ArgumentParser,
    *,
    base_url_default: str | None = None,
    timeout_default: float = 30.0,
) -> None:
    parser.add_argument(
        "--base-url",
        default=(
            base_url_default
            if base_url_default is not None
            else os.environ.get("BOTC_HTTP_URL", "http://127.0.0.1:38473")
        ),
    )
    parser.add_argument("--timeout", type=float, default=timeout_default)


def main(argv: Sequence[str] | None = None) -> int:
    config_path = _mcp_config_path(argv)
    try:
        mcp_defaults = _load_mcp_defaults(config_path)
    except BotCConfigError as exc:
        build_parser().error(str(exc))
    parser = build_parser(mcp_defaults)
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    if args.command == "create-token":
        for name in ("admin_token", "username"):
            if not getattr(args, name):
                parser.error(f"--{name.replace('_', '-')} is required")
        client = BotCHttpClient(args.base_url, args.admin_token, timeout=args.timeout)
        result = client.create_unlimited_token(
            owner=args.owner,
            username=args.username,
            password=args.password,
            token=args.token,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    authorization_mode = args.authorization_mode or (
        "client-token" if args.transport == "streamable-http" else "fixed"
    )
    if args.transport == "stdio" and authorization_mode != "fixed":
        parser.error("stdio transport only supports --authorization-mode fixed")
    if authorization_mode == "fixed" and not args.token:
        parser.error("--token or BOTC_TOKEN is required in fixed mode")

    template_token = args.token or "__per_request_botc_token__"
    client = BotCHttpClient(args.base_url, template_token, timeout=args.timeout)
    token_verifier: TokenVerifier | None = None
    auth_settings: AuthSettings | None = None
    if authorization_mode == "client-token":
        if not args.issuer_url:
            parser.error("--issuer-url is required in client-token mode")
        resource_server_url = args.resource_server_url or (
            f"http://{args.host}:{args.port}/mcp"
        )
        try:
            auth_settings = AuthSettings(
                issuer_url=AnyHttpUrl(args.issuer_url),
                resource_server_url=AnyHttpUrl(resource_server_url),
            )
        except ValueError as exc:
            parser.error(f"invalid MCP auth URL: {exc}")
        token_verifier = BotCTokenVerifier(client)
    server = build_mcp_server(
        client,
        token_verifier=token_verifier,
        auth=auth_settings,
        expose_admin_tools=args.expose_admin_tools,
    )
    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        if not _is_loopback(args.host):
            parser.error("Streamable HTTP MCP host must be a loopback address")
        if not 1 <= args.port <= 65535:
            parser.error("--port must be between 1 and 65535")
        run_options: dict[str, Any] = {
            "host": args.host,
            "port": args.port,
            "stateless_http": True,
            "json_response": True,
        }
        if args.allowed_hosts or args.allowed_origins:
            run_options["transport_security"] = TransportSecuritySettings(
                allowed_hosts=args.allowed_hosts,
                allowed_origins=args.allowed_origins,
            )
        server.run(
            transport="streamable-http",
            **run_options,
        )
    return 0


def _mcp_config_path(argv: Sequence[str] | None) -> Path | None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", type=Path, default=None)
    args, _unknown = parser.parse_known_args(argv)
    return args.config


def _load_mcp_defaults(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    defaults = load_config_defaults(path)
    return {
        key.removeprefix("mcp_"): value
        for key, value in defaults.items()
        if key.startswith("mcp_")
    }


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BotCHttpError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
