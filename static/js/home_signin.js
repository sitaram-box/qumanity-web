/**
 * home_signin.js — the homepage's inline sign-in box (hero right column).
 *
 * This is the only sign-in entry point on the site now (the nav/footer "Login"
 * links are gone) -- reuses /login's own validation and POST /login call
 * almost verbatim, just against this box's own field ids, plus a small
 * expand/collapse for the "Forgot Private ID or PIN?" button.
 */
(function () {
  "use strict";

  var form = document.getElementById("hm-login-form");
  if (!form) return;
  var errorEl = document.getElementById("hm-login-error");
  var privateIdField = document.getElementById("hm-field-private-id");
  // Messages come from the catalog (signin.*). The server's English error is not shown: its HTTP
  // status says which message fits (401 wrong ID or PIN, 429 too many tries).
  function T(key, fallback) { return window.QM && QM.i18n ? QM.i18n.t(key, fallback) : fallback; }
  function failMessage(status) {
    if (status === 401) return T("signin.invalid", "Invalid Private ID or PIN");
    if (status === 429) return T("signin.too_many", "Too many wrong PINs. Try again in a few minutes.");
    return T("signin.failed", "Sign-in failed. Please try again.");
  }
  var PIN_RE = /^(?=.*[A-Za-z0-9])[A-Za-z0-9!@#$%^&*()_+\-=\[\]{}|;:'",.<>/?]{5}$/;
  // Remembered Private ID (2026-12-01, Layout & Flow fixes): shared with the About page's Sign In
  // popup (about_signin.js), same localStorage key -- a successful sign-in from EITHER one fills
  // the other's Private ID field automatically next time.
  var REMEMBER_KEY = "qm_last_private_id";
  try {
    var remembered = localStorage.getItem(REMEMBER_KEY);
    if (remembered) privateIdField.value = remembered;
  } catch (e) {
    // Private browsing / blocked storage -- sign-in still works, just without prefill.
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    errorEl.hidden = true;
    var privateId = privateIdField.value.trim();
    var pin = document.getElementById("hm-field-pin").value;
    if (!PIN_RE.test(pin)) {
      errorEl.textContent = T("signin.pin_format", "PIN must be 5 characters. It can include numbers, letters, or special characters — but not all special characters.");
      errorEl.hidden = false;
      return;
    }
    fetch("/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ private_id: privateId, pin: pin.trim() }),
    })
      .then(function (res) {
        return res.json().then(function (body) { return { ok: res.ok, status: res.status, body: body }; });
      })
      .then(function (result) {
        if (!result.ok) { var err = new Error(failMessage(result.status)); err.fromServer = true; throw err; }
        try {
          localStorage.setItem(REMEMBER_KEY, privateId);
        } catch (e) {
          // Storage unavailable -- sign-in itself still succeeds, just nothing to prefill next time.
        }
        window.location.href = result.body.redirect;
      })
      .catch(function (err) {
        // A network or parse failure has no status of its own: show the general message.
        errorEl.textContent = err && err.fromServer ? err.message : failMessage(0);
        errorEl.hidden = false;
      });
  });

  var forgotBtn = document.getElementById("hm-forgot-btn");
  var forgotLinks = document.getElementById("hm-forgot-links");
  if (forgotBtn && forgotLinks) {
    forgotBtn.addEventListener("click", function () {
      var opening = forgotLinks.hidden;
      forgotLinks.hidden = !opening;
      forgotBtn.setAttribute("aria-expanded", opening ? "true" : "false");
    });
  }
})();
