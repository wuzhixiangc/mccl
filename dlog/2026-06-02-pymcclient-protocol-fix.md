# 2026-06-02 pymcclient Protocol Fix

Implemented the pymcclient protocol fix plan for movement sync and squad entity
identity.

## Changes

- Applied `PlayPosition` relative teleport flags before updating
  `MinecraftClient.position`, `server_position`, and `rotation`.
- After `teleport_confirm`, pymcclient now sends a vanilla-style
  `position_look` packet using the resolved sync position/rotation with
  `on_ground=false`.
- Added `EntityTracker.by_entity_id()` and
  `EntityTracker.nearest_by_uuid_or_position()`.
- Updated BotC squad assignment to prefer child-local entity matches by UUID or
  nearby position/type before using a root-observed entity id.
- Added protocol and entity regression tests.

## Verification

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests/test_client_actions.py -q -k "position_sync or player_loaded or relative_flags"
# 2 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests/test_packets.py -q
# 18 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests/test_entities.py runs/botc/tests/test_chat.py -q -k "squad or entity_tracker"
# 10 passed

PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest pymcclient/tests runs/botc/tests -q
# 241 passed, 1 pytest cache warning outside workspace
```

Lint checks on changed files reported no errors.

## Runtime Follow-up

Needs real-server verification:

- short direct `goto`
- `follow_entity` to a visible mob
- `squad pve` with two child bots

Expected improvements:

- fewer bad `server_pos` jumps after sync
- fewer `target_found=false` child assignment cases
- child bots receive local entity ids when UUID/position matching succeeds
