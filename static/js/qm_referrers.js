/* qm_referrers.js -- members saved on this device for quick "Referred by" (owner, 2026-12-26).
 *
 * When a member ticks "Remember my ID on this device" and signs in, the homepage keeps a small
 * card for them here: name, 12-digit Public ID and Account ID -- never a Private ID or PIN.
 * Registration's "Referred by" box lists these cards, so a helper registering several people
 * back to back taps their own name instead of typing their Public ID each time.
 *
 * - Saved only after a successful sign-in with the tick; signing in without the tick removes
 *   that member's card. Each card can also be removed from the list on the Registration page.
 * - Kept in localStorage (qm_referrers), so it stays after sign-out and after the 10-minute tablet
 *   sign-out; it is just a shortcut: the server still checks every Referred by Public ID.
 * - At most MAX cards, newest first.
 */
(function () {
  "use strict";
  var KEY = "qm_referrers";
  var MAX = 12;

  function clean(c) {
    if (!c || typeof c !== "object") return null;
    var pid = String(c.public_id || "").replace(/\D/g, "");
    if (pid.length !== 12) return null;
    return {
      name: String(c.name || "").slice(0, 80),
      public_id: pid,
      account_id: String(c.account_id || "").slice(0, 40),
      saved_at: Number(c.saved_at) || 0,
    };
  }
  function list() {
    try {
      var raw = JSON.parse(localStorage.getItem(KEY) || "[]");
      return Array.isArray(raw) ? raw.map(clean).filter(Boolean) : [];
    } catch (e) { return []; }
  }
  function write(cards) {
    try {
      if (cards.length) localStorage.setItem(KEY, JSON.stringify(cards.slice(0, MAX)));
      else localStorage.removeItem(KEY);
    } catch (e) { /* storage off: nothing is remembered */ }
  }
  function save(card) {
    var c = clean(card);
    if (!c) return;
    c.saved_at = Date.now();
    write([c].concat(list().filter(function (x) { return x.public_id !== c.public_id; })));
  }
  function remove(publicId) {
    var pid = String(publicId || "").replace(/\D/g, "");
    write(list().filter(function (x) { return x.public_id !== pid; }));
  }
  window.QMReferrers = { list: list, save: save, remove: remove, KEY: KEY, MAX: MAX };
})();
