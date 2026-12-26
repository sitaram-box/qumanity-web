"""Admin email notifications (2026-10-18, Resend API since 2026-10-20) + AI Support ticket-reply
notifications (2026-10-28). The ORIGINAL email this module sent: a notification to the Admin when
a new member registers. It is deliberately notification-only -- it never puts a real, usable
Private ID in an email body. The codebase's own existing design already treats a Private ID
reveal as something rare, individually justified and logged (recovery_core.reveal_private_code,
"the one place the system will show someone ELSE's 9-digit Private ID... every reveal is
logged"); mailing every new member's real ID into an inbox outside this project's control would
be the opposite of that. The email shows a masked ID and links the Admin to the authenticated
admin export tool (api_admin_users_export in app.py), where the real lookup happens and is itself
logged (migrations/019_admin_export_log.py).

send_ticket_reply() (2026-10-28) is a SEPARATE function, not a generalization of
send_registration_notification() -- that one's destination is deliberately hardcoded to the
Admin's own inbox (QM_ADMIN_EMAIL) and was never meant to take an arbitrary `to_addr`; sending TO
an anonymous AI Support ticket's own guest_contact is a different trust boundary (an outbound
email to whatever address a visitor typed, not to the one address this deploy's operator
configured), so it gets its own function with its own `to_addr` parameter rather than widening the
existing one's contract.

Sent via SendGrid's HTTPS API (https://api.sendgrid.com/v3/mail/send) using the standard
library's urllib.request -- no new dependency. 2026-11-11: this is the third transport this
module has used. It started on Resend's HTTPS API, which Resend itself rejected from Railway's
egress IP with a 403 (an IP-level restriction on Resend's side). It then moved to Resend's SMTP
relay, which failed differently: a TimeoutError connecting to port 587, because Railway's own
network firewall blocks outbound SMTP entirely, regardless of provider. Both failures are real and
independent, which is why SendGrid's HTTPS API (port 443, the same port every other outbound call
this app makes already uses) was chosen over a third SMTP attempt. If SendGrid isn't configured
(no SENDGRID_API_KEY or no QM_ADMIN_EMAIL), send_registration_notification() is a silent no-op --
registration must never depend on email being set up. If it IS configured but the send fails (bad
key, SendGrid outage, timeout), this function raises normally; app.py's api_auth_register is
responsible for catching that and logging it without failing the registration request itself.
"""
from __future__ import annotations

import html
import json
import os
import urllib.error
import urllib.request

import brand_core
import i18n_core

REQUEST_TIMEOUT_SECONDS = 10

# Localization plan Step 9 (2026-12-07): emails to a MEMBER or visitor go out in their language;
# emails to the founder/Admin (registration notice, new support ticket) stay English. The English
# master is this table (scripts/i18n_extract.py lists it as DYNAMIC_KEYS["email"]); the words for
# other languages are in static/locales/<lang>/email.json. {placeholders} are filled after
# escaping, so a member-typed value can never add markup.
KEYS = {
    "email.ticket_reply.subject": "Qumanity Support — reply to ticket {ref}",
    "email.ticket_reply.intro": "There's a reply to your Qumanity Support ticket <b>{ref}</b>:",
    "email.ticket_reply.one_way": "This is a one-way notification — replying to this email won't reach us.",
    "email.id_change.subject": "Your Qumanity Private ID has been updated",
    "email.id_change.greeting": "Hi {name},",
    "email.id_change.updated": "Your Private ID has been updated as part of our new DOB-based identity system.",
    "email.id_change.new_id": "Your new Private ID is: {id}",
    "email.id_change.login": "You can now log in with this ID and your existing PIN.",
    "email.id_change.help": "If you have any issues, use the recovery flow at {link}.",
}


def _t(lang, key, **values) -> str:
    return i18n_core.t(lang, key, KEYS[key], **values)


def _lang_attrs(lang) -> str:
    """lang/dir for the email's outer <div>, so mail apps pick the right font and direction."""
    code = i18n_core.normalize(lang) or i18n_core.DEFAULT_LANG
    return f'lang="{code}" dir="{i18n_core.text_dir(code)}"'


def language_name(code) -> str | None:
    """English name of a language code ("hi" -> "Hindi"), for the founder's English emails and the
    Admin Panel's "Written in ..." line."""
    info = i18n_core.language_info(code) if code else None
    return info["name"] if info else None
SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"
LOGIN_URL = "https://qumanity.in/login"


def _email_config() -> dict | None:
    """None if SendGrid isn't configured (no SENDGRID_API_KEY or no QM_ADMIN_EMAIL) -- the caller
    should treat that as "notifications are off", not an error. QM_ADMIN_EMAIL is the existing env
    var (already in .env.example) for the destination address; reused here rather than inventing
    a new one -- it names who receives the notification, independent of which provider sends it.

    2026-11-01 (diagnostic hardening): logs WHICH variable is missing (name only, never a value)
    whenever this returns None, so a silent no-op is distinguishable in Railway logs from "sending
    was actually attempted and failed" -- see email_qmail_diagnostic_audit.md."""
    api_key = os.environ.get("SENDGRID_API_KEY", "").strip()
    if not api_key:
        print("[email_core] EMAIL_CONFIG_MISSING var=SENDGRID_API_KEY")
        return None
    to_addr = os.environ.get("QM_ADMIN_EMAIL", "").strip()
    if not to_addr:
        print("[email_core] EMAIL_CONFIG_MISSING var=QM_ADMIN_EMAIL")
        return None
    return {
        "api_key": api_key,
        "from_addr": os.environ.get("SENDGRID_FROM_EMAIL", "founder@qumanity.in").strip(),
        "to_addr": to_addr,
    }


def _mask_addr(addr: str) -> str:
    """'someone@example.com' -> 's***@example.com' -- enough to spot an obviously wrong recipient
    in a log line without printing a real address."""
    addr = addr or ""
    at = addr.find("@")
    if at <= 0:
        return "***"
    return addr[0] + "***" + addr[at:]


def _log_sendgrid_http_error(operation: str, e: "urllib.error.HTTPError") -> None:
    """Makes SendGrid's own JSON error body (e.g. {"errors":[{"message":"The provided
    authorization grant is invalid"}]}) visible in Railway logs -- the single most useful
    diagnostic fact (WHY SendGrid rejected the request) must not be discarded. Body is capped and
    never includes the Authorization header or API key."""
    try:
        raw = e.read().decode("utf-8", "replace")
    except Exception:
        raw = ""
    raw = raw[:2000]
    try:
        body = json.loads(raw)
        print(f"[email_core] EMAIL_SEND_HTTP_ERROR operation={operation} status={e.code} response={json.dumps(body)}")
    except json.JSONDecodeError:
        print(f"[email_core] EMAIL_SEND_HTTP_ERROR operation={operation} status={e.code} response_text={raw!r}")


def _send(to_addr: str, subject: str, html_body: str, operation: str = "unspecified") -> None:
    """The actual SendGrid HTTP call, shared by send_registration_notification() (to_addr always
    QM_ADMIN_EMAIL) and send_ticket_reply() (to_addr is whatever a visitor typed as their
    guest_contact). Raises on a genuine send failure -- every caller is responsible for deciding
    whether that should break its own request or just get logged, same as
    send_registration_notification() already documents for itself.

    2026-11-11: switched to SendGrid's HTTPS API (see module docstring for why). `operation` is
    still threaded through every log line so Railway logs can tell which call site failed. Return
    contract and exception behavior are UNCHANGED from the earlier transports -- it still raises
    exactly when it used to, after logging, so every existing caller's try/except keeps working as
    before."""
    api_key = os.environ.get("SENDGRID_API_KEY", "").strip()
    from_addr = os.environ.get("SENDGRID_FROM_EMAIL", "founder@qumanity.in").strip()
    html_body = with_signature(html_body)
    payload = json.dumps({
        "personalizations": [{"to": [{"email": to_addr}]}],
        "from": {"email": from_addr},
        "subject": subject,
        "content": [{"type": "text/html", "value": html_body}],
    }).encode("utf-8")
    req = urllib.request.Request(
        SENDGRID_URL, data=payload, method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    print(f"[email_core] EMAIL_SEND_ATTEMPT operation={operation} to={_mask_addr(to_addr)}")
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            print(f"[email_core] EMAIL_SEND_SUCCESS operation={operation} status={resp.status} message_id={resp.headers.get('X-Message-Id')}")
    except urllib.error.HTTPError as e:
        _log_sendgrid_http_error(operation, e)
        raise
    except urllib.error.URLError as e:
        print(f"[email_core] EMAIL_SEND_NETWORK_ERROR operation={operation} error={e.reason!r}")
        raise
    except Exception as e:
        print(f"[email_core] EMAIL_SEND_UNEXPECTED_ERROR operation={operation} error_class={type(e).__name__} error={e}")
        raise


def with_signature(html_body: str) -> str:
    """Every email Qumanity sends ends with the brand lockup: the Q icon, red "umanity" (no ".in"), and
    the mantra (brand_core.BRAND_MANTRA) in Devanagari, never translated (2026-12-26). Added in
    _send() so no sender can forget it; added once even if a body already carries it."""
    sig = brand_core.email_signature_html()
    body = html_body or ""
    return body if brand_core.BRAND_MANTRA in body else body + sig


def is_email_like(value: str) -> bool:
    """A deliberately loose check -- just enough to decide whether a guest_contact string is
    "shaped like an email" (so a reply attempts to send one) versus a Private ID or anything else
    (so it doesn't try and silently fail against SendGrid instead). Never used to validate input at
    submission time -- admin_queries_core.create() stores guest_contact exactly as typed,
    unvalidated, same as every other free-text field in that table."""
    value = (value or "").strip()
    return "@" in value and "." in value.split("@")[-1] and " " not in value


def send_ticket_reply(to_addr: str, ticket_id: int, subject: str, reply_message: str, lang: str | None = None) -> bool:
    """Sends an AI Support ticket's guest_contact the Admin's reply. Returns False (does nothing)
    if SendGrid isn't configured (SENDGRID_API_KEY unset) OR to_addr isn't email-shaped (a Private ID
    or blank guest_contact has nowhere to send to -- the visitor only ever sees that reply if they
    come back to the ticket lookup, which is the real "channel" for those, not email). Raises on a
    genuine send failure, same contract as send_registration_notification(). `lang` is the
    ticket's language (admin_queries.language): the email's own words are in it; the ticket's
    subject and the Admin's reply are sent exactly as written."""
    if not os.environ.get("SENDGRID_API_KEY", "").strip():
        print("[email_core] EMAIL_SEND_SKIPPED operation=ticket_reply reason=SENDGRID_API_KEY_missing")
        return False
    if not is_email_like(to_addr):
        print(f"[email_core] EMAIL_SEND_SKIPPED operation=ticket_reply reason=guest_contact_not_email_shaped ticket_id={ticket_id}")
        return False
    html_body = ticket_reply_html(ticket_id, reply_message, lang)
    _send(to_addr, _t(lang, "email.ticket_reply.subject", ref=_ticket_ref(ticket_id)), html_body, operation="ticket_reply")
    return True


def ticket_reply_html(ticket_id: int, reply_message: str, lang: str | None = None) -> str:
    safe_message = html.escape(reply_message or "")
    return (
        f"<div {_lang_attrs(lang)}>"
        f"<p>{_t(lang, 'email.ticket_reply.intro', ref=_ticket_ref(ticket_id))}</p>"
        f"<blockquote dir=\"auto\">{safe_message}</blockquote>"
        f"<p>{_t(lang, 'email.ticket_reply.one_way')}</p>"
        "</div>"
    )


SUPPORT_NOTIFY_DEFAULT = "founder@qumanity.in"
ADMIN_PANEL_URL = "https://qumanity.in/dashboard"
_SUPPORT_CATEGORY_LABELS = {"query": "question", "complaint": "complaint", "proposal": "proposal"}


def _ticket_ref(ticket_id) -> str:
    """Same "QS-000123" format as admin_queries_core.ticket_ref() -- duplicated (one line) rather
    than imported so this module keeps depending on nothing else in the app."""
    return f"QS-{int(ticket_id):06d}"


def send_support_ticket_notification(ticket_id: int, category: str, message: str,
                                     sender_name: str | None = None, contact: str | None = None,
                                     member_public_id: str | None = None, page: str | None = None,
                                     language: str | None = None) -> bool:
    """Emails the founder about a NEW support ticket from the floating Qumanity Support chat
    (2026-12-02, homepage redesign Step 1). Sent to SUPPORT_NOTIFY_EMAIL, defaulting to
    founder@qumanity.in -- deliberately its own setting, not QM_ADMIN_EMAIL (registration
    notices), so support mail can be routed separately later without touching registrations.

    The subject and body both carry the ticket reference (QS-000123) so a reply can be matched to
    the Admin Panel ticket. A signed-in member is identified by their PUBLIC Q-Card ID only --
    never a Private ID (this module's standing rule; see the module docstring). Every
    visitor-supplied value is HTML-escaped.

    Returns False (does nothing) if SendGrid isn't configured. Raises on a genuine send failure,
    same contract as every other sender here -- api_support_ticket() catches and logs it, because
    the ticket is already saved and must never be lost to a mail outage."""
    if not os.environ.get("SENDGRID_API_KEY", "").strip():
        print("[email_core] EMAIL_SEND_SKIPPED operation=support_ticket reason=SENDGRID_API_KEY_missing")
        return False
    to_addr = os.environ.get("SUPPORT_NOTIFY_EMAIL", "").strip() or SUPPORT_NOTIFY_DEFAULT
    ref = _ticket_ref(ticket_id)
    kind = _SUPPORT_CATEGORY_LABELS.get(category, "message")
    who = (sender_name or "").strip() or "a member"
    rows = [("Ticket", ref), ("Type", kind.capitalize()), ("From", who)]
    if member_public_id:
        rows.append(("Member", f"Signed-in member, Public ID {member_public_id}"))
    if contact:
        rows.append(("Reply to", contact))
    if page:
        rows.append(("Sent from page", page))
    if language_name(language):
        rows.append(("Written in", language_name(language)))
    details = "<br>".join(f"<b>{html.escape(k)}:</b> {html.escape(str(v))}" for k, v in rows)
    html_body = (
        f"<p>A new Qumanity Support {html.escape(kind)} has arrived.</p>"
        f"<p>{details}</p>"
        f"<blockquote style=\"white-space:pre-wrap\">{html.escape(message or '')}</blockquote>"
        "<p>Reply and close it in the Admin Panel (sign in as Administrator):<br>"
        f'<a href="{ADMIN_PANEL_URL}">{ADMIN_PANEL_URL}</a></p>'
    )
    subject = f"[{ref}] New support {kind} from {who}"
    _send(to_addr, subject[:200], html_body, operation="support_ticket")
    return True


def mask_private_id(private_id_9digit: str) -> str:
    """'583294017' -> '•••4017'. Never shown with more than the last 4 digits -- this is a
    notification that someone registered, not a way to retrieve their real ID by email."""
    digits = (private_id_9digit or "").strip()
    if len(digits) < 4:
        return "•••" + digits
    return "•••" + digits[-4:]


def send_registration_notification(name: str, location_chain: str, private_id_9digit: str) -> bool:
    """Sends the Admin a notification that `name` registered, with their present-location chain
    (e.g. "Rohini Sector 24, Bawana, Delhi") and a masked Private ID -- never the real one. Returns
    False (does nothing) if SendGrid isn't configured. Raises on a genuine send failure; app.py's
    registration route catches that so a mail outage can never break registration itself."""
    config = _email_config()
    if config is None:
        return False

    masked = mask_private_id(private_id_9digit)
    safe_name = html.escape(name or "")
    safe_location = html.escape(location_chain or "(not given)")
    html_body = (
        "<p>A new member registered on Qumanity.</p>"
        f"<p><b>Name:</b> {safe_name}<br>"
        f"<b>Location:</b> {safe_location}<br>"
        f"<b>Private ID:</b> {masked} (masked — the full ID is never emailed)</p>"
        "<p>To look up their full details, sign in as Administrator and use the member export tool:<br>"
        f'<a href="{LOGIN_URL}">{LOGIN_URL}</a></p>'
    )
    # 2026-11-01: routed through the shared _send() (same Resend call this function always made --
    # from_addr/api_key/endpoint/headers unchanged) instead of its own duplicate urlopen block, so
    # this call site gets the same HTTP-error/network-error/success diagnostic logging as
    # send_ticket_reply() rather than a second, undiagnosed copy of the same request.
    _send(config["to_addr"], f"Qumanity: new member registered — {name}", html_body, operation="registration")
    return True


def send_id_change_notification(to_addr: str, name: str, new_private_id_9digit: str, lang: str | None = None) -> bool:
    """Sends a MEMBER their own new, real Private ID directly (2026-11-25, DOB-ID migration) --
    a deliberate, one-time exception to this module's own "never a real, usable Private ID in an
    email body" rule stated at the top of this file. That rule exists because a Private ID reveal
    is normally rare, individually justified, and logged (see recovery_core.reveal_private_code);
    this is a conscious, Founder-approved departure from it for the mass identity migration only --
    every migrated user's OWN id, pushed once to their OWN address on file, on top of (not instead
    of) the three self-service recovery paths (recover-id-by-pin/by-family-otp, and the manual
    mail-a-letter path) that still work if this never arrives or the address has changed.

    Unlike send_registration_notification() (always QM_ADMIN_EMAIL, the operator's own inbox),
    this sends to an arbitrary member's own address -- same to_addr contract as
    send_ticket_reply(), not the Admin-only _email_config(). Returns False if SendGrid isn't
    configured; raises on a genuine send failure, same contract as every other sender here.
    `lang` is the member's own language (i18n_core.resolve_lang of their account)."""
    if not os.environ.get("SENDGRID_API_KEY", "").strip():
        print("[email_core] EMAIL_SEND_SKIPPED operation=id_change_notification reason=SENDGRID_API_KEY_missing")
        return False
    html_body = id_change_html(name, new_private_id_9digit, lang)
    _send(to_addr, _t(lang, "email.id_change.subject"), html_body, operation="id_change_notification")
    return True


def id_change_html(name: str, new_private_id_9digit: str, lang: str | None = None) -> str:
    safe_name = html.escape(name or "")
    safe_id = html.escape(new_private_id_9digit or "")
    link = '<a href="https://qumanity.in/recover-id">qumanity.in/recover-id</a>'
    return (
        f"<div {_lang_attrs(lang)}>"
        f"<p>{_t(lang, 'email.id_change.greeting', name=safe_name)}</p>"
        f"<p>{_t(lang, 'email.id_change.updated')}</p>"
        f"<p><b>{_t(lang, 'email.id_change.new_id', id=safe_id)}</b></p>"
        f"<p>{_t(lang, 'email.id_change.login')}</p>"
        f"<p>{_t(lang, 'email.id_change.help', link=link)}</p>"
        "</div>"
    )
