# Chausar Game Logic (Future Build) — Design Notes, 2026-11-30

Status: **not built**. This document exists only to preserve the design so it
is not lost while Q-Play's UI is deactivated (see `docs/HANDOVER.md`, section
on Q-Play deactivation). Nothing below has a corresponding implementation yet.

## Teams

4 teams, mapped to the zodiac elements already used elsewhere in the platform
(`election_core.py`'s zodiac-sign grouping):

| Team  | Zodiac element |
|-------|-----------------|
| Fire  | Fire signs |
| Earth | Earth signs |
| Air   | Air signs |
| Water | Water signs |

## Modes

| Mode  | Players | Tokens per player |
|-------|---------|--------------------|
| Solo  | 4       | 4                  |
| Duo   | 8       | 2                  |
| Squad | 16      | 1                  |

Total tokens in play is constant across modes (16), only the player-to-token
ratio changes.

## Dice

- Traditional Chausar values: `[1, 3, 4, 6]` (not a standard 1-6 die).
- Players click 3 dice separately (not rolled as one combined action) — each
  die's result is used individually for token movement.

## Extra Turn

Any "Triple" (all three dice showing the same value, e.g. 3-3-3 or 6-6-6)
grants the player an extra turn.

## Turn Order

Fixed rotation: **Fire -> Earth -> Air -> Water**, repeating.

## Movement Rules

- A token must land on the exact square to finish (no overshoot).
- A block (two or more of a team's own tokens stacked on one square) prevents
  opposing tokens from passing that square.
- Landing on a square occupied by a single opponent token sends that token
  back to its yard (start).

## Backend (planned, not built)

- Real-time play via Flask-SocketIO (not yet a project dependency).
- New tables (not yet created, no migration exists):
  - `chausar_sessions`
  - `chausar_players`
  - `chausar_tokens`
  - `chausar_moves`

These are deliberately separate from Q-Play's existing `game_sessions`
placeholder table in `qplay_core.py` — that table is a minimal Phase-6
placeholder (`id, balak_user_id, ended_at, created_at`) used only to test the
Qoin-blessing flow, not a Chausar session store. When Chausar is actually
built, this relationship (whether `game_sessions` is reused, extended, or
superseded by `chausar_sessions`) needs a decision at that time.
