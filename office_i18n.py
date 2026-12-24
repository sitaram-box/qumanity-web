"""Back Office words in every language (localization plan Step 10, 2026-12-07).

KEYS is the English master for the words the server builds for the Back Office sidebar and list
(office_core) and the ones static/js/office.js builds from values (statuses, roles, levels ...).
scripts/i18n_extract.py lists it as DYNAMIC_KEYS["office"]; the other languages' words are in
static/locales/<lang>/office.json. No imports, so the extractor can read it without the app's
dependencies.
"""
from __future__ import annotations

KEYS = {
    "office.section.queues": "Queues", "office.section.cases": "Cases", "office.section.agent": "Agent",
    "office.nav.all_open": "All open",
    "office.queue.profile_change": "Profile changes", "office.queue.identity": "Identity",
    "office.queue.report": "Citizen reports", "office.queue.support": "Support (QS)",
    "office.queue.recovery": "Recovery", "office.queue.council": "Council inbox",
    "office.queue.local_area": "Local Area moves", "office.queue.case": "Service requests",
    "office.queue.case_unassigned": "Unassigned", "office.queue.case_escalated": "Escalated",
    "office.queue.case_mine": "My cases", "office.queue.case_unclaimed": "Unclaimed here",
    "office.queue.compass": "Compass", "office.queue.case_history": "History",
    "office.queue.abuse": "Abuse reports", "office.queue.deletion": "Account deletion",
    "office.queue.duplicates": "Possible duplicates",
    "office.tool.explorer": "Location Explorer", "office.tool.agents": "Agents",
    "office.tool.staff": "Staff and roles", "office.tool.audit": "Audit log",
    "office.tool.q_cards": "Q-Cards", "office.tool.database": "Database",
    "office.tool.suppliers": "Supplier directory", "office.tool.stamps": "Stamps",
    # Council stamp system (2026-12-24): labels office.js builds from a role, status or reason.
    "office.stamps.role.agent": "Agent", "office.stamps.role.manager": "Manager",
    "office.stamps.role.nayak": "Nayak", "office.stamps.role.nayika": "Nayika",
    "office.stamps.role.mentor": "Mentor", "office.stamps.role.founder": "Founder",
    "office.stamps.status.active": "Approves cards", "office.stamps.status.revoked": "Revoked",
    "office.stamps.status.expired": "Term ended", "office.stamps.status.role_ended": "Role ended",
    "office.stamps.reason.lost": "Lost", "office.stamps.reason.stolen": "Stolen",
    "office.stamps.reason.misuse": "Misuse", "office.stamps.reason.role_ended": "Role ended",
    "office.stamps.ink.agent": "blue ink", "office.stamps.ink.manager": "violet ink",
    "office.stamps.ink.nayak": "green ink", "office.stamps.ink.nayika": "green ink",
    "office.stamps.ink.mentor": "saffron ink", "office.stamps.ink.founder": "kumkum red ink",
    "office.stamps.outcome.verified": "Verified", "office.stamps.outcome.rejected": "Turned down",
    "office.stamps.vstatus.active": "Current", "office.stamps.vstatus.superseded": "Replaced by a later check",
    "office.stamps.vstatus.flagged": "Flagged: stamp misused",
    "office.audit.target.stamp": "Stamp", "office.audit.target.member": "Member",
    "office.audit.action.issue_stamp": "issued stamp", "office.audit.action.revoke_stamp": "revoked stamp",
    "office.audit.action.verify_member": "approved card", "office.audit.action.reject_member": "turned down card",
    "office.row.profile_change": "Profile change: {fields}",
    "office.row.id_recovery": "ID recovery request",
    "office.row.account_recovery": "Account recovery request",
    "office.row.move_to": "Move to {place}",
    "office.row.anonymous": "Anonymous Citizen",
    "office.row.no_subject": "(no subject)",
    "office.row.abuse": "{category}: {kind}",
    "office.row.deletion": "Erase my account",
    "office.row.duplicate": "Possible duplicate: {a} / {b}",
    # Possible duplicates (2026-12-24): office.js builds these from the signals that matched.
    "office.dup.sig.name": "Name", "office.dup.sig.date_of_birth": "Date of birth",
    "office.dup.sig.time_of_birth": "Time of birth (within 15 min)", "office.dup.sig.village": "Same village",
    "office.dup.sig.phone_or_email": "Same phone or email", "office.dup.sig.device": "Same device",
    "office.dup.strength.strong": "Strong match", "office.dup.strength.possible": "Possible match",
    # Abuse reports (P0-2): office.js builds these from the report's category and kind.
    "office.abuse.cat.harassment": "Harassment or bullying", "office.abuse.cat.spam": "Spam",
    "office.abuse.cat.fake_account": "Fake account",
    "office.abuse.cat.disrespect": "Disrespecting a tradition or community",
    "office.abuse.cat.political": "Political campaigning", "office.abuse.cat.other": "Something else",
    "office.abuse.cat.hate": "Hate or threats against a group", "office.abuse.cat.child_safety": "Puts a child at risk",
    "office.abuse.cat.violence": "Violence or threats", "office.abuse.cat.intimate": "Intimate or sexual images",
    "office.abuse.cat.impersonation": "Pretending to be someone",
    "office.abuse.kind.member": "Member profile", "office.abuse.kind.qmail": "Q-Mail message",
    "office.abuse.kind.board_post": "Board post", "office.abuse.kind.board_comment": "Board comment",
    "office.abuse.kind.chat": "Private chat",
    "office.row.now_with": "{filed} (now with {holder})",
    "office.identity.id_change_a": "Birth location correction",
    "office.identity.id_change_b": "Private ID change request",
    "office.identity.birth_time_correction": "Birth time correction",
    "office.field.name": "Name", "office.field.middle_name": "Middle name", "office.field.email": "Email",
    "office.field.phone": "Phone", "office.field.dob": "Date of birth", "office.field.tob": "Time of birth",
    "office.field.birth_location": "Birth location", "office.field.present_location": "Present location",
    "office.field.religion_belief": "Spiritual path", "office.field.private_id_9digit": "Private ID",
}
# Words office.js builds keys for from values (statuses, roles, ...): English master here too.
KEYS.update({f"office.status.{s}": s.replace("_", " ") for s in (
    "open", "pending", "closed", "created", "acknowledged", "needs_time", "resolved", "denied", "escalated",
    "comment", "sent", "rejected", "verified", "approved", "answered", "cancelled", "in_progress",
    "agent_assigned", "matched", "submitted", "cleared", "same_person")})
KEYS.update({
    "office.role.mentor": "Mentor", "office.role.manager": "Manager", "office.role.council": "Council",
    "office.role.agent": "Agent", "office.role.member": "Member", "office.role.supplier": "Supplier",
    "office.role.system": "System", "office.role.mentor_admin": "Mentor (Admin)",
    "office.council_title.nayak": "Nayak", "office.council_title.nayika": "Nayika",
    "office.council_title.council_member": "Council member",
    "office.level.earth": "Earth", "office.level.continent": "Continent", "office.level.country": "Country",
    "office.level.zone": "Zone", "office.level.state": "State", "office.level.district": "District",
    "office.level.tehsil": "Tehsil", "office.level.village": "Village",
    "office.level_plural.earth": "Earth", "office.level_plural.continent": "Continents",
    "office.level_plural.country": "Countries", "office.level_plural.zone": "Zones",
    "office.level_plural.state": "States", "office.level_plural.district": "Districts",
    "office.level_plural.tehsil": "Tehsils", "office.level_plural.village": "Villages",
    "office.case_status.created": "New", "office.case_status.agent_assigned": "Agent assigned",
    "office.case_status.supplier_contacted": "Supplier contacted", "office.case_status.pending_supplier": "Waiting on supplier",
    "office.case_status.pending_payment": "Waiting for payment", "office.case_status.in_progress": "In progress",
    "office.case_status.resolved": "Resolved", "office.case_status.disputed": "Disputed",
    "office.case_status.escalated": "Escalated", "office.case_status.cancelled": "Cancelled",
    "office.audit.target.profile_change": "Profile change", "office.audit.target.staff_role": "Staff role",
    "office.audit.target.case": "Case", "office.audit.target.query": "Support query",
    "office.audit.target.council_message": "Council message", "office.audit.target.report": "Citizen report",
    "office.audit.target.id_recovery": "ID recovery", "office.audit.target.account_recovery": "Account recovery",
    "office.audit.target.account_id_request": "Account ID", "office.audit.target.local_area_move": "Local Area move",
    "office.audit.target.nomination": "Nomination", "office.audit.target.logout_review": "Review",
    "office.audit.target.q_card": "Q-Card",
    "office.audit.action.grant_role": "granted role", "office.audit.action.revoke_role": "removed role",
    "office.audit.action.reset_pin": "reset PIN", "office.audit.action.mark_paid": "marked paid",
    "office.audit.action.mark_free": "marked free", "office.audit.action.mark_delivered": "marked delivered",
    "office.contact.phone": "Phone", "office.contact.email": "Email", "office.contact.member_private_id": "Member Private ID",
    "office.q.cat.account": "account", "office.q.cat.karma": "Karma", "office.q.cat.wallet": "wallet",
    "office.q.cat.query": "question", "office.q.cat.complaint": "complaint", "office.q.cat.proposal": "proposal",
    "office.q.cat.account_recovery": "account recovery", "office.q.cat.other": "other",
})

# Q-Cards tool: card and payment status values (q_card_core).
KEYS.update({
    "office.qc.status.pending_payment": "waiting for payment",
    "office.qc.status.active": "active",
    "office.qc.status.revoked": "revoked",
    "office.qc.status.replaced": "replaced",
    "office.qc.pay.unpaid": "unpaid",
    "office.qc.pay.paid": "paid",
    "office.qc.pay.free": "free",
})

# Members under 18 (2026-12-24, minor_core): the Under-18 requests queue.
KEYS.update({
    "office.queue.minor": "Under-18 requests",
    "office.row.minor_guardian": "Confirm guardian: {guardian}",
    "office.row.minor_spend": "Spend request: {amount} Qoins",
    "office.source.minor_guardian": "Guardian confirmation",
    "office.source.minor_spend": "Spend request",
    "office.row.minor_age_check": "Date of birth change across age {lines}",
    "office.source.minor_age_check": "Date of birth: second approval",
    "office.audit.target.minor_age_check": "Date of birth second approval",
    "office.audit.action.first_approve": "gave first approval",
    "office.audit.target.minor_guardian": "Guardian link",
    "office.audit.target.minor_spend": "Spend request",
    "office.audit.action.approve": "approved",
    "office.audit.action.decline": "declined",
    "office.audit.action.end_guardian": "ended guardian link",
})
