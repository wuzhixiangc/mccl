# BotC pve entry point

## Context

BotC's default `lblt` entry flow logs in, opens the server selector UI, and clicks the middle slot (`13`). A separate PVE entry point is needed for flows where the server UI should select the last available menu item instead.

## Changes

- Added a `pve` console script entry point in `runs/botc/pyproject.toml`.
- Added `--entry-flow pve` to the CLI choices.
- `pve` defaults to `MENU_SLOT_LAST`, while `lblt` keeps the middle slot default.
- `choose_menu_slot` now supports `MENU_SLOT_LAST` by selecting the highest non-empty parsed menu slot, with fallbacks for partially parsed menus.
- Explicit `--menu-slot` still overrides the pve default.
- Documented the PVE entry flow in `runs/botc/README.md`.

## Validation

- `python -m pytest runs/botc/tests/test_chat.py -k "cli_pve or cli_direct_entry_flags or choose_menu_slot"`
- `python -m pytest runs/botc/tests`
