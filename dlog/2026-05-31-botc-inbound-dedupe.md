# 2026-05-31 BotC Inbound Command Deduplication

Added a short cross-packet dedupe window for inbound chat commands.

## Problem

Some servers can surface the same chat command through multiple packets/events,
so BotC may enqueue the same command more than once. For AI commands this can
cause multiple DeepSeek requests and repeated replies.

## Change

- Added `RECENT_INBOUND_COMMAND_SECONDS = 2.0`.
- Added `_recent_inbound_commands` tracking to `BotC`.
- Commands are now deduped by `(prefix, kind, sender, message)` across packets
  before being routed to owner actions, root actions, or the AI queue.
- Long-message truncation is also treated as duplicate when the same sender/kind
  sends a prefix-compatible command within the short dedupe window.
- Existing same-packet duplicate/truncated-command filters remain unchanged.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "duplicate or reply_worker or direct_mode or console"
# 13 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 229 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.

## Follow-up Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "duplicate or recent_inbound"
# 4 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 230 passed, 1 pytest cache warning outside workspace
```
