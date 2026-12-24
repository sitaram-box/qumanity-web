/* "Your data and safety" (/me/data), launch items P0-2 and P0-3 (2026-12-24).
 * Blocked members: GET /api/safety/blocks, POST /api/safety/unblock {user_id}.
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

  loadBlocks();
  window.addEventListener("qm-lang", loadBlocks);
})();
