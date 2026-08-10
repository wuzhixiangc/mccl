# pymcclient SRV fallback

## Context

Running BotC against `lblt.xyz` could fail before connecting:

```text
OSError: Truncated DNS name
```

The exception came from SRV DNS parsing in `pymcclient.srv._read_dns_name`. Since SRV resolution is only an optimization for Minecraft server addresses, malformed/truncated SRV responses should not prevent a direct connection to the requested host and port.

## Changes

- `resolve_minecraft_address` catches `OSError` from `lookup_minecraft_srv` and falls back to the original host/port.
- DNS parsing now validates truncated question, record, rdata, and label boundaries more explicitly.
- Added a regression test for truncated SRV fallback.

## Validation

- `python -m pytest pymcclient/tests/test_srv.py`
- `python -m pytest runs/botc/tests/test_chat.py -k "cli_pve or cli_direct_entry_flags or choose_menu_slot"`
- `python -m pytest pymcclient/tests`
