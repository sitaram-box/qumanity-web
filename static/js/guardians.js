/* Guardians and Qoins (/me/guardians), members under 18 (2026-12-24, minor_core.py).
 * GET  /api/minor/status
 * POST /api/minor/guardians {public_id}            a minor asks an elder (25+) to be their guardian
 * POST /api/minor/guardians/<id>/respond {action}  the elder accepts or declines
 * POST /api/minor/guardians/<id>/end               the minor or the guardian ends the link
 * POST /api/minor/spend {amount, purpose, note}    a minor asks to spend Qoins
 * POST /api/minor/spend/<id>/decide {action}       a guardian approves or declines
 * POST /api/minor/spend/<id>/cancel                the minor withdraws a request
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
  function spaced(id) { return id ? String(id).replace(/(\d{4})(?=\d)/g, "$1 ") : ""; }
  function showErr(e) { var p = $("gd-err"); p.textContent = e.message; p.hidden = false; }
  function btn(label, cls, onClick) {
    var b = el("button", "qm-btn " + (cls || "qm-btn-ghost"), label);
    b.type = "button";
    b.addEventListener("click", function () { b.disabled = true; onClick().catch(function (e) { b.disabled = false; showErr(e); }); });
    return b;
  }

  var LINK_STATUS = {
    invited: function () { return T("guardians.st.invited", "Waiting for them to accept"); },
    awaiting_council: function () { return T("guardians.st.awaiting_council", "Accepted, waiting for the council to confirm"); },
    active: function () { return T("guardians.st.active", "Guardian"); },
    declined: function () { return T("guardians.st.declined", "Declined"); },
    refused: function () { return T("guardians.st.refused", "Not confirmed by the council"); },
    ended: function () { return T("guardians.st.ended", "Ended"); }
  };
  var SPEND_STATUS = {
    pending: function () { return T("guardians.sp.pending", "Waiting for a decision"); },
    approved: function () { return T("guardians.sp.approved", "Approved: you can pay now"); },
    declined: function () { return T("guardians.sp.declined", "Declined"); },
    used: function () { return T("guardians.sp.used", "Paid"); },
    expired: function () { return T("guardians.sp.expired", "Expired"); },
    cancelled: function () { return T("guardians.sp.cancelled", "Withdrawn"); }
  };
  function label(map, s) { return map[s] ? map[s]() : s; }
  function purposeText(p, cases) {
    var m = /^case:(\d+)$/.exec(p || "");
    if (!m) return p;
    var c = (cases || []).filter(function (x) { return String(x.id) === m[1]; })[0];
    return T("guardians.purpose_case", "Service request {ref}", { ref: "CS-" + ("000000" + m[1]).slice(-6) }) + (c && c.subject ? " · " + c.subject : "");
  }

  function render(d) {
    $("gd-err").hidden = true;
    $("gd-minor").hidden = !d.is_minor;
    $("gd-guardian").hidden = !(d.wards && d.wards.length);
    $("gd-nothing").hidden = d.is_minor || (d.wards && d.wards.length);
    if (d.is_minor) renderMinor(d);
    if (d.wards && d.wards.length) renderGuardian(d);
  }

  function renderMinor(d) {
    $("gd-adult-from").textContent = d.adult_from ? T("guardians.adult_from", "You turn 18 on {date}. Voting on the Board and in Q-Punch, posting on the Board, business and spending without approval open that day.", { date: d.adult_from }) : "";
    $("gd-vote-from").textContent = d.qpunch_vote_from && d.qpunch_vote_from !== d.adult_from ? T("guardians.vote_from", "Q-Punch voting opens for you on {date} (age {age}).", { date: d.qpunch_vote_from, age: d.voting_age }) : "";
    var list = $("gd-guardians");
    list.innerHTML = "";
    var open = (d.guardians || []).filter(function (g) { return ["invited", "awaiting_council", "active"].indexOf(g.status) >= 0; });
    $("gd-guardians-empty").hidden = open.some(function (g) { return g.status === "active"; });
    (d.guardians || []).slice(0, 8).forEach(function (g) {
      var li = el("li");
      var who = el("span", "", (g.guardian ? g.guardian.name : "—") + (g.relation ? " (" + g.relation + ")" : ""));
      who.appendChild(el("span", "md-note", "  ·  " + label(LINK_STATUS, g.status)));
      li.appendChild(who);
      if (["invited", "awaiting_council", "active"].indexOf(g.status) >= 0) {
        li.appendChild(btn(g.status === "active" ? T("guardians.end", "End") : T("guardians.withdraw", "Withdraw"), "qm-btn-ghost",
          function () { return api("/api/minor/guardians/" + g.id + "/end", {}).then(load); }));
      }
      list.appendChild(li);
    });
    $("gd-invite-form").hidden = open.length >= d.limits.max_guardians;

    var sel = $("gd-spend-purpose");
    sel.innerHTML = "";
    (d.open_cases || []).forEach(function (c) {
      var o = el("option", "", purposeText("case:" + c.id, d.open_cases));
      o.value = "case:" + c.id;
      sel.appendChild(o);
    });
    var hasCases = (d.open_cases || []).length > 0;
    $("gd-spend-form").hidden = !hasCases;
    $("gd-no-cases").hidden = hasCases;

    var spends = $("gd-spends");
    spends.innerHTML = "";
    (d.spend_requests || []).forEach(function (r) {
      var li = el("li");
      var who = el("span", "", r.ref + " · " + T("guardians.qoins", "{n} Qoins", { n: r.amount }) + " · " + purposeText(r.purpose, d.open_cases));
      who.appendChild(el("span", "md-note", "  ·  " + label(SPEND_STATUS, r.status)
        + (r.route === "council" && r.status === "pending" ? " " + T("guardians.by_council", "(your council)") : "")));
      li.appendChild(who);
      if (r.status === "pending" || r.status === "approved") {
        li.appendChild(btn(T("guardians.withdraw", "Withdraw"), "qm-btn-ghost", function () { return api("/api/minor/spend/" + r.id + "/cancel", {}).then(load); }));
      }
      spends.appendChild(li);
    });
  }

  function renderGuardian(d) {
    var list = $("gd-wards");
    list.innerHTML = "";
    d.wards.forEach(function (w) {
      var li = el("li");
      var who = el("span", "", (w.minor ? w.minor.name : "—") + (w.minor && w.minor.public_id ? "  ·  " + spaced(w.minor.public_id) : ""));
      var meta = label(LINK_STATUS, w.status);
      if (w.balance !== null && w.balance !== undefined) meta += " · " + T("guardians.balance", "Balance: {n} Qoins", { n: w.balance });
      who.appendChild(el("span", "md-note", "  ·  " + meta));
      li.appendChild(who);
      var actions = el("span", "md-row-actions");
      if (w.status === "invited") {
        actions.appendChild(btn(T("guardians.decline", "Decline"), "qm-btn-ghost", function () { return api("/api/minor/guardians/" + w.id + "/respond", { action: "decline" }).then(load); }));
        actions.appendChild(btn(T("guardians.accept", "Accept"), "qm-btn-primary", function () { return api("/api/minor/guardians/" + w.id + "/respond", { action: "accept" }).then(load); }));
      } else {
        actions.appendChild(btn(T("guardians.step_down", "Step down"), "qm-btn-ghost", function () { return api("/api/minor/guardians/" + w.id + "/end", {}).then(load); }));
      }
      li.appendChild(actions);
      list.appendChild(li);
    });
    var reqs = $("gd-ward-requests");
    reqs.innerHTML = "";
    $("gd-ward-requests-empty").hidden = (d.ward_requests || []).length > 0;
    (d.ward_requests || []).forEach(function (r) {
      var li = el("li");
      var who = el("span", "", (r.minor ? r.minor.name : "—") + " · " + T("guardians.qoins", "{n} Qoins", { n: r.amount }) + " · " + purposeText(r.purpose));
      if (r.note) who.appendChild(el("span", "md-note", "  ·  " + r.note));
      li.appendChild(who);
      var actions = el("span", "md-row-actions");
      actions.appendChild(btn(T("guardians.decline", "Decline"), "qm-btn-ghost", function () { return api("/api/minor/spend/" + r.id + "/decide", { action: "decline" }).then(load); }));
      actions.appendChild(btn(T("guardians.approve", "Approve"), "qm-btn-primary", function () { return api("/api/minor/spend/" + r.id + "/decide", { action: "approve" }).then(load); }));
      li.appendChild(actions);
      reqs.appendChild(li);
    });
  }

  function load() { return api("/api/minor/status").then(render); }

  document.addEventListener("DOMContentLoaded", function () {
    $("gd-invite-btn").addEventListener("click", function () {
      var b = $("gd-invite-btn");
      b.disabled = true;
      api("/api/minor/guardians", { public_id: $("gd-invite-id").value.trim() })
        .then(function () { $("gd-invite-id").value = ""; return load(); })
        .catch(showErr).then(function () { b.disabled = false; });
    });
    $("gd-spend-btn").addEventListener("click", function () {
      var b = $("gd-spend-btn");
      b.disabled = true;
      api("/api/minor/spend", { purpose: $("gd-spend-purpose").value, amount: $("gd-spend-amount").value, note: $("gd-spend-note").value.trim() })
        .then(function () { $("gd-spend-amount").value = ""; $("gd-spend-note").value = ""; return load(); })
        .catch(showErr).then(function () { b.disabled = false; });
    });
    load().catch(showErr);
  });
})();
