# K extended attack performance fix

## Context

The K/AimAssist extended attack added 12-block blink attacks. In high-entity scenes it could stutter because target selection scanned many living entities every tick, and failed blink planning retried multiple A* searches every tick.

## Changes

- Cached the selected target for 2 ticks when it remains valid.
- Added cheap entity filters before expensive prediction and angle scoring.
- Limited full scoring to a bounded number of nearby valid entities.
- Reduced blink attack candidates from 64 shuffled points to 16 deterministic, near-first points.
- Reduced per-plan A* attempts to 6 candidates.
- Added an 8-tick cooldown after a failed blink plan for the same target.
- Kept wall collision sampling for blink movement, but only checks entity collision at the movement packet endpoint.

## Validation

- `ReadLints` on `AimAssistManager.java`
- `./gradlew compileClientJava`
