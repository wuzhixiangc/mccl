# 2026-08-09 BotC Ownerless Service Tokens

## Scope

- User tokens may now omit `owner` while remaining bound to one Minecraft
  username and password.
- Ownerless tokens support both normal aircoin billing and unlimited billing.
- Children created by ownerless tokens are marked API-only. In-game owner
  commands, operator `!ctrl_bot`, squads, root structure commands, and the
  interactive terminal cannot control them.
- Ownerless tokens cannot call root chat or root tell. They can use their
  token-bound child, status, and structure HTTP/MCP APIs.
- Ownerless API children are isolated from existing operator-only bots even
  though both have an empty owner.
- Ledger entries identify ownerless operations by child username instead of an
  empty actor, and the local dashboard labels ownerless service-token mode.

## Structured State and Structures

- Added `POST /api/child/snapshot` for bounded structured protocol state:
  position/rotation/health, protocol state, online players, inventory and open
  containers, entities, and loaded chunk coordinates.
- Raw packet history and raw item bytes are intentionally excluded.
- Detailed selected-chunk data remains available through
  `/api/child/map_chunk`.
- Added child structure load/status/stop HTTP routes and matching MCP tools.
- MCP token provisioning now accepts an omitted `--owner`.

## Validation

```sh
PYTHONPATH="pymcclient/src:runs/botc/src:runs/botc" \
  python -m pytest runs/botc/tests -q
```

Result: `259 passed`.

## 2026-08-10 Token CRUD Follow-up

- Added admin HTTP list/get/revoke endpoints for token metadata.
- Added `scripts/botc_tokens.py` with create/list/get/update/delete commands.
- Token delete is a soft revoke (`active=0`) that preserves balance, ledger,
  structures, and audit data. Updating with the same raw token reactivates it.
- List/get responses never expose raw tokens or Minecraft login passwords.

Validation:

```sh
PYTHONPATH="pymcclient/src:runs/botc/src:runs/botc" \
  python -m pytest runs/botc/tests -q
```

Result: `261 passed`.

## 2026-08-10 MCP JSON5 Configuration Follow-up

- Added a validated `mcp` section to `botc.json5` and
  `botc.example.json5`.
- `botc_mcp.py serve --config botc.json5` now reads its HTTP backend, user
  token, timeout, transport, bind address, port, allowed hosts, and allowed
  origins from that section.
- Added repeatable `--allowed-host` and `--allowed-origin` overrides and MCP
  SDK transport-security wiring.
- MCP remains a separately launched process; the main BotC process only
  validates and ignores the `mcp` section.

Validation: full BotC suite `262 passed`; edited-file diagnostics and
whitespace checks were clean.
