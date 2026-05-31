from __future__ import annotations

import argparse

from pymcclient import MinecraftClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Query a Minecraft server status.")
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=25565)
    args = parser.parse_args()

    result = MinecraftClient(args.host, args.port).status()
    print(result.status)
    if result.latency_ms is not None:
        print(f"latency: {result.latency_ms:.1f} ms")


if __name__ == "__main__":
    main()
