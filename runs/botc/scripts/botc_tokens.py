#!/usr/bin/env python3
"""Create, inspect, update, and revoke BotC user tokens."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import hashlib
import json
import os
import sys

if __package__:
    from .botc_mcp import BotCHttpClient, BotCHttpError
else:
    from botc_mcp import BotCHttpClient, BotCHttpError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--base-url",
        default=os.environ.get("BOTC_HTTP_URL", "http://127.0.0.1:38473"),
    )
    common.add_argument(
        "--admin-token",
        default=os.environ.get("BOTC_ADMIN_TOKEN", ""),
    )
    common.add_argument("--timeout", type=float, default=30.0)

    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser(
        "create",
        parents=[common],
        help="create a normal or unlimited user token",
    )
    _add_upsert_arguments(create, token_required=False)

    list_parser = subparsers.add_parser(
        "list",
        parents=[common],
        help="list token metadata without exposing raw tokens or passwords",
    )
    list_parser.add_argument("--limit", type=int, default=100)

    get_parser = subparsers.add_parser(
        "get",
        parents=[common],
        help="read one token by raw token or SHA-256 hash",
    )
    _add_identifier_arguments(get_parser)

    update = subparsers.add_parser(
        "update",
        parents=[common],
        help="update and reactivate a token using its raw value",
    )
    _add_upsert_arguments(update, token_required=True)

    delete = subparsers.add_parser(
        "delete",
        parents=[common],
        help="soft-delete a token by setting active=0",
    )
    _add_identifier_arguments(delete)
    delete.add_argument(
        "--yes",
        action="store_true",
        help="revoke without an interactive confirmation",
    )
    return parser


def _add_upsert_arguments(
    parser: argparse.ArgumentParser,
    *,
    token_required: bool,
) -> None:
    parser.add_argument(
        "--token",
        required=token_required,
        help=(
            "raw user token; required for update, optional for create "
            "(a random token is generated when omitted)"
        ),
    )
    parser.add_argument("--owner", default=os.environ.get("BOTC_OWNER", ""))
    parser.add_argument(
        "--username",
        default=os.environ.get("BOTC_USERNAME", ""),
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("BOTC_PASSWORD", ""),
    )
    parser.add_argument(
        "--unlimited",
        action=argparse.BooleanOptionalAction,
        default=False,
    )


def _add_identifier_arguments(parser: argparse.ArgumentParser) -> None:
    identifiers = parser.add_mutually_exclusive_group(required=True)
    identifiers.add_argument("--token", help="raw user token; hashed locally")
    identifiers.add_argument(
        "--token-hash",
        help="64-character SHA-256 token hash returned by create/list",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if not args.admin_token:
        parser.error("--admin-token or BOTC_ADMIN_TOKEN is required")
    client = BotCHttpClient(
        args.base_url,
        args.admin_token,
        timeout=args.timeout,
    )

    if args.command in {"create", "update"}:
        if not args.username:
            parser.error("--username or BOTC_USERNAME is required")
        result = client.post(
            "/api/admin/tokens",
            {
                "token": args.token,
                "owner": args.owner,
                "username": args.username,
                "password": args.password,
                "unlimited": args.unlimited,
            },
        )
    elif args.command == "list":
        if not 1 <= args.limit <= 500:
            parser.error("--limit must be between 1 and 500")
        result = client.get(f"/api/admin/tokens?limit={args.limit}")
    elif args.command == "get":
        token_hash = _identifier_hash(args.token, args.token_hash, parser)
        result = client.get(f"/api/admin/tokens/{token_hash}")
    else:
        token_hash = _identifier_hash(args.token, args.token_hash, parser)
        if not args.yes:
            answer = input(
                f"Revoke token {token_hash[:12]}… and block future API/MCP "
                "authentication? [y/N] "
            )
            if answer.strip().lower() not in {"y", "yes"}:
                print("cancelled", file=sys.stderr)
                return 1
        result = client.delete(f"/api/admin/tokens/{token_hash}")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _identifier_hash(
    token: str | None,
    token_hash: str | None,
    parser: argparse.ArgumentParser,
) -> str:
    if token_hash is not None:
        normalized = token_hash.strip().lower()
    else:
        assert token is not None
        normalized = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        parser.error("--token-hash must contain 64 hexadecimal characters")
    return normalized


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BotCHttpError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
