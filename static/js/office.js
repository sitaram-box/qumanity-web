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

  // Localization (plan Step 10, 2026-12-07): T(key, English, vars) reads the current language at
  // call time, area "office"; the open view redraws on "qm-lang". Member-written text, names,
  // IDs and refs are never translated. Sidebar and list titles come translated from the server.
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }
  function statusLabel(s) { return s ? T("office.status." + s, String(s).replace(/_/g, " ")) : ""; }
  function levelLabel(l) { return l ? T("office.level." + l, l.charAt(0).toUpperCase() + l.slice(1)) : ""; }
  function oops() { return T("office.error", "Something went wrong"); }
  function couldNotLoad() { return T("office.could_not_load", "Could not load"); }

  // ---- shared helpers (same contract as the old dashboard.js ones) ----
  function apEl(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function apApi(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || oops()); return j; }); });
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
    if (s < 60) return T("office.ago.now", "just now");
    if (s < 3600) return T("office.ago.min", "{n} min ago", { n: N(Math.floor(s / 60)) });
    if (s < 86400) return T("office.ago.h", "{n} h ago", { n: N(Math.floor(s / 3600)) });
    return T("office.ago.d", "{n} d ago", { n: N(Math.floor(s / 86400)) });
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
  function sourceLabel(s) {
    return { report: T("office.source.report", "Citizen report"), id_recovery: T("office.source.id_recovery", "ID recovery"),
      query: T("office.source.query", "Support"), council: T("office.source.council", "Council inbox"),
      identity: T("office.source.identity", "Identity"), account_recovery: T("office.source.account_recovery", "Account recovery"),
      profile_change: T("office.source.profile_change", "Profile change"), local_area: T("office.source.local_area", "Local Area move"),
      "case": T("office.source.case", "Service request"), compass: T("office.source.compass", "Compass task"),
      abuse: T("office.source.abuse", "Abuse report"), deletion: T("office.source.deletion", "Account deletion"),
      duplicate: T("office.source.duplicate", "Possible duplicate") ,
      minor_guardian: T("office.source.minor_guardian", "Guardian confirmation"),
      minor_spend: T("office.source.minor_spend", "Spend request"),
      minor_age_check: T("office.source.minor_age_check", "Date of birth: second approval") }[s];
  }
  function roleLabel(r) {
    if (r.role === "council") {
      var slug = String(r.label || "").toLowerCase().replace(/\s+/g, "_");
      return T("office.council_title." + slug, r.label);
    }
    return T("office.role." + r.role, r.label);
  }

  function loadNav() {
    return fetch("/api/office/me").then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || couldNotLoad()); return j; }); })
      .then(function (me) {
        rolesEl.textContent = me.roles.map(function (r) {
          var where = r.level === "earth" ? T("office.level_plural.earth", "Earth") : (r.location_name || r.location_id);
          return roleLabel(r) + " · " + where;
        }).join("  ·  ");
        navEl.innerHTML = "";
        me.sections.forEach(function (sec) {
          if (sec.title) navEl.appendChild(apEl("div", "of-nav-title", sec.title));
          sec.items.forEach(function (it) { navEl.appendChild(navButton(it.key, it.label, it.count)); });
        });
        if (me.tools.length) {
          navEl.appendChild(apEl("div", "of-nav-title", T("office.nav.tools", "Tools")));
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
    apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.select_item", "Select an item from the list.")));
    if (key === "staff" || key === "audit" || key === "agents" || key === "suppliers" || key === "explorer" || key === "stamps" || key === "status_settings") {
      shell.classList.add("is-tool");
      listTitle.textContent = { staff: T("office.tool.staff", "Staff and roles"), audit: T("office.tool.audit", "Audit log"),
        agents: T("office.tool.agents", "Agents"), suppliers: T("office.tool.suppliers", "Supplier directory"),
        explorer: T("office.tool.explorer", "Location Explorer"), stamps: T("office.tool.stamps", "Stamps"),
        status_settings: T("office.tool.status_settings", "Status settings") }[key];
      listCount.textContent = "";
      apList.innerHTML = "";
      if (key === "staff") apOpenStaff();
      else if (key === "audit") apOpenAudit();
      else if (key === "suppliers") openSuppliers();
      else if (key === "explorer") openExplorer();
      else if (key === "stamps") openStamps();
      else if (key === "status_settings") openStatusSettings();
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
    apList.appendChild(apEl("p", "qm-dash-empty", T("office.loading", "Loading…")));
    fetch("/api/office/queue/" + encodeURIComponent(key))
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || couldNotLoad()); return j; }); })
      .then(function (d) {
        if (key !== current) return;
        items = d.items || [];
        var btn = navEl.querySelector('.of-nav-item[data-key="' + key + '"] .of-nav-label');
        listTitle.textContent = btn ? btn.textContent : T("office.queue_word", "Queue");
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
      if (current === "abuse") {   // Abuse reports: most urgent first, then the one due soonest
        var pa = ABUSE_RANK[(a.extra || {}).priority], pb = ABUSE_RANK[(b.extra || {}).priority];
        if (pa !== pb) return pa - pb;
        return (apUtcMs((a.extra || {}).due_at) || 0) - (apUtcMs((b.extra || {}).due_at) || 0);
      }
      var x = apUtcMs(a.created_at) || 0, y = apUtcMs(b.created_at) || 0;
      return oldestFirst ? x - y : y - x;
    });
    listCount.textContent = rows.length === 1 ? T("office.one_item", "{n} item", { n: N(1) }) : T("office.items", "{n} items", { n: N(rows.length) });
    apList.innerHTML = "";
    if (!rows.length) { apList.appendChild(apEl("p", "qm-dash-empty", q ? T("office.nothing_matches", "Nothing matches.") : T("office.nothing_open", "Nothing open right now."))); return; }
    rows.forEach(function (it) {
      var key = it.source + ":" + it.id;
      var row = apEl("button", "of-row" + (key === selectedKey ? " is-selected" : ""));
      row.type = "button";
      var top = apEl("div", "of-row-top");
      top.appendChild(apEl("span", "of-row-title", it.title || T("office.row.no_subject", "(no subject)")));
      var age = apEl("span", "of-row-age", apAgo(it.created_at));
      if (Date.now() - apUtcMs(it.created_at) > STALE_MS) age.classList.add("is-old");
      top.appendChild(age);
      row.appendChild(top);
      var meta = [it.ref, current === "all" ? sourceLabel(it.source) : null, it.requester || null, it.location].filter(Boolean).join(" · ");
      row.appendChild(apEl("div", "of-row-meta", meta));
      var foot = apEl("div", "of-row-foot");
      foot.appendChild(apEl("span", "ap-badge ap-badge-" + it.status, statusLabel(it.status)));
      if (it.source === "case") foot.appendChild(apEl("span", "of-row-assignee", it.assignee ? T("office.agent_is", "Agent: {name}", { name: it.assignee }) : T("office.unassigned", "Unassigned")));
      if (it.source === "compass") foot.appendChild(apEl("span", "of-row-assignee", (it.extra && it.extra.due_at) ? T("office.due", "Due {date}", { date: it.extra.due_at }) : T("office.no_due", "No due date")));
      if (it.source === "abuse") foot.appendChild(abuseDueBadge(it.extra || {}));
      if (it.source === "account_recovery") {
        var x = it.extra || {};
        var contact = contactLabel(x.contact_method);
        foot.appendChild(apEl("span", "of-row-assignee", T("office.dob", "DOB {date}", { date: x.date_of_birth || "—" }) + " · " + contact + " · " + statusLabel(x.verification_status || "pending")));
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
    sortBtn.textContent = oldestFirst ? T("office.oldest_first", "Oldest first") : T("office.newest_first", "Newest first");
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
    apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.loading", "Loading…")));
    if (item.source === "report") apOpenReport(item.id);
    else if (item.source === "id_recovery") apOpenIdRecovery(item.id);
    else if (item.source === "query") apOpenQuery(item.id);
    else if (item.source === "council") apOpenCouncil(item.id);
    else if (item.source === "account_recovery") apOpenAccountRecovery(item.id);
    else if (item.source === "profile_change" || item.source === "identity") apOpenProfileChange(item.id);
    else if (item.source === "local_area") apOpenLocalArea(item);
    else if (item.source === "case") apOpenCase(item.id);
    else if (item.source === "compass") apOpenCompass(item);
    else if (item.source === "abuse") apOpenAbuse(item.id);
    else if (item.source === "deletion") apOpenDeletion(item.id);
    else if (item.source === "duplicate") apOpenDuplicate(item.id);
    else if (item.source === "minor_guardian") apOpenMinor("guardian", item.id);
    else if (item.source === "minor_spend") apOpenMinor("spend", item.id);
    else if (item.source === "minor_age_check") apOpenMinor("age_check", item.id);
  }

  // ---- Possible duplicates (2026-12-24, one person = one account): the village council of either
  // person, or a Mentor, decides Different people or Same person. A Mentor then speaks to the member
  // and keeps the account they choose; the other is retired. Nothing happens automatically, and the
  // reviewer sees which signals matched, never the phone number, email or device value. ----
  function dupSignal(s) {
    return T("office.dup.sig." + s, { name: "Name", date_of_birth: "Date of birth", time_of_birth: "Time of birth (within 15 min)",
      village: "Same village", phone_or_email: "Same phone or email", device: "Same device" }[s] || s);
  }
  function apOpenDuplicate(id) {
    apGet("/api/office/duplicate/" + id).then(function (d) {
      var f = d.flag;
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", f.ref + " · " + T("office.source.duplicate", "Possible duplicate")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dup.strength." + f.strength, f.strength === "strong" ? "Strong match" : "Possible match") +
        " · " + T("office.asked", "asked {when}", { when: apAgo(f.created_at) }) + " · " + statusLabel(f.status)));
      apDetail.appendChild(apEl("p", "ap-detail-body", T("office.dup.matched", "What matched: {list}", { list: f.signals.map(dupSignal).join(", ") })));
      if (f.low_priority) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dup.both_stamped", "Both already have an in-person council stamp, so this is probably two different people.")));
      var grid = apEl("div", "");
      grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:10px 0";
      f.people.forEach(function (p) {
        var box = apEl("div", "");
        box.style.cssText = "border:1px solid var(--qm-border, #ccc);border-radius:8px;padding:8px 12px";
        box.appendChild(apEl("p", "ap-detail-body", (p.name || "—") + (p.public_id_12 ? " · Public ID " + apSpacedId(p.public_id_12) : "")));
        box.appendChild(apEl("p", "ap-detail-meta", T("office.dup.person", "Born {year} · {village} · joined {when}", {
          year: p.birth_year || "—", village: p.village_name || p.village_id || "—", when: String(p.joined || "").slice(0, 10) })));
        if (p.stamped) box.appendChild(apEl("p", "ap-detail-meta", T("office.dup.stamped", "Has an in-person council stamp")));
        if (p.retired) box.appendChild(apEl("p", "ap-diff-stale", T("office.dup.retired", "This account is retired")));
        grid.appendChild(box);
      });
      apDetail.appendChild(grid);
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dup.twins", "Twins and people with the same name are not duplicates. If you are not sure, ask an Agent to check in person with a card stamp.")));
      if (f.council_note) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dup.council_said", "Council: {note}", { note: f.council_note })));
      if (f.mentor_note) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dup.mentor_said", "Mentor: {note}", { note: f.mentor_note })));
      if (f.status !== "open" && !f.can_resolve) return;
      var actions = apEl("div", "ap-actions");
      var note = document.createElement("input");
      note.type = "text"; note.className = "ap-reply-input"; note.maxLength = 1000;
      function send(body, btns) {
        btns.forEach(function (b) { b.disabled = true; });
        body.note = note.value.trim();
        apApi("/api/office/duplicate/" + id + "/decide", body)
          .then(function () { apLoadFeed(); apOpenDuplicate(id); })
          .catch(function (e) { btns.forEach(function (b) { b.disabled = false; }); alert(e.message); });
      }
      var btns = [];
      function btn(cls, label, body) {
        var b = apEl("button", cls, label); b.type = "button";
        b.addEventListener("click", function () { send(body, btns); });
        btns.push(b); return b;
      }
      actions.appendChild(note);
      if (f.status === "open") {
        note.placeholder = T("office.dup.note_ph", "Note (needed for Same person)");
        actions.appendChild(btn("qm-btn qm-btn-ghost", T("office.dup.different", "Different people"), { decision: "different" }));
        actions.appendChild(btn("qm-btn qm-btn-primary", T("office.dup.same", "Same person"), { decision: "same" }));
      } else {
        note.placeholder = T("office.dup.member_said_ph", "What the member said (needed)");
        actions.appendChild(btn("qm-btn qm-btn-ghost", T("office.dup.clear", "Two people after all"), { decision: "clear" }));
        f.people.forEach(function (p) {
          actions.appendChild(btn("qm-btn qm-btn-primary", T("office.dup.keep", "Keep {name}'s account {id}", { name: p.name, id: apSpacedId(p.public_id_12) }),
            { decision: "keep", keep_user_id: p.user_id }));
        });
        apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dup.keep_explain", "Speak to the member first. The account they keep stays; the other is retired (it can no longer sign in) and its public records stay. Nothing is merged.")));
      }
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- Under-18 requests (2026-12-24, minor_core): the village council confirms a guardian who
  // is not verified close family, and decides spend requests of a minor with no guardian. Where no
  // council sits, a covering Manager acts for it; the Mentor always can. Every decision is in the
  // audit log. ----
  function apOpenMinor(kind, id) {
    apGet("/api/office/minor/" + kind + "/" + id).then(function (d) {
      apDetail.innerHTML = "";
      if (kind === "age_check") { apAgeCheckBody(d); }
      else {
      var title = kind === "guardian" ? T("office.source.minor_guardian", "Guardian confirmation") : T("office.source.minor_spend", "Spend request");
      apDetail.appendChild(apEl("h3", "ap-detail-title", d.ref + " · " + title));
      var minorLine = (d.minor ? d.minor.name : "—") + (d.minor && d.minor.public_id ? " · Public ID " + apSpacedId(d.minor.public_id) : "")
        + " · " + T("office.minor.age", "age {age}", { age: d.minor_age });
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.minor.member", "Member under 18: {who}", { who: minorLine })
        + " · " + T("office.asked", "asked {when}", { when: apAgo(d.created_at) })));
      if (kind === "guardian") {
        var g = d.guardian || {};
        apDetail.appendChild(apEl("p", "ap-detail-body", T("office.minor.guardian_is", "Asked to be guardian: {name} (age {age})", { name: g.name || "—", age: d.guardian_age })
          + (g.public_id ? " · Public ID " + apSpacedId(g.public_id) : "")));
        apDetail.appendChild(apEl("p", "ap-detail-meta", d.relation
          ? T("office.minor.relation", "In the member's Family Tree as: {relation}", { relation: d.relation })
          : T("office.minor.no_relation", "Not in the member's Family Tree")));
        apDetail.appendChild(apEl("p", "ap-detail-meta", d.basis === "close_family"
          ? T("office.minor.unverified_link", "Close family, but the Family Tree link was not made with both people's agreement, so it needs your confirmation.")
          : T("office.minor.chosen", "Not close family. Please check that this adult is someone the member knows and can trust before confirming.")));
        (d.other_guardians || []).forEach(function (o) {
          apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.minor.other_guardian", "Other guardian: {name} ({status})", { name: o.guardian ? o.guardian.name : "—", status: statusLabel(o.status) })));
        });
        if (d.status !== "awaiting_council") { apDetail.appendChild(apEl("p", "ap-detail-meta", statusLabel(d.status))); return; }
      } else {
        apDetail.appendChild(apEl("p", "ap-detail-body", T("office.minor.spend_line", "{amount} Qoins for {purpose}", { amount: d.amount, purpose: d.purpose })));
        if (d.note) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.note_is", "Note: {note}", { note: d.note })));
        apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.minor.limits", "Council limits: {per} Qoins a request, {month} a month. Approved this month: {used}.",
          { per: d.council_request_limit, month: d.council_month_limit, used: d.council_month_total })));
        if (d.status !== "pending") { apDetail.appendChild(apEl("p", "ap-detail-meta", statusLabel(d.status))); return; }
      }
      }
      if (kind === "age_check" && d.status !== "pending") { apDetail.appendChild(apEl("p", "ap-detail-meta", statusLabel(d.status))); return; }
      var actions = apEl("div", "ap-actions");
      var note = document.createElement("input");
      note.type = "text"; note.className = "ap-reply-input"; note.maxLength = 300;
      note.placeholder = T("office.minor.note_ph", "Note (optional)");
      var declineBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.decline", "Decline"));
      var approveBtn = apEl("button", "qm-btn qm-btn-primary", T("office.btn.approve", "Approve"));
      declineBtn.type = approveBtn.type = "button";
      function decide(action) {
        declineBtn.disabled = approveBtn.disabled = true;
        apApi("/api/office/minor/" + kind + "/" + id + "/decide", { action: action, note: note.value.trim() })
          .then(function () { apLoadFeed(); apOpenMinor(kind, id); })
          .catch(function (e) { declineBtn.disabled = approveBtn.disabled = false; alert(e.message); });
      }
      declineBtn.addEventListener("click", function () { decide("decline"); });
      approveBtn.addEventListener("click", function () { decide("approve"); });
      actions.appendChild(note); actions.appendChild(declineBtn); actions.appendChild(approveBtn);
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // Second approval of a date-of-birth change across age 18 or 25 (M9). The first staff member
  // approved it in Profile changes; approving here lets it be applied there.
  function apAgeLines(lines) { return (lines || []).join(" " + T("office.pc.and", "and") + " "); }
  function apAgeCheckBody(d) {
    apDetail.appendChild(apEl("h3", "ap-detail-title", d.ref + " · " + T("office.source.minor_age_check", "Date of birth: second approval")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.age.member", "Member: {name}", { name: d.member ? d.member.name : "—" })
      + " · " + T("office.asked", "asked {when}", { when: apAgo(d.created_at) })));
    apDetail.appendChild(apEl("p", "ap-detail-body", T("office.age.change", "Date of birth {old} → {new} (age {from} → {to}), across age {lines}.",
      { old: d.old_dob || "—", "new": d.new_dob, from: d.age_now, to: d.age_after, lines: apAgeLines(d.lines) })));
    apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.age.first", "First approval: {name}", { name: d.first_by || "—" })));
    apDetail.appendChild(apEl("p", "ap-diff-stale", T("office.age.check", "Check the proof of the new date of birth. Approving here does not change the profile yet: it is applied when the change is approved again in Profile changes.")));
  }

  // ---- Account deletion (P0-3, 2026-12-24): Mentors only. Erasing anonymises the account
  // ("Former member"), keeps public records, de-identifies the Family Tree node and purges the
  // person's Q-Mail after 90 days. It cannot be undone, so the reference must be typed. ----
  function apOpenDeletion(id) {
    apGet("/api/office/deletion/" + id).then(function (d) {
      var r = d.request;
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", r.ref + " · " + T("office.source.deletion", "Account deletion")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", (r.name || "—") + (r.public_id_12 ? " · Public ID " + apSpacedId(r.public_id_12) : "") + " · " + T("office.asked", "asked {when}", { when: apAgo(r.created_at) }) + " · " + statusLabel(r.status)));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.del.due", "Must be done by {date} (90 days, DPDP Rules 2025)", { date: String(r.due_at || "").slice(0, 10) })));
      apDetail.appendChild(apEl("p", "ap-detail-body", T("office.del.reason", "Reason: {reason}", { reason: r.reason || T("office.pc.no_reason", "(none given)") })));
      if (r.status !== "pending") {
        if (r.decision_note) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.note_is", "Note: {note}", { note: r.decision_note })));
        return;
      }
      (d.warnings || []).forEach(function (w) { apDetail.appendChild(apEl("p", "ap-diff-stale", w)); });
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.del.what", "Erasing removes their name, contact details, PIN, Private ID, picture, birth details (the year is kept) and village (the State is kept); ends their roles; turns their Family Tree place into an empty \"Former member\"; and purges their Q-Mail after 90 days. Posts, votes, election records, Karma and the Qoin ledger stay as \"Former member\". This cannot be undone.")));
      var actions = apEl("div", "ap-actions");
      var note = document.createElement("input");
      note.type = "text"; note.className = "ap-reply-input"; note.maxLength = 1000;
      note.placeholder = T("office.del.note_ph", "Note (needed to reject)");
      var confirmIn = document.createElement("input");
      confirmIn.type = "text"; confirmIn.className = "ap-reply-input"; confirmIn.maxLength = 20;
      confirmIn.placeholder = T("office.del.confirm_ph", "Type {ref} to erase", { ref: r.ref });
      var rejectBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.reject", "Reject"));
      var eraseBtn = apEl("button", "qm-btn qm-btn-primary", T("office.del.erase", "Erase account"));
      rejectBtn.type = eraseBtn.type = "button";
      function decide(action) {
        rejectBtn.disabled = eraseBtn.disabled = true;
        apApi("/api/office/deletion/" + id + "/decide", { action: action, note: note.value.trim(), confirm: confirmIn.value.trim() })
          .then(function () { apLoadFeed(); apOpenDeletion(id); })
          .catch(function (e) { rejectBtn.disabled = eraseBtn.disabled = false; alert(e.message); });
      }
      rejectBtn.addEventListener("click", function () { decide("reject"); });
      eraseBtn.addEventListener("click", function () { decide("erase"); });
      actions.appendChild(note); actions.appendChild(confirmIn); actions.appendChild(rejectBtn); actions.appendChild(eraseBtn);
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- Abuse reports (P0-2, 2026-12-24): Mentors only. Due times follow the IT Rules 2021 as
  // amended from 20 Feb 2026: 2 hours (intimate images, impersonation), 36 hours (other unlawful
  // content), 7 days (everything else). The reporter is shown here because this is staff-only. ----
  var ABUSE_RANK = { urgent_2h: 0, urgent_36h: 1, normal: 2 };
  function abuseCategory(c) {
    return T("office.abuse.cat." + c, { harassment: "Harassment or bullying", spam: "Spam", fake_account: "Fake account",
      disrespect: "Disrespecting a tradition or community", political: "Political campaigning", other: "Something else",
      hate: "Hate or threats against a group", child_safety: "Puts a child at risk", violence: "Violence or threats",
      intimate: "Intimate or sexual images", impersonation: "Pretending to be someone" }[c] || c);
  }
  function abuseKind(k) {
    return T("office.abuse.kind." + k, { member: "Member profile", qmail: "Q-Mail message", board_post: "Board post",
      board_comment: "Board comment", chat: "Private chat" }[k] || k);
  }
  function abuseDueBadge(x) {
    var ms = apUtcMs(x.due_at) - Date.now();
    var label;
    if (isNaN(ms)) label = "";
    else if (ms <= 0) label = T("office.abuse.overdue", "Overdue");
    else if (ms < 3600 * 1000) label = T("office.abuse.due_min", "Due in {n} min", { n: N(Math.ceil(ms / 60000)) });
    else if (ms < 48 * 3600 * 1000) label = T("office.abuse.due_h", "Due in {n} h", { n: N(Math.floor(ms / 3600000)) });
    else label = T("office.abuse.due_d", "Due in {n} d", { n: N(Math.floor(ms / 86400000)) });
    var b = apEl("span", "of-row-assignee" + (x.priority !== "normal" || ms <= 0 ? " is-urgent" : ""), label);
    if (x.priority !== "normal" || ms <= 0) b.style.fontWeight = "700";
    return b;
  }
  function apOpenAbuse(id) {
    apGet("/api/office/abuse/" + id).then(function (d) {
      var r = d.report;
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", r.ref + " · " + abuseCategory(r.category)));
      apDetail.appendChild(apEl("p", "ap-detail-meta", abuseKind(r.target_kind) + " · " + T("office.asked", "asked {when}", { when: apAgo(r.created_at) }) + " · " + statusLabel(r.status)));
      var due = abuseDueBadge({ due_at: r.due_at, priority: r.priority });
      if (r.status === "open") apDetail.appendChild(due);
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.abuse.reported", "Reported member: {name}", { name: (r.reported_name || T("office.unknown", "Unknown")) + (r.reported_public_id ? " · Public ID " + apSpacedId(r.reported_public_id) : "") })));
      var hist = r.reported_history || {};
      var past = (hist.actioned || 0) + (hist.dismissed || 0) + (hist.open || 0);
      if (past) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.abuse.history", "Other reports about this member: {open} open, {actioned} actioned, {dismissed} dismissed", { open: N(hist.open || 0), actioned: N(hist.actioned || 0), dismissed: N(hist.dismissed || 0) })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.abuse.reporter", "Reported by (staff only): {name}", { name: (r.reporter_name || "—") + (r.reporter_public_id ? " · Public ID " + apSpacedId(r.reporter_public_id) : "") })));
      if (r.details) apDetail.appendChild(apEl("p", "ap-detail-body", T("office.abuse.details", "What the reporter said: {text}", { text: r.details })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.abuse.snapshot", "Copy of what was reported, taken when the report was made:")));
      apDetail.appendChild(apEl("pre", "ap-detail-body", r.snapshot || "—"));
      if (r.target_kind === "status") apDetail.appendChild(statusReportBox(r, id));
      if (r.status !== "open") {
        if (r.resolution_note) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.note_is", "Note: {note}", { note: r.resolution_note })));
        return;
      }
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.abuse.howto", "To take a board post or comment down, use Return or Hide on the board itself (Location Explorer). Then record what you did here.")));
      var actions = apEl("div", "ap-actions");
      var note = document.createElement("input");
      note.type = "text"; note.className = "ap-reply-input"; note.maxLength = 1000;
      note.placeholder = T("office.abuse.note_ph", "What was done (needed for Action taken)");
      var dismiss = apEl("button", "qm-btn qm-btn-ghost", T("office.abuse.dismiss", "Dismiss"));
      var act = apEl("button", "qm-btn qm-btn-primary", T("office.abuse.actioned", "Action taken"));
      dismiss.type = act.type = "button";
      function decide(resolution) {
        dismiss.disabled = act.disabled = true;
        apApi("/api/office/abuse/" + id + "/resolve", { resolution: resolution, note: note.value.trim() })
          .then(function () { apLoadFeed(); apOpenAbuse(id); })
          .catch(function (e) { dismiss.disabled = act.disabled = false; alert(e.message); });
      }
      dismiss.addEventListener("click", function () { decide("dismissed"); });
      act.addEventListener("click", function () { decide("actioned"); });
      actions.appendChild(note); actions.appendChild(dismiss); actions.appendChild(act);
      apDetail.appendChild(actions);
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- Status (29 Dec 2026): a reported status can be removed or, if reports hid it, restored ----
  function statusReportBox(r, reportId) {
    var box = apEl("div", "ap-status-box");
    var st = r.status_post;
    if (!st) { box.appendChild(apEl("p", "ap-detail-meta", T("office.status.gone", "This status is no longer there (deleted, removed or expired)."))); return box; }
    box.appendChild(apEl("p", "ap-detail-meta", st.state === "hidden"
      ? T("office.status.hidden", "Hidden from members after reports, until you decide. Level: {level}.", { level: T("office.level." + st.current_level, st.current_level) })
      : T("office.status.live", "Live now at {level} level.", { level: T("office.level." + st.current_level, st.current_level) })));
    var reason = document.createElement("input");
    reason.type = "text"; reason.className = "ap-reply-input"; reason.maxLength = 300;
    reason.placeholder = T("office.status.reason_ph", "Reason (shown in the audit log)");
    var row = apEl("div", "ap-actions");
    var remove = apEl("button", "qm-btn qm-btn-primary", T("office.status.remove", "Remove status"));
    remove.type = "button";
    remove.addEventListener("click", function () {
      if (!reason.value.trim()) { reason.focus(); return; }
      remove.disabled = true;
      apApi("/api/office/status/" + st.id + "/remove", { reason: reason.value.trim() })
        .then(function () { return r.status === "open" ? apApi("/api/office/abuse/" + reportId + "/resolve", { resolution: "actioned", note: T("office.status.removed_note", "Status removed: {reason}", { reason: reason.value.trim() }) }) : null; })
        .then(function () { apLoadFeed(); apOpenAbuse(reportId); })
        .catch(function (e) { remove.disabled = false; alert(e.message); });
    });
    row.appendChild(reason);
    row.appendChild(remove);
    if (st.state === "hidden") {
      var restore = apEl("button", "qm-btn qm-btn-ghost", T("office.status.restore", "Restore status"));
      restore.type = "button";
      restore.addEventListener("click", function () {
        restore.disabled = true;
        apApi("/api/office/status/" + st.id + "/restore", { note: reason.value.trim() })
          .then(function () { apLoadFeed(); apOpenAbuse(reportId); })
          .catch(function (e) { restore.disabled = false; alert(e.message); });
      });
      row.appendChild(restore);
    }
    box.appendChild(row);
    return box;
  }

  // Founder-only Status settings (owner decision 15). Every change is logged; "Back to default" too.
  function openStatusSettings() {
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.loading", "Loading…")));
    function render(d) {
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.tool.status_settings", "Status settings")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.status.settings_intro", "Founder only. Numbers take effect at once; the daily round uses them from its next run. Lists keep their length.")));
      var tbl = apEl("table", "of-table of-status-settings");
      var head = apEl("tr");
      [T("office.status.col_setting", "Setting"), T("office.status.col_value", "Value"), T("office.status.col_default", "Default"), ""].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
      tbl.appendChild(head);
      d.items.forEach(function (it) {
        var tr = apEl("tr", it.changed ? "is-changed" : "");
        var name = apEl("td", null, T("office.status.key." + it.key.replace(/\./g, "_"), it.key));
        name.style.minWidth = "14em"; name.title = it.key;
        tr.appendChild(name);
        var td = apEl("td");
        var input = document.createElement("input");
        input.className = "ap-reply-input"; input.value = JSON.stringify(it.value);
        input.size = Math.max(4, Math.min(48, input.value.length + 2));
        input.style.width = "auto";
        input.setAttribute("aria-label", it.key);
        td.appendChild(input);
        tr.appendChild(td);
        tr.appendChild(apEl("td", null, JSON.stringify(it.default)));
        var act = apEl("td");
        var save = apEl("button", "qm-btn qm-btn-primary of-small-btn", T("office.status.save", "Save"));
        save.type = "button";
        save.addEventListener("click", function () {
          var v;
          try { v = JSON.parse(input.value); } catch (e) { alert(T("office.status.bad_value", "Write a number, or a list like [100, 80, 60, 45, 30].")); return; }
          save.disabled = true;
          apApi("/api/office/status/settings", { key: it.key, value: v }).then(render).catch(function (e) { save.disabled = false; alert(e.message); });
        });
        act.appendChild(save);
        if (it.changed) {
          var back = apEl("button", "qm-btn qm-btn-ghost of-small-btn", T("office.status.reset", "Back to default"));
          back.type = "button";
          back.addEventListener("click", function () { apApi("/api/office/status/settings", { key: it.key, reset: true }).then(render).catch(function (e) { alert(e.message); }); });
          act.appendChild(back);
        }
        tr.appendChild(act);
        tbl.appendChild(tr);
      });
      var wrap = apEl("div", "of-table-wrap");
      wrap.style.overflowX = "auto";
      wrap.appendChild(tbl);
      apDetail.appendChild(wrap);
      apDetail.appendChild(apEl("h4", null, T("office.status.log", "Changes")));
      if (!d.log.length) apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.status.no_changes", "No changes yet.")));
      d.log.forEach(function (l) {
        apDetail.appendChild(apEl("p", "ap-detail-meta", l.changed_at.slice(0, 16).replace("T", " ") + " · " + T("office.status.key." + l.key.replace(/\./g, "_"), l.key) + ": " + (l.old_json || "—") + " → " + (l.new_json || T("office.status.default_word", "default"))));
      });
    }
    apGet("/api/office/status/settings").then(render).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- new in the Back Office: Local Area moves, Cases (read-only), Agents roster ----
  function apOpenLocalArea(item) {
    var x = item.extra || {};
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", item.ref + " · " + T("office.source.local_area", "Local Area move")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", (item.requester || T("office.role.member", "Member")) + " · " + (item.location || "") + " · " + T("office.asked", "asked {when}", { when: apAgo(item.created_at) })));
    apDetail.appendChild(apEl("p", "ap-detail-body", T("office.la.from", "From: {place}", { place: x.from_name || T("office.la.none", "(no Local Area yet)") }) + "\n" + T("office.la.to", "To: {place}", { place: x.to_name })));
    var actions = apEl("div", "ap-actions");
    var deny = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.deny", "Deny"));
    var approve = apEl("button", "qm-btn qm-btn-primary", T("office.btn.approve", "Approve"));
    deny.type = approve.type = "button";
    function decide(decision) {
      deny.disabled = approve.disabled = true;
      apApi("/api/local-areas/requests/" + item.id + "/decide", { decision: decision })
        .then(function () { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", decision === "approve" ? T("office.approved", "Approved.") : T("office.denied", "Denied."))); apLoadFeed(); })
        .catch(function (e) { deny.disabled = approve.disabled = false; actions.appendChild(apEl("p", "ap-diff-stale", e.message)); });
    }
    deny.addEventListener("click", function () { decide("deny"); });
    approve.addEventListener("click", function () { decide("approve"); });
    actions.appendChild(deny); actions.appendChild(approve);
    apDetail.appendChild(actions);
  }

  function caseRole(r) {
    var en = { member: "Member", agent: "Agent", supplier: "Supplier", system: "System", council: "Council", manager: "Manager", mentor: "Mentor" }[r];
    return en ? T("office.role." + r, en) : null;
  }

  function apOpenCase(id) {
    fetch("/api/office/cases/" + id)
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || couldNotLoad()); return j; }); })
      .then(function (d) {
        var c = d.case;
        apDetail.innerHTML = "";
        apDetail.appendChild(apEl("h3", "ap-detail-title", c.ref + " · " + c.subject));
        apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.case.opened_by", "Opened by {name} in {place}", {
          name: c.member_name || T("office.case.a_member", "a member"), place: levelLabel(c.location_level) + " " + c.location_id }) + " · " + apAgo(c.created_at)));
        apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.status_is", "Status: {status}", { status: caseStatus(c.status) }) + " · " +
          (c.agent_name ? T("office.agent_is", "Agent: {name}", { name: c.agent_name }) : T("office.case.no_agent", "No Agent yet")) + " · " +
          (c.case_type === "commerce" ? T("office.case.commerce", "Commerce") : T("office.source.case", "Service request"))));

        if (c.supplier_name) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.case.supplier_is", "Supplier: {name}", { name: c.supplier_name })));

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
          row.appendChild(apEl("b", "", (caseRole(l.author_role) || l.author_role || T("office.role.system", "System")) + " "));
          row.appendChild(apEl("span", "", (l.message || l.log_type || "") + " · " + apAgo(l.created_at)));
          if (l.visibility === "internal") row.appendChild(apEl("small", "of-internal-tag", T("office.staff_only", "staff only")));
          box.appendChild(row);
        });
        if (!(d.logs || []).length) box.appendChild(apEl("span", "ap-detail-meta", T("office.case.no_activity", "No activity yet.")));
        apDetail.appendChild(apEl("h4", "of-section-title", T("office.case.history", "Case history")));
        apDetail.appendChild(box);
        if (aa && aa.mine && aa.can_reply) apDetail.appendChild(caseReplyBox(c));
        if ((d.member_history || []).length) apDetail.appendChild(memberHistoryBox(d.member_history));
        if (!(aa && (aa.mine || aa.can_claim)) && !d.can_assign && !d.can_escalate) {
          apDetail.appendChild(apEl("p", "ap-detail-meta of-note", T("office.case.view_only", "View only. The Agent on this case replies and resolves it.")));
        }
      })
      .catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function caseStatus(st) {
    var en = { created: "New", agent_assigned: "Agent assigned", supplier_contacted: "Supplier contacted",
      pending_supplier: "Waiting on supplier", pending_payment: "Waiting for payment", in_progress: "In progress",
      resolved: "Resolved", disputed: "Disputed", escalated: "Escalated", cancelled: "Cancelled" }[st];
    return en ? T("office.case_status." + st, en) : statusLabel(st);
  }

  function afterCaseAction(id) { apLoadFeed(); apOpenCase(id); }
  function errorLine(msg, e) { msg.textContent = e.message; msg.className = "qm-summary-error"; }

  function caseClaimBox(c) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", T("office.case.unclaimed_area", "Unclaimed in your area")));
    var btn = apEl("button", "qm-btn qm-btn-primary", T("office.case.claim", "Claim this case"));
    btn.type = "button";
    var msg = apEl("p", "ap-detail-meta");
    btn.addEventListener("click", function () {
      btn.disabled = true;
      apApi("/api/office/cases/" + c.id + "/claim", {}).then(function () { afterCaseAction(c.id); })
        .catch(function (e) { btn.disabled = false; errorLine(msg, e); });
    });
    var row = apEl("div", "of-action-row"); row.appendChild(btn); box.appendChild(row);
    box.appendChild(apEl("p", "ap-detail-meta", T("office.case.claim_note", "It moves to My cases and the member sees that an Agent picked it up.")));
    box.appendChild(msg);
    return box;
  }

  function caseAgentBox(c, aa) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", T("office.case.yours", "Your case")));
    var msg = apEl("p", "ap-detail-meta");
    var row = apEl("div", "of-action-row of-wrap");
    (aa.next_statuses || []).forEach(function (st, i) {
      var b = apEl("button", "qm-btn " + (i === 0 ? "qm-btn-primary" : "qm-btn-ghost"), T("office.case.mark", "Mark: {status}", { status: caseStatus(st) }));
      b.type = "button";
      b.addEventListener("click", function () {
        b.disabled = true;
        apApi("/api/agent/cases/" + c.id + "/status", { status: st, message: "Marked " + ({ created: "New", agent_assigned: "Agent assigned", supplier_contacted: "Supplier contacted",
          pending_supplier: "Waiting on supplier", pending_payment: "Waiting for payment", in_progress: "In progress",
          resolved: "Resolved", disputed: "Disputed", escalated: "Escalated", cancelled: "Cancelled" }[st] || st).toLowerCase() })
          .then(function () { afterCaseAction(c.id); })
          .catch(function (e) { b.disabled = false; errorLine(msg, e); });
      });
      row.appendChild(b);
    });
    if (row.children.length) box.appendChild(row);

    if (aa.can_resolve) {
      var outcome = apEl("input", "ap-reply-input");
      outcome.type = "text"; outcome.maxLength = 1000; outcome.placeholder = T("office.case.outcome_ph", "What was done (the member sees this)");
      var rb = apEl("button", "qm-btn qm-btn-primary", T("office.case.mark_resolved", "Mark resolved"));
      rb.type = "button";
      rb.addEventListener("click", function () {
        if (!outcome.value.trim()) { msg.textContent = T("office.case.say_done", "Say what was done before resolving."); msg.className = "qm-summary-error"; return; }
        if (!window.confirm(c.case_type === "commerce"
          ? T("office.case.confirm_commerce", "Resolve {ref}? This releases the escrow to the Supplier. It can't be undone.", { ref: c.ref })
          : T("office.case.confirm_service", "Resolve {ref}? This awards Karma. It can't be undone.", { ref: c.ref }))) return;
        rb.disabled = true;
        apApi("/api/agent/cases/" + c.id + "/resolve", { outcome_note: outcome.value.trim() }).then(function () { afterCaseAction(c.id); })
          .catch(function (e) { rb.disabled = false; errorLine(msg, e); });
      });
      box.appendChild(outcome);
      var rr = apEl("div", "of-action-row"); rr.appendChild(rb); box.appendChild(rr);
    } else if (c.status === "agent_assigned") {
      box.appendChild(apEl("p", "ap-detail-meta", T("office.case.in_progress_hint", "Mark it in progress once you've started; it can be resolved from there.")));
    }

    if (aa.can_compass) {
      var cf = apEl("div", "of-inline-form");
      var note = apEl("input", "ap-reply-input");
      note.type = "text"; note.maxLength = 500; note.placeholder = T("office.case.compass_ph", "Compass reminder for yourself (staff only)");
      var due = apEl("input", "ap-reply-input of-date");
      due.type = "date"; due.setAttribute("aria-label", T("office.case.due_date", "Due date"));
      var cb = apEl("button", "qm-btn qm-btn-ghost", T("office.case.add_compass", "Add to Compass"));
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
      var sb = apEl("button", "qm-btn qm-btn-ghost", c.supplier_user_id ? T("office.case.change_supplier", "Change Supplier") : T("office.case.add_supplier", "Add a Supplier"));
      sb.type = "button";
      var slot = apEl("div", "of-supplier-pick");
      sb.addEventListener("click", function () {
        slot.innerHTML = "";
        slot.appendChild(apEl("p", "ap-detail-meta", "Loading…"));
        apGet("/api/office/suppliers").then(function (r) {
          slot.innerHTML = "";
          if (!r.suppliers.length) { slot.appendChild(apEl("p", "ap-detail-meta", T("office.no_suppliers", "No Suppliers registered in your area yet."))); return; }
          r.suppliers.forEach(function (s) {
            var line = apEl("div", "of-supplier-line");
            line.appendChild(apEl("span", null, (s.name || T("office.role.supplier", "Supplier")) + " · " + s.service_category + " · ★ " + N(s.karma.total)));
            var pick = apEl("button", "qm-btn qm-btn-ghost of-small-btn", T("office.btn.add", "Add"));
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
    box.appendChild(apEl("h4", "of-section-title", T("office.case.reply_chat", "Reply in Case Chat")));
    var input = apEl("textarea", "ap-reply-input of-reply");
    input.rows = 3; input.maxLength = 2000; input.placeholder = c.supplier_name
      ? T("office.case.msg_to_both", "Message to {member} and {supplier}", { member: c.member_name || T("office.case.the_member", "the member"), supplier: c.supplier_name })
      : T("office.case.msg_to", "Message to {member}", { member: c.member_name || T("office.case.the_member", "the member") });
    var btn = apEl("button", "qm-btn qm-btn-primary", T("office.btn.send", "Send"));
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
    box.appendChild(apEl("h4", "of-section-title", T("office.case.member_history", "This member's other cases here")));
    list.forEach(function (h) {
      var b = apEl("button", "of-history-line");
      b.type = "button";
      b.appendChild(apEl("span", null, h.ref + " · " + h.subject));
      b.appendChild(apEl("span", "of-row-assignee", caseStatus(h.status) + " · " + apAgo(h.created_at)));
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
    apDetail.appendChild(apEl("p", "ap-detail-meta", x.due_at ? T("office.due", "Due {date}", { date: x.due_at }) : T("office.no_due", "No due date")));
    var msg = apEl("p", "ap-detail-meta");
    var row = apEl("div", "of-action-row");
    var done = apEl("button", "qm-btn qm-btn-primary", T("office.case.mark_done", "Mark done"));
    done.type = "button";
    done.addEventListener("click", function () {
      done.disabled = true;
      apApi("/api/agent/compass/" + item.id + "/done", {}).then(function () {
        apLoadFeed();
        apDetail.innerHTML = "";
        apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.case.done_next", "Done. Pick the next task from the list.")));
      }).catch(function (e) { done.disabled = false; errorLine(msg, e); });
    });
    var go = apEl("button", "qm-btn qm-btn-ghost", T("office.case.open", "Open the case"));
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
  function exLevel(l) { return l === "earth" ? T("office.level_plural.earth", "Earth") : levelLabel(l); }
  function exPlural(l) {
    var en = { earth: "Earth", continent: "Continents", country: "Countries", zone: "Zones", state: "States",
               district: "Districts", tehsil: "Tehsils", village: "Villages" }[l];
    return en ? T("office.level_plural." + l, en) : l;
  }
  var ex = { query: "", frame: null, results: null, boardBox: null, status: null };

  function openExplorer() {
    apDetail.innerHTML = "";
    var wrap = apEl("div", "of-ex");
    var head = apEl("div", "of-ex-head");
    head.appendChild(apEl("h3", "ap-detail-title", T("office.tool.explorer", "Location Explorer")));
    head.appendChild(apEl("p", "ap-detail-meta", T("office.ex.intro", "Search a place by name or Location ID, or a member by Account ID. Boards open read-only, and every board you open here is recorded in the Audit log.")));
    var form = apEl("form", "of-inline-form of-ex-form");
    var input = apEl("input", "ap-reply-input of-ex-input");
    input.type = "search";
    input.placeholder = T("office.ex.placeholder", "Search a place name, a Location ID, or an Account ID");
    input.setAttribute("aria-label", T("office.ex.aria", "Search places or an Account ID"));
    input.value = ex.query;
    var go = apEl("button", "qm-btn qm-btn-primary", T("office.ex.search", "Search"));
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
    ex.results.appendChild(apEl("p", "qm-dash-empty", T("office.ex.searching", "Searching…")));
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
    b.appendChild(apEl("span", "of-ex-place-meta", [exLevel(p.level) || p.level, p.context, p.id].filter(Boolean).join(" · ")));
    b.addEventListener("click", function () { exOpen(p.id, source, via); });
    return b;
  }

  function exGroupButton(g) {
    var b = apEl("button", "of-ex-place is-group");
    b.type = "button";
    b.appendChild(apEl("span", "of-ex-place-name", g.name));
    b.appendChild(apEl("span", "of-ex-place-meta", T("office.ex.group", "{n} {places} with this name · show all", { n: N(g.count), places: exPlural(g.level) })));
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
      ex.results.appendChild(apEl("p", "of-section-title", exPlural(g.level)));
      var list = apEl("div", "of-ex-list");
      g.items.forEach(function (p) {
        list.appendChild(p.type === "group" ? exGroupButton(p) : exPlaceButton(p, d.detected === "location_id" ? "location_id" : "search"));
      });
      ex.results.appendChild(list);
    });
    (d.people || []).forEach(function (p) {
      any = true;
      ex.results.appendChild(apEl("p", "of-section-title", d.detected === "account_id" ? "Account ID" : T("office.role.member", "Member")));
      var card = apEl("div", "of-action-box of-ex-person");
      card.appendChild(apEl("b", null, p.hidden ? T("office.ex.private_member", "Private member") : p.name));
      card.appendChild(apEl("p", "ap-detail-meta", [p.public_id ? "Public ID " + String(p.public_id).replace(/(\d{4})(?=\d)/g, "$1 ") : null, p.age_group, p.location].filter(Boolean).join(" · ")));
      if (p.chain) {
        card.appendChild(apEl("p", "of-section-title", T("office.ex.where_live", "Where they live")));
        ["zone", "state", "district", "tehsil", "village"].forEach(function (lvl) {
          var node = p.chain[lvl];
          if (!node || !node.id) return;
          var row = apEl("div", "of-ex-chain-row");
          row.appendChild(apEl("span", "of-ex-chain-level", exLevel(lvl)));
          row.appendChild(apEl("span", "of-ex-chain-name", node.name + " · " + node.id));
          var open = apEl("button", "qm-btn qm-btn-ghost of-small-btn", T("office.btn.open", "Open"));
          open.type = "button";
          open.addEventListener("click", function () { exOpen(node.id, "chain", d.detected === "account_id" ? q : null); });
          row.appendChild(open);
          card.appendChild(row);
        });
      } else if (d.detected === "account_id") {
        card.appendChild(apEl("p", "qm-dash-empty", T("office.ex.where_hidden", "Where they live is shown only to staff whose area covers it.")));
      }
      ex.results.appendChild(card);
    });
    if (!any) ex.results.appendChild(apEl("p", "qm-dash-empty", d.detected === "private_id" ? T("office.ex.no_private", "Private IDs are never looked up. Use the member's Account ID or Public ID.") : T("office.ex.nothing", "Nothing matches “{q}”.", { q: q })));
  }

  function exShowResults() {
    if (ex.results) ex.results.hidden = false;
    if (ex.boardBox) { ex.boardBox.hidden = true; ex.boardBox.innerHTML = ""; ex.frame = null; }
  }

  function exOpen(locationId, source, via) {
    exSetStatus(T("office.ex.opening", "Opening…"));
    apApi("/api/office/explorer/open", { location_id: locationId, source: source, via: via || null }).then(function (d) {
      exSetStatus("");
      ex.results.hidden = true;
      ex.boardBox.hidden = false;
      ex.boardBox.innerHTML = "";
      var bar = apEl("div", "of-ex-board-bar");
      var back = apEl("button", "qm-btn qm-btn-ghost of-small-btn", T("office.ex.results", "← Results"));
      back.type = "button";
      back.addEventListener("click", exShowResults);
      bar.appendChild(back);
      bar.appendChild(apEl("b", "of-ex-board-title", d.place.label + " · " + d.place.name));
      var tab = apEl("a", "qm-btn qm-btn-ghost of-small-btn", T("office.ex.new_tab", "Open in new tab"));
      tab.href = d.url.replace(/[?&]embed=1/, "");
      tab.target = "_blank"; tab.rel = "noopener";
      bar.appendChild(tab);
      ex.boardBox.appendChild(bar);
      var frame = apEl("iframe", "of-ex-frame");
      frame.title = T("office.ex.frame_title", "{place} board (read only)", { place: d.place.name });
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
    apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.tool.suppliers", "Supplier directory")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.sup.intro", "Members registered as Suppliers where you work. To bring one into a case, open the case and use Add a Supplier.")));
    apGet("/api/office/suppliers").then(function (d) {
      if (!d.suppliers.length) { apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.no_suppliers", "No Suppliers registered in your area yet."))); return; }
      var table = apEl("table", "ap-diff ap-staff-table");
      var head = apEl("tr");
      [T("office.role.supplier", "Supplier"), T("office.sup.service", "Service"), T("office.sup.where", "Where"), "Karma", T("office.sup.price_list", "Price list")].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
      table.appendChild(head);
      d.suppliers.forEach(function (s) {
        var tr = apEl("tr");
        var who = apEl("td");
        who.appendChild(apEl("div", null, s.name || T("office.role.supplier", "Supplier")));
        if (s.description) who.appendChild(apEl("small", "ap-staff-id", s.description));
        tr.appendChild(who);
        tr.appendChild(apEl("td", null, s.service_category));
        tr.appendChild(apEl("td", null, s.location));
        tr.appendChild(apEl("td", null, "★ " + N(s.karma.total)));
        tr.appendChild(apEl("td", null, s.price_list || "—"));
        table.appendChild(tr);
      });
      var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table); apDetail.appendChild(wrap);
    }).catch(function (e) { apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function caseAssignBox(c, agents) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", c.agent_user_id ? T("office.assign.move_title", "Move to another Agent") : T("office.assign.title", "Assign an Agent")));
    if (!agents.length) {
      box.appendChild(apEl("p", "ap-detail-meta", T("office.assign.none", "No active Agent works in this area yet.")));
      return box;
    }
    var select = apEl("select", "ap-reply-input of-select");
    select.setAttribute("aria-label", T("office.role.agent", "Agent"));
    agents.forEach(function (a) {
      if (a.user_id === c.agent_user_id) return;
      var o = apEl("option", null, a.name + " · " + a.location + " · " + T("office.assign.open_n", "{n} open", { n: N(a.open_cases) }));
      o.value = a.user_id;
      select.appendChild(o);
    });
    if (!select.options.length) {
      box.appendChild(apEl("p", "ap-detail-meta", T("office.assign.no_other", "No other Agent works in this area.")));
      return box;
    }
    var note = apEl("input", "ap-reply-input");
    note.type = "text"; note.maxLength = 1000; note.placeholder = T("office.assign.note_ph", "Note for the Agent (optional, staff only)");
    var btn = apEl("button", "qm-btn qm-btn-primary", c.agent_user_id ? T("office.assign.move", "Move case") : T("office.assign.assign", "Assign"));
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
    box.appendChild(apEl("p", "ap-detail-meta", T("office.assign.hint", "Fewest open cases first. Only Agents working in this case's area are listed.")));
    box.appendChild(msg);
    return box;
  }

  function caseEscalateBox(c) {
    var box = apEl("div", "of-action-box");
    box.appendChild(apEl("h4", "of-section-title", T("office.btn.escalate", "Escalate")));
    var reason = apEl("input", "ap-reply-input");
    reason.type = "text"; reason.maxLength = 1000; reason.placeholder = T("office.esc.ph", "Why does this need a senior look? (staff only)");
    var btn = apEl("button", "qm-btn qm-btn-ghost", T("office.esc.btn", "Escalate case"));
    btn.type = "button";
    var msg = apEl("p", "ap-detail-meta");
    btn.addEventListener("click", function () {
      if (!reason.value.trim()) { msg.textContent = T("office.esc.say_why", "Say why you're escalating it."); msg.className = "qm-summary-error"; return; }
      btn.disabled = true;
      apApi("/api/office/cases/" + c.id + "/escalate", { reason: reason.value })
        .then(function () { apLoadFeed(); apOpenCase(c.id); })
        .catch(function (e) { btn.disabled = false; msg.textContent = e.message; msg.className = "qm-summary-error"; });
    });
    box.appendChild(reason);
    var row = apEl("div", "of-action-row"); row.appendChild(btn); box.appendChild(row);
    box.appendChild(apEl("p", "ap-detail-meta", T("office.esc.hint", "The member sees “passed up for senior review”. Your reason stays with staff.")));
    box.appendChild(msg);
    return box;
  }

  function openAgents() {
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.tool.agents", "Agents")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.agents.intro", "Active Agents in your area. To give one a case, open the case.")));
    fetch("/api/office/agents")
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || couldNotLoad()); return j; }); })
      .then(function (d) {
        if (!d.agents.length) { apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.agents.none", "No Agents yet."))); return; }
        var table = apEl("table", "ap-diff ap-staff-table");
        var head = apEl("tr");
        [T("office.role.agent", "Agent"), T("office.agents.works_in", "Works in"), T("office.agents.open", "Open"),
         T("office.agents.oldest", "Oldest open"), T("office.case_status.resolved", "Resolved"), T("office.agents.since", "Agent since")].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
        table.appendChild(head);
        d.agents.forEach(function (a) {
          var tr = apEl("tr");
          var who = apEl("td");
          who.appendChild(apEl("div", null, a.name));
          if (a.public_id) who.appendChild(apEl("small", "ap-staff-id", "ID " + apSpacedId(a.public_id)));
          tr.appendChild(who);
          tr.appendChild(apEl("td", null, a.location));
          tr.appendChild(apEl("td", null, N(a.open_cases)));
          tr.appendChild(apEl("td", null, a.oldest_open ? apAgo(a.oldest_open) : "—"));
          tr.appendChild(apEl("td", null, N(a.resolved_cases)));
          tr.appendChild(apEl("td", null, a.since ? String(a.since).slice(0, 10) : "—"));
          table.appendChild(tr);
        });
        var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table); apDetail.appendChild(wrap);
      })
      .catch(function (e) { apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // ---- Stamps (council stamp system, 2026-12-24) ----
  // Every staff role sees its own stamps and records the cards it stamps. The Founder, Mentors
  // and Managers also issue, revoke and replace stamps in their area. A card only counts once
  // its approval is recorded here: ink alone proves nothing.
  var STAMP_ROLES = { agent: "Agent", manager: "Manager", nayak: "Nayak", nayika: "Nayika", mentor: "Mentor", founder: "Founder" };
  var STAMP_INKS = { agent: "blue ink", manager: "violet ink", nayak: "green ink", nayika: "green ink", mentor: "saffron ink", founder: "kumkum red ink" };
  var STAMP_STATUS = { active: "Approves cards", revoked: "Revoked", expired: "Term ended", role_ended: "Role ended" };
  var STAMP_REASONS = { lost: "Lost", stolen: "Stolen", misuse: "Misuse", role_ended: "Role ended" };
  var STAMP_VSTATUS = { active: "Current", superseded: "Replaced by a later check", flagged: "Flagged: stamp misused" };
  function stampRole(r) { return T("office.stamps.role." + r, STAMP_ROLES[r] || r); }
  function stampInk(r) { return T("office.stamps.ink." + r, STAMP_INKS[r] || ""); }
  function stampStatus(s) { return T("office.stamps.status." + s, STAMP_STATUS[s] || s); }
  function stampReason(r) { return T("office.stamps.reason." + r, STAMP_REASONS[r] || r); }
  function stampOutcome(o) { return o === "rejected" ? T("office.stamps.outcome.rejected", "Turned down") : T("office.stamps.outcome.verified", "Verified"); }
  function stampVStatus(s) { return T("office.stamps.vstatus." + s, STAMP_VSTATUS[s] || s); }

  function stampField(form, label, placeholder, max) {
    var l = apEl("label", "ap-staff-field");
    l.appendChild(apEl("span", null, label));
    var i = document.createElement("input");
    i.type = "text"; i.placeholder = placeholder || ""; i.maxLength = max || 80; i.className = "ap-reply-input";
    l.appendChild(i); form.appendChild(l);
    return i;
  }
  function stampSelect(form, label, options) {
    var l = apEl("label", "ap-staff-field");
    l.appendChild(apEl("span", null, label));
    var sel = document.createElement("select");
    sel.className = "ap-reply-input";
    options.forEach(function (o) { var op = document.createElement("option"); op.value = o[0]; op.textContent = o[1]; sel.appendChild(op); });
    l.appendChild(sel); form.appendChild(l);
    return sel;
  }
  function stampPlace(s) { return s.scope_location_id === "EARTH" ? T("office.level_plural.earth", "Earth") : levelLabel(s.scope_level) + " " + s.scope_location_id; }
  function stampCodeCell(s) {
    var td = apEl("td");
    td.appendChild(apEl("div", "of-stamp-code of-stamp-" + s.role, s.stamp_code));
    td.appendChild(apEl("small", "ap-staff-id", stampRole(s.role) + " · " + stampInk(s.role)));
    return td;
  }
  function stampTable(rows, withHolder, onRow) {
    var table = apEl("table", "ap-diff ap-staff-table");
    var head = apEl("tr");
    var cols = [T("office.stamps.code", "Stamp code")];
    if (withHolder) cols.push(T("office.stamps.holder", "Holder"));
    cols.push(T("office.stamps.place", "Place"), T("office.stamps.status", "Status"), T("office.stamps.approvals", "Cards approved"));
    cols.forEach(function (h) { head.appendChild(apEl("th", null, h)); });
    table.appendChild(head);
    rows.forEach(function (s) {
      var tr = apEl("tr", "of-stamp-row");
      tr.appendChild(stampCodeCell(s));
      if (withHolder) {
        var who = apEl("td");
        who.appendChild(apEl("div", null, s.holder.name || T("office.unknown", "Unknown")));
        if (s.holder.public_id) who.appendChild(apEl("small", "ap-staff-id", "ID " + apSpacedId(s.holder.public_id)));
        tr.appendChild(who);
      }
      tr.appendChild(apEl("td", null, stampPlace(s) + (s.valid_until ? " · " + T("office.stamps.until", "until {date}", { date: s.valid_until }) : "")));
      tr.appendChild(apEl("td", s.status === "active" ? "of-stamp-ok" : "of-stamp-off",
        stampStatus(s.status) + (s.revoke_reason ? " (" + stampReason(s.revoke_reason) + ")" : "") +
        (s.replaced_by_code ? " → " + s.replaced_by_code : "")));
      tr.appendChild(apEl("td", null, N(s.approvals)));
      if (onRow) { tr.tabIndex = 0; tr.addEventListener("click", function () { onRow(s); }); }
      table.appendChild(tr);
    });
    var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table);
    return wrap;
  }

  function openStamps() {
    apClearSelection();
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.tool.stamps", "Stamps")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.stamps.intro", "A card counts only after its stamp is recorded here. Ink on its own proves nothing.")));
    apGet("/api/office/stamps").then(function (d) {
      var active = d.mine.filter(function (s) { return s.status === "active"; });
      apDetail.appendChild(apEl("h4", "ap-staff-sub", T("office.stamps.mine", "My stamps")));
      if (d.mine.length) apDetail.appendChild(stampTable(d.mine, false, openStampCode));
      else apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.stamps.none_mine", "You have no stamp yet. The Founder, a Mentor or your Manager issues it.")));
      if (active.length) apDetail.appendChild(stampVerifyForm(active));
      apDetail.appendChild(stampLookupForm());
      if (d.can_issue.length) {
        apDetail.appendChild(stampIssueForm(d.can_issue));
        apDetail.appendChild(apEl("h4", "ap-staff-sub", T("office.stamps.managed", "Stamps in your area")));
        if (d.managed.length) apDetail.appendChild(stampTable(d.managed, true, openStampCode));
        else apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.stamps.none_managed", "No stamps issued yet.")));
      }
    }).catch(function (e) { apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  // Record a stamped card: check first (names the member and place), then confirm.
  function stampVerifyForm(active) {
    var form = apEl("div", "ap-staff-grant of-stamp-verify");
    form.appendChild(apEl("h4", "ap-staff-sub", T("office.stamps.record", "Record a stamped card")));
    form.appendChild(apEl("p", "ap-detail-meta", T("office.stamps.record_help", "Check the person in front of you, stamp the card, then record it here.")));
    var code = stampSelect(form, T("office.stamps.code", "Stamp code"), active.map(function (s) { return [s.stamp_code, s.stamp_code + " · " + stampRole(s.role)]; }));
    var pid = stampField(form, "Public ID", T("office.staff.pid_ph", "e.g. 0297 4666 7096"), 20);
    var acc = stampField(form, T("office.stamps.account_id", "Account ID on the card (optional)"), "79A-RM-…", 80);
    var band = stampField(form, T("office.stamps.band", "Location band set to"), T("office.stamps.band_ph", "e.g. ES.OR.D.12.3F"), 40);
    var card = stampField(form, T("office.stamps.card_no", "Card number (optional)"), "QC-000123", 20);
    var outcome = stampSelect(form, T("office.stamps.outcome", "Result"), [["verified", stampOutcome("verified")], ["rejected", stampOutcome("rejected")]]);
    var note = stampField(form, T("office.note_optional", "Note (optional)"), "", 500);
    function bandRole() { var s = active.filter(function (x) { return x.stamp_code === code.value; })[0]; return s && s.band; }
    function syncBand() { band.parentNode.hidden = !bandRole(); }
    code.addEventListener("change", syncBand); syncBand();
    var status = apEl("p", "ap-detail-meta ap-staff-status");
    var actions = apEl("div", "ap-actions");
    var check = apEl("button", "qm-btn qm-btn-ghost", T("office.staff.check", "Check"));
    var confirm = apEl("button", "qm-btn qm-btn-primary", T("office.stamps.confirm_record", "Record"));
    check.type = confirm.type = "button"; confirm.hidden = true;
    function reset() { confirm.hidden = true; status.textContent = ""; status.classList.remove("is-error"); }
    [code, pid, acc, band, card, outcome].forEach(function (i) { i.addEventListener("input", reset); i.addEventListener("change", reset); });
    function body(preview) {
      return { stamp_code: code.value, public_id: pid.value.trim(), account_id: acc.value.trim(), location_band: band.value.trim(),
               card_display_id: card.value.trim(), outcome: outcome.value, note: note.value.trim(), preview: preview };
    }
    check.addEventListener("click", function () {
      reset(); check.disabled = true;
      apApi("/api/office/verify", body(true)).then(function (p) {
        status.textContent = T("office.stamps.confirm_q", "{outcome}: {name} (ID {id}), {place}, with {code}?", {
          outcome: stampOutcome(p.outcome), name: p.member.name, id: apSpacedId(p.member.public_id), place: p.member.place, code: p.stamp_code });
        confirm.hidden = false;
      }).catch(function (e) { status.textContent = e.message; status.classList.add("is-error"); })
        .then(function () { check.disabled = false; });
    });
    confirm.addEventListener("click", function () {
      confirm.disabled = true;
      apApi("/api/office/verify", body(false)).then(function (r) {
        status.textContent = T("office.stamps.recorded", "Recorded for {name}.", { name: r.member.name });
        confirm.hidden = true; confirm.disabled = false;
        [pid, acc, band, card, note].forEach(function (i) { i.value = ""; });
      }).catch(function (e) { confirm.disabled = false; status.textContent = e.message; status.classList.add("is-error"); });
    });
    actions.appendChild(check); actions.appendChild(confirm);
    form.appendChild(actions); form.appendChild(status);
    return form;
  }

  // Look up a code read off a card, or a member's approvals.
  function stampLookupForm() {
    var form = apEl("div", "ap-staff-grant of-stamp-lookup");
    form.appendChild(apEl("h4", "ap-staff-sub", T("office.stamps.lookup", "Check a card")));
    var code = stampField(form, T("office.stamps.code_on_card", "Stamp code on the card"), "QA-OR-0007", 20);
    var pid = stampField(form, T("office.stamps.member_pid", "or the member's Public ID"), T("office.staff.pid_ph", "e.g. 0297 4666 7096"), 20);
    var actions = apEl("div", "ap-actions");
    var go = apEl("button", "qm-btn qm-btn-ghost", T("office.stamps.look_up", "Look up"));
    go.type = "button";
    var out = apEl("div", "of-stamp-out");
    go.addEventListener("click", function () {
      out.innerHTML = "";
      if (pid.value.trim()) { showMember(pid.value.trim(), out); return; }
      if (code.value.trim()) openStampCode({ stamp_code: code.value.trim() }, out);
    });
    actions.appendChild(go); form.appendChild(actions); form.appendChild(out);
    return form;
  }

  function showMember(publicId, out) {
    apGet("/api/office/members/" + encodeURIComponent(publicId.replace(/\s+/g, "")) + "/verification").then(function (d) {
      out.innerHTML = "";
      out.appendChild(apEl("p", "ap-detail-meta", d.member.name + " · ID " + apSpacedId(d.member.public_id) + " · " + (d.member.location_id || "")));
      out.appendChild(apEl("p", d.card_valid ? "of-stamp-ok" : "of-stamp-off",
        d.card_valid ? T("office.stamps.card_valid", "Card valid: approved with {code}", { code: d.current.stamp_code })
                     : T("office.stamps.card_not_valid", "Card not valid yet")));
      if (!d.history.length) return;
      var table = apEl("table", "ap-diff ap-staff-table");
      var head = apEl("tr");
      [T("office.stamps.when", "When"), T("office.stamps.code", "Stamp code"), T("office.stamps.by", "By"), T("office.stamps.outcome", "Result"), T("office.stamps.status", "Status")]
        .forEach(function (h) { head.appendChild(apEl("th", null, h)); });
      table.appendChild(head);
      d.history.forEach(function (h) {
        var tr = apEl("tr");
        tr.appendChild(apEl("td", null, String(h.verified_at).slice(0, 16)));
        tr.appendChild(apEl("td", null, h.stamp_code));
        tr.appendChild(apEl("td", null, (h.verifier || "") + " · " + stampRole(h.role)));
        tr.appendChild(apEl("td", null, stampOutcome(h.outcome)));
        tr.appendChild(apEl("td", null, stampVStatus(h.status)));
        table.appendChild(tr);
      });
      var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table); out.appendChild(wrap);
    }).catch(function (e) { out.innerHTML = ""; out.appendChild(apEl("p", "ap-diff-stale", e.message)); });
  }

  // One stamp: who holds it, where it works, and (for those who may) revoke or replace it.
  function openStampCode(s, outEl) {
    var out = outEl || apEl("div", "of-stamp-out");
    if (!outEl) { apDetail.appendChild(out); }
    apGet("/api/office/stamps/" + encodeURIComponent(s.stamp_code.replace(/\s+/g, ""))).then(function (d) {
      out.innerHTML = "";
      out.appendChild(apEl("h4", "ap-staff-sub", d.stamp_code + " · " + stampRole(d.role)));
      out.appendChild(apEl("p", "ap-detail-meta", (d.holder.name || "") + (d.holder.public_id ? " · ID " + apSpacedId(d.holder.public_id) : "") + " · " + stampPlace(d)));
      out.appendChild(apEl("p", d.status === "active" ? "of-stamp-ok" : "of-stamp-off",
        stampStatus(d.status) + (d.revoke_reason ? " (" + stampReason(d.revoke_reason) + ")" : "") + (d.replaced_by_code ? " → " + d.replaced_by_code : "")));
      out.appendChild(apEl("p", "ap-detail-meta", T("office.stamps.issued", "Issued {date} by {name}", { date: String(d.issued_at).slice(0, 10), name: d.issued_by_name || "—" }) +
        " · " + T("office.stamps.approved_n", "{n} cards approved", { n: N(d.approvals) })));
      if (d.can_revoke) out.appendChild(stampRevokeBox(d));
      if (d.approved_members && d.approved_members.length) {
        var table = apEl("table", "ap-diff ap-staff-table");
        var head = apEl("tr");
        [T("office.staff.person", "Person"), T("office.stamps.when", "When"), T("office.stamps.outcome", "Result"), T("office.stamps.status", "Status")]
          .forEach(function (h) { head.appendChild(apEl("th", null, h)); });
        table.appendChild(head);
        d.approved_members.forEach(function (m) {
          var tr = apEl("tr");
          var who = apEl("td"); who.appendChild(apEl("div", null, m.name)); who.appendChild(apEl("small", "ap-staff-id", "ID " + apSpacedId(m.public_id)));
          tr.appendChild(who);
          tr.appendChild(apEl("td", null, String(m.verified_at).slice(0, 10)));
          tr.appendChild(apEl("td", null, stampOutcome(m.outcome)));
          tr.appendChild(apEl("td", null, stampVStatus(m.status)));
          table.appendChild(tr);
        });
        var wrap = apEl("div", "ap-diff-wrap"); wrap.appendChild(table); out.appendChild(wrap);
      }
      out.scrollIntoView && out.scrollIntoView({ block: "nearest" });
    }).catch(function (e) { out.innerHTML = ""; out.appendChild(apEl("p", "ap-diff-stale", e.message)); });
  }

  function stampRevokeBox(d) {
    var box = apEl("div", "ap-staff-grant");
    var reason = stampSelect(box, T("office.stamps.why", "Why"), ["lost", "stolen", "misuse", "role_ended"].map(function (r) { return [r, stampReason(r)]; }));
    var note = stampField(box, T("office.note_optional", "Note (optional)"), "", 500);
    var msg = apEl("p", "ap-detail-meta ap-staff-status");
    var actions = apEl("div", "ap-actions");
    var replace = apEl("button", "qm-btn qm-btn-primary", T("office.stamps.replace", "Replace (new code)"));
    var revoke = apEl("button", "qm-btn qm-btn-ghost", T("office.stamps.revoke", "Revoke"));
    replace.type = revoke.type = "button";
    function sync() { replace.hidden = reason.value === "role_ended"; }
    reason.addEventListener("change", sync); sync();
    function act(btn, url) {
      if (btn.dataset.confirm !== "1") { btn.dataset.confirm = "1"; btn.textContent = T("office.stamps.sure", "Sure? Click again"); return; }
      btn.disabled = true;
      apApi(url, { reason: reason.value, note: note.value.trim() }).then(openStamps)
        .catch(function (e) { btn.disabled = false; msg.textContent = e.message; msg.classList.add("is-error"); });
    }
    replace.addEventListener("click", function () { act(replace, "/api/office/stamps/" + d.stamp_code + "/replace"); });
    revoke.addEventListener("click", function () { act(revoke, "/api/office/stamps/" + d.stamp_code + "/revoke"); });
    box.appendChild(apEl("p", "ap-detail-meta", T("office.stamps.misuse_help", "Misuse flags every card this stamp approved, so each member can be checked again.")));
    actions.appendChild(replace); actions.appendChild(revoke);
    box.appendChild(actions); box.appendChild(msg);
    return box;
  }

  // Issue a stamp: check first (names the holder, place and the code it will get), then confirm.
  function stampIssueForm(roles) {
    var form = apEl("div", "ap-staff-grant of-stamp-issue");
    form.appendChild(apEl("h4", "ap-staff-sub", T("office.stamps.issue", "Issue a stamp")));
    var role = stampSelect(form, T("office.staff.role", "Role"), roles.map(function (r) { return [r, stampRole(r)]; }));
    var pid = stampField(form, "Public ID", T("office.staff.pid_ph", "e.g. 0297 4666 7096"), 20);
    var loc = stampField(form, T("office.stamps.loc_optional", "Location ID (only if they hold the role in two places)"), "", 40);
    var note = stampField(form, T("office.note_optional", "Note (optional)"), "", 500);
    var status = apEl("p", "ap-detail-meta ap-staff-status");
    var actions = apEl("div", "ap-actions");
    var check = apEl("button", "qm-btn qm-btn-ghost", T("office.staff.check", "Check"));
    var confirm = apEl("button", "qm-btn qm-btn-primary", T("office.stamps.issue_btn", "Issue stamp"));
    check.type = confirm.type = "button"; confirm.hidden = true;
    function reset() { confirm.hidden = true; status.textContent = ""; status.classList.remove("is-error"); }
    [role, pid, loc].forEach(function (i) { i.addEventListener("input", reset); i.addEventListener("change", reset); });
    function body(preview) { return { role: role.value, public_id: pid.value.trim(), location_id: loc.value.trim(), note: note.value.trim(), preview: preview }; }
    check.addEventListener("click", function () {
      reset(); check.disabled = true;
      apApi("/api/office/stamps", body(true)).then(function (p) {
        status.textContent = T("office.stamps.issue_q", "Give {name} (ID {id}) stamp {code}, {role} for {place}, {ink}?", {
          name: p.holder.name, id: apSpacedId(p.holder.public_id), code: p.stamp_code, role: stampRole(p.role), place: stampPlace(p), ink: stampInk(p.role) });
        confirm.hidden = false;
      }).catch(function (e) { status.textContent = e.message; status.classList.add("is-error"); })
        .then(function () { check.disabled = false; });
    });
    confirm.addEventListener("click", function () {
      confirm.disabled = true;
      apApi("/api/office/stamps", body(false)).then(openStamps)
        .catch(function (e) { confirm.disabled = false; status.textContent = e.message; status.classList.add("is-error"); });
    });
    actions.appendChild(check); actions.appendChild(confirm);
    form.appendChild(actions); form.appendChild(status);
    return form;
  }

  // ---- detail renderers moved from dashboard.js's Admin Queue (unchanged behaviour) ----
  // Profile Changes (2026-12-03) -- and the Identity filter's tickets, which share the same
  // table and decide route but had no detail pane until now. Old vs new per field, reason,
  // proof attachments, a stale warning, then Approve / Reject with an optional note.
  function apOpenProfileChange(id) {
    fetch("/api/admin/profile-changes/" + id)
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || couldNotLoad()); return j; }); })
      .then(function (t) {
        apDetail.innerHTML = "";
        apDetail.appendChild(apEl("h3", "ap-detail-title", (t.ref ? t.ref + " · " : "") + t.title));
        var who = [t.member.name || T("office.unknown", "Unknown")];
        if (t.member.public_id) who.push("Public ID " + String(t.member.public_id).replace(/(\d{4})(?=\d)/g, "$1 "));
        if (t.member.location) who.push(t.member.location);
        apDetail.appendChild(apEl("p", "ap-detail-meta", who.join(" · ")));
        apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.pc.submitted", "Submitted {when}", { when: apAgo(t.created_at) }) + " · " + T("office.status_lower", "status: {status}", { status: statusLabel(t.status) })));

        var table = apEl("table", "ap-diff");
        var head = apEl("tr");
        var hasWas = t.rows.some(function (r) { return r.was !== null; });
        [T("office.pc.field", "Field"), hasWas ? T("office.pc.when_asked", "When asked") : T("office.pc.current", "Current"), T("office.pc.requested", "Requested")].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
        table.appendChild(head);
        t.rows.forEach(function (r) {
          var tr = apEl("tr");
          tr.appendChild(apEl("td", null, r.field ? T("office.field." + r.field, r.label) : r.label));
          tr.appendChild(apEl("td", "ap-diff-old", (hasWas ? r.was : r.current) || T("office.empty", "(empty)")));
          tr.appendChild(apEl("td", "ap-diff-new", r.requested || T("office.pc.remove", "(remove)")));
          table.appendChild(tr);
        });
        var wrap = apEl("div", "ap-diff-wrap");
        wrap.appendChild(table);
        apDetail.appendChild(wrap);

        if (t.stale.length) {
          apDetail.appendChild(apEl("p", "ap-diff-stale", T("office.pc.stale", "The member's {fields} changed after this request. Approving is blocked; reject and ask them to send it again.", { fields: t.stale.join(", ").toLowerCase() })));
        }
        apDetail.appendChild(apEl("p", "ap-detail-body", T("office.pc.reason", "Reason: {reason}", { reason: t.reason || T("office.pc.no_reason", "(none given)") })));
        (t.attachments || []).forEach(function (a) {
          var link = apEl("a", "ap-attachment-link", "📎 " + (a.filename || T("office.attachment", "attachment")));
          link.href = "/api/admin/profile-changes/" + t.id + "/attachments/" + a.id;
          apDetail.appendChild(link);
        });
        if (t.status !== "pending") {
          if (t.decision_note) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.note_is", "Note: {note}", { note: t.decision_note })));
          return;
        }
        var actions = apEl("div", "ap-actions");
        var note = document.createElement("input");
        note.type = "text"; note.placeholder = T("office.note_optional", "Note (optional)"); note.className = "ap-reply-input"; note.maxLength = 500;
        var rejectBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.reject", "Reject"));
        var approveBtn = apEl("button", "qm-btn qm-btn-primary", T("office.btn.approve", "Approve"));
        rejectBtn.type = approveBtn.type = "button";
        approveBtn.disabled = t.stale.length > 0;
        // Age lines (2026-12-24, M9): a date of birth that moves the member across 18 or 25 needs
        // two different staff members.
        if (t.age_change) {
          var lines = t.age_change.lines || [];
          var effects = [];
          if (lines.indexOf(18) >= 0) effects.push(t.age_change.direction === "up"
            ? T("office.pc.age_to_adult", "This change makes the member 18 or over: voting, the Board, business and free spending open for them at once.")
            : T("office.pc.age_to_minor", "This change makes the member under 18: voting, the Board and business close, and spending will need a guardian's or the council's approval."));
          if (lines.indexOf(25) >= 0) effects.push(t.age_change.direction === "up"
            ? T("office.pc.age_to_25", "This change makes the member 25 or over: they may stand as a candidate and be a guardian.")
            : T("office.pc.age_below_25", "This change makes the member under 25: they can no longer stand as a candidate or be a guardian."));
          effects.forEach(function (e) { apDetail.appendChild(apEl("p", "ap-diff-stale", e)); });
          var chk = t.age_check;
          apDetail.appendChild(apEl("p", "ap-detail-meta", !chk
            ? T("office.pc.age_two_staff", "Two different staff members must approve this change. Your approval is saved as the first one.")
            : chk.status === "approved"
              ? T("office.pc.age_second_done", "Second approval given by {name}. Approve to apply the change.", { name: chk.second_by || "—" })
              : T("office.pc.age_waiting", "First approval by {name}. Waiting for a second staff member ({ref}).", { name: chk.first_by || "—", ref: chk.ref })));
        }
        // Birth date/time (26 Dec 2026): what the new date moves, and nobody decides their own.
        var be = t.birth_effects;
        if (be && be.sign_changes) {
          apDetail.appendChild(apEl("p", "ap-diff-stale", T("office.pc.sun_sign_moves", "The new date moves the member's sun sign from {old} to {new}: they will vote and stand in the {new} council cycle, not {old}.", { old: be.old_sun_sign, new: be.new_sun_sign })));
        }
        if (be && be.sitting_head) {
          apDetail.appendChild(apEl("p", "ap-diff-stale", T("office.pc.sitting_head", "This member is a sitting council head. Their seat stays until the term ends.")));
        }
        if (t.own_request) {
          apDetail.appendChild(apEl("p", "ap-diff-stale", T("office.pc.own_request", "This is your own request. Another council head or a Mentor must decide it.")));
          rejectBtn.disabled = approveBtn.disabled = true;
        }
        // Birth date/time tickets (owner 26 Dec 2026): talk to the member on the ticket (each
        // message also reaches their Q-Mail), ask for proof, then approve on the proof: the date
        // and, if written there, the time come from the document.
        var proofDob = null, proofTob = null, proofChecked = null;
        if (t.request_type === "birth_change" && !t.own_request) {
          var notesBox = apEl("div", "ap-birth-notes");
          notesBox.appendChild(apEl("h4", null, T("office.birth.messages", "Messages with the member")));
          (t.notes || []).forEach(function (n) {
            notesBox.appendChild(apEl("p", "ap-detail-body", (n.side === "staff" ? (n.author || T("office.birth.reviewer", "Reviewer")) : T("office.birth.member", "Member")) + ": " + n.body));
          });
          if (!(t.notes || []).length) notesBox.appendChild(apEl("p", "ap-detail-meta", T("office.birth.no_messages", "No messages yet.")));
          var msg = document.createElement("input");
          msg.type = "text"; msg.className = "ap-reply-input"; msg.maxLength = 1000;
          msg.placeholder = T("office.birth.message_ph", "Message to the member (also sent to their Q-Mail)");
          var sendBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.birth.send", "Send message"));
          var askBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.birth.ask_proof", "Ask for birth certificate"));
          sendBtn.type = askBtn.type = "button";
          function sendNote(ask) {
            apApi("/api/admin/profile-changes/" + id + "/note", { body: msg.value.trim(), ask_proof: !!ask })
              .then(function () { apOpenProfileChange(id); })
              .catch(function (e) { notesBox.appendChild(apEl("p", "ap-diff-stale is-error", e.message)); });
          }
          sendBtn.addEventListener("click", function () { sendNote(false); });
          askBtn.addEventListener("click", function () { sendNote(true); });
          var noteRow = apEl("div", "ap-actions");
          noteRow.appendChild(msg); noteRow.appendChild(askBtn); noteRow.appendChild(sendBtn);
          notesBox.appendChild(noteRow);
          apDetail.appendChild(notesBox);

          var proofBox = apEl("div", "ap-birth-proof");
          proofBox.appendChild(apEl("h4", null, T("office.birth.from_proof", "Decide on the proof")));
          var asked = {};
          t.rows.forEach(function (r) { asked[r.field] = r.requested; });
          var dl = apEl("label", "ap-proof-field", T("office.birth.proof_date", "Date of birth on the proof"));
          proofDob = document.createElement("input"); proofDob.type = "date";
          proofDob.value = asked.dob || "";
          dl.appendChild(proofDob);
          var tl = apEl("label", "ap-proof-field", T("office.birth.proof_time", "Birth time on the proof (leave empty if the document shows none: the member's chosen time is kept)"));
          proofTob = document.createElement("input"); proofTob.type = "time";
          tl.appendChild(proofTob);
          var cl = apEl("label", "ap-proof-check");
          proofChecked = document.createElement("input"); proofChecked.type = "checkbox";
          cl.appendChild(proofChecked);
          cl.appendChild(document.createTextNode(" " + T("office.birth.proof_checked", "I have checked the birth certificate or other proof")));
          proofBox.appendChild(dl); proofBox.appendChild(tl); proofBox.appendChild(cl);
          apDetail.appendChild(proofBox);
          approveBtn.disabled = true;
          proofChecked.addEventListener("change", function () { approveBtn.disabled = !proofChecked.checked || t.stale.length > 0; });
        }
        function decide(approve) {
          rejectBtn.disabled = approveBtn.disabled = true;
          var payload = { approve: approve, note: note.value.trim() };
          if (proofChecked) { payload.proof_checked = proofChecked.checked; payload.proof_dob = proofDob.value; payload.proof_tob = proofTob.value; }
          apApi("/api/admin/profile-changes/" + id + "/decide", payload)
            .then(function () { apLoadFeed(); apOpenProfileChange(id); })
            .catch(function (e) {
              rejectBtn.disabled = false; approveBtn.disabled = t.stale.length > 0 || (proofChecked && !proofChecked.checked);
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
    return fetch(url).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || couldNotLoad()); return j; }); });
  }
  function apClearSelection() {
    apList.querySelectorAll(".is-selected").forEach(function (n) { n.classList.remove("is-selected"); });
    officeShowDetail();
  }

  function apOpenStaff() {
    apClearSelection();
    apGet("/api/admin/staff").then(function (d) {
      apDetail.innerHTML = "";
      apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.tool.staff", "Staff and roles")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.staff.intro", "Nayak/Nayika come from elections and Agents from the Agents list, so they aren't granted here.")));

      var table = apEl("table", "ap-diff ap-staff-table");
      var head = apEl("tr");
      [T("office.staff.person", "Person"), T("office.staff.role", "Role"), T("office.staff.location", "Location"), ""].forEach(function (h) { head.appendChild(apEl("th", null, h)); });
      table.appendChild(head);
      function personCell(name, publicId) {
        var td = apEl("td");
        td.appendChild(apEl("div", null, name || T("office.unknown", "Unknown")));
        if (publicId) td.appendChild(apEl("small", "ap-staff-id", "ID " + apSpacedId(publicId)));
        return td;
      }
      d.founders.forEach(function (f) {
        var tr = apEl("tr");
        tr.appendChild(personCell(f.name, f.public_id));
        tr.appendChild(apEl("td", null, T("office.role.mentor_admin", f.label)));
        tr.appendChild(apEl("td", null, T("office.level_plural.earth", "Earth")));
        tr.appendChild(apEl("td", "ap-staff-fixed", T("office.staff.founder_fixed", "Founder · can't be removed")));
        table.appendChild(tr);
      });
      d.roles.forEach(function (r) {
        var tr = apEl("tr");
        tr.appendChild(personCell(r.name, r.public_id));
        tr.appendChild(apEl("td", null, T("office.role." + r.role, r.label)));
        tr.appendChild(apEl("td", null, (r.location_name || r.location_id) + " (" + levelLabel(r.level) + ")"));
        var act = apEl("td");
        var revoke = apEl("button", "qm-btn qm-btn-ghost ap-staff-revoke", T("office.staff.remove", "Remove"));
        revoke.type = "button";
        revoke.addEventListener("click", function () {
          if (revoke.dataset.confirm !== "1") { revoke.dataset.confirm = "1"; revoke.textContent = T("office.staff.confirm_remove", "Confirm remove"); return; }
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
      if (!d.roles.length) apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.staff.no_managers", "No Managers yet.")));

      // Grant: check first (names the person and place), then confirm.
      var form = apEl("div", "ap-staff-grant");
      form.appendChild(apEl("h4", "ap-staff-sub", T("office.staff.add_manager", "Add a Manager")));
      function field(label, placeholder, max) {
        var l = apEl("label", "ap-staff-field");
        l.appendChild(apEl("span", null, label));
        var i = document.createElement("input");
        i.type = "text"; i.placeholder = placeholder; i.maxLength = max; i.className = "ap-reply-input";
        l.appendChild(i); form.appendChild(l);
        return i;
      }
      var pid = field("Public ID", T("office.staff.pid_ph", "e.g. 0297 4666 7096"), 20);
      var loc = field("Location ID", T("office.staff.loc_ph", "e.g. CS.DL.3 (a District)"), 40);
      var note = field(T("office.note_optional", "Note (optional)"), T("office.staff.why_ph", "Why this person"), 500);
      var status = apEl("p", "ap-detail-meta ap-staff-status");
      var actions = apEl("div", "ap-actions");
      var check = apEl("button", "qm-btn qm-btn-ghost", T("office.staff.check", "Check"));
      var confirm = apEl("button", "qm-btn qm-btn-primary", T("office.staff.make_manager", "Make Manager"));
      check.type = confirm.type = "button";
      confirm.hidden = true;
      function reset() { confirm.hidden = true; status.textContent = ""; status.classList.remove("is-error"); }
      [pid, loc].forEach(function (i) { i.addEventListener("input", reset); });
      function body(preview) { return { public_id: pid.value.trim(), location_id: loc.value.trim(), note: note.value.trim(), preview: preview }; }
      check.addEventListener("click", function () {
        reset(); check.disabled = true;
        apApi("/api/admin/staff/grant", body(true)).then(function (p) {
          status.textContent = T("office.staff.confirm_q", "Make {name} (ID {id}) Manager for {place} ({level})?", {
            name: p.name, id: apSpacedId(p.public_id), place: p.location_name || p.location_id, level: levelLabel(p.level) });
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
    nomination: "Nomination", logout_review: "Review", q_card: "Q-Card", stamp: "Stamp", member: "Member",
  };
  var AP_AUDIT_ACTIONS = { grant_role: "granted role", revoke_role: "removed role", reset_pin: "reset PIN", mark_paid: "marked paid",
    mark_free: "marked free", mark_delivered: "marked delivered", issue_stamp: "issued stamp", revoke_stamp: "revoked stamp",
    verify_member: "approved card", reject_member: "turned down card" };
  var AP_ROLE_NAMES = { mentor: "Mentor", manager: "Manager", council: "Council", agent: "Agent" };
  function auditTarget(t) { return AP_AUDIT_TARGETS[t] ? T("office.audit.target." + t, AP_AUDIT_TARGETS[t]) : t; }
  function auditAction(x) { return AP_AUDIT_ACTIONS[x] ? T("office.audit.action." + x, AP_AUDIT_ACTIONS[x]) : statusLabel(x); }
  function apAuditSummary(a) {
    var what = auditAction(a.action);
    var item = auditTarget(a.target_type) + " " + (a.target_ref || ("#" + (a.target_id || "")));
    if (a.target_type === "staff_role") {
      var v = a.after && a.after.role ? a.after : (a.before || {});
      item = T("office.role.manager", "Manager") + " · " + (v.name || "") + " · " + (v.location_name || v.location_id || "");
    }
    return what + " · " + item;
  }
  function apOpenAudit() {
    apClearSelection();
    apDetail.innerHTML = "";
    apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.tool.audit", "Audit log")));
    apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.audit.intro", "Every approve, reject, assign, reply and role change by staff, newest first.")));
    var list = apEl("div", "ap-audit-list");
    apDetail.appendChild(list);
    var more = apEl("button", "qm-btn qm-btn-ghost", T("office.audit.more", "Load more"));
    more.type = "button"; more.hidden = true;
    apDetail.appendChild(more);
    var lastId = null;
    function load() {
      more.disabled = true;
      apGet("/api/admin/audit?limit=50" + (lastId ? "&before=" + lastId : "")).then(function (d) {
        if (!d.actions.length && !lastId) list.appendChild(apEl("p", "qm-dash-empty", T("office.audit.none", "Nothing recorded yet.")));
        d.actions.forEach(function (a) {
          lastId = a.id;
          var row = apEl("div", "ap-audit-row");
          row.appendChild(apEl("div", "ap-audit-what", apAuditSummary(a)));
          var by = (a.actor_name || T("office.unknown", "Unknown")) + (a.actor_role ? " (" + (AP_ROLE_NAMES[a.actor_role] ? T("office.role." + a.actor_role, AP_ROLE_NAMES[a.actor_role]) : a.actor_role) + ")" : "") + " · " + apAgo(apUtc(a.created_at));
          row.appendChild(apEl("div", "ap-detail-meta", by));
          if (a.before && a.after && a.target_type === "profile_change") {
            Object.keys(a.after).forEach(function (k) {
              row.appendChild(apEl("div", "ap-audit-change", k + ": " + (a.before[k] || T("office.empty", "(empty)")) + " → " + (a.after[k] || T("office.removed", "(removed)"))));
            });
          }
          if (a.note) row.appendChild(apEl("div", "ap-detail-meta", T("office.note_is", "Note: {note}", { note: a.note })));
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
      apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.report.title", "Citizen Report #{id}", { id: r.id })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", (r.author_name || T("office.row.anonymous", "Anonymous Citizen")) + " · " + levelLabel(r.location_level) + " " + r.location_id));
      apDetail.appendChild(apEl("p", "ap-detail-body", r.body));
      var updatesBox = apEl("div", "ap-updates");
      (r.updates || []).forEach(function (u) {
        var row = apEl("div", "ap-update-row");
        row.appendChild(apEl("b", "", (u.author_name || caseRole(u.author_role) || u.author_role || T("office.role.system", "System")) + " "));
        row.appendChild(apEl("span", "", statusLabel(u.update_type) + (u.message ? ": " + u.message : "") + " · " + apAgo(u.created_at)));
        updatesBox.appendChild(row);
      });
      apDetail.appendChild(updatesBox);

      var actions = apEl("div", "ap-actions");
      var replyInput = document.createElement("input");
      replyInput.type = "text"; replyInput.placeholder = T("office.report.comment_ph", "Add a comment…"); replyInput.className = "ap-reply-input";
      actions.appendChild(replyInput);

      function doUpdate(type) {
        apApi("/api/reports/" + id + "/update", { update_type: type, message: replyInput.value })
          .then(function () { apLoadFeed(); apOpenReport(id); })
          .catch(function (e) { alert(e.message); });
      }
      [["comment", T("office.report.comment", "Comment")], ["acknowledged", T("office.report.acknowledge", "Acknowledge")],
       ["resolved", T("office.report.resolve", "Resolve")], ["denied", T("office.btn.deny", "Deny")]].forEach(function (x) {
        var btn = apEl("button", "qm-btn qm-btn-ghost", x[1]); btn.type = "button";
        btn.addEventListener("click", function () { doUpdate(x[0]); });
        actions.appendChild(btn);
      });
      var escBtn = apEl("button", "qm-btn qm-btn-primary", T("office.btn.escalate", "Escalate")); escBtn.type = "button";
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
      if (!rq) { apDetail.appendChild(apEl("p", "qm-dash-empty", T("office.not_found", "Not found."))); return; }
      apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.idr.title", "ID Recovery — {name}", { name: rq.name })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dob", "DOB {date}", { date: rq.dob }) + " · " + T("office.status_lower", "status: {status}", { status: statusLabel(rq.status) })));
      apDetail.appendChild(apEl("p", "ap-detail-body", rq.note || T("office.idr.no_note", "(no note)")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.idr.contact", "Contact: {value}", { value: rq.phone || rq.email || "—" })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.idr.mailing", "Mailing address: {value}", { value: rq.mailing_address })));

      var actions = apEl("div", "ap-actions");
      if (rq.candidate_user_id && rq.status !== "sent" && rq.status !== "rejected") {
        var revealBtn = apEl("button", "qm-btn qm-btn-primary", T("office.idr.approve_reveal", "Approve & reveal ID")); revealBtn.type = "button";
        revealBtn.addEventListener("click", function () {
          if (!window.confirm(T("office.idr.confirm", "Reveal this member's real Private ID for the physical letter? This is logged."))) return;
          apApi("/api/admin/recover-id/" + id + "/reveal", {}).then(function (res) {
            return apApi("/api/admin/recover-id/" + id + "/decide", { status: "sent" }).then(function () {
              alert(T("office.idr.revealed", "Private ID: {id}\n\nWrite this into the physical letter now. It will not be shown again here.", { id: res.private_code }));
              apLoadFeed(); apOpenIdRecovery(id);
            });
          }).catch(function (e) { alert(e.message); });
        });
        actions.appendChild(revealBtn);
      }
      if (rq.status !== "sent" && rq.status !== "rejected") {
        var rejectBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.reject", "Reject")); rejectBtn.type = "button";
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
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.q.category", "Category: {category}", { category: T("office.q.cat." + q.category, q.category) }) +
        " · " + T("office.status_lower", "status: {status}", { status: statusLabel(q.status) }) +
        (q.language_name ? " · " + T("office.q.written_in", "written in {language}", {
          language: (document.documentElement.lang || "en") !== "en" && q.language_native ? q.language_native : q.language_name }) : "")));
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
      replyInput.type = "text"; replyInput.placeholder = T("office.reply_ph", "Write a reply…"); replyInput.className = "ap-reply-input";
      actions.appendChild(replyInput);
      var replyBtn = apEl("button", "qm-btn qm-btn-primary", T("office.btn.reply", "Reply")); replyBtn.type = "button";
      replyBtn.addEventListener("click", function () {
        if (!replyInput.value.trim()) return;
        apApi("/api/admin/queries/" + id + "/reply", { message: replyInput.value })
          .then(function () { apLoadFeed(); apOpenQuery(id); }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(replyBtn);
      var closeBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.close_ticket", "Close ticket")); closeBtn.type = "button";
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
      var contact = contactLabel(q.contact_method);

      apDetail.appendChild(apEl("h3", "ap-detail-title", T("office.ar.title", "Account Recovery — {name}", { name: q.guest_name || T("office.unknown", "Unknown") })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.dob", "DOB {date}", { date: q.date_of_birth || "—" }) + " · " +
        T("office.status_lower", "status: {status}", { status: statusLabel(q.status) }) + " · " +
        T("office.ar.verification", "verification: {status}", { status: statusLabel(q.verification_status || "pending") })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.ar.present", "Present location: {place}", { place: locLabel })));
      apDetail.appendChild(apEl("p", "ap-detail-meta", T("office.ar.contact", "Contact method: {method} · value: {value}", { method: contact, value: q.guest_contact || "—" })));
      if (q.verification_notes) {
        var notesBox = apEl("div", "ap-detail-body");
        notesBox.appendChild(apEl("b", "", T("office.ar.notes_title", "Internal verification notes (never shown to the requester):")));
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
      notesInput.type = "text"; notesInput.placeholder = T("office.ar.notes_ph", "Internal verification notes (not shown to requester)…"); notesInput.className = "ap-reply-input";
      actions.appendChild(notesInput);
      var verifyBtn = apEl("button", "qm-btn qm-btn-primary", T("office.ar.mark_verified", "Mark Verified")); verifyBtn.type = "button";
      verifyBtn.addEventListener("click", function () {
        apApi("/api/admin/account-recovery/" + id + "/verify", { status: "verified", notes: notesInput.value })
          .then(function () { apLoadFeed(); apOpenAccountRecovery(id); }).catch(function (e) { alert(e.message); });
      });
      actions.appendChild(verifyBtn);
      var rejectVerifyBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.ar.mark_rejected", "Mark Rejected")); rejectVerifyBtn.type = "button";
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
        candidateInput.type = "text"; candidateInput.placeholder = T("office.ar.candidate_ph", "Verified account's 9-digit Private ID…"); candidateInput.className = "ap-reply-input";
        resolveBox.appendChild(candidateInput);

        var revealBtn = apEl("button", "qm-btn qm-btn-primary", T("office.ar.reveal", "Reveal Private ID")); revealBtn.type = "button";
        revealBtn.addEventListener("click", function () {
          if (!window.confirm(T("office.ar.reveal_confirm", "Reveal this member's real Private ID? This is logged."))) return;
          apApi("/api/admin/account-recovery/" + id + "/reveal-private-id", { candidate_private_id: candidateInput.value })
            .then(function (res) {
              alert(T("office.ar.revealed", "Private ID: {id}\n\nTell the verified person now. It will not be shown again here.", { id: res.private_code }));
              apLoadFeed(); apOpenAccountRecovery(id);
            }).catch(function (e) { alert(e.message); });
        });
        resolveBox.appendChild(revealBtn);

        var pinBtn = apEl("button", "qm-btn qm-btn-primary", T("office.ar.gen_pin", "Generate Temporary PIN")); pinBtn.type = "button";
        pinBtn.addEventListener("click", function () {
          if (!window.confirm(T("office.ar.pin_confirm", "Generate a new temporary PIN for this account? This replaces their current PIN immediately and is logged."))) return;
          apApi("/api/admin/account-recovery/" + id + "/generate-pin", { candidate_private_id: candidateInput.value })
            .then(function (res) {
              alert(T("office.ar.pin_shown", "Temporary PIN: {pin}\n\nTell the verified person now. It will not be shown again here.", { pin: res.temporary_pin }));
              apLoadFeed(); apOpenAccountRecovery(id);
            }).catch(function (e) { alert(e.message); });
        });
        resolveBox.appendChild(pinBtn);
        apDetail.appendChild(resolveBox);
      }

      // Reply/close reuse the EXISTING query reply/close routes unchanged.
      var replyActions = apEl("div", "ap-actions");
      var replyInput = document.createElement("input");
      replyInput.type = "text"; replyInput.placeholder = T("office.reply_ph", "Write a reply…"); replyInput.className = "ap-reply-input";
      replyActions.appendChild(replyInput);
      var replyBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.reply", "Reply")); replyBtn.type = "button";
      replyBtn.addEventListener("click", function () {
        if (!replyInput.value.trim()) return;
        apApi("/api/admin/queries/" + id + "/reply", { message: replyInput.value })
          .then(function () { apLoadFeed(); apOpenAccountRecovery(id); }).catch(function (e) { alert(e.message); });
      });
      replyActions.appendChild(replyBtn);
      var closeBtn = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.close_ticket", "Close ticket")); closeBtn.type = "button";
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
      apDetail.appendChild(apEl("h3", "ap-detail-title", m.subject || T("office.row.no_subject", "(no subject)")));
      apDetail.appendChild(apEl("p", "ap-detail-meta", levelLabel(m.level) +
        " " + m.location_id + " · " + T("office.status_lower", "status: {status}", { status: statusLabel(m.status) })));
      var bodyP = document.createElement("p"); bodyP.className = "ap-detail-body";
      bodyP.appendChild(window.qmRenderFormattedText(m.body));
      apDetail.appendChild(bodyP);

      (m.attachments || []).forEach(function (att) {
        var link = document.createElement("a");
        link.href = "/api/qmail/attachments/" + att.id; link.target = "_blank"; link.rel = "noopener noreferrer";
        link.className = "ap-attachment-link";
        link.textContent = "📎 " + att.filename + " (" + T("office.kb", "{n} KB", { n: N(Math.round(att.byte_size / 1024)) }) + ")";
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
        replyInput.type = "text"; replyInput.placeholder = T("office.reply_ph", "Write a reply…"); replyInput.className = "ap-reply-input";
        actions2.appendChild(replyInput);
        var replyBtn = apEl("button", "qm-btn qm-btn-primary", T("office.btn.reply", "Reply")); replyBtn.type = "button";
        replyBtn.addEventListener("click", function () {
          if (!replyInput.value.trim()) return;
          apApi("/api/admin/panel/council/" + id + "/reply", { message: replyInput.value })
            .then(function () { apLoadFeed(); apOpenCouncil(id); }).catch(function (e) { alert(e.message); });
        });
        actions2.appendChild(replyBtn);
        var closeBtn2 = apEl("button", "qm-btn qm-btn-ghost", T("office.btn.close", "Close")); closeBtn2.type = "button";
        closeBtn2.addEventListener("click", function () {
          apApi("/api/admin/panel/council/" + id + "/close", {}).then(function () { apLoadFeed(); apOpenCouncil(id); }).catch(function (e) { alert(e.message); });
        });
        actions2.appendChild(closeBtn2);
        apDetail.appendChild(actions2);
      }
    }).catch(function (e) { apDetail.innerHTML = ""; apDetail.appendChild(apEl("p", "qm-dash-empty", e.message)); });
  }

  function contactLabel(m) {
    var en = { phone: "Phone", email: "Email", member_private_id: "Member Private ID" }[m];
    return en ? T("office.contact." + m, en) : (m || "—");
  }

  // Language switch: the sidebar comes from the server in the new language; the open list and
  // tool redraw in place. An open item's detail is drawn again by reopening it.
  var lastLang = null;
  document.addEventListener("qm-lang", function (e) {
    var lang = e && e.detail;
    if (lastLang === null) { lastLang = lang; return; }
    if (lang === lastLang) return;
    lastLang = lang;
    sortBtn.textContent = oldestFirst ? T("office.oldest_first", "Oldest first") : T("office.newest_first", "Newest first");
    if (current) open(current);
    loadNav();
  });

  // First draw waits for the catalog, so the header and tools never stay English.
  (window.QM && QM.i18n && QM.i18n.ready ? QM.i18n.ready : Promise.resolve()).then(loadNav, loadNav);
})();
