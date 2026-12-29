"""Qumanity — Global Timeline standalone prototype.

Serves the homepage (rotating Earth, India highlighted, Global Timeline
overlay) and a small JSON API backed by static/data/global.json for now.

This is intentionally disconnected from the main Qumanity platform
(identity_core.py / global_core.py / app.py) so the visual flow can be
iterated on quickly. It uses the same location-path and ID conventions
(Zone.State.District.Tehsil.Village, e.g. CS.DL.5.4.1E) so the sample
data can be swapped for the real backend later without changing the
frontend contract.
"""

import base64
import collections
import csv
import datetime as dt
import functools
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_file, session, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

import account_core
import chat_core
import cycle_middleware
import election_core
import election_test_scheduler
import email_core
import family_core
import family_recovery_core
import pipeline_core
import pipeline_scheduler
import profile_picture_core
import test_cycle_scheduler
import count_privacy
import elemental_core
import folder_connector
import folder_sync
import founder_core
import id_generator
import scripts.migrate_to_dob_ids as migrate_to_dob_ids  # reused by api_admin_run_dob_migration() below
import scripts.rename_migrated_folders as rename_migrated_folders  # reused by api_admin_rename_migrated_folders() below
import i18n_core
import api_errors
import identity_core
import birth_change_core
import profile_edit_core
import staff_core
import stamp_core
import office_core
import kundali_analyser
import local_area_core
import location_i18n_core
import ugc_translate_core
import post_lang_core
import board_lock_core
import board_translate_core
import lunar_core
import logout_review_core
import announcements_core
import admin_queries_core
import q_card_blank
import q_card_core
import reports_core
import safety_core
import app_shell_core
import registration_retry_core
import data_rights_core
import duplicate_core
import device_core
import minor_core
import search_core
import explore_core
import location_access_core
import location_rating_core
import qplay_core
import board_core
import status_core
import case_core
import karma_core
import theme_core
import brand_core
import notify_core
import perception_core
import provisional_location_core
import osm_proximity_core
import qmail_core
import qoin_core
import reactions_core
import recovery_core
import religious_text_core
import review_core
import getting_started_core
import social_core
import timebox_core
import visibility_core
import wallet_core
import zodiac_core
import demo_data  # /demo/rohini-sector-24 only -- see demo_data.py's own docstring for its one
                   # approved live-module exception; nothing else in this file touches it.
from db import get_db

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "static" / "data" / "global.json"
WORLD_DATA_FILE = BASE_DIR / "static" / "data" / "global_countries.json"
INDIA_STATES_FILE = BASE_DIR / "static" / "data" / "india_states.json"
INDIA_DISTRICTS_FILE = BASE_DIR / "static" / "data" / "india_districts_tehsils.json"
# Real 2011-census district polygons (760 features, grouped by state name) --
# the exact source build_india_states_geojson.py dissolved states from. Used
# only for the registration wizard's decorative "selected state" overlay map;
# NOT the same district taxonomy as INDIA_DISTRICTS_FILE (that's SITAXML-
# derived), so this is never used to resolve or validate a district selection.
INDIA_DISTRICT_SHAPES_FILE = BASE_DIR / "scripts" / "_india_districts_source.geojson"
# Mother-tongue choices offered at registration: English (common to all), 12 Indian languages,
# 10 other Indian Sub-continent languages and, since 28 Dec 2026, the official languages of every
# Global-timeline country (the "world" group; owner decision L3).
LANGUAGES_FILE = BASE_DIR / "static" / "data" / "languages.json"


def _language_names():
    data = _load_json(LANGUAGES_FILE)
    return {l["name"] for g in i18n_core.GROUPS for l in data.get(g, [])}


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _language_table():
    """{english name: {code, name, native}} for every selectable language."""
    data = _load_json(LANGUAGES_FILE)
    return {l["name"]: l for g in i18n_core.GROUPS for l in data.get(g, [])}


def _ensure_user_columns():
    """Small in-place migrations for columns added after the first schema. ensure_database_ready()
    (called before this, at the bottom of this module) already guarantees `users` exists on any
    real boot -- this check is defense in depth, not the actual fix, for a DB file that somehow
    reaches this point still schema-less."""
    conn = get_db()
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
        print("[boot] users table not present -- skipping column migrations (ensure_database_ready() should have created it)")
        conn.close()
        return
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    if "daily_language" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN daily_language TEXT")
    for col, ddl in (
        ("private_id_9digit", "TEXT"), ("pin_hash", "TEXT"), ("pin_fails", "INTEGER DEFAULT 0"), ("pin_locked_until", "TEXT"),
        # Relationship status + work profile (Private account, 2026-09-28): self-service, no council
        # approval needed -- they don't touch kundali/zodiac/location like the FOUNDATIONAL_FIELDS do.
        ("relationship_status", "TEXT"), ("has_children", "INTEGER"), ("sons_count", "INTEGER DEFAULT 0"), ("daughters_count", "INTEGER DEFAULT 0"),
        ("work_profile", "TEXT"), ("work_profile_other", "TEXT"),
        # "Register a new member": who registered this person (their referrer), 2026-09-29.
        ("referred_by_user_id", "INTEGER"),
        # Preferred UI language (2026-10-04): a language CODE, must be one of the user's own 3
        # (_user_languages) -- which one the whole app's UI text displays in, not just the marquee.
        ("preferred_language", "TEXT"),
        # Hidden identity (2026-10-04, the Founder's own account): when set, this member's name is
        # replaced with their Account ID everywhere a stranger could discover them (search, a
        # friend/message request sent to or received from them, a village member list) and their
        # present-location is capped at State/Country/Continent/Earth (District/Tehsil/Village
        # withheld) in those same places. Their real name still shows to their own Family group
        # members, and on anything they themselves post to a Public/Global Collective Board --
        # see social_core.py's identity-masking helpers.
        ("hide_identity", "INTEGER DEFAULT 0"),
        # Profile picture (2026-10-20): see migrations/028_profile_pictures.py and
        # profile_picture_core.py -- listed here too, as every other users-table column is, so a
        # database that skipped migration 028 still boots with these columns present.
        ("profile_picture", "BLOB"), ("profile_picture_updated_at", "TEXT"),
        # Middle name (2026-10-20, migrations/029_middle_name.py): optional, feeds the Family
        # Group naming logic (family_core._name_code()) -- see that function's own docstring.
        ("middle_name", "TEXT"),
        # DOB-ID country digit (2026-11-25, migrations/047_dob_id_country_digit.py): the single
        # digit (0-9) id_generator.generate_dob_id() used to mint this user's private_id_9digit --
        # see id_generator.country_digit_for(). Listed here too, as every other users-table column
        # is, so a database that skipped migration 047 still boots with this column present.
        ("dob_id_country_digit", "TEXT"),
        # Verified contact (2026-12-03, migrations/058_profile_add_vs_change.py): NULL = unverified.
        # A newly added email/phone saves at once but stays unverified -- see profile_edit_core.py.
        ("email_verified_at", "TEXT"), ("phone_verified_at", "TEXT"),
    ):
        if col not in cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_code ON users(private_id_9digit)")
    conn.commit()
    conn.close()


# The users columns i18n_core needs to decide a member's languages (owner decision L1, 28 Dec 2026).
_LANG_USER_SQL = ("SELECT language, preferred_language, birth_location_json, present_location_json "
                  "FROM users WHERE id = ?")


def _user_languages(user):
    """The languages a member's interface can show: English, then the mother tongue and the languages
    of the member's present and birth places that have member screens (owner decision L1, 28 Dec
    2026; the old optional third "daily-use" language is no longer offered). Each entry {kind, name,
    code, native}, English first. `user` must carry language, birth_location_json and
    present_location_json."""
    return i18n_core.ui_languages(user)


app = Flask(__name__)
_BOOT_TIME = dt.datetime.now(dt.timezone.utc).isoformat()
# Prototype-only secret key — override via QM_SECRET_KEY for any real deployment. Refuses to boot
# with the insecure default on Railway (every Railway deploy sets RAILWAY_ENVIRONMENT) rather than
# silently shipping sessions signed with a key anyone can read in this file.
_INSECURE_DEFAULT_SECRET = "dev-insecure-secret-change-me"
app.secret_key = os.environ.get("QM_SECRET_KEY", _INSECURE_DEFAULT_SECRET)
# Only the phone app's sessions are marked permanent (see _app_shell_stays_signed_in).
app.permanent_session_lifetime = app_shell_core.session_lifetime()
if os.environ.get("RAILWAY_ENVIRONMENT") and app.secret_key == _INSECURE_DEFAULT_SECRET:
    raise RuntimeError("QM_SECRET_KEY must be set to a real secret before deploying (Railway environment detected).")

# Qmail attachments (2026-10-18): a global, app-wide request-body cap, well above
# qmail_core.MAX_ATTACHMENT_BYTES (2 MB) to leave room for multipart overhead and the other form
# fields -- this is the FIRST line of defense (Werkzeug rejects an oversized request before
# request.files is even populated); the second, precise check is in qmail_core.save_attachment()
# against the decoded bytes' actual length. No other route in this app accepts a file upload, so
# this cap has nothing else to conflict with.
app.config["MAX_CONTENT_LENGTH"] = 3 * 1024 * 1024


def static_versioned(filename: str) -> str:
    """url_for('static', ...) plus a `?v=<mtime>` cache-buster, so a redeployed file (e.g. a
    logo swap that reuses the old filename) gets a new URL automatically and browsers stop
    serving their cached copy -- no manual version bump needed. Falls back to no query string
    if the file can't be stat'd (e.g. missing in a given environment)."""
    path = os.path.join(app.static_folder, filename)
    try:
        version = int(os.path.getmtime(path))
    except OSError:
        return url_for("static", filename=filename)
    return url_for("static", filename=filename) + f"?v={version}"


app.jinja_env.globals["static_versioned"] = static_versioned


# The Vedic black-and-white theme (2026-12-22, theme_core.py): templates/partials/_vedic_head.html
# reads `theme`, and a page that has turned black-and-white puts {{ vedic_body_class() }} in its
# <body> class. Both go quiet when QM_VEDIC_THEME=0.
app.jinja_env.globals["theme"] = theme_core
app.jinja_env.globals["vedic_body_class"] = lambda: "qm-vedic" if theme_core.enabled() else ""

# The brand lockup and mantra (2026-12-26, brand_core.py): templates/partials/_brand_lockup.html
# reads `brand`. The mantra is one constant, never a catalogue key.
app.jinja_env.globals["brand"] = brand_core.jinja_globals()


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.context_processor
def inject_logo_href():
    """Sitewide logo-click target (Admin request, 2026-11-29): signed-out visitors go to the
    Homepage; a signed-in member goes straight to their Dashboard's Private tab instead, since the
    Homepage is never meant to be seen signed in (see index()'s own redirect, above). Templates
    use `{{ logo_href }}` on the logo's own <a> -- never on an unrelated "back to home" link.

    2026-12-01 (Account-ID dashboard URL): points directly at the signed-in member's own
    /dashboard/<account_id> URL, not the bare /dashboard -- this runs on EVERY page render
    sitewide, so it's a single light column lookup here, never _profile_for()'s full profile
    build. Falls back to the bare /dashboard (which itself redirects, see dashboard()) in the
    extremely unlikely case a signed-in user row has no account_id yet."""
    if session.get("user_id"):
        conn = get_db()
        row = conn.execute("SELECT account_id FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        conn.close()
        if row and row["account_id"]:
            return {"logo_href": url_for("dashboard_for_account", account_id=row["account_id"]) + "#private"}
        return {"logo_href": url_for("dashboard") + "#private"}
    return {"logo_href": url_for("index")}


# ---- Phone app (Desktop/Qumanity_App) sign-in ----
# The app sends "Authorization: Bearer <token>" instead of a browser cookie. A valid
# token signs the request in exactly like a website session, so every /api route
# serves the app unchanged. Changing the PIN invalidates the person's old tokens.
APP_TOKEN_DAYS = 30


def _token_serializer():
    return URLSafeTimedSerializer(app.secret_key, salt="qm-app-token")


def _pin_fingerprint(pin_hash):
    return (pin_hash or "")[-16:]


def _issue_app_token(user_id, pin_hash):
    return _token_serializer().dumps({"uid": user_id, "pv": _pin_fingerprint(pin_hash)})


@app.before_request
def _app_token_auth():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        data = _token_serializer().loads(header[7:], max_age=APP_TOKEN_DAYS * 86400)
    except BadSignature:  # also covers expired tokens
        return jsonify({"error": "Please sign in again"}), 401
    conn = get_db()
    row = conn.execute("SELECT pin_hash, is_removed FROM users WHERE id = ?", (data.get("uid"),)).fetchone()
    conn.close()
    # A retired account (is_removed=1) is refused like any bad token -- same generic 401, no hint
    # that the account exists. /login already refuses it (2026-10-28); without this check a token
    # issued before retirement kept working until it expired (2026-11-09 fix).
    if not row or row["is_removed"] or _pin_fingerprint(row["pin_hash"]) != data.get("pv"):
        return jsonify({"error": "Please sign in again"}), 401
    session["user_id"] = data["uid"]
    return None


@app.before_request
def _retired_session_guard():
    """A browser session signed in before its account was retired (is_removed=1) stops counting
    as signed in (2026-11-09 fix). Runs after _app_token_auth() (registration order), on every
    request, not only in login_required: some routes read session["user_id"] directly (e.g.
    assisted registration's helper), and the session is a signed cookie the browser keeps, so a
    copy of it can't be revoked -- the account has to be re-checked each time. Dropping user_id
    (as /logout does) makes the request anonymous, so login_required answers with its usual
    redirect to /login: same as for any signed-out visitor, no hint the account was retired.
    Bearer requests were already checked by _app_token_auth(); active accounts are unaffected."""
    uid = session.get("user_id")
    if uid is None or request.endpoint == "static" or request.headers.get("Authorization", "").startswith("Bearer "):
        return None
    conn = get_db()
    row = conn.execute("SELECT is_removed FROM users WHERE id = ?", (uid,)).fetchone()
    conn.close()
    if row and row["is_removed"]:
        session.pop("user_id", None)
    return None


# ---- Interface language (localization plan Step 1, 2026-12-06) ----
# Registered after the two sign-in hooks above, so session["user_id"] is settled by the time this
# runs. All the rules live in i18n_core.resolve_lang(); this only gathers its three inputs.

@app.before_request
def _set_request_language():
    """Sets g.lang for every page and API request: the signed-in member's own choice (one of
    i18n_core.ui_languages), else ?lang=, else the qm_lang cookie, else English. g.lang_param keeps a
    valid ?lang= from a signed-out visitor so _remember_language() can store it in the cookie."""
    if request.endpoint == "static":
        return None
    user = None
    uid = session.get("user_id")
    if uid is not None:
        conn = get_db()
        user = conn.execute(_LANG_USER_SQL, (uid,)).fetchone()
        conn.close()
    param = request.args.get("lang")
    g.lang = i18n_core.resolve_lang(user, param, request.cookies.get(i18n_core.COOKIE_NAME))
    g.lang_param = i18n_core.normalize(param) if user is None else None
    g.lang_signed_in = user is not None
    return None


@app.after_request
def _app_tablet_idle_script(response):
    """Shared-tablet rule (owner, 26 Dec 2026): on the phone app running on a tablet, a signed-in
    page gets static/js/tablet_idle.js, which signs out after 10 minutes without a touch. Browsers,
    phones and signed-out pages are untouched."""
    if (session.get("user_id") is None or response.status_code != 200 or response.direct_passthrough
            or response.mimetype != "text/html"
            or not app_shell_core.is_app_tablet(request.headers.get("User-Agent", ""))):
        return response
    page = response.get_data(as_text=True)
    if "</body>" not in page or "js/tablet_idle.js" in page:
        return response
    tag = '<script src="' + url_for("static", filename="js/tablet_idle.js") + '" defer></script>'
    head, _, tail = page.rpartition("</body>")
    response.set_data(head + tag + "</body>" + tail)
    return response


@app.after_request
def _app_shell_stays_signed_in(response):
    """Phone app 2.0.0 shows these pages in a WebView (app_shell_core). On a phone the sign-in
    outlasts closing the app (30 days without opening it); a browser or a shared tablet keeps the
    usual sign-out when it closes. Only touches a signed-in session, and only flips the flag when
    it changes, so a signed-out visitor never gets a session cookie from this."""
    if session.get("user_id") is not None:
        want = app_shell_core.keep_signed_in(request.headers.get("User-Agent", ""))
        if session.permanent != want:
            session.permanent = want
    return response


@app.after_request
def _remember_language(response):
    """A signed-out visitor who opened a page with a valid ?lang= keeps that language: it goes into
    the qm_lang cookie (a year, readable by the page's own script, which sets it too when the
    visitor uses the language menu). Owner decision D11: cookie plus optional ?lang=."""
    code = g.get("lang_param")
    if code and request.cookies.get(i18n_core.COOKIE_NAME) != code:
        response.set_cookie(i18n_core.COOKIE_NAME, code, max_age=i18n_core.COOKIE_MAX_AGE,
                            samesite="Lax", secure=request.is_secure, httponly=False)
    return response


@app.after_request
def _draw_page_in_language(response):
    """Swaps every data-i18n-marked English text in an HTML page for the request's language before
    it is sent (i18n_core.translate_html, localization plan Step 3), so a visitor reading Odia sees
    Odia from the first paint. English pages, API JSON, files and redirects pass through untouched.
    Only pages that load the browser loader (partials/_i18n.html) are drawn: a page not translated
    yet stays wholly English instead of showing a translated Support widget inside English text."""
    lang = g.get("lang")
    if (not lang or lang == i18n_core.DEFAULT_LANG or response.status_code != 200
            or response.direct_passthrough or response.mimetype != "text/html"):
        return response
    page = response.get_data(as_text=True)
    if "js/qm_i18n.js" not in page:
        return response
    response.set_data(i18n_core.translate_html(page, lang))
    return response


@app.after_request
def _localize_api_error(response):
    """Every JSON error ({"error": "..."} with a 4xx/5xx status) gets an error_code and its text in
    the request's language (api_errors.localize, localization plan Step 9). Routes keep writing
    English; the English master for that text is static/locales/en/errors.json. A route's own
    error_code is kept. Clients can branch on error_code, and show "error" as it comes."""
    if response.status_code < 400 or response.direct_passthrough or not response.is_json:
        return response
    payload = response.get_json(silent=True)
    if not isinstance(payload, dict) or "error" not in payload:
        return response
    if api_errors.localize(payload, g.get("lang"), response.status_code):
        response.set_data(json.dumps(payload, ensure_ascii=False))
    return response


def _jinja_t(key, default=None, **values):
    """{{ t('nav.register') }} in a template: the text in this request's language (i18n_core.t)."""
    return i18n_core.t(g.get("lang"), key, default, **values)


app.jinja_env.globals["t"] = _jinja_t


@app.context_processor
def inject_in_app():
    """Owner 27 Dec 2026: pages can tell they are inside the phone/tablet app (its WebView sends
    "QumanityApp/<version>" in the user agent, app_shell_core). The homepage leaves out the About
    and Contact icons there, server-side, so they never flash."""
    return {"in_app": app_shell_core.is_app(request.headers.get("User-Agent", ""))}


@app.context_processor
def inject_language():
    """lang / html_dir for every template's <html lang dir> tag, text_dir for text blocks (Urdu
    text is right to left; the page layout stays left to right until mirroring is approved)."""
    lang = g.get("lang") or i18n_core.DEFAULT_LANG
    return {"lang": lang, "html_dir": i18n_core.page_dir(lang), "text_dir": i18n_core.text_dir(lang),
            "lang_signed_in": bool(g.get("lang_signed_in")), "i18n_version": i18n_core.catalog_version(),
            "ui_langs": _picker_languages, "ui_lang_note": _picker_note}


def _picker_user():
    """The signed-in member's language columns, read once per request for the menu."""
    if "lang_picker_user" not in g:
        conn = get_db()
        g.lang_picker_user = conn.execute(_LANG_USER_SQL, (session.get("user_id"),)).fetchone()
        conn.close()
    return g.lang_picker_user


def _picker_languages():
    """What templates/partials/_lang_picker.html lists (called from the template, so pages without
    a picker never pay for it): for a member, English + their own languages (i18n_core.ui_languages,
    owner decision L1); for a visitor, every ready language, each marked with its menu group."""
    if not g.get("lang_signed_in"):
        return i18n_core.public_languages()
    user = _picker_user()
    return i18n_core.ui_languages(user) if user else i18n_core.public_languages()


def _picker_note():
    """The one line under a member's menu when one of their own languages has no screens yet (owner
    decision L9), in the page's language; "" when nothing is waiting or for a visitor."""
    if not g.get("lang_signed_in"):
        return ""
    user = _picker_user()
    waiting = i18n_core.waiting_languages(user) if user else []
    if not waiting:
        return ""
    lang = g.get("lang") or i18n_core.DEFAULT_LANG
    names = ", ".join(w["native"] for w in waiting)
    only_english = len(i18n_core.ui_languages(user)) == 1
    key = "common.lang.waiting_english_shown" if only_english else "common.lang.waiting_more"
    default = ("{names}: being added. English is shown until then." if only_english
               else "More of your languages are being added: {names}.")
    return i18n_core.t(lang, key, default, names=names)


@app.after_request
def _touch_presence(response):
    """Unified Chat Architecture presence (2026-11-24): touches users.last_seen_at on every
    authenticated request -- the one write the whole presence feature costs; no dedicated
    heartbeat loop, see chat_core.py's own module docstring for why (status is computed live from
    this timestamp, never a separately stored, driftable value). Runs for both session and Bearer
    auth, since _app_token_auth()'s before_request already set session["user_id"] for a Bearer
    request too by the time this runs. Never lets a presence-write failure affect the actual
    response -- presence is advisory, a real request must never fail because of it."""
    uid = session.get("user_id")
    if uid is not None:
        try:
            conn = get_db()
            chat_core.touch_presence(conn, uid)
            conn.close()
        except Exception as e:
            print(f"[chat_core] presence touch failed for user_id={uid}: {e}")
    return response


# ---- Staff audit log (2026-12-03, Back Office step 4) ----
# Every successful staff write below is recorded in staff_actions (staff_core.py) after it
# answers 2xx: who, in which role, what, on which item, and the request body minus anything
# secret-looking. One table here instead of a call in each route, so a staff route added to this
# map later is covered without touching its body. Routes that know the before/after values log
# richer rows themselves and are NOT listed (api_admin_profile_decide, the staff-role routes).
# Value: (target_type, action) -- action is a string, or a function of the JSON body.

def _audit_decision(body):
    d = str(body.get("decision") or body.get("status") or "").lower()
    if d.startswith("approv") or d == "accept":
        return "approve"
    if d.startswith("reject") or d.startswith("deny") or d == "decline":
        return "reject"
    return d or "decide"


_AUDITED_ENDPOINTS = {
    "api_admin_account_decide": ("account_id_request", lambda b: "approve" if b.get("approve") else "reject"),
    "api_recover_id_decide": ("id_recovery", _audit_decision),
    "api_recover_id_reveal": ("id_recovery", "reveal"),
    "api_account_recovery_verify": ("account_recovery", "verify"),
    "api_account_recovery_reveal": ("account_recovery", "reveal"),
    "api_account_recovery_generate_pin": ("account_recovery", "reset_pin"),
    "api_admin_query_reply": ("query", "reply"),
    "api_admin_query_close": ("query", "close"),
    "api_admin_panel_council_reply": ("council_message", "reply"),
    "api_admin_panel_council_close": ("council_message", "close"),
    "api_admin_review_approve": ("logout_review", lambda b: "approve" if b.get("approved", True) else "reject"),
    "api_admin_election_approve": ("nomination", "approve"),
    "api_admin_election_reject": ("nomination", "reject"),
    "api_local_areas_decide_request": ("local_area_move", _audit_decision),
    "api_report_update": ("report", "reply"),
    "api_report_escalate": ("report", "escalate"),
    "api_agent_case_assign": ("case", "assign"),
    "api_agent_case_status": ("case", "status"),
    "api_agent_case_message": ("case", "reply"),
    "api_agent_case_resolve": ("case", "resolve"),
    "api_office_case_assign": ("case", "assign"),
    "api_office_case_escalate": ("case", "escalate"),
    "api_office_case_claim": ("case", "claim"),
    "api_agent_case_compass": ("case", "compass_task"),
    "api_agent_case_add_supplier": ("case", "add_supplier"),
    "api_agent_compass_done": ("compass_task", "done"),
    "api_admin_q_card_mark_paid": ("q_card", "mark_paid"),
    "api_admin_q_card_mark_free": ("q_card", "mark_free"),
    "api_admin_q_card_mark_delivered": ("q_card", "mark_delivered"),
    "api_admin_q_card_revoke": ("q_card", "revoke"),
    "api_admin_q_card_replace": ("q_card", "replace"),
    "api_admin_village_election_override": ("village_election", lambda b: "election_" + str(b.get("action") or "")),
}


def _actor_role(conn, user_id):
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return staff_core.primary_role(staff_core.roles_for(conn, user))


@app.after_request
def _staff_audit(response):
    spec = _AUDITED_ENDPOINTS.get(request.endpoint or "")
    uid = session.get("user_id")
    if not spec or uid is None or request.method != "POST" or not (200 <= response.status_code < 300):
        return response
    try:
        target_type, action = spec
        body = request.get_json(silent=True) or {}
        if callable(action):
            action = action(body)
        target_id = next(iter((request.view_args or {}).values()), None)
        conn = get_db()
        try:
            staff_core.log_action(conn, uid, _actor_role(conn, uid), action, target_type, target_id,
                                  after=body or None)
        finally:
            conn.close()
    except Exception as e:
        print(f"[staff_core] audit hook failed for {request.endpoint}: {e}")
    return response


@app.route("/")
def index():
    # Chat-as-Dashboard Phase 2 Step 2 (2026-11-24): an already-logged-in visitor landing on the
    # public marketing page (a bookmark, a shared link, the browser's own back button) goes
    # straight to their dashboard instead -- this page was never meant to be seen signed in.
    # Pre-existing gap, not introduced by this pivot; fixed here since it's one line.
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    # No public religion-based identity symbol or Poems Marquee exists on this page any more --
    # removed 2026-11-08 (owner legal decision; see the note above api_global_data() below).
    return render_template("home.html")


@app.route("/register")
def register():
    """Registration wizard: Step 1 (Private Account: personal details,
    contact info, password) -> Step 2 (Global Account: birth + present
    location, Continent -> Country; birth anywhere on Earth, present in one
    of the 10 Indian Sub-continent countries) -> Step 3 (Public Account:
    Zone/State/District/Tehsil/Village for India, each country's own tiers
    for the rest) -> Step 4 (Review & Submit). Kundali
    is not shown here -- see /dashboard after login.

    If the visitor is already signed in, they may be here to register someone else (a member
    with no smartphone) -- that person's name + Account ID is shown so the form can say who's
    registering them, and that logged-in id becomes the new member's referrer automatically
    (see api_auth_register's `helper_user_id`) -- no referral code to type in either direction.

    Separately (2026-10-25), the visitor's own 12-digit Public ID is passed through as
    `own_public_id` so the "Referred By" field on the normal (non-assisted) registration form
    can autofill with it -- a different, lower-trust referral path than the assisted flow above;
    see api_auth_register's `referred_by_public_id` handling."""
    helper = None
    own_public_id = None
    if session.get("user_id"):
        conn = get_db()
        row = conn.execute("SELECT name, account_id, public_id_12 FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        conn.close()
        if row:
            helper = {"name": row["name"], "account_id": row["account_id"]}
            # 2026-12-02: the permanent users.public_id_12 (the Q-Card number), no longer the
            # rotating account_ids.search_code -- see social_core.resolve_public_id().
            own_public_id = row["public_id_12"]
    # The mother-tongue menu reads static/data/languages.json itself (register.js, 2026-12-02).
    return render_template("register.html",
                           test_pin=os.environ.get("QM_TEST_PIN", ""), helper=helper, own_public_id=own_public_id,
                           allow_provisional_locations=provisional_location_core.allow_provisional_locations())


@app.route("/about")
def about():
    """About Qumanity (Quantum + Humanity): vision, architecture, identity,
    timelines, Qoins, Quantum Punch governance, status and roadmap -- written
    from Qumanity's founding manuscripts and briefs.

    UI/UX Phase 1 Step 4 (2026-12-25): a book in 10 chapters; the last is the full Founder's
    Message (founder_core) in the page language, English when that language has no translation."""
    conn = get_db()
    founder = founder_core.get_message(conn, g.get("lang") or i18n_core.DEFAULT_LANG)
    conn.close()
    return render_template("about.html", founder=founder)


@app.route("/founders-message")
def founders_message():
    """The Founder's Message now closes the About page (UI/UX Phase 1 Step 4, owner D8/plan):
    old links land there. A ?lang= on the old link is kept so the page opens in that language."""
    lang = request.args.get("lang")
    target = url_for("about", lang=lang) if lang else url_for("about")
    return redirect(target + "#founder", code=301)


@app.route("/app")
def download_app():
    """Android APK download link -- the APK exceeds GitHub's 100MB repo file limit, so as of
    2026-11-16 it's hosted as a GitHub Release asset instead of a static file here; /app just
    redirects there. Public, no login needed, same as every other download/landing link on the
    site."""
    return redirect(
        "https://github.com/sitaram-box/qumanity-web/releases/download/v1.0.5/"
        "application-5f9b2474-28ba-4610-a35f-c343f2bd547b.apk"
    )


# Bump this by hand whenever a new APK is released -- there is no build pipeline wiring it to the
# actual APK file, so it is only ever as current as whoever last edited this line (2026-11-16).
LATEST_APP_VERSION = "1.0.5"


@app.route("/api/app-version")
def api_app_version():
    """The Phone App's own update-check call: compares its installed version against
    LATEST_APP_VERSION and, if it's behind, sends the member to download_url (the same /app route
    above) to get the current APK. Public, no login needed -- a signed-out user on a stale app
    install still needs to know an update exists before they can even log in."""
    return jsonify({"latest_version": LATEST_APP_VERSION, "download_url": "https://qumanity.in/app"})


# The date the Privacy Policy and Terms text last changed (P0-5, 2026-12-24). Edit it by hand in
# the same commit as any change to templates/privacy.html or templates/terms.html. It used to be
# the render date, which told readers the text changed every day.
LEGAL_PAGES_UPDATED = "2026-12-24"


@app.route("/privacy")
def privacy_policy():
    """Public Privacy Policy page (2026-11-11, DPG Phase 0 Product Truth Audit, finding C33):
    register.html's consent line linked here from a placeholder `href="#"` with no page behind it.
    Static content, same pattern as the copyright notices below -- updated by hand when the
    policy's substance changes, not computed from any other module. `updated` is
    LEGAL_PAGES_UPDATED, the date the text last changed."""
    return render_template("privacy.html", updated=LEGAL_PAGES_UPDATED)


@app.route("/terms")
def terms_of_service():
    """Public Terms of Service page (2026-11-11, same fix as /privacy above). Same pattern:
    static content, hand-maintained, `updated` = LEGAL_PAGES_UPDATED."""
    return render_template("terms.html", updated=LEGAL_PAGES_UPDATED)


@app.route("/community-rules")
def community_rules():
    """Public Community rules page + Grievance Officer (2026-12-24, launch items P1-6 / IT Rules
    Rule 3(2)): owner-approved wording, static and hand-maintained like /terms. The Grievance
    Officer block is a partial shared with /terms."""
    return render_template("community_rules.html", updated=LEGAL_PAGES_UPDATED)


@app.route("/copyright/gita-press")
def copyright_gita_press():
    """Public transparency notice: the status of the Gita Press Hindi Vinaya Patrika translation
    (Hanuman Prasad Poddar's, in copyright in India until 1 Jan 2032 -- see
    docs/marquee_poems_archive/README.md). No permission has been granted, nothing from it is
    reproduced anywhere on the site, and the marquee's current Hindu content is the separate,
    newly-written Poems/hindu_original/ collection instead -- never relabelled as Vinaya Patrika.
    Public, no login needed, same pattern as /founders-message."""
    return render_template("copyright_gita_press.html")


@app.route("/copyright/religious-texts")
def copyright_religious_texts():
    """Public transparency notice (2026-11-02) covering all six current religious-text rights
    questions the Marquee's content depends on -- the Gita Press page above covers only the first
    of these in depth; this page is the general, always-current summary of every tradition's
    status, approved or pending. Static content (the six areas' status text is written here, not
    computed from religious_text_core.py) -- when a collection's rights_status changes, this page
    is updated by hand, the same editorial process as the Gita Press page. Public, no login
    needed, same pattern as /founders-message and /copyright/gita-press. See
    docs/marquee_religious_text_sources.md for the full research trail behind every claim here."""
    return render_template("copyright_religious_texts.html")


@app.route("/demo/rohini-sector-24")
def demo_rohini_sector_24():
    """Public, read-only, fully synthetic product demo for the Hacker-News "Show HN" launch
    (2026-11-15 Phase 1/2 brief). No login, no session read, no database access anywhere in this
    function, and no import here from board_core/family_core/election_core or any other
    database-touching module -- demo_data.py is the only source of everything this page renders.
    Same public-route pattern as /copyright/gita-press and /copyright/religious-texts above."""
    return render_template("demo_rohini_sector_24.html", demo=demo_data.get_demo_context())


@app.route("/api/founder-message")
def api_founder_message():
    conn = get_db()
    message = founder_core.get_message(conn, request.args.get("lang", "en"))
    conn.close()
    if not message:
        return jsonify({"error": "No message published"}), 404
    return jsonify(message)


@app.route("/elements")
def elements_dashboard():
    """Elemental Dashboard: location-level selector over the Fire/Earth/
    Air/Water distribution of registered users, plus the lunar timeline."""
    return render_template("elements.html")


@app.route("/india-map")
def india_map_demo():
    """Standalone demo of the India Zone/State map component (Part 3 of
    the Public Location Selection Tool brief) — the same component is
    also embedded in the registration wizard's India location sub-flow."""
    return render_template("india_map.html")


@app.route("/location-select")
def location_select_demo():
    """Standalone demo of the full Location Selection Tool: India map ->
    Zone/State/District/Tehsil nested tabs with clear buttons (Part 4)."""
    return render_template("location_select.html")


@app.route("/kundali/<int:user_id>")
@login_required
def kundali_view(user_id):
    """A member's private kundali view. Access rule: a member may only view their own
    chart -- any other user_id is refused with 403, since this page also shows the
    member's name."""
    if user_id != session["user_id"]:
        return jsonify({"error": "Forbidden"}), 403
    conn = get_db()
    user = conn.execute("SELECT name FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if not user:
        return render_template("kundali_not_found.html", user_id=user_id), 404
    return render_template("kundali_view.html", user_id=user_id, name=user["name"])


PIN_MAX_TRIES = 5
PIN_LOCK_MINUTES = 15

# Item 5: PIN is exactly 5 characters -- digits, letters, or a mix of letters/numbers/
# special chars -- but rejects an all-special-character PIN (at least one letter or
# digit required). Case-sensitive; never normalized for storage.
PIN_RE = re.compile(r"""^(?=.*[A-Za-z0-9])[A-Za-z0-9!@#$%^&*()_+\-=\[\]{}|;:'",.<>/?]{5}$""")
PIN_FORMAT_ERROR = (
    "PIN must be 5 characters. It can include numbers, letters, or special "
    "characters — but not all special characters."
)


def verify_user_pin_and_login(conn, user, pin: str):
    """The shared PIN-check/lockout/sign-in core, extracted unchanged from /login's own inline
    logic (2026-11-15, Q-Card Stage 1) -- so the upcoming card-login route can reuse it instead
    of a second PIN-check implementation. Every line below is moved verbatim from /login, not
    rewritten; only the private_id_9digit lookup and the request-format validation that used to
    precede it stay in /login itself, since the card-login route resolves its own user row a
    different way (by a card's token_hash, not by private_id_9digit) -- this function starts
    from an ALREADY-RESOLVED `user` row (id/pin_hash/pin_fails/pin_locked_until columns,
    is_removed=0 already filtered by the caller) and never looks a user up itself.

    Returns (True, None) on success: pin_fails/pin_locked_until reset, Qmail auto-activated,
    session["user_id"] set -- exactly what /login always did, in the same order. Returns
    (False, (body, status_code)) on failure, where `body` is the same plain dict /login's own
    inline code always built (the caller wraps it in jsonify() itself, same as before) and
    `status_code` is the same 429 or 401 /login always returned for that case. Does not call
    conn.commit()/conn.close() any differently than /login's own inline code already did at each
    point -- commits happen here (unchanged positions), conn.close() stays each caller's own
    responsibility, exactly as before this extraction."""
    generic = {"error": "Invalid Private ID or PIN"}, 401
    now = dt.datetime.now(dt.timezone.utc)
    if user and user["pin_locked_until"] and dt.datetime.fromisoformat(user["pin_locked_until"]) > now:
        return False, ({"error": "Too many wrong PINs. Try again in a few minutes."}, 429)
    if not user or not user["pin_hash"] or not check_password_hash(user["pin_hash"], pin):
        if user:
            fails = (user["pin_fails"] or 0) + 1
            lock = (now + dt.timedelta(minutes=PIN_LOCK_MINUTES)).isoformat() if fails >= PIN_MAX_TRIES else None
            conn.execute("UPDATE users SET pin_fails = ?, pin_locked_until = ? WHERE id = ?", (0 if lock else fails, lock, user["id"]))
            conn.commit()
        return False, generic
    conn.execute("UPDATE users SET pin_fails = 0, pin_locked_until = NULL WHERE id = ?", (user["id"],))
    conn.commit()
    # Hybrid Qmail addressing: a no-op for anyone already activated (manually or automatically);
    # for an existing member who somehow still has none, this is the other of the two entry
    # points Part 4 requires (registration being the first) -- never fails the login itself.
    try:
        qmail_core.auto_activate(conn, user["id"])
    except Exception as e:
        print(f"[qmail] auto-activation on login failed for user_id={user['id']}: {e}")
    session["user_id"] = user["id"]
    session.pop("qm_checklist_skipped", None)  # a skipped Getting started checklist comes back at each sign-in
    _record_device(conn, user["id"])
    return True, None


def _record_device(conn, user_id):
    """Random device number (device_core.py, duplicate check only): the qm_device cookie, or the
    phone app's X-QM-Device install ID. Never fails a sign-in."""
    try:
        token = request.cookies.get(device_core.COOKIE) or request.headers.get(device_core.HEADER)
        device_core.record(conn, user_id, token, app.secret_key)
    except Exception as e:
        print(f"[device] could not record for user_id={user_id}: {e}")


@app.after_request
def _device_cookie(response):
    """Sets the random first-party qm_device cookie once (device_core.py). Not on static files."""
    if not request.cookies.get(device_core.COOKIE) and not request.path.startswith("/static/"):
        response.set_cookie(device_core.COOKIE, device_core.new_token(), max_age=device_core.MAX_AGE,
                            httponly=True, samesite="Lax", secure=request.is_secure)
    return response


@app.route("/login", methods=["GET", "POST"])
def login():
    """Sign in with the 9-digit Private ID and a 5-digit PIN. Five wrong PINs lock that ID for 15 minutes.
    The POST half is a JSON API only now -- called by the homepage hero sign-in box
    (home_signin.js) and the About page's Sign In popup (about_signin.js). The standalone
    login.html page is retired (2026-12-01, Layout & Flow fixes): a GET here just bounces to the
    homepage's own sign-in section instead of rendering a page that no longer exists, so any
    lingering `url_for('login')` link elsewhere in the app keeps working, just via the homepage."""
    if request.method == "GET":
        return redirect(url_for("index") + "#hm-signin-slot")

    data = request.get_json(silent=True) or request.form
    code = re.sub(r"\D", "", data.get("private_id") or "")
    pin = (data.get("pin") or "").strip()
    generic = jsonify({"error": "Invalid Private ID or PIN"}), 401
    if not re.fullmatch(r"\d{9}", code) or not PIN_RE.fullmatch(pin):
        return generic
    conn = get_db()
    # is_removed=0 is filtered right here, not checked after the fact -- a retired account
    # (scripts/retire_stray_demo_accounts.py and the generic "RETIRE THE TEST ACCOUNTS" flow use
    # this flag everywhere else already) must fail exactly like a wrong Private ID: same generic
    # error below, never a hint that the account exists but was retired (2026-10-28 security fix).
    user = conn.execute(
        "SELECT id, pin_hash, pin_fails, pin_locked_until FROM users WHERE private_id_9digit = ? AND is_removed = 0",
        (code,),
    ).fetchone()
    ok, error = verify_user_pin_and_login(conn, user, pin)
    if not ok:
        conn.close()
        body, status_code = error
        return jsonify(body), status_code
    body = {"status": "success", "redirect": url_for("dashboard")}
    # Homepage "Remember my ID on this device" (owner, 2026-12-26): the browser that has just
    # proved the PIN gets this member's own name, Public ID and Account ID, so it can offer them
    # in Registration's "Referred by" list. Never the Private ID or the PIN.
    if data.get("referrer_card"):
        card = conn.execute("SELECT name, public_id_12, account_id FROM users WHERE id = ?", (user["id"],)).fetchone()
        if card and card["public_id_12"]:
            body["referrer_card"] = {"name": card["name"], "public_id": card["public_id_12"], "account_id": card["account_id"] or ""}
    conn.close()
    if data.get("client") == "app":
        body["token"] = _issue_app_token(user["id"], user["pin_hash"])
    return jsonify(body)


# ---- Q-Cards (2026-11-15, Stage 2): scan a card's token, confirm whose card it is, sign in with
# the PIN. Public, no session, enumeration-safe -- every non-active token (unknown, malformed,
# revoked, replaced, still pending_payment) produces the IDENTICAL response, never a hint which
# case it is. See q_card_core.resolve_token()'s own docstring for why a replaced token is refused
# outright rather than forwarded to its replacement. ----

_QCARD_GENERIC = {"ok": False}, 200


@app.route("/api/card/<token>")
def api_card_resolve(token):
    """Scan step 1: resolve the token, confirm whose card this is, before asking for a PIN.
    Deliberately returns only the first name -- enough for the person holding the card to
    recognize it as theirs, nothing else (not the full name, not any account identifier) -- same
    200 status and same {"ok": false} body for every failure case, so neither the HTTP status nor
    the body shape is itself a signal."""
    conn = get_db()
    try:
        card = q_card_core.resolve_token(conn, token)
    finally:
        conn.close()
    if not card:
        return jsonify(_QCARD_GENERIC[0]), _QCARD_GENERIC[1]
    first_name = (card["name"] or "").split()[0] if (card["name"] or "").split() else ""
    return jsonify({"ok": True, "first_name": first_name})


@app.route("/api/card-login", methods=["POST"])
def api_card_login():
    """Scan step 2: token + PIN together, in one call -- the resolved user_id is never sent to
    the client in between (see api_card_resolve() above). Reuses verify_user_pin_and_login()
    unchanged (Stage 1) for the actual PIN check, lockout, and sign-in -- this route's own code
    is only the token->user resolution; no second PIN check exists anywhere in it."""
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip()
    pin = (data.get("pin") or "").strip()
    conn = get_db()
    card = q_card_core.resolve_token(conn, token)
    if not card:
        conn.close()
        return jsonify(_QCARD_GENERIC[0]), _QCARD_GENERIC[1]
    user = conn.execute(
        "SELECT id, pin_hash, pin_fails, pin_locked_until FROM users WHERE id = ? AND is_removed = 0",
        (card["user_id"],),
    ).fetchone()
    ok, error = verify_user_pin_and_login(conn, user, pin)
    if not ok:
        conn.close()
        body, status_code = error
        return jsonify(body), status_code
    conn.close()
    body = {"status": "success", "redirect": url_for("dashboard")}
    if data.get("client") == "app":
        body["token"] = _issue_app_token(user["id"], user["pin_hash"])
    return jsonify(body)


# ---- Q-Cards (Stage 3): Admin-only management actions -- mark paid, mark free, mark delivered,
# revoke, replace, list pending. Gated on _is_admin() (the global Founder/Admin), not the broader
# _is_admin_panel_user() scope that also admits a village council head -- the ₹11 fee and
# free-grant decisions stay with the Founder, never delegated to a council seat. ----

@app.route("/api/admin/q-cards/pending")
@login_required
def api_admin_q_cards_pending():
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        cards = q_card_core.list_pending(conn)
    finally:
        conn.close()
    return jsonify({"cards": cards})


@app.route("/api/admin/q-cards/<int:card_id>/mark-paid", methods=["POST"])
@login_required
def api_admin_q_card_mark_paid(card_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        q_card_core.mark_paid(conn, card_id, data.get("method"), data.get("reference"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/q-cards/<int:card_id>/mark-free", methods=["POST"])
@login_required
def api_admin_q_card_mark_free(card_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        reason = q_card_core.mark_free(conn, card_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok", "free_reason": reason})


@app.route("/api/admin/q-cards/<int:card_id>/mark-delivered", methods=["POST"])
@login_required
def api_admin_q_card_mark_delivered(card_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        q_card_core.mark_delivered(conn, card_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/q-cards/<int:card_id>/revoke", methods=["POST"])
@login_required
def api_admin_q_card_revoke(card_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        q_card_core.revoke(conn, card_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/q-cards/<int:card_id>/replace", methods=["POST"])
@login_required
def api_admin_q_card_replace(card_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        new_card = q_card_core.replace(conn, card_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(new_card), 201


@app.route("/forgot-pin")
def forgot_pin_page():
    return render_template("forgot_pin.html")


@app.route("/recover-id")
def recover_id_page():
    return render_template("recover_id.html")


@app.route("/logout")
def logout():
    """Redirects to the Homepage, not the retired /login page (2026-12-01, Layout & Flow fixes) --
    sign-in lives in the homepage's hero section now (see login()'s own docstring, above)."""
    session.pop("user_id", None)
    session.pop("qm_checklist_skipped", None)
    return redirect(url_for("index"))


@app.route("/api/user/review-status")
@login_required
def api_user_review_status():
    """Item 10c: has this user already rated/reviewed this lunar cycle? Drives whether the
    Logout flow shows the Rating screen or skips straight to the confirm popup."""
    from lunar_calendar import get_current_cycle_id
    cycle_id = get_current_cycle_id()
    conn = get_db()
    reviewed = logout_review_core.has_reviewed(conn, session["user_id"], cycle_id)
    conn.close()
    return jsonify({"cycle_id": cycle_id, "reviewed": reviewed})


@app.route("/api/user/review", methods=["POST"])
@login_required
def api_user_review_submit():
    """Item 10c: save this cycle's logout rating/review (Submit only -- Skip never calls this,
    so skipping never counts as a review and never blocks a future prompt this same cycle)."""
    from lunar_calendar import get_current_cycle_id
    data = request.get_json(silent=True) or {}
    rating = data.get("rating")
    if rating is not None:
        try:
            rating = int(rating)
        except (TypeError, ValueError):
            return jsonify({"error": "rating must be a number 1-5"}), 400
        if not (1 <= rating <= 5):
            return jsonify({"error": "rating must be between 1 and 5"}), 400
    review = (data.get("review") or "").strip()[:500] or None
    cycle_id = get_current_cycle_id()
    conn = get_db()
    logout_review_core.save_review(conn, session["user_id"], cycle_id, rating, review)
    conn.close()
    return jsonify({"status": "ok", "cycle_id": cycle_id})


@app.route("/api/admin/logout-reviews")
@login_required
def api_admin_logout_reviews():
    """Item 10d: admin-only view of this (or any) cycle's logout reviews -- no UI yet, just the
    API, for a future dashboard widget. Named distinctly from the pre-existing
    /api/admin/reviews (review_core.py's one-time app_reviews / onboarding-tour rating) --
    a different, unrelated system; this one is the per-lunar-cycle logout gate (Item 10)."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    from lunar_calendar import get_current_cycle_id
    cycle_id = request.args.get("cycle_id") or get_current_cycle_id()
    conn = get_db()
    result = logout_review_core.admin_summary(conn, cycle_id)
    conn.close()
    return jsonify(result)


def _location_display(location: dict, conn=None, lang_code: str | None = None) -> str:
    """conn + lang_code are optional and both required together: pass the caller's own open
    connection and the viewing user's preferred_language to get each node lazily translated
    (location_i18n_core.get_or_translate_location_name) instead of the raw English name. Omit
    both (the default) for English-only call sites, e.g. the admin panel feed, unchanged."""
    nodes = [location.get(key) for key in ("continent", "country", "state", "district", "tehsil", "village")]
    nodes = [n for n in nodes if n and n.get("name")]
    local = {}
    if conn is not None and lang_code:
        # One batch for the whole chain (localization Step 5), not one lookup per level.
        local = location_i18n_core.translate_many(conn, [(n.get("id"), n["name"]) for n in nodes], lang_code)
    parts = [local.get(n.get("id")) or n["name"] for n in nodes]
    return " › ".join(parts) if parts else "—"


@app.route("/api/timebox")
@login_required
def api_timebox():
    conn = get_db()
    user = _current_user_row(conn)
    conn.close()
    return jsonify(timebox_core.timebox(json.loads(user["present_location_json"])))


# ---- Collective Board (posts voted up from Village to Earth) and Q-Punch council ----

def _board_user():
    conn = get_db()
    board_core.ensure_tables(conn)
    board_core.ensure_sub_tables(conn)
    user = _current_user_row(conn)
    return conn, user, json.loads(user["present_location_json"])


def _board_error(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
    return wrapper


@app.route("/api/board/<level>")
@login_required
@_board_error
def api_board(level):
    if level not in board_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    conn, user, loc = _board_user()
    view = board_core.board_view(conn, user["id"], loc, level, is_admin=_is_admin())
    if view is not None:
        # 2026-10-28: seed the Founder's welcome post the first time anyone finds this village's
        # board empty -- gated on board_view()'s own empty_prompt (not re-checked here), so this
        # never writes once a village has real activity. seed_welcome_post() is itself idempotent
        # (content-keyed), so calling it on every empty view until someone actually posts is safe.
        if view["empty_prompt"] is not None:
            founder_core.seed_welcome_post(conn, loc, level)
        can_publish = announcements_core.can_publish_announcement(conn, user["id"], view["group_id"], view["level"], _is_admin())
        view["can_publish_announcement"] = can_publish
        view["announcements"] = announcements_core.list_for_location(conn, user["id"], view["level"], view["group_id"], limit=5)
        # Same check as can_publish_announcement -- "is this user council (or admin) of this
        # location" is identical logic for both features at village level, and both fall back
        # to the same admin-only gate everywhere else (docs/reports_design.md §2).
        view["can_view_report_inbox"] = can_publish
        # Drives static/js/board.js's Admin-only "Mark as test" checkbox (file 5) -- the client's
        # own is_admin flag is display-only; the real gate is api_board_post()'s own _is_admin()
        # check, which never trusts anything the client sends.
        view["is_admin"] = _is_admin()
        # Board translation Step 4: each post's language and, when it differs from the reader's
        # mother tongue, the language its "Translate to ..." link offers (additive fields).
        board_translate_core.decorate(view["posts"], user)
    conn.close()
    if view is None:
        return jsonify({"error": "You have no group at this level"}), 404
    # The board's place name in the member's language: group_local (localization Step 5).
    return jsonify(_with_local_names(view))


def _user_location_chain(user) -> list[tuple[str, str]]:
    """The user's own location lineage as (level, id) pairs -- Earth/Continent/Country come from
    birth_location_json, Zone..Village from present_location_json, matching the Global-tab-uses-
    birth / Public-tab-uses-present split used everywhere else in this file. Skips any level the
    user doesn't have (e.g. no zone..village for a user outside the Indian sub-continent)."""
    birth = json.loads(user["birth_location_json"] or "{}")
    present = json.loads(user["present_location_json"] or "{}")
    chain = [("earth", "EARTH")]
    if birth.get("continent"):
        chain.append(("continent", birth["continent"]["id"]))
    if birth.get("country"):
        chain.append(("country", birth["country"]["id"]))
    for level in ("zone", "state", "district", "tehsil", "village"):
        if present.get(level):
            chain.append((level, present[level]["id"]))
    return chain


@app.route("/api/announcements", methods=["POST"])
@login_required
def api_create_announcement():
    data = request.get_json(silent=True) or {}
    location_id, location_level = data.get("location_id"), data.get("location_level")
    body = (data.get("body") or "").strip()
    if location_level not in announcements_core.LEVELS or not location_id or not body:
        return jsonify({"error": "location_id, location_level and body are required"}), 400
    conn = get_db()
    user = _current_user_row(conn)
    admin = _is_admin()
    allowed = announcements_core.can_publish_announcement(conn, user["id"], location_id, location_level, admin)
    if not allowed:
        conn.close()
        return jsonify({"error": "Only council members of this location can publish an announcement"}), 403
    if admin and location_level != "village":
        app.logger.info(
            "Announcement published at %s level (%s) via admin fallback -- no elected council exists there yet (user %s)",
            location_level, location_id, user["id"],
        )
    ann_id = announcements_core.create(
        conn, user["id"], location_id, location_level,
        (data.get("title") or "").strip() or None, body, (data.get("image_url") or "").strip() or None,
    )
    row = conn.execute("SELECT created_at FROM announcements WHERE id = ?", (ann_id,)).fetchone()
    conn.close()
    return jsonify({"id": ann_id, "created_at": row["created_at"]})


@app.route("/api/announcements/<level>/<path:location_id>")
@login_required
def api_list_announcements(level, location_id):
    if level not in announcements_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    limit = min(int(request.args.get("limit", 20)), 50)
    conn = get_db()
    user = _current_user_row(conn)
    items = announcements_core.list_for_location(conn, user["id"], level, location_id, limit=limit)
    conn.close()
    return jsonify({"announcements": items})


@app.route("/api/announcements/<int:ann_id>/read", methods=["POST"])
@login_required
def api_read_announcement(ann_id):
    conn = get_db()
    user = _current_user_row(conn)
    row = conn.execute("SELECT id FROM announcements WHERE id = ?", (ann_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Unknown announcement"}), 404
    announcements_core.mark_read(conn, user["id"], ann_id)
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/announcements/unread-count")
@login_required
def api_announcements_unread_count():
    conn = get_db()
    user = _current_user_row(conn)
    total = announcements_core.unread_count(conn, user["id"], _user_location_chain(user))
    conn.close()
    return jsonify({"total": total})


@app.route("/api/announcements/unread-recent")
@login_required
def api_announcements_unread_recent():
    limit = min(int(request.args.get("limit", 5)), 20)
    conn = get_db()
    user = _current_user_row(conn)
    items = announcements_core.unread_recent(conn, user["id"], _user_location_chain(user), limit=limit)
    conn.close()
    return jsonify({"announcements": items})


def _local_areas(conn):
    local_area_core.ensure_tables(conn)
    return conn


@app.route("/api/local-areas/list")
@login_required
def api_local_areas_list():
    village_id = request.args.get("village_id")
    if not village_id:
        return jsonify({"error": "village_id is required"}), 400
    conn = _local_areas(get_db())
    result = local_area_core.list_local_areas(conn, session["user_id"], village_id, _is_admin())
    conn.close()
    return jsonify(result)


@app.route("/api/local-areas/<int:local_area_id>/members")
@login_required
@_board_error
def api_local_areas_members(local_area_id):
    conn = _local_areas(get_db())
    try:
        members = local_area_core.members_of(conn, local_area_id)
    finally:
        conn.close()
    return jsonify({"members": members})


@app.route("/api/local-areas/requests")
@login_required
@_board_error
def api_local_areas_pending_requests():
    village_id = request.args.get("village_id")
    if not village_id:
        return jsonify({"error": "village_id is required"}), 400
    conn = _local_areas(get_db())
    try:
        requests_ = local_area_core.list_pending_move_requests(conn, session["user_id"], village_id, _is_admin())
    finally:
        conn.close()
    return jsonify({"requests": requests_})


@app.route("/api/local-areas/<int:local_area_id>/chat", methods=["GET", "POST"])
@login_required
@_board_error
def api_local_areas_chat(local_area_id):
    conn = _local_areas(get_db())
    try:
        if request.method == "POST":
            local_area_core.send_message(
                conn, session["user_id"], local_area_id, (request.get_json(silent=True) or {}).get("text"), _is_admin(),
            )
            return jsonify({"status": "ok"}), 201
        return jsonify(local_area_core.chat_messages(conn, session["user_id"], local_area_id, _is_admin()))
    finally:
        conn.close()


@app.route("/api/local-areas/create", methods=["POST"])
@login_required
@_board_error
def api_local_areas_create():
    data = request.get_json(silent=True) or {}
    conn = _local_areas(get_db())
    try:
        local_area_id = local_area_core.create_local_area(
            conn, session["user_id"], data.get("village_id"), data.get("name"), _is_admin(),
        )
    finally:
        conn.close()
    return jsonify({"id": local_area_id}), 201


@app.route("/api/local-areas/join", methods=["POST"])
@login_required
@_board_error
def api_local_areas_join():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    local_area_core.ensure_tables(conn)
    try:
        user = _current_user_row(conn)
        present_location = json.loads(user["present_location_json"] or "{}")
        result = local_area_core.join_local_area(conn, user["id"], data.get("local_area_id"), present_location)
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/local-areas/request-move", methods=["POST"])
@login_required
@_board_error
def api_local_areas_request_move():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    local_area_core.ensure_tables(conn)
    try:
        user = _current_user_row(conn)
        present_location = json.loads(user["present_location_json"] or "{}")
        result = local_area_core.request_move(conn, user["id"], data.get("to_local_area_id"), present_location)
    finally:
        conn.close()
    status = 200 if result.get("status") == "already_pending" else 201
    return jsonify(result), status


@app.route("/api/local-areas/leave", methods=["POST"])
@login_required
@_board_error
def api_local_areas_leave():
    conn = _local_areas(get_db())
    try:
        local_area_core.leave_local_area(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/local-areas/requests/<int:request_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_local_areas_decide_request(request_id):
    data = request.get_json(silent=True) or {}
    conn = _local_areas(get_db())
    try:
        local_area_core.decide_move_request(
            conn, session["user_id"], request_id, data.get("decision"), _is_admin(),
        )
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/reports", methods=["POST"])
@login_required
def api_create_report():
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()
    if not body or len(body) > 2000:
        return jsonify({"error": "A report must be 1-2000 characters"}), 400
    conn = get_db()
    user = _current_user_row(conn)
    present = json.loads(user["present_location_json"] or "{}")
    village = present.get("village")
    if not village:
        conn.close()
        return jsonify({"error": "You need a present Village to submit a Report"}), 400
    result = reports_core.create(conn, user["id"], village["id"], body, bool(data.get("anonymous")))
    conn.close()
    return jsonify(result)


@app.route("/api/reports/mine")
@login_required
def api_reports_mine():
    conn = get_db()
    user = _current_user_row(conn)
    items = reports_core.list_mine(conn, user["id"])
    conn.close()
    return jsonify({"reports": items})


@app.route("/api/reports/inbox")
@login_required
def api_reports_inbox():
    location_level = request.args.get("location_level")
    location_id = request.args.get("location_id")
    if not location_level or not location_id:
        return jsonify({"error": "location_level and location_id are required"}), 400
    conn = get_db()
    user = _current_user_row(conn)
    admin = _is_admin()
    if not reports_core.is_holder_council(conn, user["id"], location_level, location_id, admin):
        conn.close()
        return jsonify({"error": "Only the council (or admin) holding this location can view its inbox"}), 403
    items = reports_core.list_inbox(conn, location_level, location_id)
    conn.close()
    return jsonify({"reports": items})


@app.route("/api/reports/<int:report_id>")
@login_required
def api_report_detail(report_id):
    conn = get_db()
    user = _current_user_row(conn)
    admin = _is_admin()
    report = reports_core.get(conn, report_id)
    if report is None:
        conn.close()
        return jsonify({"error": "Unknown report"}), 404
    if not reports_core.can_view(conn, user["id"], report, admin):
        conn.close()
        return jsonify({"error": "You can't view this report"}), 403
    masked = reports_core.mask_identity(conn, report, user["id"], admin)
    masked["updates"] = reports_core.updates_for(conn, report_id)
    masked["is_owner"] = str(report["user_id"]) == str(user["id"])
    masked["is_holder"] = reports_core.is_holder_council(conn, user["id"], report["current_holder_level"], report["current_holder_id"], admin)
    conn.close()
    return jsonify(masked)


@app.route("/api/reports/<int:report_id>/update", methods=["POST"])
@login_required
def api_report_update(report_id):
    data = request.get_json(silent=True) or {}
    update_type = data.get("update_type")
    conn = get_db()
    user = _current_user_row(conn)
    admin = _is_admin()
    report = reports_core.get(conn, report_id)
    if report is None:
        conn.close()
        return jsonify({"error": "Unknown report"}), 404
    if not reports_core.is_holder_council(conn, user["id"], report["current_holder_level"], report["current_holder_id"], admin):
        conn.close()
        return jsonify({"error": "Only the council (or admin) currently holding this report can respond"}), 403
    try:
        reports_core.add_update(
            conn, report_id, user["id"], "admin" if admin else "council_member",
            update_type, (data.get("message") or "").strip() or None, data.get("new_deadline"),
        )
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/reports/<int:report_id>/escalate", methods=["POST"])
@login_required
def api_report_escalate(report_id):
    conn = get_db()
    user = _current_user_row(conn)
    admin = _is_admin()
    report = reports_core.get(conn, report_id)
    if report is None:
        conn.close()
        return jsonify({"error": "Unknown report"}), 404
    if not reports_core.is_holder_council(conn, user["id"], report["current_holder_level"], report["current_holder_id"], admin):
        conn.close()
        return jsonify({"error": "Only the council (or admin) currently holding this report can escalate it"}), 403
    try:
        new_level, new_holder_id, is_fallback = reports_core.escalate(
            conn, report_id, user["id"], "admin" if admin else "council_member",
        )
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    if is_fallback:
        app.logger.info(
            "[reports] Report %s escalated to %s -- no elected council, falling back to Admin",
            report_id, new_level,
        )
    conn.close()
    return jsonify({"current_holder_level": new_level, "current_holder_id": new_holder_id})


# ---- Qumanity Economic Engine: Cases (Member/Agent/Supplier) (2026-11-25) ----
# See docs/economic_engine_phase1_design_2026_11_25.md for the full design. case_core.py owns
# every authority check and state-transition rule; these routes only parse the request, call it,
# and translate its exceptions -- same division of responsibility as every other *_core.py module
# in this file (reports_core, board_core, etc.).

def _case_error(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
    return wrapper


@app.route("/api/cases/create", methods=["POST"])
@login_required
@_case_error
def api_cases_create():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    user = _current_user_row(conn)
    present = json.loads(user["present_location_json"] or "{}")
    village = present.get("village")
    if not village:
        conn.close()
        return jsonify({"error": "You need a present Village to open a Case"}), 400
    case = case_core.create_case(conn, user["id"], data.get("case_type"), village["id"], data.get("subject"))
    conn.close()
    return jsonify(case)


@app.route("/api/cases/my-cases")
@login_required
def api_cases_mine():
    conn = get_db()
    case_core.ensure_tables(conn)
    cases = case_core.list_for_member(conn, session["user_id"], active_only=request.args.get("all") != "1")
    conn.close()
    return jsonify({"cases": cases})


@app.route("/api/cases/<int:case_id>/logs")
@login_required
@_case_error
def api_case_logs(case_id):
    conn = get_db()
    case_core.ensure_tables(conn)
    logs = case_core.logs_for(conn, case_id, session["user_id"], _is_admin())
    conn.close()
    return jsonify({"logs": logs})


@app.route("/api/cases/<int:case_id>/message", methods=["POST"])
@login_required
@_case_error
def api_case_message(case_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    comment = case_core.add_comment(conn, case_id, session["user_id"], data.get("message"), _is_admin())
    conn.close()
    return jsonify(comment)


@app.route("/api/cases/<int:case_id>/pay", methods=["POST"])
@login_required
@_case_error
def api_case_pay(case_id):
    """The Member UI's "Pay to Escrow" button (2026-11-25): locks `amount` Qoins into this
    Case's escrow. Only the Case's own Member may call this, and only while it's in
    'pending_payment' -- both enforced by case_core.update_status() itself (the narrow
    'is_member_paying' exception added alongside this route), not re-checked here."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    case = case_core.update_status(
        conn, case_id, "in_progress", session["user_id"], "member", _is_admin(),
        escrow_amount=data.get("amount"),
    )
    conn.close()
    return jsonify(case)


@app.route("/api/agent/cases")
@login_required
@_case_error
def api_agent_cases():
    conn = get_db()
    case_core.ensure_tables(conn)
    cases = case_core.list_for_agent(conn, session["user_id"])
    conn.close()
    return jsonify({"cases": cases})


@app.route("/api/agent/cases/<int:case_id>/assign", methods=["POST"])
@login_required
@_case_error
def api_agent_case_assign(case_id):
    """Claim a case -- the Agent assigns themselves. An Agent assigning someone ELSE, or this
    location's council/Founder assigning a specific Agent, both go through the same
    case_core.assign_agent() but aren't exposed as a route yet -- nothing in this pass's brief
    asked for that UI."""
    conn = get_db()
    case_core.ensure_tables(conn)
    case = case_core.assign_agent(conn, case_id, session["user_id"], session["user_id"], _is_admin())
    conn.close()
    return jsonify(case)


@app.route("/api/agent/cases/<int:case_id>/status", methods=["POST"])
@login_required
@_case_error
def api_agent_case_status(case_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    if data.get("status") == "escalated" and not _is_admin():
        # Owner rule (2026-12-04): Agents don't escalate; their Manager or the village council
        # head does, from the Back Office (POST /api/office/cases/<id>/escalate).
        _, viewer = _office_viewer(conn)
        current = case_core.get_case(conn, case_id)
        if current and not office_core.can_escalate_case(viewer, current):
            conn.close()
            return jsonify({"error": "Ask your Manager to escalate this case"}), 403
    case = case_core.update_status(
        conn, case_id, data.get("status"), session["user_id"], "agent", _is_admin(),
        message=data.get("message"), escrow_amount=data.get("escrow_amount"),
    )
    conn.close()
    return jsonify(case)


@app.route("/api/agent/cases/<int:case_id>/message", methods=["POST"])
@login_required
@_case_error
def api_agent_case_message(case_id):
    """The Agent Dashboard's own composer (2026-11-25) -- posts to the same Case Chat
    /api/cases/<id>/message does, but passes prefer_role='agent' so a user who happens to be
    both this Case's Member and its assigned Agent (found live, testing with one account playing
    both parts) is correctly logged as 'agent' when posting from here, not 'member'."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    comment = case_core.add_comment(conn, case_id, session["user_id"], data.get("message"), _is_admin(), prefer_role="agent")
    conn.close()
    return jsonify(comment)


@app.route("/api/agent/cases/<int:case_id>/compass", methods=["POST"])
@login_required
@_case_error
def api_agent_case_compass(case_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    task = case_core.add_compass_task(conn, case_id, session["user_id"], data.get("note"), data.get("due_at"))
    conn.close()
    return jsonify(task)


@app.route("/api/agent/cases/<int:case_id>/add-supplier", methods=["POST"])
@login_required
@_case_error
def api_agent_case_add_supplier(case_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    case = case_core.attach_supplier(conn, case_id, data.get("supplier_user_id"), session["user_id"])
    conn.close()
    return jsonify(case)


@app.route("/api/agent/cases/<int:case_id>/resolve", methods=["POST"])
@login_required
@_case_error
def api_agent_case_resolve(case_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    case = case_core.resolve_case(
        conn, case_id, session["user_id"], "agent", _is_admin(), outcome_note=data.get("outcome_note"),
    )
    conn.close()
    return jsonify(case)


@app.route("/api/supplier/profile", methods=["POST"])
@login_required
@_case_error
def api_supplier_profile():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    case_core.ensure_tables(conn)
    user = _current_user_row(conn)
    location_id = data.get("location_id")
    location_level = data.get("location_level", "village")
    if not location_id:
        present = json.loads(user["present_location_json"] or "{}")
        village = present.get("village")
        if not village:
            conn.close()
            return jsonify({"error": "You need a present Village, or an explicit location, to register as a Supplier"}), 400
        location_id, location_level = village["id"], "village"
    supplier = case_core.register_supplier(
        conn, user["id"], data.get("service_category"), location_id, location_level,
        description=data.get("description"), price_list=data.get("price_list"),
    )
    conn.close()
    return jsonify(supplier)


@app.route("/api/supplier/list")
@login_required
def api_supplier_list():
    location_level = request.args.get("location_level", "village")
    location_id = request.args.get("location_id")
    if not location_id:
        return jsonify({"error": "location_id is required"}), 400
    conn = get_db()
    case_core.ensure_tables(conn)
    suppliers = case_core.list_suppliers(conn, location_level, location_id, request.args.get("service_category"))
    conn.close()
    return jsonify({"suppliers": suppliers})


# ---- Agent Dashboard (2026-11-25) ----
# A separate page (/agent), not a dashboard tab -- same reasoning as /qmail just above: its own
# scroll/focus context and a real, bookmarkable URL. Gated by having a real `agents` row, not by
# _is_admin() -- an Agent is salaried Qumanity staff (Decision 1), a distinct thing from the
# Founder/Admin. No link to it was added to the Member dashboard (dashboard.html/app.py's own
# dashboard() route) -- out of scope for this pass per the brief's own "do not touch the Member
# dashboard" rule; reachable by URL only for now.

@app.route("/agent")
@login_required
def agent_page():
    conn = get_db()
    case_core.ensure_tables(conn)
    agent = case_core.get_agent(conn, session["user_id"])
    conn.close()
    if not agent:
        return redirect(url_for("dashboard"))
    # Agent desk (2026-12-04, plan step 8): the Agent's work now lives in the Back Office. Old
    # bookmarks land there; agent.html/agent.js stay in the repo, unused, until removed.
    return redirect(url_for("office_page"))


@app.route("/api/agent/me")
@login_required
@_case_error
def api_agent_me():
    conn = get_db()
    case_core.ensure_tables(conn)
    agent = case_core.get_agent(conn, session["user_id"])
    conn.close()
    if not agent:
        return jsonify({"error": "Not a registered, active Agent"}), 403
    return jsonify(agent)


@app.route("/api/agent/cases/<int:case_id>")
@login_required
@_case_error
def api_agent_case_detail(case_id):
    conn = get_db()
    case_core.ensure_tables(conn)
    case = case_core.case_detail_for_agent(conn, case_id, session["user_id"], _is_admin())
    conn.close()
    return jsonify(case)


@app.route("/api/agent/cases/<int:case_id>/member-cases")
@login_required
@_case_error
def api_agent_case_member_cases(case_id):
    conn = get_db()
    case_core.ensure_tables(conn)
    cases = case_core.list_other_cases_for_member(conn, case_id, session["user_id"], _is_admin())
    conn.close()
    return jsonify({"cases": cases})


@app.route("/api/agent/compass")
@login_required
@_case_error
def api_agent_compass_list():
    conn = get_db()
    case_core.ensure_tables(conn)
    tasks = case_core.list_compass_tasks(conn, session["user_id"], open_only=request.args.get("all") != "1")
    conn.close()
    return jsonify({"tasks": tasks})


@app.route("/api/agent/compass/<int:task_id>/done", methods=["POST"])
@login_required
@_case_error
def api_agent_compass_done(task_id):
    conn = get_db()
    case_core.ensure_tables(conn)
    task = case_core.complete_compass_task(conn, task_id, session["user_id"])
    conn.close()
    return jsonify(task)


@app.route("/api/board/post", methods=["POST"])
@login_required
@_board_error
def api_board_post():
    data = request.get_json(silent=True) or {}
    conn, user, loc = _board_user()
    # Admin-only test tag (2026-10-17, docs/test_cycle_design.md): the client-sent is_test value
    # is never trusted directly -- it only reaches create_post() at all when _is_admin() is also
    # true, same pattern as every other is_admin-gated parameter in this codebase.
    is_test = _is_admin() and bool(data.get("is_test"))
    post_kind = "test" if is_test else "member"
    pid = board_core.create_post(conn, user["id"], loc, data.get("content"), data.get("level", "village"),
                                  post_kind=post_kind, title=data.get("title"), lang_code=data.get("lang_code"))
    row = conn.execute("SELECT lang_code, lang_source FROM board_posts WHERE id = ?", (pid,)).fetchone()
    conn.close()
    # lang_code/lang_source (board translation plan Step 2): what was stored, so the page can show it.
    return jsonify({"id": pid, "lang_code": row["lang_code"], "lang_source": row["lang_source"]}), 201


@app.route("/api/board/<int:post_id>/edit", methods=["POST"])
@login_required
@_board_error
def api_board_edit(post_id):
    data = request.get_json(silent=True) or {}
    conn, user, _loc = _board_user()
    try:
        board_core.edit_post(conn, user["id"], post_id, data.get("title"), data.get("content"), lang_code=data.get("lang_code"))
        row = conn.execute("SELECT lang_code, lang_source FROM board_posts WHERE id = ?", (post_id,)).fetchone()
    finally:
        conn.close()
    return jsonify({"status": "ok", "lang_code": row["lang_code"], "lang_source": row["lang_source"]})


@app.route("/api/board/detect-language", methods=["POST"])
@login_required
def api_board_detect_language():
    """The compose box's "Written in: Hindi · change" chip (board translation plan Step 2, B4):
    what post_lang_core.detect() reads from the text so far, with the author's mother tongue as the
    tie-break -- the same rule create_post() applies when the post is sent. Local, no service call,
    nothing stored. choices is the list behind "change": English and the 12 languages."""
    data = request.get_json(silent=True) or {}
    text = post_lang_core.post_text(str(data.get("title") or "")[:board_core.MAX_TITLE_CHARS],
                                    str(data.get("content") or "")[:20_000])
    conn = get_db()
    try:
        mother = post_lang_core.author_mother_tongue(conn, session["user_id"])
    finally:
        conn.close()
    code = post_lang_core.detect(text, mother)
    return jsonify({"lang_code": code, "language": post_lang_core.describe(code), "choices": post_lang_core.choices()})


@app.route("/api/board/<int:post_id>/delete", methods=["POST"])
@login_required
@_board_error
def api_board_delete(post_id):
    conn, user, _loc = _board_user()
    try:
        board_core.delete_post(conn, user["id"], post_id)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/board/council-update", methods=["POST"])
@login_required
@_board_error
def api_board_council_update():
    """A council member (or the Admin, as the universal fallback -- same rule as
    announcements_core.py) posts an update directly to the board feed, post_kind='council_update'.
    Deliberately NOT routed through announcements_core.py (Path 2, 2026-10-17 decision): the bell
    announcement system and this board feed are independent -- a council member who wants both a
    bell notification and a board post performs two separate actions."""
    data = request.get_json(silent=True) or {}
    conn, user, loc = _board_user()
    level = data.get("level", "village")
    g = board_core.group_for(board_core.chain_of(loc), level)
    if not g:
        conn.close()
        return jsonify({"error": "You have no group at this level"}), 404
    if not (_is_admin() or announcements_core.is_council_member(conn, user["id"], g["id"], level)):
        conn.close()
        return jsonify({"error": "Only a council member (or the Admin) can post a council update"}), 403
    pid = board_core.create_council_update(conn, user["id"], loc, data.get("content"), level=level)
    conn.close()
    return jsonify({"id": pid}), 201


@app.route("/api/board/vote", methods=["POST"])
@login_required
@_board_error
def api_board_vote():
    data = request.get_json(silent=True) or {}
    conn, user, loc = _board_user()
    try:
        post_id = int(data.get("post_id", 0))
        # B8: with QM_BOARD_STRICT_OPEN on, a first vote needs the post opened first.
        board_lock_core.check_vote_allowed(conn, user["id"], post_id)
        # The vote also releases the voting lock on this post, in the same transaction.
        score = board_core.cast_vote(conn, user["id"], loc, post_id, int(data.get("value", 9)))
    except board_lock_core.OpenFirst as e:
        return jsonify({"error": str(e), "error_code": e.error_code}), 403
    finally:
        conn.close()
    return jsonify({"score": score})


# ---- Status on the Collective Board (owner approved 29 Dec 2026; status_core.py) ----
# 24-hour statuses that climb one level a day while they stay in the Top-5. Scores are never sent
# while a round is open. Errors carry an error_code (status.*) the page translates.

def _status_user():
    conn = get_db()
    status_core.ensure_tables(conn)
    user = _current_user_row(conn)
    return conn, user, json.loads(user["present_location_json"] or "{}")


def _status_error(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except status_core.StatusError as e:
            return jsonify({"error": str(e), "error_code": e.error_code}), 400
        except status_core.StatusForbidden as e:
            return jsonify({"error": str(e), "error_code": e.error_code}), 403
        except minor_core.MinorNotAllowed as e:
            return jsonify({"error": str(e), "error_code": "status.minor"}), 403
        except LookupError as e:
            return jsonify({"error": str(e), "error_code": "status.not_found"}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    return wrapper


@app.route("/api/status", methods=["POST"])
@login_required
@_status_error
def api_status_post():
    data = request.get_json(silent=True) or {}
    conn, user, loc = _status_user()
    try:
        import status_media_core
        media_ids = [int(x) for x in (data.get("media_ids") or [])]
        try:
            status_media_core.check_drafts(user["id"], media_ids, status_core.config(conn)["status.max_images"])
        except status_media_core.MediaError as e:
            raise status_core.StatusError(str(e), e.error_code)
        sid = status_core.post_status(conn, user["id"], loc, text=data.get("text") or "", theme=data.get("theme"),
                                      kind=data.get("kind") or "normal", media_count=len(media_ids),
                                      lang_code=data.get("lang_code"))
        if media_ids:
            status_media_core.attach(user["id"], sid, media_ids)
        return jsonify({"status_id": sid}), 201
    finally:
        conn.close()


@app.route("/api/status/media", methods=["POST"])
@login_required
@_status_error
def api_status_media_upload():
    """One picture per request (the app-wide limit is 3 MB): the composer resizes it first. The
    server re-encodes it and removes EXIF (status_media_core). Returns a draft id for POST /api/status."""
    import status_media_core
    conn, user, _loc = _status_user()
    try:
        if minor_core.is_minor(user):
            raise status_core.StatusForbidden("Posting a status opens at age 18.", "status.minor")
    finally:
        conn.close()
    f = request.files.get("image")
    try:
        out = status_media_core.save_draft(user["id"], f.read() if f else b"",
                                           generated=request.form.get("generated") == "1")
    except status_media_core.MediaError as e:
        return jsonify({"error": str(e), "error_code": e.error_code}), 400
    return jsonify(out), 201


@app.route("/api/status/media/<int:media_id>", methods=["GET", "DELETE"])
@login_required
@_status_error
def api_status_media_draft(media_id):
    """The member's own draft: its thumbnail (GET) or removing it from the composer (DELETE)."""
    import status_media_core
    if request.method == "DELETE":
        return jsonify({"ok": status_media_core.remove_draft(session["user_id"], media_id)})
    got = status_media_core.get_draft(session["user_id"], media_id)
    if not got:
        return jsonify({"error": "Not found", "error_code": "status.not_found"}), 404
    resp = Response(got[0], mimetype=got[1])
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.route("/api/status/<int:status_id>/image/<int:position>")
@login_required
@_status_error
def api_status_image(status_id, position):
    """A status picture, only for someone who may see the status (same rule as opening it)."""
    import status_media_core
    conn, user, loc = _status_user()
    try:
        if not status_core.can_see(conn, user["id"], loc, status_id):
            return jsonify({"error": "Not found", "error_code": "status.not_found"}), 404
    finally:
        conn.close()
    got = status_media_core.get(status_id, position, thumb=request.args.get("thumb") == "1")
    if not got:
        return jsonify({"error": "Not found", "error_code": "status.not_found"}), 404
    resp = Response(got[0], mimetype=got[1])
    resp.headers["Cache-Control"] = "private, max-age=3600"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/api/status/level/<level>")
@login_required
@_status_error
def api_status_level(level):
    if level not in status_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    conn, user, loc = _status_user()
    try:
        return jsonify(status_core.list_for_level(conn, user["id"], loc, level))
    finally:
        conn.close()


@app.route("/api/status/family")
@login_required
@_status_error
def api_status_family():
    conn, user, _loc = _status_user()
    try:
        return jsonify({"statuses": status_core.family_list(conn, user["id"])})
    finally:
        conn.close()


@app.route("/api/status/<int:status_id>")
@login_required
@_status_error
def api_status_open(status_id):
    conn, user, loc = _status_user()
    try:
        return jsonify(status_core.open_status(conn, user["id"], loc, status_id))
    finally:
        conn.close()


@app.route("/api/status/<int:status_id>/vote", methods=["POST"])
@login_required
@_status_error
def api_status_vote(status_id):
    data = request.get_json(silent=True) or {}
    conn, user, loc = _status_user()
    try:
        value = data.get("value")
        if not isinstance(value, int) or isinstance(value, bool):
            raise status_core.StatusError("A vote is up, down or seen.", "status.bad_vote")
        return jsonify(status_core.cast_vote(conn, user["id"], loc, status_id, value))
    finally:
        conn.close()


@app.route("/api/status/<int:status_id>", methods=["PATCH"])
@login_required
@_status_error
def api_status_edit(status_id):
    """Edit within 1 hour of posting (owner rule 29 Dec 2026). media_ids, when sent, replace the pictures."""
    data = request.get_json(silent=True) or {}
    conn, user, _loc = _status_user()
    try:
        import status_media_core
        media_ids = None
        if data.get("media_ids") is not None:
            media_ids = [int(x) for x in data.get("media_ids") or []]
            try:
                status_media_core.check_drafts(user["id"], media_ids, status_core.config(conn)["status.max_images"])
            except status_media_core.MediaError as e:
                raise status_core.StatusError(str(e), e.error_code)
        result = status_core.edit_status(conn, user["id"], status_id, text=data.get("text"),
                                         theme=data.get("theme") if "theme" in data else status_core.KEEP,
                                         media_count=None if media_ids is None else len(media_ids))
        if media_ids is not None:
            status_media_core.delete_for_status(status_id)
            if media_ids:
                status_media_core.attach(user["id"], status_id, media_ids)
        return jsonify(result)
    finally:
        conn.close()


@app.route("/api/status/<int:status_id>", methods=["DELETE"])
@login_required
@_status_error
def api_status_delete(status_id):
    conn, user, _loc = _status_user()
    try:
        status_core.delete_own(conn, user["id"], status_id)
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/status/freeze/<level>")
@login_required
@_status_error
def api_status_freeze(level):
    if level not in status_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    conn, user, loc = _status_user()
    try:
        return jsonify(status_core.freeze_view(conn, user["id"], loc, level, request.args.get("location_id") or None))
    finally:
        conn.close()


@app.route("/api/status/stats/<level>/<path:location_id>")
@login_required
@_status_error
def api_status_stats(level, location_id):
    """Numbers only (open now, kept in Freeze, Top 5, arrived this year) for the Statistics sheet."""
    if level not in status_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    conn = get_db()
    try:
        status_core.ensure_tables(conn)
        return jsonify(status_core.place_stats(conn, level, location_id))
    finally:
        conn.close()


@app.route("/api/status/history")
@login_required
@_status_error
def api_status_history():
    conn, user, _loc = _status_user()
    try:
        year = request.args.get("year", type=int)
        return jsonify(status_core.user_history(conn, user["id"], year))
    finally:
        conn.close()


# ---- The voting lock (board translation plan Step 3, owner decisions B6-B9; board_lock_core) ----
# A member who opens a post they can vote on cannot open another post until they vote on it. The
# lock is a row in board_open_posts, so it survives refreshes, sign-outs and switching devices.

@app.route("/api/board/<int:post_id>/open", methods=["POST"])
@login_required
@_board_error
def api_board_open(post_id):
    """Opens a post and returns its full text. 409 board.vote_pending (with the post that is still
    open) when a different post is waiting for this member's vote -- the page shows the vote popup
    for that post instead."""
    is_admin = _is_admin()
    conn, user, loc = _board_user()
    try:
        out = board_lock_core.open_post(conn, user["id"], loc, post_id, is_admin=is_admin)
    except board_lock_core.VotePending as e:
        return jsonify({"error": str(e), "error_code": e.error_code, "pending": e.pending}), 409
    finally:
        conn.close()
    return jsonify(out)


@app.route("/api/board/<int:post_id>/minimize", methods=["POST"])
@login_required
@_board_error
def api_board_minimize(post_id):
    """The post goes to the floating "waiting for your vote" bar. The lock does not change."""
    conn, user, _loc = _board_user()
    try:
        out = board_lock_core.minimize(conn, user["id"], post_id)
    finally:
        conn.close()
    return jsonify(out)


@app.route("/api/board/pending")
@login_required
def api_board_pending():
    """{"pending": the open unvoted post or null, "released": a one-time notice when a lock was
    dropped because voting became impossible (window closed, post gone, member moved)}."""
    conn, user, loc = _board_user()
    try:
        out = board_lock_core.pending(conn, user["id"], loc)
    finally:
        conn.close()
    return jsonify(out)


@app.route("/api/board/<int:post_id>/translate", methods=["POST"])
@login_required
@_board_error
def api_board_translate(post_id):
    """Board translation Step 4. Body {"part": "head" | "body"}: the post in the reader's mother
    tongue (board_translate_core). Errors carry error_code: translate.limit (429),
    translate.paused / translate.unavailable (503), translate.failed (502),
    translate.bad_language / translate.too_long (400), board.open_first (403)."""
    data = request.get_json(silent=True) or {}
    is_admin = _is_admin()
    conn, user, loc = _board_user()
    try:
        out = board_translate_core.translate_post(conn, user, loc, post_id, data.get("part"), is_admin=is_admin)
    except ugc_translate_core.TranslateError as e:
        status = {"translate.limit": 429, "translate.paused": 503, "translate.unavailable": 503,
                  "translate.failed": 502}.get(e.error_code, 400)
        return jsonify({"error": str(e), "error_code": e.error_code}), status
    except board_translate_core.OpenFirst as e:
        return jsonify({"error": str(e), "error_code": e.error_code}), 403
    finally:
        conn.close()
    return jsonify(out)


@app.route("/api/board/comment", methods=["POST"])
@login_required
@_board_error
def api_board_comment():
    data = request.get_json(silent=True) or {}
    conn, user, loc = _board_user()
    try:
        board_core.add_comment(conn, user["id"], loc, int(data.get("post_id", 0)), data.get("text"))
    finally:
        conn.close()
    return jsonify({"status": "ok"}), 201


@app.route("/api/board/removed")
@login_required
def api_board_removed():
    conn, user, _loc = _board_user()
    try:
        board_core.purge_discarded(conn)   # cheap; wipes only rows past their 180 sealed days
        posts = board_core.returned_posts(conn, user["id"])
    finally:
        conn.close()
    return jsonify({"posts": posts})


@app.route("/api/board/<int:post_id>/discard", methods=["POST"])
@login_required
@_board_error
def api_board_discard(post_id):
    """UI/UX Phase 2 (27 Dec 2026): the author deletes a returned post from their Removed list.
    It is sealed for 180 days (IT Rules 2021), then wiped -- see board_core.discard_returned_post()."""
    conn, user, _loc = _board_user()
    try:
        board_core.discard_returned_post(conn, user["id"], post_id)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


def _village_id(loc):
    return (loc.get("village") or {}).get("id")


@app.route("/api/subgroups")
@login_required
def api_subgroups():
    # 2026-11-24 (Unified Chat Architecture): level/id query params are the generalized form --
    # defaulting to the caller's own present village keeps every existing caller (the mobile app,
    # the website's own Sub-Groups drawer) working unchanged, since neither sends them today.
    conn, user, loc = _board_user()
    level = request.args.get("level", "village")
    location_id = request.args.get("id") or (_village_id(loc) if level == "village" else None)
    admin = _is_admin()
    groups = board_core.list_subgroups(conn, user["id"], location_id, level, admin) if location_id else []
    conn.close()
    return jsonify({
        "location_id": location_id, "location_level": level,
        "village": (loc.get("village") or {}).get("name"), "is_admin": admin, "groups": groups,
    })


@app.route("/api/subgroups", methods=["POST"])
@login_required
@_board_error
def api_subgroup_create():
    data = request.get_json(silent=True) or {}
    conn, user, loc = _board_user()
    level = data.get("location_level", "village")
    location_id = data.get("location_id") or (_village_id(loc) if level == "village" else None)
    try:
        if not location_id:
            return jsonify({"error": "A location is required"}), 400
        sid = chat_core.create_channel(
            conn, user["id"], level, location_id, data.get("name"), data.get("description"), _is_admin(),
            admin_label=data.get("admin_label"), people_vote_id=data.get("people_vote_id"),
        )
    finally:
        conn.close()
    return jsonify({"id": sid}), 201


@app.route("/api/subgroups/<int:sg_id>/join", methods=["POST"])
@login_required
@_board_error
def api_subgroup_join(sg_id):
    conn, user, loc = _board_user()
    try:
        board_core.request_join(conn, user["id"], loc, sg_id)
    finally:
        conn.close()
    return jsonify({"status": "pending"}), 201


@app.route("/api/subgroups/<int:sg_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_subgroup_decide(sg_id):
    data = request.get_json(silent=True) or {}
    conn, user, _loc = _board_user()
    try:
        # 2026-11-24: generalized from a bare _is_admin() check -- despite its old error message,
        # that was never actually "council members," just the Founder. Now the Village's own
        # Nayak/Nayika qualifies too (chat_core.can_administer_channel()), same authority
        # chat_core.create_channel() already grants at Village level.
        if not chat_core.can_administer_channel(conn, user["id"], sg_id, _is_admin()):
            return jsonify({"error": "Only this channel's own admin can approve"}), 403
        board_core.decide_join(conn, sg_id, int(data.get("user_id", 0)), bool(data.get("approve")))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/chat/<int:sg_id>", methods=["GET", "POST"])
@login_required
@_board_error
def api_subgroup_chat(sg_id):
    conn, user, _loc = _board_user()
    try:
        if request.method == "POST":
            board_core.send_message(conn, user["id"], sg_id, (request.get_json(silent=True) or {}).get("text"), _is_admin())
            return jsonify({"status": "ok"}), 201
        return jsonify(board_core.chat_messages(conn, user["id"], sg_id, _is_admin()))
    finally:
        conn.close()


# ---- Unified Chat Architecture, Phase 2 Step 1 (2026-11-24) ----

@app.route("/api/chat/conversations")
@login_required
def api_chat_conversations():
    conn = get_db()
    try:
        conversations = chat_core.list_my_conversations(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({"conversations": conversations})


@app.route("/api/chat/conversations/<kind>/<int:conv_id>/hide", methods=["POST"])
@login_required
def api_chat_conversation_hide(kind, conv_id):
    """Home tab dashboard refinement (2026-11-25): hides one row from the Home list for THIS user
    only -- never touches the underlying membership, see chat_core.set_conversation_hidden()."""
    conn = get_db()
    try:
        chat_core.set_conversation_hidden(conn, session["user_id"], kind, conv_id, True)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/chat/conversations/<kind>/<int:conv_id>/unhide", methods=["POST"])
@login_required
def api_chat_conversation_unhide(kind, conv_id):
    conn = get_db()
    try:
        chat_core.set_conversation_hidden(conn, session["user_id"], kind, conv_id, False)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/presence/ping", methods=["POST"])
@login_required
def api_presence_ping():
    """Explicit presence ping for a client that wants to assert "I'm actively looking at chat
    right now" between ordinary API calls -- not required for the baseline Green/Yellow/Grey
    computation, which the after_request hook above already drives off every authenticated
    request regardless of whether this route is ever called."""
    conn = get_db()
    try:
        chat_core.touch_presence(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/presence/override", methods=["POST"])
@login_required
def api_presence_override():
    """Sets or clears the one presence state that can't be computed live -- the user declaring
    themselves Busy (Red)."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        chat_core.set_presence_override(conn, session["user_id"], bool(data.get("busy")))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/chat/temporary-access", methods=["GET", "POST"])
@login_required
@_board_error
def api_chat_temporary_access():
    conn = get_db()
    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            result = chat_core.request_temporary_access(
                conn, session["user_id"], data.get("location_level"), data.get("location_id"), reason=data.get("reason"),
            )
            return jsonify(result), 201
        return jsonify({"requests": chat_core.my_temporary_access(conn, session["user_id"])})
    finally:
        conn.close()


@app.route("/api/chat/temporary-access/pending")
@login_required
@_board_error
def api_chat_temporary_access_pending():
    """The Approver View (2026-11-24, Step 3): every pending temporary-access request the
    logged-in user currently has authority to decide -- see chat_core.pending_requests_for_approver()."""
    conn = get_db()
    try:
        return jsonify({"requests": chat_core.pending_requests_for_approver(conn, session["user_id"], _is_admin())})
    finally:
        conn.close()


@app.route("/api/chat/temporary-access/<int:request_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_chat_temporary_access_decide(request_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        chat_core.decide_temporary_access(
            conn, session["user_id"], request_id, bool(data.get("approve")), _is_admin(),
            location_name=data.get("location_name"),
        )
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/subgroups/<int:sg_id>/members")
@login_required
@_board_error
def api_subgroup_members(sg_id):
    conn = get_db()
    try:
        return jsonify({"members": board_core.members_of(conn, sg_id)})
    finally:
        conn.close()


@app.route("/api/presence/batch")
@login_required
def api_presence_batch():
    ids = [int(x) for x in request.args.get("user_ids", "").split(",") if x.strip().isdigit()]
    conn = get_db()
    try:
        statuses = chat_core.presence_batch(conn, ids)
    finally:
        conn.close()
    return jsonify({"statuses": statuses})


@app.route("/api/karma/recent")
@login_required
def api_karma_recent():
    ids = [int(x) for x in request.args.get("user_ids", "").split(",") if x.strip().isdigit()]
    since = request.args.get("since") or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)).isoformat(timespec="seconds")
    conn = get_db()
    try:
        entries = chat_core.recent_karma_for(conn, ids, since)
    finally:
        conn.close()
    return jsonify({"karma": entries})


@app.route("/api/referrer/apply", methods=["POST"])
@login_required
@_board_error
def api_referrer_apply():
    conn, user, _loc = _board_user()
    try:
        board_core.apply_as_referrer(conn, user["id"], (request.get_json(silent=True) or {}).get("note"))
    finally:
        conn.close()
    return jsonify({"status": "pending"}), 201


@app.route("/api/referrer/me")
@login_required
def api_referrer_me():
    conn = get_db()
    board_core.ensure_sub_tables(conn)
    code = board_core.my_referrer_code(conn, session["user_id"])
    pending = conn.execute("SELECT 1 FROM referrer_applications WHERE user_id=? AND status='pending'", (session["user_id"],)).fetchone()
    conn.close()
    return jsonify({"code": code, "pending": bool(pending)})


@app.route("/api/referrer/applications")
@login_required
def api_referrer_applications():
    if not _is_admin():
        return jsonify({"error": "Only council members can review applications"}), 403
    conn = get_db()
    board_core.ensure_sub_tables(conn)
    apps = board_core.list_referrer_applications(conn)
    conn.close()
    return jsonify({"applications": apps})


@app.route("/api/referrer/applications/<int:app_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_referrer_decide(app_id):
    if not _is_admin():
        return jsonify({"error": "Only council members can review applications"}), 403
    approve = bool((request.get_json(silent=True) or {}).get("approve"))
    conn = get_db()
    board_core.ensure_sub_tables(conn)
    try:
        code = board_core.decide_referrer_application(conn, session["user_id"], app_id, approve)
    finally:
        conn.close()
    return jsonify({"status": "ok", "code": code})


@app.route("/api/reactions/<scope>/<int:message_id>", methods=["POST"])
@login_required
@_board_error
def api_set_reaction(scope, message_id):
    if scope not in ("subgroup", "personal", "board_post"):
        return jsonify({"error": "Unknown scope"}), 404
    conn = get_db()
    try:
        # board_post is the one scope where "the target exists and is the right kind" isn't
        # already guaranteed by the caller (subgroup/personal message ids come from UI state that
        # can't name the wrong thing) -- a council_update is the only post_kind that ever displays
        # reactions (board_view()), so validate it here rather than let reaction rows silently
        # accumulate on a post that can never show them.
        if scope == "board_post":
            post = conn.execute("SELECT post_kind FROM board_posts WHERE id = ?", (message_id,)).fetchone()
            if not post or post["post_kind"] != "council_update":
                return jsonify({"error": "Reactions are only accepted on council updates"}), 400
        reactions_core.set_reaction(conn, scope, message_id, session["user_id"], (request.get_json(silent=True) or {}).get("reaction"))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/qpunch/volunteer", methods=["POST"])
@login_required
@_board_error
def api_qpunch_volunteer():
    conn, user, loc = _board_user()
    try:
        board_core.register_volunteer(conn, user["id"], loc, (request.get_json(silent=True) or {}).get("skill"))
    finally:
        conn.close()
    return jsonify({"status": "ok"}), 201


@app.route("/api/qpunch/<level>")
@login_required
def api_qpunch(level):
    """The 5 Quantum Punch council seats of the user's group at this level."""
    if level not in board_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    conn, user, loc = _board_user()
    g = board_core.group_for(board_core.chain_of(loc), level)
    if not g:
        conn.close()
        return jsonify({"error": "You have no group at this level"}), 404
    if level == "earth":
        residents = conn.execute("SELECT COUNT(*) FROM users WHERE is_demo = 0 AND is_removed = 0").fetchone()[0]
    else:
        residents = conn.execute(
            f"SELECT COUNT(*) FROM users WHERE json_extract(present_location_json, '$.{level}.id') = ? "
            "AND is_demo = 0 AND is_removed = 0", (g["id"],)
        ).fetchone()[0]
    vols = conn.execute("SELECT COUNT(*) FROM volunteers WHERE level = ? AND group_id = ? AND kind = 'volunteer'", (level, g["id"])).fetchone()[0]
    agents = conn.execute("SELECT COUNT(*) FROM volunteers WHERE level = ? AND group_id = ? AND kind = 'agent'", (level, g["id"])).fetchone()[0]
    mine = conn.execute("SELECT 1 FROM volunteers WHERE user_id = ? AND level = ? AND group_id = ? AND kind = 'volunteer'", (user["id"], level, g["id"])).fetchone()
    # The monthly 4-week election (piloted in one village): timeline, candidates, winners, and what
    # THIS member should do this month.
    # Every village (owner rule, 28 Dec 2026): it starts by itself in the zodiac month it reaches
    # 120 real members; the demo village shows its demo election until then.
    election = guide = election_state = None
    if level == "village":
        election_state = election_core.village_election_state(conn, g["id"])
        if election_state["mode"]:
            election = election_core.election_summary(conn, g["id"])
            cycle = election_core.current_cycle_for_village(conn, g["id"])
            guide = election_core.member_guide(conn, user, cycle)

    # Q-Punch council address (2026-10-18): only shown once a row exists -- a level that hasn't
    # crossed its member-count threshold yet has no row, and the residents/election_min progress
    # bar below already says "not there yet" without a redundant line here.
    qpunch_row = conn.execute(
        "SELECT full_address FROM qpunch_addresses WHERE level = ? AND location_id = ?", (level, g["id"])
    ).fetchone()
    qpunch_address = None
    if qpunch_row:
        today_iso = dt.date.today().isoformat()
        seat_filled = level == "village" and conn.execute(
            """SELECT 1 FROM village_council WHERE village_id = ? AND leadership_start <= ? AND leadership_end >= ?
               AND (male_head_user_id IS NOT NULL OR female_head_user_id IS NOT NULL)""",
            (g["id"], today_iso, today_iso),
        ).fetchone() is not None
        qpunch_address = {
            "address": qpunch_row["full_address"],
            "reachable": level in qmail_core.QPUNCH_REACHABLE_LEVELS,
            "seat_filled": seat_filled,
        }
    conn.close()

    today = zodiac_core.get_zodiac_sign(dt.date.today())
    village = level == "village"
    lead = today["sign"] if village else today["element"]
    lead_kind = "sun-sign" if village else "element"
    return jsonify({
        "level": level, "label": board_core.LEVEL_LABEL[level], "group": g["name"], "group_id": g["id"], "residents": residents,
        "election_min": board_core.MIN_RESIDENTS[level],
        "election_open": (election_state["state"] == "running") if election_state else residents >= board_core.MIN_RESIDENTS[level],
        "election_state": election_state,
        "cycle": {"sign": today["sign"], "element": today["element"], "lead": lead, "kind": lead_kind},
        "volunteers": vols, "agents": agents, "can_volunteer": village and not mine, "is_volunteer": bool(mine),
        "is_admin": _is_admin(),
        "election": election, "guide": guide, "qpunch_address": qpunch_address,
        "seats": [
            {"seat": 1, "title": "Founder / Admin", "filled": True, "name": None,
             "text": "Guides and safeguards every group from Village to Earth. The Founder's personal identity is kept private."},
            {"seat": 2, "title": f"{lead} Male Leader", "filled": False,
             "text": (f"This month is the {today['sign']} cycle: the man elected for {today['sign']} leads the village. " if village else
                      f"This month runs on {today['element']}: the man elected for {today['element']} leads this group. ")
                     + "He serves only during this month and is then released. Next year he can stand again, or stand for the next council up."},
            {"seat": 3, "title": f"{lead} Female Leader", "filled": False,
             "text": (f"The woman elected for {today['sign']} leads alongside for the same month." if village else
                      f"The woman elected for {today['element']} leads alongside for the same month.")
                     + " Voters read each candidate's record, behaviour and promises first."},
            {"seat": 4, "title": "Managers", "filled": False,
             "text": "A team hired by the council to run every service of this group, from village to Earth. There can be many managers in this one seat."},
            {"seat": 5, "title": "Agents & Volunteers", "filled": False,
             "text": ("Volunteers are local people who serve and earn: vegetable sellers, skilled workers, the unemployed — anyone can register. "
                      if village else "") + "Agents are hired for professional services; they act on requests, approve permissions and resolve citizens' matters directly."},
        ],
    })


@app.route("/api/user/private-code", methods=["POST"])
@login_required
def api_private_code():
    """Reveal the user's own 9-digit Private ID, but only after they type their PIN again."""
    pin = str((request.get_json(silent=True) or {}).get("pin", ""))
    conn = get_db()
    user = _current_user_row(conn)
    conn.close()
    if not user["pin_hash"] or not check_password_hash(user["pin_hash"], pin):
        return jsonify({"error": "That PIN is not correct"}), 403
    return jsonify({"private_code": user["private_id_9digit"]})


# ---- Personal timeline: Family / Friends / Business / Custom groups, private chats, search ----

def _social(conn):
    social_core.ensure_tables(conn)
    return conn


@app.route("/api/people/search")
@login_required
def api_people_search():
    conn = _social(get_db())
    person = social_core.find_person(conn, request.args.get("q", ""), session.get("user_id"))
    conn.close()
    if not person:
        return jsonify({"error": "No one found with that ID"}), 404
    if person["user_id"] == session["user_id"]:
        return jsonify({"error": "That's you!"}), 400
    return jsonify(person)


@app.route("/api/people/account-ids/switch", methods=["POST"])
@login_required
@_board_error
def api_switch_account():
    row_id = int((request.get_json(silent=True) or {}).get("row_id", 0))
    conn = _social(get_db())
    try:
        social_core.switch_account(conn, session["user_id"], row_id)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/people/account-ids/request", methods=["POST"])
@login_required
@_board_error
def api_request_account():
    present = (request.get_json(silent=True) or {}).get("present_location") or {}
    conn = _social(get_db())
    try:
        social_core.request_new_account(conn, session["user_id"], present)
    finally:
        conn.close()
    return jsonify({"status": "pending"}), 201


@app.route("/api/admin/account-ids")
@login_required
def api_admin_account_requests():
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = _social(get_db())
    items = social_core.list_account_requests(conn)
    conn.close()
    return jsonify({"requests": items})


@app.route("/api/admin/account-ids/<int:request_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_admin_account_decide(request_id):
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    approve = bool((request.get_json(silent=True) or {}).get("approve"))
    conn = _social(get_db())
    try:
        social_core.decide_account_request(conn, session["user_id"], request_id, approve)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


# ---- Qmail (2026-10-18) -- internal messaging only. @qumanity.in is an addressing convention,
# not a live mailbox: nothing here sends or receives real internet mail. See qmail_core.py.

@app.route("/api/qmail/activate", methods=["POST"])
@login_required
@_board_error
def api_qmail_activate():
    # 2026-11-01 (diagnostic hardening): @_board_error only turns ValueError/PermissionError/
    # LookupError into a clean 4xx JSON response -- anything else (e.g. a database error not
    # already caught and re-raised with logging inside qmail_core.activate()) falls through to
    # Flask's default handler, which returns an HTML error page. dash_extras.js's api() helper
    # always calls r.json() even on a non-ok response, so that HTML page then shows up to the
    # member as a cryptic "Unexpected token '<'..." instead of a real message -- this log line at
    # least makes that failure mode visible in Railway logs, tied to the request that caused it.
    print(f"[qmail] QMAIL_ACTIVATION_REQUEST_RECEIVED user_id={session['user_id']}")
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        full_address = qmail_core.activate(conn, session["user_id"], data.get("username", ""))
    finally:
        conn.close()
    return jsonify({"address": full_address}), 201


@app.route("/api/qmail/compose", methods=["POST"])
@login_required
def api_qmail_compose():
    # Multipart when an attachment is attached (request.files needs it); plain JSON otherwise --
    # the only route in this app that accepts either, so the branch lives here, not in a shared
    # helper nothing else would use.
    if request.content_type and request.content_type.startswith("multipart/form-data"):
        to_address = (request.form.get("to") or "").strip()
        subject = (request.form.get("subject") or "").strip()
        body = (request.form.get("body") or "").strip()
        attachment_file = request.files.get("attachment")
        draft_id = request.form.get("draft_id", type=int)
    else:
        data = request.get_json(silent=True) or {}
        # Not lowercased: the account_id half of a full_address legitimately contains uppercase
        # letters (e.g. "IY9-SX-GMA2-ZAI-CS.DL.3.4.1A"), and this field is always system-generated
        # and auto-filled by the smart "To" field, never hand-typed -- so there's no
        # case-insensitivity need, and lowercasing it would break resolution against the
        # mixed-case stored full_address.
        to_address = (data.get("to") or "").strip()
        subject = (data.get("subject") or "").strip()
        body = (data.get("body") or "").strip()
        attachment_file = None
        draft_id = data.get("draft_id")
    if not to_address or not body:
        return jsonify({"error": "A recipient and a message body are required"}), 400
    conn = get_db()
    try:
        sender = conn.execute("SELECT qmail_username FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        if not sender or not sender["qmail_username"]:
            return jsonify({"error": "Activate Qmail before sending a message"}), 400
        # Never trust a client-supplied recipient id -- `to` is re-resolved here, server-side,
        # against qpunch_addresses first, then qmail_addresses (current, or an old address still
        # inside its forward window). resolve_address's "kind" decides which table this lands in.
        resolved = qmail_core.resolve_address(conn, to_address)
        if not resolved:
            return jsonify({"error": "That Qmail address isn't recognized"}), 404
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        if resolved["kind"] == "council":
            # A council address's queue, not either head's personal inbox -- see
            # docs/QMAIL.md's Q-Punch section. The heads (or admin fallback) that
            # resolved["user_ids"] names are who currently handles it, read from the Admin
            # Panel, not delivered to via qmail_messages.
            # addressed_to keeps the exact address the member wrote to: if that place was
            # retired and the message followed the crosswalk to the surviving council, the
            # member's Sent copy still shows the address they typed (2026-12-14).
            cur = conn.execute(
                "INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at, addressed_to) "
                "VALUES (?, ?, ?, ?, ?, 'open', ?, ?)",
                (resolved["level"], resolved["location_id"], session["user_id"], subject, body, now, to_address),
            )
            attachment_kind = "council"
        else:
            # Members under 18 (2026-12-24, recommendation M7): Q-Mail only between a minor and
            # their family, guardians and council. Council addresses (above) are always open.
            if not minor_core.contact_allowed(conn, session["user_id"], resolved["user_ids"][0]):
                msg = minor_core.MSG_CONTACT_MINOR if minor_core.is_minor_id(conn, session["user_id"]) else minor_core.MSG_CONTACT_OTHER
                return jsonify({"error": msg}), 403
            cur = conn.execute(
                "INSERT INTO qmail_messages (from_user_id, to_user_id, subject, body, created_at) VALUES (?, ?, ?, ?, ?)",
                (session["user_id"], resolved["user_ids"][0], subject, body, now),
            )
            attachment_kind = "member"
        if attachment_file and attachment_file.filename:
            # Second, precise check against the decoded bytes -- see qmail_core.MAX_ATTACHMENT_BYTES's
            # own docstring for why this is independent of app.config["MAX_CONTENT_LENGTH"] above.
            file_bytes = attachment_file.read()
            try:
                qmail_core.save_attachment(
                    conn, attachment_kind, cur.lastrowid, session["user_id"],
                    attachment_file.filename, attachment_file.mimetype or "application/octet-stream", file_bytes,
                )
            except qmail_core.AttachmentTypeError as e:
                conn.rollback()
                return jsonify({"error": str(e)}), 400
            except ValueError as e:
                conn.rollback()
                return jsonify({"error": str(e)}), 413
        if draft_id:
            # Deleted in the SAME transaction as the message insert, not after conn.commit() --
            # if anything above this point fails and rolls back, the draft rolls back with it,
            # so a failed send never loses the draft. Scoped by session user_id (qmail_core.
            # delete_draft's own WHERE clause) -- a stale or foreign draft_id just deletes
            # nothing, silently; it never blocks the send.
            qmail_core.delete_draft(conn, session["user_id"], draft_id)
        conn.commit()
    finally:
        conn.close()
    return jsonify({"status": "sent"}), 201


@app.route("/api/qmail/inbox")
@login_required
def api_qmail_inbox():
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT m.id, m.subject, m.body, m.created_at, m.read_at, m.message_type, m.recovery_request_id,
                      u.name AS from_name, u.id AS from_user_id, u.gender AS from_gender,
                      u.profile_picture IS NOT NULL AS from_has_picture, qa.full_address AS from_address
               FROM qmail_messages m
               JOIN users u ON u.id = m.from_user_id
               LEFT JOIN qmail_addresses qa ON qa.user_id = m.from_user_id AND qa.is_current = 1
               WHERE m.to_user_id = ? AND m.deleted_by_recipient_at IS NULL ORDER BY m.created_at DESC""",
            (session["user_id"],),
        ).fetchall()
        messages = []
        # Block (P0-2, 2026-12-24): member Q-Mail from someone this member blocked is kept but not
        # listed. System notices (message_type != 'member') are never filtered.
        blocked = safety_core.blocked_ids(conn, session["user_id"])
        for r in rows:
            if blocked and r["message_type"] == "member" and r["from_user_id"] in blocked:
                continue
            d = dict(r)
            d["attachments"] = qmail_core.attachments_for(conn, "member", d["id"])
            d["from_profile_picture_url"] = f"/api/users/{d['from_user_id']}/profile-picture" if d.pop("from_has_picture") else None
            if d["message_type"] != "member":
                # 2026-11-14 security correction: family_recovery_core._send_recovery_message()
                # has to set from_user_id = the viewer's OWN id (qmail_messages.from_user_id is
                # NOT NULL and this query's own INNER JOIN needs a real row -- see that function's
                # docstring). Left uncorrected here, the recipient would see THEMSELVES as the
                # sender of their own inbox message. Override the displayed identity for any
                # non-'member' message type instead of changing the stored row.
                d["from_name"] = "Qumanity System"
                d["from_user_id"] = None
                d["from_gender"] = None
                d["from_address"] = None
                d["from_profile_picture_url"] = None
            messages.append(d)
    finally:
        conn.close()
    return jsonify({"messages": messages})


@app.route("/api/qmail/messages/<int:message_id>/read", methods=["POST"])
@login_required
def api_qmail_mark_read(message_id):
    conn = get_db()
    try:
        row = conn.execute("SELECT to_user_id FROM qmail_messages WHERE id = ?", (message_id,)).fetchone()
        if not row or row["to_user_id"] != session["user_id"]:
            return jsonify({"error": "Message not found"}), 404
        conn.execute(
            "UPDATE qmail_messages SET read_at = ? WHERE id = ?",
            (dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), message_id),
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/qmail/messages/<int:message_id>/delete", methods=["POST"])
@login_required
@_board_error
def api_qmail_delete(message_id):
    """Deletes the member's own copy of a Q-Mail (P0-3, 2026-12-24). It leaves their folder now;
    once both copies are gone the message is purged after 90 days (data_rights_core)."""
    conn = get_db()
    try:
        folder = data_rights_core.delete_qmail(conn, session["user_id"], message_id)
    finally:
        conn.close()
    return jsonify({"status": "deleted", "folder": folder})


@app.route("/api/qmail/attachments/<int:attachment_id>")
@login_required
def api_qmail_attachment_serve(attachment_id):
    conn = get_db()
    try:
        att = qmail_core.get_attachment(conn, attachment_id)
        if not att:
            return jsonify({"error": "Attachment not found"}), 404
        if att["kind"] == "member":
            msg = conn.execute(
                "SELECT from_user_id, to_user_id FROM qmail_messages WHERE id = ?", (att["message_id"],)
            ).fetchone()
            allowed = bool(msg) and session["user_id"] in (msg["from_user_id"], msg["to_user_id"])
        else:
            msg = conn.execute(
                "SELECT sender_id FROM qpunch_queue_messages WHERE id = ?", (att["message_id"],)
            ).fetchone()
            if not msg:
                allowed = False
            elif msg["sender_id"] == session["user_id"]:
                allowed = True
            else:
                # The same scope check every council route uses -- a village head sees an
                # attachment on their own location's message; another village's head gets the
                # same 404 as if the attachment didn't exist, never a 403 that would confirm it.
                scope = _is_admin_panel_user()
                allowed = bool(scope) and _qpunch_message_in_scope(conn, scope, att["message_id"]) is not None
        if not allowed:
            return jsonify({"error": "Attachment not found"}), 404
    finally:
        conn.close()
    # Always a download, never rendered in place of the page, whatever type was stored -- and
    # nosniff so the browser can't decide for itself that the bytes are HTML. send_file encodes
    # the filename safely for the header.
    res = send_file(
        io.BytesIO(att["data"]), mimetype=att["content_type"],
        as_attachment=True, download_name=att["filename"] or "attachment",
    )
    res.headers["X-Content-Type-Options"] = "nosniff"
    return res


@app.route("/api/qmail/drafts")
@login_required
def api_qmail_drafts_list():
    conn = get_db()
    try:
        drafts = qmail_core.drafts_for(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({"drafts": drafts})


def _draft_fields_from_request():
    """Validates and extracts (to, subject, body) from a draft-save request body, or returns None
    if the request is malformed or empty. `request.get_json(silent=True)` happily returns a
    non-dict (a JSON array, a bare string or number) without raising, and calling .get() on that
    crashes with an unhandled AttributeError -- a real 500, found and fixed here, not
    hypothetical. A request with nothing in any of the three fields returns None too -- there is
    nothing a draft row would be saving."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None
    to_address = (data.get("to") or "").strip()
    subject = (data.get("subject") or "").strip()
    body = (data.get("body") or "").strip()
    if not (to_address or subject or body):
        return None
    return to_address, subject, body


@app.route("/api/qmail/drafts", methods=["POST"])
@login_required
def api_qmail_drafts_create():
    fields = _draft_fields_from_request()
    if fields is None:
        return jsonify({"error": "A draft needs a valid body with at least one of to/subject/body"}), 400
    to_address, subject, body = fields
    conn = get_db()
    try:
        draft_id = qmail_core.save_draft(conn, session["user_id"], to_address, subject, body)
    finally:
        conn.close()
    return jsonify({"id": draft_id}), 201


@app.route("/api/qmail/drafts/<int:draft_id>", methods=["POST"])
@login_required
def api_qmail_drafts_update(draft_id):
    fields = _draft_fields_from_request()
    if fields is None:
        return jsonify({"error": "A draft needs a valid body with at least one of to/subject/body"}), 400
    to_address, subject, body = fields
    conn = get_db()
    try:
        result = qmail_core.save_draft(conn, session["user_id"], to_address, subject, body, draft_id=draft_id)
        if result is None:
            return jsonify({"error": "Draft not found"}), 404
    finally:
        conn.close()
    return jsonify({"id": draft_id})


@app.route("/api/qmail/drafts/<int:draft_id>/delete", methods=["POST"])
@login_required
def api_qmail_drafts_delete(draft_id):
    conn = get_db()
    try:
        ok = qmail_core.delete_draft(conn, session["user_id"], draft_id)
        if not ok:
            return jsonify({"error": "Draft not found"}), 404
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/qmail/sent")
@login_required
def api_qmail_sent():
    conn = get_db()
    try:
        member_rows = conn.execute(
            """SELECT m.id, m.subject, m.body, m.created_at, u.name AS to_name,
                      u.id AS to_user_id, u.gender AS to_gender,
                      u.profile_picture IS NOT NULL AS to_has_picture, qa.full_address AS to_address
               FROM qmail_messages m
               JOIN users u ON u.id = m.to_user_id
               LEFT JOIN qmail_addresses qa ON qa.user_id = m.to_user_id AND qa.is_current = 1
               WHERE m.from_user_id = ? AND m.message_type = 'member' AND m.deleted_by_sender_at IS NULL""",
            (session["user_id"],),
        ).fetchall()
        # message_type = 'member' excludes a system-generated family_recovery_request row: that
        # row's from_user_id is set to the viewer's OWN id (see family_recovery_core.
        # _send_recovery_message()'s docstring), which would otherwise make it look like the
        # member sent a message to themselves (2026-11-14 security correction).
        # The member's own outgoing copy of a council message, and nothing else -- never the
        # council's reply or qpunch_queue_actions log, which live only in the Admin Panel. Same
        # sender_id scoping as a regular sent message, just against the other table.
        council_rows = conn.execute(
            """SELECT q.id, q.subject, q.body, q.created_at, q.level, COALESCE(q.addressed_to, qp.full_address) AS to_address
               FROM qpunch_queue_messages q
               LEFT JOIN qpunch_addresses qp ON qp.level = q.level AND qp.location_id = q.location_id
               WHERE q.sender_id = ?""",
            (session["user_id"],),
        ).fetchall()
        messages = []
        for r in member_rows:
            d = dict(r)
            d["kind"] = "member"
            d["attachments"] = qmail_core.attachments_for(conn, "member", d["id"])
            d["to_profile_picture_url"] = f"/api/users/{d['to_user_id']}/profile-picture" if d.pop("to_has_picture") else None
            messages.append(d)
        for r in council_rows:
            d = dict(r)
            d["kind"] = "council"
            d["to_name"] = f"{d.pop('level').capitalize()} Council"
            d["attachments"] = qmail_core.attachments_for(conn, "council", d["id"])
            messages.append(d)
    finally:
        conn.close()
    messages.sort(key=lambda m: m["created_at"], reverse=True)
    return jsonify({"messages": messages})


# ---- Reading replies to your own message (2026-10-18). A council reply and an Admin query
# reply already raised the sender's unread count (notify_core's 'council' and 'query' kinds), but
# nothing returned the reply itself -- a resident was told there was a reply and had no way to
# read it. These two routes return the sender's own original plus the text and time of each
# reply, and mark that notification read. Never the action log (who viewed or closed it, who on
# the council replied): that stays in the Admin Panel. ----

@app.route("/api/qmail/sent/council/<int:message_id>")
@login_required
def api_qmail_sent_council_thread(message_id):
    conn = get_db()
    try:
        row = conn.execute(
            """SELECT q.id, q.subject, q.body, q.created_at, q.level, COALESCE(q.addressed_to, qp.full_address) AS to_address
               FROM qpunch_queue_messages q
               LEFT JOIN qpunch_addresses qp ON qp.level = q.level AND qp.location_id = q.location_id
               WHERE q.id = ? AND q.sender_id = ?""",
            (message_id, session["user_id"]),
        ).fetchone()
        if not row:
            # Someone else's council message gets the same 404 as one that doesn't exist.
            return jsonify({"error": "Message not found"}), 404
        thread = dict(row)
        thread["to_name"] = f"{thread.pop('level').capitalize()} Council"
        thread["attachments"] = qmail_core.attachments_for(conn, "council", message_id)
        thread["replies"] = [
            {"message": r["detail"], "created_at": r["created_at"]}
            for r in conn.execute(
                "SELECT detail, created_at FROM qpunch_queue_actions "
                "WHERE message_id = ? AND action = 'replied' ORDER BY created_at, id",
                (message_id,),
            ).fetchall()
        ]
        notify_core.mark_read(conn, session["user_id"], "council", message_id)
    finally:
        conn.close()
    return jsonify(thread)


@app.route("/api/queries/mine")
@login_required
def api_my_queries():
    """"My Tickets" (2026-10-28): every query/ticket this logged-in member has ever submitted,
    newest first -- including ones they opened through the public AI Support widget while NOT yet
    logged in and then... no: an anonymous ticket has user_id = NULL forever, it can never
    retroactively become "theirs" just because they later log in with the same name. This only
    ever lists tickets created with their own session already active (api_support_ticket's
    optional auto-link, same as api_queries_mine itself always has)."""
    conn = get_db()
    try:
        queries = admin_queries_core.list_mine(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({"queries": queries})


@app.route("/api/queries/mine/<int:query_id>")
@login_required
def api_my_query_thread(query_id):
    conn = get_db()
    try:
        thread = admin_queries_core.get_for_member(conn, session["user_id"], query_id)
        if not thread:
            return jsonify({"error": "Query not found"}), 404
        notify_core.mark_read(conn, session["user_id"], "query", query_id)
    finally:
        conn.close()
    return jsonify(thread)


@app.route("/api/qmail/resolve-username")
@login_required
def api_qmail_resolve_username():
    q = (request.args.get("q") or "").strip().lower()
    if len(q) < 2:
        return jsonify({"matches": []})
    conn = get_db()
    try:
        connected = social_core.connected_user_ids(conn, session["user_id"])
        if not connected:
            return jsonify({"matches": []})
        placeholders = ",".join("?" for _ in connected)
        rows = conn.execute(
            f"""SELECT u.id, u.name, qa.full_address
               FROM users u JOIN qmail_addresses qa ON qa.user_id = u.id AND qa.is_current = 1
               WHERE u.qmail_username LIKE ? AND u.id IN ({placeholders})
                 AND u.is_demo = 0 AND u.is_removed = 0
               ORDER BY u.name LIMIT 10""",
            (q + "%", *connected),
        ).fetchall()
    finally:
        conn.close()
    return jsonify({"matches": [dict(r) for r in rows]})


@app.route("/api/qmail/resolve-public-id")
@login_required
def api_qmail_resolve_public_id():
    # Strips spaces/dashes before matching -- a user pastes "4060 2408 5969" (same normalization
    # bug fixed in family_core._resolve_target_user_id()). 2026-12-02: resolves the permanent
    # users.public_id_12, with the 60-day search_code fallback -- see social_core.resolve_public_id().
    code = re.sub(r"\D", "", request.args.get("code") or "")
    conn = get_db()
    try:
        target_user_id = social_core.resolve_public_id(conn, code)
        if not target_user_id:
            return jsonify({"error": "No member found with that Public ID"}), 404
        target = conn.execute(
            "SELECT name, qmail_username, profile_picture IS NOT NULL AS has_picture FROM users WHERE id = ?",
            (target_user_id,),
        ).fetchone()
        picture_url = f"/api/users/{target_user_id}/profile-picture" if target and target["has_picture"] else None
        if not target or not target["qmail_username"]:
            return jsonify({"activated": False, "message": "This member has not activated Qmail", "profile_picture_url": picture_url})
        address = qmail_core.current_address(conn, target_user_id)
    finally:
        conn.close()
    return jsonify({"activated": True, "name": target["name"], "address": address, "profile_picture_url": picture_url})


@app.route("/api/qmail/status")
@login_required
def api_qmail_status():
    """Not one of the six design-approved routes -- added because the activation card and the
    address-change banner both need to know, on page load, whether this member has activated and
    whether they have a still-forwarding old address. Read-only, no new behavior beyond exposing
    what the other routes already compute."""
    conn = get_db()
    try:
        user = conn.execute("SELECT qmail_username FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        if not user or not user["qmail_username"]:
            return jsonify({"activated": False})
        address = qmail_core.current_address(conn, session["user_id"])
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        old = conn.execute(
            "SELECT full_address, forward_until FROM qmail_addresses WHERE user_id = ? AND is_current = 0 AND forward_until > ? ORDER BY id DESC LIMIT 1",
            (session["user_id"], now),
        ).fetchone()
        changed = {"old_address": old["full_address"], "forward_until": old["forward_until"]} if old else None
    finally:
        conn.close()
    return jsonify({"activated": True, "address": address, "changed": changed})


@app.route("/api/people/me")
@login_required
def api_people_me():
    conn = _social(get_db())
    public_id = social_core.my_public_id(conn, session["user_id"])
    history = social_core.my_account_history(conn, session["user_id"])
    requests = social_core.my_account_requests(conn, session["user_id"])
    conn.close()
    # 2026-12-02 (Public ID unification): `public_id` is the permanent users.public_id_12 -- the
    # same number the Q-Card prints. `search_code` is kept as an alias carrying that SAME value,
    # so existing clients (the phone app, dash_extras.js before this change) that read
    # `search_code` now show the Q-Card number too, with no client update needed.
    return jsonify({"public_id": public_id, "search_code": public_id,
                    "account_history": history, "account_requests": requests})


@app.route("/api/people/groups")
@login_required
def api_people_groups():
    conn = _social(get_db())
    groups = social_core.my_groups(conn, session["user_id"], _is_admin())
    conn.close()
    return jsonify(groups)


@app.route("/api/people/groups/create", methods=["POST"])
@login_required
@_board_error
def api_people_group_create():
    data = request.get_json(silent=True) or {}
    conn = _social(get_db())
    try:
        gid = social_core.create_group(conn, session["user_id"], data.get("category"), data.get("name"))
    finally:
        conn.close()
    return jsonify({"id": gid}), 201


@app.route("/api/people/groups/<int:group_id>/move", methods=["POST"])
@login_required
@_board_error
def api_people_group_move(group_id):
    data = request.get_json(silent=True) or {}
    conn = _social(get_db())
    try:
        social_core.move_group(conn, session["user_id"], group_id, data.get("category"))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/people/groups/<int:group_id>/business", methods=["POST"])
@login_required
@_board_error
def api_people_business(group_id):
    data = request.get_json(silent=True) or {}
    conn = _social(get_db())
    try:
        social_core.set_business_profile(conn, session["user_id"], group_id, data.get("name"), data.get("sector"), data.get("services"))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/people/groups/<int:group_id>/rate", methods=["GET", "POST"])
@login_required
@_board_error
def api_people_business_rate(group_id):
    """Commercial karma (docs/karma.md): rate a business in your own present village. GET returns
    every rating left on it (public, like a reviews list); POST casts or updates the caller's own."""
    conn = get_db()
    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            result = karma_core.rate_business(conn, session["user_id"], group_id, data.get("stars"), data.get("comment"))
            return jsonify(result)
        return jsonify({"ratings": karma_core.business_ratings(conn, group_id)})
    finally:
        conn.close()


@app.route("/api/karma/me")
@login_required
def api_karma_me():
    conn = get_db()
    score = karma_core.individual_karma_score(conn, session["user_id"])
    history = karma_core.individual_karma_history(conn, session["user_id"])
    conn.close()
    return jsonify({"score": score, "history": history})


@app.route("/api/karma/user/<int:user_id>")
@login_required
def api_karma_user(user_id):
    """A karma score visible on someone else's public profile / candidate card -- the running
    total only, never their private history."""
    conn = get_db()
    score = karma_core.individual_karma_score(conn, user_id)
    conn.close()
    return jsonify({"score": score})


@app.route("/api/karma/collective/<level>/<path:location_id>")
def api_karma_collective(level, location_id):
    if level not in board_core.LEVELS:
        return jsonify({"error": "Unknown level"}), 404
    conn = get_db()
    points = karma_core.collective_karma_score(conn, location_id, level)
    conn.close()
    return jsonify({"location_id": location_id, "level": level, "points": points})


@app.route("/api/people/groups/<int:group_id>/rename", methods=["POST"])
@login_required
@_board_error
def api_people_rename(group_id):
    conn = _social(get_db())
    try:
        social_core.rename_group(conn, session["user_id"], group_id, (request.get_json(silent=True) or {}).get("name"))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/people/groups/<int:group_id>/messages", methods=["GET", "POST"])
@login_required
@_board_error
def api_people_group_messages(group_id):
    conn = _social(get_db())
    try:
        if request.method == "POST":
            social_core.send_group_message(conn, session["user_id"], group_id, (request.get_json(silent=True) or {}).get("text"))
            notify_core.mark_read(conn, session["user_id"], "group", group_id)
            return jsonify({"status": "ok"}), 201
        result = jsonify(social_core.group_messages(conn, session["user_id"], group_id))
        notify_core.mark_read(conn, session["user_id"], "group", group_id)
        return result
    finally:
        conn.close()


@app.route("/api/people/invite", methods=["POST"])
@login_required
@_board_error
def api_people_invite():
    data = request.get_json(silent=True) or {}
    conn = _social(get_db())
    try:
        social_core.send_group_invite(conn, session["user_id"], int(data.get("group_id", 0)), int(data.get("user_id", 0)))
    finally:
        conn.close()
    return jsonify({"status": "sent"}), 201


@app.route("/api/people/message", methods=["POST"])
@login_required
@_board_error
def api_people_message_request():
    data = request.get_json(silent=True) or {}
    conn = _social(get_db())
    try:
        social_core.send_message_request(conn, session["user_id"], int(data.get("user_id", 0)), data.get("text"))
    finally:
        conn.close()
    return jsonify({"status": "sent"}), 201


@app.route("/api/people/open-chat", methods=["POST"])
@login_required
@_board_error
def api_people_open_chat():
    data = request.get_json(silent=True) or {}
    conn = _social(get_db())
    try:
        chat_id = social_core.open_chat_with(conn, session["user_id"], int(data.get("user_id", 0)))
    finally:
        conn.close()
    return jsonify({"chat_id": chat_id}), 201


@app.route("/api/people/inbox")
@login_required
def api_people_inbox():
    conn = _social(get_db())
    items = social_core.inbox(conn, session["user_id"])
    result = {"requests": items}
    if request.args.get("include") == "history":
        result["history"] = social_core.inbox_history(conn, session["user_id"])
    conn.close()
    return jsonify(result)


@app.route("/api/people/inbox/<int:request_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_people_decide(request_id):
    decision = (request.get_json(silent=True) or {}).get("decision")
    conn = _social(get_db())
    try:
        result = social_core.decide_request(conn, session["user_id"], request_id, decision)
    finally:
        conn.close()
    return jsonify(result)


@app.route("/api/people/chats")
@login_required
def api_people_chats():
    conn = _social(get_db())
    chats = social_core.my_chats(conn, session["user_id"])
    conn.close()
    return jsonify({"chats": chats})


@app.route("/api/people/chats/<int:chat_id>", methods=["GET", "POST"])
@login_required
@_board_error
def api_people_chat_messages(chat_id):
    conn = _social(get_db())
    try:
        if request.method == "POST":
            social_core.send_chat_message(conn, session["user_id"], chat_id, (request.get_json(silent=True) or {}).get("text"))
            notify_core.mark_read(conn, session["user_id"], "private", chat_id)
            return jsonify({"status": "ok"}), 201
        result = jsonify(social_core.chat_messages(conn, session["user_id"], chat_id))
        notify_core.mark_read(conn, session["user_id"], "private", chat_id)
        return result
    finally:
        conn.close()


@app.route("/api/people/chats/<int:chat_id>/rename", methods=["POST"])
@login_required
@_board_error
def api_people_chat_rename(chat_id):
    name = (request.get_json(silent=True) or {}).get("name")
    conn = _social(get_db())
    try:
        social_core.rename_chat(conn, session["user_id"], chat_id, name)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/people/chats/<int:chat_id>/leave", methods=["POST"])
@login_required
@_board_error
def api_people_chat_leave(chat_id):
    conn = _social(get_db())
    try:
        social_core.leave_chat(conn, session["user_id"], chat_id)
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/people/chats/<int:chat_id>/request-rejoin", methods=["POST"])
@login_required
@_board_error
def api_people_chat_rejoin(chat_id):
    conn = _social(get_db())
    try:
        social_core.request_rejoin(conn, session["user_id"], chat_id)
    finally:
        conn.close()
    return jsonify({"status": "sent"}), 201


# ---- Family Tree and Family Groups (2026-10-20), Phase 1: data + backend only, no D3 UI yet ----

def _family(conn):
    family_core.ensure_tables(conn)
    return conn


@app.route("/api/family/status")
@login_required
def api_family_status():
    conn = _family(get_db())
    try:
        row = conn.execute(
            "SELECT timeline_activated_at, relationship_status, has_children, sons_count, daughters_count "
            "FROM users WHERE id = ?", (session["user_id"],),
        ).fetchone()
        groups = family_core.my_family_groups(conn, session["user_id"])
        linked = not row["timeline_activated_at"] and family_core.linked_with_parents(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({
        "activated": bool(row["timeline_activated_at"]), "activated_at": row["timeline_activated_at"],
        # Not activated, but a relative already placed them in a tree with parents: the app skips
        # the wizard and calls /api/family/activate with {} (returns already_activated).
        "linked_into_tree": linked,
        "relationship_status": row["relationship_status"],
        "has_children": bool(row["has_children"]) if row["has_children"] is not None else None,
        "sons_count": row["sons_count"] or 0, "daughters_count": row["daughters_count"] or 0,
        "groups": groups,
    })


@app.route("/api/family/suggest")
@login_required
def api_family_suggest():
    conn = _family(get_db())
    try:
        results = family_core.search_suggestions(conn, session["user_id"], request.args.get("name", ""))
    finally:
        conn.close()
    return jsonify({"results": results})


@app.route("/api/family/activate", methods=["POST"])
@login_required
@_board_error
def api_family_activate():
    data = request.get_json(force=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.activate_timeline(conn, session["user_id"], data)
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family/marry", methods=["POST"])
@login_required
@_board_error
def api_family_marry():
    data = request.get_json(force=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.marry_timeline(conn, session["user_id"], data)
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family/node/<int:node_id>/mark-deceased", methods=["POST"])
@login_required
@_board_error
def api_family_node_mark_deceased(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        family_core.mark_deceased(conn, session["user_id"], node_id, bool(data.get("is_deceased", True)))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/family/node/<int:node_id>/name", methods=["POST"])
@login_required
@_board_error
def api_family_node_rename(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        family_core.rename_node(conn, session["user_id"], node_id, data.get("name"))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


# Phase 2 (2026-11-01): the Unclaimed Profile Card editor's combined Save -- name, gender and
# approximate age together, distinct from the name-only route above (still used elsewhere).
@app.route("/api/family/node/<int:node_id>/details", methods=["POST"])
@login_required
@_board_error
def api_family_node_update_details(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        family_core.update_node_details(
            conn, session["user_id"], node_id,
            name=data.get("name"), gender=data.get("gender"), approximate_age=data.get("approximate_age"),
        )
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/family/node/<int:node_id>/birth-order", methods=["POST"])
@login_required
@_board_error
def api_family_node_birth_order(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        family_core.set_birth_order(conn, session["user_id"], node_id, data.get("birth_order"))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/family/node/<int:node_id>/link", methods=["POST"])
@login_required
@_board_error
def api_family_node_link(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        cascade = family_core.link_node_to_user(conn, session["user_id"], node_id, data.get("user_id"))
    finally:
        conn.close()
    # Additive only (2026-11-XX): the previous response shape ({"status": "ok"}) is unchanged;
    # "cascade" is new and reports which pre-existing family members were auto-synced into active
    # membership alongside the linked person -- see family_core._cascade_relatives_after_link().
    return jsonify({"status": "ok", "cascade": cascade})


@app.route("/api/family/node/<int:node_id>/link-invite", methods=["POST"])
@login_required
@_board_error
def api_family_node_link_invite(node_id):
    """Link Member (2026-12-03): asks the member with this Public ID to confirm they are this
    placeholder. Nothing in the tree changes until they accept from their own requests."""
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.send_link_invite(conn, session["user_id"], node_id, data.get("public_id"))
    finally:
        conn.close()
    return jsonify(result), 200 if result.get("already") else 201


@app.route("/api/family/node/<int:node_id>/link-invite/cancel", methods=["POST"])
@login_required
@_board_error
def api_family_node_link_invite_cancel(node_id):
    conn = _family(get_db())
    try:
        withdrawn = family_core.cancel_link_invite(conn, session["user_id"], node_id)
    finally:
        conn.close()
    return jsonify({"status": "cancelled", "withdrawn": withdrawn})


@app.route("/api/family/node/<int:group_id>/add-parents", methods=["POST"])
@login_required
@_board_error
def api_family_add_parents(group_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.add_parents_to_group(
            conn, session["user_id"], group_id, data.get("side"), data.get("father"), data.get("mother"),
        )
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family/node/<int:group_id>/add-child", methods=["POST"])
@login_required
@_board_error
def api_family_add_child(group_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.add_child_to_group(conn, session["user_id"], group_id, data.get("name"), data.get("gender"))
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family-groups/<int:group_id>/tree")
@login_required
def api_family_group_tree(group_id):
    conn = _family(get_db())
    try:
        tree = family_core.tree_for_group(conn, session["user_id"], group_id)
    finally:
        conn.close()
    if tree is None:
        return jsonify({"error": "Family Group not found"}), 404
    return jsonify(tree)


@app.route("/api/family/tree/full")
@login_required
def api_family_tree_full():
    # The Full Tree (2026-12-02, Family Tree overhaul Step 3) -- every unit and person the viewer's
    # kinship walk reaches, with generation/lane/edges for the layout. See
    # family_core.full_tree_for_viewer(). 404 until the viewer has a family node at all.
    conn = _family(get_db())
    try:
        tree = family_core.full_tree_for_viewer(conn, session["user_id"])
    finally:
        conn.close()
    if tree is None:
        return jsonify({"error": "Family Timeline not activated"}), 404
    return jsonify(tree)


@app.route("/api/family/node/<int:group_id>/neighborhood")
@login_required
def api_family_node_neighborhood(group_id):
    # NOTE: despite the "node" in the route path, group_id here is a family_groups.id -- a unit --
    # under the Nuclear Family Node terminology, not a family_nodes.id. Kept as specified.
    conn = _family(get_db())
    try:
        neighborhood = family_core.neighborhood_for_group(conn, session["user_id"], group_id)
    finally:
        conn.close()
    if neighborhood is None:
        return jsonify({"error": "Family Group not found"}), 404
    return jsonify(neighborhood)


@app.route("/api/family-groups/<int:group_id>/join-request", methods=["POST"])
@login_required
@_board_error
def api_family_group_join_request(group_id):
    conn = _family(get_db())
    try:
        result = family_core.request_join_group(conn, session["user_id"], group_id)
        conn.commit()
    finally:
        conn.close()
    # 2026-11-01: request_join_group() is now idempotent -- a repeat call returns the existing
    # pending request or membership instead of raising, so this is no longer always a fresh 201.
    status_code = 201 if result["status"] == "created" else 200
    return jsonify({"status": result["status"], "request_id": result["request_id"]}), status_code


# ---- Person-centric routes (Phase 1, 2026-11-01): built for Phase 2's Profile Card, which acts on
# whichever person's node is currently open -- not necessarily the signed-in user's own node or
# unit, which every /api/family/node/<group_id>/... route above operates on instead. ----

@app.route("/api/family/person/<int:node_id>/cascade")
@login_required
def api_family_person_cascade(node_id):
    conn = _family(get_db())
    try:
        result = family_core.cascade_for_node(conn, session["user_id"], node_id)
    finally:
        conn.close()
    if result is None:
        return jsonify({"error": "Person not found"}), 404
    return jsonify(result)


@app.route("/api/family/person/<int:node_id>/sibling", methods=["POST"])
@login_required
@_board_error
def api_family_person_add_sibling(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.add_sibling_to_node(
            conn, session["user_id"], node_id, data.get("name"), data.get("gender"),
            is_deceased=bool(data.get("is_deceased", False)),
            action=data.get("action", "create"), matched_node_id=data.get("matched_node_id"),
            target_user_id=data.get("user_id"),
        )
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family/person/<int:node_id>/child", methods=["POST"])
@login_required
@_board_error
def api_family_person_add_child(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.add_child_to_node(
            conn, session["user_id"], node_id, data.get("name"), data.get("gender"),
            is_deceased=bool(data.get("is_deceased", False)), group_id=data.get("group_id"),
            action=data.get("action", "create"), matched_node_id=data.get("matched_node_id"),
            target_user_id=data.get("user_id"),
        )
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family/person/<int:node_id>/spouse", methods=["POST"])
@login_required
@_board_error
def api_family_person_add_spouse(node_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        result = family_core.add_spouse_to_node(
            conn, session["user_id"], node_id, data.get("name"), data.get("gender"),
            is_deceased=bool(data.get("is_deceased", False)),
            action=data.get("action", "create"), matched_node_id=data.get("matched_node_id"),
            target_user_id=data.get("user_id"),
        )
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/family-groups/<int:group_id>/leave", methods=["POST"])
@login_required
@_board_error
def api_family_group_leave(group_id):
    conn = _family(get_db())
    try:
        family_core.leave_group(conn, session["user_id"], group_id)
    finally:
        conn.close()
    return jsonify({"status": "left"})


@app.route("/api/family-groups/<int:group_id>/members")
@login_required
@_board_error
def api_family_group_members(group_id):
    conn = _family(get_db())
    try:
        members = family_core.group_members_for(conn, session["user_id"], group_id)
    finally:
        conn.close()
    if members is None:
        return jsonify({"error": "Family Group not found"}), 404
    return jsonify({"members": members})


@app.route("/api/family-groups/<int:group_id>/invite", methods=["POST"])
@login_required
@_board_error
def api_family_group_invite(group_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        family_core.invite_to_group(conn, session["user_id"], group_id, data.get("user_id"))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"status": "invited"}), 201


@app.route("/api/family-groups/<int:group_id>/messages", methods=["GET", "POST"])
@login_required
@_board_error
def api_family_group_messages(group_id):
    """A family unit's chat: approved members read and write; anyone else gets 404."""
    conn = _family(get_db())
    try:
        if request.method == "POST":
            message_id = family_core.post_family_message(conn, session["user_id"], group_id, (request.get_json(silent=True) or {}).get("text"))
            return jsonify({"status": "sent", "id": message_id}), 201
        data = family_core.family_messages(conn, session["user_id"], group_id)
    finally:
        conn.close()
    if data is None:
        return jsonify({"error": "Family Group not found"}), 404
    return jsonify(data)


@app.route("/api/family-groups/<int:group_id>/remove-member", methods=["POST"])
@login_required
@_board_error
def api_family_group_remove_member(group_id):
    data = request.get_json(silent=True) or {}
    conn = _family(get_db())
    try:
        family_core.remove_member(conn, session["user_id"], group_id, data.get("user_id"))
    finally:
        conn.close()
    return jsonify({"status": "removed"})


# ---- Notifications (unread Personal-timeline chats + pending people-requests) ----

@app.route("/api/notifications/summary")
@login_required
def api_notifications_summary():
    conn = get_db()
    result = notify_core.summary(conn, session["user_id"])
    result["election"] = None
    user = _current_user_row(conn)
    try:
        loc = json.loads(user["present_location_json"])
        my_village = (loc.get("village") or {}).get("id")
        if my_village and election_core.village_election_state(conn, my_village)["mode"]:
            cycle = election_core.current_cycle_for_village(conn, my_village)
            guide = election_core.member_guide(conn, user, cycle)
            if guide["action"]:
                result["election"] = {"sign": cycle["zodiac_sign"], "week": guide["week"], "action": guide["action"], "text": guide["text"]}
                result["total"] += 1
        if request.args.get("with_items") == "1":
            result["items"] = notify_core.recent_items(conn, session["user_id"], limit=5)
    finally:
        conn.close()
    return jsonify(result)


@app.route("/api/notifications/mark-read", methods=["POST"])
@login_required
@_board_error
def api_notifications_mark_read():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        notify_core.mark_read(conn, session["user_id"], data.get("kind"), int(data.get("id", 0)))
    finally:
        conn.close()
    return jsonify({"status": "ok"})


# ---- Wallet weekly history (private wallet, and every location wallet for its council) ----

@app.route("/api/wallet/history")
@login_required
def api_wallet_history():
    conn = get_db()
    include_older = _is_admin()
    history = wallet_core.weekly_history(conn, "user", str(session["user_id"]), include_older=include_older)
    conn.close()
    return jsonify(history)


@app.route("/api/wallet/history/<location_type>/<path:location_id>")
@login_required
def api_wallet_location_history(location_type, location_id):
    if location_type not in wallet_core.LOCATION_TIERS:
        return jsonify({"error": "Unknown location_type"}), 404
    is_council = _is_admin()  # placeholder until real elected council seats exist per level
    conn = get_db()
    history = wallet_core.weekly_history(conn, location_type, location_id, include_older=is_council)
    conn.close()
    history["is_council"] = is_council
    return jsonify(history)


# ---- Election history (private, optional) ----

@app.route("/api/election-history", methods=["GET", "POST"])
@login_required
@_board_error
def api_election_history():
    conn = get_db()
    try:
        user = _current_user_row(conn)
        country_code = (json.loads(user["present_location_json"]).get("country") or {}).get("code", "IND")
        if request.method == "POST":
            election_core.save_party_history(conn, session["user_id"], request.get_json(silent=True) or {}, country_code)
            return jsonify({"status": "ok"})
        return jsonify({
            "party": election_core.get_party_history(conn, session["user_id"], country_code),
            "qpunch": election_core.qpunch_history(conn, session["user_id"]),
            "parties": election_core.parties_for_country(country_code),
            "country": country_code,   # additive (localization Step 7): the page names India's parties per language
        })
    finally:
        conn.close()


# ---- Forgotten PIN (self-service, by OTP on a phone/email already on file) ----

@app.route("/api/election-sentiment/<level>/<path:location_id>")
def api_election_sentiment(level, location_id):
    """Lok-Sabha-equivalent % breakdown on a country page, Vidhan-Sabha-equivalent on a state page.
    Nowhere else -- see election_core.loksabha_aggregate/vidhansabha_aggregate. The aggregate itself
    is gated by visibility_core.election_history_visibility -- hidden system-wide until 2028 (Sun
    entering Aries) or the 50,00,000-India-responses early unlock, or an Admin override; saving a
    user's own choice (see api_election_history above) is never affected by this gate."""
    if level not in ("country", "state"):
        return jsonify({"error": "Sentiment is only shown on Country and State pages"}), 404
    conn = get_db()
    vis = visibility_core.election_history_visibility(conn)
    if not vis["visible"]:
        conn.close()
        return jsonify({"visible": False, "level": level, "reason": vis["reason"]})
    if level == "country":
        code = location_id.split("_")[-1] if "_" in location_id else location_id
        data = election_core.loksabha_aggregate(conn, location_id, code)
        label = "National Election"
    else:
        code_row = conn.execute("SELECT present_location_json FROM users WHERE json_extract(present_location_json, '$.state.id') = ? LIMIT 1", (location_id,)).fetchone()
        code = (json.loads(code_row["present_location_json"]).get("country") or {}).get("code", "IND") if code_row else "IND"
        data = election_core.vidhansabha_aggregate(conn, location_id, code)
        label = "State Election"
    conn.close()
    return jsonify(dict(data, level=level, label=label, visible=True))


@app.route("/api/auth/forgot-pin/request", methods=["POST"])
def api_forgot_pin_request():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        ok, result = recovery_core.request_pin_reset(conn, re.sub(r"\D", "", data.get("private_id") or ""), data.get("channel", ""))
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    if not ok:
        return jsonify({"error": result}), 404
    body = {"status": "sent", "masked_target": result["masked_target"]}
    if os.environ.get("QM_DEV_SHOW_OTP") == "1":
        body["dev_code"] = result["dev_code"]  # simulated delivery until a real SMS/email provider is connected
    else:
        print(f"[SIMULATED OTP] {result['masked_target']}: {result['dev_code']}")  # so it's visible in the dev console
    return jsonify(body)


@app.route("/api/auth/forgot-pin/verify", methods=["POST"])
def api_forgot_pin_verify():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        recovery_core.verify_pin_reset(conn, re.sub(r"\D", "", data.get("private_id") or ""), data.get("otp", ""), data.get("new_pin", ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


# ---- Forgotten Private ID -- three paths. This route (the oldest) is deliberately NEVER
# self-service: intake form, then a manual, audited, by-post reveal. The two routes right after it
# (2026-11-25) deliberately REVERSE that "never self-service" rule for two specific, stronger-
# proof cases -- see each route's own docstring for why that reversal is safe. ----

@app.route("/api/auth/recover-id", methods=["POST"])
def api_recover_id_submit():
    conn = get_db()
    try:
        request_id = recovery_core.submit_id_recovery(conn, request.get_json(silent=True) or {})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "received", "reference": f"REQ-{request_id:06d}"}), 201


def _find_users_by_identity(conn, name: str, dob_str: str, country_id: str):
    """Candidate users matching Name + DOB + Birth Country exactly -- the shared lookup Path 1
    (recover-id-by-pin) and Path 3 (recover-id-by-family-otp/verify-family-otp) both start from.
    Keyed on birth_location_json's country, same as id_generator's own private_id (never
    present_location) -- see api_auth_register()'s own comment on that rule."""
    return conn.execute(
        """SELECT id, private_id_9digit, pin_hash FROM users
           WHERE lower(name) = lower(?) AND dob = ?
             AND json_extract(birth_location_json, '$.country.id') = ?
             AND is_removed = 0 AND is_demo = 0""",
        (name, dob_str, country_id),
    ).fetchall()


def _match_family_recovery_user(conn, name: str, dob_str: str, country_id: str, family_phone: str):
    """The Path 3 "which specific candidate" resolver (loophole 2: same Name+DOB disambiguated by
    whose Family Tree the submitted phone actually belongs to) -- shared by both the request and
    verify steps below, so verify can re-derive the SAME user_id the request step found without a
    stored token (same stateless-by-resubmission pattern recovery_core.verify_pin_reset() already
    uses, re-taking private_code on its own second call). Returns None on zero OR on more than one
    match -- an ambiguous match is refused exactly like no match, never guessed."""
    matched_user_id = None
    for c in _find_users_by_identity(conn, name, dob_str, country_id):
        relatives = family_recovery_core.nuclear_family_members_with_phone(conn, c["id"])
        if any(re.sub(r"[^\d+]", "", r["phone"] or "") == family_phone for r in relatives):
            if matched_user_id is not None:
                return None  # two different candidates both linked to this phone -- refuse, don't guess
            matched_user_id = c["id"]
    return matched_user_id


@app.route("/api/auth/recover-id-by-pin", methods=["POST"])
def api_recover_id_by_pin():
    """Path 1 (self-service, instant): Name + DOB + Birth Country + PIN -> reveal
    private_id_9digit directly from the live `users` row (already the post-migration id if this
    account was ever migrated -- migrate_to_dob_ids.py already overwrote that column in place, so
    there is nothing to "recalculate" here; id_generator.generate_dob_id() is a one-shot minting
    function with a live, mutating counter, never a decode function -- calling it again would not
    reliably reproduce any specific past assignment).

    Deliberately reverses recovery_core.py's own "never self-service" Private-ID rule for this one
    factor combination: the PIN is the exact same secret that already gates normal login, so
    proving it here is exactly as strong a proof of identity as logging in directly would be.

    Never mutates any candidate's pin_fails/pin_locked_until (unlike normal login's own lockout):
    more than one account can share this name+dob+country, and ticking a WRONG candidate's lockout
    counter on every attempt would let one person's legitimate recovery silently lock out an
    unrelated stranger who happens to share their name and birthday. IP rate-limited instead, same
    budget as the existing account-recovery-ticket route."""
    if _rate_limited("recover_id_by_pin", _client_ip(), max_calls=5, window_seconds=3600):
        return jsonify({"error": "Too many requests. Please try again later."}), 429
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    dob_raw = (data.get("dob") or "").strip()
    country_id = (data.get("country_id") or "").strip()
    pin = (data.get("pin") or "").strip()
    generic = jsonify({"error": "We couldn't verify those details."}), 401
    if not name or not country_id or not PIN_RE.fullmatch(pin):
        return generic
    try:
        dt.date.fromisoformat(dob_raw)
    except ValueError:
        return generic
    conn = get_db()
    try:
        candidates = _find_users_by_identity(conn, name, dob_raw, country_id)
        matches = [c for c in candidates if c["pin_hash"] and check_password_hash(c["pin_hash"], pin)]
    finally:
        conn.close()
    if len(matches) != 1:
        # Zero matches and more-than-one (an ambiguous shared-PIN collision) are both refused with
        # the identical message -- never a hint which case it was.
        return generic
    return jsonify({"private_id_9digit": matches[0]["private_id_9digit"]})


@app.route("/api/auth/recover-id-by-family-otp", methods=["POST"])
def api_recover_id_by_family_otp():
    """Path 3 step 1 (self-service, "I forgot everything"): Name + DOB + Birth Country + a
    NUCLEAR family member's phone (parent/child/sibling/spouse, verified against the real Family
    Tree graph via family_recovery_core.nuclear_family_members_with_phone() -- never an arbitrary
    contact) -> sends an OTP to THAT phone. Never reveals anything itself; /api/auth/verify-family-
    otp below does, only after the correct code comes back.

    Anti-enumeration: returns the identical {"status": "sent", "masked_target": ...} shape whether
    or not a real match was found, masking the phone number the caller ALREADY typed in (so no new
    information leaks either way) -- same precedent as family_recovery_core.py's own
    _GENERIC_VERIFICATION_ERROR and the account-recovery-ticket route's contact_method handling."""
    if _rate_limited("recover_id_by_family_otp", _client_ip(), max_calls=5, window_seconds=3600):
        return jsonify({"error": "Too many requests. Please try again later."}), 429
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    dob_raw = (data.get("dob") or "").strip()
    country_id = (data.get("country_id") or "").strip()
    family_phone = re.sub(r"[^\d+]", "", data.get("family_phone") or "")
    if not name or not country_id or not _PHONE_RE.match(family_phone):
        return jsonify({"error": "Enter a valid name, date of birth, country, and family member's phone number"}), 400
    try:
        dt.date.fromisoformat(dob_raw)
    except ValueError:
        return jsonify({"error": "Date of birth must be a valid date"}), 400

    masked = (family_phone[:2] + "…" + family_phone[-2:]) if len(family_phone) > 4 else "…"
    conn = get_db()
    try:
        matched_user_id = _match_family_recovery_user(conn, name, dob_raw, country_id, family_phone)
        if matched_user_id is None:
            return jsonify({"status": "sent", "masked_target": masked})
        otp_result = recovery_core.request_family_id_recovery_otp(conn, matched_user_id, family_phone)
    finally:
        conn.close()
    body = {"status": "sent", "masked_target": otp_result["masked_target"]}
    if os.environ.get("QM_DEV_SHOW_OTP") == "1":
        body["dev_code"] = otp_result["dev_code"]
    else:
        print(f"[SIMULATED OTP][family_id_recovery] {otp_result['masked_target']}: {otp_result['dev_code']}")
    return jsonify(body)


@app.route("/api/auth/verify-family-otp", methods=["POST"])
def api_verify_family_otp():
    """Path 3 step 2. Re-takes the SAME four fields the request step used (name, dob, country_id,
    family_phone) rather than trusting a bare `otp` alone: this is a public, unauthenticated,
    multi-user endpoint with no session, so an OTP code by itself can't say WHICH pending
    family_id_recovery row to check -- mirrors recovery_core.verify_pin_reset()'s own established
    pattern of re-taking private_code on its own second call for the identical reason."""
    if _rate_limited("verify_family_otp", _client_ip(), max_calls=10, window_seconds=3600):
        return jsonify({"error": "Too many requests. Please try again later."}), 429
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    dob_raw = (data.get("dob") or "").strip()
    country_id = (data.get("country_id") or "").strip()
    family_phone = re.sub(r"[^\d+]", "", data.get("family_phone") or "")
    otp = (data.get("otp") or "").strip()
    generic = jsonify({"error": "Incorrect code"}), 400
    if not name or not country_id or not family_phone or not otp:
        return generic
    try:
        dt.date.fromisoformat(dob_raw)
    except ValueError:
        return generic

    conn = get_db()
    try:
        matched_user_id = _match_family_recovery_user(conn, name, dob_raw, country_id, family_phone)
        if matched_user_id is None:
            return generic
        try:
            private_id = recovery_core.verify_family_id_recovery_otp(conn, matched_user_id, otp)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"private_id_9digit": private_id})


# ---- Family Tree-based recovery (2026-11-13) -- additive to the two routes above, never a
# replacement for either. Every route here is public (no session): the requester is, by
# definition, someone who can't sign in right now. Authorization instead comes from the Family
# Tree graph verification inside family_recovery_core.py, plus the single-use tracking code /
# PIN-reset authorization minted once that verification succeeds. ----

@app.route("/api/recovery/methods")
def api_recovery_methods():
    """Part 5.1's "which recovery screen to show" check. 2026-11-14 security correction: the
    response is now a FIXED value, independent of the supplied Private ID -- see
    family_recovery_core.available_methods_for_private_id()'s own docstring for why the previous
    account-dependent version was an enumeration oracle. Rate-limited anyway (defense in depth,
    and because the function could change again later): same by-IP pattern as every other public
    route in this section, generous enough for real use, Part 8.3-style (every call counts,
    not just ones that "find" something, since there is no longer anything to find)."""
    if _rate_limited("recovery_methods", _client_ip(), max_calls=20, window_seconds=600):
        return jsonify({"error": "Too many requests. Please try again later."}), 429
    conn = get_db()
    try:
        methods = family_recovery_core.available_methods_for_private_id(conn, request.args.get("private_id", ""))
    finally:
        conn.close()
    return jsonify(methods)


@app.route("/api/recovery/family/request", methods=["POST"])
def api_family_recovery_request():
    """Submits a Family Tree recovery request. Rate-limited two ways, both counting EVERY attempt
    (success or failure) toward the cap, per Part 8.3's explicit requirement that a failed
    verification still consumes the limit: by caller IP (general abuse) and by the targeted
    family member's Private ID (so an attacker can't rotate IPs to keep probing the same relative).
    There is no per-requester limit here, deliberately -- before verification succeeds, there is no
    requester identity to key a limit on yet; family_recovery_core.create_request() itself
    supersedes any earlier pending request once a requester IS identified (Part 8.2)."""
    data = request.get_json(silent=True) or {}
    target_id = re.sub(r"\D", "", data.get("family_member_private_id") or "")
    if _rate_limited("family_recovery_ip", _client_ip(), max_calls=3, window_seconds=86400) or \
       (target_id and _rate_limited("family_recovery_target", target_id, max_calls=3, window_seconds=86400)):
        return jsonify({"error": "Too many recovery attempts. Please try again later, or use the standard account recovery process."}), 429
    conn = get_db()
    try:
        result = family_recovery_core.create_request(
            conn, data.get("family_member_private_id", ""), data.get("family_member_name", ""),
            data.get("requester_name", ""), data.get("relationship", ""), data.get("action", ""),
            data.get("requester_private_id") or None,
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(result), 201


@app.route("/api/recovery/family/status")
def api_family_recovery_status():
    conn = get_db()
    try:
        status = family_recovery_core.status_by_tracking_code(conn, request.args.get("tracking_code", ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    finally:
        conn.close()
    return jsonify(status)


@app.route("/api/recovery/family/reveal-private-id", methods=["POST"])
def api_family_recovery_reveal_private_id():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        private_id = family_recovery_core.reveal_private_id_by_tracking_code(conn, data.get("tracking_code", ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    finally:
        conn.close()
    return jsonify({"private_id": private_id})


@app.route("/api/recovery/family/complete-pin-reset", methods=["POST"])
def api_family_recovery_complete_pin_reset():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        family_recovery_core.complete_pin_reset(conn, data.get("tracking_code", ""), data.get("new_pin", ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


# ---- The family member's own side: reviewing and deciding a request from their Qmail inbox ----

@app.route("/api/qmail/family-recovery/<int:request_id>")
@login_required
def api_qmail_family_recovery_detail(request_id):
    conn = get_db()
    try:
        detail = family_recovery_core.inbox_detail(conn, session["user_id"], request_id)
    finally:
        conn.close()
    if not detail:
        return jsonify({"error": "Request not found"}), 404
    return jsonify(detail)


@app.route("/api/qmail/family-recovery/<int:request_id>/share-private-id", methods=["POST"])
@login_required
def api_qmail_family_recovery_share(request_id):
    conn = get_db()
    try:
        family_recovery_core.share_private_id(conn, request_id, session["user_id"])
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/qmail/family-recovery/<int:request_id>/approve-pin-reset", methods=["POST"])
@login_required
def api_qmail_family_recovery_approve(request_id):
    conn = get_db()
    try:
        family_recovery_core.approve_pin_reset(conn, request_id, session["user_id"])
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/qmail/family-recovery/<int:request_id>/reject", methods=["POST"])
@login_required
def api_qmail_family_recovery_reject(request_id):
    conn = get_db()
    try:
        family_recovery_core.reject(conn, request_id, session["user_id"])
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/recover-id")
@login_required
def api_recover_id_list():
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    items = recovery_core.list_requests(conn, request.args.get("status"))
    conn.close()
    return jsonify({"requests": items})


@app.route("/api/admin/recover-id/<int:request_id>/decide", methods=["POST"])
@login_required
def api_recover_id_decide(request_id):
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        recovery_core.decide_request(conn, session["user_id"], request_id, data.get("status"), data.get("admin_note"))
    except (ValueError, LookupError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/recover-id/<int:request_id>/reveal", methods=["POST"])
@login_required
def api_recover_id_reveal(request_id):
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        code = recovery_core.reveal_private_code(conn, session["user_id"], request_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    if not code:
        return jsonify({"error": "No matching account"}), 404
    return jsonify({"private_code": code})


# ---- Admin-side actions on an account_recovery admin_queries ticket (2026-11-14). Global Admin/
# Founder only -- the SAME _is_admin() gate as the two routes immediately above, since Action A
# deliberately bridges into recovery_core.py's own id_recovery_requests/reveal_private_code()
# right here, never a second Private-ID-reveal implementation. Reading a ticket's detail and
# replying/closing it reuse the EXISTING, unmodified /api/admin/queries/<id>,
# /api/admin/queries/<id>/reply and /api/admin/queries/<id>/close routes -- those already operate
# generically on any admin_queries row via admin_queries_core.get()'s own `SELECT *` (which picks
# up this category's extra columns for free) and are already gated the equivalent way
# (scope["scope"] == "global"), so nothing about them needed to change for this feature. ----

def _account_recovery_ticket_or_404(conn, query_id):
    query = admin_queries_core.get(conn, query_id)
    if not query or query["category"] != "account_recovery":
        return None
    return query


def _resolve_private_id_to_user(conn, raw_private_id):
    """Admin-authenticated lookup only -- NEVER called from the public ticket-creation route.
    Unlike that route's own deliberate non-resolution of a submitted Private ID (no enumeration
    concern here: the caller already passed the global-Admin gate above)."""
    digits = re.sub(r"\D", "", raw_private_id or "")
    if len(digits) != 9:
        return None
    return conn.execute(
        "SELECT id, name, private_id_9digit FROM users WHERE private_id_9digit = ? AND is_removed = 0", (digits,)
    ).fetchone()


@app.route("/api/admin/account-recovery/<int:query_id>/verify", methods=["POST"])
@login_required
def api_account_recovery_verify(query_id):
    """Records the Admin's manual identity-verification result (Part 5.1) -- required before
    either recovery action below will do anything (Part 5.2's "only after successful
    verification"). `notes` is Admin-internal; never exposed to the requester (there is no
    requester-facing route for this ticket type at all)."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        if not _account_recovery_ticket_or_404(conn, query_id):
            return jsonify({"error": "Account recovery ticket not found"}), 404
        admin_queries_core.set_verification(conn, query_id, data.get("status"), data.get("notes"), session["user_id"])
    except (ValueError, LookupError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/account-recovery/<int:query_id>/reveal-private-id", methods=["POST"])
@login_required
def api_account_recovery_reveal(query_id):
    """Action A (Part 5.2). Bridges into the EXISTING, unmodified recovery_core.py Private-ID
    recovery mechanism rather than building a second one: creates one id_recovery_requests row
    (status='matched', candidate_user_id = the Admin-resolved account) from this ticket's own
    already-collected name/DOB, calls the real recovery_core.reveal_private_code() against that
    row (the same function, and the same id_recovery_reveals audit row, every existing reveal
    already produces), then immediately marks that bridging row 'sent' -- the same two-call
    sequence the Admin Panel's existing "Approve & reveal ID" button already performs for a
    genuine letter-based request -- so it disappears from the separate "ID Recovery" filter tab
    right away instead of sitting there as a confusing duplicate of this ticket.

    `mailing_address` is NOT NULL on id_recovery_requests but has no meaning here (no physical
    letter is sent through this path -- the revealed Private ID goes straight back to the Admin's
    own screen, below). A clearly-labeled placeholder is stored instead of inventing a fake
    address or leaving a real-looking blank."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        ticket = _account_recovery_ticket_or_404(conn, query_id)
        if not ticket:
            return jsonify({"error": "Account recovery ticket not found"}), 404
        if ticket["verification_status"] != "verified":
            return jsonify({"error": "Verify this requester's identity before revealing a Private ID"}), 400
        if ticket["status"] == "closed":
            return jsonify({"error": "This ticket is closed"}), 400
        candidate = _resolve_private_id_to_user(conn, data.get("candidate_private_id"))
        if not candidate:
            return jsonify({"error": "No account found for that Private ID"}), 404
        # submit_id_recovery() requires a truthy phone OR email ("give us a way to reach you") --
        # satisfied from the ticket's own contact info when it's phone/email-shaped; a clearly-
        # synthetic, internal-only placeholder when the ticket's contact method was instead
        # another member's Private ID (nothing is ever actually sent to this placeholder -- the
        # revealed code goes straight back to this route's own JSON response, below).
        bridge_phone = ticket["guest_contact"] if ticket["contact_method"] == "phone" else None
        bridge_email = ticket["guest_contact"] if ticket["contact_method"] == "email" else None
        if not bridge_phone and not bridge_email:
            bridge_email = f"ticket-{query_id}@account-recovery.internal"
        bridge_id = recovery_core.submit_id_recovery(conn, {
            "name": ticket["guest_name"] or candidate["name"],
            "dob": ticket["date_of_birth"] or "1900-01-01",
            "phone": bridge_phone, "email": bridge_email,
            "mailing_address": f"(no physical letter -- resolved directly from account_recovery ticket #{query_id})",
        })
        recovery_core.decide_request(conn, session["user_id"], bridge_id, "matched",
                                      admin_note=f"Bridged from account_recovery ticket #{query_id}")
        conn.execute("UPDATE id_recovery_requests SET candidate_user_id = ? WHERE id = ?", (candidate["id"], bridge_id))
        conn.commit()
        private_code = recovery_core.reveal_private_code(conn, session["user_id"], bridge_id)
        recovery_core.decide_request(conn, session["user_id"], bridge_id, "sent",
                                      admin_note=f"Bridged from account_recovery ticket #{query_id}")
        if not private_code:
            return jsonify({"error": "No matching account"}), 404
        admin_queries_core.append_verification_note(conn, query_id, f"Private ID revealed to Admin (target user_id={candidate['id']}).")
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    print(f"[account_recovery] PRIVATE_ID_REVEAL_BRIDGED ticket_id={query_id} target_user_id={candidate['id']} by_admin={session['user_id']}")
    return jsonify({"private_code": private_code})


@app.route("/api/admin/account-recovery/<int:query_id>/generate-pin", methods=["POST"])
@login_required
def api_account_recovery_generate_pin(query_id):
    """Action B (Part 5.2). No Admin-initiated PIN-reset mechanism exists anywhere else in this
    codebase (confirmed by inspection, see docs/account_recovery_fallback_phase_a_2026_11_14.md
    Part 2.4) -- every other PIN-setting path lets the account holder choose their own new PIN.
    This reuses the exact existing hashing/reset statement every one of those paths already uses
    (generate_password_hash + the same UPDATE .../api/user/pin runs), and returns the raw value
    EXACTLY ONCE, in this authenticated response only -- never written to admin_queries, never
    logged, never claimed to have been emailed or texted. The Admin relays it to the verified
    person over whatever channel they're already using to verify them (the phone call in
    progress, or their own outbound email) -- the same show-once-to-the-Admin shape the existing
    "Approve & reveal ID" button already uses for Action A's own secret.

    Changing pin_hash also invalidates every one of this account's previously issued Phone App
    bearer tokens with no extra code here -- _pin_fingerprint() (this file) re-checks the hash's
    own fingerprint on every request, exactly as it already does for every other PIN-reset path."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        ticket = _account_recovery_ticket_or_404(conn, query_id)
        if not ticket:
            return jsonify({"error": "Account recovery ticket not found"}), 404
        if ticket["verification_status"] != "verified":
            return jsonify({"error": "Verify this requester's identity before generating a PIN"}), 400
        if ticket["status"] == "closed":
            return jsonify({"error": "This ticket is closed"}), 400
        candidate = _resolve_private_id_to_user(conn, data.get("candidate_private_id"))
        if not candidate:
            return jsonify({"error": "No account found for that Private ID"}), 404
        temporary_pin = f"{secrets.randbelow(100000):05d}"
        conn.execute(
            "UPDATE users SET pin_hash = ?, pin_fails = 0, pin_locked_until = NULL WHERE id = ?",
            (generate_password_hash(temporary_pin), candidate["id"]),
        )
        admin_queries_core.append_verification_note(conn, query_id, f"Temporary PIN generated (target user_id={candidate['id']}).")
        conn.commit()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    print(f"[account_recovery] TEMP_PIN_GENERATED ticket_id={query_id} target_user_id={candidate['id']} by_admin={session['user_id']}")
    return jsonify({"temporary_pin": temporary_pin})


# ---- Admin Panel (2026-10-18): a combined inbox over Citizen Reports, ID recovery requests, and
# general queries. Gated by _is_admin_panel_user(), not _is_admin(), so the day a real Q-Punch
# council role exists, only that one function changes. ----

@app.route("/api/admin/panel/feed")
@login_required
def api_admin_panel_feed():
    # The choice between the two audiences is made HERE, before either handler runs -- not as a
    # branch inside one shared function. A location-scoped caller's request never reaches the
    # code that can see reports, ID recovery or member queries at all.
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin access required"}), 403
    if scope["scope"] == "global":
        return _admin_panel_feed_global()
    return _admin_panel_feed_location(scope["level"], scope["location_id"])


_IDENTITY_TICKET_LABELS = office_core.IDENTITY_TICKET_LABELS


def _identity_ticket_rows(conn, level=None, location_id=None):
    """profile_change_requests rows for the new ticket types only (request_type != 'edit') --
    a plain self-service edit never appears in this feed, matching the authority boundary
    api_admin_profile_decide enforces. Global (level=None) gets every pending ticket across all
    villages; a location scope gets only its own. The query itself lives in office_core
    (2026-12-03) so the Back Office and this feed read the same rows."""
    _ensure_profile_change_table(conn)
    return office_core.identity_ticket_rows(conn, level, location_id)


def _admin_panel_feed_global():
    """The Founder/Admin's view: the three existing sources, unchanged, plus every location's
    council queue (status != 'closed') and every pending identity-correction/birth-time ticket
    (2026-10-19), plus (2026-11-14) account_recovery tickets as their own source. Never called
    for a location-scoped caller -- see Part 6's own Council-exclusion requirement, satisfied
    structurally: _admin_panel_feed_location() below never calls admin_queries_core.list_open()
    at all, so an account_recovery row can never reach a council head through this feed."""
    conn = get_db()
    try:
        reports = reports_core.list_all_open(conn)
        id_recovery = [r for r in recovery_core.list_requests(conn) if r["status"] not in ("sent", "rejected")]
        all_queries = admin_queries_core.list_open(conn)
        # account_recovery tickets are partitioned OUT of the generic "query" source here, not
        # fetched with a second query -- list_open() already returns every category in one call.
        queries = [q for q in all_queries if q["category"] != "account_recovery"]
        account_recovery_tickets = [q for q in all_queries if q["category"] == "account_recovery"]
        council_rows = conn.execute(
            "SELECT id, level, location_id, subject, status, created_at FROM qpunch_queue_messages "
            "WHERE status != 'closed' ORDER BY created_at DESC"
        ).fetchall()
        identity_rows = _identity_ticket_rows(conn)
        profile_rows = _profile_edit_ticket_rows(conn)
    finally:
        conn.close()

    items = []
    for r in reports:
        items.append({
            "source": "report", "id": r["id"], "status": r["status"],
            "title": r["body_preview"], "author": r.get("author_name") or "Anonymous Citizen",
            "location": f"{r['location_level'].capitalize()} {r['location_id']}",
            "created_at": r["created_at"],
        })
    for rq in id_recovery:
        items.append({
            "source": "id_recovery", "id": rq["id"], "status": rq["status"],
            "title": f"ID recovery request", "author": rq["name"],
            "location": None, "created_at": rq["created_at"],
        })
    for q in queries:
        items.append({
            "source": "query", "id": q["id"], "status": q["status"],
            "title": q["subject"], "author": q["author_name"],
            "location": None, "created_at": q["created_at"],
        })
    for ar in account_recovery_tickets:
        loc = None
        if ar["present_location_json"]:
            try:
                loc = _location_display(json.loads(ar["present_location_json"]))
            except (ValueError, TypeError):
                loc = None
        items.append({
            "source": "account_recovery", "id": ar["id"], "status": ar["status"],
            "title": "Account recovery request", "author": ar["author_name"],
            "location": loc, "created_at": ar["created_at"],
            # Part 4.1's list requirements beyond the generic row shape -- read only by this
            # source's own renderer (apOpenAccountRecovery), ignored by every other source.
            "date_of_birth": ar["date_of_birth"], "contact_method": ar["contact_method"],
            "verification_status": ar["verification_status"],
        })
    for c in council_rows:
        items.append({
            "source": "council", "id": c["id"], "status": c["status"],
            "title": c["subject"] or "(no subject)", "author": None,
            "location": f"{c['level'].capitalize()} {c['location_id']}",
            "created_at": c["created_at"],
        })
    for idn in identity_rows:
        items.append({
            "source": "identity", "id": idn["id"], "status": idn["status"],
            "title": _IDENTITY_TICKET_LABELS.get(idn["request_type"], idn["request_type"]),
            "author": idn["name"],
            "location": f"{idn['location_level'].capitalize()} {idn['location_id']}" if idn["location_level"] else None,
            "created_at": idn["created_at"],
        })
    for pc in profile_rows:
        try:
            changed = list(json.loads(pc["fields_json"] or "{}"))
        except ValueError:
            changed = []
        items.append({
            "source": "profile_change", "id": pc["id"], "status": pc["status"],
            "ref": pc["ref"] or profile_edit_core.ref_for(pc["id"]),
            "title": "Profile change: " + (", ".join(_PROFILE_CHANGE_LABELS.get(f, f) for f in changed) or "—"),
            "author": pc["name"], "location": None, "created_at": pc["created_at"],
        })
    items.sort(key=lambda it: it["created_at"] or "", reverse=True)
    return jsonify({"items": items})


def _profile_edit_ticket_rows(conn):
    """Pending self-service 'edit' tickets (name/email/phone changes, and legacy edits that also
    carry dob/tob/locations). Global feed only -- owner decision 4 (2026-12-03): Mentors approve
    these, never a village council, matching api_admin_profile_decide's existing boundary."""
    _ensure_profile_change_table(conn)
    return office_core.profile_edit_ticket_rows(conn)


def _admin_panel_feed_location(level, location_id):
    """A council head's view: ONLY their own location's queue, plus their own village's pending
    identity-correction/birth-time tickets (2026-10-19). `level` and `location_id` come
    exclusively from the scope descriptor _is_admin_panel_user() computed server-side -- this
    function takes no request argument of any kind, so there is no client-supplied value that
    could reach this query. No reports, no ID recovery, no member queries -- those keys don't
    exist in this response at all, not an empty list standing in for them."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, subject, status, created_at FROM qpunch_queue_messages "
            "WHERE level = ? AND location_id = ? ORDER BY created_at DESC",
            (level, location_id),
        ).fetchall()
        identity_rows = _identity_ticket_rows(conn, level, location_id)
    finally:
        conn.close()
    items = [{
        "source": "council", "id": r["id"], "status": r["status"],
        "title": r["subject"] or "(no subject)", "author": None,
        "location": f"{level.capitalize()} {location_id}", "created_at": r["created_at"],
    } for r in rows]
    items += [{
        "source": "identity", "id": idn["id"], "status": idn["status"],
        "title": _IDENTITY_TICKET_LABELS.get(idn["request_type"], idn["request_type"]),
        "author": idn["name"], "location": f"{level.capitalize()} {location_id}",
        "created_at": idn["created_at"],
    } for idn in identity_rows]
    items.sort(key=lambda it: it["created_at"] or "", reverse=True)
    return jsonify({"items": items})


@app.route("/api/admin/queries/<int:query_id>")
@login_required
def api_admin_query_detail(query_id):
    # General member queries have no location to scope by -- global-only, full stop. A
    # location-scoped head gets the same 403 as anyone else, not a narrower view of this.
    scope = _is_admin_panel_user()
    if not scope or scope["scope"] != "global":
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        query = admin_queries_core.get(conn, query_id)
        if not query:
            return jsonify({"error": "Query not found"}), 404
        query["replies"] = admin_queries_core.replies_for(conn, query_id)
    finally:
        conn.close()
    query["language_name"] = email_core.language_name(query.get("language"))
    info = i18n_core.language_info(query.get("language")) if query.get("language") else None
    query["language_native"] = info["native"] if info else None
    return jsonify(query)


@app.route("/api/admin/queries/<int:query_id>/reply", methods=["POST"])
@login_required
def api_admin_query_reply(query_id):
    scope = _is_admin_panel_user()
    if not scope or scope["scope"] != "global":
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    message = data.get("message")
    conn = get_db()
    try:
        query = admin_queries_core.get(conn, query_id)
        admin_queries_core.reply(conn, session["user_id"], query_id, message)
        # 2026-10-28: an anonymous AI Support ticket (user_id IS NULL) has no in-app notification
        # to receive this reply through -- email is the only channel back to them at all, so this
        # tries it whenever guest_contact looks like an email. A logged-in member's ticket is
        # unaffected either way: they see replies in "My Tickets" (notify_core's existing "query"
        # kind), this never emails them. send_ticket_reply() itself no-ops quietly if Resend isn't
        # configured or guest_contact isn't email-shaped -- never raised as this route's own error.
        if query and query["user_id"] is None and query.get("guest_contact"):
            try:
                email_core.send_ticket_reply(query["guest_contact"], query_id, query["subject"], message,
                                             lang=query.get("language"))
            except Exception as e:
                print(f"[support] ticket #{query_id} reply email failed: {e}")
    except (ValueError, LookupError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/queries/<int:query_id>/close", methods=["POST"])
@login_required
def api_admin_query_close(query_id):
    scope = _is_admin_panel_user()
    if not scope or scope["scope"] != "global":
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        admin_queries_core.close(conn, query_id)
    except LookupError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


# ---- Public AI Support ticketing + referral-ID autocomplete (2026-10-28) ----
# Two UNAUTHENTICATED routes, the only ones in this file that write/read member data without
# @login_required -- both get the same small in-memory sliding-window rate limiter (no new
# dependency; safe only because this deploy runs a single gunicorn worker, Procfile `--workers 1`,
# the same single-worker caveat every other in-process scheduler/cache in this codebase already
# carries). Resets on every process restart -- acceptable for an abuse guard on a prototype, not
# meant to survive a deploy.
_RATE_LIMIT_HITS: dict[str, list[float]] = collections.defaultdict(list)


def _rate_limited(bucket: str, key: str, max_calls: int, window_seconds: float) -> bool:
    """True if `key` (e.g. the caller's IP) has already made `max_calls` calls to `bucket` within
    the last `window_seconds` -- the caller should return 429 without doing any real work. Prunes
    old timestamps on every call rather than running a separate cleanup task."""
    now = time.monotonic()
    hits = _RATE_LIMIT_HITS[f"{bucket}:{key}"]
    while hits and now - hits[0] > window_seconds:
        hits.pop(0)
    if len(hits) >= max_calls:
        return True
    hits.append(now)
    return False


def _client_ip() -> str:
    # Railway (this deploy's host) terminates TLS in front of the app and forwards the real
    # client address in X-Forwarded-For; request.remote_addr alone would just be the proxy's own
    # address for every visitor, making the rate limit a no-op. Only the FIRST address in the
    # header is the actual client -- the rest, if present, are intermediate proxies.
    forwarded = request.headers.get("X-Forwarded-For", "")
    return (forwarded.split(",")[0].strip() if forwarded else None) or request.remote_addr or "unknown"


def _ticket_language(text):
    """Language code a ticket is written in: post_lang_core.detect on its text, with the page's
    language deciding the shared-script pairs; the page language when the text has no letters."""
    page_lang = g.get("lang") or i18n_core.DEFAULT_LANG
    return post_lang_core.detect(text or "", page_lang) or page_lang


@app.route("/api/support/ticket", methods=["POST"])
def api_support_ticket():
    """The floating Qumanity Support chat's submit call (templates/partials/_support_widget.html,
    on every public page) -- public, no login required. A logged-in visitor's session auto-links
    the ticket to their account (user_id set, guest_name/guest_contact left NULL, exactly like
    every other authenticated action in this file).

    2026-12-02 (homepage redesign Step 1, owner decisions): a signed-out visitor must give a name
    AND a contact -- an email address or a phone number -- because without one the founder can't
    reply. The ticket is saved first, then the founder is emailed (email_core.
    send_support_ticket_notification) with its reference, "QS-" + the zero-padded id
    (admin_queries_core.ticket_ref). A mail failure is logged and never fails the request: the
    ticket is already in the Admin Panel feed. `website` is a honeypot field real visitors never
    see -- a filled one gets a normal-looking reply and nothing is saved. 10 tickets per IP per hour."""
    if _rate_limited("support_ticket", _client_ip(), max_calls=10, window_seconds=3600):
        return jsonify({"error": "Too many tickets from this connection — please try again later"}), 429
    data = request.get_json(silent=True) or {}
    if (data.get("website") or "").strip():
        print("[support] SUPPORT_TICKET_HONEYPOT")
        return jsonify({"ticket_ref": None, "message": "Thanks, we've received your message."}), 201

    category = data.get("category") if data.get("category") in ("query", "complaint", "proposal") else "query"
    body = _strip_control_chars(str(data.get("body") or "")).strip()[:5000]
    if not body:
        return jsonify({"error": "Please type your message"}), 400
    first_line = " ".join(body.split())
    subject = "Support: " + (first_line[:60] + ("…" if len(first_line) > 60 else ""))
    page = str(data.get("page") or "").strip()
    page = page[:200] if page.startswith("/") else None

    user_id = session.get("user_id")
    guest_name = guest_contact = None
    if not user_id:
        guest_name = _strip_control_chars(str(data.get("name") or "")).strip()[:200]
        guest_contact = _strip_control_chars(str(data.get("contact") or "")).strip()[:200]
        if not guest_name:
            return jsonify({"error": "Your name is required"}), 400
        if not guest_contact:
            return jsonify({"error": "An email address or phone number is required so we can reply"}), 400
        if not (_EMAIL_RE.match(guest_contact) or _PHONE_RE.match(guest_contact)):
            return jsonify({"error": "Enter a valid email address or phone number"}), 400

    # The language the visitor wrote in (from the message's script; Hindi vs Marathi and Bengali
    # vs Assamese decided by the page language), else the page language: shown to the Admin as
    # "Written in Hindi", and the language of the reply email (localization plan Step 9).
    language = _ticket_language(body)
    conn = get_db()
    try:
        ticket_id = admin_queries_core.create(
            conn, user_id, category, subject, body,
            guest_name=guest_name, guest_contact=guest_contact, language=language,
        )
        member = None
        if user_id:
            member = conn.execute("SELECT name, public_id_12 FROM users WHERE id = ?", (user_id,)).fetchone()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()

    ref = admin_queries_core.ticket_ref(ticket_id)
    try:
        email_core.send_support_ticket_notification(
            ticket_id, category, body,
            sender_name=(member["name"] if member else guest_name),
            contact=guest_contact,
            member_public_id=(member["public_id_12"] if member else None),
            page=page, language=language,
        )
    except Exception as e:  # noqa: BLE001 -- the ticket is saved; a mail outage must not fail it
        print(f"[support] SUPPORT_TICKET_EMAIL_FAILED ticket={ref} error_class={type(e).__name__}")
    return jsonify({"ticket_id": ticket_id, "ticket_ref": ref,
                    "message": f"Your ticket {ref} has been received."}), 201


# ---- Account recovery fallback for members with no usable Family Tree (2026-11-14) -- additive
# to recovery_core.py's OTP/Admin-ticket paths and family_recovery_core.py's Family-Tree path,
# never a replacement for either. Creates an ordinary admin_queries ticket (category=
# 'account_recovery'), not a new table -- see migrations/038_account_recovery_fallback.py and
# admin_queries_core.py's own updated docstring for the full schema rationale. Every Admin-side
# action on these tickets lives further down, right after the existing /api/admin/recover-id/*
# routes, since Action A deliberately bridges into that exact code. ----

_PHONE_RE = re.compile(r"^[+]?[0-9][0-9 \-]{6,19}$")
_DOB_MIN_YEAR = 1900


def _strip_control_chars(s: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s or "")


@app.route("/api/recovery/admin-ticket", methods=["POST"])
def api_recovery_admin_ticket():
    """Public, unauthenticated -- for a member who can use NEITHER Family-Tree recovery (no
    usable tree) NOR the OTP self-service path. Deliberately never asks for the requester's own
    Private ID (Part 2.1); contact_method's 'member_private_id' option is someone ELSE's Private
    ID, offered only as a way for the Admin to reach a human who might help verify the requester
    -- not a Family Tree claim, not itself proof of anything (see the Admin-side actions below for
    how that's enforced).

    Anti-enumeration (Part 3.1): when contact_method is 'member_private_id', this route NEVER
    looks the supplied id up against `users` at all -- only format-validates it (9 digits) and
    stores it exactly like a phone/email guest_contact value, so there is no code path here whose
    timing, success, or response shape could differ based on whether that id is real. Any
    resolution happens later, Admin-side, authenticated (see _account_recovery_resolve_candidate()
    below) -- never from this public route.

    Rate-limited tighter than the general /api/support/ticket (5/hour by IP, not 10): this form
    names a specific other member's Private ID in one of its three paths, closer in sensitivity to
    the Family-Tree recovery route's own budget than to a general support query."""
    if _rate_limited("account_recovery_ticket", _client_ip(), max_calls=5, window_seconds=3600):
        return jsonify({"error": "Too many requests. Please try again later."}), 429
    data = request.get_json(silent=True) or {}

    name = _strip_control_chars((data.get("name") or "").strip())[:200]
    dob_raw = (data.get("date_of_birth") or "").strip()
    present_location = data.get("present_location")
    contact_method = (data.get("contact_method") or "").strip()
    contact_value = _strip_control_chars((data.get("contact_value") or "").strip())[:200]

    if not name or not dob_raw or not isinstance(present_location, dict) or not contact_method or not contact_value:
        return jsonify({"error": "Name, date of birth, present location, and a contact method with its value are all required"}), 400

    try:
        dob = dt.date.fromisoformat(dob_raw)
    except ValueError:
        return jsonify({"error": "Date of birth must be a valid date"}), 400
    if dob > dt.date.today() or dob.year < _DOB_MIN_YEAR:
        return jsonify({"error": "Date of birth must be a real date in the past"}), 400

    if contact_method not in admin_queries_core.CONTACT_METHODS:
        return jsonify({"error": "Unsupported contact method"}), 400
    if contact_method == "phone":
        if not _PHONE_RE.match(contact_value):
            return jsonify({"error": "Enter a valid phone number"}), 400
    elif contact_method == "email":
        if not _EMAIL_RE.match(contact_value):
            return jsonify({"error": "Enter a valid email address"}), 400
    else:  # member_private_id
        digits = re.sub(r"\D", "", contact_value)
        if len(digits) != 9:
            return jsonify({"error": "Enter a valid 9-digit Private ID"}), 400
        contact_value = digits

    if not _location_subfields_well_formed(present_location):
        return jsonify({"error": "Present location fields must each be an object with an id"}), 400
    present_country_id = (present_location.get("country") or {}).get("id")
    present_continent_id = (present_location.get("continent") or {}).get("id")
    if present_country_id not in SUBCONTINENT_COUNTRY_IDS:
        # Continent + Country, and an optional State (29 Dec 2026, world states plan G1).
        ok, reason = account_core.check_global_location(present_location)
        if not ok:
            return jsonify({"error": reason}), 400
    else:
        present_state_id = (present_location.get("state") or {}).get("id")
        if present_state_id not in _public_state_ids(present_country_id):
            return jsonify({"error": "Present location needs a valid state/province for its country"}), 400
        ok, reason = _validate_zone_district_tehsil_ancestry(present_country_id, present_state_id, present_location)
        if not ok:
            return jsonify({"error": reason}), 400

    body = (
        f"Account recovery request (no usable Family Tree). Claimed name: {name}. "
        f"Date of birth: {dob.isoformat()}. Contact method: {contact_method}."
    )
    conn = get_db()
    try:
        ticket_id = admin_queries_core.create(
            conn, None, "account_recovery", "Account recovery request (no Family Tree)", body,
            guest_name=name, guest_contact=contact_value,
            date_of_birth=dob.isoformat(), present_location=present_location, contact_method=contact_method,
            language=_ticket_language(body),
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    # Never the claimed name/DOB/contact value -- only the ticket id and WHICH kind of contact
    # method was chosen (never the value itself, per Part 3.1's logging rule).
    print(f"[account_recovery] TICKET_CREATED ticket_id={ticket_id} contact_method={contact_method}")
    return jsonify({
        "status": "received",
        "message": "Your request has been sent to the Admin. They will contact you using the details you provided.",
        "reference": f"REC-{ticket_id:06d}",
    }), 201


@app.route("/api/public-ids/suggest")
def api_public_ids_suggest():
    """Referral-field autocomplete (templates/register.html) -- public (registration itself
    happens logged out), deliberately narrow: a minimum 6-digit prefix before any match is even
    attempted, and the response is the bare 12-digit code ONLY -- never a name, never a location,
    matching social_core.find_person()'s own privacy posture but tighter, since THAT route at
    least requires a session and an exact code; this one takes neither. 30 requests per IP per
    minute -- loose enough for normal typing (a few requests as someone types past 6 digits), tight
    enough that scripting a full sweep of the id space is impractically slow."""
    q = (request.args.get("q") or "").strip()
    if not q.isdigit() or len(q) < 6:
        return jsonify({"suggestions": []})
    if _rate_limited("public_ids_suggest", _client_ip(), max_calls=30, window_seconds=60):
        return jsonify({"error": "Too many requests — please slow down"}), 429
    conn = get_db()
    try:
        # 2026-12-02: suggests the permanent users.public_id_12 (the Q-Card number), never the
        # rotating search_code -- a referrer types the number printed on their card.
        rows = conn.execute(
            """SELECT public_id_12 FROM users
               WHERE public_id_12 LIKE ? AND is_demo = 0 AND is_removed = 0
               ORDER BY public_id_12 LIMIT 8""",
            (q + "%",),
        ).fetchall()
    finally:
        conn.close()
    return jsonify({"suggestions": [r["public_id_12"] for r in rows]})


def _qpunch_message_in_scope(conn, scope, message_id):
    """Fetches a qpunch_queue_messages row by id and confirms it's inside the caller's scope --
    global sees any message; location scope sees only its own (level, location_id). Returns the
    row as a dict, or None if the message doesn't exist OR exists but belongs to a different
    location -- the two cases are deliberately indistinguishable to the caller. A 404 either way
    means a village head probing another village's message id learns nothing: not that it
    exists, not that it doesn't."""
    row = conn.execute("SELECT * FROM qpunch_queue_messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        return None
    if scope["scope"] == "global":
        return dict(row)
    if row["level"] == scope["level"] and row["location_id"] == scope["location_id"]:
        return dict(row)
    return None


def _log_qpunch_action(conn, message_id, actor_user_id, action, detail=None):
    conn.execute(
        "INSERT INTO qpunch_queue_actions (message_id, actor_user_id, action, detail, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (message_id, actor_user_id, action, detail, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
    )


@app.route("/api/admin/panel/council/<int:message_id>")
@login_required
def api_admin_panel_council_detail(message_id):
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        message = _qpunch_message_in_scope(conn, scope, message_id)
        if not message:
            return jsonify({"error": "Message not found"}), 404
        message["actions"] = [
            dict(a) for a in conn.execute(
                """SELECT a.actor_user_id, a.action, a.detail, a.created_at, u.name AS actor_name
                   FROM qpunch_queue_actions a JOIN users u ON u.id = a.actor_user_id
                   WHERE a.message_id = ? ORDER BY a.created_at""", (message_id,),
            ).fetchall()
        ]
        message["attachments"] = qmail_core.attachments_for(conn, "council", message_id)
        _log_qpunch_action(conn, message_id, session["user_id"], "viewed")
        conn.commit()
    finally:
        conn.close()
    return jsonify(message)


@app.route("/api/admin/panel/council/<int:message_id>/reply", methods=["POST"])
@login_required
def api_admin_panel_council_reply(message_id):
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin access required"}), 403
    text = ((request.get_json(silent=True) or {}).get("message") or "").strip()
    if not text:
        return jsonify({"error": "Reply message is required"}), 400
    conn = get_db()
    try:
        message = _qpunch_message_in_scope(conn, scope, message_id)
        if not message:
            return jsonify({"error": "Message not found"}), 404
        _log_qpunch_action(conn, message_id, session["user_id"], "replied", text)
        conn.execute("UPDATE qpunch_queue_messages SET status = 'answered' WHERE id = ?", (message_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/admin/panel/council/<int:message_id>/close", methods=["POST"])
@login_required
def api_admin_panel_council_close(message_id):
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        message = _qpunch_message_in_scope(conn, scope, message_id)
        if not message:
            return jsonify({"error": "Message not found"}), 404
        _log_qpunch_action(conn, message_id, session["user_id"], "closed")
        conn.execute("UPDATE qpunch_queue_messages SET status = 'closed' WHERE id = ?", (message_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/qoins/config")
@login_required
def api_qoins_config():
    """The allowed Qoin values and every post price, in Qoins (Qoin-only economy, 2026-12-22). The
    currency fields stay for older phone app builds and always name the Qoin, never a rupee."""
    return jsonify({"currency": qoin_core.QOIN_UNIT["currency"], "symbol": qoin_core.QOIN_UNIT["currency_symbol"],
                    "currency_name": qoin_core.QOIN_UNIT["currency_name"], "denominations": qoin_core.DENOMINATIONS,
                    "village_prices": qoin_core.VILLAGE_PRICES, "paid_prices": qoin_core.PAID_PRICES})


@app.route("/api/qoins/preview")
def api_qoins_preview():
    """?amount=289 -> the Qoins that amount becomes."""
    try:
        amount = int(request.args.get("amount", ""))
        return jsonify({"amount": amount, "qoins": qoin_core.to_qoins(amount)})
    except ValueError as e:
        return jsonify({"error": str(e) or "Enter a whole number"}), 400


@app.route("/api/user/languages", methods=["GET", "POST"])
@login_required
def api_user_languages():
    """GET the member's interface languages and which one is in use. POST {"preferred": "<code>"}
    switches it. The code must be one of the member's own languages (i18n_core.ui_languages:
    English, the mother tongue and the languages of their places, owner decision L1 of 28 Dec 2026);
    anything else is refused, and the retired third
    "daily-use" language can no longer be set ({"daily": ...} is refused too).

    Answers {"languages": [...], "preferred": <stored code or null>, "current": <code in use>};
    "current" is what pages are drawn in (i18n_core.resolve_lang), which can differ from a stored
    preference that is no longer allowed."""
    conn = get_db()
    user = _current_user_row(conn)
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if data.get("daily"):
            conn.close()
            return jsonify({"error": "The daily-use language is no longer offered. Choose English or your mother tongue.",
                            "error_code": "lang.daily_retired"}), 400
        if "preferred" in data:
            code = (data.get("preferred") or "").strip().lower()
            available = {l["code"] for l in i18n_core.ui_languages(user)}
            if code and code not in available:
                conn.close()
                return jsonify({"error": "Choose a language from your list.", "error_code": "lang.not_allowed"}), 400
            conn.execute("UPDATE users SET preferred_language = ? WHERE id = ?", (code or None, user["id"]))
            conn.commit()
            user = _current_user_row(conn)
    conn.close()
    return jsonify({"languages": i18n_core.ui_languages(user), "preferred": user["preferred_language"],
                    "current": i18n_core.resolve_lang(user)})


@app.route("/dashboard")
@login_required
def dashboard():
    """Bare /dashboard, kept only as a redirect to the Account-ID-addressed URL below
    (dashboard_for_account) -- 2026-12-01, Dashboard Redesign Phase 1 follow-up. This endpoint
    NAME is still "dashboard" on purpose: every existing `url_for("dashboard")` call site
    (login/card-login's JSON `redirect` field, index()'s already-signed-in bounce, the retired
    /chat and /qmail-not-activated redirects, registration completion, etc. -- 13 call sites) and
    any stale bookmark to the old bare /dashboard keeps resolving exactly as before, lands here,
    and gets redirected on to the correct URL -- none of those call sites needed to change."""
    conn = get_db()
    row = conn.execute("SELECT account_id FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    conn.close()
    if not row:
        session.pop("user_id", None)
        return redirect(url_for("login"))
    return redirect(url_for("dashboard_for_account", account_id=row["account_id"]))


@app.route("/dashboard/<account_id>")
@login_required
def dashboard_for_account(account_id):
    """User dashboard: Home (the Unified Chat Architecture's list+feed, promoted here from the
    now-retired standalone /chat page, 2026-11-24) plus the original Private/Personal/Public/
    Global tabs, reached via a left icon rail instead of the old horizontal tab bar -- same
    panels, same ids, same backing JS, just restyled navigation. Karma/Activities have zero real
    backing data anywhere in this repo yet, so they're shown as honest empty-state sections, not
    fabricated numbers.

    2026-12-01 (Account-ID dashboard URL): the URL path segment is cosmetic/bookmarkable, never an
    access-control mechanism -- WHOSE dashboard renders is still decided purely by
    session["user_id"] via _profile_for() below, exactly as before this change. The account_id in
    the URL is only ever compared against the signed-in member's own CURRENT account_id; it is
    never used to look up or render a different account. A stale one (an old bookmark from before
    the member moved and got a new account_id, a typo, someone else's copy-pasted link) redirects
    to the member's own correct, current URL instead of silently rendering under the wrong
    address -- it never renders a mismatched account_id's dashboard, and never reveals whether any
    particular account_id string exists."""
    profile = _profile_for(session["user_id"])
    if not profile:
        session.pop("user_id", None)
        return redirect(url_for("login"))
    if account_id != profile["account_id"]:
        return redirect(url_for("dashboard_for_account", account_id=profile["account_id"]))
    all_langs = [l for g in i18n_core.GROUPS for l in _load_json(LANGUAGES_FILE).get(g, [])]
    # Q-Play (Phase 7, 2026-11-30): the ribbon tracks the member's own VILLAGE, not whichever
    # level tab happens to be selected in the Public board widget below it -- News/Announcements/
    # Winners are a property of a real place the member belongs to, not of whatever location
    # they're currently browsing. Village-only (not "deepest available level") is a deliberate v1
    # scoping choice: Winners is Village-only anyway, and a member with no village (outside the
    # Indian sub-continent's village-depth data) simply gets no ribbon -- qplay.js already hides
    # itself cleanly when data-location-id is empty.
    qplay_location_id = (profile["present_location_struct"].get("village") or {}).get("id")
    # Gates the Test Cycle admin panel's markup at render time (2026-10-17) -- its DATA still
    # comes from /api/admin/test-cycle/panel (which re-checks _is_admin() itself), this only
    # decides whether the empty shell exists in the page at all for a non-admin viewer.
    # is_admin_panel_user (2026-10-18) is DELIBERATELY a separate template variable from
    # is_admin, even though they're identical today -- is_admin keeps meaning exactly "the
    # Founder" for every existing use (the test-cycle checkbox, etc.); the new Admin tab is
    # gated by the new, future-proof function (_is_admin_panel_user()) so a future Q-Punch
    # council role only has to change in one place.
    # Members under 18 (2026-12-24): a short card on the Private tab, and the Guardians and Qoins
    # link for a minor or a guardian. The Board stays visible (view only, owner's age ladder).
    conn = get_db()
    try:
        me = _current_user_row(conn)
        minor = minor_core.is_minor(me)
        has_wards = bool(minor_core.links_for_guardian(conn, me["id"]))
        # The village election card shows for the member's own village once its elections run
        # (or its demo runs) -- every village, owner rule 28 Dec 2026.
        election_village_id = qplay_location_id if election_core.village_election_state(
            conn, qplay_location_id)["mode"] else ""
    finally:
        conn.close()
    return render_template(
        "dashboard.html", profile=profile, all_languages=all_langs,
        is_admin=_is_admin(), is_admin_panel_user=_is_admin_panel_user(),
        is_staff=_has_staff_role(),
        qplay_level="village", qplay_location_id=qplay_location_id,
        is_minor=minor, show_guardians_link=minor or has_wards,
        election_village_id=election_village_id,
    )


@app.route("/qmail")
@login_required
def qmail_page():
    """The full-screen Qmail interface (2026-10-18) -- a standalone page, not a dashboard tab, so
    it gets its own scroll/focus context and a real, bookmarkable URL (see docs/QMAIL.md). Needs
    far less than the dashboard's own _profile_for(): just enough to render the header and know
    whether to send an unactivated member back to the dashboard, where the activation UI actually
    lives (#qm-qmail-card) -- this page assumes an address already exists, it doesn't mint one."""
    conn = get_db()
    user = conn.execute("SELECT name, qmail_username FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    conn.close()
    # 2026-11-01 (diagnostic hardening): a member who believes they activated but whose write
    # silently failed lands right back here with no explanation -- this log line distinguishes
    # that case (not user, or user with no qmail_username) from a normal, successful page load.
    if not user:
        print(f"[qmail] QMAIL_PAGE_REDIRECT user_id={session.get('user_id')} reason=no_such_user target=login")
        session.pop("user_id", None)
        return redirect(url_for("login"))
    if not user["qmail_username"]:
        print(f"[qmail] QMAIL_PAGE_REDIRECT user_id={session['user_id']} reason=not_activated target=dashboard")
        return redirect(url_for("dashboard"))
    return render_template("qmail.html", member_name=user["name"])


@app.route("/chat")
@login_required
def chat_page():
    """Retired (Chat-as-Dashboard Phase 2 Step 2, 2026-11-24): the standalone Teams-style chat UI
    this route used to render is now the dashboard's own Home tab -- see dashboard(). Kept as a
    redirect for one release (bookmarks, any stale client-side link) rather than removed outright;
    delete this route entirely once that's elapsed."""
    return redirect(url_for("dashboard"))


@app.route("/api/me")
@login_required
def api_me():
    """The signed-in person's profile for the phone app — the dashboard's Private-profile data.
    The readable IDs and the 9-digit Private ID are left out (the code is revealed only via
    /api/user/private-code, after the PIN is typed again)."""
    profile = _profile_for(session["user_id"])
    if not profile:
        return jsonify({"error": "Please sign in again"}), 401
    for hidden in ("private_id", "account_id", "kundali_view", "element_bars", "planets"):
        profile.pop(hidden, None)
    profile["is_admin"] = _is_admin()
    profile["profile_picture_url"] = f"/api/users/{session['user_id']}/profile-picture" if profile.get("has_profile_picture") else None
    # The voting lock (board translation plan Step 3): the post waiting for this member's vote, so
    # any page (and the phone app) can show the floating bar. Added fields only.
    conn = get_db()
    try:
        board_core.ensure_tables(conn)
        user = _current_user_row(conn)
        lock = board_lock_core.pending(conn, user["id"], json.loads(user["present_location_json"] or "{}"))
    finally:
        conn.close()
    profile["board_pending"] = lock["pending"]
    profile["board_released"] = lock["released"]
    # Members under 18 (2026-12-24): is_minor and adult_from (the 18th birthday) so the dashboard
    # and the phone app can hide the Board and elections. Added fields only.
    profile.update(minor_core.status_for(user))
    return jsonify(profile)


@app.route("/api/profile/picture", methods=["POST"])
@login_required
def api_profile_picture_upload():
    """Self-service, immediate -- unlike /api/dashboard/edit-request, this never goes through
    council approval (see profile_picture_core.py's module docstring: a picture is cosmetic, not
    a foundational identity fact)."""
    file = request.files.get("picture")
    if not file or not file.filename:
        return jsonify({"error": "Choose an image to upload"}), 400
    data = file.read()
    if not data:
        return jsonify({"error": "Choose an image to upload"}), 400
    conn = get_db()
    try:
        profile_picture_core.save_profile_picture(conn, session["user_id"], file.filename, file.content_type, data)
    except profile_picture_core.ImageTypeError as e:
        return jsonify({"error": str(e)}), 400
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "ok"})


@app.route("/api/users/<int:user_id>/profile-picture")
def api_profile_picture_serve(user_id):
    # Not @login_required on purpose: an <img src> request sends cookies like any other same-
    # origin request, but a logged-out browser tab showing a cached page shouldn't 302 to the
    # login page in place of the image -- a clean 404 degrades the same way "no picture" already does.
    viewer_user_id = session.get("user_id")
    conn = get_db()
    try:
        picture = profile_picture_core.get_profile_picture(conn, user_id, viewer_user_id)
    finally:
        conn.close()
    if not picture:
        return jsonify({"error": "No profile picture"}), 404
    res = send_file(io.BytesIO(picture), mimetype="image/jpeg", as_attachment=False)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Cache-Control"] = "private, max-age=3600"
    return res


@app.route("/api/user/pin", methods=["POST"])
@login_required
def api_change_pin():
    """Change the 5-character PIN (the current PIN is required). Old app tokens stop working;
    the app receives a fresh one."""
    data = request.get_json(silent=True) or {}
    current, new = str(data.get("current_pin", "")), str(data.get("new_pin", ""))
    if not PIN_RE.fullmatch(new):
        return jsonify({"error": PIN_FORMAT_ERROR}), 400
    conn = get_db()
    user = _current_user_row(conn)
    if not user["pin_hash"] or not check_password_hash(user["pin_hash"], current):
        conn.close()
        return jsonify({"error": "Your current PIN is not correct"}), 403
    new_hash = generate_password_hash(new)
    conn.execute("UPDATE users SET pin_hash = ?, pin_fails = 0, pin_locked_until = NULL WHERE id = ?", (new_hash, user["id"]))
    conn.commit()
    conn.close()
    body = {"status": "ok"}
    if data.get("client") == "app":
        body["token"] = _issue_app_token(user["id"], new_hash)
    return jsonify(body)


# ---- App tour and the one-time rating & review (review_core.py) ----

@app.route("/api/onboarding")
@login_required
def api_onboarding():
    """{tour: null|"done"|"skipped", review_done: bool} -- the app shows the tour, then the one rating ask."""
    conn = get_db()
    try:
        return jsonify(review_core.status(conn, session["user_id"]))
    finally:
        conn.close()


@app.route("/api/onboarding/tour", methods=["POST"])
@login_required
def api_onboarding_tour():
    conn = get_db()
    try:
        review_core.set_tour(conn, session["user_id"], (request.get_json(silent=True) or {}).get("status"))
        return jsonify(review_core.status(conn, session["user_id"]))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/onboarding/welcome", methods=["POST"])
@login_required
def api_onboarding_welcome():
    """The member confirmed they saved their Private ID: the first-day welcome is done."""
    conn = get_db()
    try:
        review_core.ensure_tables(conn)
        review_core.set_welcome(conn, session["user_id"], "done")
        return jsonify(review_core.status(conn, session["user_id"]))
    finally:
        conn.close()


def _checklist_response(conn):
    data = getting_started_core.state(conn, session["user_id"])
    user = conn.execute("SELECT present_location_json FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    data["global_account"] = account_core.account_access_type(json.loads(user["present_location_json"] or "{}")) == "global"
    # "Skip for now" lasts until the member signs in again (it lives in this sign-in's session).
    data["skipped"] = bool(session.get("qm_checklist_skipped"))
    return jsonify(data)


@app.route("/api/onboarding/checklist", methods=["GET", "POST"])
@login_required
def api_onboarding_checklist():
    """Getting started checklist (getting_started_core.py). GET returns it (and credits the held
    welcome bonus the first time every task is done). POST {seen: "public"|"global"} records a
    finished guide; {skip: true} hides it until the next sign-in; {skip: false} brings it back."""
    conn = get_db()
    try:
        review_core.ensure_tables(conn)
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            if "skip" in data:
                session["qm_checklist_skipped"] = bool(data.get("skip"))
            if data.get("seen"):
                getting_started_core.mark_seen(conn, session["user_id"], data.get("seen"))
        return _checklist_response(conn)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/reviews", methods=["POST"])
@login_required
def api_review_submit():
    """One rating (1-5) + review (max 100 characters) per member, ever. {decline: true} uses the chance without one."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        if data.get("decline"):
            review_core.decline_review(conn, session["user_id"])
        else:
            review_core.submit_review(conn, session["user_id"], data.get("rating"), data.get("text"), bool(data.get("allow_public")),
                                      "app" if data.get("client") == "app" else "web")
        return jsonify({"status": "ok"}), 201
    except PermissionError as e:
        return jsonify({"error": str(e)}), 409
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/reviews/public")
def api_reviews_public():
    """Average rating and the admin-approved public reviews (first name + village only) -- for the home page / marketing."""
    conn = get_db()
    try:
        return jsonify(review_core.public_reviews(conn))
    finally:
        conn.close()


@app.route("/api/admin/reviews")
@login_required
def api_admin_reviews():
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        return jsonify({"reviews": review_core.all_reviews(conn)})
    finally:
        conn.close()


@app.route("/api/admin/reviews/<int:review_id>/approve", methods=["POST"])
@login_required
def api_admin_review_approve(review_id):
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        review_core.set_approved(conn, review_id, bool((request.get_json(silent=True) or {}).get("approved", True)))
        return jsonify({"status": "ok"})
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


def _mother_tongue_native(user) -> str:
    """The member's mother tongue in its own script (e.g. "ଓଡ଼ିଆ" for Odia, "Español" for Spanish),
    else the stored English name."""
    info = i18n_core.named_language(user["language"])
    return (info or {}).get("native") or user["language"] or "—"


def _profile_for(user_id):
    """Private-profile data shared by the website dashboard and the app (/api/me); None if no such user."""
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    zodiac = conn.execute("SELECT * FROM user_zodiac WHERE user_id = ?", (user_id,)).fetchone()
    elemental = conn.execute(
        "SELECT * FROM user_elemental_profile WHERE user_id = ?", (user_id,)
    ).fetchone()
    if not user:
        conn.close()
        return None

    # The language place names are shown in: the page's own language for a website request (the
    # member's choice, already checked against the 2-language rule), else the stored choice (app).
    place_lang = g.get("lang") if g.get("lang_signed_in") else (user["preferred_language"] or None)
    dob = dt.date.fromisoformat(user["dob"])
    today = dt.date.today()
    age_years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    age_category = {"A1": "Balak (Child)", "A2": "Yuvak (Youth)", "A3": "Varishth (Senior)", "A4": "Vridh (Elder)"}[
        id_generator.age_code(dob)
    ]

    planets = json.loads(zodiac["planetary_positions"]) if zodiac and zodiac["planetary_positions"] else {}

    element_bars = []
    if elemental:
        counts = {
            "Fire": elemental["fire_balance"], "Earth": elemental["earth_balance"],
            "Air": elemental["air_balance"], "Water": elemental["water_balance"],
        }
        max_count = max(counts.values()) or 1
        for name, count in counts.items():
            element_bars.append({
                "name": name, "count": count,
                "width_pct": max(8, round(100 * count / max_count)),
                "css_class": "el-fill--" + name.lower(),
            })

    profile = {
        "private_id": user["private_id"],
        "account_id": user["account_id"],
        "name": user["name"],
        "middle_name": user["middle_name"] or "",
        "gender": user["gender"],
        "dob": user["dob"],
        "tob": user["tob"],
        "age_years": age_years,
        "age_category": age_category,
        "age_code": id_generator.age_code(dob),
        "email": user["email"],
        "phone": user["phone"],
        "mother_tongue": user["language"] or "—",
        # The mother tongue in its own script (e.g. "ଓଡ଼ିଆ" for Odia), for the dashboard's chips.
        "mother_tongue_native": _mother_tongue_native(user),
        "daily_language": user["daily_language"] or "",
        "languages": _user_languages(user),
        "preferred_language": user["preferred_language"] or "",
        # Owner 2026-12-26: the dashboard Kundali opens on the Lagna chart (House 1 = rising sign);
        # without a recorded birth time the rising sign is a guess, so it opens on the Moon chart.
        "kundali_view": kundali_analyser.analyse(
            user["dob"], json.loads(zodiac["birth_chart"]),
            basis="lagna" if user["birth_time_known"] else "chandra",
            birth_time_known=bool(user["birth_time_known"])) if zodiac and zodiac["birth_chart"] else None,
        "sun_sign": zodiac["sun_sign"] if zodiac else None,
        "sun_element": zodiac["sun_element"] if zodiac else None,
        "moon_sign": zodiac["moon_sign"] if zodiac else None,
        "moon_nakshatra": zodiac["moon_nakshatra"] if zodiac else None,
        "ascendant_sign": zodiac["ascendant_sign"] if zodiac else None,
        # Without a recorded birth time the stored summary's rising sign came from 12:00 noon, so
        # the dashboard shows the summary without it (owner 2026-12-26).
        "kundali_summary": (zodiac["kundali_summary"] if user["birth_time_known"] else zodiac_core.generate_kundali_summary(
            {"sun_sign": zodiac["sun_sign"], "sun_element": zodiac["sun_element"], "moon_sign": zodiac["moon_sign"],
             "moon_nakshatra": zodiac["moon_nakshatra"], "ascendant_sign": None})) if zodiac else None,
        "planets": planets,
        "elemental_balance": dict(elemental) if elemental else None,
        "element_bars": element_bars,
        "birth_location": _location_display(json.loads(user["birth_location_json"]), conn, place_lang),
        "present_location": _location_display(json.loads(user["present_location_json"]), conn, place_lang),
        # Each place also carries name_local in the page's language (localization Step 5).
        "birth_location_struct": location_i18n_core.localize(conn, json.loads(user["birth_location_json"]), place_lang),
        "present_location_struct": location_i18n_core.localize(conn, json.loads(user["present_location_json"]), place_lang),
        # Global Account (2026-11-08): derived live from present_location_json via
        # account_access_type() -- see that function's docstring for why this is never a
        # separate persisted column. Drives the Dashboard's Public-tab visibility and nothing
        # else here; every backend permission check (board_core, election_core) already
        # enforces its own rule independently of this flag.
        "is_global_account": account_access_type(json.loads(user["present_location_json"])) == "global",
        "birth_time_known": bool(user["birth_time_known"]),
        "religion_belief": user["religion_belief"],
        "has_profile_picture": bool(user["profile_picture"]),
        "profile_picture_updated_at": user["profile_picture_updated_at"] or "",
    }
    conn.close()
    return profile


# ---- Relationship status + work profile (Private account, 2026-09-28) ----
# Self-service (no council approval): unlike PROFILE_CHANGE_FIELDS below, these never touch
# kundali/zodiac/location, so there's nothing for a council to verify.
RELATIONSHIP_STATUSES = ("single", "married", "divorced_widowed")
WORK_PROFILES = ("unemployed_student", "employed", "govt", "security", "medical", "other")

# Spiritual path (2026-10-28): set once at registration, then locked -- see api_auth_register
# and migrations/031_religion_belief.py. A private Account field only -- see the note above
# api_global_data() (around line 3568) for why this is never shown publicly and has had no
# connection to any Marquee since 2026-11-08.
RELIGION_BELIEF_VALUES = ("hindu", "christian", "muslim", "sikh", "buddhist", "jain", "other", "prefer_not_to_say")


@app.route("/api/profile/personal-details", methods=["GET", "POST"])
@login_required
def api_profile_personal_details():
    conn = get_db()
    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            sets, vals = [], []
            if "relationship_status" in data:
                status = data.get("relationship_status") or None
                if status is not None and status not in RELATIONSHIP_STATUSES:
                    return jsonify({"error": "Unknown relationship status"}), 400
                sets.append("relationship_status = ?"); vals.append(status)
                has_children = bool(data.get("has_children")) if status == "married" else None
                sets.append("has_children = ?"); vals.append(1 if has_children else (0 if has_children is not None else None))
                sons = max(0, int(data.get("sons_count") or 0)) if has_children else 0
                daughters = max(0, int(data.get("daughters_count") or 0)) if has_children else 0
                sets.append("sons_count = ?"); vals.append(sons)
                sets.append("daughters_count = ?"); vals.append(daughters)
            if "work_profile" in data:
                wp = data.get("work_profile") or None
                if wp is not None and wp not in WORK_PROFILES:
                    return jsonify({"error": "Unknown work profile"}), 400
                sets.append("work_profile = ?"); vals.append(wp)
                sets.append("work_profile_other = ?"); vals.append((data.get("work_profile_other") or "").strip()[:120] if wp == "other" else None)
            if sets:
                vals.append(session["user_id"])
                conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", vals)
                conn.commit()
            return jsonify({"status": "ok"})
        row = conn.execute(
            "SELECT relationship_status, has_children, sons_count, daughters_count, work_profile, work_profile_other FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        return jsonify({
            "relationship_status": row["relationship_status"],
            "has_children": bool(row["has_children"]) if row["has_children"] is not None else None,
            "sons_count": row["sons_count"] or 0,
            "daughters_count": row["daughters_count"] or 0,
            "work_profile": row["work_profile"],
            "work_profile_other": row["work_profile_other"],
        })
    finally:
        conn.close()


PROFILE_CHANGE_FIELDS = ("name", "middle_name", "email", "phone", "dob", "tob", "birth_location", "present_location")
FOUNDATIONAL_FIELDS = ("dob", "tob", "birth_location", "present_location")  # only a council can approve these
# private_id_9digit is deliberately NOT in PROFILE_CHANGE_FIELDS: it never reaches a ticket via
# the generic self-service edit route (api_dashboard_edit_request). The only place a request can
# set it is identity_core.submit_request() (id_change_a/id_change_b), always to the literal
# sentinel "REGENERATE" -- a client-supplied 9-digit value is never trusted or applied.
PRIVATE_CODE_REGENERATE_SENTINEL = "REGENERATE"


def _ensure_profile_change_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS profile_change_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, fields_json TEXT NOT NULL,
        reason TEXT, status TEXT NOT NULL DEFAULT 'pending', decided_by INTEGER, decided_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    conn.commit()
    identity_core.ensure_tables(conn)
    # 2026-12-03 (migrations/058): old vs new values, the PC-000123 reference and the Mentor's
    # decision note -- see profile_edit_core.py.
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(profile_change_requests)")}
    for col in ("old_values_json", "ref", "decision_note"):
        if col not in cols:
            conn.execute(f"ALTER TABLE profile_change_requests ADD COLUMN {col} TEXT")
    conn.commit()
    birth_change_core.ensure_tables(conn)  # 26 Dec 2026, migrations/084


@app.route("/api/dashboard/edit-request", methods=["POST"])
@login_required
def api_dashboard_edit_request():
    """LEGACY route, kept for older clients (the phone app). Name/middle name/email/phone now go
    through profile_edit_core's add-vs-change rule (2026-12-03) exactly like /api/profile/save:
    adding a missing value saves at once, changing one queues a PC- ticket for a Mentor. Unlike
    /api/profile/save, a BLANK contact field here means "leave it alone" (older clients send every
    field, blank when untouched) -- clearing a value is only possible through /api/profile/save.

    dob/tob/birth & present location are "foundational" per the founder's rule and still queue as
    their own ticket for a decision (api_admin_profile_decide) before they apply, written into the
    user's real folder as a durable record, as before."""
    data = request.get_json(force=True) or {}
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    zodiac = conn.execute(
        "SELECT sun_element FROM user_zodiac WHERE user_id = ?", (session["user_id"],)
    ).fetchone()
    if not user:
        conn.close()
        return jsonify({"error": "Not found"}), 404

    contact = {k: data.get(k) for k in profile_edit_core.CONTACT_FIELDS if str(data.get(k) or "").strip()}
    fields = {k: data.get(k) for k in FOUNDATIONAL_FIELDS if data.get(k) not in (None, "")}
    if not contact and not fields:
        conn.close()
        return jsonify({"error": "Nothing to change"}), 400

    if "present_location" in fields:
        # 2026-11-08 Q-Punch hardening: reject a malformed/inconsistent present_location at
        # submission time, before any council/Admin ever sees the ticket -- see
        # _validate_present_location_change()'s docstring for why this check didn't exist before.
        ok, reason = _validate_present_location_change(conn, session["user_id"], fields["present_location"])
        if not ok:
            conn.close()
            return jsonify({"error": reason}), 400

    _ensure_profile_change_table(conn)
    cycle_id = cycle_middleware.get_active_cycle_id(conn)
    result = {"saved": [], "queued": [], "ref": None}
    # Birth date/time (owner rule 26 Dec 2026): same rule as /api/profile/birth -- adding a missing
    # time saves, the one free time change saves, everything else is a council ticket. An older
    # client can't show the "one free change" warning, so its time change is treated as confirmed
    # only when it says so (confirm_free); otherwise it gets the error text to show.
    birth = {k: fields.pop(k) for k in ("dob", "tob") if k in fields}
    if birth.get("dob") == user["dob"]:
        birth.pop("dob")
    if birth:
        try:
            br = birth_change_core.save(conn, session["user_id"], {**birth, "reason": data.get("reason", ""),
                                                                  "confirm_free": data.get("confirm_free")},
                                        _recompute_profile, cycle_id)
        except birth_change_core.BirthChangeError as e:
            if not (contact or fields) or str(e) != "Nothing to change":
                conn.close()
                return jsonify({"error": str(e)}), 400
        else:
            if br["ref"]:
                result["queued"] = sorted(set(result["queued"]) | set(birth))
                result["ref"] = br["ref"]
            else:
                result["saved"] = sorted(set(result["saved"]) | {"tob"})
    if contact:
        try:
            birth_result = result
            result = profile_edit_core.save(conn, session["user_id"], {**contact, "reason": data.get("reason", "")}, cycle_id)
            result["saved"] = sorted(set(result["saved"]) | set(birth_result["saved"]))
            result["queued"] = sorted(set(result["queued"]) | set(birth_result["queued"]))
            result["ref"] = result["ref"] or birth_result["ref"]
        except profile_edit_core.ProfileEditError as e:
            # Unchanged contact fields alongside a real foundational or birth change are fine.
            if not ((fields or birth) and str(e) == "Nothing to change"):
                conn.close()
                return jsonify({"error": str(e)}), 400

    if fields:
        conn.execute("INSERT INTO profile_change_requests (user_id, fields_json, reason, cycle_id) VALUES (?, ?, ?, ?)",
                     (session["user_id"], json.dumps(fields), data.get("reason", ""), cycle_id))
        conn.commit()

    recorded = dict(fields)
    if result["queued"]:
        recorded.update({k: contact.get(k) for k in result["queued"]})
    if recorded:
        birth_location = json.loads(user["birth_location_json"])
        location_dir = folder_connector.resolve_location_dir(birth_location)
        if location_dir is not None:
            user_dir = folder_connector.create_user_folder(location_dir, "BORN_HERE", zodiac["sun_element"], user["private_id"])
            folder_connector.save_change_request(user_dir, {
                "requested_by": user["private_id"], "fields": recorded, "reason": data.get("reason", ""),
                "requested_at": dt.datetime.utcnow().isoformat() + "Z",
            })
    conn.close()
    return jsonify({
        "status": "queued" if (fields or result["queued"]) else "saved",
        "saved": result["saved"], "queued": result["queued"], "ref": result["ref"],
    })


@app.route("/api/profile/save", methods=["GET", "POST"])
@login_required
def api_profile_save():
    """Edit Profile (2026-12-03, owner decisions 1-4): GET = saved values, verified flags and the
    pending change; POST {name, middle_name, email, phone, reason} applies the add-vs-change rule
    (profile_edit_core.py). A field left out of the body is untouched; a field sent as "" is a
    request to clear it, which counts as a change. Response: {saved: [...], queued: [...],
    ref: "PC-000123" | null, state: {...}}."""
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        if request.method == "GET":
            return jsonify(profile_edit_core.state(conn, session["user_id"]))
        data = request.get_json(silent=True) or {}
        submitted = {k: data[k] for k in profile_edit_core.CONTACT_FIELDS if k in data}
        submitted["reason"] = data.get("reason", "")
        try:
            result = profile_edit_core.save(conn, session["user_id"], submitted, cycle_middleware.get_active_cycle_id(conn))
        except profile_edit_core.ProfileEditError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(result)
    finally:
        conn.close()


@app.route("/api/profile/save/cancel", methods=["POST"])
@login_required
def api_profile_save_cancel():
    """Withdraws the member's own pending name/email/phone change (status 'cancelled')."""
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        if not profile_edit_core.cancel_pending(conn, session["user_id"]):
            return jsonify({"error": "No change is waiting for approval"}), 404
        return jsonify({"status": "cancelled", "state": profile_edit_core.state(conn, session["user_id"])})
    finally:
        conn.close()


@app.route("/api/profile/birth", methods=["GET", "POST"])
@login_required
def api_profile_birth():
    """Birth date and time (owner rule 26 Dec 2026, birth_change_core.py). GET = saved date/time,
    whether the one free time change is left, who reviews, and the waiting change. POST {dob, tob,
    reason, confirm_free, preview}: preview=true only answers what saving would do
    ({outcome: add_time | free_time_change | needs_approval | nothing, reviewer}); otherwise
    saves. A saved time recomputes the Kundali at once."""
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        if request.method == "GET":
            return jsonify(birth_change_core.state(conn, session["user_id"]))
        data = request.get_json(silent=True) or {}
        submitted = {k: data.get(k) for k in ("dob", "tob", "reason", "confirm_free")}
        try:
            if data.get("preview"):
                return jsonify(birth_change_core.preview(conn, session["user_id"], submitted))
            attachment = data.get("attachment")
            raw = _decode_proof(attachment) if attachment else None
            res = birth_change_core.save(conn, session["user_id"], submitted, _recompute_profile,
                                         cycle_middleware.get_active_cycle_id(conn))
            if raw is not None and res["ref"]:
                res["state"] = birth_change_core.add_proof(conn, session["user_id"], attachment.get("filename"),
                                                           attachment.get("content_type"), raw)
        except (birth_change_core.BirthChangeError, ValueError, qmail_core.AttachmentTypeError) as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(res)
    finally:
        conn.close()


def _decode_proof(attachment):
    """{filename, content_type, data (base64)} -> bytes; same 2 MB cap and file types as Q-Mail
    (checked again in identity_core.save_attachment)."""
    try:
        return base64.b64decode(attachment["data"], validate=True)
    except (KeyError, TypeError, ValueError):
        raise ValueError("Could not read the attached file")


@app.route("/api/profile/birth/proof", methods=["POST"])
@login_required
def api_profile_birth_proof():
    """The member uploads a birth certificate or other proof to their waiting birth change."""
    data = request.get_json(silent=True) or {}
    attachment = data.get("attachment") or {}
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        st = birth_change_core.add_proof(conn, session["user_id"], attachment.get("filename"),
                                         attachment.get("content_type"), _decode_proof(attachment))
        return jsonify({"status": "ok", "state": st})
    except (birth_change_core.BirthChangeError, ValueError, qmail_core.AttachmentTypeError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/profile/birth/note", methods=["POST"])
@login_required
def api_profile_birth_note():
    """The member replies on their waiting birth change."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        pending = birth_change_core.pending_ticket(conn, session["user_id"])
        if not pending:
            return jsonify({"error": "No change is waiting for approval"}), 404
        birth_change_core.add_note(conn, pending, session["user_id"], "member", data.get("body"))
        return jsonify({"status": "ok", "state": birth_change_core.state(conn, session["user_id"])})
    except birth_change_core.BirthChangeError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/admin/profile-changes/<int:request_id>/note", methods=["POST"])
@login_required
def api_admin_profile_change_note(request_id):
    """A reviewer's message on a waiting birth change (also sent to the member's Q-Mail);
    ask_proof=true asks for a birth certificate or other proof. Same scope as deciding it, and
    never on your own request."""
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ?", (request_id,)).fetchone()
        if not row or row["request_type"] != birth_change_core.REQUEST_TYPE or not _profile_change_scope_ok(scope, row):
            return jsonify({"error": "Request not found"}), 404
        if row["user_id"] == session["user_id"]:
            return jsonify({"error": "You can't approve or reject your own change. Another council head or a Mentor must decide it."}), 403
        birth_change_core.add_note(conn, row, session["user_id"], "staff", data.get("body"),
                                   "ask_proof" if data.get("ask_proof") else "note")
        staff_core.log_action(conn, session["user_id"], _actor_role(conn, session["user_id"]),
                              "ask_proof" if data.get("ask_proof") else "note", "profile_change", request_id,
                              target_ref=row["ref"], location_id=row["location_id"], commit=True)
        return jsonify({"status": "ok", "notes": birth_change_core.notes_for_staff(conn, request_id)})
    except birth_change_core.BirthChangeError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/profile/birth/cancel", methods=["POST"])
@login_required
def api_profile_birth_cancel():
    """Withdraws the member's own waiting birth date/time change."""
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        if not birth_change_core.cancel_pending(conn, session["user_id"]):
            return jsonify({"error": "No change is waiting for approval"}), 404
        return jsonify({"status": "cancelled", "state": birth_change_core.state(conn, session["user_id"])})
    finally:
        conn.close()


@app.route("/api/dashboard/identity-request", methods=["POST"])
@login_required
def api_dashboard_identity_request():
    """Type A (wrong birth location), Type B (compromised 9-digit Private ID), and birth-time
    correction tickets (2026-10-19) -- routed to the user's birth village council via
    identity_core.submit_request(), never applied directly. private_id_9digit is always the
    literal "REGENERATE" sentinel here, never a client-supplied 9-digit value -- the real code is
    only ever minted at approval time, by identity_core.regenerate_private_code(). Optional proof
    attachment (base64-encoded in the JSON body) is stored the same way Qmail's attachments are."""
    data = request.get_json(force=True) or {}
    request_type = data.get("request_type")
    if request_type not in identity_core.REQUEST_TYPES:
        return jsonify({"error": "Unknown request_type"}), 400

    if request_type == "id_change_a":
        birth_location = data.get("birth_location")
        if not birth_location or not (birth_location.get("country") or {}).get("id"):
            return jsonify({"error": "birth_location needs a country"}), 400
        fields = {"birth_location": birth_location, "private_id_9digit": PRIVATE_CODE_REGENERATE_SENTINEL}
    elif request_type == "id_change_b":
        fields = {"private_id_9digit": PRIVATE_CODE_REGENERATE_SENTINEL}
    elif request_type == "religion_change":
        new_religion = (data.get("religion_belief") or "").strip()
        if new_religion not in RELIGION_BELIEF_VALUES:
            return jsonify({"error": "Choose a spiritual path from the list"}), 400
        fields = {"religion_belief": new_religion}
    else:  # birth_time_correction
        # 26 Dec 2026: the birth-date/time rule (birth_change_core) decides -- a never-recorded
        # time saves at once, the one free change saves, anything else is a birth_change ticket.
        conn = get_db()
        try:
            _ensure_profile_change_table(conn)
            res = birth_change_core.save(conn, session["user_id"], {"tob": data.get("tob"), "reason": data.get("reason", ""),
                                                                    "confirm_free": data.get("confirm_free")},
                                         _recompute_profile, cycle_middleware.get_active_cycle_id(conn))
        except birth_change_core.BirthChangeError as e:
            conn.close()
            return jsonify({"error": str(e)}), 400
        conn.close()
        if not res["ref"]:
            return jsonify({"status": "saved", "outcome": res["outcome"]})
        return jsonify({"status": "queued", "ref": res["ref"], "request_id": res["request_id"], "outcome": res["outcome"]})

    conn = get_db()
    _ensure_profile_change_table(conn)
    request_id = identity_core.submit_request(
        conn, session["user_id"], request_type, fields, data.get("reason", ""),
        cycle_middleware.get_active_cycle_id(conn),
    )

    attachment = data.get("attachment")
    if attachment:
        try:
            raw = base64.b64decode(attachment["data"], validate=True)
            identity_core.save_attachment(
                conn, request_id, session["user_id"],
                attachment.get("filename", "proof"), attachment.get("content_type", ""), raw,
            )
        except (KeyError, ValueError, qmail_core.AttachmentTypeError) as e:
            conn.close()
            return jsonify({"error": str(e)}), 400

    conn.close()
    return jsonify({"status": "queued", "request_id": request_id})


_PROFILE_CHANGE_LABELS = office_core.PROFILE_CHANGE_LABELS


def _profile_change_value_display(field, value):
    if value in (None, ""):
        return ""
    if field in ("birth_location", "present_location"):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return value
        return _location_display(value) if isinstance(value, dict) else str(value)
    if field == "private_id_9digit":
        return "A new Private ID will be issued" if value == PRIVATE_CODE_REGENERATE_SENTINEL else "••••••••"
    return str(value)


def _profile_change_scope_ok(scope, row) -> bool:
    """Same boundary as the list and the decide route: global Admin sees all; a village council
    head only their own village's non-'edit' tickets."""
    return bool(scope) and (
        scope["scope"] == "global"
        or (row["request_type"] != "edit" and row["location_level"] == scope["level"]
            and row["location_id"] == scope["location_id"])
    )


@app.route("/api/admin/profile-changes/<int:request_id>")
@login_required
def api_admin_profile_change_detail(request_id):
    """One ticket for the Admin Queue's Profile Changes / Identity detail pane (2026-12-03): each
    requested field with its value when asked (old_values_json; else today's value for legacy
    tickets), today's saved value and the requested one, plus the member, reason, attachments and
    any stale fields. 404 (never 403) outside the caller's scope, like every council-scoped route."""
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ?", (request_id,)).fetchone()
        if not row or not _profile_change_scope_ok(scope, row):
            return jsonify({"error": "Request not found"}), 404
        user = conn.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
        fields = json.loads(row["fields_json"] or "{}")
        olds = json.loads(row["old_values_json"] or "{}") if row["old_values_json"] else None
        column = {"birth_location": "birth_location_json", "present_location": "present_location_json"}
        rows = []
        for field, requested in fields.items():
            col = column.get(field, field)
            current = user[col] if user and col in user.keys() else None
            if field == "private_id_9digit":
                current = "••••••••"
            rows.append({
                "field": field, "label": _PROFILE_CHANGE_LABELS.get(field, field),
                "was": _profile_change_value_display(field, olds.get(field)) if olds is not None else None,
                "current": _profile_change_value_display(field, current),
                "requested": _profile_change_value_display(field, requested),
            })
        present = json.loads(user["present_location_json"] or "{}") if user else {}
        stale = profile_edit_core.stale_fields(conn, row) if row["request_type"] == "edit" else (
            birth_change_core.stale_fields(conn, row) if row["request_type"] == birth_change_core.REQUEST_TYPE else [])
        birth_effects = birth_change_core.effects(conn, row) if row["request_type"] == birth_change_core.REQUEST_TYPE else None
        # Age lines (2026-12-24, M9): a date-of-birth change that moves someone across 18 or 25
        # needs two different staff members; age_check is the second-approval record, if any.
        age_change = minor_core.dob_change_lines(user["dob"], fields["dob"]) if user and fields.get("dob") else None
        age_check_row = minor_core.age_check_for(conn, row["id"]) if age_change else None
        age_check = minor_core.public_age_check(conn, age_check_row) if age_check_row else None
        return jsonify({
            "id": row["id"],
            "ref": row["ref"] or (profile_edit_core.ref_for(row["id"]) if row["request_type"] == "edit" else None),
            "request_type": row["request_type"],
            "title": "Profile change" if row["request_type"] == "edit" else _IDENTITY_TICKET_LABELS.get(row["request_type"], row["request_type"]),
            "status": row["status"], "reason": row["reason"], "created_at": row["created_at"],
            "decision_note": row["decision_note"],
            "member": {
                "name": user["name"] if user else None,
                "public_id": user["public_id_12"] if user and "public_id_12" in user.keys() else None,
                "location": _location_display(present) if present else None,
            },
            "rows": rows,
            "stale": [_PROFILE_CHANGE_LABELS.get(f, f) for f in stale],
            "age_change": age_change,
            "age_check": age_check,
            "birth_effects": birth_effects,
            "notes": birth_change_core.notes_for_staff(conn, row["id"]) if row["request_type"] == birth_change_core.REQUEST_TYPE else None,
            "own_request": row["user_id"] == session["user_id"],
            "attachments": identity_core.attachments_for(conn, row["id"]),
        })
    finally:
        conn.close()


@app.route("/api/admin/profile-changes/<int:request_id>/attachments/<int:attachment_id>")
@login_required
def api_admin_profile_attachment_serve(request_id, attachment_id):
    """Same access shape as api_qmail_attachment_serve: a 404, not a 403, for anyone who isn't
    either the ticket's own submitter or an Admin/council head whose scope covers it -- never
    confirming existence to an unauthorized caller."""
    scope = _is_admin_panel_user()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ?", (request_id,)).fetchone()
        if not row:
            return jsonify({"error": "Attachment not found"}), 404
        allowed = row["user_id"] == session["user_id"] or (
            scope and (
                scope["scope"] == "global"
                or (row["request_type"] != "edit" and row["location_level"] == scope["level"]
                    and row["location_id"] == scope["location_id"])
            )
        )
        if not allowed:
            return jsonify({"error": "Attachment not found"}), 404
        att = identity_core.get_attachment(conn, attachment_id)
        if not att or att["request_id"] != request_id:
            return jsonify({"error": "Attachment not found"}), 404
    finally:
        conn.close()
    res = send_file(
        io.BytesIO(att["data"]), mimetype=att["content_type"],
        as_attachment=True, download_name=att["filename"] or "attachment",
    )
    res.headers["X-Content-Type-Options"] = "nosniff"
    return res


@app.route("/api/admin/profile-changes")
@login_required
def api_admin_profile_changes():
    """Global Admin sees every pending ticket. A village council head (location scope) sees only
    their own village's identity-correction/birth-time tickets (request_type != 'edit') -- never
    a plain self-service 'edit' ticket, which can touch present_location/account_id and stays
    outside a birth-village council's authority, matching the boundary api_admin_profile_decide
    enforces below."""
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    _ensure_profile_change_table(conn)
    if scope["scope"] == "global":
        rows = [dict(r) for r in conn.execute(
            """SELECT r.id, r.fields_json, r.reason, r.request_type, r.location_level, r.location_id,
                      r.created_at, u.name FROM profile_change_requests r
               JOIN users u ON u.id = r.user_id WHERE r.status = 'pending' ORDER BY r.id""")]
    else:
        rows = [dict(r) for r in conn.execute(
            """SELECT r.id, r.fields_json, r.reason, r.request_type, r.location_level, r.location_id,
                      r.created_at, u.name FROM profile_change_requests r
               JOIN users u ON u.id = r.user_id
               WHERE r.status = 'pending' AND r.request_type != 'edit'
                 AND r.location_level = ? AND r.location_id = ? ORDER BY r.id""",
            (scope["level"], scope["location_id"]))]
    for r in rows:
        r["fields"] = json.loads(r.pop("fields_json"))
        r["attachments"] = identity_core.attachments_for(conn, r["id"])
    conn.close()
    return jsonify({"requests": rows})


def _recompute_profile(conn, user_id):
    """Re-runs the same zodiac/Kundali/elemental-balance computation registration does, for a user
    whose dob/tob/birth_location a council has just approved a change to. Also moves the birth
    location_elements counts and the physical BORN_HERE folder if the birth location itself moved.
    Present-location folder/account-id are untouched here -- that's what Account ID switching is for."""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    dob = dt.date.fromisoformat(user["dob"])
    tob = dt.time.fromisoformat(user["tob"])
    birth_location = json.loads(user["birth_location_json"])

    tropical = zodiac_core.get_zodiac_sign(dob)
    lat, lng, precision = _location_lat_lng(birth_location)
    kundali = zodiac_core.generate_kundali(dob, tob, lat, lng)
    kundali["ephemeris"]["location_precision"] = precision
    zodiac_row = {
        "sun_sign": tropical["sign"], "sun_element": tropical["element"],
        "moon_sign": kundali["moon"]["sign"], "moon_nakshatra": kundali["moon"]["nakshatra"],
        "ascendant_sign": kundali["ascendant"]["sign"],
    }
    kundali_summary = zodiac_core.generate_kundali_summary(zodiac_row)

    conn.execute(
        """UPDATE user_zodiac SET sun_sign=?, sun_element=?, moon_sign=?, moon_nakshatra=?, moon_nakshatra_pada=?,
           ascendant_sign=?, birth_chart=?, kundali_summary=?, planetary_positions=? WHERE user_id=?""",
        (tropical["sign"], tropical["element"], kundali["moon"]["sign"], kundali["moon"]["nakshatra"], kundali["moon"]["pada"],
         kundali["ascendant"]["sign"], json.dumps(kundali), kundali_summary, json.dumps(kundali["planets"]), user_id),
    )
    balance = elemental_core.compute_elemental_balance(tropical["element"], kundali)
    conn.execute(
        """UPDATE user_elemental_profile SET fire_balance=?, earth_balance=?, air_balance=?, water_balance=?,
           space_balance=?, dominant_element=? WHERE user_id=?""",
        (balance["fire_balance"], balance["earth_balance"], balance["air_balance"], balance["water_balance"],
         balance["space_balance"], balance["dominant_element"], user_id),
    )

    conn.commit()
    return {"zodiac": zodiac_row, "kundali_summary": kundali_summary, "elemental_balance": balance}


@app.route("/api/admin/profile-changes/<int:request_id>/decide", methods=["POST"])
@login_required
def api_admin_profile_decide(request_id):
    """Approving applies simple fields (name/email/phone/dob/tob) and location fields directly, then
    -- if dob/tob/birth_location changed -- automatically recomputes the zodiac, Kundali and elemental
    balance (age category is derived live from dob, so it updates itself). A plain self-service
    'edit' ticket is global-Admin-only, same as always; a village council head may additionally
    decide their own village's id_change_a/id_change_b/birth_time_correction tickets (2026-10-19) --
    never another village's, and never a plain 'edit' ticket, which can touch present_location/
    account_id outside a birth-village council's authority. A scope mismatch returns 404, not 403,
    matching every other council-scoped route (see _qpunch_message_in_scope callers) -- it never
    confirms to an unauthorized caller that the ticket exists."""
    scope = _is_admin_panel_user()
    if not scope:
        return jsonify({"error": "Admin only"}), 403
    body = request.get_json(silent=True) or {}
    approve = bool(body.get("approve"))
    decision_note = str(body.get("note") or "").strip()[:500] or None
    conn = get_db()
    _ensure_profile_change_table(conn)
    row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ? AND status = 'pending'", (request_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Request not found"}), 404
    if scope["scope"] != "global" and (
        row["request_type"] == "edit"
        or row["location_level"] != scope["level"]
        or row["location_id"] != scope["location_id"]
    ):
        conn.close()
        return jsonify({"error": "Request not found"}), 404
    if row["user_id"] == session["user_id"]:
        # 26 Dec 2026: nobody decides their own change -- another council head or a Mentor must.
        # (Withdrawing it is the member's own cancel route.)
        conn.close()
        return jsonify({"error": "You can't approve or reject your own change. Another council head or a Mentor must decide it."}), 403

    if approve:
        # 2026-11-08 Q-Punch hardening: re-validate present_location at the moment of approval,
        # before marking the ticket decided or writing anything -- a second, independent check
        # on top of api_dashboard_edit_request()'s submission-time one (defense in depth; a
        # ticket could in principle have been queued before this check existed). An invalid
        # ticket is left pending, not silently approved or auto-rejected, so Admin can see why.
        pending_fields = json.loads(row["fields_json"])
        if "present_location" in pending_fields:
            ok, reason = _validate_present_location_change(conn, row["user_id"], pending_fields["present_location"])
            if not ok:
                conn.close()
                return jsonify({"error": reason}), 400
        # 2026-12-03: a name/email/phone change is refused (left pending) if the member's saved
        # value moved since they asked, or a requested email/phone now belongs to someone else.
        if row["request_type"] == "edit":
            try:
                profile_edit_core.check_approvable(conn, row)
            except profile_edit_core.ProfileEditError as e:
                conn.close()
                return jsonify({"error": str(e)}), 409
        if row["request_type"] == birth_change_core.REQUEST_TYPE and birth_change_core.stale_fields(conn, row):
            conn.close()
            return jsonify({"error": "The member's birth details changed after this request was made. "
                                     "Reject it and ask them to send it again."}), 409
        if row["request_type"] == birth_change_core.REQUEST_TYPE:
            # Owner 26 Dec 2026: decided on a birth certificate or other proof. The date (and the
            # time, when the document shows one) may be set from it; no time on it -> the
            # member's chosen time stays.
            if not body.get("proof_checked"):
                conn.close()
                return jsonify({"error": "Check the member's birth certificate or other proof first, then tick that you did."}), 400
            try:
                final = birth_change_core.final_fields(row, body.get("proof_dob"), body.get("proof_tob"))
            except birth_change_core.BirthChangeError as e:
                conn.close()
                return jsonify({"error": str(e)}), 400
            u_now = conn.execute("SELECT dob, tob, birth_time_known FROM users WHERE id = ?", (row["user_id"],)).fetchone()
            if final.get("dob") == u_now["dob"]:
                final.pop("dob")
            if final.get("tob") and u_now["birth_time_known"] and str(final["tob"])[:5] == str(u_now["tob"])[:5]:
                final.pop("tob")
            if not final:
                conn.close()
                return jsonify({"error": "The proof shows the details already saved. Reject the request with a note instead."}), 400
            conn.execute("UPDATE profile_change_requests SET fields_json = ? WHERE id = ?", (json.dumps(final), request_id))
            row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ?", (request_id,)).fetchone()
            pending_fields = final
        # Age lines (2026-12-24, M9): moving someone across 18 or 25 changes what they may do
        # (voting, the Board, spending, standing as a candidate, being a guardian), so it needs two
        # different staff members. The first approval is recorded and the change waits; the second
        # comes from another staff member here or in the Under-18 requests queue. Checked last, so
        # a change that fails any check above never opens a second-approval request.
        if pending_fields.get("dob"):
            u_dob = conn.execute("SELECT dob FROM users WHERE id = ?", (row["user_id"],)).fetchone()
            gate = minor_core.gate_dob_change(conn, request_id, row["user_id"], u_dob["dob"] if u_dob else None,
                                              pending_fields["dob"], session["user_id"],
                                              _actor_role(conn, session["user_id"]))
            if not gate["proceed"]:
                chk = gate["check"]
                if gate.get("opened"):
                    staff_core.log_action(conn, session["user_id"], _actor_role(conn, session["user_id"]), "first_approve",
                                          "profile_change", request_id, target_ref=row["ref"], location_id=row["location_id"],
                                          after={"age_check": chk["ref"], "lines": chk["lines"]}, note=decision_note, commit=False)
                conn.commit()
                conn.close()
                return jsonify({"status": "awaiting_second", "age_check": chk,
                                "message": ("Waiting for a second staff member to approve this change." if gate.get("already") else
                                            "Saved as the first approval. This change moves the member across age 18 or 25, "
                                            "so a second staff member must approve it too.")}), 202
    else:
        minor_core.void_age_checks(conn, request_id)

    conn.execute("UPDATE profile_change_requests SET status = ?, decided_by = ?, decided_at = CURRENT_TIMESTAMP, decision_note = ? WHERE id = ?",
                 ("approved" if approve else "rejected", session["user_id"], decision_note, request_id))
    if approve:
        fields = json.loads(row["fields_json"])
        old_user = conn.execute("SELECT birth_location_json, dob, tob, birth_time_known FROM users WHERE id = ?", (row["user_id"],)).fetchone()
        if "dob" in fields or "tob" in fields:
            # Birth record (26 Dec 2026): every approved birth date/time change, whoever asked.
            birth_change_core.log(conn, row["user_id"], "approved_change", old_user["dob"], fields.get("dob", old_user["dob"]),
                                  old_user["tob"] if old_user["birth_time_known"] else None,
                                  fields.get("tob", old_user["tob"] if old_user["birth_time_known"] else None),
                                  old_user["birth_time_known"], request_id=request_id, decided_by=session["user_id"])
        old_birth_location = json.loads(old_user["birth_location_json"])
        old_zodiac = conn.execute("SELECT sun_element FROM user_zodiac WHERE user_id = ?", (row["user_id"],)).fetchone()

        new_present_location = fields.pop("present_location", None)
        # private_id_9digit never goes through the generic UPDATE below -- it is always the literal
        # "REGENERATE" sentinel (identity_core.submit_request is the only writer), never a
        # client-chosen value, and the real 9-digit code is minted fresh, not taken from the ticket.
        regenerate_private_code = fields.pop("private_id_9digit", None) == PRIVATE_CODE_REGENERATE_SENTINEL

        sets, args = [], []
        for k, v in fields.items():
            col = {"birth_location": "birth_location_json"}.get(k, k)
            sets.append(f"{col} = ?")
            args.append(json.dumps(v) if k == "birth_location" else v)
        if "tob" in fields:
            # An approved tob now came from the user, not the registration-time noon placeholder --
            # clears the flag set at registration (see api_auth_register's birth_time_known handling).
            sets.append("birth_time_known = ?")
            args.append(1)
        if "religion_belief" in fields:
            # Re-stamps the lock timestamp to when the council actually approved it, not when the
            # member originally registered -- see migrations/031_religion_belief.py.
            sets.append("religion_locked_at = ?")
            args.append(dt.datetime.utcnow().isoformat() + "Z")
        for contact in ("email", "phone"):
            if contact in fields:
                # A changed email/phone is a new, unconfirmed address (profile_edit_core.py).
                sets.append(f"{contact}_verified_at = NULL")
        if sets:
            args.append(row["user_id"])
            conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", args)

        if new_present_location is not None:
            # Same Account ID regeneration Path A already uses (social_core.decide_account_request)
            # -- present_location must never change without account_id changing with it.
            social_core.regenerate_account_id(conn, row["user_id"], new_present_location)

        if regenerate_private_code:
            # private_id_9digit is pure-random and independent of birth_location/present_location
            # (id_generator.generate_private_code); account_id -- and therefore the Qmail address,
            # which embeds account_id, not private_id_9digit (qmail_core.build_full_address) -- is
            # untouched by this, so no Qmail resync happens here. See identity_core.py's docstring.
            identity_core.regenerate_private_code(conn, row["user_id"])

        if any(k in fields for k in FOUNDATIONAL_FIELDS if k != "present_location"):
            result = _recompute_profile(conn, row["user_id"])
            new_element = result["zodiac"]["sun_element"]
            new_birth_location = json.loads(conn.execute("SELECT birth_location_json FROM users WHERE id = ?", (row["user_id"],)).fetchone()["birth_location_json"])
            if old_zodiac:
                _move_location_element_counts(conn, old_birth_location, old_zodiac["sun_element"], new_birth_location, new_element)
            if "birth_location" in fields:
                _move_born_here_folder(conn, row["user_id"], old_birth_location, new_birth_location, new_element)
    # Audit (2026-12-03): the saved values when the member asked vs what they asked for.
    requested = json.loads(row["fields_json"] or "{}")
    was = json.loads(row["old_values_json"]) if row["old_values_json"] else None
    staff_core.log_action(
        conn, session["user_id"], _actor_role(conn, session["user_id"]), "approve" if approve else "reject",
        "profile_change", request_id, target_ref=row["ref"], location_id=row["location_id"],
        before=was, after=requested, note=decision_note, commit=False,
    )
    conn.commit()
    if row["request_type"] == birth_change_core.REQUEST_TYPE:
        birth_change_core.closing_mail(conn, row, approve, requested, decision_note)
    conn.close()
    if approve and set(requested) & {"name", "dob", "tob", "email", "phone", "birth_location", "present_location"}:
        # A changed name, birth date, village or contact can make a new possible duplicate.
        try:
            dconn = get_db()
            duplicate_core.scan_user(dconn, row["user_id"])
            dconn.close()
        except Exception as e:
            print(f"[duplicates] could not re-check user_id={row['user_id']}: {e}")
    return jsonify({"status": "ok"})



# ---- Staff roles (2026-12-03, Back Office step 4) ----
# roles_for() is the one answer to "what is this person in the Back Office" -- see staff_core.py.
# Only a Mentor (a founder in QM_ADMIN_PRIVATE_IDS) can see the staff list and audit log, or grant
# and revoke the Manager role. Nothing here changes any existing permission check yet.

_STAFF_LEVELS = ("continent", "country", "zone", "state", "district", "tehsil", "village")


def _current_staff_user(conn):
    user = _current_user_row(conn)
    return user, staff_core.roles_for(conn, user)


@app.route("/api/staff/me")
@login_required
def api_staff_me():
    conn = get_db()
    try:
        user, roles = _current_staff_user(conn)
    finally:
        conn.close()
    for r in roles:
        r["label"] = r.get("title") if r["role"] == "council" else staff_core.ROLE_LABELS.get(r["role"], r["role"])
    return jsonify({"roles": roles, "primary": staff_core.primary_role(roles)})


def _staff_location(raw):
    """A typed Location ID -> (level, id, name), or raises StaffError. Resolved through the search
    index (search_core), the same lookup the Location Explorer and /explore use, so only real ids
    pass."""
    raw = str(raw or "").strip()
    if not raw:
        raise staff_core.StaffError("Enter the Location ID this Manager looks after")
    conn = get_db()
    try:
        search_core.ensure_index(conn)
        if not search_core.index_ready(conn):
            raise staff_core.StaffError("Places are still loading. Please try again in a minute.")
        place = explore_core.place_for(conn, raw)
    finally:
        conn.close()
    if not place or place["level"] not in _STAFF_LEVELS:
        raise staff_core.StaffError(f"No location found for \"{raw}\"")
    return place["level"], place["id"], place["name"]


def _staff_person(conn, public_id):
    target_id = social_core.resolve_public_id(conn, public_id)
    if not target_id:
        raise staff_core.StaffError("No member found with that Public ID")
    row = conn.execute("SELECT id, name, public_id_12, is_removed FROM users WHERE id = ?", (target_id,)).fetchone()
    if not row or row["is_removed"]:
        raise staff_core.StaffError("No member found with that Public ID")
    return row


@app.route("/api/admin/staff")
@login_required
def api_admin_staff():
    if not _is_admin():
        return jsonify({"error": "Mentors only"}), 403
    conn = get_db()
    try:
        founders = []
        ids = staff_core.founder_private_ids()
        if ids:
            q = ",".join("?" * len(ids))
            for u in conn.execute(f"SELECT id, name, public_id_12 FROM users WHERE private_id_9digit IN ({q})", tuple(ids)):
                founders.append({"user_id": u["id"], "name": u["name"], "public_id": u["public_id_12"],
                                 "role": "mentor", "label": staff_core.ROLE_LABELS["mentor"], "level": "earth",
                                 "location_name": "Earth", "revocable": False})
        roles = staff_core.list_roles(conn, include_revoked=request.args.get("all") == "1")
    finally:
        conn.close()
    return jsonify({"founders": founders, "roles": roles, "grantable": list(staff_core.GRANTABLE_ROLES)})


@app.route("/api/admin/staff/grant", methods=["POST"])
@login_required
def api_admin_staff_grant():
    """{public_id, location_id, note?, preview?}. With preview true nothing is written; the
    answer names the person and the place so the Mentor can check before confirming."""
    if not _is_admin():
        return jsonify({"error": "Mentors only"}), 403
    body = request.get_json(silent=True) or {}
    role = body.get("role") or "manager"
    conn = get_db()
    try:
        person = _staff_person(conn, body.get("public_id"))
        level, location_id, location_name = _staff_location(body.get("location_id"))
        if body.get("preview"):
            return jsonify({"preview": True, "name": person["name"], "public_id": person["public_id_12"],
                            "role": role, "label": staff_core.ROLE_LABELS.get(role, role),
                            "level": level, "location_id": location_id, "location_name": location_name})
        granted = staff_core.grant_role(conn, _current_user_row(conn), person["id"], role, level, location_id,
                                        location_name, body.get("note"))
    except staff_core.StaffError as e:
        return jsonify({"error": str(e)}), 400
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    finally:
        conn.close()
    return jsonify(granted), 201


@app.route("/api/admin/staff/<int:role_id>/revoke", methods=["POST"])
@login_required
def api_admin_staff_revoke(role_id):
    if not _is_admin():
        return jsonify({"error": "Mentors only"}), 403
    body = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        revoked = staff_core.revoke_role(conn, _current_user_row(conn), role_id, body.get("note"))
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    finally:
        conn.close()
    return jsonify(revoked)


@app.route("/api/admin/audit")
@login_required
def api_admin_audit():
    if not _is_admin():
        return jsonify({"error": "Mentors only"}), 403
    a = request.args
    conn = get_db()
    try:
        rows = staff_core.list_actions(conn, limit=a.get("limit", 50), before_id=a.get("before"),
                                       actor_user_id=a.get("actor"), action=a.get("action"),
                                       target_type=a.get("target_type"))
    finally:
        conn.close()
    return jsonify({"actions": rows})


# ---- Back Office (2026-12-03, plan step 5): one /office page for every staff role. ----
# The queues come from office_core's adapters; every action button on the page calls the same
# existing routes the old Admin Queue used (decide, reply, close, escalate...), so authority is
# still checked in one place per queue. Access to the page itself = any role from roles_for().

def _has_staff_role() -> bool:
    conn = get_db()
    try:
        return bool(staff_core.roles_for(conn, _current_user_row(conn)))
    finally:
        conn.close()


def _office_viewer(conn):
    user = _current_user_row(conn)
    viewer = office_core.viewer_for(conn, user)
    return user, viewer


@app.route("/office")
@login_required
def office_page():
    conn = get_db()
    try:
        user, viewer = _office_viewer(conn)
    finally:
        conn.close()
    if not viewer["roles"]:
        return redirect(url_for("dashboard"))
    return render_template("office.html", user_name=user["name"])


@app.route("/office/theme")
@login_required
def office_theme_preview():
    """Vedic black-and-white theme preview (2026-12-22, Phase 1): every colour, font, button,
    field, status signal and motif of static/css/vedic.css on one page, so the owner can approve
    the look before any member page turns black-and-white. Staff only, like /office."""
    if not _has_staff_role():
        return redirect(url_for("dashboard"))
    samples = [{"code": code, "name": (i18n_core.language_info(code) or {}).get("native", code),
                "motto": i18n_core.t(code, "home.main.the_world_is_one_family"),
                "line": i18n_core.t(code, "home.page.quantum_humanity_one_open_record")}
               for code in (i18n_core.DEFAULT_LANG,) + i18n_core.LANGS]
    return render_template("vedic_preview.html", samples=samples)


_EXPLORER_SOURCES = ("search", "location_id", "account_id", "chain", "breadcrumb")


@app.route("/api/office/explorer/open", methods=["POST"])
@login_required
def api_office_explorer_open():
    """The Back Office Location Explorer opening one board (2026-12-04, Search plan step 4).

    Body: {location_id, source?, via?}. Resolves the place through the search index, writes one
    staff_actions row (action "open_board", target_type "location") and only then answers with
    the embedded read-only page to show. The right pane never loads a board without this call,
    so every board a staff member opens from the Back Office is on the audit log, including the
    ones reached by clicking the breadcrumb or level strip inside an already-open board.
    `via` is the Account ID typed, when the board was reached through a person's chain."""
    data = request.get_json(silent=True) or {}
    raw = str(data.get("location_id") or "").strip()
    source = data.get("source") if data.get("source") in _EXPLORER_SOURCES else "search"
    via = str(data.get("via") or "").strip()[:80] or None
    if not raw:
        return jsonify({"error": "location_id is required"}), 400
    conn = get_db()
    try:
        user, viewer = _office_viewer(conn)
        if not office_core.can_explore(viewer):
            return jsonify({"error": "The Location Explorer is for Mentors, Managers and council members"}), 403
        search_core.ensure_index(conn)
        if not search_core.index_ready(conn):
            return jsonify({"error": "Places are still loading. Please try again in a minute.", "warming_up": True}), 503
        place = explore_core.place_for(conn, raw)
        if not place:
            return jsonify({"error": "No place has the Location ID " + raw}), 404
        staff_core.log_action(
            conn, user["id"], staff_core.primary_role(viewer["roles"]), "open_board", "location", place["id"],
            location_id=place["id"], after={"level": place["level"], "name": place["name"], "source": source, "via": via},
            note=f"Opened the {board_core.LEVEL_LABEL[place['level']]} board of {place['name']}",
        )
    finally:
        conn.close()
    return jsonify({
        "place": {"id": place["id"], "level": place["level"], "name": place["name"],
                  "label": board_core.LEVEL_LABEL[place["level"]]},
        "url": url_for("explore_page", location_id=place["id"], embed=1),
    })


@app.route("/api/office/me")
@login_required
def api_office_me():
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        user, viewer = _office_viewer(conn)
        if not viewer["roles"]:
            return jsonify({"error": "The Back Office is for staff"}), 403
        roles = []
        for r in viewer["roles"]:
            label = r.get("title") if r["role"] == "council" else staff_core.ROLE_LABELS.get(r["role"], r["role"])
            roles.append({"role": r["role"], "label": label, "level": r["level"],
                          "location_id": r["location_id"], "location_name": r.get("location_name")})
        nav = office_core.sidebar(conn, viewer)
    finally:
        conn.close()
    return jsonify({"name": user["name"], "public_id": user["public_id_12"], "roles": roles,
                    "sections": nav["sections"], "tools": nav["tools"]})


@app.route("/api/office/queue/<key>")
@login_required
def api_office_queue(key):
    conn = get_db()
    try:
        _ensure_profile_change_table(conn)
        _, viewer = _office_viewer(conn)
        rows = office_core.rows_for(conn, viewer, key)
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    finally:
        conn.close()
    return jsonify({"items": rows})


@app.route("/api/office/cases/<int:case_id>")
@login_required
def api_office_case(case_id):
    """Case view for the Back Office. Managers and Mentors also get the Agents they may assign
    (step 7); replying and resolving stay on the Agent routes until the Agent desk (step 8)."""
    conn = get_db()
    try:
        case_core.ensure_tables(conn)
        _, viewer = _office_viewer(conn)
        case = case_core.get_case(conn, case_id)
        if not case or not office_core.can_view_case(conn, viewer, case):
            return jsonify({"error": "Case not found"}), 404
        logs = office_core.case_logs_for_staff(conn, viewer, case)
        member = conn.execute("SELECT name FROM users WHERE id = ?", (case["member_user_id"],)).fetchone()
        agent = conn.execute("SELECT name FROM users WHERE id = ?", (case["agent_user_id"],)).fetchone() if case["agent_user_id"] else None
        can_assign = (office_core.can_manage_case(viewer, case)
                      and case["status"] in office_core.OPEN_FOR_ASSIGN + office_core.REASSIGNABLE)
        agents = office_core.agents_for_case(conn, viewer, case) if can_assign else []
        can_escalate = office_core.can_escalate_case(viewer, case)
        agent_actions = office_core.agent_actions(conn, viewer, case)
        member_history = office_core.member_history(conn, viewer, case)
        supplier = conn.execute("SELECT name FROM users WHERE id = ?", (case["supplier_user_id"],)).fetchone() if case["supplier_user_id"] else None
    finally:
        conn.close()
    case = dict(case)
    case["ref"] = office_core.ref("CS", case_id)
    case["member_name"] = member["name"] if member else None
    case["agent_name"] = agent["name"] if agent else None
    case["supplier_name"] = supplier["name"] if supplier else None
    case["is_my_case"] = case["agent_user_id"] == viewer["user_id"]
    case["viewer_is_agent"] = viewer["agent"]
    return jsonify({"case": case, "logs": logs, "can_assign": can_assign, "can_escalate": can_escalate,
                    "agent_actions": agent_actions, "member_history": member_history,
                    "agents": [{"user_id": a["user_id"], "name": a["name"], "location": a["location"],
                                "open_cases": a["open_cases"]} for a in agents]})


@app.route("/api/office/cases/<int:case_id>/assign", methods=["POST"])
@login_required
def api_office_case_assign(case_id):
    """Manager desk (2026-12-03, plan step 7): a Mentor, or a Manager whose area covers the case,
    gives it to an active Agent working there. Also moves a named-but-not-started case."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        _, viewer = _office_viewer(conn)
        result = office_core.assign_case(conn, viewer, case_id, data.get("agent_user_id"), data.get("note"))
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "assigned", "case_status": result["case"]["status"],
                    "agent": {"user_id": result["agent"]["user_id"], "name": result["agent"]["name"]},
                    "previous_agent_user_id": result["previous_agent_user_id"]})


@app.route("/api/office/cases/<int:case_id>/claim", methods=["POST"])
@login_required
def api_office_case_claim(case_id):
    """Agent desk (2026-12-04, plan step 8): an Agent takes a new case in a place they work."""
    conn = get_db()
    try:
        _, viewer = _office_viewer(conn)
        case = office_core.claim_case(conn, viewer, case_id)
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "claimed", "case_status": case["status"]})


@app.route("/api/office/suppliers")
@login_required
def api_office_suppliers():
    conn = get_db()
    try:
        _, viewer = _office_viewer(conn)
        suppliers = office_core.suppliers_for_agent(conn, viewer, request.args.get("category") or None)
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    finally:
        conn.close()
    return jsonify({"suppliers": suppliers})


@app.route("/api/office/cases/<int:case_id>/escalate", methods=["POST"])
@login_required
def api_office_case_escalate(case_id):
    """A Manager, or the village's council head, passes a case up for senior review with a
    reason. It then shows in the Escalated queue for Mentors and Managers above it."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        _, viewer = _office_viewer(conn)
        office_core.escalate_case(conn, viewer, case_id, data.get("reason"))
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "escalated"})


@app.route("/api/office/agents")
@login_required
def api_office_agents():
    conn = get_db()
    try:
        _, viewer = _office_viewer(conn)
        if not (viewer["mentor"] or viewer["managers"]):
            return jsonify({"error": "Mentors and Managers only"}), 403
        agents = office_core.agents_roster(conn, viewer)
    finally:
        conn.close()
    return jsonify({"agents": agents})


# ---- Council stamp system (2026-12-24): stamp codes, revocation, and the approval record that
# makes a Q-Card valid. All rules live in stamp_core; these routes only translate its errors. ----

def _stamp_call(fn):
    """Runs fn(conn, user); maps stamp_core's errors to 400/403/404."""
    conn = get_db()
    try:
        stamp_core.ensure_tables(conn)
        user = _current_user_row(conn)
        if not staff_core.roles_for(conn, user):
            return jsonify({"error": "The Back Office is for staff"}), 403
        return fn(conn, user)
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/office/stamps")
@login_required
def api_office_stamps():
    """My stamps, the stamps I look after (Founder, Mentor, Manager), and which roles I may issue."""
    show_revoked = request.args.get("revoked") == "1"

    def go(conn, user):
        managed = stamp_core.list_stamps(conn, user, include_revoked=show_revoked) \
            if stamp_core.issuable_roles(conn, user) else []
        return jsonify({"mine": stamp_core.stamps_for_holder(conn, user["id"], include_revoked=show_revoked),
                        "managed": managed, "can_issue": stamp_core.issuable_roles(conn, user),
                        "revoke_reasons": list(stamp_core.REVOKE_REASONS),
                        "replace_reasons": list(stamp_core.REPLACE_REASONS)})
    return _stamp_call(go)


@app.route("/api/office/stamps", methods=["POST"])
@login_required
def api_office_stamp_issue():
    """Body: {role, public_id, location_id?, note?, preview?}. preview names the code it would get."""
    data = request.get_json(silent=True) or {}

    def go(conn, user):
        out = stamp_core.issue_stamp(conn, user, str(data.get("role") or ""), data.get("public_id"),
                                     data.get("location_id") or None, data.get("note"),
                                     preview=bool(data.get("preview")))
        return jsonify(out), (200 if out.get("preview") else 201)
    return _stamp_call(go)


@app.route("/api/office/stamps/<code>")
@login_required
def api_office_stamp_lookup(code):
    """Look up a code read off a card: holder, role, place, and whether it approves cards today.
    Revokers (and the holder) also get the members it approved."""
    def go(conn, user):
        stamp = stamp_core.get_stamp(conn, code)
        if not stamp:
            raise LookupError("No stamp has that code")
        out = stamp_core._public(conn, stamp)
        out["can_revoke"] = not stamp["revoked_at"] and stamp_core.can_revoke(conn, user, stamp)
        if stamp_core.can_revoke(conn, user, stamp) or stamp["user_id"] == user["id"]:
            out["approved_members"] = stamp_core.approvals_by_stamp(conn, user, code)
        return jsonify(out)
    return _stamp_call(go)


@app.route("/api/office/stamps/<code>/revoke", methods=["POST"])
@login_required
def api_office_stamp_revoke(code):
    data = request.get_json(silent=True) or {}
    return _stamp_call(lambda conn, user: jsonify(
        stamp_core.revoke_stamp(conn, user, code, str(data.get("reason") or ""), data.get("note"))))


@app.route("/api/office/stamps/<code>/replace", methods=["POST"])
@login_required
def api_office_stamp_replace(code):
    data = request.get_json(silent=True) or {}
    return _stamp_call(lambda conn, user: (jsonify(
        stamp_core.replace_stamp(conn, user, code, str(data.get("reason") or ""), data.get("note"))), 201))


@app.route("/api/office/verify", methods=["POST"])
@login_required
def api_office_verify():
    """The stamp's holder records a stamped card. Body: {stamp_code, public_id, account_id?,
    location_band?, card_display_id?, outcome: verified|rejected, note?, preview?}."""
    data = request.get_json(silent=True) or {}

    def go(conn, user):
        out = stamp_core.verify_member(
            conn, user, data.get("stamp_code"), data.get("public_id"), account_id=data.get("account_id"),
            location_band=data.get("location_band"), card_display_id=data.get("card_display_id"),
            outcome=str(data.get("outcome") or "verified"), note=data.get("note"), preview=bool(data.get("preview")))
        return jsonify(out), (200 if out.get("preview") else 201)
    return _stamp_call(go)


@app.route("/api/office/members/<public_id>/verification")
@login_required
def api_office_member_verification(public_id):
    return _stamp_call(lambda conn, user: jsonify(stamp_core.member_record(conn, user, public_id)))


# ---- Report abusive content + Block a member (launch item P0-2, 2026-12-24; safety_core.py) ----
# Owner decisions L-2 (22 Dec 2026): reports go to a Mentor queue; a block hides the blocked
# person's board content and Q-Mail from the blocker; the reporter is visible to staff only.

def _report_can_see_post(conn, user_id):
    """A member can report any board post they could read: every board is open to every member on
    /explore, so this is the same rule minus posts that are hidden from everyone."""
    is_demo = bool((conn.execute("SELECT is_demo FROM users WHERE id = ?", (user_id,)).fetchone() or [0])[0])

    def can_see(post):
        if post["status"] == "returned_to_author":
            return False
        return not (post["is_test"] and post["status"] == "active" and not is_demo and not _is_admin())
    return can_see


@app.route("/me/data")
@login_required
def my_data_page():
    """Your data and safety (P0-2/P0-3): blocked members, and (P0-3) download or delete your data."""
    return render_template("my_data.html")


# ---- Members under 18: guardians and Qoin spend approvals (2026-12-24, minor_core.py) ----

@app.route("/me/guardians")
@login_required
def guardians_page():
    """Guardians and Qoins: a minor's guardians and spend requests, and a guardian's wards."""
    return render_template("guardians.html")


@app.route("/api/minor/status")
@login_required
@_board_error
def api_minor_status():
    """Everything the Guardians and Qoins page shows for the signed-in member."""
    conn = get_db()
    try:
        minor_core.ensure_tables(conn)
        user = _current_user_row(conn)
        out = minor_core.status_for(user)
        out["guardians"] = minor_core.links_for_minor(conn, user["id"]) if out["is_minor"] else []
        out["spend_requests"] = minor_core.spends_for_minor(conn, user["id"]) if out["is_minor"] else []
        out["wards"] = minor_core.links_for_guardian(conn, user["id"])
        out["ward_requests"] = minor_core.spends_for_guardian(conn, user["id"])
        for w in out["wards"]:
            w["balance"] = (minor_core.ward_balance(conn, user["id"], w["minor"]["user_id"])
                            if w["status"] == "active" and minor_core.is_guardian_of(conn, user["id"], w["minor"]["user_id"]) else None)
        out["open_cases"] = []
        if out["is_minor"]:
            case_core.ensure_tables(conn)
            out["open_cases"] = [dict(r) for r in conn.execute(
                """SELECT id, subject, status FROM qumanity_cases WHERE member_user_id = ? AND status = 'pending_payment'
                   ORDER BY id DESC LIMIT 20""", (user["id"],))]
        out["limits"] = {"max_guardians": minor_core.MAX_ACTIVE_GUARDIANS, "guardian_min_age": minor_core.GUARDIAN_MIN_AGE,
                         "council_per_request": minor_core.COUNCIL_MAX_PER_REQUEST,
                         "council_per_month": minor_core.COUNCIL_MAX_PER_MONTH, "expiry_days": minor_core.REQUEST_EXPIRY_DAYS}
    finally:
        conn.close()
    return jsonify(out)


@app.route("/api/minor/guardians", methods=["POST"])
@login_required
@_board_error
def api_minor_guardian_invite():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        link = minor_core.invite_guardian(conn, session["user_id"], data.get("public_id"))
    finally:
        conn.close()
    return jsonify(link), 201


@app.route("/api/minor/guardians/<int:link_id>/respond", methods=["POST"])
@login_required
@_board_error
def api_minor_guardian_respond(link_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        link = minor_core.respond_to_invite(conn, session["user_id"], link_id, data.get("action") == "accept")
    finally:
        conn.close()
    return jsonify(link)


@app.route("/api/minor/guardians/<int:link_id>/end", methods=["POST"])
@login_required
@_board_error
def api_minor_guardian_end(link_id):
    conn = get_db()
    try:
        user = _current_user_row(conn)
        link = minor_core.end_link(conn, user, link_id)
        if link["by"] not in ("minor", "guardian"):
            staff_core.log_action(conn, user["id"], link["by"], "end_guardian", "minor_guardian", link_id,
                                  target_ref=f"MG-{link_id:06d}", before=None, after={"status": "ended"})
    finally:
        conn.close()
    return jsonify(link)


@app.route("/api/minor/spend", methods=["POST"])
@login_required
@_board_error
def api_minor_spend_request():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        req = minor_core.request_spend(conn, session["user_id"], data.get("amount"), data.get("purpose"), data.get("note"))
    finally:
        conn.close()
    return jsonify(req), 201


@app.route("/api/minor/spend/<int:request_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_minor_spend_decide(request_id):
    """A guardian decides a guardian-route request. Reviewers use /api/office/minor/... instead."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        user = _current_user_row(conn)
        req = minor_core.decide_spend(conn, user, request_id, data.get("action") == "approve", data.get("note"))
        if req["role"] != "guardian":
            staff_core.log_action(conn, user["id"], req["role"], data.get("action"), "minor_spend", request_id,
                                  target_ref=req["ref"], before={"status": "pending"}, after={"status": req["status"]},
                                  note=data.get("note"))
    finally:
        conn.close()
    return jsonify(req)


@app.route("/api/minor/spend/<int:request_id>/cancel", methods=["POST"])
@login_required
@_board_error
def api_minor_spend_cancel(request_id):
    conn = get_db()
    try:
        req = minor_core.cancel_spend(conn, session["user_id"], request_id)
    finally:
        conn.close()
    return jsonify(req)


@app.route("/api/office/minor/<kind>/<int:item_id>")
@login_required
@_board_error
def api_office_minor_detail(kind, item_id):
    conn = get_db()
    try:
        user = _current_user_row(conn)
        item = minor_core.review_detail(conn, user, kind, item_id)
    finally:
        conn.close()
    return jsonify(item)


@app.route("/api/office/minor/<kind>/<int:item_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_office_minor_decide(kind, item_id):
    """The village council, or its stand-in (a covering Manager where no council sits; the Mentor
    always), confirms a guardian, decides a council-route spend request, or gives the second
    approval of a date-of-birth change across age 18 or 25. Audit-logged."""
    data = request.get_json(silent=True) or {}
    approve = data.get("action") == "approve"
    if data.get("action") not in ("approve", "decline"):
        return jsonify({"error": "Choose Approve or Decline"}), 400
    conn = get_db()
    try:
        user = _current_user_row(conn)
        if kind == "guardian":
            item = minor_core.review_link(conn, user, item_id, approve, data.get("note"))
            ref_ = f"MG-{item_id:06d}"
            before = {"status": "awaiting_council"}
        elif kind == "spend":
            item = minor_core.decide_spend(conn, user, item_id, approve, data.get("note"))
            if item["role"] == "guardian":
                return jsonify({"error": "Use the Guardians and Qoins page for this request"}), 400
            ref_ = item["ref"]
            before = {"status": "pending"}
        elif kind == "age_check":
            item = minor_core.decide_age_check(conn, user, item_id, approve, data.get("note"))
            ref_ = item["ref"]
            before = {"status": "pending"}
        else:
            return jsonify({"error": "Unknown request kind"}), 404
        staff_core.log_action(conn, user["id"], item["role"], data.get("action"), "minor_" + kind, item_id,
                              target_ref=ref_, before=before, after={"status": item["status"]}, note=data.get("note"))
    finally:
        conn.close()
    return jsonify(item)


@app.route("/api/me/export")
@login_required
def api_me_export():
    """Download my data (P0-3): everything stored against the member's own account, as JSON."""
    conn = get_db()
    try:
        bundle = data_rights_core.export_bundle(conn, session["user_id"])
    finally:
        conn.close()
    body = json.dumps(bundle, ensure_ascii=False, indent=2, default=str)
    name = f"qumanity-my-data-{dt.date.today().isoformat()}.json"
    return Response(body, mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


def _deletion_public(req):
    if not req:
        return None
    return {"ref": req["ref"], "status": req["status"], "created_at": req["created_at"], "due_at": req["due_at"],
            "reason": req["reason"]}


@app.route("/api/me/delete-request", methods=["GET", "POST"])
@login_required
def api_me_delete_request():
    """Ask for the account to be erased (P0-3). POST {pin, reason?}: the PIN is checked like
    sign-in (same 5-tries lock). A Mentor then erases it from the Back Office."""
    conn = get_db()
    try:
        if request.method == "GET":
            return jsonify({"request": _deletion_public(data_rights_core.pending_request(conn, session["user_id"]))})
        data = request.get_json(silent=True) or {}
        pin = str(data.get("pin") or "").strip()
        user = conn.execute("SELECT id, pin_hash, pin_fails, pin_locked_until FROM users WHERE id = ? AND is_removed = 0",
                            (session["user_id"],)).fetchone()
        if not PIN_RE.fullmatch(pin):
            return jsonify({"error": "Enter your 5-character PIN to confirm"}), 400
        ok, error = verify_user_pin_and_login(conn, user, pin)
        if not ok:
            body, status_code = error
            return jsonify(body), status_code
        try:
            req = data_rights_core.request_erasure(conn, session["user_id"], data.get("reason"))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"request": _deletion_public(req)}), 201


@app.route("/api/me/delete-request/cancel", methods=["POST"])
@login_required
def api_me_delete_request_cancel():
    conn = get_db()
    try:
        cancelled = data_rights_core.cancel_request(conn, session["user_id"])
    finally:
        conn.close()
    if not cancelled:
        return jsonify({"error": "You have no deletion request waiting"}), 404
    return jsonify({"status": "cancelled"})


@app.route("/api/office/deletion/<int:request_id>")
@login_required
@_board_error
def api_office_deletion(request_id):
    conn = get_db()
    try:
        _mentor_viewer(conn)
        req = data_rights_core.get_request(conn, request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404
        warnings = data_rights_core.erase_warnings(conn, req["user_id"]) if req["status"] == "pending" else []
    finally:
        conn.close()
    req.pop("present_location_json", None)
    return jsonify({"request": req, "warnings": warnings})


@app.route("/api/office/deletion/<int:request_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_office_deletion_decide(request_id):
    """Mentor erases (anonymises) the account, or rejects the request with a reason. Erasing can't
    be undone, so the body must also carry confirm = the request's DR- reference."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        user, _ = _mentor_viewer(conn)
        req = data_rights_core.get_request(conn, request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404
        if data.get("action") == "erase":
            if str(data.get("confirm") or "").strip().upper() != req["ref"]:
                return jsonify({"error": "Type the request's reference to confirm the erasure"}), 400
            result = data_rights_core.erase(conn, request_id, user["id"], data.get("note"))
        elif data.get("action") == "reject":
            result = data_rights_core.reject(conn, request_id, user["id"], data.get("note"))
        else:
            return jsonify({"error": "Choose Erase or Reject"}), 400
        staff_core.log_action(conn, user["id"], "mentor", data.get("action"), "deletion_request", request_id,
                              target_ref=result["ref"], before={"status": "pending"}, after={"status": result["status"]},
                              note=result["decision_note"])
    finally:
        conn.close()
    return jsonify({"status": result["status"]})


@app.route("/api/office/duplicate/<int:flag_id>")
@login_required
@_board_error
def api_office_duplicate(flag_id):
    """A possible duplicate pair (2026-12-24): village council heads of either person, or a Mentor.
    Shows which signals matched, never the phone number, email or device value."""
    conn = get_db()
    try:
        _, viewer = _office_viewer(conn)
        flag = duplicate_core.get_flag(conn, flag_id, viewer)
    finally:
        conn.close()
    return jsonify({"flag": flag})


@app.route("/api/office/duplicate/<int:flag_id>/decide", methods=["POST"])
@login_required
@_board_error
def api_office_duplicate_decide(flag_id):
    """decision = different | same (council head or Mentor, on an open pair); keep (Mentor, after a
    council said same: keep_user_id stays, the other account is retired); clear (Mentor, a
    same-person pair that turned out to be two people). Every decision is audit-logged."""
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    conn = get_db()
    try:
        user, viewer = _office_viewer(conn)
        if decision in ("different", "same"):
            result = duplicate_core.council_decide(conn, flag_id, viewer, decision, data.get("note"))
        elif decision == "keep":
            result = duplicate_core.mentor_resolve(conn, flag_id, viewer, data.get("keep_user_id"), data.get("note"))
        elif decision == "clear":
            result = duplicate_core.mentor_send_back(conn, flag_id, viewer, data.get("note"))
        else:
            return jsonify({"error": "Choose Different people or Same person"}), 400
        staff_core.log_action(conn, user["id"], "mentor" if viewer["mentor"] else "council", decision,
                              "duplicate_flag", flag_id, target_ref=result["ref"],
                              after={k: v for k, v in result.items() if k in ("status", "kept_user_id", "retired_user_id")},
                              note=result.get("note"))
    finally:
        conn.close()
    return jsonify({"status": result["status"]})


@app.route("/api/safety/report", methods=["POST"])
@login_required
@_board_error
def api_safety_report():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        me = conn.execute("SELECT present_location_json FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        my_loc = json.loads((me["present_location_json"] if me else None) or "{}")
        result = safety_core.report(conn, session["user_id"], data.get("kind"), data.get("target_id"),
                                    data.get("category"), data.get("details"),
                                    can_see_post=_report_can_see_post(conn, session["user_id"]),
                                    can_see_status=lambda sid: status_core.can_see(conn, session["user_id"], my_loc, sid))
    finally:
        conn.close()
    return jsonify({"status": "received", "ref": result["ref"], "already": result["already"]}), 200 if result["already"] else 201


@app.route("/api/safety/blocks")
@login_required
def api_safety_blocks():
    conn = get_db()
    try:
        blocks = safety_core.my_blocks(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify({"blocks": blocks})


@app.route("/api/safety/block", methods=["POST"])
@login_required
@_board_error
def api_safety_block():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        safety_core.block(conn, session["user_id"], data.get("user_id"))
    finally:
        conn.close()
    return jsonify({"status": "blocked"})


@app.route("/api/safety/unblock", methods=["POST"])
@login_required
@_board_error
def api_safety_unblock():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        safety_core.unblock(conn, session["user_id"], data.get("user_id"))
    finally:
        conn.close()
    return jsonify({"status": "unblocked"})


def _mentor_viewer(conn):
    user, viewer = _office_viewer(conn)
    if not viewer["mentor"]:
        raise PermissionError("Mentors only")
    return user, viewer


@app.route("/api/office/abuse/<int:report_id>")
@login_required
@_board_error
def api_office_abuse_report(report_id):
    conn = get_db()
    try:
        _mentor_viewer(conn)
        report = safety_core.get_report(conn, report_id)
    finally:
        conn.close()
    if not report:
        return jsonify({"error": "Report not found"}), 404
    if report.get("target_kind") == "status":
        conn = get_db()
        try:
            st = conn.execute("SELECT id, state, hidden_reason, current_level, media_count FROM status_posts WHERE id = ?",
                              (report["target_id"],)).fetchone()
        finally:
            conn.close()
        report["status_post"] = dict(st) if st else None   # None: already deleted or expired
    return jsonify({"report": report})


# ---- Status in the Back Office (29 Dec 2026): Mentor removes / restores, Founder settings ----

@app.route("/api/office/status/<int:status_id>/remove", methods=["POST"])
@login_required
@_board_error
def api_office_status_remove(status_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        user, _viewer = _mentor_viewer(conn)
        status_core.staff_hide(conn, status_id, user["id"], data.get("reason") or "", actor_role="mentor")
    except status_core.StatusError as e:
        return jsonify({"error": str(e), "error_code": e.error_code}), 400
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/office/status/<int:status_id>/restore", methods=["POST"])
@login_required
@_board_error
def api_office_status_restore(status_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        user, _viewer = _mentor_viewer(conn)
        status_core.staff_restore(conn, status_id, user["id"], data.get("note") or "", actor_role="mentor")
    except status_core.StatusError as e:
        return jsonify({"error": str(e), "error_code": e.error_code}), 400
    finally:
        conn.close()
    return jsonify({"ok": True})


def _founder_user(conn):
    user = _current_user_row(conn)
    if not staff_core.is_founder(user):
        raise PermissionError("Founder only")
    return user


@app.route("/api/office/status/settings", methods=["GET", "POST"])
@login_required
@_board_error
def api_office_status_settings():
    """Status numbers the Founder may change (owner decision 15): every change is logged in
    qm_settings_log and in the staff audit log. POST {key, value} or {key, reset: true}."""
    import settings_core
    conn = get_db()
    try:
        user = _founder_user(conn)
        status_core.ensure_tables(conn)
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            key = data.get("key")
            if key not in status_core.ALL_DEFAULTS:
                raise ValueError("Unknown setting")
            before = status_core.config(conn)[key]
            if data.get("reset"):
                settings_core.reset(conn, key, user["id"])
            else:
                settings_core.set_value(conn, key, data.get("value"), status_core.ALL_DEFAULTS[key], user["id"],
                                        note=(data.get("note") or "")[:300] or None)
            staff_core.log_action(conn, user["id"], "founder", "status_setting", "setting", None, target_ref=key,
                                  before={"value": before}, after={"value": status_core.config(conn)[key]})
        cfg = status_core.config(conn)
        items = [{"key": k, "value": cfg[k], "default": d, "changed": cfg[k] != d} for k, d in status_core.ALL_DEFAULTS.items()]
        log = settings_core.history(conn, "status.", 50)
    finally:
        conn.close()
    return jsonify({"items": items, "log": log})


@app.route("/api/office/abuse/<int:report_id>/resolve", methods=["POST"])
@login_required
@_board_error
def api_office_abuse_resolve(report_id):
    """Mentor closes a report: "actioned" (with what was done) or "dismissed". Taking content
    down still uses the board's own staff tools; this records the decision and audits it."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        user, viewer = _mentor_viewer(conn)
        before = safety_core.get_report(conn, report_id)
        report = safety_core.resolve(conn, report_id, user["id"], data.get("resolution"), data.get("note"))
        staff_core.log_action(conn, user["id"], "mentor", data.get("resolution"), "abuse_report", report_id,
                              target_ref=report["ref"], before={"status": before["status"] if before else None},
                              after={"status": report["status"]}, note=report["resolution_note"])
    finally:
        conn.close()
    return jsonify({"status": report["status"], "report": report})


def _move_location_element_counts(conn, old_location, old_element, new_location, new_element):
    """Shifts one user's element tally from every level of their old birth-location chain to their new one."""
    col = {"Fire": "fire_count", "Earth": "earth_count", "Air": "air_count", "Water": "water_count"}.get(old_element)
    new_col = {"Fire": "fire_count", "Earth": "earth_count", "Air": "air_count", "Water": "water_count"}.get(new_element)
    if not col or not new_col:
        return
    old_levels = elemental_core.location_levels_for(old_location)
    new_levels = elemental_core.location_levels_for(new_location)
    for location_id, location_type in old_levels:
        conn.execute(f"UPDATE location_elements SET {col} = {col} - 1, total_users = total_users - 1 WHERE location_id = ? AND location_type = ?",
                     (location_id, location_type))
    for location_id, location_type in new_levels:
        if not conn.execute("SELECT 1 FROM location_elements WHERE location_id = ? AND location_type = ?", (location_id, location_type)).fetchone():
            conn.execute("INSERT INTO location_elements (location_id, location_type, fire_count, earth_count, air_count, water_count, space_count, total_users) VALUES (?, ?, 0, 0, 0, 0, 0, 0)",
                         (location_id, location_type))
        conn.execute(f"UPDATE location_elements SET {new_col} = {new_col} + 1, total_users = total_users + 1 WHERE location_id = ? AND location_type = ?",
                     (location_id, location_type))


def _move_born_here_folder(conn, user_id, old_location, new_location, element):
    """Moves a user's BORN_HERE folder to wherever their (now-corrected) birth location really resolves
    to on disk, copying its contents across. Skipped quietly if either folder can't be resolved."""
    user = conn.execute("SELECT private_id FROM users WHERE id = ?", (user_id,)).fetchone()
    old_dir = folder_connector.resolve_location_dir(old_location)
    new_dir = folder_connector.resolve_location_dir(new_location)
    if old_dir is None or new_dir is None:
        return
    old_user_dir = old_dir / "BORN_HERE" / element / user["private_id"]
    if not old_user_dir.exists():
        return
    new_user_dir = folder_connector.create_user_folder(new_dir, "BORN_HERE", element, user["private_id"])
    import shutil
    for item in old_user_dir.iterdir():
        dest = new_user_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)
    if old_user_dir != new_user_dir:
        shutil.rmtree(old_user_dir)


# ---- Poems Marquee: REMOVED 2026-11-08 (owner legal decision) ----
# Gita Press denied permission for the Hindi Vinaya Patrika translation; rather than remove only
# that one collection, the owner chose to discontinue the entire Poems Marquee feature and every
# public religion-based identity symbol that went with it. Removed from here: the
# QM_MARQUEE_ENABLED flag and its context-processor, DEFAULT_MARQUEE_RELIGION/POEMS_DIR,
# _marquee_religion_for_session(), and the four routes that served or controlled it
# (GET /api/poems/meta, GET /api/poems/<lang>/<index>, POST /api/marquee/hide,
# POST /api/marquee/show). templates/_poems_marquee.html, static/js/poems.js,
# static/css/poems.css, and the Poems/ directory's own content were deleted in the same pass.
#
# NOT removed, deliberately: `users.religion_belief` (the column, and the Private Account
# selector that reads/writes it) and `religious_text_core.py` plus its four DB tables --
# per the owner's explicit instruction, religion selection stays private-account-only, and a
# database schema/module not actively served is left dormant rather than destructively dropped.
# See docs/HANDOVER.md and docs/MASTER_STATUS.md for the full current-state record, and
# docs/marquee_religious_text_sources.md / docs/marquee_rights_roadmap.md for the preserved
# rights-research audit trail (including the Gita Press denial itself).


@app.route("/api/global-data")
def api_global_data():
    """Global Timeline sidebar stats + India's zone list."""
    return jsonify(_load_json(DATA_FILE))


def _with_local_names(data):
    """Adds name_local (the place's name in the request's language) to every place in `data` for a
    non-English visitor, resolved in one batch -- see location_i18n_core.localize (localization
    plan Steps 4-5). English requests get the payload unchanged, so the phone app and old clients
    see no difference."""
    lang = g.get("lang")
    if not lang or lang == i18n_core.DEFAULT_LANG:
        return data
    conn = get_db()
    try:
        return location_i18n_core.localize(conn, data, lang)
    finally:
        conn.close()


@app.route("/api/world-data")
def api_world_data():
    """All 7 continents and their 229 countries, parsed from the real
    'O राम - World Data.xlsx' sheet — used for the continent/country
    markers on the globe and the country-picker panel."""
    return jsonify(_with_local_names(_load_json(WORLD_DATA_FILE)))


@app.route("/api/india-states")
def api_india_states():
    """India's 5 zones and 37 states (real names, parsed from SITAXML),
    used by the registration wizard once a user picks India as their
    birth or present country."""
    return jsonify(_load_json(INDIA_STATES_FILE))


@app.route("/api/india-districts")
def api_india_districts():
    """Real District/Tehsil names per state, parsed from SITAXML.xml —
    see scripts/extract_india_districts_tehsils.py for the important
    caveat: these are the source's real administrative districts/tehsils,
    not verified Lok Sabha/Vidhan Sabha constituency data (the source has
    no constituency-specific fields at all)."""
    return jsonify(_load_json(INDIA_DISTRICTS_FILE))


SUBCONTINENT_STATES_FILE = BASE_DIR / "static" / "data" / "subcontinent_states.json"
SUBCONTINENT_DISTRICTS_FILE = BASE_DIR / "static" / "data" / "subcontinent_districts.json"
# SUBCONTINENT_COUNTRY_IDS and account_access_type() moved to account_core.py (2026-11-08
# Q-Punch security hardening) -- re-exported here under their original names so every existing
# call site in this file (and `appmod.account_access_type` / `appmod.SUBCONTINENT_COUNTRY_IDS`
# in tests) keeps working unchanged. election_core.py imports account_core directly (not this
# module, to avoid a circular import -- app.py already imports election_core) so its own Q-Punch
# eligibility gate uses this exact same classification; see account_core.py's docstring and
# election_core._present_village_id().
SUBCONTINENT_COUNTRY_IDS = account_core.SUBCONTINENT_COUNTRY_IDS
account_access_type = account_core.account_access_type


# 2026-11-08 (C1 fix): the full validation chain below (_public_state_ids / _is_valid_global_country
# / _location_subfields_well_formed / _validate_zone_district_tehsil_ancestry /
# _validate_present_location_change) now LIVES in account_core.py, not here -- so social_core.py's
# account-ID-request flow ("Path A") can call the identical validation this file's own
# profile-change-request flow ("Path B") always has, without a circular import (social_core.py
# cannot import app.py, which already imports social_core.py). These names stay as plain aliases
# so every existing call site in this file (api_auth_register, api_dashboard_edit_request,
# api_admin_profile_decide) keeps working unchanged. See account_core.py's own docstring for why
# this function exists and which paths call it.
_public_state_ids = account_core.public_state_ids
_is_valid_global_country = account_core.is_valid_global_country
_location_subfields_well_formed = account_core.location_subfields_well_formed
_validate_zone_district_tehsil_ancestry = account_core.validate_zone_district_tehsil_ancestry
_validate_present_location_change = account_core.validate_present_location_change


@app.route("/api/subcontinent")
def api_subcontinent():
    """The 9 Sub-continent countries with their zones and states -- India's
    from the SITAXML-derived india_states.json, the other 8 from the
    compiled location master (scripts/build_subcontinent_data.py)."""
    return jsonify(_with_local_names(_load_json(SUBCONTINENT_STATES_FILE)))


@app.route("/api/world-states")
def api_world_states():
    """Zones and States of every country outside the 10 (static/data/world_states.json, built by
    scripts/build_world_states.py; plan "Zones and states for every country"). English names only
    for now: native names come with the place-name word lists, so no name is spelled letter by
    letter."""
    try:
        return jsonify(_load_json(account_core.WORLD_STATES_FILE))
    except OSError:
        return jsonify({"countries": []})


@app.route("/api/subcontinent/districts")
def api_subcontinent_districts():
    """District/tehsil names per state id for all 9 countries. A district
    with `direct_villages` has villages hanging straight off it (no tehsil
    tier) -- fetch them with /api/india-villages/<district_id>."""
    return jsonify(_with_local_names(_load_json(SUBCONTINENT_DISTRICTS_FILE)))


@app.route("/api/subcontinent/stats")
def api_subcontinent_stats():
    """Registered-user demographics for everyone whose birth (default) or
    present location is in one of the 9 Sub-continent countries. Small-count
    suppression applied -- see _suppress_registered_user_stats."""
    column = "present_location_json" if request.args.get("basis") == "present" else "birth_location_json"
    marks = ",".join("?" for _ in SUBCONTINENT_COUNTRY_IDS)
    conn = get_db()
    rows = conn.execute(
        f"""SELECT u.gender, u.dob, z.sun_sign, z.sun_element
           FROM users u JOIN user_zodiac z ON z.user_id = u.id
           WHERE json_extract(u.{column}, '$.country.id') IN ({marks})
             AND u.is_demo = 0 AND u.is_removed = 0""",
        SUBCONTINENT_COUNTRY_IDS,
    ).fetchall()
    conn.close()
    stats = elemental_core.registered_user_stats_from_rows(rows)
    return jsonify(_suppress_registered_user_stats(stats))


@app.route("/api/scoreboard/india")
def api_scoreboard_india():
    """Homepage live scoreboard: India's total members, Zones and (top 10) States ranked by
    member count. Shared by the website homepage and the phone app."""
    conn = get_db()
    data = elemental_core.india_scoreboard(conn, _load_json(INDIA_STATES_FILE))
    conn.close()
    return jsonify(data)


@app.route("/api/india/state-districts/<path:state_id>")
def api_india_state_districts(state_id):
    """Real 2011-census district shapes for one state, for the registration
    wizard's decorative 'selected state' overlay map only -- see
    INDIA_DISTRICT_SHAPES_FILE's comment above for why this is never used to
    resolve an actual district selection (different taxonomy than SITAXML)."""
    states_data = _load_json(INDIA_STATES_FILE)
    state_name = None
    for zone in states_data["zones"]:
        for s in zone["states"]:
            if s["id"] == state_id:
                state_name = s["name"]
                break
    if not state_name:
        return jsonify({"error": "Unknown state id"}), 404

    shapes = _load_json(INDIA_DISTRICT_SHAPES_FILE)
    matched = [
        f for f in shapes["features"]
        if f["properties"].get("st_nm", "").strip().lower() == state_name.strip().lower()
    ]
    return jsonify({"type": "FeatureCollection", "features": matched})


@app.route("/api/india-villages/<path:tehsil_id>")
def api_india_villages(tehsil_id):
    """Real villages for one tehsil (621,057 for India, plus ~85k for the
    other 8 Sub-continent countries -- queried per-parent from the
    india_villages table rather than shipped as one static file; the id may
    also be a district id for villages that hang directly off a district).
    See scripts/import_india_villages.py; 482 village ids
    repeat in the source XML itself (a real data-quality issue, ~0.08% of
    rows) — INSERT OR REPLACE means the table has one row per id, so a
    couple of tehsils may show one fewer village than the source's raw count."""
    conn = get_db()
    rows = conn.execute(
        "SELECT id, name FROM india_villages WHERE tehsil_id = ? ORDER BY name", (tehsil_id,)
    ).fetchall()
    conn.close()
    return jsonify(_with_local_names({"tehsil_id": tehsil_id, "villages": [dict(r) for r in rows]}))


# ---- Crowdsourced Location System MVP (2026-11): registration fallback for a missing Tehsil or
# Village -- see provisional_location_core.py's own module docstring for the full architecture.
# OSM/Overpass/Leaflet Q-Map rendering is explicitly deferred and not implemented anywhere here. --

@app.route("/api/locations/search")
def api_locations_search():
    """Same-State search for an existing Tehsil/Village (verified AND provisional), used by the
    registration fallback before a new provisional location is created. Public -- no account
    needed to search, matching every other location-browsing endpoint in this file."""
    level = request.args.get("level", "")
    state_id = request.args.get("state_id", "")
    q = request.args.get("q", "")
    if level not in provisional_location_core.VALID_LOCATION_TYPES:
        return jsonify({"error": "level must be 'village' or 'tehsil'"}), 400
    if not state_id:
        return jsonify({"error": "state_id is required"}), 400
    conn = get_db()
    provisional_location_core.ensure_tables(conn)
    try:
        results = provisional_location_core.search_locations(conn, level, state_id, q=q)
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify({"results": _with_local_names(results)})


@app.route("/api/locations/provisional", methods=["POST"])
@login_required
def api_locations_provisional_create():
    """Creates a provisional Tehsil or Village. location_type is validated against exactly
    {'village','tehsil'} inside provisional_location_core -- a District/State/Zone/Country/
    Continent/Earth attempt is rejected here AND at the SQL CHECK-constraint level, never relying
    on the frontend alone to hide the button (Section 2.3/1.2's explicit requirement)."""
    data = request.get_json(silent=True) or {}
    if not provisional_location_core.allow_provisional_locations():
        return jsonify({"error": "Provisional location creation is currently disabled"}), 403
    location_type = data.get("location_type")
    name = data.get("name")
    state_id = data.get("state_id")
    district_id = data.get("district_id")
    if location_type not in provisional_location_core.VALID_LOCATION_TYPES:
        return jsonify({"error": "location_type must be 'village' or 'tehsil'"}), 400
    if not state_id or not district_id:
        return jsonify({"error": "state_id and district_id are required"}), 400

    conn = get_db()
    provisional_location_core.ensure_tables(conn)
    try:
        if location_type == "tehsil":
            prov = provisional_location_core.create_provisional_tehsil(conn, session["user_id"], name, state_id, district_id)
        else:
            verified_tehsil_id = data.get("verified_tehsil_id")
            provisional_tehsil_id = data.get("provisional_tehsil_id")
            prov_tehsil_int = None
            if provisional_tehsil_id:
                prov_tehsil_int = provisional_location_core.from_present_location_id(provisional_tehsil_id)
                if prov_tehsil_int is None:
                    conn.close()
                    return jsonify({"error": "provisional_tehsil_id must be a 'PROV-<n>' id"}), 400
            prov = provisional_location_core.create_provisional_village(
                conn, session["user_id"], name, state_id, district_id,
                verified_tehsil_id=verified_tehsil_id, provisional_tehsil_id=prov_tehsil_int,
            )
    except (ValueError, PermissionError) as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify({
        "id": provisional_location_core.to_present_location_id(prov["id"]),
        "name": prov["name"],
        "location_type": prov["location_type"],
        "status": prov["status"],
        "provisional": True,  # explicit, honest confirmation per Section 2.3 -- never implies a verified location was created
    }), 201


@app.route("/api/location/observation", methods=["POST"])
@login_required
def api_location_observation():
    """Accepts one GPS observation, fully optional, three independent consent flags, never
    blocking anything -- this is a standalone POST called asynchronously by the client, never part
    of the registration request/response cycle itself (Section 4.3's explicit requirement)."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    provisional_location_core.ensure_tables(conn)
    provisional_location_id = None
    if data.get("provisional_location_id"):
        provisional_location_id = provisional_location_core.from_present_location_id(data["provisional_location_id"])
        if provisional_location_id is None:
            conn.close()
            return jsonify({"error": "provisional_location_id must be a 'PROV-<n>' id"}), 400
    try:
        if data.get("status") in ("permission_denied", "unavailable", "timeout"):
            result = provisional_location_core.record_observation_unavailable(
                conn, session["user_id"], data.get("status"),
                qumanity_verified_location_id=data.get("qumanity_verified_location_id"),
                provisional_location_id=provisional_location_id,
            )
        else:
            result = provisional_location_core.submit_observation(
                conn, session["user_id"],
                data.get("latitude"), data.get("longitude"), data.get("accuracy_meters"),
                consent_internal_storage=bool(data.get("consent_internal_storage")),
                consent_centroid_aggregation=bool(data.get("consent_centroid_aggregation")),
                consent_external_overpass_lookup=bool(data.get("consent_external_overpass_lookup")),
                qumanity_verified_location_id=data.get("qumanity_verified_location_id"),
                provisional_location_id=provisional_location_id,
            )
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    # Phase 4 (OSM Coordinate Linking, 2026-11): queue the Overpass proximity lookup, but ONLY
    # when the observation was actually accepted with real coordinates -- enqueue_job_if_eligible()
    # itself re-checks both consent flags and the current consent_version, so an observation
    # accepted under the OLD "preference only" wording is never queued. Never raises: a queueing
    # failure must not turn an otherwise-successful GPS submission into an error response.
    if result.get("stored_coordinates") and result.get("observation_id"):
        try:
            osm_proximity_core.ensure_tables(conn)
            osm_proximity_core.enqueue_job_if_eligible(conn, session["user_id"], result["observation_id"])
        except Exception as e:
            print(f"[osm_proximity] enqueue failed for observation_id={result.get('observation_id')}: {e}")
    conn.close()
    # Never echoes the coordinates back -- Section 4.5's explicit "do not expose submitted
    # coordinates in the API response" requirement.
    return jsonify({"status": result["status"], "stored_coordinates": result["stored_coordinates"]}), 201


@app.route("/api/location/observation/withdraw-overpass", methods=["POST"])
@login_required
def api_location_observation_withdraw_overpass():
    """Lets a user withdraw their external-OSM-lookup consent at any time: cancels any pending
    lookup job and marks their existing OSM associations unavailable to Q-Map (see
    osm_proximity_core.withdraw_overpass_consent()'s own docstring for why rows are marked, not
    deleted)."""
    conn = get_db()
    osm_proximity_core.ensure_tables(conn)
    try:
        result = osm_proximity_core.withdraw_overpass_consent(conn, session["user_id"])
    finally:
        conn.close()
    return jsonify(result)


@app.route("/future")
def future_page():
    """Public Future page (rebuilt 2026-12-02 as a twelve-slide presentation in four acts: the
    problem, the vision, the solution, join). Slides are moved with arrow keys, one wheel or
    trackpad gesture, a swipe or the Continue button, over a d3-geo globe that flies to each
    slide's place (static/js/future.js). Public, no login required: anonymous visitors see the
    whole story, and a signed-in member gets "Enter your dashboard" on the last slide instead of
    "Register to begin". This route only renders a template; it reads the session only to pick
    that last-slide button, makes no database query or write, and cannot be reached by POST."""
    return render_template("future.html", is_authenticated=bool(session.get("user_id")))


def qmap_enabled():
    """Owner 27 Dec 2026: Q-Map is hidden for now. Off unless QM_QMAP_ENABLED is set to 1/true/yes/on,
    so it comes back with one Railway variable and no code change. While off, /qmap and
    /api/qmap/* answer "page not found", the homepage link and the registration "Help build Q-Map"
    box are not drawn, and nothing about Q-Map is shown. Code, data and consents are all kept."""
    return os.environ.get("QM_QMAP_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")


@app.context_processor
def inject_qmap_enabled():
    return {"qmap_enabled": qmap_enabled()}


@app.route("/qmap")
def qmap_page():
    """Public Q-Map page (2026-11-02): renders the North West Delhi OSM pilot dataset
    (static/data/pilot/north_west_delhi_osm.geojson, loaded client-side from this same static
    URL -- never re-fetched or re-generated here) for every visitor, logged in or not. For a
    signed-in member, ALSO passes their own most recent consented GPS observation (if any) as the
    map's initial center -- a direct, read-only query against user_location_observations, the
    same table api_qmap_user_nearby() already reads from indirectly via osm_proximity_core.
    Deliberately NOT a new data API route: this is the page's own initial render context, exactly
    the narrow exception Qumanity's existing pattern already allows for a page's own per-session
    personalization -- the client-side Q-Map JS still calls the EXISTING, already
    strictly self-only-authorized GET /api/qmap/user-nearby/<user_id> for the actual proximity
    features, using the user_id embedded here (same `var QM_USER_ID = {{ session.user_id | tojson
    }}` convention dashboard.html already uses, never a client-editable value) -- that route's own
    `session.get("user_id") != user_id` check remains the real security boundary regardless of
    what any client-side value claims.

    Only the most recent 'accepted' observation is used (the only status submit_observation() ever
    gives a real coordinate -- see provisional_location_core.py's own comments): a 'pending'/
    'denied'/'unavailable'/'withdrawn' row is never shown, and a user with no 'accepted' row at all
    gets no center override (the frontend falls back to the pilot's own bounds). The coordinate is
    only ever placed in THIS session's own page render, with Cache-Control: private, no-store, and
    is never returned by any route another user's browser could call."""
    if not qmap_enabled():
        abort(404)
    user_id = session.get("user_id")
    gps_center = None
    if user_id:
        conn = get_db()
        row = conn.execute(
            "SELECT latitude, longitude FROM user_location_observations "
            "WHERE user_id = ? AND status = 'accepted' ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        conn.close()
        if row and row["latitude"] is not None and row["longitude"] is not None:
            gps_center = {"lat": row["latitude"], "lon": row["longitude"]}
    resp = Response(render_template(
        "qmap.html",
        user_id=user_id,
        gps_center=gps_center,
        geojson_url=url_for("static", filename="data/pilot/north_west_delhi_osm.geojson"),
    ))
    if user_id:
        # This specific response embeds this member's own GPS coordinate -- must never be served
        # from a shared/CDN cache to any other visitor.
        resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.route("/api/qmap/user-nearby/<int:user_id>")
@login_required
def api_qmap_user_nearby(user_id):
    """Returns a user's own OSM-linked nearby features for Q-Map. Authorization: the user
    themselves only, for now -- this data is coordinate-adjacent (distance + category to real
    OSM features near where someone lives), so it defaults to the narrowest possible rule rather
    than an open 'any logged-in member' read. A future admin/map-moderator role could be added
    here explicitly if ever needed; it is deliberately NOT included yet. Returns 403 (not a 404
    that would need to distinguish 'exists but not yours' from 'does not exist') for anyone else,
    including an admin -- never confirms or denies another user's id by varying the response."""
    if not qmap_enabled():
        abort(404)
    if session.get("user_id") != user_id:
        return jsonify({"error": "You can only view your own Q-Map proximity data"}), 403
    conn = get_db()
    osm_proximity_core.ensure_tables(conn)
    try:
        features = osm_proximity_core.get_user_nearby(conn, user_id)
    finally:
        conn.close()
    return jsonify({"user_id": user_id, "features": features,
                     "attribution": "© OpenStreetMap contributors",
                     "license": "Open Database License (ODbL) -- https://www.openstreetmap.org/copyright"})


@app.route("/api/country/stats/<path:country_id>")
def api_country_stats(country_id):
    """Registered-user demographics for one country (Total Humans, gender,
    age bands, zodiac element/sign breakdown) — live from users + user_zodiac,
    filtered by birth_location's country id. NOT population/capital/area/
    currency: this app has never ingested that data, and the real ask is
    about registered users, per the user's own correction of the brief."""
    conn = get_db()
    rows = conn.execute(
        """SELECT u.gender, u.dob, z.sun_sign, z.sun_element
           FROM users u JOIN user_zodiac z ON z.user_id = u.id
           WHERE json_extract(u.birth_location_json, '$.country.id') = ?
             AND u.is_demo = 0 AND u.is_removed = 0""",
        (country_id,),
    ).fetchall()
    conn.close()
    # Same people-count rule as every other public figure (owner, 2026-12-26): 1-4 -> "<5", 5+ to
    # the nearest 5. Same fields and shape as before; no web page or app version calls this route
    # (checked qumanity-app history to 1b315e7), so nothing reads the old exact numbers.
    return jsonify(_suppress_registered_user_stats(elemental_core.registered_user_stats_from_rows(rows)))


@app.route("/api/continent/stats/<path:continent_id>")
def api_continent_stats(continent_id):
    """Same registered-user demographics as /api/country/stats, scoped to
    one continent instead of one country."""
    conn = get_db()
    rows = conn.execute(
        """SELECT u.gender, u.dob, z.sun_sign, z.sun_element
           FROM users u JOIN user_zodiac z ON z.user_id = u.id
           WHERE json_extract(u.birth_location_json, '$.continent.id') = ?
             AND u.is_demo = 0 AND u.is_removed = 0""",
        (continent_id,),
    ).fetchall()
    conn.close()
    # Same people-count rule as every other public figure (owner, 2026-12-26): 1-4 -> "<5", 5+ to
    # the nearest 5. Same fields and shape as before; no web page or app version calls this route
    # (checked qumanity-app history to 1b315e7), so nothing reads the old exact numbers.
    return jsonify(_suppress_registered_user_stats(elemental_core.registered_user_stats_from_rows(rows)))


_LOCATION_STATS_LEVELS = ("continent", "country", "zone", "state", "district", "tehsil", "village")


def _suppress_small_count(value):
    """Small-count suppression: a person-count of 1-4 is returned as the string "<5"
    instead of a number, so no breakdown (gender/age/element/sign/total) can ever
    isolate a group of fewer than 5 people, and 5 or more is rounded to the nearest 5
    (owner, 2026-12-26) so a hidden "<5" can't be worked out by subtracting the others
    from the total -- see count_privacy.public_count. A true 0 is left as 0 (nobody to
    re-identify, and the dashboard's empty-state check relies on it staying a real
    0). Not applied to karma_total/qoins_wallet_balance below -- those are point/
    currency sums, not person counts, so they don't carry the same re-identification
    risk that this rule exists to prevent."""
    return count_privacy.public_count(value)


def _suppress_registered_user_stats(stats):
    """Applies _suppress_small_count to every person-count field in a
    registered_user_stats_from_rows()-shaped dict: total_humans, gender,
    age_bands and elements/signs. Shared by _location_stats_payload and
    /api/subcontinent/stats so the same five-field suppression isn't
    copy-pasted a third time."""
    return {
        "total_humans": _suppress_small_count(stats["total_humans"]),
        "gender": {k: _suppress_small_count(v) for k, v in stats["gender"].items()},
        "age_bands": [{**band, "count": _suppress_small_count(band["count"])} for band in stats["age_bands"]],
        "elements": {k: _suppress_small_count(v) for k, v in stats["elements"].items()},
        "signs": {k: _suppress_small_count(v) for k, v in stats["signs"].items()},
    }


_STATS_CHILD_LEVEL = {"earth": "continent", "continent": "country", "country": "zone", "zone": "state",
                      "state": "district", "district": "tehsil", "tehsil": "village"}


def _location_stats_children(conn, level, column, where, params, child=None):
    """Members per place one level down (UI/UX Phase 1 Statistics panel ranking), biggest first,
    every count through _suppress_small_count. Places with no members are simply absent. Names come
    from the members' own location records (the same names they chose at registration).
    child: a deeper level instead of the next one (the dashboard's "Where members live" map asks a
    country for its states)."""
    child = child or _STATS_CHILD_LEVEL.get(level)
    if not child:
        return []
    rows = conn.execute(
        f"""SELECT json_extract(u.{column}, '$.{child}.id') AS id,
                   MAX(json_extract(u.{column}, '$.{child}.name')) AS name, COUNT(*) AS n
            FROM users u JOIN user_zodiac z ON z.user_id = u.id
            WHERE u.is_demo = 0 AND u.is_removed = 0 {where}
              AND json_extract(u.{column}, '$.{child}.id') IS NOT NULL
            GROUP BY 1 ORDER BY n DESC, name""",
        params,
    ).fetchall()
    return [{"level": child, "id": r["id"], "name": r["name"] or r["id"], "count": _suppress_small_count(r["n"])} for r in rows]


def _location_stats_payload(conn, level, location_id, basis, with_children=False, child_level=None):
    """Shared aggregation behind both /api/location/stats/<level>/<id> (JSON) and its
    .csv sibling below -- same query, same small-count suppression (see
    _suppress_small_count), same fields, just two different response formats.

    karma_total and qoins_wallet_balance are omitted entirely (not suppressed to "<5",
    not nulled) whenever the raw, pre-suppression total_humans is between 1 and 4 --
    a wallet's rupee balance is private (see the comment above api_wallet_balance), so
    summing it for a 1-4-person location would reveal those few members' own money,
    even though the person-count fields around it are suppressed."""
    column = "present_location_json" if basis == "present" else "birth_location_json"
    # level "earth" (UI/UX Phase 1 Statistics panel) has no location filter at all.
    where, params = ("", []) if level == "earth" else (f"AND json_extract(u.{column}, ?) = ?", ["$." + level + ".id", location_id])
    rows = conn.execute(
        f"""SELECT u.id, u.gender, u.dob, z.sun_sign, z.sun_element
           FROM users u JOIN user_zodiac z ON z.user_id = u.id
           WHERE u.is_demo = 0 AND u.is_removed = 0 {where}""",
        params,
    ).fetchall()
    stats = elemental_core.registered_user_stats_from_rows(rows)
    raw_total_humans = stats["total_humans"]

    payload = {
        "level": level,
        "location_id": location_id,
        "basis": basis,
        **_suppress_registered_user_stats(stats),
    }

    if with_children:
        payload["children"] = _location_stats_children(conn, level, column, where, params, child=child_level)

    if level == "earth":
        return payload  # Earth-wide money/karma sums were never public (/api/earth/stats has none)

    if not (0 < raw_total_humans < 5):
        user_ids = [row["id"] for row in rows]
        karma_total = 0
        qoins_wallet_balance = 0
        if user_ids:
            placeholders = ",".join("?" for _ in user_ids)
            karma_total = conn.execute(
                f"SELECT COALESCE(SUM(points), 0) AS total FROM karma_entries WHERE user_id IN ({placeholders})",
                user_ids,
            ).fetchone()["total"]
            qoins_wallet_balance = conn.execute(
                f"SELECT COALESCE(SUM(balance_qoins), 0) AS total FROM wallets "
                f"WHERE owner_type = 'user' AND owner_id IN ({placeholders})",
                [str(uid) for uid in user_ids],
            ).fetchone()["total"]
        payload["karma_total"] = karma_total
        payload["qoins_wallet_balance"] = qoins_wallet_balance

    return payload


@app.route("/api/location/stats/<level>/<path:location_id>")
def api_location_stats(level, location_id):
    """Same registered-user demographics as /api/country/stats and
    /api/continent/stats, generalized over every level the location payload
    can carry (continent/country/zone/state/district/tehsil/village) and
    over which side of a user's location this checks (?basis=birth|present,
    default present -- the dashboard's Global/Public tabs need present-
    location stats, which /api/country/stats and /api/continent/stats have
    never covered; those two routes are still birth-only, and since 2026-12-26 apply the same
    count rule). Every person-count field
    (total_humans, gender, age_bands, elements, signs) has small-count
    suppression applied -- see _suppress_small_count."""
    if level not in _LOCATION_STATS_LEVELS and level != "earth":
        return jsonify({"error": "Unknown level: " + level}), 404
    basis = request.args.get("basis", "present")
    conn = get_db()
    # ?children=1 (UI/UX Phase 1 Statistics panel): also members per place one level down.
    # ?children=<level> (dashboard v2 "Where members live" map): per place at that deeper level,
    # e.g. a country's states. Same suppression either way.
    want = request.args.get("children")
    if want in ("", "0"):
        want = None
    child_level = None
    if want and want != "1":
        order = ("earth",) + _LOCATION_STATS_LEVELS
        if want not in _LOCATION_STATS_LEVELS or order.index(want) <= order.index(level):
            conn.close()
            return jsonify({"error": "children must be a level below " + level}), 400
        child_level = want
    payload = _location_stats_payload(conn, level, location_id, basis, with_children=bool(want), child_level=child_level)
    conn.close()
    return jsonify(payload)


@app.route("/api/location/stats/<level>/<path:location_id>.csv")
def api_location_stats_csv(level, location_id):
    """CSV sibling of /api/location/stats/<level>/<id> -- same ?basis=birth|present
    option, same underlying aggregation and small-count suppression (a person-count
    of 1-4 renders as the literal string "<5", never a number -- see
    _suppress_small_count), just a metric,value CSV instead of JSON. Never exposes
    per-user rows, IDs, names, contact details, birth dates, or individual locations:
    the only SQL query involved (_location_stats_payload) selects gender/dob/sun_sign/
    sun_element for aggregation and immediately discards the underlying rows."""
    if level not in _LOCATION_STATS_LEVELS:
        return jsonify({"error": "Unknown level: " + level}), 404
    basis = request.args.get("basis", "present")
    conn = get_db()
    payload = _location_stats_payload(conn, level, location_id, basis)
    conn.close()

    rows = [
        ("level", payload["level"]),
        ("location_id", payload["location_id"]),
        ("basis", payload["basis"]),
        ("total_members", payload["total_humans"]),
        ("gender.male", payload["gender"]["male"]),
        ("gender.female", payload["gender"]["female"]),
        ("gender.both", payload["gender"]["both"]),
    ]
    age_label_by_code = {"A1": "0-24", "A2": "25-49", "A3": "50-75", "A4": "76+"}
    for band in payload["age_bands"]:
        rows.append(("age." + age_label_by_code[band["code"]], band["count"]))
    for element_name, count in payload["elements"].items():
        rows.append(("element." + element_name.lower(), count))
    for sign_name, count in payload["signs"].items():
        rows.append(("sun_sign." + sign_name, count))
    if "karma_total" in payload:
        rows.append(("karma_total", payload["karma_total"]))
    if "qoins_wallet_balance" in payload:
        rows.append(("qoins_wallet_balance", payload["qoins_wallet_balance"]))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(("metric", "value"))
    writer.writerows(rows)
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=qumanity_stats_{level}_{location_id}.csv"},
    )


def _listed_neighbours(conn, village_id):
    """Village IDs staff have listed as neighbours of village_id, both directions. Reads the
    planned location_neighbours (village_a, village_b, ...) table (rollout build plan D7); until
    that table exists, nobody is a listed neighbour and this returns an empty set."""
    try:
        rows = conn.execute(
            "SELECT village_b FROM location_neighbours WHERE village_a = ? "
            "UNION SELECT village_a FROM location_neighbours WHERE village_b = ?",
            (village_id, village_id),
        ).fetchall()
    except sqlite3.OperationalError:  # no such table yet
        return set()
    return {r[0] for r in rows}


def _village_tehsil_id(conn, village_id):
    row = conn.execute("SELECT tehsil_id FROM india_villages WHERE id = ?", (village_id,)).fetchone()
    return row["tehsil_id"] if row else None


@app.route("/api/location/members/village/<path:village_id>")
def api_location_members(village_id):
    """Village-only member directory for the dashboard's location explorer
    (Phase 1 of docs/DASHBOARD_REDESIGN_PLAN.md). Name/gender/age category only, never
    private_id/email/phone/zodiac -- `id` is the internal numeric user id, used only to key the
    profile popup client-side, never displayed.

    Owner rule (P0-4, 2026-12-24):
      - signed out -> 401, nothing else;
      - a LOCAL viewer -- lives in this village, in the same tehsil, or in a village staff listed
        as its neighbour (see _listed_neighbours) -- gets the name list, where a hide_identity
        member is "Private member" with no id, gender or age (their own Family, and they
        themselves, still see the name: social_core.is_family_member); a village of 1-4 members
        comes back as count "<5" with no list -- except to its own residents, who still see
        each other's names (owner, 2026-12-24);
      - any other signed-in viewer gets the count only ("<5" for 1-4), never names.
    Always {"members": [...], "count": int | "<5", "names_shown": bool}."""
    viewer_id = session.get("user_id")
    if not viewer_id:
        return jsonify({"error": "Please sign in to see a village's members"}), 401
    conn = get_db()
    try:
        viewer = conn.execute("SELECT present_location_json FROM users WHERE id = ?", (viewer_id,)).fetchone()
        try:
            viewer_loc = json.loads((viewer and viewer["present_location_json"]) or "{}") or {}
        except (TypeError, ValueError):
            viewer_loc = {}
        viewer_village = (viewer_loc.get("village") or {}).get("id")
        viewer_tehsil = (viewer_loc.get("tehsil") or {}).get("id")
        village_tehsil = _village_tehsil_id(conn, village_id)
        resident = bool(viewer_village) and viewer_village == village_id
        local = resident or (bool(viewer_village) and (
            (viewer_tehsil is not None and viewer_tehsil == village_tehsil)
            or viewer_village in _listed_neighbours(conn, village_id)
        ))
        rows = conn.execute(
            "SELECT id, name, gender, dob, hide_identity FROM users "
            "WHERE json_extract(present_location_json, '$.village.id') = ? AND is_demo = 0 AND is_removed = 0",
            (village_id,),
        ).fetchall()
        count = _suppress_small_count(len(rows))
        # 1-4 members: the people who live there still see each other (owner, 2026-12-24);
        # same-tehsil and neighbour viewers get "<5" with no list.
        if not local or (count == "<5" and not resident):
            return jsonify({"members": [], "count": count, "names_shown": False})
        if isinstance(count, int):
            count = len(rows)  # the names are listed, so the exact count hides nothing (rounding is for counts alone)
        hidden = {
            r["id"] for r in rows
            if r["hide_identity"] and not social_core.is_family_member(conn, r["id"], viewer_id)
        }
    finally:
        conn.close()
    members = []
    for r in rows:
        if r["id"] in hidden:
            members.append({"id": None, "name": explore_core.PRIVATE_NAME, "gender": None,
                            "age_category": None, "private": True})
            continue
        members.append({
            "id": r["id"],
            "name": r["name"],
            "gender": r["gender"],
            "age_category": _AGE_CATEGORY_NAMES[id_generator.age_code(dt.date.fromisoformat(r["dob"]))],
        })
    return jsonify({"members": members, "count": count, "names_shown": True})


@app.route("/api/earth/stats")
def api_earth_stats():
    """Same registered-user demographics, Earth-wide (no location filter). Small-count
    suppression applied -- see _suppress_registered_user_stats."""
    conn = get_db()
    rows = conn.execute(
        """SELECT u.gender, u.dob, z.sun_sign, z.sun_element
           FROM users u JOIN user_zodiac z ON z.user_id = u.id
           WHERE u.is_demo = 0 AND u.is_removed = 0"""
    ).fetchall()
    conn.close()
    stats = elemental_core.registered_user_stats_from_rows(rows)
    return jsonify(_suppress_registered_user_stats(stats))


# ---- Homepage hero: India map + live stats (2026-12-02, homepage redesign Step 2) ----

HOME_STATS_SCOPES = ("india", "subcontinent", "continent", "earth")
HOME_STATS_CONTINENT_ID = "O_AS"  # owner decision 2026-12-02: "Continent" is always Asia
_HOME_VILLAGE_COUNT_CACHE = {"value": None, "at": 0.0}


def _home_village_count(conn):
    """Rows in india_villages, cached for an hour -- the hero shows it on every homepage load and
    the table holds ~635k rows. None when the table is missing or empty (e.g. a fresh dev DB), so
    the hero simply leaves that tile out instead of showing 0."""
    now = time.time()
    cache = _HOME_VILLAGE_COUNT_CACHE
    if cache["value"] is None or now - cache["at"] > 3600:
        try:
            n = conn.execute("SELECT COUNT(*) FROM india_villages").fetchone()[0]
        except Exception:  # noqa: BLE001 -- missing table on a fresh DB
            n = 0
        cache["value"], cache["at"] = (n or None), now
    return cache["value"]


_HOME_ALMANAC_CACHE = {"bucket": None, "data": None}


@app.route("/api/home/almanac")
def api_home_almanac():
    """The homepage clock's Panchang (UI/UX Phase 1, 2026-12-26): day, tithi, the current lunar
    cycle and next Purnima/Amavasya, Moon nakshatra, sunrise/sunset, moonrise/moonset, solar month
    and Vikram Samvat year, for New Delhi in IST (the homepage is only seen signed out). Public, no
    personal data; computed once a minute at most and shared by every visitor. now_ms lets the
    page set its clock hands from the server's time instead of a possibly wrong device clock."""
    now = dt.datetime.now(dt.timezone.utc)
    bucket = int(now.timestamp() // 60)
    if _HOME_ALMANAC_CACHE["bucket"] != bucket:
        _HOME_ALMANAC_CACHE["data"] = timebox_core.home_almanac(now)
        _HOME_ALMANAC_CACHE["bucket"] = bucket
    data = dict(_HOME_ALMANAC_CACHE["data"], now_ms=int(now.timestamp() * 1000))
    resp = jsonify(data)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/home/stats")
def api_home_stats():
    """One call per hero dropdown choice: ?scope=india (default) | subcontinent | continent |
    earth. Counts registered humans by BIRTH location (owner decision 2026-12-02 -- the same basis
    as every existing homepage figure), live from users + user_zodiac, excluding demo/removed.

    Returns the headline total, the scope's fact tiles, per-region counts for the map's hover
    labels (India: per state and per zone; Sub-continent / Asia / Earth: per country), and the
    full gender/age/element/zodiac breakdown for the lower Live Stats section. EVERY person-count
    goes through _suppress_small_count (1-4 -> "<5", 5+ to the nearest 5), as do the older
    /api/country/stats and /api/continent/stats since 2026-12-26."""
    scope = request.args.get("scope", "india")
    if scope not in HOME_STATS_SCOPES:
        return jsonify({"error": "scope must be one of: " + ", ".join(HOME_STATS_SCOPES)}), 400

    where, params = "", []
    if scope == "india":
        where, params = "AND json_extract(u.birth_location_json, '$.country.id') = ?", ["O_AS_IND"]
    elif scope == "subcontinent":
        where = f"AND json_extract(u.birth_location_json, '$.country.id') IN ({','.join('?' for _ in SUBCONTINENT_COUNTRY_IDS)})"
        params = list(SUBCONTINENT_COUNTRY_IDS)
    elif scope == "continent":
        where, params = "AND json_extract(u.birth_location_json, '$.continent.id') = ?", [HOME_STATS_CONTINENT_ID]

    conn = get_db()
    try:
        rows = conn.execute(
            f"""SELECT u.gender, u.dob, z.sun_sign, z.sun_element,
                       json_extract(u.birth_location_json, '$.country.id') AS country_id,
                       json_extract(u.birth_location_json, '$.zone.id') AS zone_id,
                       json_extract(u.birth_location_json, '$.state.id') AS state_id
                FROM users u JOIN user_zodiac z ON z.user_id = u.id
                WHERE u.is_demo = 0 AND u.is_removed = 0 {where}""",
            params,
        ).fetchall()
        villages = _home_village_count(conn) if scope in ("india", "subcontinent") else None
        subcontinent_born = None
        if scope in ("continent", "earth"):
            marks = ",".join("?" for _ in SUBCONTINENT_COUNTRY_IDS)
            subcontinent_born = conn.execute(
                f"""SELECT COUNT(*) FROM users u JOIN user_zodiac z ON z.user_id = u.id
                    WHERE u.is_demo = 0 AND u.is_removed = 0
                      AND json_extract(u.birth_location_json, '$.country.id') IN ({marks})""",
                SUBCONTINENT_COUNTRY_IDS,
            ).fetchone()[0]
    finally:
        conn.close()

    stats = elemental_core.registered_user_stats_from_rows(rows)
    total = stats["total_humans"]

    def counts_by(key):
        out = {}
        for r in rows:
            if r[key]:
                out[r[key]] = out.get(r[key], 0) + 1
        return {k: _suppress_small_count(v) for k, v in out.items()}

    def share_of(part, whole):
        # A percentage of a small group re-identifies like the count would -- only shown when
        # both counts are 5 or more, and worked out from the rounded counts so it can't give
        # back the exact figures (same reasoning as location_elements_row_to_dict).
        return count_privacy.public_share(part, whole)

    world = _load_json(WORLD_DATA_FILE)
    asia = next((c for c in world.get("continents", []) if c.get("id") == HOME_STATS_CONTINENT_ID), {})
    facts = []
    if scope == "india":
        zones = _load_json(INDIA_STATES_FILE)["zones"]
        label = "India"
        facts = [{"key": "zones", "label": "Zones", "value": len(zones)},
                 {"key": "states", "label": "States & UTs", "value": sum(len(z["states"]) for z in zones)}]
        regions = {"level": "state", "counts": counts_by("state_id")}
        zone_counts = counts_by("zone_id")
    elif scope == "subcontinent":
        label = "Indian Sub-continent"
        india_born = sum(1 for r in rows if r["country_id"] == "O_AS_IND")
        facts = [{"key": "countries", "label": "Countries", "value": len(SUBCONTINENT_COUNTRY_IDS)},
                 {"key": "india_share", "label": "Born in India", "value": share_of(india_born, total), "suffix": "%"}]
        regions = {"level": "country", "counts": counts_by("country_id")}
        zone_counts = None
    elif scope == "continent":
        label = asia.get("name", "Asia")
        facts = [{"key": "countries", "label": "Countries", "value": asia.get("declared_country_count") or len(asia.get("countries", []))},
                 {"key": "subcontinent_share", "label": "From the Sub-continent", "value": share_of(subcontinent_born, total), "suffix": "%"}]
        regions = {"level": "country", "counts": counts_by("country_id")}
        zone_counts = None
    else:
        label = "Earth"
        facts = [{"key": "continents", "label": "Continents", "value": world.get("continent_count") or len(world.get("continents", []))},
                 {"key": "countries", "label": "Countries", "value": world.get("country_count")}]
        regions = {"level": "country", "counts": counts_by("country_id")}
        zone_counts = None
    if villages:
        facts.append({"key": "villages", "label": "Villages mapped", "value": villages})

    return jsonify({
        "scope": scope,
        "label": label,
        "basis": "birth",
        "total_humans": _suppress_small_count(total),
        "facts": [f for f in facts if f["value"] is not None],
        "regions": regions,
        "zones": zone_counts,
        "breakdown": _suppress_registered_user_stats(stats),
    })


# ---- Zodiac / kundali / elemental API (Part 5 of the zodiac architecture brief) ----

def _location_lat_lng(location: dict) -> tuple[float, float, str]:
    """Best available coordinate for a wizard location selection, plus a
    precision label — the wizard only collects continent/country (state,
    for India), not an exact birthplace, so ascendant/houses are only ever
    approximate. Sun/Moon signs are effectively unaffected by this."""
    state = location.get("state")
    if state and state.get("lat") is not None:
        return state["lat"], state["lng"], "state_centroid"
    continent = location.get("continent") or {}
    if continent.get("lat") is not None:
        return continent["lat"], continent["lng"], "continent_centroid_approx"
    return 20.0, 0.0, "unknown_fallback"


def _verify_helper(private_id, pin):
    """(helper user id, None) if this Private ID + PIN are right, else (None, error). Wrong PINs count
    toward the same 5-tries / 15-minute lock as sign-in."""
    code = re.sub(r"\D", "", str(private_id or ""))
    pin = str(pin or "").strip()
    generic = "Your Private ID or PIN is not correct, so you can't be recorded as the referrer."
    if not re.fullmatch(r"\d{9}", code) or not PIN_RE.fullmatch(pin):
        return None, generic
    conn = get_db()
    try:
        # Same is_removed filter as login() (2026-10-28) -- a retired member can't become a new
        # registrant's referrer by typing their old credentials here either.
        user = conn.execute(
            "SELECT id, pin_hash, pin_fails, pin_locked_until FROM users WHERE private_id_9digit = ? AND is_removed = 0",
            (code,),
        ).fetchone()
        now = dt.datetime.now(dt.timezone.utc)
        if user and user["pin_locked_until"] and dt.datetime.fromisoformat(user["pin_locked_until"]) > now:
            return None, "Too many wrong PINs. Try again in a few minutes."
        if not user or not user["pin_hash"] or not check_password_hash(user["pin_hash"], pin):
            if user:
                fails = (user["pin_fails"] or 0) + 1
                lock = (now + dt.timedelta(minutes=PIN_LOCK_MINUTES)).isoformat() if fails >= PIN_MAX_TRIES else None
                conn.execute("UPDATE users SET pin_fails = ?, pin_locked_until = ? WHERE id = ?", (0 if lock else fails, lock, user["id"]))
                conn.commit()
            return None, generic
        conn.execute("UPDATE users SET pin_fails = 0, pin_locked_until = NULL WHERE id = ?", (user["id"],))
        conn.commit()
        return user["id"], None
    finally:
        conn.close()


# ---- "Can't find it?" at registration (2026-12-02 registration redesign, commit 2) ----
# A new member can't call POST /api/locations/provisional (it needs a signed-in member to record
# as the place's creator), so the sign-up itself carries the typed names as
# present_location.new_places = {"tehsil": "...", "village": "..."}. Everything that can fail is
# checked by _prepare_new_places() BEFORE the account is created; _create_new_places() then makes
# the provisional place(s) with the new member as creator -- or reuses one another member already
# added under the same parent with the same name -- and writes their PROV- ids into the location.

def _prepare_new_places(conn, state_id, present_location, new_places):
    """Returns (plan, error). plan = {level: {"name": str, "id": existing PROV- id or None}}."""
    if not new_places:
        return {}, None
    if not isinstance(new_places, dict) or set(new_places) - {"tehsil", "village"}:
        return None, "new_places may only name a tehsil and/or a village"
    if not provisional_location_core.allow_provisional_locations():
        return None, "Adding a new tehsil or village is currently turned off"
    plan = {}
    for level in ("tehsil", "village"):
        if new_places.get(level) is None:
            continue
        name = re.sub(r"\s+", " ", str(new_places[level])).strip()
        if not 2 <= len(name) <= 80:
            return None, f"The new {level} name must be 2 to 80 characters"
        if (present_location.get(level) or {}).get("id"):
            return None, f"Send either a {level} from the list or a new {level} name, not both"
        plan[level] = {"name": name, "id": None}
    district_id = (present_location.get("district") or {}).get("id")
    if not district_id or not provisional_location_core.verified_district(state_id, district_id):
        return None, "A new tehsil or village needs its District"
    tehsil_id = (present_location.get("tehsil") or {}).get("id")
    if "village" in plan and "tehsil" not in plan and not tehsil_id:
        return None, "A new village needs its Tehsil"

    def existing(level, parent_col, parent_value, name):
        row = conn.execute(
            f"SELECT id, status FROM provisional_locations WHERE location_type = ? AND normalized_name = ? AND {parent_col} = ?",
            (level, provisional_location_core.normalize_name(name), parent_value),
        ).fetchone()
        if row and row["status"] in ("rejected", "merged"):
            return None, f"“{name}” was already reviewed and isn't available -- please choose from the list"
        return (provisional_location_core.to_present_location_id(row["id"]) if row else None), None

    if "tehsil" in plan:
        plan["tehsil"]["id"], err = existing("tehsil", "parent_verified_district_id", district_id, plan["tehsil"]["name"])
        if err:
            return None, err
    if "village" in plan:
        parent = plan["tehsil"]["id"] if "tehsil" in plan else tehsil_id
        if parent:  # a brand-new tehsil has no villages yet, so nothing to reuse under it
            prov_parent = provisional_location_core.from_present_location_id(parent)
            col, value = (("parent_provisional_tehsil_id", prov_parent) if prov_parent is not None
                          else ("parent_verified_tehsil_id", parent))
            plan["village"]["id"], err = existing("village", col, value, plan["village"]["name"])
            if err:
                return None, err
    return plan, None


def _create_new_places(conn, user_id, state_id, present_location, plan):
    """Second half of _prepare_new_places(): run once the account row exists."""
    district_id = present_location["district"]["id"]
    if "tehsil" in plan:
        tehsil_id = plan["tehsil"]["id"] or provisional_location_core.to_present_location_id(
            provisional_location_core.create_provisional_tehsil(conn, user_id, plan["tehsil"]["name"], state_id, district_id)["id"])
        present_location["tehsil"] = {"id": tehsil_id, "name": plan["tehsil"]["name"]}
    if "village" in plan:
        village_id = plan["village"]["id"]
        if not village_id:
            parent = present_location["tehsil"]["id"]
            prov_parent = provisional_location_core.from_present_location_id(parent)
            village = provisional_location_core.create_provisional_village(
                conn, user_id, plan["village"]["name"], state_id, district_id,
                verified_tehsil_id=None if prov_parent is not None else parent, provisional_tehsil_id=prov_parent)
            village_id = provisional_location_core.to_present_location_id(village["id"])
        present_location["village"] = {"id": village_id, "name": plan["village"]["name"]}


def _registration_replay(data, request_key):
    """The answer to a repeated Create (same one-time key, same helper, within 30 minutes), or None
    to register normally. Same response shape as the first answer's fields the page reads."""
    helper_user_id = None
    if data.get("assisted"):
        if data.get("helper_private_id"):
            helper_user_id, helper_error = _verify_helper(data.get("helper_private_id"), data.get("helper_pin"))
            if helper_error:
                return jsonify({"error": helper_error}), 403
        elif session.get("user_id"):
            helper_user_id = session["user_id"]
    conn = get_db()
    try:
        user_id = registration_retry_core.find(conn, request_key, helper_user_id)
        if user_id is None:
            return None
        user = conn.execute(
            "SELECT id, private_id_9digit, account_id, public_id_12, referred_by_user_id FROM users WHERE id = ? AND is_removed = 0", (user_id,)
        ).fetchone()
    finally:
        conn.close()
    if not user:
        return None
    body = {"user_id": user["id"], "private_code": user["private_id_9digit"], "account_id": user["account_id"],
            "public_id": user["public_id_12"], "referred": user["referred_by_user_id"] is not None, "replayed": True}
    if helper_user_id:
        body.update({"token": None, "assisted": True, "redirect": url_for("register")})
        return jsonify(body), 201
    session["user_id"] = user["id"]
    body.update({"token": None, "redirect": url_for("dashboard")})
    return jsonify(body), 201


@app.route("/api/auth/register", methods=["POST"])
def api_auth_register():
    """Register a user in one shot: personal details + contact info +
    password (Step 1 of the wizard) together with birth/present location
    (Steps 2-3), auto-calculate zodiac + full kundali, set up the login
    session, and update that location's elemental counts. Email and phone
    are optional (format-checked only if given); password is required."""
    data = request.get_json(force=True) or {}
    # Safe retry (registration_retry_core): a repeat of Create with the same one-time key, after the
    # first answer was lost on a weak connection, gets the account it already made instead of a
    # duplicate error, so the new member's Private ID is never lost.
    request_key = registration_retry_core.clean_key(data.get("request_key"))
    if request_key:
        replay = _registration_replay(data, request_key)
        if replay is not None:
            return replay
    # "I don't remember my exact birth time" (2026-10-19): noon is a placeholder to let
    # Kundali/zodiac build at all, never a real claim about this user's birth time -- whatever
    # tob the client sent is discarded, not merely defaulted, so a future client bug can't smuggle
    # a real-looking time past this flag. users.birth_time_known lets Admin tell the two apart;
    # identity_core.py's birth_time_correction ticket is the only way to supply the real time later.
    birth_time_known = not bool(data.get("tob_unknown"))
    if not birth_time_known:
        data["tob"] = "12:00:00"
    required = ["name", "gender", "dob", "tob", "pin", "birth_location", "present_location"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    email = (data.get("email") or "").strip()
    if email and not _EMAIL_RE.match(email):
        return jsonify({"error": "Invalid email address"}), 400
    phone = (data.get("phone") or "").strip()
    if not PIN_RE.fullmatch(str(data["pin"])):
        return jsonify({"error": PIN_FORMAT_ERROR}), 400

    try:
        dob = dt.date.fromisoformat(data["dob"])
        tob = dt.time.fromisoformat(data["tob"])
    except ValueError as e:
        return jsonify({"error": f"Invalid dob/tob: {e}"}), 400

    # Duplicate-identity intercept (2026-11-25, recovery Path 3 Step 3): catches someone who
    # forgot their existing Private ID/PIN and is about to register a SECOND account instead of
    # recovering their first one. Name + DOB only -- deliberately looser than the recovery routes'
    # own exact Name+DOB+Country match, since a false positive here only shows a confirmation
    # prompt, never a hard block, so casting a wider net is safe.
    # `confirm_new_account_despite_duplicate` lets the client re-submit once a person has
    # confirmed it's genuinely a different person with the same name and birth date.
    if not data.get("confirm_new_account_despite_duplicate"):
        dup_conn = get_db()
        existing = dup_conn.execute(
            "SELECT 1 FROM users WHERE lower(name) = lower(?) AND dob = ? AND is_removed = 0 AND is_demo = 0",
            (data["name"], data["dob"]),
        ).fetchone()
        dup_conn.close()
        if existing:
            return jsonify({
                "error": "duplicate_identity",
                "message": "A user with this name and birth date already exists. Is this you? If so, "
                            "recover your existing account instead of creating a new one.",
                "recover_url": "/recover-id",
            }), 409

    language = (data.get("language") or "").strip()
    if language and language not in _language_names():
        return jsonify({"error": "Choose your mother tongue from the list"}), 400

    # Spiritual path (2026-10-28, Part 4 of the homepage-redesign brief): optional, one-time at
    # registration. Blank/absent means "never answered" (NULL, religion_locked_at stays NULL too)
    # -- distinct from the explicit answer "prefer_not_to_say" -- and leaves it open to set later.
    # Once a real value IS saved, it's locked (religion_locked_at); changing it after that needs
    # an Admin Panel request -- no self-service edit route exists for this field by design.
    religion_belief = (data.get("religion_belief") or "").strip() or None
    if religion_belief and religion_belief not in RELIGION_BELIEF_VALUES:
        return jsonify({"error": "Choose a spiritual path from the list"}), 400

    # "Register a new member": an existing member fills this in for someone else (e.g. a person
    # without a smartphone). The helper becomes the referrer and stays who they are. On the website
    # the helper is the signed-in session; on the phone app the helper has signed out, so they
    # confirm with their own Private ID + PIN (same 5-tries lock as sign-in), checked BEFORE the
    # account is created so a wrong PIN can simply be retried.
    helper_user_id = None
    if data.get("assisted"):
        if data.get("helper_private_id"):
            helper_user_id, helper_error = _verify_helper(data.get("helper_private_id"), data.get("helper_pin"))
            if helper_error:
                return jsonify({"error": helper_error}), 403
        elif session.get("user_id"):
            helper_user_id = session["user_id"]

    # name_local is display-only (the place menus' native names, localization Step 4): it is never
    # stored, so a stored location stays the same whatever language the member registered in.
    birth_location = location_i18n_core.without_local_names(data["birth_location"])
    present_location = location_i18n_core.without_local_names(data["present_location"])
    new_places = present_location.pop("new_places", None) if isinstance(present_location, dict) else None
    new_place_plan = {}
    birth_ok, birth_reason = account_core.validate_birth_location(birth_location)
    if not birth_ok:
        return jsonify({"error": birth_reason}), 400
    if not isinstance(present_location, dict) or not _location_subfields_well_formed(present_location):
        return jsonify({"error": "Present location fields must each be an object with an id"}), 400

    present_country_id = (present_location.get("country") or {}).get("id")
    present_continent_id = (present_location.get("continent") or {}).get("id")
    is_global_account = present_country_id not in SUBCONTINENT_COUNTRY_IDS
    if is_global_account:
        # Global Account (2026-11-08): the present country is outside the 10 Public Account
        # Activation countries. Present Location stops at Country -- every subordinate field
        # (state/zone/district/tehsil/village) is REJECTED outright if the client sent one,
        # never silently dropped, so a Global Account can never end up carrying a fabricated
        # local-location id that board_core.py's/election_core.py's own residency checks
        # (chain_of()/_present_village_id(), which read present_location_json back from the
        # DB, not from any request) might otherwise be fooled by later.
        # 29 Dec 2026 (world states plan G1): an optional State from world_states.json is allowed;
        # check_global_location() fills the Zone from it and still refuses District and below.
        if new_places:
            return jsonify({"error": "A Global Account's present location can only go down to State"}), 400
        ok, reason = account_core.check_global_location(present_location)
        if not ok:
            return jsonify({"error": reason}), 400
        present_state_id = None  # never used for a Global Account: the provisional-tehsil/village
        # loop below only runs for one of the 10 countries (District and below are refused above).
    else:
        present_state_id = (present_location.get("state") or {}).get("id")
        if present_state_id not in _public_state_ids(present_country_id):
            return jsonify({"error": "Present location needs a valid state/province for its country"}), 400
        # 2026-11-08 Q-Punch hardening (Task 1A): the same Zone/District/Tehsil ancestry check
        # _validate_present_location_change() enforces for a profile-change request -- applied
        # here too so registration and profile-change agree on what a consistent location chain
        # looks like, rather than registration staying the weaker of the two entry points that
        # can write present_location_json.
        ok, reason = _validate_zone_district_tehsil_ancestry(present_country_id, present_state_id, present_location)
        if not ok:
            return jsonify({"error": reason}), 400
        # A Village needs SOME immediate parent stated -- same requirement
        # _validate_present_location_change() enforces (2026-11-08, Task 1A). This is a cheap,
        # always-available presence check (not the india_villages DB lookup, which stays scoped
        # to the profile-change path only -- see that function's own docstring for why).
        if (present_location.get("village") or {}).get("id") and not any(
                (present_location.get(lvl) or {}).get("id") for lvl in ("tehsil", "district")):
            return jsonify({"error": "A Village requires its Tehsil or District to also be submitted"}), 400

    # Crowdsourced Location System MVP (2026-11): present_location.tehsil.id / .village.id may be
    # a "PROV-<n>" string (created earlier, before this final submit, via POST
    # /api/locations/provisional -- never a raw name string accepted here, see that route's own
    # "do not treat arbitrary name strings as verified IDs" rule). Validated the same way for
    # every one of the registration contract's five supported cases (existing/new provisional
    # Village, with an existing/new provisional Tehsil, or a verified Tehsil) -- a PROV- id is
    # recognized uniformly here rather than special-cased per scenario, since by the time
    # registration sees it, /api/locations/provisional has already done all the real validation.
    present_tehsil_id = (present_location.get("tehsil") or {}).get("id")
    present_village_id = (present_location.get("village") or {}).get("id")
    present_district_id = (present_location.get("district") or {}).get("id")
    provisional_conn = get_db()
    provisional_location_core.ensure_tables(provisional_conn)
    if new_places:
        new_place_plan, new_place_error = _prepare_new_places(provisional_conn, present_state_id, present_location, new_places)
        if new_place_error:
            provisional_conn.close()
            return jsonify({"error": new_place_error}), 400
    for label, loc_id in (("tehsil", present_tehsil_id), ("village", present_village_id)):
        prov_id = provisional_location_core.from_present_location_id(loc_id) if loc_id else None
        if prov_id is None:
            # 2026-11-08 (Phase 1 corrective task): a non-provisional Village id must be a REAL,
            # existing village -- an arbitrary/fabricated id is no longer silently trusted just
            # because it fails to match the "PROV-<n>" pattern. Mirrors
            # _validate_present_location_change()'s own Village policy (Task 1A), closing
            # registration's own, separate instance of the same gap. Tehsil's own real-ancestry
            # (belongs to the submitted District) is already checked above by
            # _validate_zone_district_tehsil_ancestry() -- this is the Village-specific check
            # that only registration was still missing.
            if label == "village" and loc_id and not provisional_location_core.verified_village_exists(
                    provisional_conn, present_tehsil_id or present_district_id, loc_id):
                provisional_conn.close()
                return jsonify({"error": "That village could not be found in the location records"}), 400
            continue
        prov = provisional_location_core.get_provisional(provisional_conn, prov_id)
        if not prov or prov["status"] in ("rejected", "merged"):
            provisional_conn.close()
            return jsonify({"error": f"That provisional {label} is no longer available -- please search again"}), 400
        if prov["parent_verified_state_id"] != present_state_id:
            provisional_conn.close()
            return jsonify({"error": f"That provisional {label} does not belong to the selected State"}), 400
    provisional_conn.close()

    tropical = zodiac_core.get_zodiac_sign(dob)
    if tropical is None:
        return jsonify({"error": "Could not determine zodiac sign from dob"}), 400

    lat, lng, precision = _location_lat_lng(birth_location)
    try:
        kundali = zodiac_core.generate_kundali(dob, tob, lat, lng)
    except Exception as e:
        return jsonify({"error": f"Kundali calculation failed: {e}"}), 500
    kundali["ephemeris"]["location_precision"] = precision

    conn = get_db()
    _ensure_profile_change_table(conn)  # users.birth_time_known must exist before the INSERT below
    private_id = id_generator.generate_private_id(
        conn, data["name"], data["gender"], dob, tob, tropical["element"], birth_location
    )
    account_id = id_generator.generate_account_id(
        conn, data["name"], data["gender"], dob, tob, tropical["element"], present_location
    )
    # Permanent Public ID (2026-11-28, migrations/050): generated exactly once, here, and never
    # regenerated -- unlike account_id above (and account_ids.search_code), which both change
    # every time this user's present location changes. "The root identity for the human being,"
    # in the Admin's own words -- the whole world can search it; it never depends on where they
    # currently live.
    public_id_12 = id_generator.generate_public_id_12(conn)
    # DOB-based Private ID (2026-11-25): country_digit is derived from birth_location (never
    # present_location -- the Private ID is fixed to where a user was born, same as private_id
    # above), via id_generator.country_digit_for()'s 1-9 subcontinent / 0 rest-of-world mapping.
    birth_country_id = (birth_location.get("country") or {}).get("id")
    country_digit = id_generator.country_digit_for(birth_country_id)
    private_code = id_generator.generate_dob_id(conn, dob, country_digit)
    cur = conn.execute(
        """INSERT INTO users (name, middle_name, gender, dob, tob, language, birth_location_json,
                               present_location_json, private_id, account_id, public_id_12,
                               email, phone, pin_hash, private_id_9digit, dob_id_country_digit,
                               birth_time_known, religion_belief, religion_locked_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (data["name"], (data.get("middle_name") or "").strip() or None, data["gender"], data["dob"], data["tob"], data.get("language"),
         json.dumps(birth_location), json.dumps(present_location), private_id, account_id, public_id_12,
         email or None, phone or None, generate_password_hash(str(data["pin"])), private_code, country_digit,
         int(birth_time_known), religion_belief,
         (dt.datetime.utcnow().isoformat() + "Z") if religion_belief else None),
    )
    user_id = cur.lastrowid
    # Owner decision D3 (localization plan): a new member's dashboard opens in their mother tongue
    # when the site has that language; English stays one tap away in the language menu.
    first_lang = i18n_core.mother_tongue_code({"language": data.get("language")})
    if first_lang:
        conn.execute("UPDATE users SET preferred_language = ? WHERE id = ?", (first_lang, user_id))
    if helper_user_id:
        conn.execute("UPDATE users SET referred_by_user_id = ? WHERE id = ?", (helper_user_id, user_id))
    if new_place_plan:
        # The new places' PROV- ids exist only now, so the stored location and the Account ID
        # (built from the deepest location id) are written again with them.
        provisional_location_core.ensure_tables(conn)
        _create_new_places(conn, user_id, present_state_id, present_location, new_place_plan)
        account_id = id_generator.generate_account_id(
            conn, data["name"], data["gender"], dob, tob, tropical["element"], present_location)
        conn.execute("UPDATE users SET present_location_json = ?, account_id = ? WHERE id = ?",
                     (json.dumps(present_location), account_id, user_id))
        present_tehsil_id = (present_location.get("tehsil") or {}).get("id")
        present_village_id = (present_location.get("village") or {}).get("id")

    zodiac_row = {
        "sun_sign": tropical["sign"], "sun_element": tropical["element"],
        "moon_sign": kundali["moon"]["sign"], "moon_nakshatra": kundali["moon"]["nakshatra"],
        "ascendant_sign": kundali["ascendant"]["sign"],
    }
    kundali_summary = zodiac_core.generate_kundali_summary(zodiac_row)

    conn.execute(
        """INSERT INTO user_zodiac
           (user_id, sun_sign, sun_element, moon_sign, moon_nakshatra, moon_nakshatra_pada,
            ascendant_sign, birth_chart, kundali_summary, planetary_positions)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, tropical["sign"], tropical["element"], kundali["moon"]["sign"],
         kundali["moon"]["nakshatra"], kundali["moon"]["pada"], kundali["ascendant"]["sign"],
         json.dumps(kundali), kundali_summary, json.dumps(kundali["planets"])),
    )

    balance = elemental_core.compute_elemental_balance(tropical["element"], kundali)
    conn.execute(
        """INSERT INTO user_elemental_profile
           (user_id, fire_balance, earth_balance, air_balance, water_balance, space_balance, dominant_element)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (user_id, balance["fire_balance"], balance["earth_balance"], balance["air_balance"],
         balance["water_balance"], balance["space_balance"], balance["dominant_element"]),
    )
    registration_retry_core.record(conn, request_key, user_id, helper_user_id)
    conn.commit()

    # The 12-digit search code for this Account ID (otherwise only created by the start-up backfill).
    social_core.ensure_tables(conn)
    social_core.record_new_account_id(conn, user_id, account_id, present_location)

    elemental_core.update_location_stats(conn, birth_location, tropical["element"])

    # A village starts its council elections by itself the day it reaches 120 real members.
    try:
        election_core.note_village_members(conn, (present_location.get("village") or {}).get("id"))
    except Exception as e:
        print(f"[election_core] village election check failed after registration: {e}")

    folders = {"born_here": None, "living_here": None}
    try:
        # A Global Account's present_location has no on-disk folder of its own to resolve to
        # below the Continent (the 0_Earth tree only has Country/Zone/State/.../Village folders
        # built out for the 10 Public Account countries) -- passing it through anyway would make
        # resolve_location_dir() fall back to that shared Continent folder (e.g. "Asia", also
        # used by every Public Account country under it) and create a stray LIVING_HERE folder
        # there for every Global Account registrant, which is exactly the kind of unrequested
        # folder-tree change the project's standing rule forbids. BORN_HERE (birth_location) is
        # unaffected -- it was never restricted to the 10 countries and already soft-fails the
        # same way for any birth country with no built folder.
        folders = folder_connector.register_user_folder(
            birth_location, None if is_global_account else present_location, tropical["element"], {
                "user_id": user_id, "name": data["name"], "gender": data["gender"],
                "dob": data["dob"], "tob": data["tob"],
                "private_id": private_id, "account_id": account_id,
                "birth_location_path": id_generator.location_path_for(birth_location),
                "present_location_path": id_generator.location_path_for(present_location),
                "sun_sign": tropical["sign"], "sun_element": tropical["element"],
            })
    except OSError as e:
        print(f"[folder_connector] could not write user folder for {private_id}: {e}")

    # Q-Card (2026-11-19): issued immediately at registration -- pending_payment/unpaid unless
    # free_eligibility() already recognizes this brand-new user (it almost never will for an
    # ordinary registrant; this just means an Admin/family/council-eligible one gets the same
    # immediate-free treatment any other issue_card() caller would). The rendered PDF is saved
    # into the BORN_HERE folder just resolved above -- the only place it CAN be saved: raw_token
    # is never stored anywhere (see issue_card()'s own docstring), so this request is the one and
    # only moment it still exists in memory. Soft-fails like every other non-critical registration
    # side effect here -- a Q-Card problem must never fail a registration that already succeeded.
    try:
        q_card_core.ensure_tables(conn)
        card = q_card_core.issue_card(conn, user_id, free_reason=q_card_core.free_eligibility(conn, user_id))
        if folders.get("born_here"):
            pdf_bytes = q_card_core.render_card_pdf(
                card["card_display_id"], public_id_12, data["name"],
                private_id=private_id, gender=data["gender"], sun_sign=tropical["sign"],
            )
            q_card_core.save_card_pdf(folders["born_here"], pdf_bytes)
    except Exception as e:
        print(f"[q_card] could not issue/render Q-Card for user_id={user_id}: {e}")

    conn.close()

    # ---- free registration Qoin mint (wallet_core.apply_free_registration) ----
    # Registration is always free; there is no fee or payment step. Whole Qoins are minted for the
    # new member (locked), the referrer and the village council (see wallet_core.apply_free_registration).
    # the connection above was already closed once folder_connector had the user's data; reopen for this.
    conn = get_db()
    # The assisted flow (helper_user_id, "Register a new member" -- a logged-in member physically
    # doing the registering) still wins when present. Otherwise (2026-10-25), a visible, optional
    # "Referred By (Public ID)" field on the ordinary form lets ANYONE name a referrer who need
    # not be present at all -- resolved the same way every other Public ID lookup in this file is
    # (2026-12-02: users.public_id_12 via social_core.resolve_public_id(), with its 60-day
    # search_code fallback -- see api_qmail_resolve_public_id above), deliberately with
    # no PIN/identity check: naming someone as your referrer doesn't let you act as them, so it
    # doesn't need that bar. A blank or unrecognized Public ID is never an error -- same as today.
    referrer_user_id = helper_user_id
    if referrer_user_id is None and data.get("referred_by_public_id"):
        referred_code = re.sub(r"\D", "", str(data["referred_by_public_id"]))
        if referred_code:
            resolved_referrer_id = social_core.resolve_public_id(conn, referred_code)
            if resolved_referrer_id and resolved_referrer_id != user_id:
                referrer_user_id = resolved_referrer_id
                # The assisted path's referred_by_user_id write happens earlier (right after the
                # INSERT, gated on helper_user_id); this is the equivalent write for a referrer
                # resolved from the "Referred By" field instead, which isn't known until here.
                conn.execute("UPDATE users SET referred_by_user_id = ? WHERE id = ?", (referrer_user_id, user_id))
                conn.commit()
    board_core.ensure_sub_tables(conn)

    # Crowdsourced Location System MVP: associate this new member with every provisional
    # location in their declared present-residence path (Section 2.6 -- a provisional Tehsil AND
    # a provisional Village both get their own membership row; one user is never double-counted
    # toward the SAME provisional location, since add_membership() is itself idempotent). Wrapped
    # the same way wallet_core's own non-critical registration side effect below is -- a failure
    # here must never fail the registration that already succeeded.
    try:
        provisional_location_core.ensure_tables(conn)
        for loc_id in (present_tehsil_id, present_village_id):
            prov_id = provisional_location_core.from_present_location_id(loc_id) if loc_id else None
            if prov_id is not None:
                provisional_location_core.add_membership(conn, prov_id, user_id)
    except Exception as e:
        print(f"[provisional_location] membership association failed for user_id={user_id}: {e}")

    try:
        wallet_core.apply_free_registration(conn, user_id, present_location, referrer_user_id)
        wallet_core.check_and_award_bonus(conn, referrer_user_id)
    except ValueError as e:
        print(f"[registration] free Qoin mint failed for user_id={user_id}: {e}")

    # Hybrid Qmail addressing (2026-11-13): every new member gets an automatic Qmail address --
    # the member never chooses a username. A failure here must never fail the registration that
    # already succeeded, same non-critical-side-effect pattern as the folder/Qoin writes above.
    try:
        qmail_core.auto_activate(conn, user_id)
    except Exception as e:
        print(f"[qmail] auto-activation failed for user_id={user_id}: {e}")
    conn.close()

    # Admin notification email (2026-10-18, Resend HTTPS API since 2026-10-20) -- notification-
    # only, masked ID, never the real one (see email_core.py's module docstring for why). A
    # silent no-op if RESEND_API_KEY/QM_ADMIN_EMAIL aren't configured; any genuine send failure
    # is caught here so a mail outage can never break registration. email_core.py's own _send()
    # already logs the full Resend error body (EMAIL_SEND_HTTP_ERROR) before this re-raises --
    # the print() below only ever carries a generic summary, not the real failure reason.
    try:
        email_core.send_registration_notification(data["name"], _flatten_location_chain(present_location), private_code)
    except Exception as e:
        print(f"[email_core] registration notification failed for user_id={user_id}: {e}")

    # First-day welcome (2026-12-02 registration redesign, commit 3): the Dashboard opens with the
    # welcome, the held 9-Qoin bonus and "Keep your key" until the member confirms their Private ID
    # (static/js/welcome.js, POST /api/onboarding/welcome). Set for assisted sign-ups too, so the new
    # member gets it at their own first sign-in. Never fails a finished registration.
    try:
        wconn = get_db()
        review_core.ensure_tables(wconn)
        review_core.set_welcome(wconn, user_id, "pending")
        wconn.close()
    except Exception as e:
        print(f"[onboarding] could not mark the welcome for user_id={user_id}: {e}")

    if not helper_user_id:  # an assisted sign-up happens on the helper's phone: not the new member's device
        dvconn = get_db()
        _record_device(dvconn, user_id)
        dvconn.close()

    # Possible duplicate accounts (2026-12-24, one person = one account): compare the new account
    # with existing ones and queue likely pairs for the village council / a Mentor. Only ever opens
    # a flag for people to review; never blocks, merges or retires anything, never fails registration.
    try:
        dconn = get_db()
        duplicate_core.scan_user(dconn, user_id)
        dconn.close()
    except Exception as e:
        print(f"[duplicates] could not check user_id={user_id}: {e}")

    if helper_user_id:
        # The helper stays signed in as themself; the new member signs in later with their own ID + PIN.
        return jsonify({
            "user_id": user_id, "private_code": private_code, "token": None, "assisted": True,
            "account_id": account_id, "zodiac": zodiac_row, "redirect": url_for("register"),
            # The hand-over screen (2026-12-26): the new member's Public ID, and whether a referrer was recorded.
            "public_id": public_id_12, "referred": referrer_user_id is not None,
        }), 201

    session["user_id"] = user_id
    app_token = None
    if data.get("client") == "app":
        tconn = get_db()
        pin_hash = tconn.execute("SELECT pin_hash FROM users WHERE id = ?", (user_id,)).fetchone()["pin_hash"]
        tconn.close()
        app_token = _issue_app_token(user_id, pin_hash)
    return jsonify({
        "user_id": user_id,
        "private_code": private_code,
        "token": app_token,
        "account_id": account_id,
        "public_id": public_id_12,
        "referred": referrer_user_id is not None,
        "zodiac": zodiac_row,
        "kundali": kundali,
        "kundali_summary": kundali_summary,
        "elemental_balance": balance,
        "redirect": url_for("dashboard"),
    }), 201


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_password(password: str) -> str | None:
    """Returns an error message, or None if valid. Same rule set as the
    brief's own validatePassword() sample: 8+ chars, 1 capital, 1 special,
    1 digit -- checked here too, server-side, since client validation alone
    is never trustworthy."""
    if len(password) < 8:
        return "Password must be at least 8 characters"
    if not re.search(r"[A-Z]", password):
        return "Password must contain at least 1 capital letter"
    if not re.search(r"[!@#$%^&*()_+=\-]", password):
        return "Password must contain at least 1 special character"
    if not re.search(r"[0-9]", password):
        return "Password must contain at least 1 number"
    return None


@app.route("/api/user/zodiac/<int:user_id>")
@login_required
def api_user_zodiac(user_id):
    """Access rule: a member may only fetch their own full chart -- any other user_id
    is refused with 403."""
    if user_id != session["user_id"]:
        return jsonify({"error": "Forbidden"}), 403
    conn = get_db()
    row = conn.execute("SELECT * FROM user_zodiac WHERE user_id = ?", (user_id,)).fetchone()
    dob_row = conn.execute("SELECT dob, birth_time_known FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Not found"}), 404
    result = dict(row)
    result["birth_chart"] = json.loads(result["birth_chart"]) if result["birth_chart"] else None
    result["planetary_positions"] = json.loads(result["planetary_positions"]) if result["planetary_positions"] else None
    # Without a recorded birth time the rising sign came from 12:00 noon: not sent (owner 2026-12-26).
    time_known = bool(dob_row["birth_time_known"]) if dob_row else True
    result["birth_time_known"] = time_known
    if not time_known:
        result["ascendant_sign"] = None
    if result["birth_chart"] and dob_row:
        result["moon_based_analysis"] = kundali_analyser.analyse(dob_row["dob"], result["birth_chart"],
                                                                 birth_time_known=time_known)
    return jsonify(result)


@app.route("/api/me/kundali")
@login_required
def api_me_kundali():
    """The signed-in member's own Moon-based Vedic chart + analysis (kundali_analyser) -- the phone
    app's Kundali screen. Same data as /api/user/zodiac/<id>'s moon_based_analysis, without the
    app needing (or ever seeing) a numeric user id."""
    conn = get_db()
    row = conn.execute("SELECT birth_chart FROM user_zodiac WHERE user_id = ?", (session["user_id"],)).fetchone()
    dob_row = conn.execute("SELECT dob, birth_time_known FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    conn.close()
    if not row or not row["birth_chart"] or not dob_row:
        return jsonify({"error": "No birth chart"}), 404
    return jsonify(kundali_analyser.analyse(dob_row["dob"], json.loads(row["birth_chart"]),
                                            birth_time_known=bool(dob_row["birth_time_known"])))


@app.route("/api/user/kundali/summary/<int:user_id>")
@login_required
def api_user_kundali_summary(user_id):
    """Access rule: a member may only fetch their own chart summary -- any other
    user_id is refused with 403."""
    if user_id != session["user_id"]:
        return jsonify({"error": "Forbidden"}), 403
    conn = get_db()
    row = conn.execute(
        "SELECT sun_sign, sun_element, moon_sign, moon_nakshatra, ascendant_sign, kundali_summary "
        "FROM user_zodiac WHERE user_id = ?", (user_id,),
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Not found"}), 404
    return jsonify(dict(row))


@app.route("/api/location/elements/<path:location_id>")
def api_location_elements(location_id):
    location_type = request.args.get("type", "country")
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM location_elements WHERE location_id = ? AND location_type = ?",
        (location_id, location_type),
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "No data yet for this location", "location_id": location_id, "location_type": location_type}), 404
    return jsonify(elemental_core.location_elements_row_to_dict(row))


@app.route("/api/global/elements")
def api_global_elements():
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM location_elements WHERE location_id = 'EARTH' AND location_type = 'earth'"
    ).fetchone()
    all_locations = conn.execute(
        "SELECT * FROM location_elements ORDER BY location_type, total_users DESC"
    ).fetchall()
    conn.close()
    return jsonify({
        "earth": elemental_core.location_elements_row_to_dict(row) if row else None,
        "all_locations": [elemental_core.location_elements_row_to_dict(r) for r in all_locations],
    })


@app.route("/api/zodiac/signs")
def api_zodiac_signs():
    conn = get_db()
    rows = conn.execute("SELECT * FROM zodiac_signs ORDER BY id").fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d["nakshatras"] = json.loads(d["nakshatras"]) if d["nakshatras"] else []
        result.append(d)
    return jsonify(result)


@app.route("/api/zodiac/current")
def api_zodiac_current():
    today = dt.date.today()
    tropical = zodiac_core.get_zodiac_sign(today)
    return jsonify({"date": today.isoformat(), "sign": tropical["sign"], "element": tropical["element"]})


_AGE_CATEGORY_NAMES = {"A1": "Balak", "A2": "Yuvak", "A3": "Varishth", "A4": "Vridh"}


@app.route("/api/zodiac/preview")
def api_zodiac_preview():
    """Sun sign/element + age category for a birth date, before the account
    actually exists yet -- the registration wizard's Review step needs both
    for display, but only has the DOB at that point (no lat/lng/tob, so the
    full kundali computation isn't run here, just the same tropical sign
    calculation /api/auth/register itself uses)."""
    dob_param = request.args.get("dob", "")
    try:
        dob = dt.date.fromisoformat(dob_param)
    except ValueError:
        return jsonify({"error": "dob must be an ISO date (YYYY-MM-DD)"}), 400

    tropical = zodiac_core.get_zodiac_sign(dob)
    age_code = id_generator.age_code(dob)
    return jsonify({
        "sign": tropical["sign"],
        "element": tropical["element"],
        "age_code": age_code,
        "age_name": _AGE_CATEGORY_NAMES[age_code],
        "age_range": elemental_core.AGE_BAND_LABELS[age_code],
    })


@app.route("/api/lunar/phase")
def api_lunar_phase():
    return jsonify({
        "current": lunar_core.get_current_lunar_phase(),
        "upcoming": lunar_core.get_upcoming_lunar_events(),
    })


def resolve_master_json_path_if_present():
    """Same candidate list as scripts/import_india_villages.py's resolve_master_json_path(),
    but returns None instead of exiting -- this runs inside the request handler, not a
    one-shot script, so it must never call sys.exit()."""
    candidates = []
    env = os.environ.get("MASTER_JSON_PATH")
    if env:
        candidates.append(Path(env).expanduser())
    candidates += [
        Path("/data/Qumanity_Master.json"),
        Path(__file__).resolve().parent / "Qumanity_Master.json",
        Path("~/Desktop/0_Earth/Qumanity_Master.json").expanduser(),
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


@app.errorhandler(404)
def page_not_found(_err):
    """The site's own "page not found" page (UI/UX review, 27 Dec 2026) instead of Flask's bare
    text. /api/ paths keep answering JSON, as the app and the pages' scripts expect."""
    if request.path.startswith("/api/"):
        return jsonify({"error": "not_found"}), 404
    return render_template("not_found.html"), 404


@app.route("/healthz")
def healthz():
    """Unauthenticated health/boot-state check (2026-10-05 Railway boot-crash fix; extended
    2026-10-11 after production shipped with an empty DB -- see docs/india_location_fix.md's
    "Incident: 2026-10-11 Production DB Never Seeded" section) -- for Railway's own healthcheck
    and for an operator to confirm the DB is actually seeded without shell access to the Volume.
    Reports no user data beyond row counts. "degraded" (not "error") when the schema is fine but
    empty -- that's a seeding problem, not a crash, so this still returns 200."""
    db_path = os.environ.get("QM_DB_PATH", str(Path(__file__).resolve().parent / "qumanity_prototype.db"))
    db_exists = Path(db_path).exists()
    schema_ready = False
    user_count = village_count = posts_count = None
    if db_exists:
        try:
            conn = get_db()
            schema_ready = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone())
            if schema_ready:
                user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                village_count = conn.execute("SELECT COUNT(*) FROM india_villages").fetchone()[0]
                posts_count = conn.execute("SELECT COUNT(*) FROM board_posts").fetchone()[0]
            conn.close()
        except Exception as e:
            return jsonify({"status": "error", "error": str(e)}), 500

    master_json_present = False
    try:
        master_json_present = resolve_master_json_path_if_present() is not None
    except Exception:
        pass

    degraded = not db_exists or not schema_ready or not user_count or not village_count
    return jsonify({
        "status": "degraded" if degraded else "ok",
        "db_path": db_path,
        "db_exists": db_exists,
        "schema_ready": schema_ready,
        "user_count": user_count,
        "village_count": village_count,
        "posts_count": posts_count,
        "master_json_present": master_json_present,
        "boot_time": _BOOT_TIME,
    })


def _current_user_row(conn):
    return conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()


def _is_admin() -> bool:
    """No real role/admin system exists yet (prototype phase) — gated the
    same way QM_SECRET_KEY/QM_EARTH_ROOT are, via an env var of allowed
    Private IDs, until a real admin flag is built."""
    allowed = {pid.strip() for pid in os.environ.get("QM_ADMIN_PRIVATE_IDS", "").split(",") if pid.strip()}
    if not allowed:
        return False
    conn = get_db()
    user = _current_user_row(conn)
    conn.close()
    return bool(user and user["private_id_9digit"] in allowed)


def _is_admin_panel_user():
    """The Admin Panel's own gate (2026-10-18, extended 2026-10-18 for Q-Punch council scope).
    Additive to _is_admin(), never a replacement for it -- every OTHER existing admin check in
    this codebase (_is_admin() itself, the test-cycle panel, the member-export tool) keeps
    calling _is_admin() directly, unaffected by this change.

    Returns a scope descriptor, not a bool -- the panel now serves two different audiences with
    two different views of the same feed, and every route that gates on this needs to know which:

      - None: no panel access at all.
      - {"scope": "global"}: the Founder/Admin. The three existing sources (reports, ID
        recovery, member queries) stay global-only forever -- a general query or an ID-recovery
        request has no location to scope by (see docs/ADMIN_PANEL.md Section 1) -- plus every
        location's council queue.
      - {"scope": "location", "level": "village", "location_id": ...}: a CURRENTLY-serving
        village council head. Only their own village's council queue. Never the three global
        sources, under any condition.

    The location comes from village_council's current term (leadership_start <= today <=
    leadership_end) -- the same query qmail_core._current_council_recipients() and
    reports_core.is_holder_council() already use. There is no caching between requests: every
    call re-checks today's date against the term, so a head whose term just ended falls out of
    location scope on their very next request, not at some later refresh. Only village has real
    elected data today, so this is the only level that can ever produce a location scope."""
    if _is_admin():
        return {"scope": "global"}
    conn = get_db()
    try:
        user = _current_user_row(conn)
        if not user:
            return None
        today = dt.date.today().isoformat()
        row = conn.execute(
            """SELECT village_id FROM village_council
               WHERE leadership_start <= ? AND leadership_end >= ?
                 AND (male_head_user_id = ? OR female_head_user_id = ?)""",
            (today, today, user["id"], user["id"]),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return {"scope": "location", "level": "village", "location_id": row["village_id"]}


def _flatten_location_chain(location: dict) -> str:
    """A present/birth location dict -> a human-readable chain, most-specific first, e.g.
    "Rohini Sector 24, Bawana, Delhi" -- only the tiers the location actually has. Shared by the
    registration email (email_core.send_registration_notification) and the admin export CSV's
    Location column, so the two always describe a member's location the same way."""
    parts = []
    for tier in ("village", "tehsil", "district", "state", "zone", "country", "continent"):
        name = (location.get(tier) or {}).get("name")
        if name:
            parts.append(name)
    return ", ".join(parts)


# ---- Universal search (2026-12-03, Location Explorer plan step 1) ----
# One endpoint for the dashboard search icon, the /explore page and the Back Office Location
# Explorer (plan steps 2-4). search_core.py holds the derived place index and the ranking; this
# route only reads the query string and the signed-in member.


SEARCH_RATE_PER_SECOND = 10


@app.route("/api/search")
@login_required
def api_search():
    """GET /api/search?q=puri&kind=all|places|people&tab=all|global|public
    Optional: limit (rows per level, default 3; default 20 with level=), level=<one level>,
    offset=N (pages one level), exact=1 (only exact names, no folding: expands a
    "Puri, 11 villages" group row).

    Answer: {query, detected, read_as, groups: [{level, items, more}], people}. See search_core.py
    for the matching tiers, alternate names, "Puri, Orissa" qualifiers and the ordering.

    Detects what was typed first: a Location ID opens that one place, a 12-digit Public ID or a
    current Account ID returns that person through social_core.find_person() (hide_identity
    masking as everywhere else), and a bare 9-digit number is never looked up (Private ID) and is
    answered like a search that found nothing. Staff whose role covers the person's location also
    get the Account ID's chain (owner decision #7).

    Rate limit (2026-12-04, Search plan step 6): SEARCH_RATE_PER_SECOND searches per member per
    second, then 429 with Retry-After: 1. Typing in the dashboard box sends about 4 a second at
    most (220 ms debounce), so only a script hits this; it stops anyone walking the name or ID
    space quickly. Same in-memory limiter as the support routes (single gunicorn worker)."""
    if _rate_limited("search", str(session["user_id"]), max_calls=SEARCH_RATE_PER_SECOND, window_seconds=1.0):
        resp = jsonify({"error": "You are searching very fast. Wait a moment and try again.", "rate_limited": True})
        resp.status_code = 429
        resp.headers["Retry-After"] = "1"
        return resp
    try:
        limit = int(request.args["limit"]) if request.args.get("limit") else None
        offset = int(request.args.get("offset") or 0)
    except ValueError:
        return jsonify({"error": "limit and offset must be numbers"}), 400
    conn = get_db()
    try:
        search_core.ensure_index(conn)  # attaches the index; rebuilds in the background when stale
        if not search_core.index_ready(conn):
            return jsonify({"error": "Search is getting ready. Please try again in a minute.",
                            "warming_up": True}), 503
        social_core.ensure_tables(conn)
        viewer = _current_user_row(conn)
        result = search_core.search(
            conn, request.args.get("q", ""), viewer,
            kind=request.args.get("kind", "all"), tab=request.args.get("tab", "all"),
            limit=limit, level=request.args.get("level") or None,
            exact=request.args.get("exact") == "1", offset=offset,
        )
    finally:
        conn.close()
    # Places in the answer carry name_local in the searcher's language (localization Step 5).
    return jsonify(_with_local_names(result))


# ---- /explore/<Location ID> (2026-12-04, Search plan step 2) ----
# Any signed-in member can open any place read-only: its Collective Board, its level chain and its
# statistics. Board privacy and the read-only flags live in explore_core.py.

@app.route("/explore")
@login_required
def explore_home():
    """No place named: open the viewer's own village (or the deepest level they have)."""
    conn = get_db()
    try:
        viewer = _current_user_row(conn)
    finally:
        conn.close()
    loc = json.loads(viewer["present_location_json"] or "{}")
    for level in board_core.LEVELS[:-1]:
        node = loc.get(level) or {}
        if node.get("id"):
            return redirect(url_for("explore_page", location_id=node["id"]))
    return redirect(url_for("explore_page", location_id="EARTH"))


@app.route("/explore/<path:location_id>")
@login_required
def explore_page(location_id):
    """The page shell. The place itself is loaded by static/js/explore.js from /api/explore/<id>,
    so the page still opens while the search index is warming up after a deploy."""
    conn = get_db()
    try:
        search_core.ensure_index(conn)
        place = explore_core.place_for(conn, location_id) if search_core.index_ready(conn) else None
    finally:
        conn.close()
    embed = request.args.get("embed") == "1"  # inside the Back Office Location Explorer's pane
    # view=1: the dashboard's view mode (places_i_view.js). A subscription opens one place only
    # (owner, 29 Dec 2026), so that pane hides the breadcrumb, the Public/Global switch and the
    # level tiles, which would suggest the places above and below are open too.
    one_place = embed and request.args.get("view") == "1"
    if place and place["id"] != location_id:
        # e.g. typed lower-case
        extra = {"embed": 1, "view": 1} if one_place else ({"embed": 1} if embed else {})
        return redirect(url_for("explore_page", location_id=place["id"], **extra))
    return render_template("explore.html", location_id=location_id,
                           place_name=place["name"] if place else location_id, embed=embed,
                           one_place=one_place)


def _explore_stats(conn, place):
    """The place's member statistics, by PRESENT location (the people who live there), with the
    same <5 rule as everywhere else. /api/home/stats can't serve this: it only knows the homepage's
    four birth-location scopes (India, Sub-continent, Asia, Earth)."""
    if place["level"] == "earth":
        rows = conn.execute(
            """SELECT u.gender, u.dob, z.sun_sign, z.sun_element
               FROM users u JOIN user_zodiac z ON z.user_id = u.id
               WHERE u.is_demo = 0 AND u.is_removed = 0"""
        ).fetchall()
        stats = _suppress_registered_user_stats(elemental_core.registered_user_stats_from_rows(rows))
    else:
        stats = _location_stats_payload(conn, place["level"], place["id"], "present")
    keep = ("total_humans", "gender", "age_bands", "elements", "karma_total")
    return {k: stats[k] for k in keep if k in stats}


@app.route("/api/explore/<path:location_id>")
@login_required
@_board_error
def api_explore(location_id):
    """{place, breadcrumb, tab, resident, board, stats} for one Location ID. Read-only for
    everyone: every can_post/can_vote/can_comment flag is False. A visitor (not living there)
    sees hidden members as "Private member" and member counts of 1-4 as "<5"."""
    conn, viewer, viewer_loc = _board_user()
    try:
        search_core.ensure_index(conn)
        if not search_core.index_ready(conn):
            return jsonify({"error": "Places are still loading. Please try again in a minute.",
                            "warming_up": True}), 503
        place = explore_core.place_for(conn, location_id)
        if not place:
            return jsonify({"error": "No place has the Location ID " + location_id}), 404
        resident = explore_core.is_resident(viewer_loc, place)
        staff = _explore_staff(conn, viewer, place)
        # Who may read this Board (owner, 28 Dec 2026, location_access_core): residents, heritage,
        # a live watch, or staff whose role covers the place. Statistics stay open to everyone.
        is_staff = _is_admin() or bool(staff and staff.get("role"))
        access = location_access_core.access_for(conn, viewer, place, is_staff=is_staff)
        board = explore_core.read_only_board(conn, viewer, place, resident) if location_access_core.can_read(access) else None
        stats = _explore_stats(conn, place)
        summary = explore_core.place_summary(conn, place, resident)
        locked = None
        if board is None:
            locked = explore_core.locked_teaser(conn, place)
            locked["wallet"] = wallet_core.wallet_balance(conn, "user", str(viewer["id"]))
            locked["watching"] = len(location_access_core.my_watches(conn, viewer["id"]))
            locked["max_places"] = location_access_core.MAX_ACTIVE
            locked["is_minor"] = minor_core.is_minor(viewer)
        rating = None
        if place["level"] in location_rating_core.RATEABLE_LEVELS:
            rating = dict(location_rating_core.score_for(conn, place["id"]),
                          me=location_rating_core.rate_status(conn, viewer, place, access))
        perception = _explore_perception(conn, place, viewer["id"])
        if perception and perception.get("can_vote") and not (access.get("mode") == "none" and access.get("ended")):
            # Owner, 29 Dec 2026: rating and Perception only from a subscriber, once the subscription ends.
            perception["can_vote"] = False
            perception["vote_reason"] = "watching" if access.get("mode") == "watch" else "subscribe_first"
        if board is not None:
            announcements_core.ensure_tables(conn)
            notices = announcements_core.list_for_location(conn, viewer["id"], place["level"], place["id"], limit=5)
        else:
            notices = []
        if access["mode"] == "watch":
            access["watching"] = len(location_access_core.my_watches(conn, viewer["id"]))
        if access.get("busy"):
            busy_place = explore_core.place_for(conn, access["busy"]["id"])
            access["busy"] = dict(access["busy"], name=busy_place["name"] if busy_place else access["busy"]["id"])
    finally:
        conn.close()
    # The place page says only "by birth" or "by family", never which relative.
    access_out = dict(access, via=None if not access["via"] else ("birth" if access["via"] == "self" else "family"))
    return jsonify(_with_local_names({
        "access": access_out,
        "locked": locked,
        "rating": rating,
        "perception": perception,
        "summary": summary,
        "place": {"id": place["id"], "level": place["level"], "name": place["name"],
                  "label": board_core.LEVEL_LABEL[place["level"]]},
        "breadcrumb": explore_core.breadcrumb(place),
        "tab": explore_core.tab_of(place["level"]),
        "resident": resident,
        "board": board,
        "stats": stats,
        "staff": staff,
        "notices": [{"id": n["id"], "title": n["title"], "body": n["body"], "at": n["created_at"]} for n in notices],
    }))


# ---- Watching another place for Qoins, heritage places, Community Rating (owner, 28 Dec 2026) ----
# Rules and prices live in location_access_core.py and location_rating_core.py.

def _place_or_404(conn, location_id):
    search_core.ensure_index(conn)
    if not search_core.index_ready(conn):
        raise ValueError("Places are still loading. Please try again in a minute.")
    place = explore_core.place_for(conn, location_id)
    if not place:
        raise LookupError("No place has the Location ID " + location_id)
    return place


@app.route("/api/watch", methods=["POST"])
@login_required
def api_watch():
    """POST {location_id, days: 1|7|30, idem_key} -- pay Qoins to read that place's Board.
    400 {error, error_code: watch.err.<code>} when refused; 403 for a member under 18 without an
    approved spend request (error_code minor.spend, with the amount and purpose to ask for)."""
    data = request.get_json(silent=True) or {}
    conn, viewer, _ = _board_user()
    try:
        try:
            place = _place_or_404(conn, str(data.get("location_id") or ""))
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e), "warming_up": True}), 503
        try:
            row = location_access_core.watch(conn, viewer, place, data.get("days"), data.get("idem_key"))
        except location_access_core.WatchError as e:
            return jsonify({"error": str(e), "error_code": "watch.err." + e.code}), 400
        except minor_core.MinorNotAllowed as e:
            plans = location_access_core.plans_for(viewer, place, location_access_core.birth_countries(conn, viewer)) or {"plans": []}
            days = int(data.get("days") or 0)
            amount = next((p["qoins"] for p in plans["plans"] if p["days"] == days), None)
            return jsonify({"error": str(e), "error_code": "minor.spend", "amount": amount,
                            "purpose": f"watch:{place['id']}:{days}"}), 403
        out = {"location_id": row["location_id"], "level": row["level"], "days": row["days"], "qoins": row["qoins"],
               "ends_at": location_access_core.watch_end(conn, viewer["id"], place["id"]),
               "wallet": wallet_core.wallet_balance(conn, "user", str(viewer["id"]))}
    finally:
        conn.close()
    return jsonify(out), 201


@app.route("/api/watch/mine")
@login_required
def api_watch_mine():
    """{watching: [{id, level, name, ends_at, days_left}], heritage: [{id, level, name, via}],
    feedback: the rating/Perception owed for the last ended watch or null, max_places}
    for the dashboard's "Places I can view" lists. Only the member's own data."""
    conn, viewer, _ = _board_user()
    try:
        search_core.ensure_index(conn)
        ready = search_core.index_ready(conn)
        watching = location_access_core.my_watches(conn, viewer["id"])
        for w in watching:
            place = explore_core.place_for(conn, w["id"]) if ready else None
            w["name"] = place["name"] if place else w["id"]
        heritage = []   # owner, 29 Dec 2026: birthplaces are no longer free; they are subscribed like any place
        feedback = location_access_core.feedback_due(conn, viewer) if ready else None
    finally:
        conn.close()
    return jsonify(_with_local_names({"watching": watching, "heritage": heritage, "feedback": feedback,
                                      "max_places": location_access_core.MAX_ACTIVE}))


@app.route("/api/places/<path:location_id>/rating", methods=["GET", "POST"])
@login_required
def api_place_rating(location_id):
    """GET: the Community Rating box {score, raters, bars, shown, me}. POST {stars: 1-5}: rate as an
    outsider with heritage or a live watch (location_rating_core has the rules)."""
    conn, viewer, _ = _board_user()
    try:
        try:
            place = _place_or_404(conn, location_id)
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e), "warming_up": True}), 503
        if place["level"] not in location_rating_core.RATEABLE_LEVELS:
            return jsonify({"error": location_rating_core.REASON_TEXT["level"], "error_code": "rating.err.level"}), 400
        staff = _explore_staff(conn, viewer, place)
        access = location_access_core.access_for(conn, viewer, place,
                                                 is_staff=_is_admin() or bool(staff and staff.get("role")))
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            try:
                location_rating_core.rate(conn, viewer, place, access, data.get("stars"))
            except location_rating_core.RatingError as e:
                return jsonify({"error": str(e), "error_code": "rating.err." + e.code}), 400
        out = dict(location_rating_core.score_for(conn, place["id"]),
                   me=location_rating_core.rate_status(conn, viewer, place, access),
                   feedback=location_access_core.feedback_due(conn, viewer))
    finally:
        conn.close()
    return jsonify(out)


# ---- Staff actions on a visited board (2026-12-04, Search plan step 5, owner decision #8) ----
# A Mentor anywhere, a Manager inside their area, and a council member inside their council's area
# (only during their own sign's month) may return a post to its author, hide a comment, publish an
# official notice and message the place's council. Every action is written to staff_actions.
# None of these routes can post to the board as a member or cast a vote.

def _explore_staff(conn, viewer, place):
    """The "staff" block of /api/explore: None for a member with no staff role, so the page shows
    no staff tools at all."""
    scope = explore_core.staff_scope(conn, viewer, place)
    if not scope["can_act"] and not scope["reason"]:
        return None
    out = dict(scope, role_label=explore_core.STAFF_ROLE_LABEL.get(scope["role"]))
    if scope["can_act"]:
        out["council"] = explore_core.council_heads(conn, place, viewer["id"])
    return out


def _explore_staff_place(location_id):
    """(conn, viewer, place, scope) for a staff action, or raises the error the route returns."""
    conn, viewer, _ = _board_user()
    search_core.ensure_index(conn)
    if not search_core.index_ready(conn):
        conn.close()
        raise ValueError("Places are still loading. Please try again in a minute.")
    place = explore_core.place_for(conn, location_id)
    if not place:
        conn.close()
        raise LookupError("No place has the Location ID " + location_id)
    scope = explore_core.staff_scope(conn, viewer, place)
    if not scope["can_act"]:
        conn.close()
        raise PermissionError(scope["reason"] or "Only Mentors, Managers and council members can do this.")
    return conn, viewer, place, scope


@app.route("/api/explore/<path:location_id>/moderate/post", methods=["POST"])
@login_required
@_board_error
def api_explore_return_post(location_id):
    """Return a post to its author: it leaves the board and shows in the author's returned posts
    with the reason."""
    data = request.get_json(silent=True) or {}
    conn, viewer, place, scope = _explore_staff_place(location_id)
    try:
        post_id = int(data.get("post_id") or 0)
        reason = (data.get("reason") or "").strip()
        before = board_core.staff_return_post(conn, post_id, place["id"], place["level"], viewer["id"], reason)
        staff_core.log_action(conn, viewer["id"], scope["role"], "return_post", "board_post", post_id,
                              location_id=place["id"],
                              before={"status": before["status"], "score": before["score"], "author_id": before["author_id"],
                                      "title": before.get("title"), "content": before["content"]},
                              after={"status": "returned_to_author"}, note=reason)
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/explore/<path:location_id>/moderate/comment", methods=["POST"])
@login_required
@_board_error
def api_explore_hide_comment(location_id):
    data = request.get_json(silent=True) or {}
    conn, viewer, place, scope = _explore_staff_place(location_id)
    try:
        comment_id = int(data.get("comment_id") or 0)
        reason = (data.get("reason") or "").strip()
        before = board_core.staff_hide_comment(conn, comment_id, place["id"], place["level"], viewer["id"], reason)
        staff_core.log_action(conn, viewer["id"], scope["role"], "hide_comment", "board_comment", comment_id,
                              target_ref=f"post {before['post_id']}", location_id=place["id"],
                              before=before, after={"hidden": True}, note=reason)
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/explore/<path:location_id>/notice", methods=["POST"])
@login_required
@_board_error
def api_explore_notice(location_id):
    """An official notice: an announcement for the place, shown to its residents in their
    dashboard (pinned atop the board, header bell) and on this page to every visitor."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()[:120]
    body = (data.get("body") or "").strip()
    if not 5 <= len(body) <= 4000:
        raise ValueError("Write a notice of 5 to 4000 characters")
    conn, viewer, place, scope = _explore_staff_place(location_id)
    try:
        announcements_core.ensure_tables(conn)
        notice_id = announcements_core.create(conn, viewer["id"], place["id"], place["level"], title, body)
        staff_core.log_action(conn, viewer["id"], scope["role"], "publish_notice", "announcement", notice_id,
                              location_id=place["id"], after={"title": title, "body": body})
    finally:
        conn.close()
    return jsonify({"ok": True, "id": notice_id})


@app.route("/api/explore/<path:location_id>/message-council", methods=["POST"])
@login_required
@_board_error
def api_explore_message_council(location_id):
    """A note to the place's council (Nayak/Nayika). It lands in that place's council inbox, the
    same queue a Qmail to the council's address lands in."""
    data = request.get_json(silent=True) or {}
    conn, viewer, place, scope = _explore_staff_place(location_id)
    try:
        msg_id = explore_core.message_council(conn, place, viewer["id"], data.get("subject"), data.get("body"))
        staff_core.log_action(conn, viewer["id"], scope["role"], "message_council", "council_message", msg_id,
                              location_id=place["id"],
                              after={"subject": (data.get("subject") or "").strip()[:150], "body": (data.get("body") or "").strip()})
    finally:
        conn.close()
    return jsonify({"ok": True, "id": msg_id})


# ---- Admin member export (2026-10-18) ----
# Every successful call -- JSON preview or CSV download -- is logged to admin_export_log (who,
# when, filters, row count): a bulk export of every real member's Private ID is at least as
# sensitive as the single-ID reveal recovery_core.reveal_private_code already logs, so it gets
# the same accountability. Never includes pin_hash. Demo and retired accounts are excluded, same
# as every other member-facing list in this app -- this tool is for finding a real member to help
# with their own ID recovery, not for auditing demo data.

_ADMIN_EXPORT_PERIODS = ("24h", "7d", "30d", "ytd", "all")


def _admin_export_since(period: str, now: dt.datetime) -> dt.datetime | None:
    """None means "all time" -- no lower bound. Every other period is a cutoff relative to `now`."""
    if period == "24h":
        return now - dt.timedelta(hours=24)
    if period == "7d":
        return now - dt.timedelta(days=7)
    if period == "30d":
        return now - dt.timedelta(days=30)
    if period == "ytd":
        return now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return None


def _admin_users_export_rows(conn, level: str | None, location_id: str | None, period: str):
    """Shared query behind both the JSON and .csv admin export routes. `level=None` (or "earth")
    means every real member, no location filter -- matching how /api/earth/stats has no location
    parameter at all. SQLite's CURRENT_TIMESTAMP (users.created_at's default) formats as
    "YYYY-MM-DD HH:MM:SS", not ISO-with-T, so the threshold below is formatted to match it
    exactly -- a plain .isoformat() string would not compare correctly against it."""
    where = ["is_demo = 0", "is_removed = 0"]
    params: list = []
    if level and level != "earth":
        if level not in _LOCATION_STATS_LEVELS:
            raise ValueError("Unknown level: " + level)
        if not location_id:
            raise ValueError("location_id is required when level is not earth")
        where.append("json_extract(present_location_json, ?) = ?")
        params.extend(["$." + level + ".id", location_id])

    since = _admin_export_since(period, dt.datetime.now(dt.timezone.utc))
    if since is not None:
        where.append("created_at >= ?")
        params.append(since.strftime("%Y-%m-%d %H:%M:%S"))

    query = (
        "SELECT id, private_id_9digit, account_id, name, present_location_json, created_at "
        f"FROM users WHERE {' AND '.join(where)} ORDER BY created_at DESC"
    )
    return conn.execute(query, params).fetchall()


def _log_admin_export(conn, admin_user_id: int, level: str | None, location_id: str | None, period: str, row_count: int, fmt: str) -> None:
    conn.execute(
        "INSERT INTO admin_export_log (admin_user_id, exported_at, level, location_id, period, row_count, format) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (admin_user_id, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), level, location_id, period, row_count, fmt),
    )
    conn.commit()


def _admin_export_params():
    """?level=<level|earth>&location_id=<id>&period=24h|7d|30d|ytd|all -- shared parsing for both
    export routes. Raises ValueError on a bad level/period, caught by each route the same way."""
    level = request.args.get("level", "earth")
    location_id = request.args.get("location_id") or None
    period = request.args.get("period", "7d")
    if period not in _ADMIN_EXPORT_PERIODS:
        raise ValueError("Unknown period: " + period)
    return level, location_id, period


@app.route("/api/admin/users/export")
@login_required
def api_admin_users_export():
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    try:
        level, location_id, period = _admin_export_params()
        conn = get_db()
        rows = _admin_users_export_rows(conn, level, location_id, period)
        members = [
            {
                "id": r["id"],
                "private_id": r["private_id_9digit"],
                "account_id": r["account_id"],
                "name": r["name"],
                "location": _flatten_location_chain(json.loads(r["present_location_json"] or "{}")),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        _log_admin_export(conn, session["user_id"], level, location_id, period, len(members), "json")
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"members": members, "count": len(members)})


@app.route("/api/admin/users/export.csv")
@login_required
def api_admin_users_export_csv():
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    try:
        level, location_id, period = _admin_export_params()
        conn = get_db()
        rows = _admin_users_export_rows(conn, level, location_id, period)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(("id", "private_id", "account_id", "name", "location", "created_at"))
        for r in rows:
            writer.writerow((
                r["id"], r["private_id_9digit"], r["account_id"], r["name"],
                _flatten_location_chain(json.loads(r["present_location_json"] or "{}")), r["created_at"],
            ))
        _log_admin_export(conn, session["user_id"], level, location_id, period, len(rows), "csv")
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=qumanity_members_{level}_{period}.csv"},
    )


@app.route("/api/admin/notify-id-change", methods=["POST"])
@login_required
def api_admin_notify_id_change():
    """Bulk-notifies migrated users of their new DOB-based Private ID (2026-11-25). Reads
    id_migrations rows with notified_at IS NULL, so clicking the Admin Panel's "Notify Migrated
    Users" button more than once never re-emails anyone already successfully notified -- only a
    genuine failure or a no-channel user stays eligible for the next click.

    Email only. There is no SMS/WhatsApp integration anywhere in this codebase (confirmed by
    inspection), and Qmail cannot substitute for one here: qmail_core.py is explicitly
    internal-only ("no inbound or outbound internet mail delivery anywhere in this system") and
    only reachable by logging in -- exactly the thing a user who doesn't yet know their new ID
    can't do. A phone-only user with no email on file is reported back as its own `no_channel`
    count, not silently skipped nor sent a Qmail that would sit unread -- Admin can follow up with
    those manually (e.g. WhatsApp), the same way the original temple-event onboarding worked."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    user_ids = data.get("user_ids")
    send_to_all = bool(data.get("send_to_all_migrated"))
    if not send_to_all and not user_ids:
        return jsonify({"error": "Provide user_ids or send_to_all_migrated"}), 400

    conn = get_db()
    try:
        query = """SELECT im.id AS migration_id, im.user_id, im.new_private_id_9digit, u.name, u.email,
                          u.language, u.preferred_language
                   FROM id_migrations im JOIN users u ON u.id = im.user_id
                   WHERE im.notified_at IS NULL"""
        args: tuple = ()
        if not send_to_all:
            placeholders = ",".join("?" for _ in user_ids)
            query += f" AND im.user_id IN ({placeholders})"
            args = tuple(user_ids)
        rows = conn.execute(query, args).fetchall()

        emailed = failed = no_channel = 0
        for row in rows:
            if not row["email"]:
                no_channel += 1
                continue
            try:
                # In the member's own language (English, or their mother tongue if they chose it).
                sent = email_core.send_id_change_notification(row["email"], row["name"], row["new_private_id_9digit"],
                                                              lang=i18n_core.resolve_lang(row))
            except Exception as e:
                print(f"[notify_id_change] EMAIL_SEND_FAILED user_id={row['user_id']} error={e}")
                failed += 1
                continue
            if not sent:
                failed += 1  # SendGrid not configured -- counts as failed, never silently dropped
                continue
            conn.execute(
                "UPDATE id_migrations SET notified_at = ? WHERE id = ?",
                (dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), row["migration_id"]),
            )
            conn.commit()
            emailed += 1
    finally:
        conn.close()
    return jsonify({"emailed": emailed, "failed": failed, "no_channel": no_channel, "total": len(rows)})


# Database Viewer (2026-11-26): lets the Admin inspect the live database from inside the Admin
# Panel -- read-only, no Railway CLI or file download needed. Gated on _is_admin() directly (not
# _is_admin_panel_user(), which also admits a village council head) -- raw table contents are far
# more sensitive than the Admin Queue items that gate shares.
#
# `table` arrives as a query-string value chosen from a plain <select>/links, never typed free
# text by the page itself, but it is still untrusted input -- validated against the table names
# SQLite's own sqlite_master reports for THIS database before it is ever placed in a SQL string,
# so no caller-supplied identifier reaches a query. Every value (the page number, the LIMIT/OFFSET)
# still goes through `?` placeholders. No INSERT/UPDATE/DELETE anywhere on this path.
ADMIN_DB_VIEWER_ROWS_PER_PAGE = 50
ADMIN_DB_VIEWER_COLUMNS = {
    "users": ["id", "name", "public_id_12", "dob", "private_id_9digit", "dob_id_country_digit",
              "birth_location_json", "present_location_json", "is_demo"],
    "id_migrations": ["user_id", "old_private_id_9digit", "new_private_id_9digit", "migrated_at"],
}
# Friendlier header labels for picked columns (2026-12-02). Anything not listed shows its raw name.
ADMIN_DB_VIEWER_LABELS = {
    "public_id_12": "Public ID",
    "private_id_9digit": "Private ID",
}
# Hides test accounts from the users table unless the admin ticks "Show Demo/Test Users"
# (2026-12-02): anyone flagged is_demo = 1, plus anyone whose name contains the WHOLE word
# Demo, Test or QA Verify (case-insensitive). Whole-word on purpose, so a real "Demont" or
# "Tester" is never hidden. The name check runs as a SQLite function registered on the
# connection, so pagination and counts still happen in SQL.
_ADMIN_DB_VIEWER_TEST_NAME_RE = re.compile(r"\b(?:demo|test|qa\s+verify)\b", re.IGNORECASE)


def _admin_db_viewer_is_test_name(name):
    return 1 if name and _ADMIN_DB_VIEWER_TEST_NAME_RE.search(name) else 0


ADMIN_DB_VIEWER_REAL_USERS_SQL = "COALESCE(is_demo, 0) = 0 AND qm_is_test_name(name) = 0"


@app.route("/card/<public_id>")
def public_card_resolve(public_id):
    """What a scanned Q-Card's QR code actually opens -- PUBLIC, no login required (it has to be:
    the person scanning a found/lost card isn't signed in).

    Rewritten 2026-11-28 (second revision, same day as the route's own first version) per the
    Admin's explicit architecture decision: the QR now encodes users.public_id_12 (the PERMANENT,
    location-independent 12-digit Public ID, migrations/050) directly, not an opaque, revocable
    q_cards token -- "a user must have ONE permanent identity the whole world can search." This
    route's lookup changed to match: a plain `WHERE public_id_12 = ?`, not
    q_card_core.resolve_token()'s hash/status lookup (q_card_core.resolve_token() and the whole
    q_cards issuance/payment lifecycle are UNCHANGED and still used elsewhere -- only what the
    printed QR encodes, and what this route resolves it against, changed).

    The tradeoff this carries (flagged before building it, not glossed over): a permanent public
    identifier can never be revoked the way the old opaque token could if a card were lost. The
    actual login credential (private_id_9digit) still never appears here or anywhere
    scannable -- that boundary is unchanged and is the one that actually matters.

    No enumeration-safety distinction between "not found" and "found but removed" is needed here
    the way the old token lookup needed one: a Public ID is deliberately meant to be publicly
    searchable by design (unlike a bearer token, which needed to resist guessing), so the only
    real distinction left is valid-and-current vs. not."""
    conn = get_db()
    try:
        row = conn.execute(
            """SELECT u.id, u.name, u.gender, u.hide_identity, z.sun_sign FROM users u
               LEFT JOIN user_zodiac z ON z.user_id = u.id
               WHERE u.public_id_12 = ? AND u.is_removed = 0""",
            (public_id,),
        ).fetchone()
        # 2026-12-04 (Search plan step 3, owner decision #4): a hide_identity member's real name
        # is never shown here, signed in or not, unless the viewer is their own Family -- the same
        # rule as every other place a stranger can see them (social_core.display_identity).
        name = row["name"] if row else None
        if row and row["hide_identity"]:
            social_core.ensure_tables(conn)
            if not social_core.is_family_member(conn, row["id"], session.get("user_id")):
                name = "Private member"
    finally:
        conn.close()
    # Shows ONLY Name, Public ID (echoed back -- it's already the URL the person scanned, not a
    # new disclosure), Gender, Zodiac Sign, and valid/invalid status (2026-11-28, the Admin's own
    # explicit field list). Account ID was dropped from this page -- it was shown in an earlier
    # revision but isn't on the approved list. private_id_9digit is never selected above in the
    # first place, so there is no value for this route to accidentally pass through even if the
    # template were changed carelessly later.
    return render_template(
        "card_resolve.html", valid=bool(row), public_id=public_id,
        name=name,
        gender=row["gender"] if row else None,
        sun_sign=row["sun_sign"] if row else None,
    )


@app.route("/admin/database")
@login_required
def admin_database():
    if not _is_admin():
        return redirect(url_for("dashboard"))

    conn = get_db()
    try:
        tables = [
            r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            ).fetchall()
        ]

        table = request.args.get("table", "users")
        if table not in tables:
            table = "users" if "users" in tables else (tables[0] if tables else None)

        rows = columns = []
        total_rows = 0
        hidden_demo_rows = 0
        page = 1
        total_pages = 1
        show_demo = request.args.get("show_demo") == "1"
        where = ""
        if table == "users" and not show_demo:
            conn.create_function("qm_is_test_name", 1, _admin_db_viewer_is_test_name, deterministic=True)
            where = f" WHERE {ADMIN_DB_VIEWER_REAL_USERS_SQL}"
        if table:
            try:
                page = max(1, int(request.args.get("page", "1")))
            except ValueError:
                page = 1

            total_rows = conn.execute(f'SELECT COUNT(*) AS n FROM "{table}"{where}').fetchone()["n"]
            if where:
                all_rows = conn.execute(f'SELECT COUNT(*) AS n FROM "{table}"').fetchone()["n"]
                hidden_demo_rows = all_rows - total_rows
            total_pages = max(1, -(-total_rows // ADMIN_DB_VIEWER_ROWS_PER_PAGE))
            page = min(page, total_pages)
            offset = (page - 1) * ADMIN_DB_VIEWER_ROWS_PER_PAGE

            picked_columns = ADMIN_DB_VIEWER_COLUMNS.get(table)
            select_cols = ", ".join(f'"{c}"' for c in picked_columns) if picked_columns else "*"
            result = conn.execute(
                f'SELECT {select_cols} FROM "{table}"{where} ORDER BY rowid LIMIT ? OFFSET ?',
                (ADMIN_DB_VIEWER_ROWS_PER_PAGE, offset),
            ).fetchall()
            columns = picked_columns or (list(result[0].keys()) if result else [])
            rows = [[row[c] for c in columns] for row in result]
    finally:
        conn.close()

    return render_template(
        "admin_database.html", tables=tables, table=table, columns=columns, rows=rows,
        page=page, total_pages=total_pages, total_rows=total_rows,
        rows_per_page=ADMIN_DB_VIEWER_ROWS_PER_PAGE,
        column_labels=[ADMIN_DB_VIEWER_LABELS.get(c, c) for c in columns],
        show_demo=show_demo, hidden_demo_rows=hidden_demo_rows,
    )


_ADMIN_Q_CARDS_SELECT = """
    SELECT u.id AS user_id, u.name, u.gender, u.dob, u.tob, u.account_id, u.public_id_12,
           u.birth_location_json, u.present_location_json,
           u.private_id_9digit AS current_private_id,
           z.sun_element, z.sun_sign, im.old_private_id_9digit,
           qc.card_display_id, qc.status, qc.payment_status, qc.delivered_at
    FROM users u
    LEFT JOIN user_zodiac z ON z.user_id = u.id
    LEFT JOIN id_migrations im ON im.user_id = u.id
    -- 2026-11-28: constrained to MAX(id), not a plain "ON qc.user_id = u.id" -- a user can now
    -- carry more than one q_cards row once admin_q_card_issue() regenerates via
    -- q_card_core.replace() (the OLD row stays, status -> 'replaced'; a NEW row is inserted). An
    -- unconstrained join would multiply this user's result row once per q_cards match, silently
    -- double-counting them in the table listing AND in admin_q_cards_combined()'s batch PDF
    -- (confirmed by a 3-page combined PDF for 2 real users in testing before this fix).
    LEFT JOIN q_cards qc ON qc.id = (SELECT MAX(id) FROM q_cards q2 WHERE q2.user_id = u.id)
"""


# QM_Q_CARDS_PENDING_DIR overrides this, same convention as folder_connector.QM_EARTH_ROOT --
# useful for testing (never writes into a real checkout's own directory by accident) and lets a
# real deployment point this at a persistent volume instead of the app container's own ephemeral
# filesystem, which the default below is NOT guaranteed to survive across a Railway redeploy. The
# Admin's own framing of this directory as "temporary" is accurate under the default: it is a
# best-effort fallback for printing NOW, not a durable archive -- the durable fix for a user whose
# card keeps landing here is still getting their real BORN_HERE folder resolvable (fixing
# birth_location_json, or confirming QM_EARTH_ROOT itself points at the real persistent volume).
QM_Q_CARDS_PENDING_DIR = Path(os.environ.get("QM_Q_CARDS_PENDING_DIR") or (Path(__file__).resolve().parent / "q_cards_pending"))


def _admin_q_card_pending_path(row) -> Path:
    """Fallback save location (2026-11-28) for a user whose real BORN_HERE folder can't be
    resolved or created at all -- see admin_q_card_issue()'s own docstring. Deliberately a plain
    project-root directory, entirely separate from the 0_Earth geographic tree (never touches
    folder_connector's resolution logic), so it needs no permission beyond this feature's own."""
    return QM_Q_CARDS_PENDING_DIR / f"user_{row['user_id']}.pdf"


def _admin_q_card_pdf_path(row) -> Path | None:
    """Where THIS user's q_card.pdf actually is on disk right now, if one was ever issued and
    saved -- never a regeneration of the PDF ITSELF from the stored row (issue_card() only ever
    persists the token's HASH, see q_card_core.py's own docstring), though admin_q_card_issue()
    can mint a fresh card (and fresh PDF) to replace it.

    Checks two locations, in order, and -- unlike most path-helpers in this module -- verifies
    existence itself before returning, since there are now two candidates to choose between:
      1. The real BORN_HERE folder, resolved by the OLD private_id_9digit
         (id_migrations.old_private_id_9digit) when this user was migrated to a DOB-based ID,
         falling back to their CURRENT private_id_9digit otherwise (see the 2026-11-26 DOB-ID
         migration note below for why).
      2. The q_cards_pending/ fallback (_admin_q_card_pending_path()), used when #1 couldn't be
         resolved or created at issuance time.

    folder_connector.create_user_folder() bakes the Private ID into the BORN_HERE directory name
    at registration time and never renames it -- the 2026-11-26 DOB-ID migration changed
    users.private_id_9digit in the database but never touched the filesystem, so every migrated
    user's actual folder on disk is still named after their PRE-migration id. Resolving by the
    current id alone would silently miss every migrated user's existing card."""
    folder_id = row["old_private_id_9digit"] or row["current_private_id"]
    if folder_id and row["sun_element"]:
        try:
            birth_location = json.loads(row["birth_location_json"] or "{}")
        except (TypeError, ValueError):
            birth_location = {}
        location_dir = folder_connector.resolve_location_dir(birth_location)
        if location_dir is not None:
            born_here_path = location_dir / "BORN_HERE" / row["sun_element"] / folder_id / "private_account" / "q_card.pdf"
            if born_here_path.exists():
                return born_here_path
    pending_path = _admin_q_card_pending_path(row)
    if pending_path.exists():
        return pending_path
    return None


def _admin_q_card_save_dir(row) -> Path | None:
    """Where to SAVE a newly-issued Q-Card PDF for a user who has never had one: whichever of
    their CURRENT or OLD BORN_HERE folder actually already exists on disk right now (current
    tried first, since scripts/rename_migrated_folders.py's Admin Panel button may already have
    moved it there). Returns None if neither exists -- this function itself never creates
    anything; see _admin_q_card_ensure_save_dir() for the auto-create fallback."""
    for candidate_id in (row["current_private_id"], row["old_private_id_9digit"]):
        if not candidate_id or not row["sun_element"]:
            continue
        try:
            birth_location = json.loads(row["birth_location_json"] or "{}")
        except (TypeError, ValueError):
            continue
        location_dir = folder_connector.resolve_location_dir(birth_location)
        if location_dir is None:
            continue
        user_dir = location_dir / "BORN_HERE" / row["sun_element"] / candidate_id
        if (user_dir / "private_account").exists():
            return user_dir
    return None


def _admin_q_card_ensure_save_dir(row) -> tuple[Path | None, bool]:
    """(directory, created). Tries _admin_q_card_save_dir() (an existing folder) first; if
    nothing exists, CREATES a fresh BORN_HERE folder at the user's CURRENT private_id_9digit.

    2026-11-28, explicit Admin authorization after User 24 (Rohit Mudgal, the Founder's own
    account) hit this exact wall in live production testing: "If the folder does not exist when
    the Admin clicks Issue Q-Card, CREATE the BORN_HERE folder automatically... Do not block the
    admin." This supersedes the earlier "never create, refuse instead" behavior for this one
    route specifically -- every other folder-touching code path in this project is unaffected.

    Mirrors folder_connector.register_user_folder()'s own BORN_HERE-half construction exactly
    (create_user_folder + save_user_profile + save_account_ids), so a retroactively-created
    folder looks the same as one built at real registration time, not a bare empty shell.

    Returns (None, False) only when even the birth location's CONTINENT-level folder can't be
    resolved at all (folder_connector.resolve_location_dir() returns None) -- e.g. no usable
    continent.id in birth_location_json, or that continent isn't on disk. That is a genuine data
    problem no amount of folder creation can route around, so it still refuses rather than
    inventing geography resolve_location_dir() itself would never fabricate."""
    existing = _admin_q_card_save_dir(row)
    if existing is not None:
        return existing, False

    if not row["current_private_id"] or not row["sun_element"]:
        return None, False
    try:
        birth_location = json.loads(row["birth_location_json"] or "{}")
    except (TypeError, ValueError):
        return None, False
    location_dir = folder_connector.resolve_location_dir(birth_location)
    if location_dir is None:
        return None, False

    user_dir = folder_connector.create_user_folder(
        location_dir, "BORN_HERE", row["sun_element"], row["current_private_id"]
    )
    try:
        present_location = json.loads(row["present_location_json"] or "{}")
    except (TypeError, ValueError):
        present_location = {}
    folder_connector.save_user_profile(user_dir, {
        "user_id": row["user_id"], "name": row["name"], "gender": row["gender"],
        "dob": row["dob"], "tob": row["tob"],
        "private_id": row["current_private_id"], "account_id": row["account_id"],
        "birth_location_path": id_generator.location_path_for(birth_location),
        "present_location_path": id_generator.location_path_for(present_location),
        "sun_sign": row["sun_sign"], "sun_element": row["sun_element"],
        "created_at": dt.datetime.utcnow().isoformat() + "Z",
    })
    if row["account_id"]:
        folder_connector.save_account_ids(user_dir, row["account_id"])
    print(
        f"[admin_q_card_issue] auto-created BORN_HERE folder for user_id={row['user_id']} "
        f"at {user_dir} (none existed under current or old private_id)"
    )
    return user_dir, True


# Real vs. Test/Demo classification (2026-11-28, broadened same day after live production
# testing): users.is_demo only flags the Rohini Sector 24 election pilot's 500 demo voters -- it
# was never meant to, and does not, cover the various QA/test fixture accounts created directly
# against is_demo=0 during this engagement's own testing. The FIRST version of this list
# (ClaudeQA/Voter/UITest/TutorialTest/Demo/Linked/UIFamily) was built from the LOCAL dev
# database's exact test-account names and missed production's actual QA accounts entirely
# ("QA Verify 20261109", "QA Verify Email", "QA Verify SendGrid", etc. -- confirmed via the
# Database Viewer against live production data). Broadened to generic substrings per the Admin's
# own instruction: "QA", "Demo", "Test", "Verify" -- which already subsumes the old specific
# markers (ClaudeQA contains "QA", UITest/TutorialTest contain "Test"), so those are dropped as
# redundant rather than kept alongside the broader ones.
_ADMIN_Q_CARDS_TEST_MARKERS = ("QA", "Verify", "Test", "Demo", "Voter", "Linked", "UIFamily")


def _admin_q_card_is_test_named(name: str) -> bool:
    name_lower = (name or "").lower()
    return any(marker.lower() in name_lower for marker in _ADMIN_Q_CARDS_TEST_MARKERS)


def _admin_q_cards_rows(conn, user_type: str) -> list[dict]:
    """Every is_demo=0 user's Q-Card status, filtered to user_type ('real' or 'test'). The 500
    is_demo=1 election-pilot voters are deliberately EXCLUDED from both tabs -- they use synthetic
    V-prefixed ids, never get a real Q-Card, and would be 500 unpaginated rows of noise on a page
    about printing physical cards for citizens. 'test' here means only the is_demo=0 QA/test-named
    accounts (see _admin_q_card_is_test_named)."""
    q_card_core.ensure_tables(conn)
    rows = conn.execute(_ADMIN_Q_CARDS_SELECT + " WHERE u.is_demo = 0 ORDER BY u.id").fetchall()
    cards = []
    for row in rows:
        is_test_named = _admin_q_card_is_test_named(row["name"])
        if user_type == "test" and not is_test_named:
            continue
        if user_type == "real" and is_test_named:
            continue
        pdf_path = _admin_q_card_pdf_path(row)
        cards.append({
            "user_id": row["user_id"], "name": row["name"],
            "current_private_id": row["current_private_id"],
            "card_display_id": row["card_display_id"], "status": row["status"],
            "payment_status": row["payment_status"], "delivered_at": row["delivered_at"],
            "has_pdf": bool(pdf_path and pdf_path.exists()),
            "card_issued": bool(row["card_display_id"]),
        })
    return cards


@app.route("/admin/q-cards")
@login_required
def admin_q_cards():
    """Renders the Q-Cards page shell only -- its own inline JS immediately calls
    admin_q_cards_data() on load (and again on every tab click) via fetch(), so there is no
    server-rendered table here to keep in sync with that JSON response. Split into "Real Users" /
    "Test & Demo Users" tabs (default: real) -- see _admin_q_cards_rows()'s docstring for exactly
    what each tab means. Admin-only, same gate as the Database Viewer."""
    if not _is_admin():
        return redirect(url_for("dashboard"))
    user_type = request.args.get("type", "real")
    if user_type not in ("real", "test"):
        user_type = "real"
    blank_states = sorted(q_card_blank.states().items(), key=lambda kv: kv[1])
    return render_template("admin_q_cards.html", user_type=user_type, blank_states=blank_states,
                           blank_langs=q_card_blank.CARD_LANG_NAMES, blank_max=q_card_blank.MAX_CARDS)


@app.route("/admin/q-cards/data")
@login_required
def admin_q_cards_data():
    """JSON twin of admin_q_cards(), for the page's own tab-switching fetch() -- no page reload."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    user_type = request.args.get("type", "real")
    if user_type not in ("real", "test"):
        user_type = "real"
    conn = get_db()
    try:
        cards = _admin_q_cards_rows(conn, user_type)
    finally:
        conn.close()
    return jsonify({
        "user_type": user_type, "cards": cards, "count": len(cards),
        "found": sum(1 for c in cards if c["has_pdf"]),
    })


def _admin_q_card_lookup(user_id):
    conn = get_db()
    try:
        return conn.execute(_ADMIN_Q_CARDS_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()
    finally:
        conn.close()


@app.route("/admin/q-cards/<int:user_id>/download")
@login_required
def admin_q_card_download(user_id):
    if not _is_admin():
        return redirect(url_for("dashboard"))
    row = _admin_q_card_lookup(user_id)
    if not row:
        return jsonify({"error": "User not found"}), 404
    pdf_path = _admin_q_card_pdf_path(row)
    if not pdf_path or not pdf_path.exists():
        return jsonify({"error": "No Q-Card PDF found on disk for this user"}), 404
    return send_file(pdf_path, mimetype="application/pdf", as_attachment=True,
                      download_name=f"q_card_{row['user_id']}.pdf")


@app.route("/admin/q-cards/<int:user_id>/view")
@login_required
def admin_q_card_view(user_id):
    """Same file as admin_q_card_download(), served inline (no Content-Disposition: attachment)
    so a browser opens it in the tab/new-tab it was linked from instead of forcing a save
    dialog -- the "View PDF" link (2026-11-28), distinct from "Download PDF"."""
    if not _is_admin():
        return redirect(url_for("dashboard"))
    row = _admin_q_card_lookup(user_id)
    if not row:
        return jsonify({"error": "User not found"}), 404
    pdf_path = _admin_q_card_pdf_path(row)
    if not pdf_path or not pdf_path.exists():
        return jsonify({"error": "No Q-Card PDF found on disk for this user"}), 404
    return send_file(pdf_path, mimetype="application/pdf", as_attachment=False)


def _admin_issue_or_regenerate_card_pdf(conn, row) -> tuple[bytes, str]:
    """Issues or REGENERATES a Q-Card for row["user_id"] and returns (pdf_bytes, saved_to) --
    the one shared implementation behind both admin_q_card_issue() (one user) and
    admin_q_cards_bulk_issue_and_combine() (every real user still missing a card), so the two can
    never drift apart. Rewritten 2026-11-28 (same day as the first version) after live production
    testing hit both blockers it previously had, with the Admin's explicit authorization to
    remove them:

    1. Folder resolution can fail HARDER than "doesn't exist yet" -- resolve_location_dir() can
       return None outright (e.g. User 24/Rohit Mudgal's own account: a non-standard
       birth_location_json shape meant even the continent-level folder couldn't be resolved).
       That used to refuse with 409. It no longer does: the PDF is always rendered in memory and
       always returned regardless of what happens on disk. Saving is now best-effort, tried in
       this order: (a) the real BORN_HERE folder, existing or auto-created (see
       _admin_q_card_ensure_save_dir()), (b) q_cards_pending/user_<id>.pdf at the project root --
       deliberately OUTSIDE the 0_Earth tree, so this fallback needs no folder-creation
       authorization of its own -- when (a) isn't possible at all.

    2. A second call used to refuse with 409 ("already exists"). It no longer does: re-issuing
       now calls q_card_core.replace() rather than issue_card() again -- replace() retires the
       OLD row (status -> 'replaced', revoked_at set) before minting a new one, so there is still
       only ever ONE live, scannable token per person. A bare second issue_card() call would
       instead leave two simultaneously-valid tokens able to authenticate as the same person,
       which is not what "regenerate" should mean."""
    user_id = row["user_id"]
    q_card_core.ensure_tables(conn)

    # Safety net, not the normal path: migrations/050 backfills every existing user and
    # api_auth_register() generates one for every new registration, so public_id_12 should never
    # actually be NULL here -- but a row inserted outside that path (a seed/test-fixture script,
    # same way this was actually discovered) would otherwise make the QR below encode the literal
    # string "None". Mint and persist one now rather than issue a broken card.
    public_id = row["public_id_12"]
    if not public_id:
        public_id = id_generator.generate_public_id_12(conn)
        conn.execute("UPDATE users SET public_id_12 = ? WHERE id = ?", (public_id, user_id))
        conn.commit()
        print(f"[admin_q_card_issue] user_id={user_id} had no public_id_12 -- generated {public_id} on the fly")

    # Targets the user's CURRENT card specifically (MAX(id)/ORDER BY id DESC, same reasoning as
    # _ADMIN_Q_CARDS_SELECT's own join) -- after a first regenerate, user_id now has TWO rows
    # ('replaced' + the live one); grabbing an arbitrary one here could hand an already-'replaced'
    # id to q_card_core.replace(), which refuses it outright.
    existing = conn.execute(
        "SELECT id FROM q_cards WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,)
    ).fetchone()
    if existing:
        card = q_card_core.replace(conn, existing["id"])
    else:
        card = q_card_core.issue_card(conn, user_id, free_reason=q_card_core.free_eligibility(conn, user_id))

    photo_bytes = profile_picture_core.get_profile_picture(conn, user_id, user_id)
    pdf_bytes = q_card_core.render_card_pdf(
        card["card_display_id"], public_id, row["name"],
        private_id=row["current_private_id"], gender=row["gender"], sun_sign=row["sun_sign"],
        photo_bytes=photo_bytes,
    )

    target_dir, _created = _admin_q_card_ensure_save_dir(row)
    if target_dir is not None:
        q_card_core.save_card_pdf(target_dir, pdf_bytes)
        saved_to = str(target_dir)
    else:
        QM_Q_CARDS_PENDING_DIR.mkdir(parents=True, exist_ok=True)
        _admin_q_card_pending_path(row).write_bytes(pdf_bytes)
        saved_to = str(_admin_q_card_pending_path(row)) + " (fallback -- real BORN_HERE folder unresolvable)"

    print(
        f"[admin_q_card_issue] triggered by user_id={session['user_id']} for target user_id={user_id} "
        f"card_display_id={card['card_display_id']} saved_to={saved_to}"
    )
    return pdf_bytes, saved_to


@app.route("/admin/q-cards/<int:user_id>/issue", methods=["POST"])
@login_required
def admin_q_card_issue(user_id):
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        row = conn.execute(_ADMIN_Q_CARDS_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()
        if not row:
            return jsonify({"error": "User not found"}), 404
        pdf_bytes, _saved_to = _admin_issue_or_regenerate_card_pdf(conn, row)
    finally:
        conn.close()
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf", as_attachment=True,
                      download_name=f"q_card_{user_id}.pdf")


@app.route("/admin/q-cards/combined.pdf")
@login_required
def admin_q_cards_combined():
    """Concatenates every REAL user's Q-Card PDF actually found on disk into one file for batch
    printing -- always 'real', regardless of which tab is open, since batch-printing a QA/test
    fixture's card would never make sense. Never regenerates a card -- see
    _admin_q_card_pdf_path()'s docstring."""
    if not _is_admin():
        return redirect(url_for("dashboard"))
    conn = get_db()
    try:
        rows = conn.execute(_ADMIN_Q_CARDS_SELECT + " WHERE u.is_demo = 0 ORDER BY u.id").fetchall()
    finally:
        conn.close()

    from pypdf import PdfWriter
    writer = PdfWriter()
    included = 0
    for row in rows:
        if _admin_q_card_is_test_named(row["name"]):
            continue
        pdf_path = _admin_q_card_pdf_path(row)
        if pdf_path and pdf_path.exists():
            writer.append(str(pdf_path))
            included += 1

    if included == 0:
        return jsonify({"error": "No Q-Card PDFs found on disk to combine"}), 404

    buf = io.BytesIO()
    writer.write(buf)
    buf.seek(0)
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name="q_cards_combined.pdf")


@app.route("/admin/q-cards/combined/issue-missing", methods=["POST"])
@login_required
def admin_q_cards_bulk_issue_and_combine():
    """"Download All Q-Cards" (2026-11-28 rewrite): unlike admin_q_cards_combined() above (GET,
    read-only, combines only what already has a saved PDF), this MUTATES -- for every real user
    who doesn't have one yet, it mints a Q-Card right now (via the same
    _admin_issue_or_regenerate_card_pdf() admin_q_card_issue() uses) before adding them to the
    combined file. POST, not GET, specifically because this is no longer a safe, repeatable,
    side-effect-free action -- the Admin Panel's own confirm() dialog is the only thing standing
    between a click and bulk-issuing real cards for however many users are still missing one."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        rows = conn.execute(_ADMIN_Q_CARDS_SELECT + " WHERE u.is_demo = 0 ORDER BY u.id").fetchall()
        from pypdf import PdfWriter
        writer = PdfWriter()
        included = issued = 0
        for row in rows:
            if _admin_q_card_is_test_named(row["name"]):
                continue
            pdf_path = _admin_q_card_pdf_path(row)
            if pdf_path and pdf_path.exists():
                writer.append(str(pdf_path))
                included += 1
                continue
            pdf_bytes, _saved_to = _admin_issue_or_regenerate_card_pdf(conn, row)
            writer.append(io.BytesIO(pdf_bytes))
            included += 1
            issued += 1
    finally:
        conn.close()

    if included == 0:
        return jsonify({"error": "No real users to include"}), 404

    print(
        f"[admin_q_cards_bulk_issue_and_combine] triggered by user_id={session['user_id']}: "
        f"{included} total included, {issued} newly issued"
    )
    buf = io.BytesIO()
    writer.write(buf)
    buf.seek(0)
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name="q_cards_combined.pdf")


@app.route("/api/admin/q-cards/blank.pdf")
def api_admin_q_cards_blank():
    """Blank Standard Q-Cards for one state's sign-up drive (card layout v8A, q_card_blank.py):
    ?state=<state id, e.g. ES.OR>&lang=<en|hi|or, default follows the state>&count=<1..1000, rounded
    up to whole A4 sheets of 10>. Every write-in box is empty and no member data or q_cards row is
    involved, but it stays Mentor (Admin) only like the other Q-Card tools, and every download is
    written to the staff audit log (a GET, so the POST-only audit hook doesn't see it)."""
    if not session.get("user_id"):
        return jsonify({"error": "Please sign in again"}), 401
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    state = (request.args.get("state") or "").strip().upper()
    if state not in q_card_blank.states():
        return jsonify({"error": "Choose a state for this batch of cards"}), 400
    lang = (request.args.get("lang") or "").strip().lower() or q_card_blank.default_lang(state)
    if lang not in q_card_blank.CARD_LANGS:
        return jsonify({"error": "Cards can't be printed in this language yet"}), 400
    try:
        count = int(request.args.get("count", q_card_blank.CARDS_PER_PAGE))
    except (TypeError, ValueError):
        count = 0
    if not 1 <= count <= q_card_blank.MAX_CARDS:
        return jsonify({"error": "Number of cards must be between 1 and 1000"}), 400
    try:
        pdf_bytes = q_card_blank.render_blank_sheet(state, lang, count)
    except RuntimeError:
        return jsonify({"error": "Hindi and Odia cards can't be printed on this server right now"}), 503
    pages = q_card_blank.pages_for(count)
    conn = get_db()
    try:
        uid = session["user_id"]
        staff_core.log_action(conn, uid, _actor_role(conn, uid), "download_blank_standard", "q_card",
                              location_id=state, after={"state": state, "lang": lang, "pages": pages,
                                                        "cards": pages * q_card_blank.CARDS_PER_PAGE})
    finally:
        conn.close()
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf", as_attachment=True,
                     download_name=f"qumanity_blank_q_cards_{state}_{lang}_{pages * q_card_blank.CARDS_PER_PAGE}.pdf")


@app.route("/api/admin/run-dob-migration", methods=["POST"])
@login_required
def api_admin_run_dob_migration():
    """Runs scripts/migrate_to_dob_ids.py's exact migration logic from inside the Admin Panel
    (2026-11-26), for an Admin who would rather not use the Railway Console. Calls
    migrate_to_dob_ids.run_migration() directly -- the same function the CLI's own main() calls --
    so this can never drift from the already-verified script.

    Idempotency: migrate_to_dob_ids.run_migration() itself is NOT safe to re-run (see its own
    docstring -- a second pass would re-migrate everyone again with different IDs), so a double
    click here must never reach it twice. Before calling it, this checks whether any non-demo,
    non-Admin user still has no dob_id_country_digit; if none do, it refuses outright rather than
    re-running. This is a courtesy guard for the button specifically -- the CLI has no equivalent
    check and still must only ever be run once by hand."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403

    admin_ids = {pid.strip() for pid in os.environ.get("QM_ADMIN_PRIVATE_IDS", "").split(",") if pid.strip()}
    conn = get_db()
    try:
        migrate_to_dob_ids._ensure_id_migrations_table(conn)

        placeholders = ",".join("?" for _ in admin_ids) if admin_ids else "NULL"
        remaining = conn.execute(
            f"SELECT COUNT(*) AS n FROM users WHERE is_demo = 0 AND dob_id_country_digit IS NULL "
            f"AND private_id_9digit NOT IN ({placeholders})",
            tuple(admin_ids),
        ).fetchone()["n"]
        if remaining == 0:
            return jsonify({
                "error": "Already migrated — every real user already has a dob_id_country_digit. Refusing to run again.",
            }), 409

        result = migrate_to_dob_ids.run_migration(conn, admin_ids)
    finally:
        conn.close()

    print(
        f"[admin_run_dob_migration] triggered by user_id={session['user_id']} at "
        f"{dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}: "
        f"migrated={result['migrated']} skipped_admin={result['skipped_admin']} "
        f"skipped_demo={result['skipped_demo']} skipped_bad_data={result['skipped_bad_data']}"
    )

    return jsonify({
        "migrated": result["migrated"],
        "skipped_admin": result["skipped_admin"],
        "skipped_demo": result["skipped_demo"],
        "skipped_bad_data": result["skipped_bad_data"],
    })


@app.route("/api/admin/rename-migrated-folders", methods=["POST"])
@login_required
def api_admin_rename_migrated_folders():
    """Runs scripts/rename_migrated_folders.py's exact rename logic from inside the Admin Panel
    (2026-11-26) -- added after the Railway Console turned out to have no python3 on this
    deployment. Calls rename_migrated_folders.run_rename() directly, the same function the CLI's
    own main() calls, so this can never drift from the already-verified script.

    Idempotency: checks pending_rename_count() first -- the number of id_migrations rows
    currently in the one actionable state (old folder exists, new one doesn't). If that's 0,
    there is nothing for run_rename() to do (everything is already renamed, conflicted, or
    unresolvable), so this refuses outright rather than re-running for no effect."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403

    conn = get_db()
    try:
        rename_migrated_folders._ensure_folder_renames_table(conn)

        pending = rename_migrated_folders.pending_rename_count(conn)
        if pending == 0:
            return jsonify({
                "error": "Nothing to rename — every migrated user's folder is already renamed, conflicted, or unresolvable.",
            }), 409

        result = rename_migrated_folders.run_rename(conn)
    finally:
        conn.close()

    skipped = result["skipped_conflict"] + result["skipped_missing"]
    print(
        f"[admin_rename_migrated_folders] triggered by user_id={session['user_id']} at "
        f"{dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}: "
        f"renamed={result['renamed']} already_done={result['already_done']} skipped={skipped}"
    )

    return jsonify({
        "renamed": result["renamed"],
        "already_done": result["already_done"],
        "skipped": skipped,
    })


# ---- Karma Qoins wallet API ----
# Visibility rule (2026-10-17): the NUMBER of Qoins a wallet holds is public. The total VALUE
# (balance_qoins, the sum of the Qoins' denominations) is private -- visible only to the wallet's own owner, a
# collective wallet's current council members, or an admin. A private-view caller gets the public
# qoin_count too (it's a strict superset of what they're entitled to); a public caller never gets
# balance_qoins at all -- not hidden client-side, simply never put in the response.

@app.route("/api/wallet/balance")
@login_required
def api_wallet_balance():
    conn = get_db()
    balance = wallet_core.wallet_balance(conn, "user", str(session["user_id"]))
    qoin_count = wallet_core.public_wallet_view(conn, "user", str(session["user_id"]))["qoin_count"]
    transactions = wallet_core.wallet_transactions(conn, "user", str(session["user_id"]))
    has_locked = wallet_core.has_locked_share(conn, session["user_id"])
    conn.close()
    return jsonify({"balance_qoins": balance, "qoin_count": qoin_count, "has_locked_share": has_locked, "transactions": transactions})


def _can_see_collective_wallet_value(conn, location_type, location_id) -> bool:
    """Private-view access to a COLLECTIVE wallet's rupee value: an admin, or (today) a village's
    own currently-serving council member -- reports_core.is_holder_council carries exactly this
    same "only village has real elected data yet" gap already established for Citizen Reports and
    announcements. No session at all (an anonymous caller) is never private-view."""
    if not session.get("user_id"):
        return False
    is_admin = _is_admin()
    if is_admin:
        return True
    import reports_core
    return reports_core.is_holder_council(conn, session["user_id"], location_type, location_id, is_admin)


@app.route("/api/wallet/balance/<location_type>/<path:location_id>")
def api_wallet_location_balance(location_type, location_id):
    if location_type not in wallet_core.LOCATION_TIERS:
        return jsonify({"error": "Unknown location_type: " + location_type}), 404
    conn = get_db()
    qoin_count = wallet_core.public_wallet_view(conn, location_type, location_id)["qoin_count"]
    if _can_see_collective_wallet_value(conn, location_type, location_id):
        balance = wallet_core.wallet_balance(conn, location_type, location_id)
        conn.close()
        return jsonify({"location_type": location_type, "location_id": location_id, "qoin_count": qoin_count, "balance_qoins": balance})
    conn.close()
    return jsonify({"location_type": location_type, "location_id": location_id, "qoin_count": qoin_count})



@app.route("/api/admin/ledger-check")
@login_required
def api_admin_ledger_check():
    """Admin only: runs the single-ledger check now (A0) and returns any wallet whose balance
    does not equal the Qoins it holds, plus the last nightly results."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        result = wallet_core.record_ledger_check(conn)
        recent = [dict(r) for r in conn.execute(
            "SELECT checked_at, wallets, mismatch_count FROM ledger_check_runs ORDER BY id DESC LIMIT 7")]
    finally:
        conn.close()
    return jsonify({**result, "recent": recent})

# ---- Village elections API: the member's own village (every village, owner rule 28 Dec 2026) ----

def _my_election_village(conn, user):
    """(village_id, state) for the signed-in member's own present village. state["mode"] is None
    when no election runs there this month."""
    village_id = election_core._present_village_id(user)
    return village_id, election_core.village_election_state(conn, village_id)


def _no_election_status(state):
    reason = election_core._state_reason(state)
    return {"cycle": None, "election_state": state,
            "eligibility": {"can_nominate": False, "nominate_reason": reason, "already_nominated": False,
                            "can_vote": False, "vote_reason": reason, "voted_genders": []},
            "guide": None, "weeks": [], "week": None}


@app.route("/api/election/status")
@login_required
def api_election_status():
    # Q-Punch cascade, Phase 3 (2026-11-16): ?level=tehsil&location_id=... for Tehsil-and-up --
    # omitted, or level=village, falls straight through to the original village-pilot response
    # below, byte-for-byte unchanged, so every existing caller of this route is unaffected.
    level = (request.args.get("level") or "village").strip().lower()
    if level != "village":
        location_id = request.args.get("location_id")
        if not location_id:
            return jsonify({"error": "location_id is required"}), 400
        conn = get_db()
        try:
            user = _current_user_row(conn)
            return jsonify(election_core.cascade_status(conn, level, location_id, user))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    conn = get_db()
    user = _current_user_row(conn)
    village_id, state = _my_election_village(conn, user)
    if not state["mode"]:
        conn.close()
        return jsonify(_no_election_status(state))
    cycle = election_core.current_cycle_for_village(conn, village_id)

    nomination_ok, nomination_reason = election_core.nomination_eligible(conn, user, cycle)
    voting_ok, voting_reason = election_core.voting_eligible(conn, user, cycle)
    already_nominated = bool(conn.execute(
        "SELECT 1 FROM election_candidates WHERE election_cycle_id = ? AND user_id = ?",
        (cycle["id"], user["id"]),
    ).fetchone())
    voted_genders = [r["gender"] for r in conn.execute(
        "SELECT gender FROM election_votes WHERE election_cycle_id = ? AND voter_user_id = ?",
        (cycle["id"], user["id"]),
    ).fetchall()]
    guide = election_core.member_guide(conn, user, cycle)
    weeks = election_core.election_weeks(cycle)
    conn.close()

    return jsonify({
        "cycle": {
            "zodiac_sign": cycle["zodiac_sign"], "element": cycle["element"], "year": cycle["year"],
            "status": cycle["status"],
            "nomination_start": cycle["nomination_start"], "nomination_end": cycle["nomination_end"],
            "voting_start": cycle["voting_start"], "voting_end": cycle["voting_end"],
        },
        "eligibility": {
            "can_nominate": nomination_ok and cycle["status"] == "nomination" and not already_nominated,
            "nominate_reason": "" if nomination_ok else nomination_reason,
            "already_nominated": already_nominated,
            "can_vote": voting_ok and cycle["status"] == "voting",
            "vote_reason": "" if voting_ok else voting_reason,
            "voted_genders": voted_genders,
        },
        "guide": guide, "weeks": weeks, "week": guide["week"], "election_state": state,
    })


@app.route("/api/election/candidates")
@login_required
def api_election_candidates():
    """Candidates (names, manifestos, karma) are only shown to members actually born under this
    cycle's sign -- everyone else gets `restricted: true` and no candidate data at all, not just a
    hidden button (Founder, 2026-10-04: "this election process... visible only to those members
    who are born with Sun-Sign Libra"). Winners, once decided, are a different thing entirely --
    council_roster() / /api/election/council is NOT sign-gated, so results stay visible to everyone
    via Q-Punch once the cycle closes."""
    level = (request.args.get("level") or "village").strip().lower()
    if level != "village":
        # Q-Punch cascade, Phase 3: no sign-gating equivalent exists for Tehsil+ in the approved
        # brief (there's no single "sign" a Tehsil+ cycle belongs to at all) -- every candidate
        # for every element is visible to any caller, grouped by element/gender.
        location_id = request.args.get("location_id")
        if not location_id:
            return jsonify({"error": "location_id is required"}), 400
        conn = get_db()
        try:
            cycle = election_core.current_cycle_for_location(conn, level, location_id)
            candidates = election_core.candidates_for_cycle_by_element(conn, cycle["id"])
            return jsonify({"restricted": False, **candidates})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    conn = get_db()
    user = _current_user_row(conn)
    village_id, state = _my_election_village(conn, user)
    if not state["mode"]:
        conn.close()
        return jsonify({"restricted": True, "no_election": True, "election_state": state, "male": [], "female": []})
    cycle = election_core.current_cycle_for_village(conn, village_id)
    zodiac = conn.execute("SELECT sun_sign FROM user_zodiac WHERE user_id = ?", (user["id"],)).fetchone()
    my_sign = zodiac["sun_sign"] if zodiac else None
    if my_sign != cycle["zodiac_sign"]:
        conn.close()
        return jsonify({"restricted": True, "your_sign": my_sign, "cycle_sign": cycle["zodiac_sign"], "male": [], "female": []})
    candidates = election_core.candidates_for_cycle(conn, cycle["id"])
    conn.close()
    candidates["restricted"] = False
    return jsonify(candidates)


@app.route("/api/election/nominate", methods=["POST"])
@login_required
def api_election_nominate():
    data = request.get_json(force=True) or {}
    # Q-Punch cascade, Phase 3: level/location_id default to the original village pilot, so an
    # existing caller that never sends them is unaffected -- see election_core.nominate()'s own
    # docstring on the level='village' fast path.
    level = (data.get("level") or "village").strip().lower()
    location_id = data.get("location_id")
    conn = get_db()
    user = _current_user_row(conn)
    try:
        election_core.nominate(
            conn, user,
            reason=data.get("reason") or "",
            why_vote=data.get("why_vote") or "",
            changes=data.get("changes") or "",
            past_work=data.get("past_work") or "",
            level=level, location_id=location_id,
        )
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify({"status": "submitted"})


@app.route("/api/election/vote", methods=["POST"])
@login_required
def api_election_vote():
    data = request.get_json(force=True) or {}
    # Q-Punch cascade, Phase 3: a head-approval ballot (Upper House, yes/no on one candidate) is a
    # structurally different vote from a council-seat ballot (Lower House, pick-one-of-N) -- see
    # election_core.py's own QPUNCH_SCHEMA comment on why they're not the same table. Dispatched
    # here by which shape the caller actually sent, rather than a third query param, since the two
    # payloads share no fields a client could get confused between.
    if "council_id" in data:
        conn = get_db()
        user = _current_user_row(conn)
        try:
            election_core.cast_head_approval_vote(conn, user, int(data["council_id"]), bool(data.get("approve")))
        except (ValueError, LookupError, PermissionError) as e:
            conn.close()
            return jsonify({"error": str(e)}), 400
        conn.close()
        return jsonify({"status": "voted"})

    gender = (data.get("gender") or "").strip().lower()
    level = (data.get("level") or "village").strip().lower()
    location_id = data.get("location_id")
    element = data.get("element")
    try:
        candidate_user_id = int(data.get("candidate_user_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "candidate_user_id is required"}), 400
    conn = get_db()
    user = _current_user_row(conn)
    try:
        election_core.cast_vote(conn, user, candidate_user_id, gender, level=level, location_id=location_id, element=element)
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify({"status": "voted"})


@app.route("/api/election/summary")
@login_required
def api_election_summary():
    conn = get_db()
    try:
        village_id, state = _my_election_village(conn, _current_user_row(conn))
        if not state["mode"]:
            return jsonify({"village_id": village_id, "state": state, "cycle_id": None})
        return jsonify(election_core.election_summary(conn, village_id))
    finally:
        conn.close()


@app.route("/api/admin/election/auto-nominate", methods=["POST"])
@login_required
def api_admin_election_auto_nominate():
    """Week 1 automation: randomly choose 3 eligible men and 3 eligible women of this month's sign.
    Demo accounts only (is_demo = 1, is_removed = 0); real members are never picked."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        village_id = (request.get_json(silent=True) or {}).get("village_id") or election_core.PILOT_VILLAGE_ID
        return jsonify({"picked": election_core.auto_nominate(conn, village_id)})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/admin/election/auto-vote", methods=["POST"])
@login_required
def api_admin_election_auto_vote():
    """Weeks 2-3 automation: eligible demo accounts of this month's sign who haven't voted vote at
    random, for demo candidates only. Real members are never voted for or on behalf of, and these
    simulated votes never unlock Qoins."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        turnout = float((request.get_json(silent=True) or {}).get("turnout", 1.0))
        village_id = (request.get_json(silent=True) or {}).get("village_id") or election_core.PILOT_VILLAGE_ID
        return jsonify({"cast": election_core.auto_vote(conn, village_id, turnout=turnout)})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/admin/election-test/tick", methods=["POST"])
@login_required
def api_admin_election_test_tick():
    """Body: {"simulate_date": "2027-04-15"} (optional) -- runs election_test_scheduler.daily_tick
    immediately, same manual-override shape as /api/admin/pipeline/tick. Without simulate_date
    this runs against the REAL current date -- on the real DB, only use this when you actually
    mean to; every test always passes simulate_date."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        result = election_test_scheduler.daily_tick(conn, simulate_date=data.get("simulate_date"))
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(result)


@app.route("/api/election/council")
def api_election_council():
    """Public, like the winners archive. ?village_id= picks the village; without it, a signed-in
    member gets their own village and a visitor the demo village."""
    conn = get_db()
    village_id = request.args.get("village_id")
    if not village_id and session.get("user_id"):
        user = _current_user_row(conn)
        village_id = election_core._present_village_id(user) if user else None
    village_id = village_id or election_core.PILOT_VILLAGE_ID
    roster = election_core.council_roster(conn, village_id)
    conn.close()
    return jsonify({"village_id": village_id, "council": roster})


@app.route("/api/admin/village-elections")
@login_required
def api_admin_village_elections():
    """Founder/Admin: every village whose elections have started (or are paused), plus the demo
    village. ?village_id= gives one village with its change log."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    conn = get_db()
    try:
        village_id = request.args.get("village_id")
        if village_id:
            return jsonify({**election_core.village_election_state(conn, village_id),
                            "log": election_core.village_election_log(conn, village_id)})
        return jsonify({"min": election_core.VILLAGE_ELECTION_MIN, "villages": election_core.village_election_list(conn)})
    finally:
        conn.close()


@app.route("/api/admin/village-elections/<village_id>", methods=["POST"])
@login_required
def api_admin_village_election_override(village_id):
    """Founder/Admin only -- never a Mentor or anyone else (owner rule, 28 Dec 2026).
    Body: {"action": "start" | "pause" | "resume", "note": "..."}."""
    if not _is_admin():
        return jsonify({"error": "Admin only"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        return jsonify(election_core.set_village_election_override(
            conn, village_id, (data.get("action") or "").strip().lower(), session["user_id"], data.get("note") or ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/village/<village_id>/winners-archive")
def api_village_winners_archive(village_id):
    """Q-Play Phase 3 (2026-11-30): the ticker's Winners stream -- always 24 entries (12 signs x
    Nayak + Nayika) for the trailing 12 months. Public, same visibility as /api/election/council
    above (council_roster() is not sign-gated -- results stay visible to everyone)."""
    conn = get_db()
    entries = election_core.council_roster_window(conn, village_id, months=12)
    conn.close()
    return jsonify({"village_id": village_id, "months": 12, "entries": entries})


@app.route("/api/qplay/<location_level>/<location_id>/payload")
@login_required
def api_qplay_payload(location_level, location_id):
    """Q-Play Phase 5 (2026-11-30): the ticker's combined payload. @login_required because the
    Announcements stream is filtered per-viewer (read state, zodiac/gender eligibility) -- unlike
    the standalone /api/village/<id>/winners-archive route above, there is no anonymous-safe
    version of this combined call. Spec named the route /api/qplay/<location_id>/payload with no
    level segment; added one, since every function this calls (council_roster_window is
    Village-only, announcements_core/qplay_core's own list_for_qplay()s) needs location_level to
    do anything -- a bare location_id can't tell village 'CS.DL.3.4.1A' apart from a tehsil or
    district sharing a similarly-shaped id."""
    conn, user, _loc = _board_user()
    payload = qplay_core.build_payload(conn, user["id"], location_level, location_id)
    conn.close()
    return jsonify(payload)


# ---- Upper House Sovereignty, Phase 5 (2026-11-16): the People's Vote -- a direct referendum the
# Upper House (a location's own general population) can call on any question. See
# election_core.py's own "Upper House Sovereignty" section for the full reasoning. ----

@app.route("/api/people-vote/initiate", methods=["POST"])
@login_required
def api_people_vote_initiate():
    data = request.get_json(force=True) or {}
    level = (data.get("level") or "").strip().lower()
    location_id = data.get("location_id")
    if not level or not location_id:
        return jsonify({"error": "level and location_id are required"}), 400
    conn = get_db()
    try:
        vote = election_core.initiate_people_vote(
            conn, level, location_id, data.get("title") or "", data.get("description") or "", session["user_id"],
        )
    except (ValueError, PermissionError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(vote), 201


@app.route("/api/people-vote/cast", methods=["POST"])
@login_required
def api_people_vote_cast():
    data = request.get_json(force=True) or {}
    try:
        vote_id = int(data.get("vote_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "vote_id is required"}), 400
    conn = get_db()
    try:
        election_core.cast_people_vote(conn, vote_id, session["user_id"], bool(data.get("in_favour")))
    except (ValueError, PermissionError, LookupError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"status": "voted"})


@app.route("/api/people-vote/status")
@login_required
def api_people_vote_status():
    level = (request.args.get("level") or "").strip().lower()
    location_id = request.args.get("location_id")
    if not level or not location_id:
        return jsonify({"error": "level and location_id are required"}), 400
    conn = get_db()
    try:
        user = _current_user_row(conn)
        # Computed unconditionally (not only when a vote exists) so the frontend can decide
        # whether to offer "Start a People's Vote" without guessing at eligibility first.
        is_upper_house = election_core._present_location_matches(user, level, location_id)
        row = conn.execute(
            "SELECT id FROM qpunch_people_votes WHERE location_id = ? AND level = ? ORDER BY id DESC LIMIT 1",
            (location_id, level),
        ).fetchone()
        if not row:
            return jsonify({"vote": None, "is_upper_house": is_upper_house})
        # Auto-resolves a vote whose window has passed but hasn't been tallied yet -- same
        # "compute live, persist once decided" pattern current_cycle_for_village()/
        # ensure_head_approval_current() already use elsewhere in this file.
        vote = election_core.tally_people_vote(conn, row["id"])
        already_voted = bool(conn.execute(
            "SELECT 1 FROM qpunch_people_vote_ballots WHERE vote_id = ? AND user_id = ?", (vote["id"], user["id"])
        ).fetchone())
        out = dict(vote)
        if out["status"] == "open":
            out["votes_for"] = out["votes_against"] = None
        out["already_voted"] = already_voted
        out["is_upper_house"] = is_upper_house
    finally:
        conn.close()
    return jsonify({"vote": out, "is_upper_house": is_upper_house})


@app.route("/api/admin/election/nominate/<int:candidate_id>/approve", methods=["POST"])
@login_required
def api_admin_election_approve(candidate_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    conn.execute("UPDATE election_candidates SET status = 'approved' WHERE id = ?", (candidate_id,))
    conn.commit()
    conn.close()
    return jsonify({"status": "approved"})


@app.route("/api/admin/election/nominate/<int:candidate_id>/reject", methods=["POST"])
@login_required
def api_admin_election_reject(candidate_id):
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    conn.execute("UPDATE election_candidates SET status = 'rejected' WHERE id = ?", (candidate_id,))
    conn.commit()
    conn.close()
    return jsonify({"status": "rejected"})


# ---- Perception Calculator (annual Pro/Anti sentiment -- see docs/perception_calculator.md) ----
# Country Perception: any of the 10 Sub-continent countries, shown on that country's Global-tab
# page. Zone Perception: India's own zones only, shown on India's Public-tab page.

def _gate_perception_result(conn, result: dict) -> dict:
    """Strips the aggregate pro/anti counts when visibility_core.perception_visibility says so --
    `my_vote`/`can_vote`/`vote_reason` (the user's own voting state) are never touched by this."""
    vis = visibility_core.perception_visibility(conn)
    result["results_visible"] = vis["visible"]
    result["results_reason"] = vis["reason"]
    if not vis["visible"]:
        result["pro_count"] = None
        result["anti_count"] = None
    return result


def _explore_perception(conn, place, user_id):
    """The Perception Calculator on a place page, beside the Community Rating (owner, 28 Dec 2026:
    "connect it with viewing and rating"; its own rule kept: free, yearly, anyone not born there,
    results only when the Founder opens them). Country pages of the 10 countries and India's zones
    only, as before. The shown tally follows the <5 rule."""
    if place["level"] == "country" and place["id"] in perception_core.SUBCONTINENT_COUNTRY_IDS:
        kind, result = "country", perception_core.country_results(conn, place["id"], user_id)
    elif place["level"] == "zone" and ((place.get("chain") or {}).get("country") or {}).get("id") == perception_core.INDIA_COUNTRY_ID:
        kind, result = "zone", perception_core.zone_results(conn, place["id"], user_id)
    else:
        return None
    result = _gate_perception_result(conn, result)
    total = (result["pro_count"] or 0) + (result["anti_count"] or 0)
    if result["pro_count"] is not None:
        # Shares only from 5 votes up, so a tiny tally cannot be worked back from the percentages.
        result["pro_pct"] = round(100 * result["pro_count"] / total) if total >= 5 else None
        result["anti_pct"] = 100 - result["pro_pct"] if total >= 5 else None
        result["pro_count"] = count_privacy.public_count(result["pro_count"])
        result["anti_count"] = count_privacy.public_count(result["anti_count"])
    result["kind"] = kind
    return result


@app.route("/api/perception/country/<country_id>")
def api_perception_country(country_id):
    conn = get_db()
    user_id = session.get("user_id")
    result = _gate_perception_result(conn, perception_core.country_results(conn, country_id, user_id))
    conn.close()
    return jsonify(result)


@app.route("/api/perception/country/<country_id>/vote", methods=["POST"])
@login_required
def api_perception_country_vote(country_id):
    data = request.get_json(force=True) or {}
    conn = get_db()
    try:
        perception_core._no_minors(conn, session["user_id"])   # the age rule answers first
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    if location_access_core.watch_end(conn, session["user_id"], country_id):
        conn.close()   # owner, 29 Dec 2026: Perception on a subscribed place comes after it ends
        return jsonify({"error": "You can give your Perception when your subscription ends.",
                        "error_code": "explore.perception.watching"}), 400
    if not location_access_core.last_ended_watch(conn, session["user_id"], country_id):
        conn.close()   # owner, 29 Dec 2026: only a member who subscribed to this place gives Perception
        return jsonify({"error": "Subscribe to this place to give your Perception after it ends.",
                        "error_code": "explore.perception.subscribe_first"}), 400
    try:
        result = perception_core.cast_country_vote(conn, session["user_id"], country_id, (data.get("vote") or "").strip().lower())
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify(result)


@app.route("/api/perception/zone/<path:zone_id>")
def api_perception_zone(zone_id):
    conn = get_db()
    user_id = session.get("user_id")
    result = _gate_perception_result(conn, perception_core.zone_results(conn, zone_id, user_id))
    conn.close()
    return jsonify(result)


@app.route("/api/perception/zone/<path:zone_id>/vote", methods=["POST"])
@login_required
def api_perception_zone_vote(zone_id):
    data = request.get_json(force=True) or {}
    conn = get_db()
    try:
        perception_core._no_minors(conn, session["user_id"])   # the age rule answers first
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    if location_access_core.watch_end(conn, session["user_id"], zone_id):
        conn.close()   # owner, 29 Dec 2026: Perception on a subscribed place comes after it ends
        return jsonify({"error": "You can give your Perception when your subscription ends.",
                        "error_code": "explore.perception.watching"}), 400
    if not location_access_core.last_ended_watch(conn, session["user_id"], zone_id):
        conn.close()   # owner, 29 Dec 2026: only a member who subscribed to this place gives Perception
        return jsonify({"error": "Subscribe to this place to give your Perception after it ends.",
                        "error_code": "explore.perception.subscribe_first"}), 400
    try:
        result = perception_core.cast_zone_vote(conn, session["user_id"], zone_id, (data.get("vote") or "").strip().lower())
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify(result)


@app.route("/api/admin/visibility")
@login_required
def api_admin_visibility():
    """Admin-only snapshot of both gates (election history + perception) -- see visibility_core."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    snapshot = visibility_core.admin_snapshot(conn)
    conn.close()
    return jsonify(snapshot)


@app.route("/api/admin/visibility/<key>", methods=["POST"])
@login_required
def api_admin_visibility_set(key):
    """Admin override for one gate. Body: {"enabled": true|false|null, "display_until": "YYYY-MM-DD"|null}.
    enabled=null clears the override, falling back to the automatic schedule (election history only)."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        value = visibility_core.set_override(conn, key, data.get("enabled"), data.get("display_until"), session["user_id"])
    except ValueError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify(value)


@app.route("/api/admin/election-cycle")
@login_required
def api_admin_election_cycle():
    """Every country's Lok Sabha election years (council-editable) -- see election_core.loksabha_years."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    configs = election_core.all_cycle_configs(conn)
    for c in configs:
        c["years"] = election_core.loksabha_years(conn, c["country_code"])
    conn.close()
    return jsonify({"countries": configs})


@app.route("/api/admin/election-cycle/<country_code>", methods=["POST"])
@login_required
@_board_error
def api_admin_election_cycle_set(country_code):
    """Council correction: {"last_election_year": 2024, "interval_years": 5} -- elections are not
    always exactly 5 years apart everywhere, so this is a manual override, not a formula."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        election_core.set_cycle_config(
            conn, country_code, "loksabha",
            data.get("last_election_year"), data.get("interval_years"), session["user_id"],
        )
        years = election_core.loksabha_years(conn, country_code)
    finally:
        conn.close()
    return jsonify({"status": "ok", "years": years})


@app.route("/admin/lunar/current-cycle")
@login_required
def admin_lunar_current_cycle():
    """Phase 1 verification only -- see docs/lunar_cycle_system.md / docs/phase_build_plan.md.
    Not called from anywhere else yet; no DB writes, no pipeline."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    from lunar_calendar import get_current_cycle_id, get_cycle_dates
    cycle_id = get_current_cycle_id()
    start, mid, end = get_cycle_dates(cycle_id)
    return jsonify({
        "cycle_id": cycle_id,
        "start_amavasya": start.isoformat(),
        "mid_purnima": mid.isoformat(),
        "end_amavasya": end.isoformat(),
    })


@app.route("/admin/lunar/upcoming")
@login_required
def admin_lunar_upcoming():
    """Phase 1 verification only -- next 6 Purnima/Amavasya events. Same caveats as
    admin_lunar_current_cycle above."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    from lunar_calendar import upcoming_events
    return jsonify({"events": upcoming_events(6)})


@app.route("/api/admin/lunar/cycle-state")
@login_required
def api_admin_lunar_cycle_state():
    """Phase 2: the cycle_state row every new write is currently being stamped with (self-seeds
    from lunar_calendar's live computation the first time this is ever asked)."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    row = cycle_middleware.get_active_cycle_row(conn)
    conn.close()
    return jsonify(row)


@app.route("/api/admin/lunar/cycle-state/transition", methods=["POST"])
@login_required
def api_admin_lunar_cycle_state_transition():
    """Phase 2: manually close the current active cycle and activate the next one. Nothing calls
    this automatically yet -- Year 1 is bootstrap-only and Phase 5's cron is what will eventually
    do this on its own. Body: {} to advance to whatever lunar_calendar says is the real current
    cycle right now, or {"cycle_id": "Chaitra_2027"} to activate a specific one. Never touches the
    pipeline/safety rule (Phase 3) or 0_Earth (Phase 4)."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = cycle_middleware.transition_to(conn, data.get("cycle_id"), activated_by=f"admin:{session['user_id']}")
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    conn.close()
    return jsonify(row)


@app.route("/api/admin/lunar/cycle-state/status")
@login_required
def api_admin_lunar_cycle_state_status():
    """Phase 2: cycle_state's full history (newest-activated first), plus what lunar_calendar says
    the REAL current cycle is right now -- so an admin can see at a glance whether cycle_state has
    drifted behind the calendar (expected during Year 1 bootstrap, since nothing transitions it
    automatically yet)."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    from lunar_calendar import get_current_cycle_id
    conn = get_db()
    active = cycle_middleware.get_active_cycle_row(conn)
    past = cycle_middleware.history(conn)
    conn.close()
    return jsonify({
        "active": active,
        "live_calendar_cycle_id": get_current_cycle_id(),
        "in_sync": active["cycle_id"] == get_current_cycle_id(),
        "history": past,
    })


# ---- Phase 3: pipeline engine admin endpoints (manual triggers only -- see pipeline_core.py /
# docs/phase_3_report.md; nothing here fires automatically, Phase 5's cron will eventually) ----

@app.route("/api/admin/pipeline/transfer", methods=["POST"])
@login_required
def api_admin_pipeline_transfer():
    """Body: {"from_level": "village", "cycle_id": "Chaitra_2026"} -- advances that cycle's data
    one hop, from_level to the next level up. Rejects a non-adjacent/unknown from_level and the
    N/N-1 safety rule (enforced inside pipeline_core.transfer_level) with a 400, not a 500."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    from_level, cycle_id = data.get("from_level"), data.get("cycle_id")
    if not from_level or not cycle_id:
        return jsonify({"error": "from_level and cycle_id are required"}), 400
    if from_level not in pipeline_core.PIPELINE_LEVELS[:-1]:
        return jsonify({"error": f"Unknown or non-transferable from_level: {from_level}"}), 400
    to_level = pipeline_core.PIPELINE_LEVELS[pipeline_core.PIPELINE_LEVELS.index(from_level) + 1]
    conn = get_db()
    try:
        result = pipeline_core.transfer_level(conn, from_level, to_level, cycle_id)
    except (PermissionError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(result)


@app.route("/api/admin/pipeline/run-all", methods=["POST"])
@login_required
def api_admin_pipeline_run_all():
    """Body: {"cycle_id": "Chaitra_2026"} -- runs all 7 real transfers (village through earth) in
    sequence for that cycle. Skips earth->archive (Phase 4)."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    cycle_id = data.get("cycle_id")
    if not cycle_id:
        return jsonify({"error": "cycle_id is required"}), 400
    conn = get_db()
    try:
        results = pipeline_core.run_full_pipeline(conn, cycle_id)
    except (PermissionError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify({"cycle_id": cycle_id, "transfers": results})


@app.route("/api/admin/pipeline/status")
@login_required
def api_admin_pipeline_status():
    """pipeline_state (the last completed transfer) + the 20 most recent transfer_log rows."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    pipeline_core.ensure_tables(conn)
    state = dict(conn.execute("SELECT * FROM pipeline_state WHERE id = 1").fetchone())
    log = [dict(r) for r in conn.execute("SELECT * FROM transfer_log ORDER BY id DESC LIMIT 20")]
    conn.close()
    return jsonify({"pipeline_state": state, "recent_transfers": log})


@app.route("/api/admin/pipeline/holdings/<level>/<path:level_id>")
@login_required
def api_admin_pipeline_holdings(level, level_id):
    """Every level_holdings row for this (level, level_id), across all cycles it's ever appeared in."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    if level not in pipeline_core.PIPELINE_LEVELS:
        return jsonify({"error": "Unknown level"}), 400
    conn = get_db()
    pipeline_core.ensure_tables(conn)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM level_holdings WHERE level = ? AND level_id = ? ORDER BY cycle_id", (level, level_id)
    )]
    conn.close()
    for r in rows:
        r["summary"] = json.loads(r.pop("summary_json"))
        r["source_ids"] = json.loads(r["source_ids"]) if r.get("source_ids") else []
        r["record_counts"] = json.loads(r["record_counts"]) if r.get("record_counts") else {}
    return jsonify({"level": level, "level_id": level_id, "holdings": rows})


@app.route("/api/admin/pipeline/eligible-cycles")
@login_required
def api_admin_pipeline_eligible_cycles():
    """Cycles with real activity data that are N-2 or older -- the only ones a transfer will accept."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    pipeline_core.ensure_tables(conn)
    eligible = pipeline_core.get_eligible_cycles_for_pipeline(conn)
    conn.close()
    return jsonify({"eligible_cycles": eligible})


@app.route("/api/admin/pipeline/archive", methods=["POST"])
@login_required
def api_admin_pipeline_archive():
    """Phase 4: Body: {"cycle_id": "Chaitra_2026", "dry_run": false} -- writes that cycle's
    earth-level data to 0_Earth, then deletes the raw rows (unless dry_run). Never fires on its
    own -- manual admin trigger only, same as every other pipeline endpoint."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    cycle_id = data.get("cycle_id")
    if not cycle_id:
        return jsonify({"error": "cycle_id is required"}), 400
    conn = get_db()
    try:
        result = pipeline_core.transfer_earth_to_archive(conn, cycle_id, dry_run=bool(data.get("dry_run")))
    except (PermissionError, ValueError, RuntimeError) as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(result)


@app.route("/api/admin/pipeline/archive-status/<cycle_id>")
@login_required
def api_admin_pipeline_archive_status(cycle_id):
    """Phase 4: {archived, folder_count, total_bytes, records_deleted, checksum_match} -- works
    whether or not archiving ran in this same process (derives its answer from level_holdings +
    the filesystem, not in-memory state)."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    from archive_writer import archive_status
    conn = get_db()
    pipeline_core.ensure_tables(conn)
    result = archive_status(conn, cycle_id)
    conn.close()
    return jsonify(result)


# ---- Post Testing cycle admin API (2026-10-17, docs/test_cycle_design.md) -----------------------
# Thin wrappers only -- test_cycle_scheduler.py owns testing_windows and all its read/write
# functions, same layering as every other *_core.py module in this file.

@app.route("/api/admin/test-cycle/panel")
@login_required
def api_admin_test_cycle_panel():
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    result = test_cycle_scheduler.panel_data(conn)
    conn.close()
    return jsonify(result)


@app.route("/api/admin/test-cycle/start", methods=["POST"])
@login_required
def api_admin_test_cycle_start():
    """Layer 1 of the two-layer defence (the admin panel only shows this button when panel_data()
    reports no active window) is a UI convenience; Layer 2 -- the one that actually matters -- is
    start_window()'s own independent re-check, which runs regardless of what this route's caller
    believes."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    demo_user_count = int(data.get("demo_user_count", 50))
    vote_distribution = data.get("vote_distribution") or {"+1": 0.5, "0": 0.3, "-1": 0.2}
    conn = get_db()
    try:
        window = test_cycle_scheduler.start_window(conn, demo_user_count, vote_distribution)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(window)


@app.route("/api/admin/test-cycle/renew", methods=["POST"])
@login_required
def api_admin_test_cycle_renew():
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        window = test_cycle_scheduler.renew_window(conn)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(window)


@app.route("/api/admin/test-cycle/stop", methods=["POST"])
@login_required
def api_admin_test_cycle_stop():
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        window = test_cycle_scheduler.stop_window(conn)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(window)


# ---- Phase 5: bootstrap + cron automation admin endpoints (manual overrides for testing and
# emergency use -- see pipeline_scheduler.py / docs/phase_5_report.md) ----

@app.route("/api/admin/pipeline/bootstrap/activate", methods=["POST"])
@login_required
def api_admin_pipeline_bootstrap_activate():
    """Force pipeline_active=1 immediately, bypassing the Year-2-start date check. Emergency/
    testing use only -- the normal path is daily_pipeline_tick() reaching year_2_start_amavasya
    on its own."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    try:
        now = dt.datetime.now(pipeline_scheduler.IST)
        pipeline_scheduler.init_bootstrap(conn, now)
        bootstrap = pipeline_scheduler._activate_pipeline(conn, now, note=f"manual admin override by user {session['user_id']}")
        pipeline_scheduler._notify(conn, "pipeline_activated", f"Pipeline manually activated by admin at {now.isoformat()}.")
    finally:
        conn.close()
    return jsonify(bootstrap)


@app.route("/api/admin/pipeline/bootstrap/reset", methods=["POST"])
@login_required
def api_admin_pipeline_bootstrap_reset():
    """Body: {"confirm": "RESET-BOOTSTRAP"} -- deletes and recomputes the bootstrap row fresh
    (back to Year 1, pipeline_active=0). Does NOT touch any already-moved/archived pipeline data
    -- only the bootstrap row itself. Emergency/testing use only."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    if data.get("confirm") != "RESET-BOOTSTRAP":
        return jsonify({"error": 'Pass {"confirm": "RESET-BOOTSTRAP"} to confirm this reset.'}), 400
    conn = get_db()
    try:
        bootstrap = pipeline_scheduler.bootstrap_reset(conn)
        pipeline_scheduler._notify(conn, "bootstrap_reset", f"Bootstrap reset by admin (user {session['user_id']}) to Year 1.")
    finally:
        conn.close()
    return jsonify(bootstrap)


@app.route("/api/admin/pipeline/tick", methods=["POST"])
@login_required
def api_admin_pipeline_tick():
    """Body: {"simulate_date": "2027-04-15"} (optional) -- runs daily_pipeline_tick immediately.
    Without simulate_date this runs against the REAL current date -- on the real DB, only use
    this when you actually mean to; every test/tool in this phase always passes simulate_date."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        result = pipeline_scheduler.daily_pipeline_tick(conn, simulate_date=data.get("simulate_date"))
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()
    return jsonify(result)


@app.route("/api/admin/pipeline/health")
@login_required
def api_admin_pipeline_health():
    """Bootstrap state, current cycle, KP day, last transfer, next scheduled action, recent errors."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    result = pipeline_scheduler.health(conn)
    conn.close()
    return jsonify(result)


@app.route("/api/admin/sync-folders", methods=["POST"])
@login_required
def api_admin_sync_folders():
    """Admin-only: triggers a full DB -> folder export on demand. Gated like every other
    /api/admin/* route, since an unauthenticated caller could otherwise force a disk write
    at will."""
    if not _is_admin():
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    result = folder_sync.sync_database_to_folders(conn)
    conn.close()
    return jsonify(result)


def _run_scheduled_sync():
    conn = get_db()
    result = folder_sync.sync_database_to_folders(conn)
    conn.close()
    print("[folder_sync] daily sync:", result)


def _run_ledger_check():
    """Nightly single-ledger check (A0): every wallet's balance cache must equal its Qoins."""
    conn = get_db()
    try:
        result = wallet_core.record_ledger_check(conn)
    finally:
        conn.close()
    if result["mismatches"]:
        print(f"[ledger] MISMATCH in {len(result['mismatches'])} of {result['wallets']} wallet(s): {result['mismatches'][:5]}")
    else:
        print(f"[ledger] ok: {result['wallets']} wallet(s) consistent")


def _start_scheduler():
    """Daily DB -> folder export at midnight (Part 9), and the single-ledger check at 00:30.
    Guarded so Flask's debug-mode reloader (which re-execs the process) doesn't register the
    jobs twice."""
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        from apscheduler.schedulers.background import BackgroundScheduler
        scheduler = BackgroundScheduler()
        scheduler.add_job(_run_scheduled_sync, "cron", hour=0, minute=0)
        scheduler.add_job(_run_ledger_check, "cron", hour=0, minute=30)
        scheduler.add_job(_run_qmail_purge, "cron", hour=0, minute=45)
        scheduler.add_job(_run_minor_sweep, "cron", hour=0, minute=50)
        scheduler.add_job(_run_watch_reminders, "cron", minute=5)
        scheduler.start()


def _run_watch_reminders():
    """Hourly: Q-Mail to members whose watch of a place ends within a day (location_access_core)."""
    try:
        with get_db() as conn:
            n = location_access_core.send_reminders(conn)
        if n:
            print(f"[watch] sent {n} reminder(s)")
    except Exception as e:
        print(f"[watch] reminders failed: {e}")


def _run_minor_sweep():
    """Daily: guardian links and open spend requests of members who turned 18 are closed
    (minor_core.sweep). The rules themselves already lifted on the birthday."""
    try:
        with get_db() as conn:
            result = minor_core.sweep(conn)
        if any(result.values()):
            print(f"[minors] sweep: {result}")
    except Exception as e:
        print(f"[minors] sweep failed: {e}")


def _run_qmail_purge():
    """Daily: Q-Mail whose 90 days are up is purged (P0-3, data_rights_core.purge_due)."""
    try:
        with get_db() as conn:
            n = data_rights_core.purge_due(conn)
        if n:
            print(f"[qmail] purged {n} message(s) past their 90 days")
    except Exception as e:
        print(f"[qmail] purge failed: {e}")


# 2026-10-20 audit (docs/india_location_fix.md's Haryana/Rewari finding): India's real district
# count changes over time as new districts are notified (e.g. Charkhi Dadri, 2016), so this is a
# best-known reference figure, not a verified, exhaustive, hardcoded name list -- this project has
# no authoritative current source for all ~766 real district names committed anywhere, and
# fabricating one would risk shipping wrong data under the guise of a "complete" list. The LGD
# (Local Government Directory, https://lgdirectory.gov.in) or data.gov.in are the real sources to
# pull from if this ever needs upgrading from a count check to a real name-by-name diff.
EXPECTED_INDIA_DISTRICT_COUNT = 766


def _validate_india_location_data():
    """Startup check: the website's India district/tehsil data must match Qumanity_Master.json
    (the source of truth, per the 2026-09-28 fix -- see docs/india_location_fix.md), AND must be
    reasonably complete against the real-world district count (added 2026-10-20, after Haryana was
    found to be missing 11 of its 22 real districts -- the original check above only ever compared
    the website's file against Master.json, which only catches the two drifting apart from EACH
    OTHER; it says nothing about whether Master.json itself is complete). Only warns; never blocks
    startup, since a data problem is a data problem to fix, not a reason to go down."""
    try:
        master_path = Path(os.environ.get("QM_EARTH_ROOT", Path(__file__).resolve().parent / "0_Earth")) / "Qumanity_Master.json"
        if not master_path.exists():
            return
        master = json.loads(master_path.read_text(encoding="utf-8"))
        india_m = next((c for cont in master["Continents"] for c in cont.get("Countries", []) if c.get("id") == "O_AS_IND"), None)
        if not india_m:
            return
        m_districts = {d["id"]: d["name"] for z in india_m["Zones"] for s in z["States"] for d in s.get("Districts", [])}
        web = _load_json(INDIA_DISTRICTS_FILE)
        mismatches = 0
        for state in web["states"].values():
            for d in state["districts"]:
                if m_districts.get(d["id"]) not in (d["name"], None):
                    mismatches += 1
        if mismatches:
            print(f"[STARTUP WARNING] {mismatches} India district id/name mismatches between "
                  f"{INDIA_DISTRICTS_FILE.name} and Qumanity_Master.json -- the website's India data "
                  f"has drifted from the source of truth. Re-run the regeneration in docs/india_location_fix.md.")

        district_count = sum(len(state["districts"]) for state in web["states"].values())
        if district_count < EXPECTED_INDIA_DISTRICT_COUNT:
            print(f"[STARTUP WARNING] India location data is incomplete. Expected "
                  f"{EXPECTED_INDIA_DISTRICT_COUNT}, found {district_count} -- some real districts "
                  f"are missing from Qumanity_Master.json itself (see docs/india_location_fix.md's "
                  f"2026-10-20 Haryana/Rewari audit for how this was found and the fix pattern).")
    except Exception as e:
        print(f"[STARTUP WARNING] Could not validate India location data against Qumanity_Master.json: {e}")


def _validate_india_villages_loaded():
    """Startup check (2026-10-11, added after the village-dropdown P0): india_villages
    silently diverging or going empty doesn't crash anything -- registration just shows an
    empty Village dropdown, which is only visible to a human watching the website, not to
    anything that would fail a health check. Make that failure mode loud in the logs instead."""
    try:
        with get_db() as conn:
            village_count = conn.execute("SELECT COUNT(*) FROM india_villages").fetchone()[0]
            db_tehsil_ids = {r[0] for r in conn.execute("SELECT DISTINCT tehsil_id FROM india_villages")}
        if village_count == 0:
            print("[boot] CRITICAL: india_villages table is empty -- registration will fail. "
                  "Re-import required: python3 scripts/import_india_villages.py")
            return
        print(f"[boot] india_villages loaded: {village_count} rows")

        # Scheme-mismatch check: the registration dropdowns resolve district/tehsil ids from
        # subcontinent_districts.json, not from india_villages directly -- if a tehsil_id in
        # india_villages doesn't exist there, that tehsil's villages are orphaned (either from
        # the retired SITAXML import, or subcontinent_districts.json itself drifting).
        # A district with direct_villages (no tehsil tier at all -- Afghanistan -- or a few
        # villages filed directly under the district alongside its real tehsils -- some
        # Pakistan/Balochistan districts) legitimately uses its OWN id as tehsil_id, not a
        # genuine mismatch -- see scripts/import_india_villages.py's do_verify(), same fix,
        # 2026-10-25, after a live run falsely flagged 462 of these as orphaned.
        web = _load_json(SUBCONTINENT_DISTRICTS_FILE)
        web_tehsil_ids = {t["id"] for state in web["states"].values() for d in state["districts"] for t in d["tehsils"]}
        web_tehsil_ids |= {d["id"] for state in web["states"].values() for d in state["districts"] if d.get("direct_villages")}
        orphaned = db_tehsil_ids - web_tehsil_ids
        if orphaned:
            print(f"[boot] WARNING: {len(orphaned)} tehsil_ids in india_villages are not present "
                  f"in subcontinent_districts.json. This indicates an ID-scheme mismatch. Check that "
                  f"scripts/import_india_villages.py (Master.json version) was the one that ran, not "
                  f"the retired SITAXML version.")
    except Exception as e:
        print(f"[boot] CRITICAL: could not check india_villages: {e}")


def ensure_database_ready() -> None:
    """Startup safety net (2026-10-05): a brand-new Railway Volume has no DB file at all, so the
    very first thing to touch it used to be _ensure_user_columns() trying to ALTER a `users` table
    that didn't exist yet -- crashing boot outright. This applies the FULL schema unconditionally,
    before anything else runs: db/schema.sql (users/zodiac/location/wallet/election tables), the
    zodiac reference-data seed, founder/visibility/recovery's own tables, then every other
    *_core module's tables and the Phase 2 lunar-cycle migrations (cycle_state + cycle_id columns)
    via tools/run_migrations.py, then the two data-normalization passes
    (backfill_account_ids/migrate_group_defaults) and election_core's history table. Every one of
    these calls is already its own idempotent "CREATE TABLE IF NOT EXISTS" / tracked migration --
    this is exactly as safe against the long-lived local/production DB as against an empty file,
    and seeds no user DATA (see tools/seed_admin_only.py for that, a separate, explicit step)."""
    conn = get_db()
    try:
        schema_sql = (Path(__file__).resolve().parent / "db" / "schema.sql").read_text(encoding="utf-8")
        conn.executescript(schema_sql)
        conn.commit()
        db_dir = str(Path(__file__).resolve().parent / "db")
        if db_dir not in sys.path:
            sys.path.insert(0, db_dir)
        import seed_zodiac_data
        seed_zodiac_data.seed(conn)
        founder_core.ensure_tables(conn)
        visibility_core.ensure_tables(conn)
        recovery_core.ensure_tables(conn)
        logout_review_core.ensure_tables(conn)
        announcements_core.ensure_tables(conn)
        reports_core.ensure_tables(conn)
        qplay_core.ensure_tables(conn)
        location_i18n_core.ensure_tables(conn)
        location_i18n_core.ensure_place_words()  # place-name word lists, own file (28 Dec 2026)
        ugc_translate_core.ensure_tables(conn)
        status_core.ensure_tables(conn)  # Status (29 Dec 2026), migrations 100-104
    finally:
        conn.close()

    tools_dir = str(Path(__file__).resolve().parent / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import run_migrations
    run_migrations.main()

    with get_db() as conn2:
        social_core.backfill_account_ids(conn2)
        social_core.migrate_group_defaults(conn2)
        election_core.ensure_history_table(conn2)

    print(f"[boot] database ready at {os.environ.get('QM_DB_PATH', '<local default: qumanity_prototype.db>')}")


def _validate_subcontinent_country_list():
    """Startup check (2026-10-11, added after the Present Location country-dropdown P0): the
    registration wizard's Present Location step offers only the 10 Indian Sub-continent
    countries (SUBCONTINENT_COUNTRY_IDS), filtered client-side out of Asia's full country list
    in static/data/global_countries.json (WORLD_DATA_FILE). If that file's Asia entry is ever
    missing one of the 10, or Asia itself goes missing, the Present Country dropdown would
    silently render fewer countries (or none) -- warn loudly instead of discovering it from a
    blocked registration."""
    try:
        world = _load_json(WORLD_DATA_FILE)
        asia = next((c for c in world.get("continents", []) if c.get("code") == "AS"), None)
        if asia is None:
            print("[boot] WARNING: global_countries.json has no Asia continent -- the Present "
                  "Location country dropdown will be empty.")
            return
        asia_country_ids = {c["id"] for c in asia.get("countries", [])}
        missing = [cid for cid in SUBCONTINENT_COUNTRY_IDS if cid not in asia_country_ids]
        if missing:
            print(f"[boot] WARNING: {len(missing)} of the 10 Indian Sub-continent countries are "
                  f"missing from global_countries.json's Asia entry: {missing}. The Present "
                  f"Location country dropdown will be missing these.")
        else:
            print(f"[boot] Present Location country list OK: all {len(SUBCONTINENT_COUNTRY_IDS)} "
                  f"Sub-continent countries present.")
    except Exception as e:
        print(f"[boot] WARNING: could not validate the Present Location country list: {e}")


ensure_database_ready()
_ensure_user_columns()
_validate_india_location_data()
_validate_india_villages_loaded()
_validate_subcontinent_country_list()


def _ensure_search_index():
    """Starts a background build of the universal-search index (search_core.py, its own
    <db>.search.db file) when it is missing or its sources changed; otherwise a no-op. Never slows
    boot or locks the main database. A failure is logged, never raised: /api/search tries again."""
    conn = get_db()
    try:
        search_core.ensure_index(conn)
    except Exception as e:
        print(f"[boot] WARNING: search index build failed: {e}")
    finally:
        conn.close()


_ensure_search_index()

# Runs on import, not just under `python app.py` -- a production deploy runs this module under
# gunicorn (see Procfile), which never executes the `__main__` block below, so the daily DB->folder
# export job needs to start here to run at all in production. Deploy with a SINGLE gunicorn worker
# while this stays SQLite + an in-process scheduler: more workers would both register this cron job
# once per worker (running the midnight export N times) and let multiple processes write the same
# SQLite file at once.
_start_scheduler()


def _run_status_tick():
    """Every 5 minutes: once the day's round time (06:00 IST, qm_settings status.round_hour_ist) has
    passed and today's round has not run, run it (status_core.run_round); then purge statuses whose
    year in the Freeze archive is over. A lock row stops two runs overlapping."""
    try:
        with get_db() as conn:
            status_core.ensure_tables(conn)
            now = dt.datetime.now(dt.timezone.utc)
            hour = status_core.config(conn)["status.round_hour_ist"]
            anchor = status_core.round_anchor(now, hour)
            row = conn.execute("SELECT finished_at FROM status_job_runs WHERE job = 'round'").fetchone()
            if (not row or not row["finished_at"] or status_core._parse(row["finished_at"]) < anchor) \
                    and status_core.status_job_lock(conn, "round", now):
                result = status_core.run_round(conn, now)
                status_core.status_job_done(conn, "round", now, result)
                print(f"[status] round: {result}")
            purged = status_core.purge_due(conn, now)
            import status_media_core
            status_media_core.purge_drafts(now)
            if purged:
                print(f"[status] purged {purged} status(es) after one year")
    except Exception as e:
        print(f"[status] tick failed: {e}")


def _start_status_scheduler():
    """Status jobs (29 Dec 2026). Not registered when QM_DISABLE_SCHEDULER is set (tests call
    status_core.run_round() and purge_due() directly)."""
    if os.environ.get("QM_DISABLE_SCHEDULER"):
        print("[status] QM_DISABLE_SCHEDULER set -- status round not registered")
        return
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        from apscheduler.schedulers.background import BackgroundScheduler
        scheduler = BackgroundScheduler()
        scheduler.add_job(_run_status_tick, "interval", minutes=5, id="status_tick")
        scheduler.start()


_start_status_scheduler()

# Phase 5 (2026-10-05): the lunar-cycle pipeline's own bootstrap row + daily cron, separate from
# the folder-export scheduler above. init_bootstrap() only ever creates the row (never activates
# the pipeline itself -- see pipeline_scheduler.init_bootstrap's own docstring), so this is safe
# to run against the existing, long-lived production DB exactly like ensure_database_ready() is.
with get_db() as _bootstrap_conn:
    pipeline_scheduler.init_bootstrap(_bootstrap_conn)
pipeline_scheduler.init_scheduler(app)

# Post Testing cycle (2026-10-17, docs/test_cycle_design.md): a SEPARATE BackgroundScheduler
# instance from the lunar pipeline's own, above -- entirely independent and independently
# removable once the test year is over.
test_cycle_scheduler.init_scheduler(app)

# Q-Punch council election automation for the pilot village (2026-10-27): a THIRD, independent
# BackgroundScheduler instance -- see election_test_scheduler.py's own docstring for why this is
# a daily tick, not a calendar cron like test_cycle_scheduler's above.
# DISABLED 2026-12-04 (owner decision): the 03:00 IST tick cast votes and nominations for REAL
# members of the pilot village. Elections are driven only by members voting by their own hand.
# Do not re-enable. daily_tick() stays importable for the admin-only /api/admin/election-test/tick
# route, and auto_nominate()/auto_vote() now refuse anyone who isn't an active demo account.
# election_test_scheduler.init_scheduler(app)

# Crowdsourced Location System MVP (2026-11): a FOURTH, independent BackgroundScheduler instance
# -- the periodic half of Phase E's hybrid activation engine (see
# provisional_location_core.reconcile_all()'s own docstring for why the immediate per-registration
# check alone isn't sufficient).
provisional_location_core.init_scheduler(app)

# OSM Coordinate Linking (2026-11, Phase 4 of the Q-Map foundation task): a FIFTH, independent
# BackgroundScheduler instance -- processes queued Overpass proximity lookups in small, throttled
# batches every 15 minutes. See osm_proximity_core.py's own module docstring for the consent
# model and the Overpass fair-use caveat.
osm_proximity_core.init_scheduler(app)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    # QM_HOST=0.0.0.0 lets phones on the same Wi-Fi reach the site (Qumanity_App testing).
    # The debugger is switched off then, unless QM_DEBUG=1 asks for it.
    host = os.environ.get("QM_HOST", "127.0.0.1")
    debug = os.environ.get("QM_DEBUG", "1" if host in ("127.0.0.1", "localhost") else "0") == "1"
    app.run(debug=debug, host=host, port=port)
