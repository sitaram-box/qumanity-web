/**
 * home_contact.js — the homepage Contact panel (UI/UX Phase 1 Step 3, 2026-12-25).
 *
 * The Contact icon (href="#contact") opens <dialog id="hm-contact">; /#contact opens it directly,
 * and Escape, the X, a tap on the backdrop or the Back button close it (same pattern as the
 * Statistics panel). Sending posts to the existing POST /api/support/ticket with name, contact,
 * category (query / complaint / proposal), body, page "/" and the "website" honeypot. The reply's
 * ticket_ref (QS-000123) is shown; errors from the server are shown as they come.
 *
 * On a touch screen the on-screen keyboard covers the bottom of the screen without resizing the
 * page, so while the panel is open its height follows window.visualViewport and the focused field
 * is scrolled into the part that stays visible.
 * Without JavaScript the icon is a plain #contact link and nothing opens.
 */
(function () {
  "use strict";

  var dlg = document.getElementById("hm-contact");
  var openLink = document.getElementById("hm-contact-open");
  if (!dlg || typeof dlg.showModal !== "function") return;
  var form = document.getElementById("hm-contact-form");
  var errBox = document.getElementById("hm-c-error");
  var okBox = document.getElementById("hm-c-ok");
  var refEl = document.getElementById("hm-c-ref");
  var sendBtn = document.getElementById("hm-c-send");
  var nameIn = document.getElementById("hm-c-name");
  var contactIn = document.getElementById("hm-c-contact");
  var bodyIn = document.getElementById("hm-c-body");

  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  function showError(msg, field) {
    errBox.textContent = msg;
    errBox.hidden = !msg;
    [nameIn, contactIn, bodyIn].forEach(function (f) { f.removeAttribute("aria-invalid"); });
    if (field) { field.setAttribute("aria-invalid", "true"); field.focus(); }
  }

  var EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  var PHONE = /^\+?[0-9][0-9\s\-()]{6,}$/;

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var name = nameIn.value.trim(), contact = contactIn.value.trim(), body = bodyIn.value.trim();
    if (!name) return showError(T("home.contact.err_name", "Please give your name."), nameIn);
    if (!contact) return showError(T("home.contact.err_contact", "Please give an email address or phone number so we can reply."), contactIn);
    if (!(EMAIL.test(contact) || PHONE.test(contact))) return showError(T("home.contact.err_contact_bad", "Enter a valid email address or phone number."), contactIn);
    if (!body) return showError(T("home.contact.err_body", "Please type your message."), bodyIn);
    showError("");
    var cat = form.querySelector('input[name="category"]:checked');
    sendBtn.disabled = true;
    sendBtn.setAttribute("aria-busy", "true");
    fetch("/api/support/ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        name: name, contact: contact, body: body, page: "/",
        category: cat ? cat.value : "query",
        website: (form.elements.website && form.elements.website.value) || ""
      })
    })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) { showError(res.d.error || T("home.contact.err_send", "The message couldn't be sent just now. Please try again in a moment.")); return; }
        refEl.textContent = res.d.ticket_ref || "";
        form.hidden = true;
        okBox.hidden = false;
        okBox.setAttribute("tabindex", "-1");
        okBox.focus();
      })
      .catch(function () { showError(T("home.contact.err_send", "The message couldn't be sent just now. Please try again in a moment.")); })
      .then(function () { sendBtn.disabled = false; sendBtn.removeAttribute("aria-busy"); });
  });

  document.getElementById("hm-c-again").addEventListener("click", function () {
    bodyIn.value = "";
    okBox.hidden = true;
    form.hidden = false;
    bodyIn.focus();
  });

  // ---- the on-screen keyboard ----
  var vv = window.visualViewport;
  function fitToKeyboard() {
    if (!vv || !dlg.open) return;
    dlg.style.setProperty("--hm-vvh", Math.round(vv.height) + "px");
    dlg.style.setProperty("--hm-vvt", Math.round(vv.offsetTop) + "px");
    // Keyboard up: pin the panel to the top of what is still visible.
    dlg.classList.toggle("is-kb", vv.height < window.innerHeight * 0.85);
  }
  if (vv) { vv.addEventListener("resize", fitToKeyboard); vv.addEventListener("scroll", fitToKeyboard); }
  dlg.addEventListener("focusin", function (e) {
    var t = e.target;
    if (!t || !/^(INPUT|TEXTAREA)$/.test(t.tagName)) return;
    setTimeout(function () { fitToKeyboard(); t.scrollIntoView({ block: "nearest" }); }, 350);
  });

  // ---- opening and closing (/#contact) ----
  var pushedByUs = false;
  function show() {
    if (dlg.open) return;
    showError("");
    dlg.showModal();
    fitToKeyboard();
    if (openLink) openLink.setAttribute("aria-expanded", "true");
    // Desktop: straight into the first empty field. Touch: wait for a tap, or the keyboard
    // would cover the panel before the visitor has read it.
    if (window.matchMedia && window.matchMedia("(pointer: fine)").matches && okBox.hidden) {
      (nameIn.value ? (contactIn.value ? bodyIn : contactIn) : nameIn).focus();
    }
  }
  function hide() { if (dlg.open) dlg.close(); }
  function syncToHash() { if (location.hash === "#contact") show(); else hide(); }
  function closeByUser() {
    if (location.hash === "#contact") {
      if (pushedByUs) { pushedByUs = false; history.back(); return; }
      history.replaceState(null, "", location.pathname + location.search);
    }
    hide();
  }
  if (openLink) openLink.addEventListener("click", function (e) {
    e.preventDefault();
    if (location.hash !== "#contact") { history.pushState(null, "", "#contact"); pushedByUs = true; }
    show();
  });
  document.getElementById("hm-contact-close").addEventListener("click", function (e) { e.preventDefault(); closeByUser(); });
  dlg.addEventListener("cancel", function (e) { e.preventDefault(); closeByUser(); });
  dlg.addEventListener("click", function (e) {
    if (e.target !== dlg) return;
    var r = dlg.getBoundingClientRect();   // the padding is the dialog too: only outside its box
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) closeByUser();
  });
  dlg.addEventListener("close", function () {
    if (openLink) openLink.setAttribute("aria-expanded", "false");
    dlg.style.removeProperty("--hm-vvh");
    dlg.classList.remove("is-kb");
  });
  window.addEventListener("hashchange", syncToHash);
  window.addEventListener("popstate", syncToHash);
  syncToHash();
})();
