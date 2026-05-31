# BotC Movement Baseline

Use this checklist before and after movement fixes. A movement fix is not
validated by `client.position` alone because that value is updated when BotC
sends a movement packet.

## Success Signals

- Primary: an observer client sees the bot entity move toward the target.
- Secondary: `client.server_position` moves toward the target after server sync.
- Diagnostic only: `client.position` / predicted position.

## Baseline Runs

Run at least these scenarios before changing movement behavior:

1. Short flat `!goto`, within loaded chunks.
2. One-block step `!goto`.
3. One known unstable or far `!goto`, kept as a regression baseline only.

For each run, save a summary with:

- command and target
- `predicted_pos`
- `server_pos`
- observer position before and after, when an observer is available
- task state after timeout
- movement log summary, especially repeated `sent=False` or sync pauses

Existing examples live under `runs/botc/tmp/observer_goto_*` and
`runs/botc/tmp/chat_goto_far_*`.

## Completion Rule

For `goto`, the task should only be considered complete when the server-visible
position is within the stop distance. If an observer is available, prefer the
observer-visible position over server sync. Predicted position can explain what
BotC attempted, but it must not be used as proof that the server accepted the
movement.
