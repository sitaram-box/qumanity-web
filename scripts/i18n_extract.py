#!/usr/bin/env python3
"""The interface-text catalog tool (localization plan Step 0, 2026-12-06).

    python3 scripts/i18n_extract.py            # add new keys, refresh English, rebuild the flat files
    python3 scripts/i18n_extract.py --check    # change nothing; exit 1 if anything is out of date
    python3 scripts/i18n_extract.py --report   # per-language counts: translated, still English, stale

Replaces scripts/build_ui_locales.py (retired: it rewrote the files from its own table and would
have dropped keys) and scripts/sync_ui_locale_keys.py (retired: it knew only future.* and search.*).

Layout
  static/locales/en/<area>.json      English master: every key, with the English the code shows.
  static/locales/<lang>/<area>.json  One file per area for each of the 12 languages. Same keys as
                                     English; a key not translated yet holds the English text.
  static/locales/<lang>.json         The old flat file per language. Since Step 2 no page reads it
                                     (static/js/qm_i18n.js loads the area files); it is still
                                     rebuilt here as the union of the area files for anything
                                     outside the site that fetched it, until it is removed. Edit
                                     the area files, never these.
  i18n/status/<lang>.json            Per key: "todo" (still English), "machine" (machine draft) or
                                     "reviewed" (checked by a native speaker), plus "en", a short
                                     hash of the English it was made from. When the English changes
                                     the hash no longer matches and --report lists the key as stale.

Where keys come from
  templates/**/*.html  data-i18n="key">English<   data-i18n-html="key">English with <b>tags</b><
                       data-i18n-attr="placeholder:key|title:key"   data-i18n-ph="key" (placeholder)
  static/js/*.js       T("key", "English"), t(...), tr(...), qmTr(...) -- the helpers the pages use
  DYNAMIC_KEYS below   keys the code builds from a variable, so no literal call names them

Rules
  - Keys are never deleted and never renamed here. A key the code no longer uses stays in the
    catalog (--report lists it) until someone removes it by hand from every file.
  - A translation is never overwritten. When the English of a key changes, the English master is
    updated; a language file that still held the old English (not translated yet) gets the new
    English, and a real translation is kept and shows as stale in --report.
  - A new key goes to the area of the files that use it, or to "common" when files of more than
    one area use it. A key already in an area stays there.
  - Only the 12 languages below exist. Do not add a language without the owner's decision.
"""
from __future__ import annotations

import glob
import hashlib
import html
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
import i18n_core  # noqa: E402  (inner_end, shared with the server's page translation)
import api_errors  # noqa: E402  (scan(): error text in the server code, area "errors")
LOCALES = BASE_DIR / "static" / "locales"
STATUS_DIR = BASE_DIR / "i18n" / "status"

# Every language with a catalogue: the 12 Indian ones, then those static/data/languages.json gives a
# "screens" value (drafts included), owner decision L4 (28 Dec 2026).
LANGS = list(i18n_core.LANGS)
AREAS = ["common", "home", "about", "auth", "register", "dash", "board", "family", "chat",
         "explore", "future", "office", "legal", "email", "errors"]
STATES = ("todo", "machine", "reviewed")

# First match wins. Paths are relative to the repository root.
AREA_RULES = [
    ("templates/partials/_support_widget.html", "common"), ("static/js/ai_support.js", "common"),
    ("templates/home.html", "home"), ("static/js/home*.js", "home"), ("static/js/scoreboard.js", "home"),
    ("templates/about.html", "about"), ("static/js/about.js", "about"),
    ("templates/founders_message.html", "about"),
    ("static/js/about_signin.js", "auth"), ("templates/forgot_pin.html", "auth"),
    ("templates/recover_id.html", "auth"),
    ("templates/register.html", "register"), ("static/js/register*.js", "register"), ("static/js/time_picker.js", "register"),
    ("templates/dashboard.html", "dash"), ("static/js/dashboard.js", "dash"),
    ("static/js/dash_extras.js", "dash"), ("static/js/getting_started.js", "dash"),
    ("static/js/welcome.js", "dash"), ("static/js/tutorial.js", "dash"), ("static/js/places_i_view.js", "dash"),
    ("static/js/board*.js", "board"), ("static/js/status*.js", "board"),
    ("static/js/family*.js", "family"),
    ("static/js/social.js", "chat"), ("templates/qmail.html", "chat"), ("static/js/qmail*.js", "chat"),
    ("static/js/search.js", "explore"), ("templates/explore.html", "explore"), ("static/js/explore.js", "explore"),
    ("templates/qmap.html", "explore"), ("static/js/qmap.js", "explore"),
    ("templates/elements.html", "explore"), ("static/js/elements-dashboard.js", "explore"),
    ("templates/kundali_view.html", "dash"), ("templates/kundali_not_found.html", "dash"), ("static/js/kundali-view.js", "dash"),
    ("templates/future.html", "future"), ("static/js/future.js", "future"),
    ("templates/office.html", "office"), ("static/js/office.js", "office"),
    ("templates/agent.html", "office"), ("static/js/agent.js", "office"),
    ("templates/admin_*.html", "office"), ("static/js/admin_*.js", "office"),
    ("templates/terms.html", "legal"), ("templates/privacy.html", "legal"), ("templates/copyright_*.html", "legal"),
    ("templates/community_rules.html", "legal"), ("templates/not_found.html", "errors"), ("templates/partials/_grievance.html", "legal"),
]
DEFAULT_AREA = "common"

# Keys the code builds from a variable, with their English (moved from sync_ui_locale_keys.py).
DYNAMIC_KEYS = {
    # Status composer (static/js/status_composer.js, 29 Dec 2026): theme, group and template names and
    # each template's starting line, looked up as T(key, English) from its lists.
    "board": {
        "status.theme.vedic_white": "Vedic white",
        "status.theme.vedic_black": "Vedic black",
        "status.theme.ocean": "Ocean",
        "status.theme.haldi": "Haldi gold",
        "status.theme.kumkum": "Kumkum",
        "status.theme.leaf": "Leaf",
        "status.theme.sunrise": "Sunrise",
        "status.theme.night": "Night sky",
        "status.theme.paper": "Paper",
        "status.theme.muted": "Remembrance",
        "status.group.wishes": "Wishes",
        "status.group.festivals": "Festivals",
        "status.group.village": "Village news",
        "status.group.help": "Help",
        "status.group.achievement": "Achievement",
        "status.group.remembrance": "Remembrance",
        "status.group.thought": "Thought",
        "status.tpl.birthday": "Birthday",
        "status.tpl.birthday.line": "Happy birthday!",
        "status.tpl.anniversary": "Wedding anniversary",
        "status.tpl.anniversary.line": "Happy anniversary!",
        "status.tpl.wedding": "Wedding",
        "status.tpl.wedding.line": "Best wishes to the couple",
        "status.tpl.new_baby": "New baby",
        "status.tpl.new_baby.line": "Welcome, little one",
        "status.tpl.get_well": "Get well soon",
        "status.tpl.get_well.line": "Get well soon",
        "status.tpl.diwali": "Diwali",
        "status.tpl.diwali.line": "Happy Diwali",
        "status.tpl.holi": "Holi",
        "status.tpl.holi.line": "Happy Holi",
        "status.tpl.eid": "Eid",
        "status.tpl.eid.line": "Eid Mubarak",
        "status.tpl.christmas": "Christmas",
        "status.tpl.christmas.line": "Merry Christmas",
        "status.tpl.gurpurab": "Gurpurab",
        "status.tpl.gurpurab.line": "Gurpurab di lakh lakh vadhaiyan",
        "status.tpl.sankranti": "Pongal and Sankranti",
        "status.tpl.sankranti.line": "Happy harvest festival",
        "status.tpl.rath_yatra": "Rath Yatra",
        "status.tpl.rath_yatra.line": "Jai Jagannath",
        "status.tpl.durga_puja": "Durga Puja",
        "status.tpl.durga_puja.line": "Shubho Durga Puja",
        "status.tpl.bihu": "Bihu",
        "status.tpl.bihu.line": "Happy Bihu",
        "status.tpl.onam": "Onam",
        "status.tpl.onam.line": "Happy Onam",
        "status.tpl.new_year": "New year",
        "status.tpl.new_year.line": "Happy new year",
        "status.tpl.meeting": "Meeting",
        "status.tpl.meeting.line": "Village meeting today at",
        "status.tpl.event": "Event",
        "status.tpl.event.line": "Come and join us",
        "status.tpl.lost_found": "Lost and found",
        "status.tpl.lost_found.line": "Lost / found:",
        "status.tpl.work_done": "Work done",
        "status.tpl.work_done.line": "Work done in our village:",
        "status.tpl.thank_you": "Thank you",
        "status.tpl.thank_you.line": "Thank you",
        "status.tpl.blood": "Blood needed",
        "status.tpl.blood.line": "Blood needed, group:",
        "status.tpl.volunteers": "Volunteers needed",
        "status.tpl.volunteers.line": "Volunteers needed for",
        "status.tpl.missing": "Missing person",
        "status.tpl.missing.line": "Please inform the council or the police",
        "status.tpl.exam": "Exam result",
        "status.tpl.exam.line": "Congratulations!",
        "status.tpl.sports": "Sports",
        "status.tpl.sports.line": "Well played!",
        "status.tpl.new_job": "New job",
        "status.tpl.new_job.line": "Congratulations on the new job",
        "status.tpl.award": "Award",
        "status.tpl.award.line": "Proud of you",
        "status.tpl.remembrance": "In memory",
        "status.tpl.remembrance.line": "Shraddhanjali",
        "status.tpl.quote": "Quote of the day",
        "status.tpl.prayer": "Prayer",
        "status.tpl.plain": "Plain text",
    },
    "register": {
        # register.js tierName(): "reg_level_" + each country's own tier name (subcontinent_states.json labels)
        "reg_level_zone": "Zone", "reg_level_state": "State", "reg_level_district": "District",
        "reg_level_tehsil": "Tehsil", "reg_level_village": "Village", "reg_level_province": "Province",
        "reg_level_local_level": "Local Level", "reg_level_ward": "Ward",
        "reg_level_dzongkhag": "Dzongkhag", "reg_level_gewog": "Gewog", "reg_level_chiwog": "Chiwog",
        "reg_level_division": "Division", "reg_level_upazila": "Upazila",
        "reg_level_state_region": "State / Region", "reg_level_township": "Township",
        "reg_level_ds_division": "DS Division", "reg_level_gn_division": "GN Division",
        "reg_level_atoll": "Atoll", "reg_level_area": "Area", "reg_level_island": "Island",
    },
    "home": {
        # home_hero_map.js: "home.fact." + the fact key api_home_stats sends, "home.zone." + zone
        "home.fact.zones": "Zones", "home.fact.states": "States & UTs", "home.fact.countries": "Countries",
        "home.fact.india_share": "Born in India", "home.fact.subcontinent_share": "From the Sub-continent",
        "home.fact.continents": "Continents", "home.fact.villages": "Villages mapped",
        "home.zone.central": "Central", "home.zone.east": "East", "home.zone.north": "North",
        "home.zone.south": "South", "home.zone.west": "West",
        # home_live_breakdown.js: "home.gender." + the gender key in the stats breakdown
        "home.gender.male": "Male", "home.gender.female": "Female", "home.gender.both": "Third gender",
    },
    "common": {
        # Element and sign names arrive in English from the server (elemental_core); any page that
        # shows them looks up "zodiac.element." / "zodiac.sign." + the lower-case name.
        "zodiac.element.fire": "Fire", "zodiac.element.earth": "Earth", "zodiac.element.air": "Air",
        "zodiac.element.water": "Water",
        "zodiac.sign.aries": "Aries", "zodiac.sign.taurus": "Taurus", "zodiac.sign.gemini": "Gemini",
        "zodiac.sign.cancer": "Cancer", "zodiac.sign.leo": "Leo", "zodiac.sign.virgo": "Virgo",
        "zodiac.sign.libra": "Libra", "zodiac.sign.scorpio": "Scorpio", "zodiac.sign.sagittarius": "Sagittarius",
        "zodiac.sign.capricorn": "Capricorn", "zodiac.sign.aquarius": "Aquarius", "zodiac.sign.pisces": "Pisces",
        # Planet (graha) names, from kundali_analyser.POINT_ORDER: "zodiac.planet." + the lower-case name
        "zodiac.planet.ascendant": "Ascendant", "zodiac.planet.sun": "Sun", "zodiac.planet.moon": "Moon",
        "zodiac.planet.mars": "Mars", "zodiac.planet.mercury": "Mercury", "zodiac.planet.jupiter": "Jupiter",
        "zodiac.planet.venus": "Venus", "zodiac.planet.saturn": "Saturn", "zodiac.planet.rahu": "Rahu",
        "zodiac.planet.ketu": "Ketu",
        # Time-box (dash_extras.js): the weekday half of timebox_core's Vaar and the lunar month
        "zodiac.weekday.sunday": "Sunday", "zodiac.weekday.monday": "Monday", "zodiac.weekday.tuesday": "Tuesday",
        "zodiac.weekday.wednesday": "Wednesday", "zodiac.weekday.thursday": "Thursday",
        "zodiac.weekday.friday": "Friday", "zodiac.weekday.saturday": "Saturday",
        "zodiac.lunar_month.chaitra": "Chaitra", "zodiac.lunar_month.vaishakha": "Vaishakha",
        "zodiac.lunar_month.jyeshtha": "Jyeshtha", "zodiac.lunar_month.ashadha": "Ashadha",
        "zodiac.lunar_month.shravana": "Shravana", "zodiac.lunar_month.bhadrapada": "Bhadrapada",
        "zodiac.lunar_month.ashwin": "Ashwin", "zodiac.lunar_month.kartika": "Kartika",
        "zodiac.lunar_month.margashirsha": "Margashirsha", "zodiac.lunar_month.pausha": "Pausha",
        "zodiac.lunar_month.magha": "Magha", "zodiac.lunar_month.phalguna": "Phalguna",
        # Nakshatras (zodiac_core.NAKSHATRA_NAMES) and moon phases / eclipses (lunar_core):
        # "zodiac.nakshatra." / "zodiac.moon_phase." + the lower-case name, spaces as _
        "zodiac.nakshatra.ashwini": "Ashwini", "zodiac.nakshatra.bharani": "Bharani", "zodiac.nakshatra.krittika": "Krittika",
        "zodiac.nakshatra.rohini": "Rohini", "zodiac.nakshatra.mrigashira": "Mrigashira", "zodiac.nakshatra.ardra": "Ardra",
        "zodiac.nakshatra.punarvasu": "Punarvasu", "zodiac.nakshatra.pushya": "Pushya", "zodiac.nakshatra.ashlesha": "Ashlesha",
        "zodiac.nakshatra.magha": "Magha", "zodiac.nakshatra.purva_phalguni": "Purva Phalguni", "zodiac.nakshatra.uttara_phalguni": "Uttara Phalguni",
        "zodiac.nakshatra.hasta": "Hasta", "zodiac.nakshatra.chitra": "Chitra", "zodiac.nakshatra.swati": "Swati",
        "zodiac.nakshatra.vishakha": "Vishakha", "zodiac.nakshatra.anuradha": "Anuradha", "zodiac.nakshatra.jyeshtha": "Jyeshtha",
        "zodiac.nakshatra.mula": "Mula", "zodiac.nakshatra.purva_ashadha": "Purva Ashadha", "zodiac.nakshatra.uttara_ashadha": "Uttara Ashadha",
        "zodiac.nakshatra.shravana": "Shravana", "zodiac.nakshatra.dhanishta": "Dhanishta", "zodiac.nakshatra.shatabhisha": "Shatabhisha",
        "zodiac.nakshatra.purva_bhadrapada": "Purva Bhadrapada", "zodiac.nakshatra.uttara_bhadrapada": "Uttara Bhadrapada", "zodiac.nakshatra.revati": "Revati",
        "zodiac.moon_phase.new_moon": "New Moon", "zodiac.moon_phase.waxing_crescent": "Waxing Crescent", "zodiac.moon_phase.first_quarter": "First Quarter",
        "zodiac.moon_phase.waxing_gibbous": "Waxing Gibbous", "zodiac.moon_phase.full_moon": "Full Moon", "zodiac.moon_phase.waning_gibbous": "Waning Gibbous",
        "zodiac.moon_phase.last_quarter": "Last Quarter", "zodiac.moon_phase.waning_crescent": "Waning Crescent", "zodiac.moon_phase.lunar_eclipse": "Lunar Eclipse",
        "zodiac.moon_phase.solar_eclipse": "Solar Eclipse",
    },
    "future": {"future.slide_of": "Slide {n} of {total}"},
    "dash": {
        # dashboard.html / dashboard.js: "dash.level." + the place level of a row, tab or heading
        "dash.level.continent": "Continent", "dash.level.country": "Country", "dash.level.zone": "Zone",
        "dash.level.state": "State", "dash.level.district": "District", "dash.level.tehsil": "Tehsil",
        "dash.level.village": "Village",
        # "dash.gender." + users.gender; "dash.age_category." + the lower-case age code (A1-A4)
        "dash.gender.male": "Male", "dash.gender.female": "Female", "dash.gender.both": "Third gender",
        "dash.age_category.a1": "Balak (Child)", "dash.age_category.a2": "Yuvak (Youth)",
        "dash.age_category.a3": "Varishth (Senior)", "dash.age_category.a4": "Vridh (Elder)",
        # "dash.religion." + users.religion_belief
        "dash.religion.hindu": "Hindu", "dash.religion.christian": "Christian", "dash.religion.muslim": "Muslim",
        "dash.religion.sikh": "Sikh", "dash.religion.buddhist": "Buddhist", "dash.religion.jain": "Jain",
        "dash.religion.other": "Other", "dash.religion.prefer_not_to_say": "Prefer not to say",
        # dash_extras.js: "dash.house_status." + kundali_analyser's house status
        "dash.house_status.strong": "Strong", "dash.house_status.weak": "Weak",
        "dash.house_status.neutral": "Neutral", "dash.house_status.empty": "Empty",
        # kundali-view.js: "dash.kundali_page.precision." + the birth location's precision (app._location_lat_lng)
        "dash.kundali_page.precision.state_centroid": "state centre",
        "dash.kundali_page.precision.continent_centroid_approx": "continent centre (rough)",
        "dash.kundali_page.precision.unknown_fallback": "default (unknown)",
        # dash_extras.js election history: "dash.party.<country>.<code>" (India only) and "Not Voted"
        "dash.party.ind.bjp": "BJP / NDA Alliance", "dash.party.ind.inc": "INC / INDIA Alliance",
        "dash.party.ind.oth": "Other", "dash.party.notvoted": "Not Voted / NOTA",
    },
    "explore": {
        "search.levels.earth": "Earth", "search.levels.continent": "Continents", "search.levels.country": "Countries",
        "search.levels.zone": "Zones", "search.levels.state": "States", "search.levels.district": "Districts",
        "search.levels.tehsil": "Tehsils", "search.levels.village": "Villages",
        "search.level.earth": "Earth", "search.level.continent": "Continent", "search.level.country": "Country",
        "search.level.zone": "Zone", "search.level.state": "State", "search.level.district": "District",
        "search.level.tehsil": "Tehsil", "search.level.village": "Village",
        "search.match.inside": "part of the name", "search.match.variant": "sounds like",
        "search.match.typo": "closest spelling",
        "search.gender.male": "Male", "search.gender.female": "Female", "search.gender.both": "Other",
        # explore.js: "explore." + the error_code /api/watch and /api/places/<id>/rating send, and
        # "explore.rating.err." + the rating block's reason (watching other places, 28 Dec 2026)
        "explore.watch.err.plan": "Choose 1, 7 or 30 days.",
        "explore.watch.err.demo": "Demo accounts cannot subscribe to places.",
        "explore.watch.err.resident": "You live here, so this Board is already yours.",
        "explore.watch.err.closed_level": "Tehsil and village boards are open only to the people who live there.",
        "explore.watch.err.abroad_district": "In another country you can subscribe to places down to State, not District.",
        "explore.watch.err.level": "This place can't be subscribed to.",
        "explore.watch.err.no_birth_link": "You can subscribe to places in another country only if you or a parent were born in that country.",
        "explore.watch.err.one_at_a_time": "You can subscribe to one place at a time. You can subscribe again when your current subscription ends.",
        "explore.watch.err.feedback_needed": "Your last subscription has ended. Rate that place (and give your Perception where asked) before you subscribe to another place.",
        "explore.watch.err.qoins": "Your wallet does not have enough Qoins for this plan.",
        "explore.rating.err.level": "Tehsils and villages are not rated.",
        "explore.rating.err.resident": "You live here, so you see the score but do not rate.",
        "explore.rating.err.watching": "You can rate this place when your subscription ends.",
        "explore.rating.err.no_access": "Subscribe to this place to rate it.",
        "explore.rating.err.demo": "Demo accounts do not rate.",
        "explore.rating.err.minor": "Rating opens at 18.",
        "explore.rating.err.new_account": "Rating opens 7 days after you join.",
        "explore.rating.err.wait": "You can change your rating once every 30 days.",
        "explore.rating.err.daily": "You have given 10 new ratings today. Try again tomorrow.",
        # explore.js: "explore.role." + the staff role /api/explore sends
        "explore.role.mentor": "Mentor", "explore.role.manager": "Manager", "explore.role.council": "Council",
    },
}

# Kinship names the Family Tree builds from the kinship path (family_kinship_i18n.KEYS): every
# relation word, join pattern and unit name a language may need.
import family_kinship_i18n  # noqa: E402
DYNAMIC_KEYS["family"] = dict(family_kinship_i18n.KEYS)

# Emails to members and visitors (email_core.KEYS); founder/Admin emails stay English.
import email_core  # noqa: E402
DYNAMIC_KEYS["email"] = dict(email_core.KEYS)

# Back Office words the server builds (sidebar, list titles) and office.js builds from values.
import office_i18n  # noqa: E402
DYNAMIC_KEYS["office"] = dict(office_i18n.KEYS)

# A key split off an older one starts from the older key's translations, so a page that showed a
# translation before the split still shows it: {new key: old key}.
SEED_FROM = {"sign_out": "logout", "private_id_label": "private_id"}

_TAG_RE = re.compile(r'<([a-zA-Z][\w-]*)\b([^>]*?)\sdata-i18n="([^"]+)"([^>]*)>')
_HTML_RE = re.compile(r'<([a-zA-Z][\w-]*)\b[^>]*\sdata-i18n-html="([^"]+)"[^>]*>')
_ATTRMAP_RE = re.compile(r'<[a-zA-Z][\w-]*\b[^>]*\sdata-i18n-attr="([^"]+)"[^>]*>')
_PH_RE = re.compile(r'<[a-zA-Z][\w-]*\b[^>]*\bdata-i18n-ph="([^"]+)"[^>]*>')
_PLACEHOLDER_RE = re.compile(r'\bplaceholder="([^"]*)"')
_JS_CALL_RE = re.compile(r'\b(?:T|t|tr|qmTr)\(\s*(["\'])([a-z][\w.]*)\1\s*,\s*(["\'])((?:(?!\3)[^\\\n]|\\.)*)\3')
_VAR_RE = re.compile(r"\{(\w+)\}")


class CatalogError(Exception):
    pass


def _rel(path: Path) -> str:
    return path.relative_to(BASE_DIR).as_posix()


def area_for(rel_path: str) -> str:
    for pattern, area in AREA_RULES:
        if Path(rel_path).match(pattern) or rel_path == pattern:
            return area
    return DEFAULT_AREA


def _clean(text: str) -> str:
    return " ".join(html.unescape(text).split())


def _js_unescape(raw: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), raw)


def scan_code() -> tuple[dict, dict, list]:
    """Returns ({key: English}, {key: set of areas}, [warnings])."""
    english, areas, warnings, seen = {}, {}, [], {}

    def add(key, text, rel):
        areas.setdefault(key, set()).add(area_for(rel))
        if text is not None:
            seen.setdefault(key, []).append((text, rel))

    for path in sorted(BASE_DIR.glob("templates/**/*.html")):
        rel, src = _rel(path), path.read_text(encoding="utf-8")
        for m in _TAG_RE.finditer(src):
            tag, key = m.group(1).lower(), m.group(3)
            if "{{" in key or "{%" in key:
                continue  # key built from a template variable: DYNAMIC_KEYS lists every value it takes
            rest = src[m.end():]
            body = rest[:rest.find("<")] if "<" in rest else rest
            after = rest[len(body):]
            if not after.lower().startswith(f"</{tag}"):
                warnings.append(f"{rel}: {key} wraps other tags; the text-only swap would drop them")
            if "{{" in body or "{%" in body:
                warnings.append(f"{rel}: {key} holds a template expression; its English is not taken from here")
                add(key, None, rel)
                continue
            text = _clean(body)
            add(key, text or None, rel)
        for m in _HTML_RE.finditer(src):
            tag, key = m.group(1).lower(), m.group(2)
            end = i18n_core.inner_end(src, m.end(), tag)
            body = src[m.end():end] if end is not None else ""
            if end is None or "{{" in body or "{%" in body:
                warnings.append(f"{rel}: {key} (data-i18n-html) does not close or holds a template expression")
                add(key, None, rel)
                continue
            add(key, " ".join(body.split()) or None, rel)
        for m in _ATTRMAP_RE.finditer(src):
            for pair in m.group(1).split("|"):
                name, _, key = pair.partition(":")
                value = re.search(r'\s' + re.escape(name.strip()) + r'="([^"]*)"', m.group(0))
                text = _clean(value.group(1)) if value else None
                if text is not None and ("{{" in text or "{%" in text):
                    warnings.append(f"{rel}: {key.strip()} ({name.strip()}) holds a template expression")
                    text = None
                add(key.strip(), text or None, rel)
        for m in _PH_RE.finditer(src):
            ph = _PLACEHOLDER_RE.search(m.group(0))
            add(m.group(1), _clean(ph.group(1)) if ph else None, rel)
        # T("key", "English") calls in a template's inline <script> blocks, and {{ t("key", "English") }}
        # in the template itself (Jinja's t(), app._jinja_t) -- the same call shape, so one pattern.
        for m in _JS_CALL_RE.finditer(src):
            add(m.group(2), _js_unescape(m.group(4)), rel)

    for path in sorted(BASE_DIR.glob("static/js/*.js")):
        rel, src = _rel(path), path.read_text(encoding="utf-8")
        for m in _JS_CALL_RE.finditer(src):
            add(m.group(2), _js_unescape(m.group(4)), rel)
        for key in re.findall(r'setAttribute\(\s*"data-i18n"\s*,\s*"([^"]+)"', src):
            add(key, None, rel)

    # One key, one English: a key shown with two different texts would get one translation that
    # is wrong in one of the places, so that is an error. Give the second place its own key.
    clashes = []
    for key, uses in seen.items():
        texts = list(dict.fromkeys(t for t, _ in uses))
        if len(texts) > 1:
            clashes.append(f"{key}: " + " / ".join(f"{t!r} ({r})" for t, r in uses if t in texts))
        english[key] = texts[0]
    if clashes:
        raise CatalogError("keys with two different English texts:\n  " + "\n  ".join(clashes))

    for area, table in DYNAMIC_KEYS.items():
        for key, text in table.items():
            areas.setdefault(key, set()).add(area)
            english.setdefault(key, text)
    return english, areas, warnings


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _dump_status(data: dict) -> str:
    """One key per line, so a status change is a one-line diff."""
    lines = [f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in data.items()]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def en_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def build() -> tuple[dict, list]:
    """Computes every file's new content. Returns ({path: text} of files that would change, warnings)."""
    code_en, code_areas, warnings = scan_code()

    en = {a: _read(LOCALES / "en" / f"{a}.json") for a in AREAS}
    # Server error text (area "errors", server-only): every literal error message in the .py
    # files gets a stable key once; api_errors.localize() adds the code and translates at runtime.
    en["errors"].update(api_errors.scan(BASE_DIR, en["errors"]))
    where = {}
    for a, table in en.items():
        for k in table:
            if k in where:
                raise CatalogError(f"{k} is in both en/{where[k]}.json and en/{a}.json")
            where[k] = a
    old_en = {k: en[a][k] for k, a in where.items()}

    flat_old = {lang: _read(LOCALES / f"{lang}.json") for lang in LANGS}
    for key in sorted(set(code_en) | set(code_areas)):
        if key not in code_en and key not in old_en:
            raise CatalogError(f"{key} is used by the code but has no English anywhere (add it to a T() call or en/<area>.json)")
    for key, text in code_en.items():
        if key in where:
            en[where[key]][key] = text
        else:
            used_in = code_areas.get(key, set())
            area = next(iter(used_in)) if len(used_in) == 1 else "common"
            en[area][key] = text
            where[key] = area
    for lang, table in flat_old.items():
        for key in table:
            if key not in where:
                raise CatalogError(f"{lang}.json has {key}, which has no English in en/*.json or the code")

    out, changes = {}, {}
    for a in AREAS:
        en[a] = dict(sorted(en[a].items()))
        out[LOCALES / "en" / f"{a}.json"] = _dump(en[a])

    for lang in LANGS:
        status = _read(STATUS_DIR / f"{lang}.json")
        new_status, merged = {}, {}
        for a in AREAS:
            current = _read(LOCALES / lang / f"{a}.json")
            table = {}
            for key, text in en[a].items():
                if key in current:
                    value = current[key]
                elif key in flat_old[lang]:
                    value = flat_old[lang][key]
                elif SEED_FROM.get(key) in flat_old[lang]:
                    value = flat_old[lang][SEED_FROM[key]]
                else:
                    value = text
                # Not translated yet and the English changed (or was stored with its HTML entities
                # still escaped, e.g. "&amp;"): follow the current English.
                if value != text and (value == old_en.get(key) or html.unescape(value) == text):
                    value = text
                table[key] = value
                prev = status.get(key, {})
                if value == text:
                    state = "todo" if prev.get("state") != "reviewed" else "reviewed"
                else:
                    state = prev.get("state") if prev.get("state") in ("machine", "reviewed") else "machine"
                made_from = prev.get("en") if state != "todo" and prev.get("en") else en_hash(text)
                new_status[key] = {"state": state, "en": made_from}
            out[LOCALES / lang / f"{a}.json"] = _dump(table)
            merged.update(table)
        new_status = dict(sorted(new_status.items()))
        out[STATUS_DIR / f"{lang}.json"] = _dump_status(new_status)
        # Flat file: keep its existing key order, append new keys in sorted order.
        flat = {k: merged[k] for k in flat_old[lang] if k in merged}
        flat.update({k: merged[k] for k in sorted(merged) if k not in flat})
        out[LOCALES / f"{lang}.json"] = _dump(flat)

    for path, text in out.items():
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            changes[path] = text
    return changes, warnings


def report() -> int:
    code_en, _, _ = scan_code()
    en = {}
    for a in AREAS:
        en.update(_read(LOCALES / "en" / f"{a}.json"))
    dynamic = {k for t in DYNAMIC_KEYS.values() for k in t}
    unused = sorted(k for k in en if k not in code_en and k not in dynamic)
    print(f"{len(en)} keys in the English master, {len(unused)} not used by the code")
    print(f"{'lang':6}{'translated':>12}{'reviewed':>10}{'english':>10}{'stale':>8}")
    for lang in LANGS:
        status = _read(STATUS_DIR / f"{lang}.json")
        counts = {s: 0 for s in STATES}
        stale = 0
        for key, s in status.items():
            counts[s["state"]] += 1
            if s["state"] != "todo" and key in en and s["en"] != en_hash(en[key]):
                stale += 1
        print(f"{lang:6}{counts['machine'] + counts['reviewed']:>12}{counts['reviewed']:>10}{counts['todo']:>10}{stale:>8}")
    if unused:
        print("not used by the code:", ", ".join(unused))
    return 0


def main(argv: list[str]) -> int:
    if "--report" in argv:
        return report()
    check = "--check" in argv
    try:
        changes, warnings = build()
    except CatalogError as e:
        print(f"error: {e}")
        return 1
    for w in warnings:
        print(f"warning: {w}")
    if check:
        for path in changes:
            print(f"out of date: {_rel(path)}")
        print("catalog is up to date" if not changes else f"{len(changes)} files out of date; run scripts/i18n_extract.py")
        return 1 if changes else 0
    for path, text in changes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {_rel(path)}")
    if not changes:
        print("nothing to change")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
