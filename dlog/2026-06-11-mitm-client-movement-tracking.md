# 2026-06-11 MITM Client Movement Tracking Fix

## Bug

`MinecraftMitmProxy` only updated `MitmActiveSession.position` / `rotation`
from two sources:

- proxy-injected actions (`move()`, `move_and_look()`, ...), and
- clientbound `PlayPosition` teleports.

Client→server PLAY packets were forwarded without state tracking
(`_forward_once` only called `_handle_server_packet` for the
server→client direction). So when a real client (or BotC running through
the proxy) walked normally with serverbound `position` / `position_look` /
`look` packets, the MITM session cache went stale.

This became an actual correctness bug after the 2026-06-02/03 relative-flag
work: `_resolve_play_position()` now resolves clientbound `PlayPosition`
relative X/Y/Z/yaw/pitch flags against `session.position` /
`session.rotation`. With a stale session position, any relative teleport
arriving after the player had moved resolved to a wrong absolute position,
and proxy-injected `move()` / `use_item()` also used the stale rotation.

## Fix

`pymcclient/src/pymcclient/mitm.py`:

- Added `_handle_client_packet()`, called from `_forward_once` for the
  CLIENT_TO_SERVER direction in PLAY state, mirroring
  `_handle_server_packet`.
- It decodes serverbound `position` (x/y/z f64 + flags u8),
  `position_look` (x/y/z f64 + yaw/pitch f32 + flags u8),
  `look` (yaw/pitch f32 + flags u8), and `flying` (flags u8) payloads with
  `BufferReader`, then updates `session.position`, `session.rotation`,
  `session.on_ground`, and `session.has_horizontal_collision`.
- Packet ids are resolved from the registry by name
  (`position`/`position_look`/`look`/`flying`, PLAY TO_SERVER) and cached,
  instead of hardcoding 0x1D-0x20.
- Decode failures leave session state untouched (values are read fully
  before assignment).

## Tests

`pymcclient/tests/test_mitm_client_actions.py`:

- `test_mitm_client_movement_packets_update_session_state`: serverbound
  `position_look`, `position`, and `look` frames update session
  position/rotation/flags through `_handle_client_packet`.
- `test_mitm_relative_teleport_resolves_against_latest_client_movement`:
  a client `position_look` move followed by a relative clientbound
  `PlayPosition` resolves against the moved position, not the stale one.

## Validation

```sh
PYTHONPATH="pymcclient/src" python -m pytest pymcclient/tests/test_mitm_client_actions.py -q
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
```

Result: focused MITM tests `19 passed`; full pymcclient + BotC suites
`276 passed`. Linter diagnostics clean for edited files.

## Other findings (not changed)

- `runs/botc/src/botc/minecraft.py` `_astar_waypoint` diagonal centering:
  `center_moves_toward_waypoint` is computed against the final `target`
  direction, not the waypoint direction; also unused `sy`/`ty` locals at
  lines ~1117/~1176. Left alone pending live movement evidence, per the
  memory-note warnings about regressing tuned movement code.
- `runs/botc/tmp/dashca_audit.ndjson` (Jun 8 run) shows DashCA spinning
  `action_selected reason=no_target` ~5x/s for ~70 minutes after the target
  was lost, with a frozen client position. That log predates the 06-08
  DashCA fixes; worth rechecking live before changing controller stop
  behavior.
