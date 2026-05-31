from __future__ import annotations

import argparse

from pymcclient import MinecraftClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Connect and print cached world information.")
    parser.add_argument("host", nargs="?", default="localhost")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="WorldBot")
    parser.add_argument("--seconds", type=float, default=8.0)
    args = parser.parse_args()

    client = MinecraftClient(args.host, args.port, timeout=3)
    client.on("chunk_loaded", lambda chunk: print(f"chunk loaded: {chunk.x}, {chunk.z}"))

    try:
        client.connect(args.username)
        client.run_forever(stop_after=args.seconds)
        print("loaded chunks:", client.world.loaded_chunks()[:10])
        state_id = client.get_block_under_player()
        print("block under player state:", state_id)
        if client.position is not None:
            x, y, z = (int(value) for value in client.position)
            info = client.get_block_info(x, y - 1, z)
            print("block under player info:", info)
        print("nearby stone:", client.find_blocks("minecraft:stone", radius=8)[:10])
    finally:
        client.close()


if __name__ == "__main__":
    main()
