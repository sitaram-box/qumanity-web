"""Place names spelled word by word (Hindi place names fix, owner 28 Dec 2026).

Hindi place names were spelled letter by letter from English ("Rohini Sector 24" showed as
"रोहिनि सेक्तोर 24"). This loads place_words, a spelling for every word used in India's place
names, from static/data/place_words/<lang>.tsv.gz (see scripts/build_place_words.py), and then
removes the cached source='machine' names of each language it loaded, once, so that
location_i18n_core makes them again from the word list the next time each place is shown.
Hand-checked ('manual') and official rows, and curated names, are never touched. Languages with
no word file keep their cached names.
"""
from __future__ import annotations


def run(conn) -> None:
    import location_i18n_core as L
    L.ensure_tables(conn)
    for lang in sorted(L._TRANSLITERATION_SCHEMES):
        n = L.load_place_words(conn, lang)
        if not n:
            continue
        cleared = conn.execute(
            "DELETE FROM location_translations WHERE source = 'machine' AND lang_code = ?", (lang,)).rowcount
        conn.commit()
        print(f"    {lang}: {n} place words loaded; {cleared} cached machine place name(s) cleared, remade on demand.")
