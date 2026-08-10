"""Owner-scoped, atomic structure and build-checkpoint storage."""

from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any

from botc.structures.model import StructureManifest, normalize_structure_name


MAX_COMPRESSED_BYTES = 16 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_STRUCTURES_PER_TOKEN = 128
MAX_TOTAL_COMPRESSED_BYTES_PER_TOKEN = 256 * 1024 * 1024
SAFE_FILE_RE = re.compile(r"[^a-z0-9_.-]+")


@dataclass(frozen=True, slots=True)
class StructureRecord:
    token_hash: str
    owner: str
    name: str
    sha256: str
    compressed_bytes: int
    uncompressed_bytes: int
    block_count: int
    entity_count: int
    updated_at: float
    path: Path

    def public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "sha256": self.sha256,
            "compressed_bytes": self.compressed_bytes,
            "uncompressed_bytes": self.uncompressed_bytes,
            "block_count": self.block_count,
            "entity_count": self.entity_count,
            "updated_at": self.updated_at,
        }


class StructureRepository:
    def __init__(self, db_path: Path | str, *, root: Path | str | None = None) -> None:
        self.db_path = Path(db_path)
        self.root = Path(root) if root is not None else self.db_path.parent / "structures"
        self._lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.root.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with self._lock, self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS structures (
                    token_hash TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    name TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    compressed_bytes INTEGER NOT NULL,
                    uncompressed_bytes INTEGER NOT NULL,
                    block_count INTEGER NOT NULL,
                    entity_count INTEGER NOT NULL,
                    relative_path TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(token_hash, name)
                );
                CREATE TABLE IF NOT EXISTS structure_build_runs (
                    run_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    child TEXT NOT NULL,
                    structure_name TEXT NOT NULL,
                    origin_json TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS structure_build_owner_child
                    ON structure_build_runs(owner, child, updated_at DESC);
                """
            )

    def store(
        self,
        *,
        token_hash: str,
        owner: str,
        name: str,
        compressed: bytes,
        expected_sha256: str | None = None,
    ) -> StructureRecord:
        normalized = normalize_structure_name(name)
        if not token_hash or token_hash == "__admin__":
            raise ValueError("a user token is required to store structures")
        if not compressed or len(compressed) > MAX_COMPRESSED_BYTES:
            raise ValueError(f"compressed structure must be 1..{MAX_COMPRESSED_BYTES} bytes")
        digest = hashlib.sha256(compressed).hexdigest()
        if expected_sha256 and digest != expected_sha256.lower():
            raise ValueError("structure SHA-256 does not match payload")
        try:
            raw = gzip.decompress(compressed)
        except (gzip.BadGzipFile, EOFError, OSError) as exc:
            raise ValueError("structure payload is not valid gzip") from exc
        if len(raw) > MAX_UNCOMPRESSED_BYTES:
            raise ValueError(f"uncompressed structure exceeds {MAX_UNCOMPRESSED_BYTES} bytes")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("structure payload is not valid UTF-8 JSON") from exc
        manifest = StructureManifest.from_dict(payload)
        if manifest.name != normalized:
            raise ValueError("manifest name does not match upload name")

        with self._lock, self._connect() as connection:
            quota = connection.execute(
                """
                SELECT COUNT(*) AS structure_count, COALESCE(SUM(compressed_bytes), 0) AS total_bytes
                FROM structures WHERE token_hash = ? AND name != ?
                """,
                (token_hash, normalized),
            ).fetchone()
        if int(quota["structure_count"]) >= MAX_STRUCTURES_PER_TOKEN:
            raise ValueError(f"structure quota exceeds {MAX_STRUCTURES_PER_TOKEN} per token")
        if int(quota["total_bytes"]) + len(compressed) > MAX_TOTAL_COMPRESSED_BYTES_PER_TOKEN:
            raise ValueError(
                f"compressed structure storage exceeds {MAX_TOTAL_COMPRESSED_BYTES_PER_TOKEN} bytes per token"
            )

        owner_dir = self.root / token_hash
        owner_dir.mkdir(parents=True, exist_ok=True)
        relative = Path(token_hash) / f"{self._safe_file_name(normalized)}.json.gz"
        target = self.root / relative
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(compressed)
        temporary.replace(target)

        now = time.time()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO structures(
                    token_hash, owner, name, sha256, compressed_bytes, uncompressed_bytes,
                    block_count, entity_count, relative_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(token_hash, name) DO UPDATE SET
                    owner=excluded.owner,
                    sha256=excluded.sha256,
                    compressed_bytes=excluded.compressed_bytes,
                    uncompressed_bytes=excluded.uncompressed_bytes,
                    block_count=excluded.block_count,
                    entity_count=excluded.entity_count,
                    relative_path=excluded.relative_path,
                    updated_at=excluded.updated_at
                """,
                (
                    token_hash,
                    owner,
                    normalized,
                    digest,
                    len(compressed),
                    len(raw),
                    len(manifest.blocks),
                    len(manifest.entities),
                    str(relative),
                    now,
                    now,
                ),
            )
        return self.get_record(token_hash=token_hash, name=normalized)

    def list(self, *, token_hash: str) -> list[StructureRecord]:
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM structures WHERE token_hash = ? ORDER BY name",
                (token_hash,),
            ).fetchall()
        return [self._record(row) for row in rows]

    def get_record(self, *, token_hash: str, name: str) -> StructureRecord:
        normalized = normalize_structure_name(name)
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM structures WHERE token_hash = ? AND name = ?",
                (token_hash, normalized),
            ).fetchone()
        if row is None:
            raise KeyError(normalized)
        record = self._record(row)
        if not record.path.is_file():
            raise FileNotFoundError(record.path)
        return record

    def get_record_for_owner(self, *, owner: str, name: str) -> StructureRecord:
        """Resolve an owner's newest upload without exposing another owner."""

        normalized = normalize_structure_name(name)
        with self._lock, self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM structures
                WHERE lower(owner) = lower(?) AND name = ?
                ORDER BY updated_at DESC LIMIT 1
                """,
                (owner, normalized),
            ).fetchone()
        if row is None:
            raise KeyError(normalized)
        record = self._record(row)
        if not record.path.is_file():
            raise FileNotFoundError(record.path)
        return record

    def load(self, *, token_hash: str, name: str) -> StructureManifest:
        record = self.get_record(token_hash=token_hash, name=name)
        raw = gzip.decompress(record.path.read_bytes())
        return StructureManifest.from_dict(json.loads(raw.decode("utf-8")))

    def delete(self, *, token_hash: str, name: str) -> bool:
        normalized = normalize_structure_name(name)
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT relative_path FROM structures WHERE token_hash = ? AND name = ?",
                (token_hash, normalized),
            ).fetchone()
            if row is None:
                return False
            connection.execute(
                "DELETE FROM structures WHERE token_hash = ? AND name = ?",
                (token_hash, normalized),
            )
        path = self.root / str(row["relative_path"])
        path.unlink(missing_ok=True)
        return True

    def save_checkpoint(
        self,
        *,
        run_id: str,
        token_hash: str,
        owner: str,
        child: str,
        structure_name: str,
        origin: tuple[int, int, int],
        state: dict[str, Any],
        status: str,
    ) -> None:
        now = time.time()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO structure_build_runs(
                    run_id, token_hash, owner, child, structure_name, origin_json,
                    state_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    state_json=excluded.state_json,
                    status=excluded.status,
                    updated_at=excluded.updated_at
                """,
                (
                    run_id,
                    token_hash,
                    owner,
                    child,
                    normalize_structure_name(structure_name),
                    json.dumps(list(origin)),
                    json.dumps(state, ensure_ascii=False, separators=(",", ":")),
                    status,
                    now,
                    now,
                ),
            )

    def load_latest_checkpoint(self, *, owner: str, child: str, structure_name: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM structure_build_runs
                WHERE lower(owner) = lower(?) AND lower(child) = lower(?) AND structure_name = ?
                ORDER BY updated_at DESC LIMIT 1
                """,
                (owner, child, normalize_structure_name(structure_name)),
            ).fetchone()
        if row is None:
            return None
        return {
            "run_id": str(row["run_id"]),
            "token_hash": str(row["token_hash"]),
            "owner": str(row["owner"]),
            "child": str(row["child"]),
            "structure_name": str(row["structure_name"]),
            "origin": tuple(json.loads(str(row["origin_json"]))),
            "state": json.loads(str(row["state_json"])),
            "status": str(row["status"]),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def _record(self, row: sqlite3.Row) -> StructureRecord:
        return StructureRecord(
            token_hash=str(row["token_hash"]),
            owner=str(row["owner"]),
            name=str(row["name"]),
            sha256=str(row["sha256"]),
            compressed_bytes=int(row["compressed_bytes"]),
            uncompressed_bytes=int(row["uncompressed_bytes"]),
            block_count=int(row["block_count"]),
            entity_count=int(row["entity_count"]),
            updated_at=float(row["updated_at"]),
            path=self.root / str(row["relative_path"]),
        )

    @staticmethod
    def _safe_file_name(name: str) -> str:
        return SAFE_FILE_RE.sub("_", name.replace(":", "__").replace("/", "_"))
