/**
 * ai_support.js -- the floating Qumanity Support chat (rebuilt 2026-12-02 for the homepage
 * redesign, Step 1; originally the homepage-only "AI Support" modal of 2026-10-28). Loaded by
 * templates/partials/_support_widget.html on every public page.
 *
 * Still a scripted (not LLM-backed) flow: category -> [name, contact -- signed-out visitors only]
 * -> message -> POST /api/support/ticket, which saves an admin_queries ticket, emails the founder
 * and answers with the ticket's reference (QS-000123). Contact is REQUIRED for a signed-out
 * visitor (owner decision, 2026-12-02): an email address or a phone number, so the founder can
 * reply. A signed-in member skips both steps -- the route links the ticket to their session.
 *
 * The conversation is kept in sessionStorage, so closing the panel or moving to another page
 * doesn't lose a half-typed request. Any element with [data-open-support] also opens the panel.
 */
(function () {
  "use strict";

  var root = document.getElementById("qs-root");
  var fab = document.getElementById("qs-fab");
  var panel = document.getElementById("qs-panel");
  var closeBtn = document.getElementById("qs-close");
  var chat = document.getElementById("qs-chat");
  var form = document.getElementById("qs-form");
  var input = document.getElementById("qs-input");
  var sendBtn = document.getElementById("qs-send");
  var honeypot = document.getElementById("qs-hp");
  if (!root || !fab || !panel || !chat || !form || !input) return;

  var LOGGED_IN = root.getAttribute("data-logged-in") === "true";
  // Text in the visitor's language (static/js/qm_i18n.js; support.* keys in the common area),
  // English where a page doesn't load it or a line isn't translated yet. Lines already in the
  // transcript stay in the language they were written in.
  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  var STORE_KEY = "qs_support_v1";
  function categories() {
    return [["query", T("support.cat.query", "A question")], ["complaint", T("support.cat.complaint", "A complaint")],
      ["proposal", T("support.cat.proposal", "A proposal")]];
  }
  var EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
  var PHONE_RE = /^[+]?[0-9][0-9 \-]{6,19}$/;

  // state.log is the transcript, replayed on restore: [{who: "bot"|"user", text, kind?}]
  var state = null;

  function save() {
    try { sessionStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
  }
  function load() {
    try {
      var raw = sessionStorage.getItem(STORE_KEY);
      var s = raw ? JSON.parse(raw) : null;
      return s && s.step && Array.isArray(s.log) ? s : null;
    } catch (e) { return null; }
  }

  function scrollDown() { chat.scrollTop = chat.scrollHeight; }

  function renderMsg(entry) {
    var el = document.createElement("div");
    el.className = "qs-msg " + (entry.who === "user" ? "is-user" : "is-bot") + (entry.kind ? " is-" + entry.kind : "");
    // Urdu lines (bot or visitor) run right to left; the browser decides from the text itself (D8).
    el.setAttribute("dir", "auto");
    if (entry.kind === "ref" && entry.ref) {
      // "Ticket <b>QS-000123</b> received..." -- built with text nodes, never innerHTML.
      el.appendChild(document.createTextNode(entry.before || ""));
      var b = document.createElement("b");
      b.textContent = entry.ref;
      el.appendChild(b);
      el.appendChild(document.createTextNode(entry.after || ""));
    } else {
      el.textContent = entry.text;
    }
    chat.appendChild(el);
    scrollDown();
  }
  function say(who, text, kind) {
    var entry = { who: who, text: text };
    if (kind) entry.kind = kind;
    state.log.push(entry);
    renderMsg(entry);
    save();
  }

  function renderChoices(options) {
    var wrap = document.createElement("div");
    wrap.className = "qs-choices";
    wrap.setAttribute("dir", "auto");
    options.forEach(function (opt) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "qs-choice";
      btn.textContent = opt[1];
      btn.addEventListener("click", function () {
        wrap.remove();
        opt[2]();
      });
      wrap.appendChild(btn);
    });
    chat.appendChild(wrap);
    scrollDown();
    return wrap;
  }

  function setInput(enabled, placeholder) {
    input.disabled = !enabled;
    if (sendBtn) sendBtn.disabled = !enabled;
    input.placeholder = placeholder || "";
    if (enabled && !panel.hidden) input.focus();
  }

  // ---- The steps ----
  function promptForStep() {
    if (state.step === "category") {
      setInput(false, T("support.ph.pick", "Pick an option above…"));
      renderChoices(categories().map(function (c) {
        return [c[0], c[1], function () { say("user", c[1]); state.category = c[0]; afterCategory(); }];
      }));
    } else if (state.step === "name") {
      setInput(true, T("support.ph.name", "Your name…"));
    } else if (state.step === "contact") {
      setInput(true, T("support.ph.contact", "Email or phone number…"));
    } else if (state.step === "body") {
      setInput(true, T("support.ph.message", "Type your message…"));
    } else if (state.step === "done") {
      setInput(false, T("support.ph.sent", "Ticket sent"));
      renderChoices([["new", T("support.new_request", "Start a new request"), function () { startNew(); }]]);
    } else {
      setInput(false, "");
    }
  }

  function afterCategory() {
    if (LOGGED_IN) {
      state.step = "body";
      say("bot", T("support.ask_message", "What would you like to tell us?"));
    } else {
      state.step = "name";
      say("bot", T("support.ask_name", "What's your name?"));
    }
    promptForStep();
  }

  function startNew() {
    chat.innerHTML = "";
    state = { step: "category", category: null, name: null, contact: null, log: [] };
    say("bot", T("support.greeting", "Hi! I'm Qumanity's support assistant. What's this about?"));
    promptForStep();
  }

  function restore(saved) {
    state = saved;
    chat.innerHTML = "";
    state.log.forEach(renderMsg);
    if (state.step === "submitting") state.step = "body"; // the page was left mid-send; let them retry
    promptForStep();
  }

  function handleText(value) {
    if (state.step === "name") {
      if (!value) return;
      say("user", value);
      state.name = value.slice(0, 200);
      state.step = "contact";
      say("bot", T("support.ask_contact", "Thanks, {name}. What email address or phone number should we reply to?", { name: state.name }));
      promptForStep();
    } else if (state.step === "contact") {
      if (!value) return;
      say("user", value);
      if (!EMAIL_RE.test(value) && !PHONE_RE.test(value)) {
        say("bot", T("support.bad_contact", "That doesn't look like an email address or phone number. We need one to reply to you. Please try again."), "error");
        promptForStep();
        return;
      }
      state.contact = value.slice(0, 200);
      state.step = "body";
      say("bot", T("support.ask_message", "What would you like to tell us?"));
      promptForStep();
    } else if (state.step === "body") {
      if (!value) return;
      say("user", value);
      submitTicket(value);
    }
  }

  function submitTicket(body) {
    state.step = "submitting";
    save();
    setInput(false, T("support.ph.sending", "Sending…"));
    var waiting = document.createElement("div");
    waiting.className = "qs-msg is-bot";
    waiting.setAttribute("dir", "auto");
    waiting.textContent = T("support.waiting", "One moment…");
    chat.appendChild(waiting);
    scrollDown();

    fetch("/api/support/ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        category: state.category, body: body, name: state.name, contact: state.contact,
        page: window.location.pathname, website: honeypot ? honeypot.value : "",
      }),
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || T("support.error_generic", "Something went wrong"));
          return j;
        });
      })
      .then(function (data) {
        waiting.remove();
        // One sentence per case, with {ref} where the ticket number goes (shown in bold).
        var sentence = LOGGED_IN
          ? T("support.sent_member", "Ticket {ref} received. We'll reply in My Tickets in your Private account.")
          : T("support.sent_visitor", "Ticket {ref} received. We'll reply to {contact}.", { contact: state.contact });
        var parts = sentence.split("{ref}");
        var entry = { who: "bot", kind: "ref", ref: data.ticket_ref || "", before: parts[0], after: parts.slice(1).join(data.ticket_ref || ""),
          text: sentence.replace("{ref}", data.ticket_ref || "") };
        if (!data.ticket_ref) { entry = { who: "bot", text: data.message || T("support.sent_plain", "Thanks, we've received your message.") }; }
        state.log.push(entry);
        renderMsg(entry);
        state.step = "done";
        save();
        promptForStep();
      })
      .catch(function (e) {
        waiting.remove();
        state.step = "body";
        say("bot", T("support.send_failed", "Sorry, that didn't go through ({reason}). Please send your message again.", { reason: e.message }), "error");
        promptForStep();
      });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!state || input.disabled) return;
    var value = input.value.trim();
    input.value = "";
    handleText(value);
  });

  // ---- Open / close ----
  function open() {
    if (!panel.hidden) return;
    panel.hidden = false;
    root.classList.add("is-open");
    fab.setAttribute("aria-expanded", "true");
    fab.setAttribute("aria-label", T("support.fab_close", "Close Qumanity Support chat"));
    if (!state) {
      var saved = load();
      if (saved) restore(saved); else startNew();
    }
    var target = input.disabled ? chat.querySelector(".qs-choice") : input;
    if (target) target.focus();
  }
  function close() {
    if (panel.hidden) return;
    panel.hidden = true;
    root.classList.remove("is-open");
    fab.setAttribute("aria-expanded", "false");
    fab.setAttribute("aria-label", T("support.fab_open", "Open Qumanity Support chat"));
    fab.focus();
  }

  fab.addEventListener("click", function () { if (panel.hidden) open(); else close(); });
  if (closeBtn) closeBtn.addEventListener("click", close);
  panel.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
  Array.prototype.forEach.call(document.querySelectorAll("[data-open-support]"), function (el) {
    el.addEventListener("click", function (e) { e.preventDefault(); open(); });
  });
})();
