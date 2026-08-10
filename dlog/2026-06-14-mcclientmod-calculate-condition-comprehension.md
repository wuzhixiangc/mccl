# 2026-06-14 mcclientmod Calculate Conditional And Comprehension Syntax

Added Python-like expression constructs to `/calculate`.

## Conditional Expressions

Supported syntax:

```text
<true_value> if <condition> else <false_value>
```

Examples:

```text
/calculate "low" if health < 10 else "ok"
/calculate nearest_player.name if count(players) > 0 else "none"
```

Implementation detail:

- Conditional expressions are parsed at the lowest precedence level.
- Branch evaluation is lazy: the condition is evaluated first and only the
  selected branch is evaluated. This avoids failures like evaluating `1 / 0`
  in an unselected branch.

## List Comprehensions

Supported syntax:

```text
(<value> for <name> of <list>)
(<value> for <name> of <list> if <condition>)
```

Examples:

```text
/calculate (p.name for p of players)
/calculate (p.name for p of players if p.distance < 20)
/calculate (c.pos for c of crystals)
/calculate (regex_replace(p.name, "^bot_", "") for p of players if regex_find(p.name, "^bot_"))
```

Implementation detail:

- Comprehensions are recognized inside parentheses by a top-level `for`.
- The loop variable is stored in a local scope and is only visible inside the
  comprehension's value and condition expressions.
- The source after `of` must evaluate to a list.
- Existing postfix operations still work on results, so expressions such as
  `(p.name for p of players)[0]` are valid.

## Help Text

Updated `/calculate help` and the in-game history screen help panel with:

- conditional syntax,
- comprehension syntax,
- examples.

## Files

- `mcclientmod/mcclient/src/client/java/com/mcclient/CalculateQueryEngine.java`

## Validation

```sh
"/Users/wuzhixiang/mccl/mcclientmod/mcclient/gradlew" \
  -p "/Users/wuzhixiang/mccl/mcclientmod/mcclient" compileClientJava --no-daemon
```

Result:

- `BUILD SUCCESSFUL in 5s`
- IDE diagnostics clean for `CalculateQueryEngine.java`.
