"""Languages of every country, and the world mother-tongue list (owner decision L1/L3, 28 Dec 2026).

Writes two things from the Unicode CLDR territory data (read through Babel, offline):
  static/data/location_languages.json  "by_country": every country of the Global timeline
                                       (static/data/global_countries.json) -> its official languages,
                                       by English name, most spoken first. The 10 Public Account
                                       countries keep their hand-made entries; "by_state" is not touched.
  static/data/languages.json           "world": every language named by_country that is not already in
                                       the "common", "indian" or "subcontinent" groups, so a member
                                       anywhere can record their real mother tongue.

A language counts for a country when CLDR marks it official (or de facto official), or when at least
a quarter of the people speak it and it is not English. Dialect codes fold into their language
(Swiss German -> German, Levantine Arabic -> Arabic). OVERRIDES below wins over CLDR.

Only needed to rebuild the files: pip install babel pycountry; python3 scripts/build_country_languages.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pycountry
from babel import Locale
from babel.languages import get_territory_language_info

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "static" / "data"
WORLD = DATA / "global_countries.json"
LANGS_FILE = DATA / "languages.json"
LOC_LANGS_FILE = DATA / "location_languages.json"

# The 10 Public Account countries (account_core.SUBCONTINENT_COUNTRY_IDS) keep their own entries.
KEEP = {"IND", "NPL", "BTN", "BGD", "MMR", "LKA", "PAK", "BLC", "AFG", "MDV"}

FOLD = {"gsw": "de", "apc": "ar", "arz": "ar", "ary": "ar", "arq": "ar", "acm": "ar", "ajp": "ar",
        "lah": "pa", "zh_Hant": "zh", "yue": "zh", "nan": "zh", "sr_Latn": "sr", "uz_Arab": "uz",
        "az_Cyrl": "az", "pa_Arab": "pa", "fil": "tl", "no": "nb"}

# Hand fixes, by ISO alpha-3 (or the sheet's own code), language codes in order.
OVERRIDES = {
    "BAL": ["bal", "ur"],          # Balochistan row in the world sheet (a province of Pakistan)
    "XKX": ["sq", "sr"],           # Kosovo has no ISO code in pycountry
    "ZAF": ["zu", "xh", "af", "en"],  # CLDR lists only English as official for South Africa
    "CAN": ["en", "fr"],
    "PHL": ["tl", "en"],
    "SGP": ["en", "zh", "ms", "ta"],
    "MYS": ["ms", "en", "zh", "ta"],
    "MUS": ["en", "fr", "hi"],
    "FJI": ["en", "fj", "hi"],
}

# English names the site already uses for these codes (languages.json), over Babel's names.
NAME_OF = {"bn": "Bengali", "dv": "Dhivehi", "or": "Odia", "prs": "Dari", "tl": "Filipino",
           "ps": "Pashto", "my": "Burmese", "si": "Sinhala", "ne": "Nepali", "pa": "Punjabi",
           "bal": "Balochi", "zh": "Chinese", "ht": "Haitian Creole", "ckb": "Kurdish (Sorani)",
           "ku": "Kurdish", "nb": "Norwegian", "ms": "Malay", "fj": "Fijian", "sw": "Swahili"}
NATIVE_OF = {"zh": "中文", "tl": "Filipino", "bal": "بلوچی", "nb": "Norsk", "fj": "Na Vosa Vakaviti",
             "pap": "Papiamentu", "ht": "Kreyòl ayisyen", "sm": "Gagana Samoa", "to": "Lea fakatonga",
             "ty": "Reo Tahiti", "mh": "Kajin M̧ajeļ", "na": "Dorerin Naoero", "tvl": "Te Ggana Tuuvalu",
             "gil": "Taetae ni Kiribati", "pau": "Tekoi er a Belau", "bi": "Bislama", "tpi": "Tok Pisin",
             "ho": "Hiri Motu", "niu": "ko e vagahau Niuē", "rar": "Māori Kūki 'Āirani", "tkl": "Tokelau",
             "ch": "Chamoru", "sg": "Sängö", "rn": "Ikirundi", "ss": "siSwati", "st": "Sesotho",
             "tn": "Setswana", "ny": "Chichewa", "kg": "Kikongo", "ln": "Lingála", "ti": "ትግርኛ",
             "crs": "Kreol seselwa", "mfe": "Kreol morisien", "lb": "Lëtzebuergesch", "rm": "Rumantsch",
             "ga": "Gaeilge", "mt": "Malti", "gv": "Gaelg", "gn": "Avañe'ẽ", "ay": "Aymar aru",
             "qu": "Runasimi", "id": "Bahasa Indonesia", "ms": "Bahasa Melayu", "kl": "Kalaallisut", "fo": "Føroyskt", "srn": "Sranan Tongo"}


def code_of(raw: str) -> str:
    return FOLD.get(raw, FOLD.get(raw.split("_")[0], raw.split("_")[0]))


def cldr_languages(alpha2: str) -> list[str]:
    info = get_territory_language_info(alpha2)
    out = []
    for raw, v in sorted(info.items(), key=lambda kv: -kv[1]["population_percent"]):
        code = code_of(raw)
        official = v.get("official_status") in ("official", "de_facto_official")
        if official or (v["population_percent"] >= 25 and code != "en"):
            if code not in out:
                out.append(code)
    return out


def names(code: str) -> tuple[str, str]:
    try:
        loc = Locale.parse(code)
        en = loc.get_display_name("en")
        native = loc.get_display_name(code) or en
    except Exception:  # Babel has no locale data for some small languages
        en, native = code, code
    en = NAME_OF.get(code, en)
    native = NATIVE_OF.get(code, native)
    if native and native[0].islower() and ord(native[0]) < 0x0530:   # Latin, Greek, Cyrillic only
        native = native[0].upper() + native[1:]
    return en, native


def main() -> int:
    world = json.loads(WORLD.read_text(encoding="utf-8"))
    langs = json.loads(LANGS_FILE.read_text(encoding="utf-8"))
    loc = json.loads(LOC_LANGS_FILE.read_text(encoding="utf-8"))
    known = {l["code"]: l for g in ("common", "indian", "subcontinent") for l in langs[g]}

    by_country, used, missing = {}, {}, []
    for cont in world["continents"]:
        for co in cont["countries"]:
            a3 = co["code"]
            if a3 in KEEP and a3 in loc["by_country"]:
                by_country[a3] = loc["by_country"][a3]
                continue
            if a3 in OVERRIDES:
                codes = OVERRIDES[a3]
            else:
                pc = pycountry.countries.get(alpha_3=a3)
                if not pc:
                    missing.append(a3)
                    continue
                codes = cldr_languages(pc.alpha_2) or ["en"]
            row = []
            for code in codes[:5]:
                if code in known:
                    name = known[code]["name"]
                else:
                    en, native = names(code)
                    if en == code:          # no name anywhere: leave it out rather than show a code
                        continue
                    used[code] = {"name": en, "native": native, "code": code}
                    name = en
                if name not in row:
                    row.append(name)
            by_country[a3] = row or ["English"]
    if missing:
        print("no ISO code and no override:", ", ".join(missing), file=sys.stderr)
        return 1

    # A world language keeps its "screens" value (set by hand once its catalogue is approved).
    screens = {l["code"]: l["screens"] for l in langs.get("world", []) if l.get("screens")}
    for code, entry in used.items():
        if code in screens:
            entry["screens"] = screens[code]
    langs["world"] = sorted(used.values(), key=lambda l: l["name"])
    labels = langs.setdefault("labels", {})
    labels["world"] = "Languages of the world"
    # "labels" stays the last key, after "world".
    langs = {k: langs[k] for k in ("common", "indian", "subcontinent", "world")} | {"labels": labels}
    loc["by_country"] = by_country
    loc["_comment"] = ("Languages of each place, most spoken first, by English name (every name must exist in "
                       "static/data/languages.json). by_state: India's states, hand-made. by_country: every "
                       "Global-timeline country, built by scripts/build_country_languages.py from Unicode CLDR "
                       "(the 10 Public Account countries hand-made). Used to suggest the mother tongue at "
                       "registration and, since 28 Dec 2026, to choose which interface languages a member is "
                       "offered (i18n_core.place_languages).")
    LANGS_FILE.write_text(json.dumps(langs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LOC_LANGS_FILE.write_text(json.dumps(loc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"by_country: {len(by_country)} countries; world group: {len(used)} languages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
