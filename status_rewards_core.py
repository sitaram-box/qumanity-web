"""Qoins for Status (owner-approved design, 29 Dec 2026, decision 1).

The author of a status earns Qoins for every round that closes with a positive score:
  - Top-5 at a level: top_max[level] x top_weights[rank-1], rounded to whole Qoins.
  - Positive but not Top-5: 1 + floor(score / band_divisor[level]), never less than 1 and always
    at least 1 Qoin below that level's rank-5 amount.
  - Score 0 or less, remembrance statuses, demo and test statuses: nothing is minted.

At most `village_daily_cap` Qoins a day come from Village rounds of one village. Top-5 are paid
first; score-band payments are trimmed (highest score first) when the cap would be passed.

Every amount is a qm_settings key (settings_core), so the Founder can retune them from the Back
Office. Payment goes through wallet_core.mint_qoins() only (Qoins are earned, never bought), after
a status_rewards row keyed by the round is written, so a second run of the round pays nothing.
"""
from __future__ import annotations

import settings_core

LEVELS = ("village", "tehsil", "district", "state", "zone", "country", "continent", "earth")

DEFAULTS = {
    "status.top_max": {"village": 6, "tehsil": 12, "district": 25, "state": 50, "zone": 75,
                       "country": 120, "continent": 180, "earth": 300},
    "status.top_weights": [100, 80, 60, 45, 30],   # percent of top_max for ranks 1..5
    "status.band_divisor": {"village": 5, "tehsil": 10, "district": 20, "state": 40, "zone": 60,
                            "country": 100, "continent": 150, "earth": 250},
    "status.village_daily_cap": 40,
}


def config(conn) -> dict:
    return settings_core.get_many(conn, DEFAULTS)


def _round_half_up(numerator: int, denominator: int) -> int:
    return (2 * numerator + denominator) // (2 * denominator)


def top_amount(cfg: dict, level: str, rank: int) -> int:
    """Rank 1..5 at `level`. 6 x 80% = 4.8 -> 5; 25 x 45% = 11.25 -> 11; 50 x 45% = 22.5 -> 23."""
    if not 1 <= rank <= 5:
        raise ValueError("Top-5 ranks are 1 to 5")
    return max(1, _round_half_up(cfg["status.top_max"][level] * cfg["status.top_weights"][rank - 1], 100))


def band_amount(cfg: dict, level: str, score: int) -> int:
    """A positive status outside the Top-5. 0 for a score of 0 or less."""
    if score <= 0:
        return 0
    cap = max(1, top_amount(cfg, level, 5) - 1)
    return max(1, min(cap, 1 + score // max(1, cfg["status.band_divisor"][level])))


def table(conn) -> list[dict]:
    """The whole reward table, for the Back Office settings page and the tests."""
    cfg = config(conn)
    out = []
    for level in LEVELS:
        out.append({"level": level, "top": [top_amount(cfg, level, r) for r in range(1, 6)],
                    "band_divisor": cfg["status.band_divisor"][level],
                    "band_max": max(1, top_amount(cfg, level, 5) - 1)})
    return out
