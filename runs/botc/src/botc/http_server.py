"""Optional HTTP API and HTML dashboard for BotC."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import ipaddress
import json
import logging
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
import threading
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import json5

from botc.api_tools import ActionValidationError, format_child_action
from botc.structures.model import normalize_structure_name
from botc.structures.storage import MAX_COMPRESSED_BYTES, StructureRepository

LOGGER = logging.getLogger(__name__)
DEFAULT_HTTP_DB_PATH = Path(__file__).resolve().parents[2] / "tmp" / "botc_http.sqlite3"

DEFAULT_PRICES = {
    "status": 0,
    "child_start": 1,
    "child_stop": 1,
    "child_command": 1,
    "child_movement_combat": 5,
    "info_entities": 2,
    "info_snapshot": 5,
    "info_map_chunk": 20,
    "root_chat": 1,
    "root_tell": 1,
    "admin": 0,
}
EXPENSIVE_CHILD_COMMANDS = {"goto", "follow", "follow_entity", "pve", "dashca", "cpvp"}


class HttpApiError(Exception):
    def __init__(self, status: HTTPStatus, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class AuthContext:
    token_hash: str
    token: str
    owner: str
    username: str
    password: str
    balance: int
    account_token_hash: str = ""
    expires_at: float | None = None
    temporary: bool = False
    unlimited: bool = False
    admin: bool = False

    @property
    def ownerless(self) -> bool:
        return not self.admin and not self.owner

    @property
    def actor(self) -> str:
        return self.owner or self.username

    @property
    def resource_token_hash(self) -> str:
        return self.account_token_hash or self.token_hash


@dataclass(frozen=True, slots=True)
class BotCHttpSettings:
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 38473
    admin_token: str = ""
    db_path: Path = DEFAULT_HTTP_DB_PATH


class AircoinLedger:
    def __init__(self, db_path: Path | str, *, admin_token: str) -> None:
        self.db_path = Path(db_path)
        self.admin_token = admin_token
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @staticmethod
    def token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tokens (
                    token_hash TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    username TEXT NOT NULL,
                    password TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    unlimited INTEGER NOT NULL DEFAULT 0,
                    parent_token_hash TEXT,
                    expires_at REAL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS balances (
                    token_hash TEXT PRIMARY KEY,
                    balance INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY(token_hash) REFERENCES tokens(token_hash)
                );
                CREATE TABLE IF NOT EXISTS prices (
                    operation TEXT PRIMARY KEY,
                    cost INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    token_hash TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    balance_after INTEGER NOT NULL,
                    meta TEXT NOT NULL DEFAULT '{}'
                );
                """
            )
            token_columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(tokens)").fetchall()
            }
            if "unlimited" not in token_columns:
                conn.execute(
                    "ALTER TABLE tokens ADD COLUMN unlimited INTEGER NOT NULL DEFAULT 0"
                )
            if "parent_token_hash" not in token_columns:
                conn.execute("ALTER TABLE tokens ADD COLUMN parent_token_hash TEXT")
            if "expires_at" not in token_columns:
                conn.execute("ALTER TABLE tokens ADD COLUMN expires_at REAL")
            for operation, cost in DEFAULT_PRICES.items():
                conn.execute(
                    "INSERT OR IGNORE INTO prices(operation, cost) VALUES (?, ?)",
                    (operation, int(cost)),
                )

    def authenticate(self, token: str) -> AuthContext:
        if not token:
            raise HttpApiError(HTTPStatus.UNAUTHORIZED, "missing_token", "Bearer token is required")
        if token == self.admin_token:
            return AuthContext("__admin__", token, "admin", "", "", 0, admin=True)
        token_hash = self.token_hash(token)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT t.token_hash, t.active, t.parent_token_hash, t.expires_at,
                       COALESCE(p.token_hash, t.token_hash) AS account_token_hash,
                       COALESCE(p.owner, t.owner) AS owner,
                       COALESCE(p.username, t.username) AS username,
                       COALESCE(p.password, t.password) AS password,
                       COALESCE(p.unlimited, t.unlimited) AS unlimited,
                       p.token_hash AS parent_exists,
                       p.active AS parent_active,
                       COALESCE(b.balance, 0) AS balance
                FROM tokens t
                LEFT JOIN tokens p ON p.token_hash = t.parent_token_hash
                LEFT JOIN balances b
                  ON b.token_hash = COALESCE(p.token_hash, t.token_hash)
                WHERE t.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
        if row is None or not int(row["active"]):
            raise HttpApiError(HTTPStatus.UNAUTHORIZED, "invalid_token", "Invalid or inactive token")
        parent_token_hash = row["parent_token_hash"]
        if parent_token_hash is not None and (
            row["parent_exists"] is None or not int(row["parent_active"])
        ):
            raise HttpApiError(HTTPStatus.UNAUTHORIZED, "invalid_token", "Source token is inactive")
        expires_at = None if row["expires_at"] is None else float(row["expires_at"])
        if expires_at is not None and expires_at <= time.time():
            raise HttpApiError(HTTPStatus.UNAUTHORIZED, "token_expired", "Token has expired")
        return AuthContext(
            token_hash=str(row["token_hash"]),
            token=token,
            owner=str(row["owner"]),
            username=str(row["username"]),
            password=str(row["password"]),
            balance=int(row["balance"]),
            account_token_hash=str(row["account_token_hash"]),
            expires_at=expires_at,
            temporary=parent_token_hash is not None,
            unlimited=bool(row["unlimited"]),
        )

    def upsert_token(
        self,
        *,
        token: str | None,
        owner: str,
        username: str,
        password: str,
        unlimited: bool = False,
    ) -> dict[str, Any]:
        raw_token = token or token_urlsafe(24)
        token_hash = self.token_hash(raw_token)
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tokens(
                    token_hash, owner, username, password, active, unlimited,
                    parent_token_hash, expires_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 1, ?, NULL, NULL, ?, ?)
                ON CONFLICT(token_hash) DO UPDATE SET
                    owner=excluded.owner,
                    username=excluded.username,
                    password=excluded.password,
                    active=1,
                    unlimited=excluded.unlimited,
                    parent_token_hash=NULL,
                    expires_at=NULL,
                    updated_at=excluded.updated_at
                """,
                (token_hash, owner, username, password, int(unlimited), now, now),
            )
            conn.execute("INSERT OR IGNORE INTO balances(token_hash, balance) VALUES (?, 0)", (token_hash,))
            balance = conn.execute("SELECT balance FROM balances WHERE token_hash = ?", (token_hash,)).fetchone()["balance"]
        return {
            "token": raw_token,
            "token_hash": token_hash,
            "owner": owner,
            "username": username,
            "balance": int(balance),
            "active": True,
            "unlimited": unlimited,
            "temporary": False,
            "parent_token_hash": None,
            "expires_at": None,
            "expired": False,
        }

    def create_temp_token(
        self,
        auth: AuthContext,
        *,
        ttl_seconds: int = 600,
    ) -> dict[str, Any]:
        if auth.admin:
            raise HttpApiError(
                HTTPStatus.FORBIDDEN,
                "user_token_required",
                "A permanent user token is required",
            )
        if auth.temporary:
            raise HttpApiError(
                HTTPStatus.FORBIDDEN,
                "temporary_token_delegation",
                "Temporary tokens cannot create another temporary token",
            )
        if ttl_seconds < 60 or ttl_seconds > 86400:
            raise HttpApiError(
                HTTPStatus.BAD_REQUEST,
                "bad_ttl",
                "ttl_seconds must be between 60 and 86400",
            )
        raw_token = token_urlsafe(24)
        token_hash = self.token_hash(raw_token)
        now = time.time()
        expires_at = now + int(ttl_seconds)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tokens(
                    token_hash, owner, username, password, active, unlimited,
                    parent_token_hash, expires_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    token_hash,
                    auth.owner,
                    auth.username,
                    auth.password,
                    int(auth.unlimited),
                    auth.resource_token_hash,
                    expires_at,
                    now,
                    now,
                ),
            )
        return {
            "token": raw_token,
            "token_hash": token_hash,
            "parent_token_hash": auth.resource_token_hash,
            "owner": auth.owner,
            "username": auth.username,
            "balance": self.balance(auth),
            "active": True,
            "unlimited": auth.unlimited,
            "temporary": True,
            "expires_at": expires_at,
            "expired": False,
        }

    def list_tokens(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT t.token_hash, t.owner, t.username, t.active, t.unlimited,
                       t.parent_token_hash, t.expires_at,
                       t.created_at, t.updated_at,
                       COALESCE(b.balance, 0) AS balance
                FROM tokens t
                LEFT JOIN balances b
                  ON b.token_hash = COALESCE(t.parent_token_hash, t.token_hash)
                ORDER BY t.updated_at DESC
                LIMIT ?
                """,
                (max(1, min(int(limit), 500)),),
            ).fetchall()
        return [self._token_dict(row) for row in rows]

    def get_token(self, token_hash: str) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT t.token_hash, t.owner, t.username, t.active, t.unlimited,
                       t.parent_token_hash, t.expires_at,
                       t.created_at, t.updated_at,
                       COALESCE(b.balance, 0) AS balance
                FROM tokens t
                LEFT JOIN balances b
                  ON b.token_hash = COALESCE(t.parent_token_hash, t.token_hash)
                WHERE t.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
        if row is None:
            raise HttpApiError(
                HTTPStatus.NOT_FOUND,
                "unknown_token",
                "Token does not exist",
            )
        return self._token_dict(row)

    def revoke_token(self, token_hash: str) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._connect() as conn:
            token_row = conn.execute(
                """
                SELECT COALESCE(parent_token_hash, token_hash) AS account_token_hash
                FROM tokens
                WHERE token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            changed = conn.execute(
                "UPDATE tokens SET active = 0, updated_at = ? WHERE token_hash = ?",
                (now, token_hash),
            ).rowcount
            if changed:
                self._change_balance(
                    conn,
                    str(token_row["account_token_hash"]),
                    0,
                    "admin",
                    "revoke_token",
                    {"credential_token_hash": token_hash},
                )
        if not changed:
            raise HttpApiError(
                HTTPStatus.NOT_FOUND,
                "unknown_token",
                "Token does not exist",
            )
        return self.get_token(token_hash)

    def grant(self, *, token: str, amount: int, actor: str, note: str = "") -> dict[str, Any]:
        if amount <= 0:
            raise HttpApiError(HTTPStatus.BAD_REQUEST, "bad_amount", "Grant amount must be positive")
        token_hash = self.token_hash(token)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(parent_token_hash, token_hash) AS account_token_hash
                FROM tokens
                WHERE token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if row is None:
                raise HttpApiError(HTTPStatus.NOT_FOUND, "unknown_token", "Token does not exist")
            account_token_hash = str(row["account_token_hash"])
            balance = self._change_balance(
                conn,
                account_token_hash,
                amount,
                actor,
                "grant",
                {"note": note, "credential_token_hash": token_hash},
            )
        return {
            "token_hash": token_hash,
            "account_token_hash": account_token_hash,
            "balance": balance,
            "amount": amount,
        }

    def spend(self, auth: AuthContext, operation: str, *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        if auth.admin:
            raise HttpApiError(HTTPStatus.FORBIDDEN, "admin_not_billable", "Use a user token for billable BotC operations")
        with self._lock, self._connect() as conn:
            cost = self._price(conn, operation)
            account_token_hash = auth.resource_token_hash
            audit_meta = dict(meta or {})
            audit_meta["credential_token_hash"] = auth.token_hash
            row = conn.execute(
                "SELECT balance FROM balances WHERE token_hash = ?",
                (account_token_hash,),
            ).fetchone()
            balance = 0 if row is None else int(row["balance"])
            if auth.unlimited:
                audit_meta.update({"unlimited": True, "listed_cost": cost})
                balance_after = self._change_balance(
                    conn,
                    account_token_hash,
                    0,
                    auth.actor,
                    operation,
                    audit_meta,
                )
                return {
                    "operation": operation,
                    "cost": 0,
                    "listed_cost": cost,
                    "balance": balance_after,
                    "unlimited": True,
                }
            if balance < cost:
                raise HttpApiError(HTTPStatus.PAYMENT_REQUIRED, "insufficient_aircoins", "Insufficient aircoins")
            balance_after = self._change_balance(
                conn,
                account_token_hash,
                -cost,
                auth.actor,
                operation,
                audit_meta,
            )
        return {"operation": operation, "cost": cost, "balance": balance_after}

    def refund(self, auth: AuthContext, operation: str, amount: int, *, reason: str) -> None:
        if auth.admin or amount <= 0:
            return
        with self._lock, self._connect() as conn:
            self._change_balance(
                conn,
                auth.resource_token_hash,
                amount,
                "system",
                f"refund:{operation}",
                {"reason": reason, "credential_token_hash": auth.token_hash},
            )

    def balance(self, auth: AuthContext) -> int:
        if auth.admin:
            return 0
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT balance FROM balances WHERE token_hash = ?",
                (auth.resource_token_hash,),
            ).fetchone()
        return 0 if row is None else int(row["balance"])

    def ledger(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, ts, token_hash, actor, operation, amount, balance_after, meta FROM ledger ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 500)),),
            ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "ts": float(row["ts"]),
                "token_hash": str(row["token_hash"]),
                "actor": str(row["actor"]),
                "operation": str(row["operation"]),
                "amount": int(row["amount"]),
                "balance_after": int(row["balance_after"]),
                "meta": json.loads(str(row["meta"] or "{}")),
            }
            for row in rows
        ]

    @staticmethod
    def _token_dict(row: sqlite3.Row) -> dict[str, Any]:
        expires_at = None if row["expires_at"] is None else float(row["expires_at"])
        return {
            "token_hash": str(row["token_hash"]),
            "owner": str(row["owner"]),
            "username": str(row["username"]),
            "balance": int(row["balance"]),
            "active": bool(row["active"]),
            "unlimited": bool(row["unlimited"]),
            "temporary": row["parent_token_hash"] is not None,
            "parent_token_hash": (
                None
                if row["parent_token_hash"] is None
                else str(row["parent_token_hash"])
            ),
            "expires_at": expires_at,
            "expired": expires_at is not None and expires_at <= time.time(),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def _price(self, conn: sqlite3.Connection, operation: str) -> int:
        row = conn.execute("SELECT cost FROM prices WHERE operation = ?", (operation,)).fetchone()
        if row is not None:
            return int(row["cost"])
        row = conn.execute("SELECT cost FROM prices WHERE operation = ?", ("child_command",)).fetchone()
        return 1 if row is None else int(row["cost"])

    def _change_balance(
        self,
        conn: sqlite3.Connection,
        token_hash: str,
        amount: int,
        actor: str,
        operation: str,
        meta: dict[str, Any],
    ) -> int:
        conn.execute("INSERT OR IGNORE INTO balances(token_hash, balance) VALUES (?, 0)", (token_hash,))
        conn.execute("UPDATE balances SET balance = balance + ? WHERE token_hash = ?", (int(amount), token_hash))
        balance_after = int(conn.execute("SELECT balance FROM balances WHERE token_hash = ?", (token_hash,)).fetchone()["balance"])
        conn.execute(
            "INSERT INTO ledger(ts, token_hash, actor, operation, amount, balance_after, meta) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (time.time(), token_hash, actor, operation, int(amount), balance_after, json.dumps(meta, ensure_ascii=False)),
        )
        return balance_after


@dataclass(slots=True)
class BotCHttpRuntime:
    server: ThreadingHTTPServer
    thread: threading.Thread

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        if self.thread.is_alive():
            self.thread.join(timeout=2.0)


def child_operation_price_key(kind: str) -> str:
    return "child_movement_combat" if kind.lower().lstrip("!&") in EXPENSIVE_CHILD_COMMANDS else "child_command"


def start_botc_http_server(bot: Any, settings: BotCHttpSettings) -> BotCHttpRuntime:
    host = settings.host
    try:
        loopback = host.lower() == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ValueError("BotC HTTP/structure service must bind to a loopback address")
    if not settings.admin_token:
        raise ValueError("BotC HTTP/structure service requires a non-empty admin token")
    ledger = AircoinLedger(settings.db_path, admin_token=settings.admin_token)
    structures = StructureRepository(settings.db_path)
    if hasattr(bot, "set_structure_repository"):
        bot.set_structure_repository(structures)
    handler_class = make_handler(bot, ledger, structures)
    server = ThreadingHTTPServer((host, int(settings.port)), handler_class)
    thread = threading.Thread(target=server.serve_forever, name="botc-http", daemon=True)
    thread.start()
    LOGGER.info("BotC HTTP server listening on http://%s:%s", host, settings.port)
    return BotCHttpRuntime(server, thread)


def make_handler(
    bot: Any,
    ledger: AircoinLedger,
    structures: StructureRepository,
) -> type[BaseHTTPRequestHandler]:
    class BotCHttpHandler(BaseHTTPRequestHandler):
        server_version = "BotCHttp/0.1"

        def do_GET(self) -> None:
            self._handle_request("GET")

        def do_POST(self) -> None:
            self._handle_request("POST")

        def do_DELETE(self) -> None:
            self._handle_request("DELETE")

        def log_message(self, format: str, *args: Any) -> None:
            LOGGER.debug("HTTP %s - " + format, self.address_string(), *args)

        def _handle_request(self, method: str) -> None:
            try:
                parsed = urlparse(self.path)
                if method == "GET" and parsed.path in {"", "/"}:
                    self._write_html(HTML_PAGE)
                    return
                if not parsed.path.startswith("/api"):
                    raise HttpApiError(HTTPStatus.NOT_FOUND, "not_found", "Unknown route")
                auth = self._auth()
                if method == "GET" and parsed.path == "/api/status":
                    self._write_json({"ok": True, "data": self._status(auth)})
                    return
                if method == "GET" and parsed.path == "/api/child/replies":
                    self._require_user(auth)
                    params = parse_qs(parsed.query)
                    limit = int(params.get("limit", ["50"])[0])
                    replies = bot.http_drain_child_replies(auth.owner, auth.username, limit=limit)
                    self._write_json({"ok": True, "data": {"replies": replies}})
                    return
                if method == "GET" and parsed.path == "/api/structures":
                    self._require_user(auth)
                    self._write_json(
                        {
                            "ok": True,
                            "data": {
                                "structures": [
                                    record.public_dict()
                                    for record in structures.list(
                                        token_hash=auth.resource_token_hash
                                    )
                                ]
                            },
                        }
                    )
                    return
                if method == "GET" and parsed.path == "/api/admin/tokens":
                    self._require_admin(auth)
                    params = parse_qs(parsed.query)
                    limit = int(params.get("limit", ["100"])[0])
                    self._write_json(
                        {
                            "ok": True,
                            "data": {"tokens": ledger.list_tokens(limit=limit)},
                        }
                    )
                    return
                if method == "GET" and parsed.path.startswith("/api/admin/tokens/"):
                    self._require_admin(auth)
                    token_hash = _token_hash_from_path(parsed.path)
                    self._write_json(
                        {"ok": True, "data": ledger.get_token(token_hash)}
                    )
                    return
                if method == "DELETE" and parsed.path.startswith("/api/admin/tokens/"):
                    self._require_admin(auth)
                    token_hash = _token_hash_from_path(parsed.path)
                    token_record = ledger.revoke_token(token_hash)
                    self._write_json(
                        {
                            "ok": True,
                            "data": {
                                "revoked": token_hash,
                                "token": token_record,
                            },
                        }
                    )
                    return
                if method == "DELETE" and parsed.path.startswith("/api/structures/"):
                    self._require_user(auth)
                    try:
                        name = normalize_structure_name(unquote(parsed.path.removeprefix("/api/structures/")))
                    except ValueError as exc:
                        raise HttpApiError(HTTPStatus.BAD_REQUEST, "invalid_structure_name", str(exc)) from exc
                    deleted = structures.delete(
                        token_hash=auth.resource_token_hash,
                        name=name,
                    )
                    if not deleted:
                        raise HttpApiError(HTTPStatus.NOT_FOUND, "structure_not_found", "Structure does not exist")
                    self._write_json({"ok": True, "data": {"deleted": name}})
                    return
                if method == "GET" and parsed.path == "/api/admin/ledger":
                    self._require_admin(auth)
                    params = parse_qs(parsed.query)
                    limit = int(params.get("limit", ["100"])[0])
                    self._write_json({"ok": True, "data": {"ledger": ledger.ledger(limit=limit)}})
                    return
                if method != "POST":
                    raise HttpApiError(HTTPStatus.METHOD_NOT_ALLOWED, "method_not_allowed", "Method not allowed")
                body = self._json_body()
                data = self._post_route(parsed.path, auth, body)
                self._write_json({"ok": True, "data": data})
            except HttpApiError as exc:
                self._write_json({"ok": False, "error": {"code": exc.code, "message": exc.message}}, status=exc.status)
            except Exception as exc:
                LOGGER.exception("HTTP handler failed")
                self._write_json(
                    {"ok": False, "error": {"code": "internal_error", "message": type(exc).__name__}},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )

        def _post_route(self, path: str, auth: AuthContext, body: dict[str, Any]) -> dict[str, Any]:
            if path == "/api/admin/tokens":
                self._require_admin(auth)
                return ledger.upsert_token(
                    token=_optional_str(body.get("token")),
                    owner=_optional_str(body.get("owner")) or "",
                    username=_required_str(body, "username"),
                    password=str(body.get("password", "")),
                    unlimited=_bool_body(body, "unlimited", False),
                )
            if path == "/api/admin/grant":
                self._require_admin(auth)
                return ledger.grant(
                    token=_required_str(body, "token"),
                    amount=int(body.get("amount", 0)),
                    actor="admin",
                    note=str(body.get("note", "")),
                )
            if path == "/api/tokens/temp":
                self._require_user(auth)
                return ledger.create_temp_token(
                    auth,
                    ttl_seconds=_int_body(body, "ttl_seconds", 600),
                )
            if path == "/api/root/chat":
                self._forbid_ownerless_root(auth)
                if auth.admin:
                    return {"aircoins": {"spent": 0, "balance": 0}, "result": bot.http_root_chat("admin", _required_str(body, "message"))}
                self._require_user(auth)
                return self._bill(auth, "root_chat", lambda: bot.http_root_chat(auth.owner, _required_str(body, "message")))
            if path == "/api/root/tell":
                self._forbid_ownerless_root(auth)
                if auth.admin:
                    return {
                        "aircoins": {"spent": 0, "balance": 0},
                        "result": bot.http_root_tell("admin", _required_str(body, "target"), _required_str(body, "message")),
                    }
                self._require_user(auth)
                return self._bill(
                    auth,
                    "root_tell",
                    lambda: bot.http_root_tell(auth.owner, _required_str(body, "target"), _required_str(body, "message")),
                )
            self._require_user(auth)
            if path == "/api/structures/upload":
                name = normalize_structure_name(_required_str(body, "name"))
                encoding = str(body.get("encoding", "gzip+base64")).lower()
                if encoding != "gzip+base64":
                    raise HttpApiError(HTTPStatus.BAD_REQUEST, "bad_encoding", "encoding must be gzip+base64")
                encoded = _required_str(body, "data")
                if len(encoded) > ((MAX_COMPRESSED_BYTES + 2) // 3) * 4 + 16:
                    raise HttpApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "structure_too_large", "Structure upload is too large")
                try:
                    compressed = base64.b64decode(encoded, validate=True)
                    record = structures.store(
                        token_hash=auth.resource_token_hash,
                        owner=auth.owner,
                        name=name,
                        compressed=compressed,
                        expected_sha256=_optional_str(body.get("sha256")),
                    )
                except ValueError as exc:
                    raise HttpApiError(HTTPStatus.BAD_REQUEST, "invalid_structure", str(exc)) from exc
                return record.public_dict()
            if path == "/api/child/start":
                return self._bill(auth, "child_start", lambda: bot.http_start_child(auth.owner, auth.username, auth.password))
            if path == "/api/child/stop":
                return self._bill(auth, "child_stop", lambda: bot.http_stop_child(auth.owner, auth.username))
            if path == "/api/child/command":
                kind = _required_str(body, "kind").lower().lstrip("!&")
                message = str(body.get("message", ""))
                return self._bill(
                    auth,
                    child_operation_price_key(kind),
                    lambda: bot.http_enqueue_child_command(auth.owner, auth.username, kind, message),
                    meta={"kind": kind},
                )
            domain = {
                "/api/child/movement": "movement",
                "/api/child/combat": "combat",
                "/api/child/inventory": "inventory",
                "/api/child/container": "container",
                "/api/child/automation": "automation",
            }.get(path)
            if domain is not None:
                try:
                    child_action = format_child_action(domain, body)
                except ActionValidationError as exc:
                    raise HttpApiError(
                        HTTPStatus.BAD_REQUEST,
                        "invalid_action",
                        str(exc),
                    ) from exc
                return self._bill(
                    auth,
                    child_operation_price_key(child_action.kind),
                    lambda: bot.http_enqueue_child_command(
                        auth.owner,
                        auth.username,
                        child_action.kind,
                        child_action.message,
                    ),
                    meta={
                        "domain": domain,
                        "action": str(body.get("action", "")),
                        "kind": child_action.kind,
                    },
                )
            if path == "/api/child/entities":
                return self._bill(
                    auth,
                    "info_entities",
                    lambda: bot.http_child_entities(
                        auth.owner,
                        auth.username,
                        include_dead=_bool_body(body, "include_dead", False),
                        max_distance=_optional_float_body(body, "max_distance"),
                        limit=_int_body(body, "limit", 100),
                    ),
                )
            if path == "/api/child/snapshot":
                return self._bill(
                    auth,
                    "info_snapshot",
                    lambda: bot.http_child_snapshot(
                        auth.owner,
                        auth.username,
                        entity_limit=_int_body(body, "entity_limit", 100),
                        chunk_limit=_int_body(body, "chunk_limit", 256),
                        inventory_limit=_int_body(body, "inventory_limit", 256),
                    ),
                )
            if path == "/api/child/map_chunk":
                chunk_x, chunk_z = _chunk_coords_from_body(body)
                return self._bill(
                    auth,
                    "info_map_chunk",
                    lambda: bot.http_child_map_chunk(
                        auth.owner,
                        auth.username,
                        chunk_x=chunk_x,
                        chunk_z=chunk_z,
                        include_blocks=_bool_body(body, "include_blocks", False),
                        include_air=_bool_body(body, "include_air", False),
                        max_blocks=_int_body(body, "max_blocks", 4096),
                    ),
                    meta={"chunk_x": chunk_x, "chunk_z": chunk_z},
                )
            if path in {
                "/api/child/structure/load",
                "/api/child/structure/status",
                "/api/child/structure/stop",
            }:
                action = path.rsplit("/", 1)[-1]
                structure_body = dict(body)
                if action == "load":
                    structure_body["name"] = normalize_structure_name(
                        _required_str(body, "name")
                    )
                    structure_body["fresh"] = _bool_body(body, "fresh", False)
                return self._bill(
                    auth,
                    "child_command",
                    lambda: bot.http_child_structure(
                        auth.owner,
                        auth.username,
                        token_hash=auth.resource_token_hash,
                        action=action,
                        body=structure_body,
                    ),
                    meta={"structure_action": action},
                )
            raise HttpApiError(HTTPStatus.NOT_FOUND, "not_found", "Unknown route")

        def _bill(
            self,
            auth: AuthContext,
            operation: str,
            action: Any,
            *,
            meta: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            spend = ledger.spend(auth, operation, meta=meta)
            try:
                result = action()
            except Exception as exc:
                ledger.refund(auth, operation, int(spend["cost"]), reason=type(exc).__name__)
                raise
            balance = ledger.balance(auth)
            return {
                "aircoins": {
                    "spent": spend["cost"],
                    "balance": balance,
                    "unlimited": auth.unlimited,
                },
                "result": result,
            }

        def _status(self, auth: AuthContext) -> dict[str, Any]:
            runtime = bot.http_runtime_status()
            if auth.admin:
                return {"admin": True, "root": runtime}
            return {
                "admin": False,
                "owner": auth.owner,
                "username": auth.username,
                "ownerless": auth.ownerless,
                "token_hash": auth.token_hash,
                "account_token_hash": auth.resource_token_hash,
                "temporary": auth.temporary,
                "expires_at": auth.expires_at,
                "balance": ledger.balance(auth),
                "unlimited": auth.unlimited,
                "child": bot.http_child_status(auth.owner, auth.username),
                "root": runtime,
            }

        def _auth(self) -> AuthContext:
            header = self.headers.get("Authorization", "")
            prefix = "Bearer "
            if not header.startswith(prefix):
                raise HttpApiError(HTTPStatus.UNAUTHORIZED, "missing_token", "Authorization: Bearer token is required")
            return ledger.authenticate(header[len(prefix) :].strip())

        def _require_admin(self, auth: AuthContext) -> None:
            if not auth.admin:
                raise HttpApiError(HTTPStatus.FORBIDDEN, "admin_required", "Admin token required")

        def _require_user(self, auth: AuthContext) -> None:
            if auth.admin:
                raise HttpApiError(HTTPStatus.FORBIDDEN, "user_token_required", "User token required")

        def _forbid_ownerless_root(self, auth: AuthContext) -> None:
            if auth.ownerless:
                raise HttpApiError(
                    HTTPStatus.FORBIDDEN,
                    "ownerless_token_scope",
                    "Ownerless tokens may control only their bound child bot and structures",
                )

        def _json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            max_json_bytes = ((MAX_COMPRESSED_BYTES + 2) // 3) * 4 + 1024 * 1024
            if length > max_json_bytes:
                raise HttpApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body_too_large", "Request body is too large")
            payload = self.rfile.read(length)
            try:
                data = json5.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise HttpApiError(
                    HTTPStatus.BAD_REQUEST,
                    "bad_json",
                    "Invalid JSON/JSON5 body",
                ) from exc
            if not isinstance(data, dict):
                raise HttpApiError(
                    HTTPStatus.BAD_REQUEST,
                    "bad_json",
                    "JSON/JSON5 body must be an object",
                )
            return data

        def _write_json(self, payload: dict[str, Any], *, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(int(status))
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _write_html(self, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return BotCHttpHandler


def _required_str(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if value is None or str(value).strip() == "":
        raise HttpApiError(HTTPStatus.BAD_REQUEST, "missing_field", f"{key} is required")
    return str(value).strip()


def _token_hash_from_path(path: str) -> str:
    token_hash = unquote(path.removeprefix("/api/admin/tokens/")).strip().lower()
    if len(token_hash) != 64 or any(
        character not in "0123456789abcdef" for character in token_hash
    ):
        raise HttpApiError(
            HTTPStatus.BAD_REQUEST,
            "bad_token_hash",
            "token hash must be 64 hexadecimal characters",
        )
    return token_hash


def _optional_str(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    return str(value).strip()


def _int_body(body: dict[str, Any], key: str, default: int) -> int:
    value = body.get(key, default)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise HttpApiError(HTTPStatus.BAD_REQUEST, "bad_field", f"{key} must be an integer") from exc


def _optional_float_body(body: dict[str, Any], key: str) -> float | None:
    value = body.get(key)
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise HttpApiError(HTTPStatus.BAD_REQUEST, "bad_field", f"{key} must be a number") from exc


def _bool_body(body: dict[str, Any], key: str, default: bool) -> bool:
    value = body.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    lowered = str(value).strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise HttpApiError(HTTPStatus.BAD_REQUEST, "bad_field", f"{key} must be boolean")


def _chunk_coords_from_body(body: dict[str, Any]) -> tuple[int, int]:
    if "chunk_x" in body or "chunk_z" in body:
        return _int_body(body, "chunk_x", 0), _int_body(body, "chunk_z", 0)
    if "x" in body or "z" in body:
        return _int_body(body, "x", 0) // 16, _int_body(body, "z", 0) // 16
    raise HttpApiError(HTTPStatus.BAD_REQUEST, "missing_field", "chunk_x/chunk_z or x/z is required")


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>BotC HTTP</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; }
    input, textarea, button { font: inherit; margin: .25rem 0; width: 100%; box-sizing: border-box; }
    input[type="checkbox"] { width: auto; }
    button { width: auto; padding: .4rem .8rem; }
    section { border: 1px solid #ccc; border-radius: 8px; padding: 1rem; margin: 1rem 0; }
    pre { background: #111; color: #eee; padding: 1rem; overflow: auto; min-height: 8rem; }
  </style>
</head>
<body>
  <h1>BotC HTTP</h1>
  <section>
    <h2>Token</h2>
    <input id="token" placeholder="Bearer token">
    <button onclick="saveToken()">Save Token</button>
    <button onclick="apiStatus()">Refresh Status</button>
    <p id="authMode">Mode: unknown</p>
  </section>
  <section>
    <h2>Root Chat / Tell</h2>
    <textarea id="rootMessage" placeholder="message"></textarea>
    <button onclick="apiPost('/api/root/chat', {message: readField('rootMessage')})">Root Chat</button>
    <input id="tellTarget" placeholder="tell target player">
    <button onclick="apiPost('/api/root/tell', {target: readField('tellTarget'), message: readField('rootMessage')})">Root Tell</button>
  </section>
  <section>
    <h2>Child Bot</h2>
    <button onclick="apiPost('/api/child/start', {})">Start Child</button>
    <button onclick="apiPost('/api/child/stop', {})">Stop Child</button>
    <button onclick="apiGet('/api/child/replies')">Get Replies</button>
    <input id="childKind" placeholder="kind, e.g. dashca">
    <textarea id="childMessage" placeholder="message, e.g. target:nearest range:96"></textarea>
    <button onclick="apiPost('/api/child/command', {kind: readField('childKind'), message: readField('childMessage')})">Send Child Command</button>
  </section>
  <section>
    <h2>Child Info</h2>
    <button onclick="apiPost('/api/child/entities', {limit: 100})">Get Entities (2 aircoins)</button>
    <input id="chunkX" placeholder="chunk_x">
    <input id="chunkZ" placeholder="chunk_z">
    <label><input id="includeBlocks" type="checkbox"> include block list</label>
    <button onclick="apiPost('/api/child/map_chunk', {chunk_x: readNumber('chunkX'), chunk_z: readNumber('chunkZ'), include_blocks: isChecked('includeBlocks'), max_blocks: 4096})">Get Map Chunk (20 aircoins)</button>
  </section>
  <section>
    <h2>Admin</h2>
    <input id="adminUserToken" placeholder="user token, blank to generate">
    <input id="adminOwner" placeholder="owner (blank for API-only service token)">
    <input id="adminUsername" placeholder="child username">
    <input id="adminPassword" placeholder="child password">
    <label><input id="adminUnlimited" type="checkbox"> unlimited aircoins</label>
    <button onclick="apiPost('/api/admin/tokens', {token: readField('adminUserToken'), owner: readField('adminOwner'), username: readField('adminUsername'), password: readField('adminPassword'), unlimited: isChecked('adminUnlimited')})">Create/Update Token</button>
    <input id="grantToken" placeholder="token to grant">
    <input id="grantAmount" placeholder="amount" type="number">
    <button onclick="apiPost('/api/admin/grant', {token: readField('grantToken'), amount: readNumber('grantAmount')})">Grant Aircoins</button>
    <button onclick="apiGet('/api/admin/ledger')">View Ledger</button>
  </section>
  <pre id="log"></pre>
  <script>
    const tokenInput = document.getElementById('token');
    tokenInput.value = localStorage.getItem('botcToken') || '';
    function readField(id) { return document.getElementById(id).value; }
    function readNumber(id) {
      const text = readField(id).trim();
      return text === '' ? 0 : Number(text);
    }
    function isChecked(id) { return document.getElementById(id).checked; }
    function saveToken() { localStorage.setItem('botcToken', tokenInput.value); writeLog({saved: true}); }
    function requestHeaders() { return {'Authorization': 'Bearer ' + tokenInput.value, 'Content-Type': 'application/json'}; }
    function writeLog(data) {
      updateAuthMode(data);
      document.getElementById('log').textContent = JSON.stringify(withHint(data), null, 2);
    }
    async function apiGet(path) { await sendRequest(path, {headers: requestHeaders()}); }
    async function apiPost(path, body) { await sendRequest(path, {method: 'POST', headers: requestHeaders(), body: JSON.stringify(body)}); }
    async function sendRequest(path, options) {
      try {
        const res = await fetch(path, options);
        const text = await res.text();
        writeLog(text ? JSON.parse(text) : {ok: res.ok, status: res.status});
      } catch (err) {
        writeLog({ok: false, error: String(err)});
      }
    }
    function apiStatus() { apiGet('/api/status'); }
    function updateAuthMode(data) {
      const status = data && data.ok && data.data ? data.data : null;
      if (!status || typeof status.admin === 'undefined') return;
      document.getElementById('authMode').textContent = status.admin
        ? 'Mode: admin token. Admin/root chat/tell are allowed; child bot controls need a user token.'
        : status.ownerless
          ? 'Mode: ownerless service token for API-only child ' + status.username + '. Root chat/tell are disabled.'
          : 'Mode: user token for ' + status.owner + ' / child ' + status.username + '.';
    }
    function withHint(data) {
      if (data && data.error && data.error.code === 'user_token_required') {
        data.hint = 'This endpoint needs a user token. Admin token can manage tokens and use root chat/tell, but cannot control a bound child bot.';
      }
      if (data && data.error && data.error.code === 'ownerless_token_scope') {
        data.hint = 'Ownerless service tokens can control only their API-bound child and structures through HTTP/MCP.';
      }
      return data;
    }
    window.readField = readField;
    window.readNumber = readNumber;
    window.isChecked = isChecked;
    window.saveToken = saveToken;
    window.apiGet = apiGet;
    window.apiPost = apiPost;
    window.apiStatus = apiStatus;
  </script>
</body>
</html>
"""
