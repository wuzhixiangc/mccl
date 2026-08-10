# 2026-07-12 mcclientmod Party Broadcast Experiment

Added an opt-in, passive experiment for measuring when public party broadcasts
attract the most players.

## Design

- The experiment never sends party advertisements, invitations, or other chat
  messages.
- It only observes incoming chat after the user enables it.
- A session starts when chat matches a public-party broadcast such as:

  ```text
  (1/32) WMYQAN is hosting a public party! [✔ Join]
  ```

- During the configured window it records:
  - unique players joining;
  - leave events;
  - net growth;
  - initial/capacity values;
  - seconds elapsed since the broadcast;
  - local hour and minute of day.
- System, disguised, and player-chat packet paths all feed the same parser.

## Commands

- `/partyexp on` — enable passive collection.
- `/partyexp off` — disable collection and clear the active in-memory session.
- `/partyexp status` — show the current session and event counts.
- `/partyexp summary` — rank broadcast hours by average joins and net growth,
  and show the best individual broadcast.
- `/partyexp window <seconds>` — set the post-broadcast collection window
  between 30 and 1800 seconds; default is 180 seconds.
- `/partyexp clear` — delete collected experiment data.

The experiment is disabled by default. Its state and active join count are also
shown in the mcclient HUD.

## Storage

Events are appended as CSV to:

```text
config/mcclient/party_broadcast_events.csv
```

The event rows include a session id so repeated broadcasts can be analyzed
independently. Join counts in summaries are deduplicated by player name within
each session.

## Validation

```sh
mcclientmod/mcclient/gradlew \
  -p mcclientmod/mcclient \
  compileJava compileClientJava
```

Result:

- `compileJava` and `compileClientJava` completed successfully.
- IDE diagnostics were clean for the manager, chat mixin, and command/HUD
  integration.
