from __future__ import annotations

import argparse
import time

from pymcclient import MinecraftClient
from pymcclient.inventory import InventorySnapshot, is_hotbar_window_slot


class InventoryPrinter:
    def __init__(self) -> None:
        self.inventory = InventorySnapshot()

    def update_slot(self, window_id: int, slot: int, raw_item: bytes) -> None:
        self.inventory.update_slot(window_id, self.inventory.current_window_state_id, slot, raw_item)

    def update_window_items(self, window_id: int, raw_items: bytes) -> None:
        parsed = self.inventory.update_window_items(window_id, self.inventory.current_window_state_id, raw_items)
        print(f"parsed {len(parsed)} slots from window_items window={window_id}")
        note = self.inventory.parse_notes.get(window_id)
        if note:
            print(f"window_items parse note: {note}")

    def update_held_slot(self, slot: int) -> None:
        self.inventory.set_selected_hotbar_slot(slot)

    def print_snapshot(self) -> None:
        print("\n=== inventory snapshot ===")
        print(f"selected hotbar slot: {self.inventory.selected_hotbar_slot}")
        if self.inventory.raw_window_items:
            windows = ", ".join(
                f"window {window_id}: {len(raw)} raw bytes"
                for window_id, raw in sorted(self.inventory.raw_window_items.items())
            )
            print(f"window_items packets: {windows}")

        print("hotbar:")
        for hotbar_slot in range(9):
            slot = self.inventory.get_hotbar_slot(hotbar_slot)
            marker = "*" if hotbar_slot == self.inventory.selected_hotbar_slot else " "
            print(f" {marker} {hotbar_slot}: {slot.item.summary() if slot else 'unknown'}")

        inventory_items = [
            (window_id, slot, inventory_slot)
            for (window_id, slot), inventory_slot in sorted(self.inventory.slots.items())
            if not inventory_slot.is_empty and not is_hotbar_window_slot(window_id, slot)
        ]
        print(f"known non-hotbar slots: {len(inventory_items)}")
        for window_id, slot, inventory_slot in inventory_items[:60]:
            print(f" window={window_id} slot={slot}: {inventory_slot.item.summary()}")
        if len(inventory_items) > 60:
            print(f" ... {len(inventory_items) - 60} more known slots")
        print("==========================\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Connect to lblt.xyz as bot751225, run /login, and print cached inventory slots."
    )
    parser.add_argument("--host", default="lblt.xyz")
    parser.add_argument("--port", type=int, default=25565)
    parser.add_argument("--username", default="bot751225")
    parser.add_argument("--password", default="751225")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--run-seconds", type=float, default=60.0)
    parser.add_argument("--login-delay", type=float, default=1.0)
    parser.add_argument("--print-interval", type=float, default=5.0)
    parser.add_argument("--login-as-chat", action="store_true", help="Send '/login ...' as chat text instead of command.")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    inventory = InventoryPrinter()
    client = MinecraftClient(args.host, args.port, timeout=args.timeout, debug=args.debug)

    def on_set_slot(event: object) -> None:
        window_id = int(getattr(event, "window_id"))
        slot = int(getattr(event, "slot"))
        raw_item = bytes(getattr(event, "raw_item"))
        inventory.update_slot(window_id, slot, raw_item)
        item = inventory.inventory.slots[(window_id, slot)].item
        print(f"set_slot window={window_id} slot={slot}: {item.summary()}")

    def on_window_items(event: object) -> None:
        window_id = int(getattr(event, "window_id"))
        raw_items = bytes(getattr(event, "raw_items"))
        inventory.inventory.current_window_state_id = int(getattr(event, "state_id"))
        inventory.update_window_items(window_id, raw_items)
        print(f"window_items window={window_id} state={getattr(event, 'state_id')} raw={len(raw_items)} bytes")

    def on_held_item_slot(event: object) -> None:
        slot = int(getattr(event, "slot", getattr(event, "slot_id", 0)))
        inventory.update_held_slot(slot)
        print(f"held hotbar slot: {slot}")

    client.on("set_slot", on_set_slot)
    client.on("window_items", on_window_items)
    client.on("held_item_slot", on_held_item_slot)
    client.on("server_switch", lambda _event: print("server_switch: backend changed on the same connection"))
    client.on("transfer", lambda event: print(f"transfer: {event.host}:{event.port}"))

    print(f"connecting to {args.host}:{args.port} as {args.username!r}")
    client.connect(args.username)
    print("connected; waiting before /login")
    time.sleep(args.login_delay)
    if args.login_as_chat:
        client.chat(f"/login {args.password}")
        print("sent chat: /login ******")
    else:
        client.command(f"login {args.password}")
        print("sent command: /login ******")

    started = time.monotonic()
    next_print = started + args.print_interval
    try:
        while time.monotonic() - started < args.run_seconds:
            try:
                client.poll()
            except TimeoutError:
                pass
            now = time.monotonic()
            if now >= next_print:
                inventory.print_snapshot()
                next_print = now + args.print_interval
    finally:
        inventory.print_snapshot()
        client.close()


if __name__ == "__main__":
    main()
