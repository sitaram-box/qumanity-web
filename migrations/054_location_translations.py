"""Lazy location-name translation (2026-11-30): adds location_translations and loads the
hand-seeded rows (India's 34 mapped states + the 10 country names) from
static/data/location_translations_seed.json. Re-running seed() is harmless (INSERT OR REPLACE) --
see location_i18n_core.py and scripts/seed_location_translations.py.
"""
from __future__ import annotations


def run(conn) -> None:
    import location_i18n_core
    location_i18n_core.ensure_tables(conn)

    from scripts.seed_location_translations import seed
    count = seed(conn)
    print(f"    location_translations ready; {count} hand-seeded row(s) loaded.")
