/* Report and Block (launch item P0-2, 2026-12-24).
 *
 * QMSafety.button({kind, target_id, user_id, name, onBlocked}) returns a small "⋯" button. It opens
 * one shared dialog with two choices:
 *   Report  -- POST /api/safety/report {kind, target_id, category, details}. Goes to the Mentor
 *              queue in the Back Office. The member who is reported is not told who reported them.
 *   Block   -- POST /api/safety/block {user_id}. Their board posts, comments and Q-Mail stop showing
 *              for you; they are not told. Undo any time from "Your data and safety" (/me/data).
 * kind is one of member, qmail, board_post, board_comment, chat. user_id may be left out when there
 * is nobody to block (e.g. your own item); Block is then not offered.
 *
 * Localization: T(key, English) like the other pages; area "common".
 */
(function () {
  "use strict";

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong")); return j; }); });
  }

  // Order matters: the first group are the everyday reasons, the second the urgent ones.
  function categories() {
    return [
      ["harassment", T("safety.cat.harassment", "Harassment or bullying")],
      ["spam", T("safety.cat.spam", "Spam")],
      ["fake_account", T("safety.cat.fake_account", "Fake account")],
      ["disrespect", T("safety.cat.disrespect", "Disrespecting a tradition or community")],
      ["political", T("safety.cat.political", "Political campaigning")],
      ["hate", T("safety.cat.hate", "Hate or threats against a group")],
      ["violence", T("safety.cat.violence", "Violence or threats")],
      ["child_safety", T("safety.cat.child_safety", "Puts a child at risk")],
      ["intimate", T("safety.cat.intimate", "Intimate or sexual images")],
      ["impersonation", T("safety.cat.impersonation", "Pretending to be someone")],
      ["other", T("safety.cat.other", "Something else")]
    ];
  }

  var STYLE = ".qs-btn{background:none;border:0;cursor:pointer;font-size:1.1rem;line-height:1;padding:2px 6px;color:inherit;opacity:.65}" +
    ".qs-btn:hover,.qs-btn:focus{opacity:1}" +
    ".qs-back{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9000;display:flex;align-items:center;justify-content:center;padding:16px}" +
    ".qs-box{background:#fff;color:#111;border-radius:10px;max-width:420px;width:100%;padding:18px;box-shadow:0 10px 40px rgba(0,0,0,.3);font-size:.95rem}" +
    ".qs-box h3{margin:0 0 10px;font-size:1.1rem}.qs-box p{margin:6px 0}.qs-box select,.qs-box textarea{width:100%;box-sizing:border-box;margin:6px 0;padding:8px;font:inherit}" +
    ".qs-box textarea{min-height:80px}.qs-row{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end;margin-top:12px}" +
    ".qs-note{font-size:.85rem;opacity:.75}.qs-err{color:#b00020}";
  function ensureStyle() {
    if (document.getElementById("qs-style")) return;
    var s = document.createElement("style"); s.id = "qs-style"; s.textContent = STYLE; document.head.appendChild(s);
  }

  function dialog(build) {
    ensureStyle();
    var back = el("div", "qs-back"); back.setAttribute("role", "dialog"); back.setAttribute("aria-modal", "true");
    var box = el("div", "qs-box");
    back.appendChild(box);
    function close() { if (back.parentNode) back.parentNode.removeChild(back); document.removeEventListener("keydown", onKey); }
    function onKey(e) { if (e.key === "Escape") close(); }
    back.addEventListener("click", function (e) { if (e.target === back) close(); });
    document.addEventListener("keydown", onKey);
    build(box, close);
    document.body.appendChild(back);
    var first = box.querySelector("button, select, textarea"); if (first) first.focus();
    return close;
  }
  function button(cls, text, onClick) { var b = el("button", cls, text); b.type = "button"; b.addEventListener("click", onClick); return b; }

  function openMenu(opts) {
    dialog(function (box, close) {
      box.appendChild(el("h3", "", opts.name || T("safety.menu_title", "Report or block")));
      var row = el("div", "qs-row");
      row.style.justifyContent = "stretch"; row.style.flexDirection = "column";
      row.appendChild(button("qm-btn qm-btn-ghost", "🚩 " + T("safety.report", "Report"), function () { close(); openReport(opts); }));
      if (opts.user_id) row.appendChild(button("qm-btn qm-btn-ghost", "⛔ " + T("safety.block", "Block this member"), function () { close(); openBlock(opts); }));
      row.appendChild(button("qm-btn qm-btn-ghost", T("safety.cancel", "Cancel"), close));
      box.appendChild(row);
    });
  }

  function openReport(opts) {
    dialog(function (box, close) {
      box.appendChild(el("h3", "", T("safety.report_title", "Report this")));
      box.appendChild(el("p", "qs-note", T("safety.report_intro", "A Qumanity Mentor will look at it. The member will not be told who reported them.")));
      var rules = el("a", "qs-note", T("safety.rules_link", "Read the community rules"));
      rules.href = "/community-rules"; rules.target = "_blank"; rules.rel = "noopener";
      rules.style.display = "block"; rules.style.marginBottom = "8px";
      box.appendChild(rules);
      var sel = el("select");
      sel.appendChild(new Option(T("safety.choose_reason", "Choose a reason"), ""));
      categories().forEach(function (c) { sel.appendChild(new Option(c[1], c[0])); });
      box.appendChild(sel);
      var details = el("textarea"); details.maxLength = 1000; details.placeholder = T("safety.details_ph", "Anything the Mentor should know (optional)");
      box.appendChild(details);
      var err = el("p", "qs-err"); err.hidden = true; box.appendChild(err);
      var row = el("div", "qs-row");
      row.appendChild(button("qm-btn qm-btn-ghost", T("safety.cancel", "Cancel"), close));
      var send = button("qm-btn qm-btn-primary", T("safety.send_report", "Send report"), function () {
        if (!sel.value) { err.textContent = T("safety.choose_reason_err", "Choose a reason for the report"); err.hidden = false; return; }
        send.disabled = true;
        post("/api/safety/report", { kind: opts.kind, target_id: opts.target_id, category: sel.value, details: details.value.trim() })
          .then(function (r) {
            box.innerHTML = "";
            box.appendChild(el("h3", "", T("safety.thanks", "Thank you")));
            box.appendChild(el("p", "", T("safety.report_received", "Your report {ref} has reached a Mentor.", { ref: r.ref })));
            if (opts.user_id) box.appendChild(el("p", "qs-note", T("safety.also_block", "You can also block this member so you stop seeing their posts and Q-Mail.")));
            var r2 = el("div", "qs-row");
            if (opts.user_id) r2.appendChild(button("qm-btn qm-btn-ghost", T("safety.block", "Block this member"), function () { close(); openBlock(opts); }));
            r2.appendChild(button("qm-btn qm-btn-primary", T("safety.done", "Done"), close));
            box.appendChild(r2);
          })
          .catch(function (e) { send.disabled = false; err.textContent = e.message; err.hidden = false; });
      });
      row.appendChild(send);
      box.appendChild(row);
    });
  }

  function openBlock(opts) {
    dialog(function (box, close) {
      box.appendChild(el("h3", "", opts.name ? T("safety.block_named", "Block {name}?", { name: opts.name }) : T("safety.block_q", "Block this member?")));
      box.appendChild(el("p", "", T("safety.block_explain", "Their board posts, comments and Q-Mail will stop showing for you, and they can't send you message requests. They are not told.")));
      box.appendChild(el("p", "qs-note", T("safety.block_undo", "You can unblock them any time from Your data and safety.")));
      var err = el("p", "qs-err"); err.hidden = true; box.appendChild(err);
      var row = el("div", "qs-row");
      row.appendChild(button("qm-btn qm-btn-ghost", T("safety.cancel", "Cancel"), close));
      var go = button("qm-btn qm-btn-primary", T("safety.block_confirm", "Block"), function () {
        go.disabled = true;
        post("/api/safety/block", { user_id: opts.user_id }).then(function () {
          close();
          if (typeof opts.onBlocked === "function") opts.onBlocked();
        }).catch(function (e) { go.disabled = false; err.textContent = e.message; err.hidden = false; });
      });
      row.appendChild(go);
      box.appendChild(row);
    });
  }

  function makeButton(opts) {
    ensureStyle();
    var b = el("button", "qs-btn", "⋯");
    b.type = "button";
    b.title = T("safety.menu_title", "Report or block");
    b.setAttribute("aria-label", T("safety.menu_title", "Report or block"));
    b.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); openMenu(opts); });
    return b;
  }

  window.QMSafety = { button: makeButton, report: openReport, block: openBlock };
})();
