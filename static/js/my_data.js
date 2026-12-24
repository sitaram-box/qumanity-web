/* "Your data and safety" (/me/data), launch items P0-2 and P0-3 (2026-12-24).
 * Blocked members: GET /api/safety/blocks, POST /api/safety/unblock {user_id}.
 * Download: a plain link to GET /api/me/export.
 * Delete: GET/POST /api/me/delete-request {pin, reason}, POST /api/me/delete-request/cancel.
 */
(function () {
  "use strict";

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function api(url, body) {
    var opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    return fetch(url, opt).then(function (r) {
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong")); return j; });
    });
  }

  // ---- blocked members ----
  function loadBlocks() {
    var list = $("md-blocks");
    if (!list) return;
    api("/api/safety/blocks").then(function (d) {
      list.innerHTML = "";
      $("md-blocks-empty").hidden = d.blocks.length > 0;
      d.blocks.forEach(function (b) {
        var li = el("li");
        var who = el("span", "", b.name || T("mydata.unknown", "Unknown"));
        if (b.public_id) who.appendChild(el("span", "md-note", "  ·  " + String(b.public_id).replace(/(\d{4})(?=\d)/g, "$1 ")));
        li.appendChild(who);
        var btn = el("button", "qm-btn qm-btn-ghost", T("mydata.unblock", "Unblock"));
        btn.type = "button";
        btn.addEventListener("click", function () {
          btn.disabled = true;
          api("/api/safety/unblock", { user_id: b.user_id }).then(loadBlocks).catch(function (e) { btn.disabled = false; alert(e.message); });
        });
        li.appendChild(btn);
        list.appendChild(li);
      });
    }).catch(function (e) { list.innerHTML = ""; list.appendChild(el("li", "md-err", e.message)); });
  }

  // ---- account deletion request ----
  function showDelete(req) {
    $("md-delete-form").hidden = !!req;
    $("md-delete-pending").hidden = !req;
    if (req) $("md-delete-meta").textContent = T("mydata.delete_meta", "Reference {ref}, sent {date}. It will be done by {due}.",
      { ref: req.ref, date: String(req.created_at).slice(0, 10), due: String(req.due_at).slice(0, 10) });
  }
  function deleteError(msg) { var e = $("md-delete-err"); e.textContent = msg || ""; e.hidden = !msg; }
  function loadDelete() {
    if (!$("md-delete")) return;
    api("/api/me/delete-request").then(function (d) { showDelete(d.request); }).catch(function (e) { deleteError(e.message); });
  }
  var delBtn = $("md-delete-btn");
  if (delBtn) delBtn.addEventListener("click", function () {
    deleteError("");
    var pin = $("md-delete-pin").value.trim();
    if (!pin) { deleteError(T("mydata.delete_need_pin", "Enter your PIN to confirm.")); return; }
    if (!window.confirm(T("mydata.delete_confirm", "Ask a Mentor to erase your account? You can cancel until they do it."))) return;
    delBtn.disabled = true;
    api("/api/me/delete-request", { pin: pin, reason: $("md-delete-reason").value.trim() })
      .then(function (d) { delBtn.disabled = false; $("md-delete-pin").value = ""; showDelete(d.request); })
      .catch(function (e) { delBtn.disabled = false; deleteError(e.message); });
  });
  var cancelBtn = $("md-delete-cancel");
  if (cancelBtn) cancelBtn.addEventListener("click", function () {
    cancelBtn.disabled = true;
    api("/api/me/delete-request/cancel", {}).then(function () { cancelBtn.disabled = false; showDelete(null); })
      .catch(function (e) { cancelBtn.disabled = false; deleteError(e.message); });
  });

  loadBlocks();
  loadDelete();
  window.addEventListener("qm-lang", function () { loadBlocks(); loadDelete(); });
})();
