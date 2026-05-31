"""Command line entrypoint for BotC."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from botc.deepseek import DeepSeekClient, DeepSeekConfig
from botc.minecraft import BotC, BotConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the standalone lblt.xyz BotC Minecraft bot.")
    parser.add_argument("--host", default="lblt.xyz")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="bot751225")
    parser.add_argument("--password", default="751225")
    parser.add_argument("--hotbar-slot", type=int, default=3, help="0-based hotbar slot; 3 is the 4th item.")
    parser.add_argument("--menu-slot", type=int, default=13, help="Chest menu slot to click; 13 is the middle of 27 slots.")
    parser.add_argument("--api-key", type=Path, default=Path("~/key-1.api-key").expanduser())
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--timeout", type=float, default=10.0)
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
        choices=["lblt", "direct"],
        default="lblt",
        help="Server entry flow: lblt performs /login + menu click; direct skips server-specific login/menu steps.",
    )
    parser.add_argument("--direct-entry", action="store_true", help="Shortcut for --entry-flow direct.")
    parser.add_argument("--once", action="store_true", help="Run one session and do not reconnect after disconnect.")
    parser.add_argument("--debug", action="store_true", help="Enable pymcclient packet debug output.")
    parser.add_argument("--no-srv", action="store_true", help="Disable Minecraft SRV DNS lookup and connect directly to --host:--port.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def main() -> None:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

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
        menu_slot=args.menu_slot,
        hotbar_slot=args.hotbar_slot,
        reconnect_delay=args.reconnect_delay,
        debug=args.debug,
        use_srv=not args.no_srv,
        login_as_chat=args.login_as_chat,
        once=args.once,
        entry_flow="direct" if args.direct_entry else args.entry_flow,
        operators=tuple(args.operators),
    )
    deepseek_config = DeepSeekConfig(api_key_path=args.api_key, model=args.model)
    BotC(bot_config, deepseek=DeepSeekClient(deepseek_config)).run()


if __name__ == "__main__":
    main()
