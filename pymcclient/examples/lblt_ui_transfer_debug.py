from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path
from typing import Any

from pymcclient import MinecraftMitmProxy, MinecraftProxy
from pymcclient.mitm import MitmConnectionContext
from pymcclient.proxy import ProxyConnectionContext
from pymcclient.srv import resolve_minecraft_address


INTERESTING_PACKET_NAMES = {
    "open_window",
    "window_items",
    "set_slot",
    "close_window",
    "window_click",
    "transfer",
    "disconnect",
    "finish_configuration",
    "login",
    "position",
    "keep_alive",
}


class JsonlLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **fields: Any) -> None:
        record = {"ts": time.time(), "event": event, **fields}
        with self._lock:
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Debug lblt.xyz UI clicks and transfer packets through a local proxy."
    )
    parser.add_argument("--mode", choices=["mitm", "transparent"], default="mitm")
    parser.add_argument("--remote-host", default="lblt.xyz")
    parser.add_argument("--remote-port", type=int, default=25565)
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=25565)
    parser.add_argument("--public-host", default="127.0.0.1")
    parser.add_argument("--public-port", type=int, default=None)
    parser.add_argument("--log-file", default="lblt_ui_transfer_debug.jsonl")
    parser.add_argument("--debug-packets", action="store_true", help="Print every decoded packet in MITM mode.")
    parser.add_argument("--auto-click-slot", type=int, default=None, help="MITM mode: click this menu slot when a window opens.")
    parser.add_argument("--preview-bytes", type=int, default=48, help="Transparent mode hex preview length.")
    parser.add_argument("--use-srv", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()

    log = JsonlLogger(Path(args.log_file))
    resolved = resolve_minecraft_address(args.remote_host, args.remote_port, use_srv=args.use_srv)
    print(
        f"resolved {args.remote_host}:{args.remote_port} -> "
        f"{resolved.connect_host}:{resolved.connect_port}"
    )
    log.write(
        "resolved",
        host=args.remote_host,
        port=args.remote_port,
        connect_host=resolved.connect_host,
        connect_port=resolved.connect_port,
    )

    if args.mode == "transparent":
        run_transparent(args, log)
    else:
        run_mitm(args, log)


def run_mitm(args: argparse.Namespace, log: JsonlLogger) -> None:
    proxy = MinecraftMitmProxy(
        listen_host=args.listen_host,
        listen_port=args.listen_port,
        remote_host=args.remote_host,
        remote_port=args.remote_port,
        public_host=args.public_host,
        public_port=args.public_port or args.listen_port,
        use_srv=args.use_srv,
        follow_transfers=True,
        cache_world=False,
    )

    def on_connected(ctx: MitmConnectionContext) -> None:
        print(f"connected #{ctx.id}: client={ctx.client_address} remote={ctx.remote_address}")
        log.write("connected", id=ctx.id, client=ctx.client_address, remote=ctx.remote_address)

    def on_play_ready(ctx: MitmConnectionContext) -> None:
        print(f"play_ready #{ctx.id}")
        log.write("play_ready", id=ctx.id)

    def on_transfer(ctx: MitmConnectionContext) -> None:
        print(f"transfer #{ctx.id}: target={ctx.transfer_target} via={ctx.transfer_public_address}")
        log.write(
            "transfer",
            id=ctx.id,
            target=ctx.transfer_target,
            public_address=ctx.transfer_public_address,
            transfer_intent=ctx.transfer_intent,
        )

    def on_server_switch(ctx: MitmConnectionContext) -> None:
        print(f"server_switch #{ctx.id}: play login/re-login on the same TCP connection")
        log.write("server_switch", id=ctx.id)

    def on_window_event(name: str):
        def handle(ctx: MitmConnectionContext) -> None:
            session = proxy.active_session
            window_id = session.current_window_id if session is not None else None
            state_id = session.current_window_state_id if session is not None else None
            slot_count = len(session.window_slots) if session is not None else 0
            print(f"{name} #{ctx.id}: window={window_id} state={state_id} cached_slots={slot_count}")
            log.write(name, id=ctx.id, window_id=window_id, state_id=state_id, cached_slots=slot_count)
            if name == "window_opened" and args.auto_click_slot is not None:
                try:
                    proxy.click_menu_slot(args.auto_click_slot)
                    print(f"auto clicked slot {args.auto_click_slot}")
                    log.write("auto_click_slot", id=ctx.id, slot=args.auto_click_slot)
                except Exception as exc:
                    print(f"auto click failed: {exc!r}")
                    log.write("auto_click_error", id=ctx.id, error=repr(exc))

        return handle

    def on_packet(ctx: MitmConnectionContext) -> None:
        if not ctx.last_packets:
            return
        packet = ctx.last_packets[-1]
        log.write(
            "packet",
            id=ctx.id,
            direction=packet.direction.value,
            state=packet.state.value,
            packet_id=packet.packet_id,
            name=packet.name,
            payload_length=packet.payload_length,
            raw_frame_length=packet.raw_frame_length,
            modified=packet.modified,
            forwarded=packet.forwarded,
        )
        if args.debug_packets or packet.name in INTERESTING_PACKET_NAMES:
            print(
                f"packet #{ctx.id}: {packet.direction.value} {packet.state.value} "
                f"0x{packet.packet_id:02x} {packet.name} payload={packet.payload_length} "
                f"raw={packet.raw_frame_length} modified={packet.modified} forwarded={packet.forwarded}"
            )

    def on_closed(ctx: MitmConnectionContext) -> None:
        print(
            f"closed #{ctx.id}: c2s={ctx.packets_from_client} s2c={ctx.packets_from_server} "
            f"bytes={ctx.bytes_from_client}/{ctx.bytes_from_server}"
        )
        log.write(
            "closed",
            id=ctx.id,
            packets_from_client=ctx.packets_from_client,
            packets_from_server=ctx.packets_from_server,
            bytes_from_client=ctx.bytes_from_client,
            bytes_from_server=ctx.bytes_from_server,
            error=repr(ctx.error) if ctx.error is not None else None,
            last_packets=[
                {
                    "direction": packet.direction.value,
                    "state": packet.state.value,
                    "packet_id": packet.packet_id,
                    "name": packet.name,
                    "payload_length": packet.payload_length,
                    "raw_frame_length": packet.raw_frame_length,
                    "modified": packet.modified,
                    "forwarded": packet.forwarded,
                }
                for packet in ctx.last_packets[-20:]
            ],
        )

    proxy.on_event("connected", on_connected)
    proxy.on_event("play_ready", on_play_ready)
    proxy.on_event("transfer", on_transfer)
    proxy.on_event("server_switch", on_server_switch)
    proxy.on_event("window_opened", on_window_event("window_opened"))
    proxy.on_event("window_items", on_window_event("window_items"))
    proxy.on_event("slot_updated", on_window_event("slot_updated"))
    proxy.on_event("window_closed", on_window_event("window_closed"))
    proxy.on_event("packet", on_packet)
    proxy.on_event("closed", on_closed)
    proxy.on_event("error", lambda ctx: print(f"error #{ctx.id}: {ctx.error!r}") or log.write("error", id=ctx.id, error=repr(ctx.error)))

    print(
        f"MITM listening on {args.listen_host}:{args.listen_port}; "
        f"remote={args.remote_host}:{args.remote_port}; log={args.log_file}"
    )
    print("Point the Minecraft client at 127.0.0.1:25565, then use the UI that should transfer.")
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        proxy.stop()


def run_transparent(args: argparse.Namespace, log: JsonlLogger) -> None:
    proxy = MinecraftProxy(
        listen_host=args.listen_host,
        listen_port=args.listen_port,
        remote_host=args.remote_host,
        remote_port=args.remote_port,
        use_srv=args.use_srv,
    )

    def log_bytes(direction: str):
        def handle(data: bytes, ctx: ProxyConnectionContext) -> bytes:
            preview = data[: args.preview_bytes].hex(" ")
            print(f"bytes #{ctx.id}: {direction} len={len(data)} preview={preview}")
            log.write(
                "bytes",
                id=ctx.id,
                direction=direction,
                length=len(data),
                preview_hex=preview,
                client=ctx.client_address,
                remote=ctx.remote_address,
            )
            return data

        return handle

    proxy.on_client_bytes(log_bytes("client_to_server"))
    proxy.on_server_bytes(log_bytes("server_to_client"))
    proxy.on_event("connected", lambda ctx: print(f"connected #{ctx.id}: client={ctx.client_address} remote={ctx.remote_address}") or log.write("connected", id=ctx.id, client=ctx.client_address, remote=ctx.remote_address))
    proxy.on_event("closed", lambda ctx: print(f"closed #{ctx.id}: bytes={ctx.bytes_from_client}/{ctx.bytes_from_server}") or log.write("closed", id=ctx.id, bytes_from_client=ctx.bytes_from_client, bytes_from_server=ctx.bytes_from_server))
    proxy.on_event("error", lambda ctx: print(f"error #{ctx.id}: {ctx.error!r}") or log.write("error", id=ctx.id, error=repr(ctx.error)))

    print(
        f"Transparent proxy listening on {args.listen_host}:{args.listen_port}; "
        f"remote={args.remote_host}:{args.remote_port}; log={args.log_file}"
    )
    print("Transparent mode captures raw encrypted bytes only; use MITM mode for decoded packet names.")
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        proxy.stop()


if __name__ == "__main__":
    main()
