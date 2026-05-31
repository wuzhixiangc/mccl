from __future__ import annotations

import argparse

from pymcclient import MinecraftClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Connect to an offline-mode Minecraft server.")
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="Steve")
    args = parser.parse_args()

    client = MinecraftClient(args.host, args.port)
    client.connect(args.username)
    print("connected; entered play state. Press Ctrl+C to disconnect.")

    try:
        client.run_forever()
    except KeyboardInterrupt:
        print("disconnecting")
    finally:
        client.close()


if __name__ == "__main__":
    main()
