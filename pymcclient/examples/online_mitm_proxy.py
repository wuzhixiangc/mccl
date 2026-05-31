from __future__ import annotations

import argparse

from pymcclient import MinecraftMitmProxy


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the decrypted/offline packet MITM proxy scaffold."
    )
    parser.add_argument("remote_host")
    parser.add_argument("--remote-port", type=int, default=25565)
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=25567)
    args = parser.parse_args()

    proxy = MinecraftMitmProxy(
        listen_host=args.listen_host,
        listen_port=args.listen_port,
        remote_host=args.remote_host,
        remote_port=args.remote_port,
    )

    proxy.on_client_packet("set_protocol", lambda event: print("client handshake", event.decoded) or event)
    proxy.on_server_packet_id(0x00, lambda event: print("server packet 0x00", event.state) or event)
    proxy.on_event("connected", lambda ctx: print(f"connected #{ctx.id}: {ctx.client_address}"))
    proxy.on_event("play_ready", lambda _ctx: proxy.chat("hello from pymcclient MITM proxy"))
    proxy.on_event("closed", lambda ctx: print(f"closed #{ctx.id}: {ctx.packets_from_client}/{ctx.packets_from_server} packets"))
    proxy.on_event("error", lambda ctx: print(f"error #{ctx.id}: {ctx.error!r}"))

    print(
        f"Listening on {args.listen_host}:{args.listen_port}; "
        f"forwarding decrypted/offline packets to {args.remote_host}:{args.remote_port}"
    )
    print("Online-mode encrypted sessions require account token wiring before play packets are visible.")
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        proxy.stop()


if __name__ == "__main__":
    main()
