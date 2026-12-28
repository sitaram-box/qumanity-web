"""Place names spelled word by word (Hindi place names fix, owner 28 Dec 2026).

Hindi place names were spelled letter by letter from English ("Rohini Sector 24" showed as
"रोहिनि सेक्तोर 24"). location_i18n_core now builds each name from a word list
(static/data/place_words/hi.tsv.gz, see scripts/build_place_words.py). This removes the cached
source='machine' Hindi names once, so they are remade from the list the next time each place is
shown. Hand-checked ('manual') and official rows, and curated names, are never touched.
"""
from __future__ import annotations


def run(conn) -> None:
    import location_i18n_core as L
    L.ensure_tables(conn)
    n = L.clear_machine_names(conn, "hi")
    print(f"    hi: {n} cached machine place name(s) cleared, remade on demand from the word list.")
