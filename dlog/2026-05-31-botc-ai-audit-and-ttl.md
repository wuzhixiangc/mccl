# 2026-05-31 BotC AI Audit and TTL

Added file-backed auditing for BotC AI command flow and stale AI reply
protection.

## Problem

BotC could appear to answer a question the user did not just send. Two likely
causes are delayed DeepSeek replies from old queued commands, and long/duplicated
chat packets being parsed more than once.

## Change

- Added `runs/botc/tmp/ai_audit.ndjson` as an append-only AI audit log.
- Logged AI command queue, worker dequeue, DeepSeek request start/done, reply
  queue, reply send, and stale drops.
- Added a 60 second TTL for AI commands:
  - stale queued commands are dropped before calling DeepSeek
  - stale replies are dropped after DeepSeek if the request took too long
- Kept the recent inbound dedupe and long-message truncation handling.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "reply_worker or stale_ai or duplicate or recent_inbound"
# 6 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 231 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.
