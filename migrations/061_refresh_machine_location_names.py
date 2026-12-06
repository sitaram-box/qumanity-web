"""Location names, localization plan Step 5 (2026-12-06). The machine transliterations cached in
location_translations before this step were made by the old one-name-at-a-time helper, which wrote
digits in the language's own script (owner decision D5 wants 0-9) and read English spelling
letter by letter ("Cuttack" came out as "chuttachk"). Those rows are only a cache: this removes
the source='machine' rows once, and location_i18n_core.translate_many() makes them again, with the
improved transliteration, the next time each place is shown. Hand-checked ('manual') and official
rows are never touched.
"""
from __future__ import annotations


def run(conn) -> None:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'location_translations'").fetchone():
        print("    no location_translations table -- nothing to refresh.")
        return
    n = conn.execute("DELETE FROM location_translations WHERE source = 'machine'").rowcount
    conn.commit()
    print(f"    {n} cached machine place name(s) cleared; they are remade on demand with the new transliteration.")
