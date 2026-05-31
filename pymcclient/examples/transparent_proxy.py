from __future__ import annotations

import argparse

from pymcclient import MinecraftProxy


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a transparent Minecraft TCP proxy.")
    parser.add_argument("remote_host", help="Real Minecraft server host")
    parser.add_argument("--remote-port", type=int, default=25565)
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=25566)
    args = parser.parse_args()

    proxy = MinecraftProxy(
        listen_host=args.listen_host,
        listen_port=args.listen_port,
        remote_host=args.remote_host,
        remote_port=args.remote_port,
    )

    proxy.on_event(
        "connected",
        lambda ctx: print(f"connected #{ctx.id}: {ctx.client_address} -> {ctx.remote_address}"),
    )
    proxy.on_event(
        "closed",
        lambda ctx: print(
            f"closed #{ctx.id}: client_bytes={ctx.bytes_from_client} "
            f"server_bytes={ctx.bytes_from_server}"
        ),
    )
    proxy.on_event("error", lambda ctx: print(f"error #{ctx.id}: {ctx.error!r}"))

    print(
        f"Listening on {args.listen_host}:{args.listen_port}; "
        f"forwarding to {args.remote_host}:{args.remote_port}"
    )
    print("Point the official Minecraft client at the local listen address.")
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        proxy.stop()


if __name__ == "__main__":
    main()
