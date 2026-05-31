# 2026-05-31 BotC no-SRV Startup Option

Added a BotC startup option to bypass Minecraft SRV lookup.

## Problem

Starting BotC against `lblt.xyz` failed before connecting:

```text
OSError: Truncated DNS name
```

The failure came from pymcclient's SRV resolver while reading the DNS response.

## Change

- Added `BotConfig.use_srv`.
- Added CLI flag `--no-srv`.
- Passed `use_srv` into both root and child `MinecraftClient` construction.
- Documented the option in `runs/botc/README.md`.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "cli or direct_entry_flow or run_handles or auth_flow"
# 14 passed
```

Lint checks on changed files reported no errors.
