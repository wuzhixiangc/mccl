#!/usr/bin/env python3
"""Create a short-lived alias for a permanent BotC user token."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import getpass
import json
import os
import sys

try:
    from scripts.botc_mcp import BotCHttpClient, BotCHttpError
except ModuleNotFoundError as exc:
    if exc.name != "scripts":
        raise
    from botc_mcp import BotCHttpClient, BotCHttpError


def parse_ttl(value: str) -> int:
    text = value.strip().lower()
    multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    suffix = text[-1:] if text[-1:] in multipliers else ""
    number = text[:-1] if suffix else text
    try:
        amount = int(number)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "TTL must be seconds or use s, m, h, or d"
        ) from exc
    seconds = amount * multipliers.get(suffix, 1)
    if not 60 <= seconds <= 86400:
        raise argparse.ArgumentTypeError("TTL must be between 60 and 86400 seconds")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create an expiring alias of a permanent BotC user token."
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("BOTC_HTTP_URL", "http://127.0.0.1:38473"),
    )
    parser.add_argument(
        "--source-token",
        default=os.environ.get("BOTC_TOKEN", ""),
        help="permanent user token; defaults to BOTC_TOKEN or a hidden prompt",
    )
    parser.add_argument("--ttl", type=parse_ttl, default=600)
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    source_token = args.source_token or getpass.getpass("Permanent BotC token: ")
    if not source_token:
        parser.error("a permanent source token is required")
    client = BotCHttpClient(args.base_url, source_token, timeout=args.timeout)
    result = client.post("/api/tokens/temp", {"ttl_seconds": args.ttl})
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BotCHttpError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
