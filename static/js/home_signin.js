/**
 * home_signin.js — the homepage sign-in (UI/UX Phase 1, 2026-12-26).
 *
 * The homepage IS the sign-in. Same contract as before: POST /login with
 * {private_id, pin}, then go where the server says (the Dashboard). New here:
 *   - the 9-digit Private ID and the 5-character PIN are drawn as slots and boxes over the
 *     same real inputs (.js-slots on the form; without JavaScript they are plain fields);
 *   - the PIN appears once 9 digits are in, or straight away for a remembered Private ID;
 *   - a show/hide eye for the PIN (owner decision D7);
 *   - after a wrong PIN (401) or the 5-try lock (429) both Forgot links open at once. The message
 *     never says which half was wrong, same as the server;
 *   - the Q icon's pupils look towards the field being typed in and its eyes close while the PIN
 *     box has focus (not for prefers-reduced-motion).
 * The Private ID is remembered (localStorage qm_last_private_id) only when the member ticks
 * "Remember my ID on this device" (off by default; shared tablets, owner 2026-12-26). The tick
 * itself is kept in qm_remember_id. An ID saved by the old always-remember code, without that
 * tick, is cleared on the first visit. The same tick also saves the member's name, Public ID and
 * Account ID for Registration's "Referred by" list (qm_referrers.js); signing in without it
 * removes them.
 *
 * "I'm a member: sign in first" in the Create-account dialog (home_newuser.js) sets
 * sessionStorage qm_after_signin = "assist": after a good sign-in the member goes to
 * /register?assist=1 (Register a new member: they are recorded as the referrer and stay signed
 * in) instead of the Dashboard. Only that one fixed path is ever used, never a stored URL.
 */
(function () {
  "use strict";

  var form = document.getElementById("hm-login-form");
  if (!form) return;
  var errorEl = document.getElementById("hm-login-error");
  var idField = document.getElementById("hm-field-private-id");
  var pinField = document.getElementById("hm-field-pin");
  var pinWrap = document.getElementById("hm-pin-wrap");
  var eyeBtn = document.getElementById("hm-pin-eye");
  var forgotBtn = document.getElementById("hm-forgot-btn");
  var forgotLinks = document.getElementById("hm-forgot-links");
  var idLabel = idField.closest(".hm-field");
  var pinLabel = pinField.closest(".hm-field");
  var slots = idLabel.querySelectorAll(".hm-slots i");
  var boxes = pinLabel.querySelectorAll(".hm-boxes i");
  var q = document.querySelector("#hm-q .qe");
  var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var body = document.body;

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
  var REMEMBER_OK_KEY = "qm_remember_id";
  var rememberBox = document.getElementById("hm-remember");
  var AFTER_KEY = "qm_after_signin";
  var afterNote = document.getElementById("hm-after");
  var afterCancel = document.getElementById("hm-after-cancel");
  function afterAssist() { try { return sessionStorage.getItem(AFTER_KEY) === "assist"; } catch (e) { return false; } }
  function drawAfter() { if (afterNote) afterNote.hidden = !afterAssist(); }
  if (afterCancel) afterCancel.addEventListener("click", function () {
    try { sessionStorage.removeItem(AFTER_KEY); } catch (e) { /* storage off */ }
    drawAfter();
  });
  document.addEventListener("qm:after-signin", drawAfter);
  drawAfter();

  form.classList.add("js-slots");
  idField.setAttribute("maxlength", "11");  // "583 294 017" pasted with spaces still fits

  // ---- drawing the slots and boxes ----
  var showPin = false;
  function digits() { return idField.value.replace(/\D/g, "").slice(0, 9); }
  function drawId() {
    var d = digits();
    if (idField.value !== d) idField.value = d;
    for (var i = 0; i < slots.length; i++) {
      slots[i].textContent = d.charAt(i);
      slots[i].classList.toggle("is-filled", i < d.length);
      slots[i].classList.toggle("is-next", i === Math.min(d.length, 8) && d.length < 9);
    }
    if (d.length === 9) revealPin(document.activeElement === idField);
    else hidePin();
    drawExtras();
    look();
  }
  function drawPin() {
    var v = pinField.value;
    for (var i = 0; i < boxes.length; i++) {
      boxes[i].textContent = i < v.length ? (showPin ? v.charAt(i) : "•") : "";
      boxes[i].classList.toggle("is-filled", i < v.length);
      boxes[i].classList.toggle("is-next", i === Math.min(v.length, 4) && v.length < 5);
    }
    look();
  }
  function revealPin(focusIt) {
    idOk = true;
    if (submitBtn) submitBtn.disabled = false;
    if (!form.classList.contains("pin-later")) return;
    form.classList.remove("pin-later");
    body.classList.add("is-pin");
    if (focusIt) pinField.focus();
  }
  var idOk = false;
  var submitBtn = form.querySelector(".hm-submit");
  // Editing the Private ID back below 9 digits hides the PIN again (owner 27 Dec 2026: show only
  // what is needed).
  function hidePin() {
    idOk = false;
    if (body.classList.contains("is-error")) clearError();
    if (submitBtn) submitBtn.disabled = true;
    if (form.classList.contains("pin-later")) return;
    form.classList.add("pin-later");
    body.classList.remove("is-pin");
    pinField.value = "";
    drawPin();
  }
  // "Remember my ID" shows only once the ID and the full PIN are in, just before Sign in.
  var rememberRow = rememberBox ? rememberBox.closest(".hm-remember") : null;
  function drawExtras() {
    if (rememberRow) rememberRow.hidden = !(idOk && digits().length === 9 && pinField.value.length === 5);
  }

  // ---- the eyes ----
  function look() {
    if (!q || still) return;
    var active = document.activeElement;
    var x = 0, y = 0;
    if (active === idField) { x = -16 + 32 * (digits().length / 9); y = -12; }
    else if (active === pinField) { x = -10 + 20 * (pinField.value.length / 5); y = -16; }
    q.style.setProperty("--qe-x", x.toFixed(1) + "px");
    q.style.setProperty("--qe-y", y.toFixed(1) + "px");
    // The eyes stay open while the PIN is typed too (owner 2026-12-25: closed eyes read as unclear).
    q.classList.remove("is-closed");
  }

  [[idField, idLabel], [pinField, pinLabel]].forEach(function (pair) {
    pair[0].addEventListener("focus", function () { pair[1].classList.add("is-focus"); look(); });
    pair[0].addEventListener("blur", function () { pair[1].classList.remove("is-focus"); look(); });
  });
  // ---- typing on a touch screen (phones, tablets, the app) ----
  // The on-screen keyboard covers roughly the bottom 45% of the screen. While the ID or PIN has
  // focus on a touch device, body.hm-typing lifts the sign-in into the top part of the screen
  // (Q beside the fields on a landscape screen, a small Q above them on a portrait one) and hides
  // what is not needed for typing. The screen's own shape decides, not the viewport's, because
  // the keyboard can make a portrait viewport look landscape.
  var coarse = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  var signinSlot = document.getElementById("hm-signin-slot");
  var typingTimer = 0;
  function setTyping(on) {
    clearTimeout(typingTimer);
    if (on) {
      body.classList.add("hm-typing");
      body.classList.toggle("hm-typing-wide", screen.width > screen.height);
      return;
    }
    // Wait a moment: focus may be moving to the PIN or the Sign in button, and the layout must
    // not jump under a finger that is about to tap.
    typingTimer = setTimeout(function () {
      if (signinSlot && signinSlot.contains(document.activeElement)) return;
      body.classList.remove("hm-typing", "hm-typing-wide");
    }, 200);
  }
  if (coarse) {
    [idField, pinField].forEach(function (f) {
      f.addEventListener("focus", function () { setTyping(true); });
      f.addEventListener("blur", function () { setTyping(false); });
    });
    if (signinSlot) signinSlot.addEventListener("focusout", function () { setTyping(false); });
    window.addEventListener("orientationchange", function () {
      if (body.classList.contains("hm-typing")) setTimeout(function () { setTyping(true); }, 300);
    });
  }

  idField.addEventListener("input", drawId);
  pinField.addEventListener("input", function () {
    if (pinField.value.length > 5) pinField.value = pinField.value.slice(0, 5);
    drawPin();
    drawExtras();
  });
  // Backspace in an empty PIN goes back to the Private ID.
  pinField.addEventListener("keydown", function (e) {
    if (e.key === "Backspace" && !pinField.value) { idField.focus(); }
  });
  // The cursor always sits at the end: the slots show one string, not an editable middle.
  [idField, pinField].forEach(function (f) {
    f.addEventListener("click", function () { var n = f.value.length; try { f.setSelectionRange(n, n); } catch (e) { /* type=password */ } });
  });

  // Owner 27 Dec 2026: the PIN shows only while the eye is held (finger, mouse or Space/Enter),
  // and hides the moment it is let go. A tap alone never leaves it showing.
  if (eyeBtn) {
    var holdLabel = T("home.signin.hold_pin", "Hold to show PIN");
    eyeBtn.setAttribute("aria-label", holdLabel);
    eyeBtn.setAttribute("title", holdLabel);
    eyeBtn.setAttribute("data-i18n-attr", "aria-label:home.signin.hold_pin|title:home.signin.hold_pin");
    var setShown = function (on) {
      if (showPin === on) return;
      showPin = on;
      eyeBtn.setAttribute("aria-pressed", on ? "true" : "false");
      pinField.type = on ? "text" : "password";
      drawPin();
    };
    var show = function (e) {
      if (e && e.cancelable) e.preventDefault(); // keep focus (and the phone keyboard) in the PIN field
      if (e && e.pointerId != null && eyeBtn.setPointerCapture) { try { eyeBtn.setPointerCapture(e.pointerId); } catch (x) { /* old browser */ } }
      setShown(true);
      pinField.focus();
    };
    var hide = function () { setShown(false); };
    if (window.PointerEvent) {
      eyeBtn.addEventListener("pointerdown", show);
      ["pointerup", "pointercancel", "pointerleave", "lostpointercapture"].forEach(function (ev) { eyeBtn.addEventListener(ev, hide); });
    } else {
      eyeBtn.addEventListener("touchstart", show, { passive: false });
      eyeBtn.addEventListener("mousedown", show);
      ["touchend", "touchcancel", "mouseup", "mouseleave"].forEach(function (ev) { eyeBtn.addEventListener(ev, hide); });
    }
    eyeBtn.addEventListener("keydown", function (e) {
      if (e.key === " " || e.key === "Enter" || e.key === "Spacebar") { e.preventDefault(); if (!e.repeat) setShown(true); }
    });
    eyeBtn.addEventListener("keyup", function (e) {
      if (e.key === " " || e.key === "Enter" || e.key === "Spacebar") { e.preventDefault(); hide(); }
    });
    eyeBtn.addEventListener("click", function (e) { e.preventDefault(); }); // no toggle on click
    eyeBtn.addEventListener("contextmenu", function (e) { e.preventDefault(); }); // long press: no copy menu
    eyeBtn.addEventListener("blur", hide);
    document.addEventListener("visibilitychange", function () { if (document.hidden) hide(); });
    window.addEventListener("blur", hide);
  }

  // ---- start ----
  var remembered = null;
  try {
    if (localStorage.getItem(REMEMBER_OK_KEY) === "1") remembered = localStorage.getItem(REMEMBER_KEY);
    else localStorage.removeItem(REMEMBER_KEY);
  } catch (e) { /* private browsing */ }
  if (rememberBox) rememberBox.checked = !!remembered;
  if (remembered && /^\d{9}$/.test(remembered)) {
    idField.value = remembered;
    body.classList.add("is-pin");
  } else {
    form.classList.add("pin-later");
  }
  if (submitBtn) submitBtn.disabled = true;
  drawId();
  drawPin();
  // Focus the first empty field on a desktop only: on a phone it would throw the keyboard up
  // over the page before the visitor has chosen to sign in.
  if (window.matchMedia && window.matchMedia("(pointer: fine)").matches && !location.hash.replace("#hm-signin-slot", "")) {
    (digits().length === 9 ? pinField : idField).focus({ preventScroll: true });
  }

  // ---- errors and the Forgot links ----
  // Owner 27 Dec 2026: "Forgot Private ID or PIN?" appears only after a wrong ID or PIN.
  var forgotWrap = forgotLinks ? forgotLinks.closest(".hm-forgot") : null;
  if (forgotWrap) forgotWrap.hidden = true;
  function setForgot(open) {
    if (forgotWrap && open) forgotWrap.hidden = false;
    if (!forgotLinks) return;
    forgotLinks.hidden = !open;
    if (forgotBtn) forgotBtn.setAttribute("aria-expanded", open ? "true" : "false");
  }
  if (forgotBtn) forgotBtn.addEventListener("click", function () { setForgot(forgotLinks.hidden); });
  function showError(msg, openForgot) {
    errorEl.textContent = msg;
    errorEl.hidden = false;
    body.classList.add("is-error");
    if (openForgot) {
      setForgot(true);
      if (forgotBtn) forgotBtn.hidden = true;
    }
  }
  function clearError() {
    errorEl.hidden = true;
    body.classList.remove("is-error");
  }

  // ---- submit: the same POST /login as always ----
  var busy = false;
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (busy) return;
    clearError();
    var privateId = digits();
    var pin = pinField.value;
    if (!idOk) return;   // Sign in is off until the PIN boxes are showing
    if (privateId.length !== 9) {
      showError(T("home.signin.id_format", "Your Private ID has 9 digits."), false);
      idField.focus();
      return;
    }
    if (!PIN_RE.test(pin)) {
      revealPin(false);
      showError(T("signin.pin_format", "PIN must be 5 characters. It can include numbers, letters, or special characters — but not all special characters."), false);
      pinField.focus();
      return;
    }
    busy = true;
    form.setAttribute("aria-busy", "true");
    fetch("/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ private_id: privateId, pin: pin.trim(), referrer_card: true }),
    })
      .then(function (res) {
        return res.json().then(function (b) { return { ok: res.ok, status: res.status, body: b }; });
      })
      .then(function (result) {
        if (!result.ok) { var err = new Error(failMessage(result.status)); err.fromServer = true; err.status = result.status; throw err; }
        try {
          var card = result.body.referrer_card;
          if (rememberBox && rememberBox.checked) {
            localStorage.setItem(REMEMBER_KEY, privateId);
            localStorage.setItem(REMEMBER_OK_KEY, "1");
            // Also keep this member's name, Public ID and Account ID for Registration's
            // "Referred by" list (static/js/qm_referrers.js). Never the Private ID or PIN.
            if (card && window.QMReferrers) window.QMReferrers.save(card);
          } else {
            localStorage.removeItem(REMEMBER_KEY);
            localStorage.removeItem(REMEMBER_OK_KEY);
            if (card && window.QMReferrers) window.QMReferrers.remove(card.public_id);
          }
        } catch (e2) { /* storage off: sign-in still works */ }
        var next = result.body.redirect;
        if (afterAssist()) {
          try { sessionStorage.removeItem(AFTER_KEY); } catch (e3) { /* storage off */ }
          next = "/register?assist=1";
        }
        signInMagic(next);
      })
      .catch(function (err) {
        busy = false;
        form.removeAttribute("aria-busy");
        // A network or parse failure has no status of its own: show the general message.
        showError(err && err.fromServer ? err.message : failMessage(0), !!(err && err.fromServer));
        if (err && err.fromServer) {
          // Owner 2026-12-26: a wrong PIN stays in the boxes, in red, until the next key clears it.
          form.classList.add("pin-bad");
        } else {
          pinField.value = "";
        }
        drawPin();
        pinField.focus();
      });
  });

  // A wrong (red) PIN is cleared by the first key typed after it, so the next try starts empty.
  function clearBadPin() {
    if (!form.classList.contains("pin-bad")) return;
    form.classList.remove("pin-bad");
    pinField.value = "";
    drawPin();
  }
  pinField.addEventListener("beforeinput", clearBadPin);
  pinField.addEventListener("keydown", function (e) { if (e.key && e.key.length === 1 || e.key === "Backspace") clearBadPin(); });

  // Owner 2026-12-26: on success the PIN turns green and a short "magic" opens the Dashboard: a
  // deep ocean blue circle (owner 27 Dec) grows out of the Q icon's face and the Q turns once inside it. With reduced
  // motion it is only the green PIN and a short pause.
  function signInMagic(next) {
    form.classList.add("pin-ok");
    var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var go = function () { window.location.href = next; };
    if (still) { setTimeout(go, 400); return; }
    try {
      var q = document.getElementById("hm-q");
      var r = q ? q.getBoundingClientRect() : { left: innerWidth / 2, top: innerHeight / 2, width: 0, height: 0 };
      var cx = r.left + r.width * 0.31, cy = r.top + r.height * 0.43;   // the face, not the feather
      var far = Math.max(Math.hypot(cx, cy), Math.hypot(innerWidth - cx, cy), Math.hypot(cx, innerHeight - cy), Math.hypot(innerWidth - cx, innerHeight - cy));
      var wrap = document.createElement("div");
      wrap.className = "hm-magic";
      wrap.setAttribute("aria-hidden", "true");
      var disc = document.createElement("div");
      disc.className = "hm-magic-disc";
      disc.style.left = cx + "px"; disc.style.top = cy + "px";
      disc.style.setProperty("--hm-magic-scale", String(Math.ceil(far / 20) + 1));
      var qq = document.createElement("div");
      qq.className = "hm-magic-q";
      qq.style.left = cx + "px"; qq.style.top = cy + "px";   // the Q turns where the circle starts
      var svg = q && q.querySelector("svg");
      if (svg) qq.appendChild(svg.cloneNode(true));
      wrap.appendChild(disc); wrap.appendChild(qq);
      document.body.appendChild(wrap);
    } catch (e) { /* no animation: still go */ }
    setTimeout(go, 1250);
  }

  // Coming back with the browser's Back button (page restored from cache): the form is usable again.
  window.addEventListener("pageshow", function () {
    busy = false; form.removeAttribute("aria-busy"); form.classList.remove("pin-ok");
    Array.prototype.forEach.call(document.querySelectorAll(".hm-magic"), function (el) { el.remove(); });
  });
})();

// Owner 27 Dec 2026: on phones and in the app the footer's legal links open from one button.
(function () {
  "use strict";
  var btn = document.getElementById("hm-foot-more");
  var foot = btn && btn.closest(".hm-foot");
  if (!foot) return;
  function set(open) { foot.classList.toggle("is-open", open); btn.setAttribute("aria-expanded", open ? "true" : "false"); }
  btn.addEventListener("click", function (e) { e.stopPropagation(); set(!foot.classList.contains("is-open")); });
  document.addEventListener("click", function (e) { if (!foot.contains(e.target)) set(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") set(false); });
  foot.addEventListener("click", function (e) { if (e.target.tagName === "A") set(false); });
})();
