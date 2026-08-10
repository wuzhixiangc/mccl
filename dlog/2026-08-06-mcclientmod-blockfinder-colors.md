# mcclientmod blockfinder custom colors

`/blockfinder set` and `/blockfinder add` now accept an optional color after the
block id. Named colors and hexadecimal RGB/ARGB values are supported:

```text
/blockfinder set minecraft:diamond_ore cyan
/blockfinder add minecraft:ancient_debris #FF8800
```

Each target block type keeps its configured ARGB outline color. Commands without
a color retain the previous deterministic palette behavior, so existing command
usage remains compatible. `/blockfinder list` includes each target's current
`#RRGGBB` value. Invalid colors are rejected without changing existing targets.

Individual coordinates can also be marked independently of blockfinder:

```text
/blockmark aim red
/blockmark 10 64 -5 #00FFFF
/blockmark list
/blockmark clear aim
/blockmark clear 10 64 -5
/blockmark clear all
```

Manual markers render even when blockfinder scanning is disabled. If a manual
marker overlaps a scanned result, the manual color takes priority.

Verified with `compileClientJava` on Fabric Loom 1.15.5 / Gradle 9.3.0.
