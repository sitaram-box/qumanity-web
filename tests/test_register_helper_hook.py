"""Verifies the Registration helper hook (UI/UX Phase 1, owner decision 9, 2026-12-26):
/register?helper=1 marks "Referred by" with a note on the Sign-in screen; /register?ref=<12 digits>
fills an empty "Referred by" box; neither applies to ?assist=1; the homepage links to ?helper=1.
Static checks; the browser flow was checked with Playwright (see uiux-phase1/step6/README.md).
Run with: python3 tests/test_register_helper_hook.py
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


js = read("static", "js", "register.js")
en = json.load(open(os.path.join(ROOT, "static", "locales", "en", "register.json"), encoding="utf-8"))
check("helper mode only without ?assist=1", 'var helperMode = !hasHelper && hookParams.get("helper") === "1";' in js)
check("?ref= must be exactly 12 digits", "/^\\d{12}$/.test(refParam)" in js)
check("?ref= never overwrites a typed value", "input.value.trim()) return;" in js)
check("?ref= ignored in the assisted flow", "if (hasHelper || !input" in js)
check("the note opens with the Sign-in screen", 'if (stepName === "signin") { showHelperHook();' in js)
check("the note is translatable", 't("reg_helper_note", "Helping someone join?' in js)
check("ref applied for a new form and a restored draft", js.count("applyRefParam();") >= 3)
check("highlight style present", ".qm-f.qm-f-helper" in read("static", "css", "register.css"))
check("English key in the catalogue", "reg_helper_note" in en)
for lang in ("hi", "or"):
    tr = json.load(open(os.path.join(ROOT, "static", "locales", lang, "register.json"), encoding="utf-8"))
    check(f"{lang} text present", tr.get("reg_helper_note") not in (None, en.get("reg_helper_note")))
print("members saved on this device")
check("register page loads qm_referrers.js before register.js",
      read("templates", "register.html").index("js/qm_referrers.js") < read("templates", "register.html").index("filename='js/register.js'"))
check("saved list opens with the Sign-in screen", "showHelperHook(); renderSavedReferrers();" in js)
check("saved list hidden for ?assist=1 and when the box is hidden", "wrap.hidden || hasHelper || !cards.length" in js)
block = js[js.index("function renderSavedReferrers"):js.index("// ==================== Init")]
check("names are set as text, never as HTML", "innerHTML" not in block and "nm.textContent = c.name" in block)
check("each card can be removed from this device", "window.QMReferrers.remove(c.public_id)" in block)
check("tapping a card fills Referred by", "input.value = c.public_id;" in block)
for k in ("reg_ref_saved_title", "reg_ref_saved_remove"):
    check(f"{k} in English, Hindi and Odia", k in en and all(
        json.load(open(os.path.join(ROOT, "static", "locales", l, "register.json"), encoding="utf-8")).get(k) not in (None, en[k]) for l in ("hi", "or")))
print("hand-over screen after a helper creates an account")
html = read("templates", "register.html")
check("hand-over section in the page, hidden by default", 'id="reg-handover" hidden' in html)
check("old assisted result block removed", 'id="review-result"' not in html and "review-go-dashboard-btn" not in js)
check("helpers get the hand-over, own sign-ups keep the dashboard", "if (result.body.assisted || helperMode) {" in js and "qm_welcome_code" in js)
ho = js[js.index("function showHandover"):js.index("// ==================== Init")] if "// ==================== Init" in js[js.index("function showHandover"):] else js[js.index("function showHandover"):]
check("hand-over text is set as text, never as HTML", "innerHTML" not in ho)
check("a signed-out helper's tablet is signed out of the new account at once", 'if (!hasHelper) {\n      handoverSignOut = fetch("/logout"' in ho)
check("Done wipes the code and the draft", "wipeHandoverCode();" in ho and "sessionStorage.removeItem(DRAFT_KEY)" in ho)
check("leaving the page wipes the code", 'addEventListener("pagehide", wipeHandoverCode)' in ho)
check("Done keeps a signed-in helper signed in", 'if (hasHelper) { window.location.replace("/register?assist=1"); return; }' in ho)
check("Done opens a fresh form with the same referrer", '"/register?helper=1" + (handoverRef ? "&ref=" + handoverRef : "")' in ho)
check("referrer name comes from this device's saved cards, not the server", "window.QMReferrers.list().forEach" in ho)
app = read("app.py")
check("register responses carry public_id and referred", app.count('"referred": referrer_user_id is not None') == 2)
check("a safe retry carries them too", '"public_id": user["public_id_12"], "referred": user["referred_by_user_id"] is not None' in app)
check("Support bubble hidden on the hand-over", 'document.body.classList.add("qm-ho-open")' in ho and "body.qm-ho-open #qs-root { display: none; }" in read("static", "css", "register.css"))
check("helper note follows the saved list", 'note.setAttribute("data-i18n", "reg_helper_note_saved")' in js)
css = read("static", "css", "register.css")
tail = css[css.index("Members saved on this device") if "Members saved on this device" in css else css.index(".qm-ref-saved"):]
check("saved list, helper box and hand-over have square corners", "border-radius: 8px" not in tail and "border-radius: 6px" not in tail)
for k in ("reg_helper_note_saved", "reg_ho_welcome", "reg_ho_label", "reg_ho_note", "reg_ho_done", "reg_ho_referral", "reg_ho_ref_to", "reg_ho_ref_you"):
    check(f"{k} in English, Hindi and Odia", k in en and all(
        json.load(open(os.path.join(ROOT, "static", "locales", l, "register.json"), encoding="utf-8")).get(k) not in (None, en[k]) for l in ("hi", "or")))
check("homepage 'Continue to registration' goes to /register?helper=1", "{{ url_for('register') }}?helper=1" in read("templates", "home.html"))

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
