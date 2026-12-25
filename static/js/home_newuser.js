/**
 * home_newuser.js — "Create your account" on the homepage (UI/UX Phase 1, 2026-12-26).
 *
 * The button opens a native <dialog>: "Are you creating your own account, or someone else's?"
 *   - My own account       -> /register (a plain link, so it also works without this script)
 *   - Someone else's       -> the helper guidance: enter your own 12-digit Public ID in
 *                             "Referred by" (1 Qoin to the referrer, 10 for approved partners
 *                             once that programme opens; the new member's own welcome Qoins),
 *                             then "Continue to registration" (/register?helper=1) or
 *                             "I'm a member: sign in first", which closes the dialog, puts the
 *                             cursor in the Private ID line and makes home_signin.js open
 *                             /register?assist=1 after the sign-in (sessionStorage
 *                             qm_after_signin = "assist").
 * Without JavaScript, or in a browser with no <dialog>, the button is just a link to /register.
 */
(function () {
  "use strict";

  var openBtn = document.getElementById("hm-new-open");
  var dialog = document.getElementById("hm-new");
  if (!openBtn || !dialog || typeof dialog.showModal !== "function") return;
  var otherBtn = document.getElementById("hm-new-other");
  var guide = document.getElementById("hm-new-guide");
  var signinBtn = document.getElementById("hm-new-signin");

  function reset() {
    guide.hidden = true;
    otherBtn.setAttribute("aria-expanded", "false");
  }

  openBtn.addEventListener("click", function (e) {
    e.preventDefault();
    reset();
    dialog.showModal();
    openBtn.setAttribute("aria-expanded", "true");
  });
  dialog.addEventListener("close", function () {
    openBtn.setAttribute("aria-expanded", "false");
  });
  // A click on the backdrop (outside the dialog box) closes it.
  dialog.addEventListener("click", function (e) {
    if (e.target !== dialog) return;
    var r = dialog.getBoundingClientRect();
    var inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    if (!inside) dialog.close();
  });

  otherBtn.addEventListener("click", function () {
    var opening = guide.hidden;
    guide.hidden = !opening;
    otherBtn.setAttribute("aria-expanded", opening ? "true" : "false");
    if (opening) {
      var first = document.getElementById("hm-new-continue");
      if (first) first.focus();
    }
  });

  if (signinBtn) {
    signinBtn.addEventListener("click", function () {
      dialog.close();
      try { sessionStorage.setItem("qm_after_signin", "assist"); } catch (e) { /* storage off */ }
      document.dispatchEvent(new CustomEvent("qm:after-signin"));
      var id = document.getElementById("hm-field-private-id");
      if (id) id.focus();
    });
  }
})();
