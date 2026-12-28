#!/usr/bin/env python3
"""Writes static/data/world_country_names_i18n.json: the names of the world's countries (every
O_<continent>_<ISO3> id in static/data/global_countries.json) in the 12 Indian languages.

Source: the Unicode CLDR country names (as shipped in the Babel library; CLDR is free under the
Unicode licence), which are the names each language's own speakers and publishers use. A few
are changed below to the everyday word (e.g. Hindi अमेरिका, not संयुक्त राज्य), and "Congo -
Kinshasa" style names become "Congo (Kinshasa)". The result is a plain JSON file, so the site
itself does not need Babel; run this only to rebuild it (needs `pip install babel pycountry`),
then run scripts/build_location_names_i18n.py, which merges it into location_names_i18n.json.

    python3 scripts/build_world_country_names.py
"""
import json
import re
from pathlib import Path

import pycountry
from babel import Locale

BASE_DIR = Path(__file__).resolve().parent.parent
LANGS = ["hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"]

# ids whose last part is not an ISO 3166 alpha-3 code
SPECIAL = {"O_EU_XKX": "XK", "O_NA_BES-2": "BQ"}

# the everyday word, where CLDR gives the formal or a long name (28 Dec 2026)
EVERYDAY = {
    "US": {"hi": "अमेरिका", "mr": "अमेरिका", "te": "అమెరికా", "gu": "અમેરિકા", "kn": "ಅಮೆರಿಕ", "or": "ଆମେରିକା",
           "ml": "അമേരിക്ക", "pa": "ਅਮਰੀਕਾ", "ur": "امریکہ"},
    "GB": {"hi": "ब्रिटेन", "mr": "ब्रिटन", "te": "బ్రిటన్", "ta": "பிரிட்டன்", "gu": "બ્રિટન", "kn": "ಬ್ರಿಟನ್",
           "ml": "ബ്രിട്ടൻ", "pa": "ਬਰਤਾਨੀਆ"},
    "PS": {"hi": "फ़िलिस्तीन", "bn": "ফিলিস্তিন", "ur": "فلسطین", "mr": "पॅलेस्टाईन", "te": "పాలస్తీనా",
           "ta": "பாலஸ்தீனம்", "gu": "પેલેસ્ટાઇન", "kn": "ಪ್ಯಾಲೆಸ್ಟೈನ್", "or": "ପାଲେଷ୍ଟାଇନ", "ml": "പലസ്തീൻ",
           "pa": "ਫ਼ਲਸਤੀਨ", "as": "ফিলিস্তিন"},
    "TR": {"hi": "तुर्की"},
}
# Bonaire and "Bonaire, Saba" are two ids for parts of one CLDR region (Caribbean Netherlands)
BY_ID = {
    "O_NA_BES": {"hi": "बोनेयर"},
    "O_NA_BES-2": {"hi": "बोनेयर, साबा"},
}


def ids():
    found = {}

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("id"), str) and isinstance(x.get("name"), str):
                found[x["id"]] = x["name"]
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(json.loads((BASE_DIR / "static" / "data" / "global_countries.json").read_text(encoding="utf-8")))
    return found


def main():
    locs = {lang: Locale.parse(lang) for lang in LANGS}
    out = {lang: {} for lang in LANGS}
    for loc_id in sorted(ids()):
        if loc_id.count("_") != 2:
            continue                      # Earth and the continents are in build_location_names_i18n.py
        a2 = SPECIAL.get(loc_id)
        if not a2:
            c = pycountry.countries.get(alpha_3=loc_id.split("_")[2])
            if not c:
                continue                  # Balochistan: kept by hand in build_location_names_i18n.py
            a2 = c.alpha_2
        for lang in LANGS:
            name = locs[lang].territories[a2].strip("\u200c\u200d ")
            if a2 in ("CD", "CG"):
                name = re.sub(r"\s*[-–]\s*", " (", name.replace("(", "").replace(")", ""), count=1) + ")" \
                    if re.search(r"[-–]", name) else name
            name = EVERYDAY.get(a2, {}).get(lang, name)
            name = BY_ID.get(loc_id, {}).get(lang, name)
            out[lang][loc_id] = name
    dest = BASE_DIR / "static" / "data" / "world_country_names_i18n.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {dest} -- {len(LANGS)} languages x {len(out[LANGS[0]])} countries")


if __name__ == "__main__":
    main()
