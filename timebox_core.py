"""Time-box: local time, sunrise/sunset, Vedic panchang and today's sky for a user's present country.

Everything is computed with Swiss Ephemeris (sidereal, Lahiri), the same set-up zodiac_core uses for birth charts.
Places are resolved to their country's representative point until finer coordinates are stored per location.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import swisseph as swe

swe.set_sid_mode(swe.SIDM_LAHIRI)
_FLAGS = swe.FLG_SIDEREAL | swe.FLG_MOSEPH

# country code -> (lat, lng, IANA timezone)
COUNTRY_GEO = {
    "IND": (26.85, 80.95, "Asia/Kolkata"), "NPL": (27.70, 85.32, "Asia/Kathmandu"), "BTN": (27.47, 89.64, "Asia/Thimphu"),
    "BGD": (23.81, 90.41, "Asia/Dhaka"), "MMR": (19.76, 96.08, "Asia/Yangon"), "LKA": (6.93, 79.86, "Asia/Colombo"),
    "PAK": (33.68, 73.05, "Asia/Karachi"), "BAL": (30.18, 66.99, "Asia/Karachi"), "BLC": (30.18, 66.99, "Asia/Karachi"),
    "AFG": (34.53, 69.17, "Asia/Kabul"), "MDV": (4.18, 73.51, "Indian/Maldives"),
}
DEFAULT_GEO = (26.85, 80.95, "Asia/Kolkata")

SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
RASHI = ["Mesha", "Vrishabha", "Mithuna", "Karka", "Simha", "Kanya", "Tula", "Vrishchika", "Dhanu", "Makara", "Kumbha", "Meena"]
# Amanta lunar month is named after the Sun's sidereal sign at the new moon that starts it.
CHANDRA_MAAS = {"Meena": "Chaitra", "Mesha": "Vaishakha", "Vrishabha": "Jyeshtha", "Mithuna": "Ashadha", "Karka": "Shravana", "Simha": "Bhadrapada",
                "Kanya": "Ashwin", "Tula": "Kartika", "Vrishchika": "Margashirsha", "Dhanu": "Pausha", "Makara": "Magha", "Kumbha": "Phalguna"}
TITHIS = ["Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami", "Ekadashi",
          "Dwadashi", "Trayodashi", "Chaturdashi"]
VAAR = ["Somavara (Monday)", "Mangalavara (Tuesday)", "Budhavara (Wednesday)", "Guruvara (Thursday)", "Shukravara (Friday)", "Shanivara (Saturday)", "Ravivara (Sunday)"]
NAKSHATRAS = ["Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
              "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha",
              "Shravana", "Dhanishta", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati"]
PLANETS = {"Sun": swe.SUN, "Moon": swe.MOON, "Mars": swe.MARS, "Mercury": swe.MERCURY, "Jupiter": swe.JUPITER, "Venus": swe.VENUS, "Saturn": swe.SATURN}


def _lon(jd, body):
    return swe.calc_ut(jd, body, _FLAGS)[0][0] % 360


def _jd(utc: dt.datetime) -> float:
    return swe.julday(utc.year, utc.month, utc.day, utc.hour + utc.minute / 60 + utc.second / 3600)


def _elong(jd):  # Moon - Sun elongation
    return (_lon(jd, swe.MOON) - _lon(jd, swe.SUN)) % 360


def _last_new_moon(jd):
    """Julian day of the most recent new moon at or before jd (elongation -> 0)."""
    t = jd - _elong(jd) / 12.19  # mean rate of elongation, degrees per day
    for _ in range(6):
        e = _elong(t)
        if e > 180: e -= 360
        t -= e / 12.19
    return t


def _hm(jd_ut, tz):
    y, m, d, h = swe.revjul(jd_ut)
    utc = dt.datetime(y, m, d, tzinfo=dt.timezone.utc) + dt.timedelta(hours=h)
    return utc.astimezone(tz).strftime("%H:%M")


def _rise_set(local_date: dt.date, lat, lng, tz):
    start = dt.datetime.combine(local_date, dt.time(0, 0), tzinfo=tz).astimezone(dt.timezone.utc)
    jd0 = _jd(start)
    out = {}
    for key, flag in (("sunrise", swe.CALC_RISE), ("sunset", swe.CALC_SET)):
        try:
            res, tret = swe.rise_trans(jd0, swe.SUN, flag | swe.BIT_DISC_CENTER | swe.FLG_MOSEPH, (lng, lat, 0), 1013.25, 15)
            out[key] = _hm(tret[0], tz) if res == 0 else None
        except Exception:
            out[key] = None
    return out


def panchang(now_utc: dt.datetime, tz: ZoneInfo, vedic: dict | None = None):
    jd = _jd(now_utc)
    sun, moon = _lon(jd, swe.SUN), _lon(jd, swe.MOON)
    elong = (moon - sun) % 360
    n = int(elong // 12)                          # 0..29
    paksha = "Shukla" if n < 15 else "Krishna"
    idx = n % 15
    tithi = "Purnima" if n == 14 else "Amavasya" if n == 29 else TITHIS[idx]
    nak_i = int(moon // (360 / 27))
    pada = int((moon % (360 / 27)) // (360 / 108)) + 1
    nm = _last_new_moon(jd)
    maas = CHANDRA_MAAS[RASHI[int(_lon(nm, swe.SUN) // 30)]]
    if vedic:   # 2026-12-26: purnimanta month of the Vedic day, as on the homepage (owner's example)
        maas, paksha = ("Adhika " if vedic["adhika"] else "") + vedic["month"], vedic["paksha"]
        tithi = vedic["tithi"]
    return {
        "tithi": f"{paksha} {tithi}",
        "vaar": VAAR[dt.date.fromisoformat(vedic["day"]).weekday()] if vedic else VAAR[now_utc.astimezone(tz).weekday()],
        "nakshatra": f"{NAKSHATRAS[nak_i]} (pada {pada})",
        "chandra_maas": f"{maas} ({paksha} paksha)", "surya_maas": f"{RASHI[int(sun // 30)]} ({SIGNS[int(sun // 30)]})",
        # Moon sign (2026-12-01, Dashboard Redesign Phase 1): same RASHI/SIGNS lookup already used
        # for the Sun above, against the `moon` longitude this function already computes for the
        # tithi/nakshatra math -- no new astronomical calculation, just a name for a value that was
        # already here.
        "chandra_rashi": f"{RASHI[int(moon // 30)]} ({SIGNS[int(moon // 30)]})",
    }


def sky_now(now_utc: dt.datetime, lat, lng):
    """Today's sidereal planetary placements with whole-sign houses counted from the rising sign."""
    jd = _jd(now_utc)
    _c, ascmc = swe.houses_ex(jd, lat, lng, b"P", flags=swe.FLG_SIDEREAL)
    asc = ascmc[0] % 360
    pts, retro = {}, {}
    for name, body in PLANETS.items():
        pos = swe.calc_ut(jd, body, _FLAGS | swe.FLG_SPEED)[0]
        pts[name], retro[name] = pos[0] % 360, pos[3] < 0
    # Rahu and Ketu (mean nodes) always move backwards.
    rahu = _lon(jd, swe.MEAN_NODE); pts["Rahu"] = rahu; pts["Ketu"] = (rahu + 180) % 360
    retro["Rahu"] = retro["Ketu"] = True
    a = int(asc // 30)
    houses = []
    for h in range(1, 13):
        si = (a + h - 1) % 12
        # "retro" added 2026-12-26 for the dashboard's coloured chart (qm_kundali_chart.js).
        occ = [{"planet": p, "text": f"{int(l % 30)}°{int(round((l % 30 % 1) * 60)):02d}′", "retro": bool(retro[p])}
               for p, l in pts.items() if int(l // 30) == si]
        houses.append({"n": h, "sign": SIGNS[si], "asc": h == 1, "planets": occ})
    return {"ascendant": f"{SIGNS[a]} {int(asc % 30)}°", "houses": houses}


_PLACE_POINTS = None


def _ring_centre(coords):
    """Centre of a polygon ring by the shoelace formula (falls back to the vertex mean)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(coords, coords[1:] + coords[:1]):
        f = x0 * y1 - x1 * y0
        a += f; cx += (x0 + x1) * f; cy += (y0 + y1) * f
    if abs(a) < 1e-9:
        return sum(c[0] for c in coords) / len(coords), sum(c[1] for c in coords) / len(coords)
    return cx / (3 * a), cy / (3 * a)


def _feature_point(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    ring = max((p[0] for p in polys), key=len)      # the largest part (mainland, not islands)
    lng, lat = _ring_centre([tuple(c[:2]) for c in ring])
    return round(lat, 3), round(lng, 3)


def _place_points():
    """State centres for India (static/data/india_states.geojson) and country centres for the rest
    of the world (world_borders.geojson), loaded once."""
    global _PLACE_POINTS
    if _PLACE_POINTS is None:
        import json, os
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "data")
        pts = {"state": {}, "country": {}}
        try:
            for f in json.load(open(os.path.join(base, "india_states.geojson"), encoding="utf-8"))["features"]:
                pts["state"][f["properties"].get("qm_state_id")] = _feature_point(f["geometry"])
            for f in json.load(open(os.path.join(base, "world_borders.geojson"), encoding="utf-8"))["features"]:
                pts["country"][f["properties"].get("iso3")] = _feature_point(f["geometry"])
        except Exception:  # noqa: BLE001 -- a missing data file only costs precision
            pass
        _PLACE_POINTS = pts
    return _PLACE_POINTS


def member_point(present_location: dict):
    """(lat, lng, timezone, precision) for a member's present location: the state's centre in India,
    the country's centre elsewhere, the country reference table as before, New Delhi last."""
    code = ((present_location.get("country") or {}).get("code") or "").upper()
    state = (present_location.get("state") or {}).get("id")
    pts = _place_points()
    if code in COUNTRY_GEO and not (code == "IND" and state in pts["state"]):
        lat, lng, tzname = COUNTRY_GEO[code]
        return lat, lng, tzname, "country"
    if code == "IND" and state in pts["state"]:
        lat, lng = pts["state"][state]
        return lat, lng, "Asia/Kolkata", "state"
    if code in pts["country"]:
        lat, lng = pts["country"][code]
        try:
            from zodiac_core import _TF
            tzname = _TF.timezone_at(lat=lat, lng=lng) or "UTC"
        except Exception:  # noqa: BLE001
            tzname = "UTC"
        return lat, lng, tzname, "country"
    lat, lng, tzname = DEFAULT_GEO
    return lat, lng, tzname, "default"


def timebox(present_location: dict, now_utc: dt.datetime | None = None):
    now_utc = now_utc or dt.datetime.now(dt.timezone.utc)
    lat, lng, tzname, precision = member_point(present_location)
    tz = ZoneInfo(tzname)
    vedic = vedic_date(now_utc, lat, lng, tzname)
    local = now_utc.astimezone(tz)
    return {
        "place": " · ".join(x["name"] for k in ("village", "district", "country") if (x := present_location.get(k))),
        "lat": lat, "lng": lng, "timezone": tzname, "tz_abbr": local.strftime("UTC%z")[:-2] + ":" + local.strftime("%z")[-2:],
        "iso": local.isoformat(), "time": local.strftime("%H:%M"), "date": local.strftime("%A, %d %B %Y"),
        **_rise_set(local.date(), lat, lng, tz), "panchang": panchang(now_utc, tz, vedic), "vedic": vedic, "sky": sky_now(now_utc, lat, lng),
        "precision": precision,
        "note": ("Location is the state's centre until village coordinates are stored." if precision == "state"
                 else "Location is the country's reference point until village coordinates are stored."),
    }


# ---- Homepage clock and Panchang (UI/UX Phase 1, 2026-12-26) ----
# The homepage is only ever seen signed out, so it uses one fixed reference place: New Delhi, in
# India Standard Time -- the same point lunar_core uses for eclipse visibility. Rise and set use
# the disc centre with refraction, like _rise_set() above.
HOME_PLACE = {"name": "New Delhi", "lat": 28.6139, "lng": 77.2090, "timezone": "Asia/Kolkata"}
_MONTH_ORDER = ["Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada",
                "Ashwin", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna"]


def _body_rise_set(local_date: dt.date, body, lat, lng, tz):
    """Rise and set of `body` on the local calendar day (None when it doesn't happen that day,
    which is normal for the Moon about once a month)."""
    start = dt.datetime.combine(local_date, dt.time(0, 0), tzinfo=tz).astimezone(dt.timezone.utc)
    jd0, jd_end = _jd(start), _jd(start) + 1
    out = {}
    for key, flag in (("rise", swe.CALC_RISE), ("set", swe.CALC_SET)):
        try:
            res, tret = swe.rise_trans(jd0, body, flag | swe.BIT_DISC_CENTER | swe.FLG_MOSEPH, (lng, lat, 0), 1013.25, 15)
            out[key] = _hm(tret[0], tz) if res == 0 and tret[0] < jd_end else None
        except Exception:
            out[key] = None
    return out


def vikram_samvat(local_date: dt.date, amanta_month: str) -> int:
    """Vikram Samvat year. It turns at Chaitra Shukla Pratipada (March/April), so the months
    Pausha, Magha and Phalguna that fall early in a Gregorian year still belong to the old year."""
    i = _MONTH_ORDER.index(amanta_month)
    return local_date.year + (56 if i >= 9 and local_date.month <= 4 else 57)


def home_almanac(now_utc: dt.datetime | None = None) -> dict:
    """Everything the homepage clock shows, as English names (the page translates them)."""
    import lunar_calendar  # local import: keeps timebox_core's import cost unchanged for the dashboard

    now_utc = now_utc or dt.datetime.now(dt.timezone.utc)
    tz = ZoneInfo(HOME_PLACE["timezone"])
    local = now_utc.astimezone(tz)
    lat, lng = HOME_PLACE["lat"], HOME_PLACE["lng"]
    jd = _jd(now_utc)
    sun, moon = _lon(jd, swe.SUN), _lon(jd, swe.MOON)
    n = int(((moon - sun) % 360) // 12)
    amanta = CHANDRA_MAAS[RASHI[int(_lon(_last_new_moon(jd), swe.SUN) // 30)]]

    start_jd, mid_jd, end_jd = lunar_calendar._amavasya_window(now_utc)
    cycle_start = lunar_calendar._month_for_purnima(mid_jd)
    cycle_end = lunar_calendar.get_vedic_month_name(lunar_calendar._jd_to_utc(end_jd) + dt.timedelta(days=1))
    nxt = lunar_calendar.upcoming_events(1, now_utc)[0]
    fix = lambda m: "Kartika" if m == "Kartik" else m  # lunar_calendar spells it Kartik

    sun_rs = _body_rise_set(local.date(), swe.SUN, lat, lng, tz)
    moon_rs = _body_rise_set(local.date(), swe.MOON, lat, lng, tz)
    return {
        "place": HOME_PLACE["name"], "timezone": HOME_PLACE["timezone"], "tz_label": "IST",
        "now_ms": int(now_utc.timestamp() * 1000), "date": local.date().isoformat(),
        "weekday": local.strftime("%A"), "vaar": VAAR[local.weekday()].split(" ")[0],
        "elongation": round((moon - sun) % 360, 1),
        "tithi": {"paksha": "Shukla" if n < 15 else "Krishna",
                  "name": "Purnima" if n == 14 else "Amavasya" if n == 29 else TITHIS[n % 15], "number": n % 15 + 1},
        "cycle": {"start_month": fix(cycle_start), "end_month": fix(cycle_end),
                  "year": lunar_calendar._jd_to_utc(mid_jd).astimezone(tz).year},
        "next_phase": {"phase": nxt["phase"], "at": nxt["datetime"]},
        "nakshatra": {"name": NAKSHATRAS[int(moon // (360 / 27))], "pada": int((moon % (360 / 27)) // (360 / 108)) + 1},
        "sun": {"rise": sun_rs["rise"], "set": sun_rs["set"]},
        "moon": {"rise": moon_rs["rise"], "set": moon_rs["set"]},
        "solar_month": {"rashi": RASHI[int(sun // 30)], "sign": SIGNS[int(sun // 30)]},
        "lunar_month": amanta,
        "year": {"vikram_samvat": vikram_samvat(local.date(), amanta), "ce": local.year},
        "sky": home_sky(now_utc),
        "vedic": vedic_date(now_utc, lat, lng, HOME_PLACE["timezone"]),
    }


# ---- Vedic date (owner 2026-12-26) ----
# One calculation for the homepage (New Delhi, IST) and the dashboard (the member's own place).
# Rules, as a printed panchang does them:
#  * The Vedic day runs from one local sunrise to the next. Weekday and tithi are the ones current
#    at that sunrise (udaya tithi), so a tithi that begins and ends between two sunrises is skipped
#    and one that spans two sunrises is repeated, exactly as in published panchangs.
#  * Lunar month: purnimanta naming (North India, the owner's example "Pausha, Krishna paksha"):
#    the Krishna paksha takes the name of the coming amanta month. An adhika (extra) month is the
#    lunation with no solar sign change (sankranti) in it; it runs new moon to new moon in both
#    systems and is shown as "Adhika <month>".
#  * Vikram and Shaka samvat change at Chaitra Shukla Pratipada (Shaka = CE - 78 after it,
#    Vikram = Shaka + 135).
#  * Ritu from the Sun's sidereal sign (Vasanta = Meena + Mesha, ... Hemanta = Vrishchika + Dhanu),
#    ayana from it too: Uttarayana from Makara Sankranti to Karka Sankranti, else Dakshinayana.
RITU = ["Vasanta", "Grishma", "Varsha", "Sharad", "Hemanta", "Shishira"]
VAAR_NAME = ["Somavara", "Mangalavara", "Budhavara", "Guruvara", "Shukravara", "Shanivara", "Ravivara"]


def _sunrise_before(jd_now, lat, lng):
    """Julian day of the last sunrise at or before jd_now, and the next one after it. None for
    either when the Sun doesn't rise (polar day or night); the caller then falls back to 06:00."""
    def rise_after(jd):
        try:
            res, tret = swe.rise_trans(jd, swe.SUN, swe.CALC_RISE | swe.BIT_DISC_CENTER | swe.FLG_MOSEPH, (lng, lat, 0), 1013.25, 15)
            if res != 0:
                return None
            # Near the poles the search can report a "rise" with the Sun far below the horizon.
            eq = swe.calc_ut(tret[0], swe.SUN, swe.FLG_MOSEPH | swe.FLG_EQUATORIAL)[0]
            alt = swe.azalt(tret[0], swe.EQU2HOR, (lng, lat, 0), 1013.25, 15, (eq[0], eq[1], eq[2]))[1]
            return tret[0] if abs(alt) < 2 else None
        except Exception:
            return None
    r = rise_after(jd_now - 1.2)
    last = None
    while r is not None and r <= jd_now:
        last = r
        r = rise_after(r + 0.01)
    if r is not None and r - jd_now > 1.1:      # next sunrise is days away: polar night
        r = None
    if last is not None and jd_now - last > 1.1:
        last = None
    return last, r


def _lunation(jd):
    """(start, end) new moons of the lunation containing jd."""
    start = _last_new_moon(jd)
    if start > jd:                      # rounding right at a new moon
        start = _last_new_moon(jd - 1)
    end = _last_new_moon(start + 31)
    if end <= jd:
        start, end = end, _last_new_moon(end + 31)
    return start, end


def _amanta_month(jd):
    """Name and adhika flag of the amanta lunar month containing jd, plus its start/end."""
    start, end = _lunation(jd)
    s0, s1 = int(_lon(start, swe.SUN) // 30), int(_lon(end, swe.SUN) // 30)
    return CHANDRA_MAAS[RASHI[s0]], s0 == s1, start, end


def vedic_date(now_utc: dt.datetime, lat: float, lng: float, tzname: str) -> dict:
    """The Vedic date at a place: English names (pages translate them) and plain numbers."""
    tz = ZoneInfo(tzname)
    jd_now = _jd(now_utc)
    rise, next_rise = _sunrise_before(jd_now, lat, lng)
    rule = "sunrise"
    if rise is None:                    # no sunrise here today: count the day from 06:00 local time
        local = now_utc.astimezone(tz)
        six = dt.datetime.combine(local.date(), dt.time(6, 0), tzinfo=tz)
        if local < six:
            six -= dt.timedelta(days=1)
        rise, next_rise, rule = _jd(six.astimezone(dt.timezone.utc)), _jd((six + dt.timedelta(days=1)).astimezone(dt.timezone.utc)), "06:00"
    if next_rise is None:
        next_rise = rise + 1
    def utc_of(jd):
        y, m, d, h = swe.revjul(jd)
        return dt.datetime(y, m, d, tzinfo=dt.timezone.utc) + dt.timedelta(hours=h)
    rise_utc, next_utc = utc_of(rise), utc_of(next_rise)
    day = rise_utc.astimezone(tz).date()

    sun, moon = _lon(rise, swe.SUN), _lon(rise, swe.MOON)
    n = int(((moon - sun) % 360) // 12)
    paksha = "Shukla" if n < 15 else "Krishna"
    tithi = "Purnima" if n == 14 else "Amavasya" if n == 29 else TITHIS[n % 15]

    amanta, adhika, l_start, l_end = _amanta_month(rise)
    if adhika:
        month, month_adhika = amanta, True
    elif paksha == "Krishna":
        nxt, nxt_adhika, _s, _e = _amanta_month(l_end + 1)
        # Before an adhika month the Krishna paksha belongs to the nija month that follows it.
        month, month_adhika = (nxt if not nxt_adhika else _amanta_month(_e + 1)[0]), False
    else:
        month, month_adhika = amanta, False

    # Samvat: the new year begins on the day whose sunrise has Chaitra Shukla Pratipada; when that
    # Pratipada is skipped (begins and ends between sunrises) it begins on the day it starts in.
    jd_c, guard, ys = rise + 1.2, 0, None
    while guard < 15:
        name, _a, st, _e = _amanta_month(jd_c)
        prev_name = _amanta_month(st - 1)[0]
        if name == "Chaitra" and prev_name != "Chaitra":   # first Chaitra lunation (adhika counts)
            nm_day_rise, r1 = _sunrise_before(st, lat, lng)
            nm_day_rise, r1 = nm_day_rise or st, r1 or st + 1
            ys = r1 if ((_lon(r1, swe.MOON) - _lon(r1, swe.SUN)) % 360) < 12 else nm_day_rise
            if rise >= ys - 1e-6:
                break
        jd_c, guard = st - 1, guard + 1
    shaka = utc_of(ys).astimezone(tz).year - 78 if ys else day.year - 78
    sidx = int(sun // 30)
    return {
        "place_tz": tzname, "rule": rule,
        "day": day.isoformat(), "vaar": VAAR_NAME[day.weekday()], "weekday": day.strftime("%A"),
        "from_ms": int(rise_utc.timestamp() * 1000), "until_ms": int(next_utc.timestamp() * 1000),
        "sunrise": rise_utc.astimezone(tz).strftime("%H:%M"),
        "vikram_samvat": shaka + 135, "shaka_samvat": shaka,
        "month": month, "adhika": month_adhika, "amanta_month": amanta, "amanta_adhika": adhika,
        "paksha": paksha, "tithi": tithi, "tithi_number": n % 15 + 1,
        "ritu": RITU[((sidx + 1) % 12) // 2],
        "ayana": "Uttarayana" if sidx >= 9 or sidx <= 2 else "Dakshinayana",
    }


ELEMENT_OF_SIGN = {s: e for e, signs in (("Fire", ("Aries", "Leo", "Sagittarius")), ("Earth", ("Taurus", "Virgo", "Capricorn")),
                                        ("Air", ("Gemini", "Libra", "Aquarius")), ("Water", ("Cancer", "Scorpio", "Pisces")))
                   for s in signs}


def next_sign_change(now_utc: dt.datetime, body) -> dt.datetime:
    """The moment (UTC, to the second) the Sun or Moon next enters a new sidereal sign (owner
    2026-12-26: the homepage Sun/Moon colour must change exactly then, with the page still open).
    Both are always direct, so step forward until the sign changes, then halve the step."""
    jd0 = _jd(now_utc)
    sign0 = int(_lon(jd0, body) // 30)
    step = 0.25 if body == swe.MOON else 2.0          # days; the Moon spends ~2.3 days per sign
    lo, hi = jd0, jd0 + step
    while int(_lon(hi, body) // 30) == sign0:
        lo, hi = hi, hi + step
    while (hi - lo) * 86400 > 1:
        mid = (lo + hi) / 2
        if int(_lon(mid, body) // 30) == sign0:
            lo = mid
        else:
            hi = mid
    return now_utc + dt.timedelta(days=hi - jd0)


def home_sky(now_utc: dt.datetime) -> dict:
    """Today's sidereal sky for the homepage (owner 2026-12-26): the homepage uses one universal
    chart where House 1 is always Aries and House 12 Pisces, so a graha's house is simply its sign's
    number (Sagittarius = 9, Cancer = 4). A member's own Kundali on the dashboard keeps its own
    first house. Also returns each graha's degree, nakshatra and whether it is retrograde (Rahu and
    Ketu, the mean nodes, always are), and, for information only, the sign rising at HOME_PLACE now."""
    jd = _jd(now_utc)
    _c, ascmc = swe.houses_ex(jd, HOME_PLACE["lat"], HOME_PLACE["lng"], b"P", flags=swe.FLG_SIDEREAL)
    asc = ascmc[0] % 360
    a = int(asc // 30)
    out = []
    for name, body in list(PLANETS.items()) + [("Rahu", swe.MEAN_NODE)]:
        pos = swe.calc_ut(jd, body, _FLAGS | swe.FLG_SPEED)[0]
        out.append((name, pos[0] % 360, pos[3] < 0 or name == "Rahu"))
    out.append(("Ketu", (out[-1][1] + 180) % 360, True))
    planets = []
    for name, lon, retro in out:
        si = int(lon // 30)
        planets.append({"name": name, "sign": SIGNS[si], "rashi": RASHI[si], "element": ELEMENT_OF_SIGN[SIGNS[si]],
                        "degree": round(lon % 30, 2), "nakshatra": NAKSHATRAS[int(lon // (360 / 27))],
                        "house": si + 1, "retrograde": bool(retro)})
    changes = {}
    for name, body in (("Sun", swe.SUN), ("Moon", swe.MOON)):
        at = next_sign_change(now_utc, body)
        nxt = SIGNS[(int(_lon(_jd(at) + 1 / 86400, body) // 30)) % 12]
        changes[name] = {"at": at.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
                         "at_ms": int(at.timestamp() * 1000), "sign": nxt, "element": ELEMENT_OF_SIGN[nxt]}
    return {"ascendant": {"sign": SIGNS[a], "rashi": RASHI[a], "degree": round(asc % 30, 2), "element": ELEMENT_OF_SIGN[SIGNS[a]]},
            "houses": [{"n": h, "sign": SIGNS[h - 1]} for h in range(1, 13)], "planets": planets,
            # When the Sun and Moon next change sign, so the homepage switches colour at that moment.
            "changes": changes}
