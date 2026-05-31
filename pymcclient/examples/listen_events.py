from __future__ import annotations

import argparse

from pymcclient import MinecraftClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Print selected Minecraft server packet events.")
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="CursorBot")
    parser.add_argument("--seconds", type=float, default=15)
    args = parser.parse_args()

    client = MinecraftClient(args.host, args.port)
    client.on("login", lambda event: print("login", event.entity_id, event.world_state.name))
    client.on("position", lambda event: print("position", event.x, event.y, event.z))
    client.on("update_health", lambda event: print("health", event.health, event.food))
    client.on("experience", lambda event: print("experience", event.level, event.total_experience))
    client.on("spawn_entity", lambda event: print("spawn_entity", event.entity_id, event.entity_type))
    client.on("entity_destroy", lambda event: print("entity_destroy", event.entity_ids))
    client.on("block_change", lambda event: print("block_change", event.location, event.block_state_id))
    client.on("set_slot", lambda event: print("set_slot", event.window_id, event.slot, len(event.raw_item)))

    try:
        client.connect(args.username)
        client.run_forever(stop_after=args.seconds)
    finally:
        client.close()


if __name__ == "__main__":
    main()
