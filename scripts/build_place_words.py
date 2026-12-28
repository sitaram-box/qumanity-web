#!/usr/bin/env python3
"""Builds static/data/place_words/<lang>.tsv.gz, the spelling of every word used in India's place
names in one interface language (Hindi place names fix, 28 Dec 2026; every language, same day).

The site reads these files at boot into a small read-only SQLite file of its own
(location_i18n_core.ensure_place_words), not into the main database. Urdu has no letter rules, so
an Urdu name is shown only when every one of its words is in ur.tsv.gz; otherwise it stays English.

Why: a place's name in Hindi used to be made by spelling its English name letter by letter
(location_i18n_core._transliterate_fallback). English spelling hides vowel length, retroflex
letters and word breaks, so "Rohini Sector 24" came out as "रोहिनि सेक्तोर 24" and "Rampur" as
"रम्पुर". The word lists made here are read instead, word by word; the letter rules stay only for
a word that is in no list (a place added later).

Input:
  1. a JSON {english word: [best spelling, next, ...]} per language, made OFFLINE with the free
     AI4Bharat IndicXlit model (MIT licence, https://github.com/AI4Bharat/IndicXlit; romanised
     Indian names to native script, trained on the Aksharantar corpus). The model is not a
     dependency of the site: it runs once on a workstation (see the end of this note).
  2. static/data/place_words/overrides.json: hand-checked words that win over the model
     (abbreviations such as No / Bk / Kh / Pt, single letters, Roman numerals, short words the model
     reads as common nouns, e.g. "puri" -> पुरी not पूरी).

Output: one "word<TAB>spelling" line per word, sorted, gzip. "=" in overrides keeps the word in
Latin letters (Roman numerals); such words are left out of the file, and the resolver keeps any
Roman numeral as it is.

    python3 scripts/build_place_words.py <lang> /path/to/model_<lang>.json   (hi bn ur mr te ta gu kn or ml pa as)

Making the model file (workstation, Python 3.10, not on the server):
    pip install ai4bharat-transliteration fairseq==0.12.2 torch==2.1.2 "numpy<2"
    then run the model over every lowercase word of the India master's district, tehsil and
    village names with beam 4, top 4 candidates, re-ranked with the model's own word-frequency
    lists (alpha 0.9), as the library's XlitEngine(rescore=True) does.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "static" / "data" / "place_words"
OVERRIDES = OUT_DIR / "overrides.json"
_WORD = re.compile(r"^[a-z]+$")


def _odia(word: str, native: str) -> str:
    """Odia spelling habits the model misses: a non-initial ଡ/ଢ between letters is written ଡ଼/ଢ଼
    (ରାୟଗଡ଼ା, ଝାରସୁଗୁଡ଼ା, ଲାଞ୍ଜିଗଡ଼), and the English ending -para of an Odisha place is ପଡ଼ା
    (Kendrapara, Nimapara)."""
    native = re.sub(r"(?<=[^\s\u0B4D])([\u0B21\u0B22])(?![\u0B3C\u0B4D])", "\\1\u0B3C", native)
    if word.endswith("para") and len(word) > 5:
        native = re.sub(r"ପ\u0B3E?ର\u0B3E?$", "ପଡ଼ା", native)
    return native


def _bengali_script(word: str, native: str) -> str:
    """Bengali and Assamese: the English ending -ore is said -or (Indore, Mysore, Nellore), but the
    model often adds a final -e (ইন্দোরে); -pore is -pur (Alipore = আলিপুর)."""
    if word.endswith("pore"):
        return re.sub(r"প[\u09CB\u09C1]?[রৰ]\u09C7?$", lambda m: "পু" + m.group(0)[-2 if m.group(0).endswith("\u09C7") else -1], native)
    if word.endswith("ore"):
        return re.sub(r"(?<=[রৰ])\u09C7$", "", native)
    return native


_LANG_FIXES = {"or": _odia, "bn": _bengali_script, "as": _bengali_script}


def build(lang: str, model_file: str) -> Path:
    with open(model_file, encoding="utf-8") as f:
        model = json.load(f)
    with open(OVERRIDES, encoding="utf-8") as f:
        ov = json.load(f)
    words = {}
    for word, cands in model.items():
        best = cands[0] if isinstance(cands, list) and cands else cands
        if isinstance(best, str) and best and _WORD.match(word) and not re.search(r"[A-Za-z0-9]", best):
            best = best.replace("\u200c", "").replace("\u200d", "")
            fix = _LANG_FIXES.get(lang)
            words[word] = fix(word, best) if fix else best
    for src in (ov.get("*", {}), ov.get(lang, {})):
        for word, spelling in src.items():
            if spelling == "=":
                words.pop(word, None)
            else:
                words[word] = spelling
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{lang}.tsv.gz"
    body = "".join(f"{w}\t{words[w]}\n" for w in sorted(words))
    with gzip.GzipFile(out, "wb", mtime=0) as f:  # mtime 0: the same input gives the same bytes
        f.write(body.encode("utf-8"))
    print(f"{lang}: {len(words)} words -> {out.relative_to(REPO_ROOT)}")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2])
