"""The phone app 2.0.0 shell (owner, 26 Dec 2026: the app works exactly like the website).

App 2.0.0 shows the website's own pages in a WebView and adds "QumanityApp/<version>" to the
WebView's user agent, plus " QumanityTablet" on 8-11 inch tablets (qumanity-app
mobile/src/shell/shell.logic.ts, appUserAgent). The website treats those pages like any browser.
The one difference: a phone stays signed in between app launches, as phone users expect, while a
browser and a tablet (shared by many people on the ground) keep the usual sign-out when the app or
browser closes.

The user agent is only a hint a visitor can fake. Faking it gains nothing: it can only make that
visitor's own sign-in cookie last longer.
"""

import datetime as dt
import re

# How long a phone app stays signed in without being opened. Every request renews it.
APP_SESSION_DAYS = 30

_APP_RE = re.compile(r"\bQumanityApp/[0-9][0-9.]*\b")
_TABLET_RE = re.compile(r"\bQumanityTablet\b")


def is_app(user_agent):
    """True for any request from the app 2.0.0 shell (phone or tablet)."""
    return bool(user_agent) and bool(_APP_RE.search(user_agent))


def is_app_tablet(user_agent):
    """True for the shell on an 8-11 inch tablet."""
    return is_app(user_agent) and bool(_TABLET_RE.search(user_agent))


def keep_signed_in(user_agent):
    """True when the sign-in should outlast closing the app: the shell on a phone only."""
    return is_app(user_agent) and not is_app_tablet(user_agent)


def session_lifetime():
    return dt.timedelta(days=APP_SESSION_DAYS)
