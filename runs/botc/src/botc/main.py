"""Command line entrypoint for BotC."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from collections.abc import Sequence

from botc.config import BotCConfigError, load_config_defaults
from botc.deepseek import DeepSeekClient, DeepSeekConfig
from botc.http_server import BotCHttpSettings, DEFAULT_HTTP_DB_PATH
from botc.minecraft import BotC, BotConfig, MENU_SLOT_LAST, MENU_SLOT_MIDDLE
from pymcclient import MINECRAFT_VERSION, SUPPORTED_MINECRAFT_VERSIONS, version_info_for_protocol


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the standalone lblt.xyz BotC Minecraft bot.")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="JSON5 configuration file; explicit command-line options override it.",
    )
    parser.add_argument("--host", default="lblt.xyz")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="bot751225")
    parser.add_argument("--password", default="751225")
    parser.add_argument("--hotbar-slot", type=int, default=3, help="0-based hotbar slot; 3 is the 4th item.")
    parser.add_argument(
        "--menu-slot",
        type=int,
        default=None,
        help="Chest menu slot to click. Defaults to 13 for lblt, or the last clickable slot for pve.",
    )
    parser.add_argument("--api-key", type=Path, default=Path("~/key-1.api-key").expanduser())
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--minecraft-version",
        default=MINECRAFT_VERSION,
        choices=sorted(SUPPORTED_MINECRAFT_VERSIONS),
        help="Minecraft protocol/data version to use. Defaults to 1.21.11.",
    )
    parser.add_argument(
        "--protocol-version",
        type=int,
        default=None,
        help="Shortcut for selecting by protocol id, e.g. 775 for 26.1.",
    )
    parser.add_argument("--poll-timeout", type=float, default=0.25)
    parser.add_argument("--login-delay", type=float, default=1.0)
    parser.add_argument("--post-login-delay", type=float, default=1.5)
    parser.add_argument("--menu-timeout", type=float, default=15.0)
    parser.add_argument("--reconnect-delay", type=float, default=5.0)
    parser.add_argument("--login-as-chat", action="store_true", help="Send /login as plain chat text.")
    parser.add_argument(
        "--op",
        "--operator",
        dest="operators",
        action="append",
        default=[],
        metavar="PLAYER",
        help="Pre-authorize an in-game player to run BotC control commands. Can be repeated.",
    )
    parser.add_argument(
        "--entry-flow",
        choices=["lblt", "direct", "pve"],
        default="lblt",
        help="Server entry flow: lblt clicks the middle menu slot; pve clicks the last menu item; direct skips login/menu steps.",
    )
    parser.add_argument("--direct-entry", action="store_true", help="Shortcut for --entry-flow direct.")
    parser.add_argument("--once", action="store_true", help="Run one session and do not reconnect after disconnect.")
    parser.add_argument("--debug", action="store_true", help="Enable pymcclient packet debug output.")
    parser.add_argument("--no-srv", action="store_true", help="Disable Minecraft SRV DNS lookup and connect directly to --host:--port.")
    parser.add_argument("--http", action="store_true", help="Start the BotC HTTP API and HTML dashboard.")
    parser.add_argument("--http-host", default="127.0.0.1", help="HTTP bind host; only loopback addresses are accepted.")
    parser.add_argument("--http-port", type=int, default=38473, help="HTTP bind port.")
    parser.add_argument("--http-admin-token", default="", help="Admin Bearer token for HTTP user and aircoin management.")
    parser.add_argument(
        "--http-db",
        type=Path,
        default=DEFAULT_HTTP_DB_PATH,
        help="SQLite database for HTTP tokens and aircoins.",
    )
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def main(argv: Sequence[str] | None = None, *, default_entry_flow: str = "lblt") -> None:
    parser = build_parser()
    parser.set_defaults(entry_flow=default_entry_flow)
    config_path = _config_path(argv)
    if config_path is not None:
        try:
            parser.set_defaults(**load_config_defaults(config_path))
        except BotCConfigError as exc:
            parser.error(str(exc))
    args = parser.parse_args(argv)
    if args.http and not args.http_admin_token:
        parser.error(
            "http.admin_token or --http-admin-token is required when HTTP is enabled"
        )
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    entry_flow = "direct" if args.direct_entry else args.entry_flow
    minecraft_version = args.minecraft_version
    if args.protocol_version is not None:
        minecraft_version = version_info_for_protocol(args.protocol_version).minecraft_version
    if minecraft_version not in SUPPORTED_MINECRAFT_VERSIONS:
        parser.error(f"unsupported minecraft.minecraft_version: {minecraft_version}")
    menu_slot = args.menu_slot
    if menu_slot is None:
        menu_slot = MENU_SLOT_LAST if entry_flow == "pve" else MENU_SLOT_MIDDLE

    bot_config = BotConfig(
        host=args.host,
        port=args.port,
        username=args.username,
        password=args.password,
        timeout=args.timeout,
        poll_timeout=args.poll_timeout,
        login_delay=args.login_delay,
        post_login_delay=args.post_login_delay,
        menu_timeout=args.menu_timeout,
        menu_slot=menu_slot,
        hotbar_slot=args.hotbar_slot,
        reconnect_delay=args.reconnect_delay,
        debug=args.debug,
        use_srv=not args.no_srv,
        login_as_chat=args.login_as_chat,
        once=args.once,
        entry_flow=entry_flow,
        minecraft_version=minecraft_version,
        operators=tuple(args.operators),
        http=BotCHttpSettings(
            enabled=args.http,
            host=args.http_host,
            port=args.http_port,
            admin_token=args.http_admin_token,
            db_path=args.http_db,
        ),
    )
    deepseek_config = DeepSeekConfig(api_key_path=args.api_key, model=args.model)
    BotC(bot_config, deepseek=DeepSeekClient(deepseek_config)).run()


def _config_path(argv: Sequence[str] | None) -> Path | None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", type=Path, default=None)
    args, _unknown = parser.parse_known_args(argv)
    return args.config


def pve_main() -> None:
    main(default_entry_flow="pve")


if __name__ == "__main__":
    main()
