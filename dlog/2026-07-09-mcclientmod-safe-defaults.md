# 2026-07-09 mcclientmod Safe Defaults

Hardened mcclientmod startup and self-throw behavior after accidental activation
of movement-altering features caused server bans.

## Problem

- Gravity control started enabled even though optional gameplay features were
  expected to start disabled.
- Pressing the quick self-throw key (`Y`) called `SelfThrowManager.launch()`.
- `launch()` silently enabled self-throw when it was disabled, so the shortcut
  bypassed the user's explicit off state.
- The "立即投掷自己" settings-screen button used the same bypassing path.

## Changes

- Changed `GravityManager` to start disabled.
- Kept self-throw disabled by default and changed `launch()` to return without
  changing player velocity when the manager is disabled.
- Added a second guard at the `Y` key listener:
  - launch only when self-throw is enabled;
  - otherwise display `自投掷已关闭，快捷投掷被拦截`.
- Guarded the settings-screen launch button with the same enabled check.
- Updated the settings hint to state that `Y` works only after enabling
  self-throw.
- Audited manager-level `enabled` defaults; no other gameplay manager was found
  to start enabled.

## Safety Property

The enabled state is now enforced inside `SelfThrowManager.launch()`, not only
in the UI. Future callers cannot accidentally re-enable and launch self-throw
by calling the action method directly.

## Validation

```sh
mcclientmod/mcclient/gradlew \
  -p mcclientmod/mcclient \
  compileJava compileClientJava
```

Result:

- Gradle build completed successfully.
- IDE diagnostics were clean for the edited Java files.
