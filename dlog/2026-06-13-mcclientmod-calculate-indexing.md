# 2026-06-13 mcclientmod Calculate Python-Style Indexing

Added Python-style bracket indexing to `/calculate` expressions.

## Behavior

- `list[index]` returns an item from a list.
- `string[index]` returns a one-character string.
- Negative indexes count from the end, Python-style.
- Out-of-range indexes return `null`.
- Indexing can be chained with dot properties and function calls.

Examples:

```text
/calculate players[0].name
/calculate players[-1].distance
/calculate crystals[0].pos
/calculate regex_split("a,b,c", ",")[1]
/calculate nearest_player.name[0]
```

`nth(list, index)` now uses the same negative-index behavior for consistency.

## Implementation Notes

- Added `parsePostfix(...)` in `CalculateQueryEngine.Parser` so `.` property
  access and `[]` indexing are both parsed as postfix operators.
- Parenthesized expressions, strings, numbers, variables, and function results
  all support postfix parsing.
- `[]` only supports list/string values. `null[index]` returns `null`; other
  values produce a clear query error.
- Updated `helpText()` so the in-game UI documents bracket indexing.

## Validation

```sh
"/Users/wuzhixiang/mccl/mcclientmod/mcclient/gradlew" \
  -p "/Users/wuzhixiang/mccl/mcclientmod/mcclient" compileClientJava --no-daemon
```

Result:

- `BUILD SUCCESSFUL in 5s`
- IDE diagnostics clean for `CalculateQueryEngine.java`.
