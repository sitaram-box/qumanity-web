/* Back Office (/office) -- 2026-12-03, plan step 5.
 *
 * Three panes: a sidebar built from the signed-in person's roles (GET /api/office/me), the list
 * of one queue (GET /api/office/queue/<key>), and the detail of one item. The detail renderers
 * (apOpen*) moved here unchanged from the old Admin Queue in dashboard.js; every button they draw
 * still calls the same existing routes, which still decide who may act. On a phone the panes
 * stack: sidebar as a scrolling strip, then the list, and opening an item swaps the list for the
 * detail with a Back button.
 */
(function () {
  "use strict";

  var shell = document.getElementById("of-shell");
  if (!shell) return;
  var navEl = document.getElementById("of-nav");
  var rolesEl = document.getElementById("of-roles");
  var apList = document.getElementById("of-list");
  var listTitle = document.getElementById("of-list-title");
  var listCount = document.getElementById("of-list-count");
  var searchInput = document.getElementById("of-search");
  var sortBtn = document.getElementById("of-sort");
  var refreshBtn = document.getElementById("of-refresh");
  var apDetail = document.getElementById("of-detail-body");
  var backBtn = document.getElementById("of-back");

  var current = null;          // queue key or tool key
  var items = [];
  var oldestFirst = false;
  var selectedKey = null;      // "source:id"
  var STALE_MS = 48 * 3600 * 1000;

  // ---- shared helpers (same contract as the old dashboard.js ones) ----
  function apEl(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function apApi(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Something went wrong"); return j; }); });
  }
  function apUtcMs(iso) {
    if (!iso) return NaN;
    var s = String(iso);
    if (s.indexOf("T") < 0) s = s.replace(" ", "T");
    if (!/[zZ]|[+-]\d\d:?\d\d$/.test(s)) s += "Z";
    return new Date(s).getTime();
  }
  function apAgo(iso) {
    if (!iso) return "";
    var s = Math.max(0, (Date.now() - apUtcMs(iso)) / 1000);
    if (isNaN(s)) return "";
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h ago";
    return Math.floor(s / 86400) + " d ago";
  }

  // ---- layout state (phone: list or detail) ----
  function officeShowDetail() { shell.classList.add("is-detail"); }
  function officeShowList() { shell.classList.remove("is-detail"); }
  backBtn.addEventListener("click", function () {
    officeShowList();
    selectedKey = null;
    apList.querySelectorAll(".is-selected").forEach(function (n) { n.classList.remove("is-selected"); });
  });

  // ---- sidebar ----
  var SOURCE_LABELS = { report: "Citizen report", id_recovery: "ID recovery", query: "Support", council: "Council inbox",
    identity: "Identity", account_recovery: "Account recovery", profile_change: "Profile change",
    local_area: "Local Area move", "case": "Service request", compass: "Compass task" };

  function loadNav() {
    return fetch("/api/office/me").then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Could not load"); return j; }); })
      .then(function (me) {
        rolesEl.textContent = me.roles.map(function (r) {
          var where = r.location_name || (r.level === "earth" ? "Earth" : r.location_id);
          return r.label + " · " + where;
        }).join("  ·  ");
        navEl.innerHTML = "";
        me.sections.forEach(function (sec) {
          if (sec.title) navEl.appendChild(apEl("div", "of-nav-title", sec.title));
          sec.items.forEach(function (it) { navEl.appendChild(navButton(it.key, it.label, it.count)); });
        });
        if (me.tools.length) {
          navEl.appendChild(apEl("div", "of-nav-title", "Tools"));
          me.tools.forEach(function (t) {
            if (t.href) {
              var a = apEl("a", "of-nav-item", t.label);
              a.href = t.href;
              if (t.href.indexOf("/admin/") === 0) { a.target = "_blank"; a.rel = "noopener"; }
              navEl.appendChild(a);
            } else {
              navEl.appendChild(navButton(t.key, t.label, null));
            }
          });
        }
        var first = me.sections.length ? me.sections[0].items[0].key : (me.tools[0] && !me.tools[0].href ? me.tools[0].key : null);
        if (!current && first) open(first);
        else markActive();
      })
      .catch(function (e) { navEl.innerHTML = ""; navEl.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }
  function navButton(key, label, count) {
    var b = apEl("button", "of-nav-item");
    b.type = "button";
    b.setAttribute("data-key", key);
    b.appendChild(apEl("span", "of-nav-label", label));
    if (count !== null && count !== undefined) b.appendChild(apEl("span", "of-nav-count" + (count ? "" : " is-zero"), String(count)));
    b.addEventListener("click", function () { open(key); });
    return b;
  }
  function markActive() {
    navEl.querySelectorAll(".of-nav-item").forEach(function (n) {
      n.classList.toggle("is-active", n.getAttribute("data-key") === current);
      if (n.getAttribute("data-key") === current) n.setAttribute("aria-current", "page"); else n.removeAttribute("aria-current");
    });
  }

  function open(key) {
    current = key;
    selectedKey = null;
    markActive();
    officeShowList();
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("p", "qm-dash-empty", "Select an item from the list."));
    if (key === "staff" || key === "audit" || key === "agents" || key === "suppliers" || key === "explorer") {
      shell.classList.add("is-tool");
      listTitle.textContent = { staff: "Staff and roles", audit: "Audit log", agents: "Agents", suppliers: "Supplier directory", explorer: "Location Explorer" }[key];
      listCount.textContent = "";
      apList.innerHTML = "";
      if (key === "staff") apOpenStaff();
      else if (key === "audit") apOpenAudit();
      else if (key === "suppliers") openSuppliers();
      else if (key === "explorer") openExplorer();
      else openAgents();
      officeShowDetail();
      return;
    }
    shell.classList.remove("is-tool");
    loadQueue();
  }

  // ---- list ----
  function loadQueue() {
    var key = current;
    apList.innerHTML = "";
    apList.appendChild(apEl("p", "qm-dash-empty", "Loading…"));
    fetch("/api/office/queue/" + encodeURIComponent(key))
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Could not load"); return j; }); })
      .then(function (d) {
        if (key !== current) return;
        items = d.items || [];
        var btn = navEl.querySelector('.of-nav-item[data-key="' + key + '"] .of-nav-label');
        listTitle.textContent = btn ? btn.textContent : "Queue";
        renderList();
      })
      .catch(function (e) { apList.innerHTML = ""; apList.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }
  function renderList() {
    var q = (searchInput.value || "").trim().toLowerCase();
    var rows = items.filter(function (it) {
      if (!q) return true;
      return [it.ref, it.title, it.requester, it.location, it.assignee].some(function (v) { return v && String(v).toLowerCase().indexOf(q) >= 0; });
    });
    rows.sort(function (a, b) {
      var x = apUtcMs(a.created_at) || 0, y = apUtcMs(b.created_at) || 0;
      return oldestFirst ? x - y : y - x;
    });
    listCount.textContent = rows.length + (rows.length === 1 ? " item" : " items");
    apList.innerHTML = "";
    if (!rows.length) { apList.appendChild(apEl("p", "qm-dash-empty", q ? "Nothing matches." : "Nothing open right now.")); return; }
    rows.forEach(function (it) {
      var key = it.source + ":" + it.id;
      var row = apEl("button", "of-row" + (key === selectedKey ? " is-selected" : ""));
      row.type = "button";
      var top = apEl("div", "of-row-top");
      top.appendChild(apEl("span", "of-row-title", it.title || "(no subject)"));
      var age = apEl("span", "of-row-age", apAgo(it.created_at));
      if (Date.now() - apUtcMs(it.created_at) > STALE_MS) age.classList.add("is-old");
      top.appendChild(age);
      row.appendChild(top);
      var meta = [it.ref, current === "all" ? SOURCE_LABELS[it.source] : null, it.requester || null, it.location].filter(Boolean).join(" · ");
      row.appendChild(apEl("div", "of-row-meta", meta));
      var foot = apEl("div", "of-row-foot");
      foot.appendChild(apEl("span", "ap-badge ap-badge-" + it.status, String(it.status).replace(/_/g, " ")));
      if (it.source === "case") foot.appendChild(apEl("span", "of-row-assignee", it.assignee ? "Agent: " + it.assignee : "Unassigned"));
      if (it.source === "compass") foot.appendChild(apEl("span", "of-row-assignee", (it.extra && it.extra.due_at) ? "Due " + it.extra.due_at : "No due date"));
      if (it.source === "account_recovery") {
        var x = it.extra || {};
        var contact = { phone: "Phone", email: "Email", member_private_id: "Member Private ID" }[x.contact_method] || x.contact_method || "—";
        foot.appendChild(apEl("span", "of-row-assignee", "DOB " + (x.date_of_birth || "—") + " · " + contact + " · " + (x.verification_status || "pending")));
      }
      row.appendChild(foot);
      row.addEventListener("click", function () {
        selectedKey = key;
        apList.querySelectorAll(".is-selected").forEach(function (n) { n.classList.remove("is-selected"); });
        row.classList.add("is-selected");
        apOpenDetail(it);
      });
      apList.appendChild(row);
    });
  }
  searchInput.addEventListener("input", renderList);
  sortBtn.addEventListener("click", function () {
    oldestFirst = !oldestFirst;
    sortBtn.textContent = oldestFirst ? "Oldest first" : "Newest first";
    sortBtn.setAttribute("aria-pressed", oldestFirst ? "true" : "false");
    renderList();
  });
  refreshBtn.addEventListener("click", function () { apLoadFeed(); });

  // After any action: refresh the counts and the current list, keep the detail open.
  function apLoadFeed() {
    loadNav();
    if (current && !shell.classList.contains("is-tool")) loadQueue();
  }

  function apOpenDetail(item) {
    officeShowDetail();
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("p", "qm-dash-empty", "Loading…"));
    if (item.source === "report") apOpenReport(item.id);
    else if (item.source === "id_recovery") apOpenIdRecovery(item.id);
    else if (item.source === "query") apOpenQuery(item.id);
    else if (item.source === "council") apOpenCouncil(item.id);
    else if (item.source === "account_recovery") apOpenAccountRecovery(item.id);
    else if (item.source === "profile_change" || item.source === "identity") apOpenProfileChange(item.id);
    else if (item.source === "local_area") apOpenLocalArea(item);
    else if (item.source === "case") apOpenCase(item.id);
    else if (item.source === "compass") apOpenCompass(item);
  }

  // ---- new in the Back Office: Local Area moves, Cases (read-only), Agents roster ----
  function apOpenLocalArea(item) {
    var x = item.extra || {};
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", item.ref + " · Local Area move"));
    apDetail.appendChild(apEl("p", "ap-detail-meta", (item.requester || "Member") + " · " + (item.location || "") + " · asked " + apAgo(item.created_at)));
    apDetail.appendChild(apEl("p", "ap-detail-body", "From: " + (x.from_name || "(no Local Area yet)") + "\nTo: " + x.to_name));
    var actions = apEl("div", "ap-actions");
    var deny = apEl("button", "qm-btn qm-btn-ghost", "Deny");
    var approve = apEl("button", "qm-btn qm-btn-primary", "Approve");
    deny.type = approve.type = "button";
    function decide(decision) {
      deny.disabled = approve.disabled = true;
      apApi("/api/local-areas/requests/" + item.id + "/decide", { decision: decision })
        .then(function () { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", decision === "approve" ? "Approved." : "Denied.")); apLoadFeed(); })
        .catch(function (e) { deny.disabled = approve.disabled = false; actions.appendChild(apEl("p", "ap-diff-stale", e.message)); });
    }
    deny.addEventListener("click", function () { decide("deny"); });
    approve.addEventListener("click", function () { decide("approve"); });
    actions.appendChild(deny); actions.appendChild(approve);
    apDetail.appendChild(actions);
  }

  var CASE_ROLE = { member: "Member", agent: "Agent", supplier: "Supplier", system: "System", council: "Council", manager: "Manager", mentor: "Mentor" };

  function apOpenCase(id) {
    fetch("/api/office/cases/" + id)
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Could not load"); return j; }); })
      .then(function (d) {
        var c = d.case;
        apDetail.innerHTML = "";
        apDetail.appendChild(apEl("h3", "ap-detail-title", c.ref + " · " + c.subject));
        apDetail.appendChild(apEl("p", "ap-detail-meta", "Opened by " + (c.member_name || "a member") + " in " + c.location_level + " " + c.location_id + " · " + apAgo(c.created_at)));
        apDetail.appendChild(apEl("p", "ap-detail-meta", "Status: " + String(c.status).replace(/_/g, " ") + " · " + (c.agent_name ? "Agent: " + c.agent_name : "No Agent yet") + " · " + (c.case_type === "commerce" ? "Commerce" : "Service request")));

        if (c.supplier_name) apDetail.appendChild(apEl("p", "ap-detail-meta", "Supplier: " + c.supplier_name));

        // Agent desk (2026-12-04, plan step 8): claim, then work the case from here.
        var aa = d.agent_actions;
        if (aa && aa.can_claim) apDetail.appendChild(caseClaimBox(c));
        if (aa && aa.mine && aa.can_reply) apDetail.appendChild(caseAgentBox(c, aa));

        // Manager desk (2026-12-03, plan step 7): assign or move to an Agent, and escalate.
        if (d.can_assign) apDetail.appendChild(caseAssignBox(c, d.agents || []));
        if (d.can_escalate) apDetail.appendChild(caseEscalateBox(c));

        var box = apEl("div", "ap-updates");
        (d.logs || []).forEach(function (l) {
          var row = apEl("div", "ap-update-row" + (l.visibility === "internal" ? " is-internal" : ""));
          row.appendChild(apEl("b", "", (CASE_ROLE[l.author_role] || l.author_role || "System") + " "));
          row.appendChild(apEl("span", "", (l.message || l.log_type || "") + " · " + apAgo(l.created_at)));
          if (l.visibility === "internal") row.appendChild(apEl("small", "of-internal-tag", "staff only"));
          box.appendChild(row);
        });
        if (!(d.logs || []).length) box.appendChild(apEl("span", "ap-detail-meta", "No activity yet."));
        apDetail.appendChild(apEl("h4", "of-section-title", "Case history"));
        apDetail.appendChild(box);
        if (aa && aa.mine && aa.can_reply) apDetail.appendChild(caseReplyBox(c));
        if ((d.member_history || []).length) apDetail.appendChild(memberHistoryBox(d.member_history));
        if (!(aa && (aa.mine || aa.can_claim)) && !d.can_assign && !d.can_escalate) {
          apDetail.appendChild(apEl("p", "ap-detail-meta of-note", "View only. The Agent on this case replies and resolves it."));
        }
      })
      .catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  var CASE_STATUS = { created: "New", agent_assigned: "Agent assigned", supplier_contacted: "Supplier contacted",
    pending_supplier: "Waiting on supplier", pending_payment: "Waiting for payment", in_progress: "In progress",
    resolved: "Resolved", disputed: "Disputed", escalated: "Escalated", cancelled: "Cancelled" };

  function afterCaseAction(id) { apLoadFeed(); apOpenCase(id); }
  function errorLine(msg, e) { msg.textContent = e.message; msg.className = "qm-summary-error"; }

  function caseClaimBox(c) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", "Unclaimed in your area"));
    var btn = apEl("button", "qm-btn qm-btn-primary", "Claim this case");
    btn.type = "button";
    var msg = apEl("p", "ap-detail-meta");
    btn.addEventListener("click", function () {
      btn.disabled = true;
      apApi("/api/office/cases/" + c.id + "/claim", {}).then(function () { afterCaseAction(c.id); })
        .catch(function (e) { btn.disabled = false; errorLine(msg, e); });
    });
    var row = apEl("div", "of-action-row"); row.appendChild(btn); box.appendChild(row);
    box.appendChild(apEl("p", "ap-detail-meta", "It moves to My cases and the member sees that an Agent picked it up."));
    box.appendChild(msg);
    return box;
  }

  function caseAgentBox(c, aa) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", "Your case"));
    var msg = apEl("p", "ap-detail-meta");
    var row = apEl("div", "of-action-row of-wrap");
    (aa.next_statuses || []).forEach(function (st, i) {
      var b = apEl("button", "qm-btn " + (i === 0 ? "qm-btn-primary" : "qm-btn-ghost"), "Mark " + (CASE_STATUS[st] || st).toLowerCase());
      b.type = "button";
      b.addEventListener("click", function () {
        b.disabled = true;
        apApi("/api/agent/cases/" + c.id + "/status", { status: st, message: "Marked " + (CASE_STATUS[st] || st).toLowerCase() })
          .then(function () { afterCaseAction(c.id); })
          .catch(function (e) { b.disabled = false; errorLine(msg, e); });
      });
      row.appendChild(b);
    });
    if (row.children.length) box.appendChild(row);

    if (aa.can_resolve) {
      var outcome = apEl("input", "ap-reply-input");
      outcome.type = "text"; outcome.maxLength = 1000; outcome.placeholder = "What was done (the member sees this)";
      var rb = apEl("button", "qm-btn qm-btn-primary", "Mark resolved");
      rb.type = "button";
      rb.addEventListener("click", function () {
        if (!outcome.value.trim()) { msg.textContent = "Say what was done before resolving."; msg.className = "qm-summary-error"; return; }
        if (!window.confirm("Resolve " + c.ref + "? " + (c.case_type === "commerce" ? "This releases the escrow to the Supplier." : "This awards Karma.") + " It can't be undone.")) return;
        rb.disabled = true;
        apApi("/api/agent/cases/" + c.id + "/resolve", { outcome_note: outcome.value.trim() }).then(function () { afterCaseAction(c.id); })
          .catch(function (e) { rb.disabled = false; errorLine(msg, e); });
      });
      box.appendChild(outcome);
      var rr = apEl("div", "of-action-row"); rr.appendChild(rb); box.appendChild(rr);
    } else if (c.status === "agent_assigned") {
      box.appendChild(apEl("p", "ap-detail-meta", "Mark it in progress once you've started; it can be resolved from there."));
    }

    if (aa.can_compass) {
      var cf = apEl("div", "of-inline-form");
      var note = apEl("input", "ap-reply-input");
      note.type = "text"; note.maxLength = 500; note.placeholder = "Compass reminder for yourself (staff only)";
      var due = apEl("input", "ap-reply-input of-date");
      due.type = "date"; due.setAttribute("aria-label", "Due date");
      var cb = apEl("button", "qm-btn qm-btn-ghost", "Add to Compass");
      cb.type = "button";
      cb.addEventListener("click", function () {
        if (!note.value.trim()) return;
        cb.disabled = true;
        apApi("/api/agent/cases/" + c.id + "/compass", { note: note.value.trim(), due_at: due.value || null })
          .then(function () { afterCaseAction(c.id); })
          .catch(function (e) { cb.disabled = false; errorLine(msg, e); });
      });
      cf.appendChild(note); cf.appendChild(due); cf.appendChild(cb);
      box.appendChild(cf);
    }

    if (aa.can_supplier) {
      var sb = apEl("button", "qm-btn qm-btn-ghost", c.supplier_user_id ? "Change Supplier" : "Add a Supplier");
      sb.type = "button";
      var slot = apEl("div", "of-supplier-pick");
      sb.addEventListener("click", function () {
        slot.innerHTML = "";
        slot.appendChild(apEl("p", "ap-detail-meta", "Loading…"));
        apGet("/api/office/suppliers").then(function (r) {
          slot.innerHTML = "";
          if (!r.suppliers.length) { slot.appendChild(apEl("p", "ap-detail-meta", "No Suppliers registered in your area yet.")); return; }
          r.suppliers.forEach(function (s) {
            var line = apEl("div", "of-supplier-line");
            line.appendChild(apEl("span", null, (s.name || "Supplier") + " · " + s.service_category + " · ★ " + s.karma.total));
            var pick = apEl("button", "qm-btn qm-btn-ghost of-small-btn", "Add");
            pick.type = "button";
            pick.addEventListener("click", function () {
              apApi("/api/agent/cases/" + c.id + "/add-supplier", { supplier_user_id: s.user_id })
                .then(function () { afterCaseAction(c.id); }).catch(function (e) { errorLine(msg, e); });
            });
            line.appendChild(pick);
            slot.appendChild(line);
          });
        }).catch(function (e) { slot.innerHTML = ""; errorLine(msg, e); });
      });
      var sr = apEl("div", "of-action-row"); sr.appendChild(sb); box.appendChild(sr);
      box.appendChild(slot);
    }
    box.appendChild(msg);
    return box;
  }

  function caseReplyBox(c) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", "Reply in Case Chat"));
    var input = apEl("textarea", "ap-reply-input of-reply");
    input.rows = 3; input.maxLength = 2000; input.placeholder = "Message to " + (c.member_name || "the member") + (c.supplier_name ? " and " + c.supplier_name : "");
    var btn = apEl("button", "qm-btn qm-btn-primary", "Send");
    btn.type = "button";
    var msg = apEl("p", "ap-detail-meta");
    btn.addEventListener("click", function () {
      var text = input.value.trim();
      if (!text) return;
      btn.disabled = true;
      apApi("/api/agent/cases/" + c.id + "/message", { message: text }).then(function () { afterCaseAction(c.id); })
        .catch(function (e) { btn.disabled = false; errorLine(msg, e); });
    });
    box.appendChild(input);
    var row = apEl("div", "of-action-row"); row.appendChild(btn); box.appendChild(row);
    box.appendChild(msg);
    return box;
  }

  function memberHistoryBox(list) {
    var box = apEl("div");
    box.appendChild(apEl("h4", "of-section-title", "This member's other cases here"));
    list.forEach(function (h) {
      var b = apEl("button", "of-history-line");
      b.type = "button";
      b.appendChild(apEl("span", null, h.ref + " · " + h.subject));
      b.appendChild(apEl("span", "of-row-assignee", (CASE_STATUS[h.status] || h.status) + " · " + apAgo(h.created_at)));
      b.addEventListener("click", function () { apOpenCase(h.id); });
      box.appendChild(b);
    });
    return box;
  }

  function apOpenCompass(item) {
    var x = item.extra || {};
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", item.title));
    apDetail.appendChild(apEl("p", "ap-detail-meta", item.ref + " · " + (x.case_subject || "") + " · " + (item.location || "")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", x.due_at ? "Due " + x.due_at : "No due date"));
    var msg = apEl("p", "ap-detail-meta");
    var row = apEl("div", "of-action-row");
    var done = apEl("button", "qm-btn qm-btn-primary", "Mark done");
    done.type = "button";
    done.addEventListener("click", function () {
      done.disabled = true;
      apApi("/api/agent/compass/" + item.id + "/done", {}).then(function () {
        apLoadFeed();
        apDetail.innerHTML = "";
        apDetail.appendChild(apEl("p", "qm-dash-empty", "Done. Pick the next task from the list."));
      }).catch(function (e) { done.disabled = false; errorLine(msg, e); });
    });
    var go = apEl("button", "qm-btn qm-btn-ghost", "Open the case");
    go.type = "button";
    go.addEventListener("click", function () { apOpenCase(x.case_id); });
    row.appendChild(done); row.appendChild(go);
    apDetail.appendChild(row);
    apDetail.appendChild(msg);
  }

  // ---- Location Explorer (2026-12-04, Search plan step 4) ----
  // One search box for a place name, a Location ID or an Account ID, using the same /api/search
  // as the dashboard. A place opens its read-only board right here, in an embedded /explore page.
  // Every open goes through POST /api/office/explorer/open first, which writes the audit record;
  // the pane never loads a board without it. An Account ID shows the person's Zone-to-Village
  // chain (only when your role covers where they live) with an Open button per level.
  var EX_LEVEL = { earth: "Earth", continent: "Continent", country: "Country", zone: "Zone", state: "State",
                   district: "District", tehsil: "Tehsil", village: "Village" };
  var EX_PLURAL = { earth: "Earth", continent: "Continents", country: "Countries", zone: "Zones", state: "States",
                    district: "Districts", tehsil: "Tehsils", village: "Villages" };
  var ex = { query: "", frame: null, results: null, boardBox: null, status: null };

  function openExplorer() {
    apDetail.innerHTML = "";
    var wrap = apEl("div", "of-ex");
    var head = apEl("div", "of-ex-head");
    head.appendChild(apEl("h3", "ap-detail-title", "Location Explorer"));
    head.appendChild(apEl("p", "ap-detail-meta", "Search a place by name or Location ID, or a member by Account ID. Boards open read-only, and every board you open here is recorded in the Audit log."));
    var form = apEl("form", "of-inline-form of-ex-form");
    var input = apEl("input", "ap-reply-input of-ex-input");
    input.type = "search";
    input.placeholder = "Search a place name, a Location ID, or an Account ID";
    input.setAttribute("aria-label", "Search places or an Account ID");
    input.value = ex.query;
    var go = apEl("button", "qm-btn qm-btn-primary", "Search");
    go.type = "submit";
    form.appendChild(input); form.appendChild(go);
    head.appendChild(form);
    ex.status = apEl("p", "qm-dash-empty of-ex-status");
    ex.status.hidden = true;
    head.appendChild(ex.status);
    wrap.appendChild(head);
    ex.results = apEl("div", "of-ex-results");
    wrap.appendChild(ex.results);
    ex.boardBox = apEl("div", "of-ex-board");
    ex.boardBox.hidden = true;
    wrap.appendChild(ex.boardBox);
    apDetail.appendChild(wrap);

    var timer = null;
    form.addEventListener("submit", function (e) { e.preventDefault(); clearTimeout(timer); exSearch(input.value); });
    input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { exSearch(input.value); }, 300); });
    if (ex.query) exSearch(ex.query);
    input.focus();
  }

  function exSetStatus(msg) { ex.status.textContent = msg || ""; ex.status.hidden = !msg; }

  function exSearch(raw) {
    var q = (raw || "").trim();
    ex.query = q;
    exShowResults();
    ex.results.innerHTML = "";
    exSetStatus("");
    if (q.replace(/\s/g, "").length < 2) return;
    ex.results.appendChild(apEl("p", "qm-dash-empty", "Searching…"));
    apGet("/api/search?q=" + encodeURIComponent(q)).then(function (d) {
      if (ex.query !== q) return;
      ex.results.innerHTML = "";
      exRender(d, q);
    }).catch(function (e) {
      if (ex.query !== q) return;
      ex.results.innerHTML = "";
      ex.results.appendChild(apEl("p", "qm-dash-empty", e.message));
    });
  }

  function exPlaceButton(p, source, via) {
    var b = apEl("button", "of-ex-place");
    b.type = "button";
    var t = apEl("span", "of-ex-place-name", p.name);
    b.appendChild(t);
    b.appendChild(apEl("span", "of-ex-place-meta", [EX_LEVEL[p.level] || p.level, p.context, p.id].filter(Boolean).join(" · ")));
    b.addEventListener("click", function () { exOpen(p.id, source, via); });
    return b;
  }

  function exGroupButton(g) {
    var b = apEl("button", "of-ex-place is-group");
    b.type = "button";
    b.appendChild(apEl("span", "of-ex-place-name", g.name));
    b.appendChild(apEl("span", "of-ex-place-meta", g.count + " " + (EX_PLURAL[g.level] || g.level).toLowerCase() + " with this name · show all"));
    b.addEventListener("click", function () {
      b.disabled = true;
      apGet("/api/search?kind=places&exact=1&limit=50&level=" + g.level + "&q=" + encodeURIComponent(g.name)).then(function (d) {
        var grp = (d.groups || [])[0];
        var frag = document.createDocumentFragment();
        (grp ? grp.items : []).forEach(function (p) { frag.appendChild(exPlaceButton(p, "search")); });
        b.parentNode.replaceChild(frag, b);
      }).catch(function (e) { b.disabled = false; exSetStatus(e.message); });
    });
    return b;
  }

  function exRender(d, q) {
    var any = false;
    (d.groups || []).forEach(function (g) {
      if (!g.items.length) return;
      any = true;
      ex.results.appendChild(apEl("p", "of-section-title", EX_PLURAL[g.level] || g.level));
      var list = apEl("div", "of-ex-list");
      g.items.forEach(function (p) {
        list.appendChild(p.type === "group" ? exGroupButton(p) : exPlaceButton(p, d.detected === "location_id" ? "location_id" : "search"));
      });
      ex.results.appendChild(list);
    });
    (d.people || []).forEach(function (p) {
      any = true;
      ex.results.appendChild(apEl("p", "of-section-title", d.detected === "account_id" ? "Account ID" : "Member"));
      var card = apEl("div", "of-action-box of-ex-person");
      card.appendChild(apEl("b", null, p.hidden ? "Private member" : p.name));
      card.appendChild(apEl("p", "ap-detail-meta", [p.public_id ? "Public ID " + String(p.public_id).replace(/(\d{4})(?=\d)/g, "$1 ") : null, p.age_group, p.location].filter(Boolean).join(" · ")));
      if (p.chain) {
        card.appendChild(apEl("p", "of-section-title", "Where they live"));
        ["zone", "state", "district", "tehsil", "village"].forEach(function (lvl) {
          var node = p.chain[lvl];
          if (!node || !node.id) return;
          var row = apEl("div", "of-ex-chain-row");
          row.appendChild(apEl("span", "of-ex-chain-level", EX_LEVEL[lvl]));
          row.appendChild(apEl("span", "of-ex-chain-name", node.name + " · " + node.id));
          var open = apEl("button", "qm-btn qm-btn-ghost of-small-btn", "Open");
          open.type = "button";
          open.addEventListener("click", function () { exOpen(node.id, "chain", d.detected === "account_id" ? q : null); });
          row.appendChild(open);
          card.appendChild(row);
        });
      } else if (d.detected === "account_id") {
        card.appendChild(apEl("p", "qm-dash-empty", "Where they live is shown only to staff whose area covers it."));
      }
      ex.results.appendChild(card);
    });
    if (!any) ex.results.appendChild(apEl("p", "qm-dash-empty", d.detected === "private_id" ? "Private IDs are never looked up. Use the member's Account ID or Public ID." : "Nothing matches “" + q + "”."));
  }

  function exShowResults() {
    if (ex.results) ex.results.hidden = false;
    if (ex.boardBox) { ex.boardBox.hidden = true; ex.boardBox.innerHTML = ""; ex.frame = null; }
  }

  function exOpen(locationId, source, via) {
    exSetStatus("Opening…");
    apApi("/api/office/explorer/open", { location_id: locationId, source: source, via: via || null }).then(function (d) {
      exSetStatus("");
      ex.results.hidden = true;
      ex.boardBox.hidden = false;
      ex.boardBox.innerHTML = "";
      var bar = apEl("div", "of-ex-board-bar");
      var back = apEl("button", "qm-btn qm-btn-ghost of-small-btn", "← Results");
      back.type = "button";
      back.addEventListener("click", exShowResults);
      bar.appendChild(back);
      bar.appendChild(apEl("b", "of-ex-board-title", d.place.label + " · " + d.place.name));
      var tab = apEl("a", "qm-btn qm-btn-ghost of-small-btn", "Open in new tab");
      tab.href = d.url.replace(/[?&]embed=1/, "");
      tab.target = "_blank"; tab.rel = "noopener";
      bar.appendChild(tab);
      ex.boardBox.appendChild(bar);
      var frame = apEl("iframe", "of-ex-frame");
      frame.title = d.place.name + " board (read only)";
      frame.src = d.url;
      ex.boardBox.appendChild(frame);
      ex.frame = frame;
    }).catch(function (e) { exSetStatus(e.message); });
  }

  // Breadcrumb and level clicks inside the embedded board come back here, so they are logged too.
  window.addEventListener("message", function (e) {
    if (e.origin !== window.location.origin || !ex.frame || e.source !== ex.frame.contentWindow) return;
    var m = e.data || {};
    if (m.type === "qm-explore-open" && typeof m.id === "string") exOpen(m.id, "breadcrumb");
  });

  function openSuppliers() {
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", "Supplier directory"));
    apDetail.appendChild(apEl("p", "ap-detail-meta", "Members registered as Suppliers where you work. To bring one into a case, open the case and use Add a Supplier."));
    apGet("/api/office/suppliers").then(function (d) {
      if (!d.suppliers.length) { apDetail.appendChild(apEl("p", "qm-dash-empty", "No Suppliers registered in your area yet.")); return; }
      var table = apEl("table", "ap-diff ap-staff-table");
      var head = apEl("tr");
      ["Supplier", "Service", "Where", "Karma", "Price list"].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
      table.appendChild(head);
      d.suppliers.forEach(function (s) {
        var tr = apEl("tr");
        var who = apEl("td");
        who.appendChild(apEl("div", null, s.name || "Supplier"));
        if (s.description) who.appendChild(apEl("small", "ap-staff-id", s.description));
        tr.appendChild(who);
        tr.appendChild(apEl("td", null, s.service_category));
        tr.appendChild(apEl("td", null, s.location));
        tr.appendChild(apEl("td", null, "★ " + s.karma.total));
        tr.appendChild(apEl("td", null, s.price_list || "—"));
        table.appendChild(tr);
      });
      var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table); apDetail.appendChild(wrap);
    }).catch(function (e) { apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function caseAssignBox(c, agents) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", c.agent_user_id ? "Move to another Agent" : "Assign an Agent"));
    if (!agents.length) {
      box.appendChild(apEl("p", "ap-detail-meta", "No active Agent works in this area yet."));
      return box;
    }
    var select = apEl("select", "ap-reply-input of-select");
    select.setAttribute("aria-label", "Agent");
    agents.forEach(function (a) {
      if (a.user_id === c.agent_user_id) return;
      var o = apEl("option", null, a.name + " · " + a.location + " · " + a.open_cases + " open");
      o.value = a.user_id;
      select.appendChild(o);
    });
    if (!select.options.length) {
      box.appendChild(apEl("p", "ap-detail-meta", "No other Agent works in this area."));
      return box;
    }
    var note = apEl("input", "ap-reply-input");
    note.type = "text"; note.maxLength = 1000; note.placeholder = "Note for the Agent (optional, staff only)";
    var btn = apEl("button", "qm-btn qm-btn-primary", c.agent_user_id ? "Move case" : "Assign");
    btn.type = "button";
    var msg = apEl("p", "ap-detail-meta");
    btn.addEventListener("click", function () {
      btn.disabled = true;
      apApi("/api/office/cases/" + c.id + "/assign", { agent_user_id: Number(select.value), note: note.value })
        .then(function (r) { apLoadFeed(); apOpenCase(c.id); })
        .catch(function (e) { btn.disabled = false; msg.textContent = e.message; msg.className = "qm-summary-error"; });
    });
    box.appendChild(select); box.appendChild(note);
    var row = apEl("div", "of-action-row"); row.appendChild(btn); box.appendChild(row);
    box.appendChild(apEl("p", "ap-detail-meta", "Fewest open cases first. Only Agents working in this case's area are listed."));
    box.appendChild(msg);
    return box;
  }

  function caseEscalateBox(c) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", "Escalate"));
    var reason = apEl("input", "ap-reply-input");
    reason.type = "text"; reason.maxLength = 1000; reason.placeholder = "Why does this need a senior look? (staff only)";
    var btn = apEl("button", "qm-btn qm-btn-ghost", "Escalate case");
    btn.type = "button";
    var msg = apEl("p", "ap-detail-meta");
    btn.addEventListener("click", function () {
      if (!reason.value.trim()) { msg.textContent = "Say why you're escalating it."; msg.className = "qm-summary-error"; return; }
      btn.disabled = true;
      apApi("/api/office/cases/" + c.id + "/escalate", { reason: reason.value })
        .then(function () { apLoadFeed(); apOpenCase(c.id); })
        .catch(function (e) { btn.disabled = false; msg.textContent = e.message; msg.className = "qm-summary-error"; });
    });
    box.appendChild(reason);
    var row = apEl("div", "of-action-row"); row.appendChild(btn); box.appendChild(row);
    box.appendChild(apEl("p", "ap-detail-meta", "The member sees \u201cpassed up for senior review\u201d. Your reason stays with staff."));
    box.appendChild(msg);
    return box;
  }

  function openAgents() {
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", "Agents"));
    apDetail.appendChild(apEl("p", "ap-detail-meta", "Active Agents in your area. To give one a case, open the case."));
    fetch("/api/office/agents")
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Could not load"); return j; }); })
      .then(function (d) {
        if (!d.agents.length) { apDetail.appendChild(apEl("p", "qm-dash-empty", "No Agents yet.")); return; }
        var table = apEl("table", "ap-diff ap-staff-table");
        var head = apEl("tr");
        ["Agent", "Works in", "Open", "Oldest open", "Resolved", "Agent since"].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
        table.appendChild(head);
        d.agents.forEach(function (a) {
          var tr = apEl("tr");
          var who = apEl("td");
          who.appendChild(apEl("div", null, a.name));
          if (a.public_id) who.appendChild(apEl("small", "ap-staff-id", "ID " + apSpacedId(a.public_id)));
          tr.appendChild(who);
          tr.appendChild(apEl("td", null, a.location));
          tr.appendChild(apEl("td", null, String(a.open_cases)));
          tr.appendChild(apEl("td", null, a.oldest_open ? apAgo(a.oldest_open) : "—"));
          tr.appendChild(apEl("td", null, String(a.resolved_cases)));
          tr.appendChild(apEl("td", null, a.since ? String(a.since).slice(0, 10) : "—"));
          table.appendChild(tr);
        });
        var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table); apDetail.appendChild(wrap);
      })
      .catch(function (e) { apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- detail renderers moved from dashboard.js's Admin Queue (unchanged behaviour) ----
  // Profile Changes (2026-12-03) -- and the Identity filter's tickets, which share the same
  // table and decide route but had no detail pane until now. Old vs new per field, reason,
  // proof attachments, a stale warning, then Approve / Reject with an optional note.
  function apOpenProfileChange(id) {
    fetch("/api/admin/profile-changes/" + id)
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Could not load"); return j; }); })
      .then(function (t) {
        apDetail.innerHTML = "";
        apDetail.appendChild(apEl("h3", "ap-detail-title", (t.ref ? t.ref + " · " : "") + t.title));
        var who = [t.member.name || "Unknown"];
        if (t.member.public_id) who.push("Public ID " + String(t.member.public_id).replace(/(\d{4})(?=\d)/g, "$1 "));
        if (t.member.location) who.push(t.member.location);
        apDetail.appendChild(apEl("p", "ap-detail-meta", who.join(" · ")));
        apDetail.appendChild(apEl("p", "ap-detail-meta", "Submitted " + apAgo(t.created_at) + " · status: " + t.status));

        var table = apEl("table", "ap-diff");
        var head = apEl("tr");
        var hasWas = t.rows.some(function (r) { return r.was !== null; });
        ["Field", hasWas ? "When asked" : "Current", "Requested"].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
        table.appendChild(head);
        t.rows.forEach(function (r) {
          var tr = apEl("tr");
          tr.appendChild(apEl("td", null, r.label));
          tr.appendChild(apEl("td", "ap-diff-old", (hasWas ? r.was : r.current) || "(empty)"));
          tr.appendChild(apEl("td", "ap-diff-new", r.requested || "(remove)"));
          table.appendChild(tr);
        });
        var wrap = apEl("div", "ap-diff-wrap");
        wrap.appendChild(table);
        apDetail.appendChild(wrap);

        if (t.stale.length) {
          apDetail.appendChild(apEl("p", "ap-diff-stale", "The member's " + t.stale.join(", ").toLowerCase() + " changed after this request. Approving is blocked; reject and ask them to send it again."));
        }
        apDetail.appendChild(apEl("p", "ap-detail-body", "Reason: " + (t.reason || "(none given)")));
        (t.attachments || []).forEach(function (a) {
          var link = apEl("a", "ap-attachment-link", "📎 " + (a.filename || "attachment"));
          link.href = "/api/admin/profile-changes/" + t.id + "/attachments/" + a.id;
          apDetail.appendChild(link);
        });
        if (t.status !== "pending") {
          if (t.decision_note) apDetail.appendChild(apEl("p", "ap-detail-meta", "Note: " + t.decision_note));
          return;
        }
        var actions = apEl("div", "ap-actions");
        var note = document.createElement("input");
        note.type = "text"; note.placeholder = "Note (optional)"; note.className = "ap-reply-input"; note.maxLength = 500;
        var rejectBtn = apEl("button", "qm-btn qm-btn-ghost", "Reject");
        var approveBtn = apEl("button", "qm-btn qm-btn-primary", "Approve");
        rejectBtn.type = approveBtn.type = "button";
        approveBtn.disabled = t.stale.length > 0;
        function decide(approve) {
          rejectBtn.disabled = approveBtn.disabled = true;
          apApi("/api/admin/profile-changes/" + id + "/decide", { approve: approve, note: note.value.trim() })
            .then(function () { apLoadFeed(); apOpenProfileChange(id); })
            .catch(function (e) {
              rejectBtn.disabled = false; approveBtn.disabled = t.stale.length > 0;
              var err = apDetail.querySelector(".ap-diff-stale.is-error") || apEl("p", "ap-diff-stale is-error");
              err.textContent = e.message;
              apDetail.appendChild(err);
            });
        }
        rejectBtn.addEventListener("click", function () { decide(false); });
        approveBtn.addEventListener("click", function () { decide(true); });
        actions.appendChild(note); actions.appendChild(rejectBtn); actions.appendChild(approveBtn);
        apDetail.appendChild(actions);
      })
      .catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- Staff and roles + Audit log (2026-12-03, Back Office step 4). Mentor-only buttons
  // (dashboard.html gates them on is_admin); both draw into the right-hand detail pane until
  // the /office shell (step 5) gives them their own place. ----
  function apUtc(ts) { return ts && ts.indexOf("T") < 0 ? ts.replace(" ", "T") + "Z" : ts; }
  function apSpacedId(id) { return id ? String(id).replace(/(\d{4})(?=\d)/g, "$1 ") : ""; }
  function apGet(url) {
    return fetch(url).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Could not load"); return j; }); });
  }
  function apClearSelection() {
    apList.querySelectorAll(".is-selected").forEach(function (n) { n.classList.remove("is-selected"); });
    officeShowDetail();
  }

  function apOpenStaff() {
    apClearSelection();
    apGet("/api/admin/staff").then(function (d) {
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", "Staff and roles"));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "Nayak/Nayika come from elections and Agents from the Agents list, so they aren't granted here."));

      var table = apEl("table", "ap-diff ap-staff-table");
      var head = apEl("tr");
      ["Person", "Role", "Location", ""].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
      table.appendChild(head);
      function personCell(name, publicId) {
        var td = apEl("td");
        td.appendChild(apEl("div", null, name || "Unknown"));
        if (publicId) td.appendChild(apEl("small", "ap-staff-id", "ID " + apSpacedId(publicId)));
        return td;
      }
      d.founders.forEach(function (f) {
        var tr = apEl("tr");
        tr.appendChild(personCell(f.name, f.public_id));
        tr.appendChild(apEl("td", null, f.label));
        tr.appendChild(apEl("td", null, "Earth"));
        tr.appendChild(apEl("td", "ap-staff-fixed", "Founder · can't be removed"));
        table.appendChild(tr);
      });
      d.roles.forEach(function (r) {
        var tr = apEl("tr");
        tr.appendChild(personCell(r.name, r.public_id));
        tr.appendChild(apEl("td", null, r.label));
        tr.appendChild(apEl("td", null, (r.location_name || r.location_id) + " (" + r.level + ")"));
        var act = apEl("td");
        var revoke = apEl("button", "qm-btn qm-btn-ghost ap-staff-revoke", "Remove");
        revoke.type = "button";
        revoke.addEventListener("click", function () {
          if (revoke.dataset.confirm !== "1") { revoke.dataset.confirm = "1"; revoke.textContent = "Confirm remove"; return; }
          revoke.disabled = true;
          apApi("/api/admin/staff/" + r.id + "/revoke", {}).then(apOpenStaff)
            .catch(function (e) { revoke.disabled = false; revoke.textContent = e.message; });
        });
        act.appendChild(revoke);
        tr.appendChild(act);
        table.appendChild(tr);
      });
      var wrap = apEl("div", "ap-diff-wrap");
      wrap.appendChild(table);
      apDetail.appendChild(wrap);
      if (!d.roles.length) apDetail.appendChild(apEl("p", "ap-detail-meta", "No Managers yet."));

      // Grant: check first (names the person and place), then confirm.
      var form = apEl("div", "ap-staff-grant");
      form.appendChild(apEl("h4", "ap-staff-sub", "Add a Manager"));
      function field(label, placeholder, max) {
        var l = apEl("label", "ap-staff-field");
        l.appendChild(apEl("span", null, label));
        var i = document.createElement("input");
        i.type = "text"; i.placeholder = placeholder; i.maxLength = max; i.className = "ap-reply-input";
        l.appendChild(i); form.appendChild(l);
        return i;
      }
      var pid = field("Public ID", "e.g. 0297 4666 7096", 20);
      var loc = field("Location ID", "e.g. CS.DL.3 (a District)", 40);
      var note = field("Note (optional)", "Why this person", 500);
      var status = apEl("p", "ap-detail-meta ap-staff-status");
      var actions = apEl("div", "ap-actions");
      var check = apEl("button", "qm-btn qm-btn-ghost", "Check");
      var confirm = apEl("button", "qm-btn qm-btn-primary", "Make Manager");
      check.type = confirm.type = "button";
      confirm.hidden = true;
      function reset() { confirm.hidden = true; status.textContent = ""; status.classList.remove("is-error"); }
      [pid, loc].forEach(function (i) { i.addEventListener("input", reset); });
      function body(preview) { return { public_id: pid.value.trim(), location_id: loc.value.trim(), note: note.value.trim(), preview: preview }; }
      check.addEventListener("click", function () {
        reset(); check.disabled = true;
        apApi("/api/admin/staff/grant", body(true)).then(function (p) {
          status.textContent = "Make " + p.name + " (ID " + apSpacedId(p.public_id) + ") Manager for " + (p.location_name || p.location_id) + " (" + p.level + ")?";
          confirm.hidden = false;
        }).catch(function (e) { status.textContent = e.message; status.classList.add("is-error"); })
          .then(function () { check.disabled = false; });
      });
      confirm.addEventListener("click", function () {
        confirm.disabled = true;
        apApi("/api/admin/staff/grant", body(false)).then(apOpenStaff)
          .catch(function (e) { confirm.disabled = false; status.textContent = e.message; status.classList.add("is-error"); });
      });
      actions.appendChild(check); actions.appendChild(confirm);
      form.appendChild(actions); form.appendChild(status);
      apDetail.appendChild(form);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  var AP_AUDIT_TARGETS = {
    profile_change: "Profile change", staff_role: "Staff role", case: "Case", query: "Support query",
    council_message: "Council message", report: "Citizen report", id_recovery: "ID recovery",
    account_recovery: "Account recovery", account_id_request: "Account ID", local_area_move: "Local Area move",
    nomination: "Nomination", logout_review: "Review", q_card: "Q-Card",
  };
  var AP_AUDIT_ACTIONS = { grant_role: "granted role", revoke_role: "removed role", reset_pin: "reset PIN", mark_paid: "marked paid",
    mark_free: "marked free", mark_delivered: "marked delivered" };
  var AP_ROLE_NAMES = { mentor: "Mentor", manager: "Manager", council: "Council", agent: "Agent" };
  function apAuditSummary(a) {
    var what = AP_AUDIT_ACTIONS[a.action] || a.action;
    var item = (AP_AUDIT_TARGETS[a.target_type] || a.target_type) + " " + (a.target_ref || ("#" + (a.target_id || "")));
    if (a.target_type === "staff_role") {
      var v = a.after && a.after.role ? a.after : (a.before || {});
      item = "Manager · " + (v.name || "") + " · " + (v.location_name || v.location_id || "");
    }
    return what + " · " + item;
  }
  function apOpenAudit() {
    apClearSelection();
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", "Audit log"));
    apDetail.appendChild(apEl("p", "ap-detail-meta", "Every approve, reject, assign, reply and role change by staff, newest first."));
    var list = apEl("div", "ap-audit-list");
    apDetail.appendChild(list);
    var more = apEl("button", "qm-btn qm-btn-ghost", "Load more");
    more.type = "button"; more.hidden = true;
    apDetail.appendChild(more);
    var lastId = null;
    function load() {
      more.disabled = true;
      apGet("/api/admin/audit?limit=50" + (lastId ? "&before=" + lastId : "")).then(function (d) {
        if (!d.actions.length && !lastId) list.appendChild(apEl("p", "qm-dash-empty", "Nothing recorded yet."));
        d.actions.forEach(function (a) {
          lastId = a.id;
          var row = apEl("div", "ap-audit-row");
          row.appendChild(apEl("div", "ap-audit-what", apAuditSummary(a)));
          var by = (a.actor_name || "Unknown") + (a.actor_role ? " (" + (AP_ROLE_NAMES[a.actor_role] || a.actor_role) + ")" : "") + " · " + apAgo(apUtc(a.created_at));
          row.appendChild(apEl("div", "ap-detail-meta", by));
          if (a.before && a.after && a.target_type === "profile_change") {
            Object.keys(a.after).forEach(function (k) {
              row.appendChild(apEl("div", "ap-audit-change", k + ": " + (a.before[k] || "(empty)") + " → " + (a.after[k] || "(removed)")));
            });
          }
          if (a.note) row.appendChild(apEl("div", "ap-detail-meta", "Note: " + a.note));
          list.appendChild(row);
        });
        more.hidden = d.actions.length < 50;
        more.disabled = false;
      }).catch(function (e) { list.appendChild(apEl("p", "qm-dash-empty", e.message)); });
    }
    more.addEventListener("click", load);
    load();
  }

  function apOpenReport(id) {
    fetch("/api/reports/" + id).then(function (r) { return r.json(); }).then(function (r) {
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", "Citizen Report #" + r.id));
      apDetail.appendChild(apEl("p", "ap-detail-meta", (r.author_name || "Anonymous Citizen") + " · " + r.location_level + " " + r.location_id));
      apDetail.appendChild(apEl("p", "ap-detail-body", r.body));
      var updatesBox = apEl("div", "ap-updates");
      (r.updates || []).forEach(function (u) {
        var row = apEl("div", "ap-update-row");
        row.appendChild(apEl("b", "", (u.author_name || u.author_role || "System") + " "));
        row.appendChild(apEl("span", "", u.update_type + (u.message ? ": " + u.message : "") + " · " + apAgo(u.created_at)));
        updatesBox.appendChild(row);
      });
      apDetail.appendChild(updatesBox);

      var actions = apEl("div", "ap-actions");
      var replyInput = document.createElement("input");
      replyInput.type = "text"; replyInput.placeholder = "Add a comment…"; replyInput.className = "ap-reply-input";
      actions.appendChild(replyInput);

      function doUpdate(type) {
        apApi("/api/reports/" + id + "/update", { update_type: type, message: replyInput.value })
          .then(function () { apLoadFeed(); apOpenReport(id); })
          .catch(function (e) { alert(e.message); });
      }
      [["comment", "Comment"], ["acknowledged", "Acknowledge"], ["resolved", "Resolve"], ["denied", "Deny"]].forEach(function (x) {
        var btn = apEl("button", "qm-btn qm-btn-ghost", x[1]); btn.type = "button";
        btn.addEventListener("click", function () { doUpdate(x[0]); });
        actions.appendChild(btn);
      });
      var escBtn = apEl("button", "qm-btn qm-btn-primary", "Escalate"); escBtn.type = "button";
      escBtn.addEventListener("click", function () {
        apApi("/api/reports/" + id + "/escalate", {}).then(function () { apLoadFeed(); apOpenReport(id); }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(escBtn);
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function apOpenIdRecovery(id) {
    fetch("/api/admin/recover-id").then(function (r) { return r.json(); }).then(function (data) {
      var rq = (data.requests || []).filter(function (x) { return x.id === id; })[0];
      apDetail.innerHTML = "";
      if (!rq) { apDetail.appendChild(apEl("p", "qm-dash-empty", "Not found.")); return; }
      apDetail.appendChild(apEl("h3", "ap-detail-title", "ID Recovery — " + rq.name));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "DOB " + rq.dob + " · status: " + rq.status));
      apDetail.appendChild(apEl("p", "ap-detail-body", rq.note || "(no note)"));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "Contact: " + (rq.phone || rq.email || "—")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "Mailing address: " + rq.mailing_address));

      var actions = apEl("div", "ap-actions");
      if (rq.candidate_user_id && rq.status !== "sent" && rq.status !== "rejected") {
        var revealBtn = apEl("button", "qm-btn qm-btn-primary", "Approve & reveal ID"); revealBtn.type = "button";
        revealBtn.addEventListener("click", function () {
          if (!window.confirm("Reveal this member's real Private ID for the physical letter? This is logged.")) return;
          apApi("/api/admin/recover-id/" + id + "/reveal", {}).then(function (res) {
            return apApi("/api/admin/recover-id/" + id + "/decide", { status: "sent" }).then(function () {
              alert("Private ID: " + res.private_code + "\n\nWrite this into the physical letter now. It will not be shown again here.");
              apLoadFeed(); apOpenIdRecovery(id);
            });
          }).catch(function (e) { alert(e.message); });
        });
        actions.appendChild(revealBtn);
      }
      if (rq.status !== "sent" && rq.status !== "rejected") {
        var rejectBtn = apEl("button", "qm-btn qm-btn-ghost", "Reject"); rejectBtn.type = "button";
        rejectBtn.addEventListener("click", function () {
          apApi("/api/admin/recover-id/" + id + "/decide", { status: "rejected" })
            .then(function () { apLoadFeed(); apOpenIdRecovery(id); }).catch(function (e) { alert(e.message); });
        });
        actions.appendChild(rejectBtn);
      }
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function apOpenQuery(id) {
    fetch("/api/admin/queries/" + id).then(function (r) { return r.json(); }).then(function (q) {
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", q.subject));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "Category: " + q.category + " · status: " + q.status +
        (q.language_name ? " · written in " + q.language_name : "")));
      apDetail.appendChild(apEl("p", "ap-detail-body", q.body));
      var repliesBox = apEl("div", "ap-updates");
      (q.replies || []).forEach(function (r) {
        var row = apEl("div", "ap-update-row");
        if (window.QMAvatar) row.appendChild(window.QMAvatar.render({ name: r.author_name, gender: r.author_gender, profile_picture_url: r.author_profile_picture_url }, 22));
        row.appendChild(apEl("b", "", r.author_name + " "));
        row.appendChild(apEl("span", "", r.message + " · " + apAgo(r.created_at)));
        repliesBox.appendChild(row);
      });
      apDetail.appendChild(repliesBox);

      var actions = apEl("div", "ap-actions");
      var replyInput = document.createElement("input");
      replyInput.type = "text"; replyInput.placeholder = "Write a reply…"; replyInput.className = "ap-reply-input";
      actions.appendChild(replyInput);
      var replyBtn = apEl("button", "qm-btn qm-btn-primary", "Reply"); replyBtn.type = "button";
      replyBtn.addEventListener("click", function () {
        if (!replyInput.value.trim()) return;
        apApi("/api/admin/queries/" + id + "/reply", { message: replyInput.value })
          .then(function () { apLoadFeed(); apOpenQuery(id); }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(replyBtn);
      var closeBtn = apEl("button", "qm-btn qm-btn-ghost", "Close ticket"); closeBtn.type = "button";
      closeBtn.addEventListener("click", function () {
        apApi("/api/admin/queries/" + id + "/close", {}).then(function () { apLoadFeed(); apDetail.innerHTML = ""; }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(closeBtn);
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function apOpenAccountRecovery(id) {
    // Detail fetch, reply and close all reuse the EXISTING /api/admin/queries/* routes
    // unchanged -- they already operate generically on any admin_queries row (its own
    // admin_queries_core.get() is a plain SELECT *, so the account_recovery-only columns come
    // back for free) and are already gated the equivalent way. Only the three account-recovery-
    // specific actions below (verify/reveal/generate-pin) call new routes.
    fetch("/api/admin/queries/" + id).then(function (r) { return r.json(); }).then(function (q) {
      apDetail.innerHTML = "";
      var loc = {};
      try { loc = q.present_location_json ? JSON.parse(q.present_location_json) : {}; } catch (e) { loc = {}; }
      var locLabel = ["village", "tehsil", "district", "state", "country", "continent"]
        .map(function (lvl) { return loc[lvl] && loc[lvl].name; }).filter(Boolean).join(", ") || "—";
      var contactLabel = { phone: "Phone", email: "Email", member_private_id: "Member Private ID" }[q.contact_method] || (q.contact_method || "—");

      apDetail.appendChild(apEl("h3", "ap-detail-title", "Account Recovery — " + (q.guest_name || "Unknown")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "DOB " + (q.date_of_birth || "—") + " · status: " + q.status + " · verification: " + (q.verification_status || "pending")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "Present location: " + locLabel));
      apDetail.appendChild(apEl("p", "ap-detail-meta", "Contact method: " + contactLabel + " · value: " + (q.guest_contact || "—")));
      if (q.verification_notes) {
        var notesBox = apEl("div", "ap-detail-body");
        notesBox.appendChild(apEl("b", "", "Internal verification notes (never shown to the requester):"));
        q.verification_notes.split("\n").forEach(function (line) { notesBox.appendChild(apEl("div", "", line)); });
        apDetail.appendChild(notesBox);
      }

      var repliesBox = apEl("div", "ap-updates");
      (q.replies || []).forEach(function (r) {
        var row = apEl("div", "ap-update-row");
        row.appendChild(apEl("b", "", r.author_name + " "));
        row.appendChild(apEl("span", "", r.message + " · " + apAgo(r.created_at)));
        repliesBox.appendChild(row);
      });
      apDetail.appendChild(repliesBox);

      var actions = apEl("div", "ap-actions");

      // Step 1: verification (Part 5.1) -- required before either recovery action is allowed.
      var notesInput = document.createElement("input");
      notesInput.type = "text"; notesInput.placeholder = "Internal verification notes (not shown to requester)…"; notesInput.className = "ap-reply-input";
      actions.appendChild(notesInput);
      var verifyBtn = apEl("button", "qm-btn qm-btn-primary", "Mark Verified"); verifyBtn.type = "button";
      verifyBtn.addEventListener("click", function () {
        apApi("/api/admin/account-recovery/" + id + "/verify", { status: "verified", notes: notesInput.value })
          .then(function () { apLoadFeed(); apOpenAccountRecovery(id); }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(verifyBtn);
      var rejectVerifyBtn = apEl("button", "qm-btn qm-btn-ghost", "Mark Rejected"); rejectVerifyBtn.type = "button";
      rejectVerifyBtn.addEventListener("click", function () {
        apApi("/api/admin/account-recovery/" + id + "/verify", { status: "rejected", notes: notesInput.value })
          .then(function () { apLoadFeed(); apOpenAccountRecovery(id); }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(rejectVerifyBtn);
      apDetail.appendChild(actions);

      // Step 2: the two recovery actions -- only ever shown once verification_status is
      // 'verified'; the backend enforces this too (Part 6: never rely on hiding a button alone).
      if (q.verification_status === "verified" && q.status !== "closed") {
        var resolveBox = apEl("div", "ap-actions");
        var candidateInput = document.createElement("input");
        candidateInput.type = "text"; candidateInput.placeholder = "Verified account's 9-digit Private ID…"; candidateInput.className = "ap-reply-input";
        resolveBox.appendChild(candidateInput);

        var revealBtn = apEl("button", "qm-btn qm-btn-primary", "Reveal Private ID"); revealBtn.type = "button";
        revealBtn.addEventListener("click", function () {
          if (!window.confirm("Reveal this member's real Private ID? This is logged.")) return;
          apApi("/api/admin/account-recovery/" + id + "/reveal-private-id", { candidate_private_id: candidateInput.value })
            .then(function (res) {
              alert("Private ID: " + res.private_code + "\n\nTell the verified person now. It will not be shown again here.");
              apLoadFeed(); apOpenAccountRecovery(id);
            }).catch(function (e) { alert(e.message); });
        });
        resolveBox.appendChild(revealBtn);

        var pinBtn = apEl("button", "qm-btn qm-btn-primary", "Generate Temporary PIN"); pinBtn.type = "button";
        pinBtn.addEventListener("click", function () {
          if (!window.confirm("Generate a new temporary PIN for this account? This replaces their current PIN immediately and is logged.")) return;
          apApi("/api/admin/account-recovery/" + id + "/generate-pin", { candidate_private_id: candidateInput.value })
            .then(function (res) {
              alert("Temporary PIN: " + res.temporary_pin + "\n\nTell the verified person now. It will not be shown again here.");
              apLoadFeed(); apOpenAccountRecovery(id);
            }).catch(function (e) { alert(e.message); });
        });
        resolveBox.appendChild(pinBtn);
        apDetail.appendChild(resolveBox);
      }

      // Reply/close reuse the EXISTING query reply/close routes unchanged.
      var replyActions = apEl("div", "ap-actions");
      var replyInput = document.createElement("input");
      replyInput.type = "text"; replyInput.placeholder = "Write a reply…"; replyInput.className = "ap-reply-input";
      replyActions.appendChild(replyInput);
      var replyBtn = apEl("button", "qm-btn qm-btn-ghost", "Reply"); replyBtn.type = "button";
      replyBtn.addEventListener("click", function () {
        if (!replyInput.value.trim()) return;
        apApi("/api/admin/queries/" + id + "/reply", { message: replyInput.value })
          .then(function () { apLoadFeed(); apOpenAccountRecovery(id); }).catch(function (e) { alert(e.message); });
      });
      replyActions.appendChild(replyBtn);
      var closeBtn = apEl("button", "qm-btn qm-btn-ghost", "Close ticket"); closeBtn.type = "button";
      closeBtn.addEventListener("click", function () {
        apApi("/api/admin/queries/" + id + "/close", {}).then(function () { apLoadFeed(); apDetail.innerHTML = ""; }).catch(function (e) { alert(e.message); });
      });
      replyActions.appendChild(closeBtn);
      apDetail.appendChild(replyActions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function apOpenCouncil(id) {
    fetch("/api/admin/panel/council/" + id).then(function (r) { return r.json(); }).then(function (m) {
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", m.subject || "(no subject)"));
      apDetail.appendChild(apEl("p", "ap-detail-meta", m.level.charAt(0).toUpperCase() + m.level.slice(1) +
        " " + m.location_id + " · status: " + m.status));
      var bodyP = document.createElement("p"); bodyP.className = "ap-detail-body";
      bodyP.appendChild(window.qmRenderFormattedText(m.body));
      apDetail.appendChild(bodyP);

      (m.attachments || []).forEach(function (att) {
        var link = document.createElement("a");
        link.href = "/api/qmail/attachments/" + att.id; link.target = "_blank"; link.rel = "noopener noreferrer";
        link.className = "ap-attachment-link";
        link.textContent = "📎 " + att.filename + " (" + Math.round(att.byte_size / 1024) + " KB)";
        apDetail.appendChild(link);
      });

      var repliesBox = apEl("div", "ap-updates");
      (m.actions || []).filter(function (a) { return a.action === "replied"; }).forEach(function (a) {
        var row = apEl("div", "ap-update-row");
        row.appendChild(apEl("b", "", a.actor_name + " "));
        var span = document.createElement("span");
        span.appendChild(window.qmRenderFormattedText(a.detail));
        span.appendChild(document.createTextNode(" · " + apAgo(a.created_at)));
        row.appendChild(span);
        repliesBox.appendChild(row);
      });
      apDetail.appendChild(repliesBox);

      if (m.status !== "closed") {
        var actions2 = apEl("div", "ap-actions");
        var replyInput = document.createElement("input");
        replyInput.type = "text"; replyInput.placeholder = "Write a reply…"; replyInput.className = "ap-reply-input";
        actions2.appendChild(replyInput);
        var replyBtn = apEl("button", "qm-btn qm-btn-primary", "Reply"); replyBtn.type = "button";
        replyBtn.addEventListener("click", function () {
          if (!replyInput.value.trim()) return;
          apApi("/api/admin/panel/council/" + id + "/reply", { message: replyInput.value })
            .then(function () { apLoadFeed(); apOpenCouncil(id); }).catch(function (e) { alert(e.message); });
        });
        actions2.appendChild(replyBtn);
        var closeBtn2 = apEl("button", "qm-btn qm-btn-ghost", "Close"); closeBtn2.type = "button";
        closeBtn2.addEventListener("click", function () {
          apApi("/api/admin/panel/council/" + id + "/close", {}).then(function () { apLoadFeed(); apOpenCouncil(id); }).catch(function (e) { alert(e.message); });
        });
        actions2.appendChild(closeBtn2);
        apDetail.appendChild(actions2);
      }
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  loadNav();
})();
