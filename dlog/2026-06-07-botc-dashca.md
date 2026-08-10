# 2026-06-07 BotC DashCA Support

Implemented the accepted BotC DashCA support plan without editing the plan
file.

## Scope

- Added a protocol-client DashCA planning module at
  `pymcclient/src/pymcclient/combat/dashca.py`.
- Added BotC `!dashca` / `!dashca_stop` command support and task-controller
  state.
- Added `!squad dashca` coordination that assigns shared enemy-player targets
  to child bots using the existing child-local entity mapping pattern.
- Added file-based DashCA audit logging at `runs/botc/tmp/dashca_audit.ndjson`.

## Design Notes

- World/entity/block recognition and cover scoring live in `pymcclient`, not in
  BotC or mcclientmod. BotC only parses commands, executes returned actions, and
  writes audit records.
- The initial DashCA controller is conservative: it prioritizes breaking nearby
  crystals, then plans crystal/anchor payloads with self-damage and cover
  scoring. Anchor payloads have a small multi-tick sequence:
  place -> charge -> detonate.
- Squad DashCA does not share per-bot phase state. The root BotC assigns target
  identities and ignore lists; each child bot runs its own DashCA controller.

## Validation

```sh
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q -k "dashca or cpvp or squad"
PYTHONPATH="pymcclient/src:runs/botc/src" python -m pytest runs/botc/tests/test_chat.py -q
PYTHONPATH="pymcclient/src" python -m pytest pymcclient/tests -q
```

Result:

- Focused DashCA/CPvP/squad tests passed: `15 passed`.
- Full BotC chat tests passed: `136 passed`.
- Full pymcclient tests passed: `122 passed`.
- IDE diagnostics were clean for edited files.

## Remaining Live Checks

- Run a single BotC bot on a local server with `!dashca target:nearest` and
  inspect `dashca_audit.ndjson` for `mode_start`, `action_selected`, and
  `action_sent`.
- Run two child bots with `!squad dashca <name> target:nearest max:2` and verify
  both children receive child-local target ids and ignore squadmate names.

## 2026-06-08 Live Movement Follow-up

Evidence from the 25568/BotC logs showed DashCA was not losing the target.
`dashca_audit.ndjson` repeatedly selected `approach_target_no_plan` and then
`no_attack_candidate` for target `lojic`, while `client_position` advanced only
slightly. The planner had no crystal/anchor candidate and stopped pressure near
the target instead of continuing to close or attacking.

Fix:

- DashCA now uses horizontal distance for no-plan pressure movement, avoiding
  target Y jitter from turning a close horizontal fight into an early stop.
- When no crystal/anchor candidate exists, DashCA keeps approaching to a tighter
  pressure distance and then attacks the target instead of returning a silent
  `no_attack_candidate`.
- BotC now lets `dashca` path steps use the default physics path, matching the
  fixed `goto` behavior for edges and down-steps.

Validation:

```sh
python -m pytest runs/botc/tests/test_chat.py -k 'dashca or physics_to_step_down'
python -m pytest runs/botc/tests/test_chat.py
```

Result:

- Focused DashCA/physics tests passed: `9 passed`.
- Full BotC chat tests passed: `139 passed`.

## 2026-06-08 mcclientmod DashCA Alignment

Follow-up testing showed BotC DashCA had drifted from mcclientmod's "DashCA"
behavior: when no crystal/anchor candidate was found, the Python planner fell
back to attacking the player. mcclientmod only falls back to melee for enclosed
targets; normal DashCA keeps searching for crystal/anchor payloads and follows
partial approach paths.

Fix:

- Removed the Python `attack_target_no_plan` fallback. No-plan DashCA now moves
  toward a partial approach position or returns `no_attack_candidate`.
- Added mcclientmod-style action-position planning: crystal and anchor block
  candidates now search for reachable stand/action positions around the
  interaction point instead of assuming the current position can place.
- Adjusted protocol-side self-damage estimation toward mcclientmod's effective
  damage behavior, since BotC does not have full server armor/exposure data.
- Fixed respawn-anchor detonation to switch to a non-glowstone hotbar item
  before right-clicking the charged anchor.

Validation:

```sh
python -m pytest runs/botc/tests/test_chat.py -k 'dashca'
python -m pytest runs/botc/tests/test_chat.py
python -m pytest pymcclient/tests
```

Result:

- Focused DashCA tests passed: `11 passed`.
- Full BotC chat tests passed: `142 passed`.
- Full pymcclient tests passed: `122 passed`.
