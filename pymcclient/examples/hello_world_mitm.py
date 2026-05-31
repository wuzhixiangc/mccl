from __future__ import annotations

import argparse
import threading
import time

from pymcclient import MinecraftMitmProxy, MitmConnectionContext


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MITM proxy that sends 'hello world' every 2 seconds after play_ready."
    )
    parser.add_argument("--remote-host", default="43.136.122.67")
    parser.add_argument("--remote-port", type=int, default=25565)
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=25565)
    parser.add_argument("--public-host", default=None)
    parser.add_argument("--public-port", type=int, default=None)
    parser.add_argument("--message", default="hello world")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--debug-packets", action="store_true")
    args = parser.parse_args()

    proxy = MinecraftMitmProxy(
        listen_host=args.listen_host,
        listen_port=args.listen_port,
        remote_host=args.remote_host,
        remote_port=args.remote_port,
        public_host=args.public_host,
        public_port=args.public_port,
    )
    stop_events: dict[int, threading.Event] = {}
    started_loops: set[int] = set()

    def start_chat_loop(ctx: MitmConnectionContext) -> None:
        if ctx.id in started_loops:
            return
        started_loops.add(ctx.id)
        stop_event = threading.Event()
        stop_events[ctx.id] = stop_event

        def send_loop() -> None:
            while not stop_event.wait(args.interval):
                try:
                    proxy.chat(args.message)
                    print(f"sent to #{ctx.id}: {args.message}")
                except RuntimeError as exc:
                    print(f"chat loop stopped for #{ctx.id}: {exc}")
                    return

        print(f"play ready #{ctx.id}; sending {args.message!r} every {args.interval}s")
        threading.Thread(target=send_loop, name=f"mitm-chat-loop-{ctx.id}", daemon=True).start()

    def on_closed(ctx: MitmConnectionContext) -> None:
        stop_event = stop_events.pop(ctx.id, None)
        if stop_event is not None:
            stop_event.set()
        started_loops.discard(ctx.id)
        print(f"closed #{ctx.id}: {ctx.packets_from_client}/{ctx.packets_from_server} packets")
        if ctx.last_packets:
            print(f"last packets for #{ctx.id}:")
            for packet in ctx.last_packets[-12:]:
                print(
                    f"  {packet.direction.value} {packet.state.value} "
                    f"0x{packet.packet_id:02x} {packet.name} "
                    f"payload={packet.payload_length} raw={packet.raw_frame_length} "
                    f"modified={packet.modified} forwarded={packet.forwarded}"
                )

    def on_transfer(ctx: MitmConnectionContext) -> None:
        print(
            f"transfer #{ctx.id}: {ctx.transfer_target} "
            f"via {ctx.transfer_public_address}"
        )

    def on_packet(ctx: MitmConnectionContext) -> None:
        if not ctx.last_packets:
            return
        packet = ctx.last_packets[-1]
        if (
            packet.direction.value == "server_to_client"
            and packet.state.value == "play"
            and packet.name in {"map_chunk", "map_chunk_decode_error"}
        ):
            start_chat_loop(ctx)
        if args.debug_packets:
            print(
                f"packet #{ctx.id}: {packet.direction.value} {packet.state.value} "
                f"0x{packet.packet_id:02x} {packet.name} "
                f"payload={packet.payload_length} raw={packet.raw_frame_length} "
                f"modified={packet.modified} forwarded={packet.forwarded}"
            )

    proxy.on_event("connected", lambda ctx: print(f"connected #{ctx.id}: {ctx.client_address}"))
    proxy.on_event("play_ready", lambda ctx: print(f"play ready #{ctx.id}; waiting for terrain before chatting"))
    proxy.on_event("transfer", on_transfer)
    proxy.on_event("closed", on_closed)
    proxy.on_event("error", lambda ctx: print(f"error #{ctx.id}: {ctx.error!r}"))
    proxy.on_event("packet", on_packet)

    print(
        f"Listening on {args.listen_host}:{args.listen_port}; "
        f"forwarding to {args.remote_host}:{args.remote_port}"
    )
    print("Point the Minecraft client at the local listen address.")
    print("Packet injection requires a decoded MITM play session; transparent online encryption is not enough.")
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        proxy.stop()
        for stop_event in stop_events.values():
            stop_event.set()
        time.sleep(0.1)


if __name__ == "__main__":
    main()
