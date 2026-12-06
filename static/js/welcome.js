/**
 * welcome.js — the first-day welcome on the Dashboard (2026-12-02 registration redesign, commit 3).
 *
 * Shown once, to a new member, the first time their Dashboard opens after "Create my account"
 * (user_onboarding.welcome_status = "pending", set by api_auth_register). Three full-screen scenes:
 *   1. "Welcome to Qumanity, <name>." -- you are now part of a live, transparent record of humanity
 *   2. The 9-Qoin welcome bonus, glowing -- held until the Getting started checklist is finished
 *   3. "Keep your key" -- the Private ID, Copy / Save as image, the warning, and the member types
 *      its last 3 digits to prove they saved it
 * Then POST /api/onboarding/welcome marks it done and the guided tour starts (tutorial.js).
 *
 * The Private ID comes from this tab's sessionStorage ("qm_welcome_code", left by register.js and
 * deleted here). Where it isn't there (another device, a closed tab) the member types their PIN and
 * it comes from POST /api/user/private-code, the same way the Private tab reveals it.
 * Every piece of text goes in through textContent.
 */
(function () {
  "use strict";

  var root = document.getElementById("qm-welcome");
  if (!root) return;
  var BONUS = 9;
  var firstName = root.getAttribute("data-first-name") || "";
  var code = null;
  try { code = sessionStorage.getItem("qm_welcome_code"); } catch (e) {}

  // The Dashboard's own translations (qm_i18n.js), with English as the fallback.
  function T(key, fallback) { return window.qmTr ? window.qmTr(key, fallback) : fallback; }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function grouped(c) { return String(c).replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3"); }

  var scenes = [], dots = [], index = 0;

  function build() {
    root.hidden = false;
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-labelledby", "qm-wel-title-0");
    root.appendChild(el("div", "qm-wel-sky"));
    root.appendChild(el("div", "qm-wel-horizon"));
    var stage = el("div", "qm-wel-stage");
    root.appendChild(stage);

    // ---- 1. Welcome ----
    var s1 = el("section", "qm-wel-scene");
    var h1 = el("h2", "qm-wel-title", T("wel_title", "Welcome to Qumanity, {name}.").replace("{name}", firstName || T("wel_friend", "friend")));
    h1.id = "qm-wel-title-0";
    s1.appendChild(h1);
    s1.appendChild(el("p", "qm-wel-lead", T("wel_lead", "You are now part of a live, transparent record of humanity.")));
    s1.appendChild(el("p", "qm-wel-text", T("wel_text", "Where you were born and where you live now place you on it. What you do here is written into it, for your village and for the world to see.")));
    s1.appendChild(actions(T("wel_continue", "Continue"), next));
    scenes.push(s1);

    // ---- 2. The welcome bonus (held until Getting started is done) ----
    var s2 = el("section", "qm-wel-scene");
    var coin = el("div", "qm-wel-coin");
    coin.setAttribute("aria-hidden", "true");
    coin.appendChild(el("span", "qm-wel-coin-n", String(BONUS)));
    coin.appendChild(el("span", "qm-wel-coin-u", "Qoins"));
    s2.appendChild(coin);
    var h2 = el("h2", "qm-wel-title", T("wel_bonus_title", "{n} Qoins are waiting for you").replace("{n}", BONUS));
    h2.id = "qm-wel-title-1";
    s2.appendChild(h2);
    s2.appendChild(el("p", "qm-wel-lead", T("wel_bonus_lead", "Finish Getting started on your Dashboard and they are yours. Skip it now and pick up where you left off any time.")));
    s2.appendChild(el("p", "qm-wel-text", T("wel_bonus_text", "Qoins are earned through service. You can use them to buy and sell goods, request services, or support your community.")));
    s2.appendChild(actions(T("wel_continue", "Continue"), next));
    scenes.push(s2);

    // ---- 3. Keep your key ----
    scenes.push(keyScene());

    var nav = el("div", "qm-wel-dots");
    scenes.forEach(function (s, i) {
      s.hidden = i !== 0;
      stage.appendChild(s);
      var d = el("i");
      nav.appendChild(d);
      dots.push(d);
    });
    root.appendChild(nav);
    document.documentElement.classList.add("qm-wel-lock");
    show(0);
  }

  function actions(label, onClick) {
    var row = el("div", "qm-wel-actions");
    var b = el("button", "qm-wel-btn", label);
    b.type = "button";
    b.addEventListener("click", onClick);
    row.appendChild(b);
    return row;
  }

  function show(i) {
    index = i;
    scenes.forEach(function (s, j) {
      s.hidden = j !== i;
      if (j === i) { s.classList.remove("is-in"); void s.offsetWidth; s.classList.add("is-in"); }
    });
    dots.forEach(function (d, j) { d.classList.toggle("is-on", j <= i); });
    root.setAttribute("aria-labelledby", "qm-wel-title-" + i);
    root.classList.toggle("is-bonus", i === 1);
    root.classList.toggle("is-key", i === 2);
    var focus = scenes[i].querySelector(i === 2 ? "input:not([hidden]), .qm-wel-btn" : ".qm-wel-btn");
    if (focus) setTimeout(function () { focus.focus(); }, 60);
  }
  function next() { show(Math.min(index + 1, scenes.length - 1)); }

  function keyScene() {
    var s = el("section", "qm-wel-scene qm-wel-keyscene");
    var h = el("h2", "qm-wel-title", T("wel_key_title", "Keep your key"));
    h.id = "qm-wel-title-2";
    s.appendChild(h);
    s.appendChild(el("p", "qm-wel-lead", T("wel_key_lead", "This is your Private ID. You sign in with it and your PIN.")));

    var card = el("div", "qm-wel-idcard");
    card.appendChild(el("small", "", T("wel_key_label", "Your Private ID")));
    var num = el("p", "qm-wel-idnum");
    card.appendChild(num);
    var tools = el("div", "qm-wel-idtools");
    var copyBtn = el("button", "qm-wel-link", T("wel_copy", "Copy"));
    copyBtn.type = "button";
    var saveBtn = el("button", "qm-wel-link", T("wel_save", "Save as image"));
    saveBtn.type = "button";
    tools.appendChild(copyBtn); tools.appendChild(saveBtn);
    card.appendChild(tools);

    // Shown instead of the number when it has to be fetched with the PIN.
    var pinRow = el("form", "qm-wel-pin");
    var pinInput = el("input");
    pinInput.type = "password"; pinInput.maxLength = 5; pinInput.autocomplete = "current-password";
    pinInput.placeholder = T("wel_pin_ph", "Your PIN");
    pinInput.setAttribute("aria-label", T("wel_pin_ph", "Your PIN"));
    var pinBtn = el("button", "qm-wel-link", T("wel_pin_show", "Show my ID"));
    pinBtn.type = "submit";
    pinRow.appendChild(pinInput); pinRow.appendChild(pinBtn);
    var pinMsg = el("p", "qm-wel-err");
    pinMsg.hidden = true;
    card.appendChild(pinRow); card.appendChild(pinMsg);
    s.appendChild(card);

    s.appendChild(el("p", "qm-wel-warn", T("wel_key_warn", "Your Private ID and PIN open your account. Qumanity will never ask you for them. Don't share them with anyone.")));

    var check = el("div", "qm-wel-check");
    var lbl = el("label", "", T("wel_key_check", "Type the last 3 digits of your Private ID to show you saved it"));
    lbl.setAttribute("for", "qm-wel-last3");
    check.appendChild(lbl);
    var last3 = el("input", "qm-wel-last3");
    last3.id = "qm-wel-last3";
    last3.type = "text"; last3.inputMode = "numeric"; last3.maxLength = 3; last3.autocomplete = "off";
    last3.setAttribute("pattern", "[0-9]*");
    check.appendChild(last3);
    var err = el("p", "qm-wel-err", T("wel_key_wrong", "That doesn't match. Look at the last 3 digits above."));
    err.hidden = true;
    check.appendChild(err);
    s.appendChild(check);

    var row = actions(T("wel_open", "Open my Dashboard"), finish);
    var go = row.querySelector("button");
    go.disabled = true;
    s.appendChild(row);

    function setCode(c) {
      code = String(c);
      num.textContent = grouped(code);
      num.hidden = false; tools.hidden = false; pinRow.hidden = true; pinMsg.hidden = true;
      try { sessionStorage.removeItem("qm_welcome_code"); } catch (e) {}
    }
    if (code && /^\d{9}$/.test(code)) setCode(code);
    else { num.hidden = true; tools.hidden = true; }

    pinRow.addEventListener("submit", function (e) {
      e.preventDefault();
      fetch("/api/user/private-code", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin: pinInput.value }) })
        .then(function (r) { return r.json().then(function (b) { return { ok: r.ok, body: b }; }); })
        .then(function (res) {
          if (!res.ok) throw new Error(res.body.error || "");
          setCode(res.body.private_code);
          last3.focus();
        })
        .catch(function (e2) { pinMsg.textContent = e2.message || T("wel_pin_wrong", "That PIN is not correct"); pinMsg.hidden = false; });
    });

    copyBtn.addEventListener("click", function () {
      if (!code || !navigator.clipboard) return;
      navigator.clipboard.writeText(code).then(function () {
        copyBtn.textContent = T("wel_copied", "Copied");
        setTimeout(function () { copyBtn.textContent = T("wel_copy", "Copy"); }, 1600);
      }).catch(function () {});
    });
    saveBtn.addEventListener("click", function () { if (code) saveImage(code); });

    last3.addEventListener("input", function () {
      last3.value = last3.value.replace(/\D/g, "").slice(0, 3);
      var ok = !!code && last3.value === code.slice(-3);
      go.disabled = !ok;
      err.hidden = ok || last3.value.length < 3;
      last3.classList.toggle("is-ok", ok);
      last3.classList.toggle("is-bad", !ok && last3.value.length === 3);
      if (ok) go.focus();
    });
    return s;
  }

  // A plain card image the member can keep in their photos.
  function saveImage(c) {
    var cv = document.createElement("canvas");
    cv.width = 900; cv.height = 480;
    var g = cv.getContext("2d");
    var bg = g.createLinearGradient(0, 0, 900, 480);
    bg.addColorStop(0, "#1d1a10"); bg.addColorStop(1, "#121433");
    g.fillStyle = bg; g.fillRect(0, 0, 900, 480);
    g.strokeStyle = "#d4af37"; g.lineWidth = 4; g.strokeRect(24, 24, 852, 432);
    g.fillStyle = "#f5f5dc"; g.font = "600 34px Georgia, serif"; g.fillText("Qumanity", 64, 100);
    g.fillStyle = "#a0a0b0"; g.font = "26px sans-serif"; g.fillText(T("wel_key_label", "Your Private ID"), 64, 200);
    g.fillStyle = "#d4af37"; g.font = "700 84px Georgia, serif"; g.fillText(grouped(c), 64, 300);
    g.fillStyle = "#ffd2a1"; g.font = "22px sans-serif";
    g.fillText(T("wel_img_warn", "Keep this private. Qumanity will never ask for it."), 64, 400);
    var a = document.createElement("a");
    a.download = "qumanity-private-id.png";
    a.href = cv.toDataURL("image/png");
    document.body.appendChild(a); a.click(); a.remove();
  }

  function finish() {
    fetch("/api/onboarding/welcome", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(function () {});
    root.classList.add("is-leaving");
    setTimeout(function () {
      root.hidden = true;
      root.textContent = "";
      document.documentElement.classList.remove("qm-wel-lock");
      if (window.QumanityTutorial && !window.QumanityTutorial.done) window.QumanityTutorial.start();
    }, 450);
  }

  // Wait for the page's words (qm_i18n.js), so nothing here shows in English first (localization Step 4).
  var wordsReady = window.QM && QM.i18n && QM.i18n.ready ? QM.i18n.ready.catch(function () {}) : Promise.resolve();
  Promise.all([fetch("/api/onboarding").then(function (r) { return r.json(); }), wordsReady]).then(function (res) {
    var d = res[0];
    if (d.welcome !== "pending") return;
    if (window.QumanityTutorial) window.QumanityTutorial.done = !!d.tour;
    build();
  }).catch(function () {});
})();
