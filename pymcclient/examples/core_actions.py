from __future__ import annotations

import argparse

from pymcclient import MinecraftClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Send safe core actions to a Minecraft server.")
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="CursorBot")
    parser.add_argument("--message", default="hello from pymcclient")
    args = parser.parse_args()

    client = MinecraftClient(args.host, args.port)
    try:
        client.connect(args.username)
        print("connected; sending safe actions")
        client.command("list")
        client.chat(args.message)
        client.flying()
        client.swing()
        client.run_forever(stop_after=5)
    finally:
        client.close()


if __name__ == "__main__":
    main()
