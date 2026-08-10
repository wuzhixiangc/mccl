# 2026-05-31 mcclientmod /bot no-SRV

Fixed the same SRV lookup issue for mcclientmod `/bot`.

## Problem

The Fabric `/bot` path starts `BotPythonBridge`, which creates a pymcclient
`MinecraftClient(host, port)`. Against `lblt.xyz`, pymcclient's SRV parser can
fail before connecting:

```text
pymcclient 错误: OSError Truncated DNS name
```

## Initial Change

- Updated `BotPythonBridge` embedded Python to construct
  `MinecraftClient(host, port, use_srv=False)`.

This mirrors BotC's `--no-srv` behavior and connects directly to the configured
host/port.

## Follow-up Change

Force-disabling SRV broke servers that require their SRV target. The bridge now
uses the normal `MinecraftClient(host, port)` path first. If and only if that
fails with `OSError: Truncated DNS name`, it logs a message and retries once with
`MinecraftClient(host, port, use_srv=False)`.

## Verification

```sh
cd mcclientmod/mcclient && ./gradlew compileJava
# BUILD SUCCESSFUL
```
