"""Place names in every language, from villages to Earth (owner 28 Dec 2026).

After Hindi (migration 086), every other language now spells place names word by word from its
own word list (static/data/place_words/<lang>.tsv.gz): Odia, Marathi, Bengali, Assamese, Gujarati,
Punjabi, Telugu, Tamil, Kannada, Malayalam and Urdu. Urdu had no machine names before; it now gets
them where its list has every word of a name. The Hindi list also changed (a few words fixed).

This removes each language's cached source='machine' names once, so they are remade from the
lists the next time each place is shown. Manual (hand-checked) and official rows, and the curated
names (countries, continents, states), are never touched.

Also drops a place_words table from the main database if an earlier build left one: the word
lists live in their own file (location_i18n_core.ensure_place_words).
"""
from __future__ import annotations

LANGS = ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as")


def run(conn) -> None:
    import location_i18n_core as L
    L.ensure_tables(conn)
    conn.execute("DROP TABLE IF EXISTS place_words")
    conn.commit()
    for lang in LANGS:
        if (L.PLACE_WORDS_DIR / f"{lang}.tsv.gz").is_file():
            n = L.clear_machine_names(conn, lang)
            print(f"    {lang}: {n} cached machine place name(s) cleared, remade on demand from the word list.")
