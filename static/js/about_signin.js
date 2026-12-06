/**
 * about_signin.js — the About page's Sign In popup (2026-12-01, Layout & Flow fixes).
 *
 * The old "Login" buttons on this page linked straight to the now-retired /login page. All 3 of
 * them (.ab-login-trigger: the header button plus the two in-page CTA buttons) now open the SAME
 * shared popup (#ab-login-popup), repositioned under whichever one was clicked. Reuses /login's
 * own POST contract almost verbatim (same fields, same JSON body/response shape) -- see
 * home_signin.js, the homepage hero's equivalent, which this mirrors.
 */
(function () {
  "use strict";

  var popup = document.getElementById("ab-login-popup");
  var form = document.getElementById("ab-login-form");
  if (!popup || !form) return;

  var errorEl = document.getElementById("ab-login-error");
  var privateIdField = document.getElementById("ab-field-private-id");
  var pinField = document.getElementById("ab-field-pin");
  // Messages come from the catalog (signin.*). The server's English error is not shown: its HTTP
  // status says which message fits (401 wrong ID or PIN, 429 too many tries).
  function T(key, fallback) { return window.QM && QM.i18n ? QM.i18n.t(key, fallback) : fallback; }
  function failMessage(status) {
    if (status === 401) return T("signin.invalid", "Invalid Private ID or PIN");
    if (status === 429) return T("signin.too_many", "Too many wrong PINs. Try again in a few minutes.");
    return T("signin.failed", "Sign-in failed. Please try again.");
  }
  var PIN_RE = /^(?=.*[A-Za-z0-9])[A-Za-z0-9!@#$%^&*()_+\-=\[\]{}|;:'",.<>/?]{5}$/;
  var REMEMBER_KEY = "qm_last_private_id";
  var openTrigger = null;

  function closePopup() {
    popup.hidden = true;
    openTrigger = null;
  }

  function openPopup(trigger) {
    var wasOpenForThisTrigger = !popup.hidden && openTrigger === trigger;
    closePopup();
    if (wasOpenForThisTrigger) return; // clicking the same open trigger again just closes it

    errorEl.hidden = true;
    var remembered = "";
    try {
      remembered = localStorage.getItem(REMEMBER_KEY) || "";
    } catch (e) {
      // Private browsing / blocked storage -- popup still works, just without prefill.
    }
    privateIdField.value = remembered;
    pinField.value = "";

    // popup.offsetWidth would read 0 here -- the element is still `hidden` at this point, so it
    // has no box to measure yet. Use the CSS width (about.css's .ab-login-popup) directly instead.
    var POPUP_WIDTH = 280;
    var rect = trigger.getBoundingClientRect();
    popup.style.top = (rect.bottom + 8) + "px";
    // Right-align the popup's right edge with the trigger's right edge, but never run off the
    // left or right edge of a narrow viewport.
    var left = Math.min(Math.max(12, rect.right - POPUP_WIDTH), window.innerWidth - POPUP_WIDTH - 12);
    popup.style.left = left + "px";
    popup.hidden = false;
    openTrigger = trigger;
    (remembered ? pinField : privateIdField).focus();
  }

  document.querySelectorAll(".ab-login-trigger").forEach(function (trigger) {
    trigger.addEventListener("click", function (e) {
      e.preventDefault();
      openPopup(trigger);
    });
  });

  document.addEventListener("click", function (e) {
    if (popup.hidden) return;
    if (popup.contains(e.target) || e.target.classList.contains("ab-login-trigger")) return;
    closePopup();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") closePopup();
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    errorEl.hidden = true;
    var privateId = privateIdField.value.trim();
    var pin = pinField.value;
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
})();
