/* "Places I can view" on the dashboard's Public timeline (owner, 28-29 Dec 2026).
   It is a heading in the side list, beside Statistics and Announcements (on phones and tablets
   the same list opens as the bottom sheet). It shows the place subscribed for Qoins with its plan,
   start and end, and a place whose subscription has ended and still needs its rating. A
   subscription opens only that one place; birthplaces are subscribed like any other place. "View" swaps the dashboard to that
   place: its Collective Board (read only) and Statistics from /explore/<id>?embed=1, with
   a × that closes it and returns to the level tab that was open. While a place is in view no
   own level tab looks open; clicking one closes the view and opens that tab. Rating and Perception come only after the
   subscription ends. A place chosen in Sub-Groups opens the same way (QMView.pick), with its
   Statistics and, where it can be subscribed, the plans. Data: GET /api/watch/mine. Area "dash". */
(function () {
  "use strict";
  var items = document.getElementById("qm-view-items");
  var empty = document.getElementById("qm-view-empty");
  var dot = document.getElementById("qm-view-due-dot");
  var pane = document.getElementById("qm-view-pane");
  var frame = document.getElementById("qm-view-frame");
  var panel = document.getElementById("qm-dash-public");
  if (!items || !pane || !frame || !panel) return;
  var last = null, current = null;

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return english.replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  function levelLabel(level) {
    return level ? T("dash.level." + level, level.charAt(0).toUpperCase() + level.slice(1)) : "";
  }
  // "29 Dec 2026, 02:33" in the page's language, Latin digits, the member's own time zone.
  function when(iso) {
    if (!iso) return "";
    var d = new Date(iso.indexOf("Z") < 0 && iso.indexOf("+") < 0 ? iso + "Z" : iso);
    var lang = (document.documentElement.lang || "en") + "-u-nu-latn";
    try {
      return d.toLocaleString(lang, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
    } catch (e) { return d.toLocaleString(); }
  }
  function planText(p) {
    var days = p.days === 1 ? T("dash.view.one_day", "1 day") : T("dash.view.n_days", "{n} days", { n: p.days });
    return T("dash.view.plan_line", "{days} · {n} Qoins", { days: days, n: p.qoins });
  }
  function kickerFor(p) {
    if (p.kind === "due") return levelLabel(p.level) + " · " + T("dash.view.ended", "Subscription ended");
    return levelLabel(p.level) + " · " + T("dash.view.subscribed", "Subscribed");
  }
  function places() {
    if (!last) return [];
    var due = last.feedback ? [Object.assign({ kind: "due" }, last.feedback)] : [];
    return (last.watching || []).map(function (w) { return Object.assign({ kind: "watch" }, w); }).concat(due);
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function dates(p) {
    var dl = el("dl", "qm-view-dates");
    [[T("dash.view.plan", "Plan"), planText(p)], [T("dash.view.starts", "Starts"), when(p.starts_at)],
     [T("dash.view.ends", "Ends"), when(p.ends_at)]].forEach(function (r) {
      if (!r[1]) return;
      dl.appendChild(el("dt", "", r[0]));
      dl.appendChild(el("dd", "", r[1]));
    });
    return dl;
  }
  function renderList() {
    items.innerHTML = "";
    var subscribed = false;
    places().forEach(function (p) {
      var card = el("div", "qm-view-card is-" + p.kind + (current && current.id === p.id ? " is-on" : ""));
      card.appendChild(el("small", "qm-view-kicker", kickerFor(p)));
      card.appendChild(el("b", "qm-view-name", p.name || p.id));
      if (p.kind === "watch" || p.kind === "due") card.appendChild(dates(p));
      if (p.kind === "watch") {
        subscribed = true;
        var total = (new Date(p.ends_at) - new Date(p.starts_at)) || 1;
        var done = Math.min(1, Math.max(0, (Date.now() - new Date(p.starts_at)) / total));
        var meter = el("div", "qm-view-meter"), fill = el("i");
        fill.style.width = Math.round(done * 100) + "%";
        meter.appendChild(fill);
        card.appendChild(meter);
        card.appendChild(el("p", "qm-view-note", p.days_left === 1 ? T("dash.view.one_day_left", "1 day left")
          : T("dash.view.days_left", "{n} days left", { n: p.days_left })));
      } else if (p.kind === "due") {
        card.appendChild(el("p", "qm-view-note", T("dash.view.due_note", "Please rate it before your next subscription.")));
      }
      var go = el("button", "qm-view-go", p.kind === "due" ? T("dash.view.rate_btn", "Rate now") : T("dash.view.view_btn", "View"));
      go.type = "button";
      go.addEventListener("click", function () { open(p); });
      card.appendChild(go);
      items.appendChild(card);
    });
    if (!subscribed && !(last && last.feedback)) {
      empty.hidden = false;
    } else {
      empty.hidden = true;
    }
    if (dot) dot.hidden = !(last && last.feedback);
  }
  function drawBar() {
    if (!current) return;
    document.getElementById("qm-view-pane-name").textContent = T("dash.view.viewing", "Viewing {place}", { place: current.name || current.id });
    var bits = [levelLabel(current.level)];
    if (current.kind === "watch") bits.push(T("dash.view.subscribed", "Subscribed") + " " + when(current.starts_at) + " – " + when(current.ends_at));
    else if (current.kind === "due") bits.push(T("dash.view.ended", "Subscription ended"));
    bits.push(T("dash.view.read_only", "Read only"));
    document.getElementById("qm-view-pane-note").textContent = bits.filter(Boolean).join(" · ");
    frame.title = current.name || current.id;
  }
  function fit() {
    try {
      var doc = frame.contentDocument;
      if (doc && doc.body) frame.style.height = Math.max(480, doc.documentElement.scrollHeight) + "px";
    } catch (e) {}
  }
  function closeSheets() {
    // Phones and tablets: the side list is a bottom sheet, and Sub-Groups a drawer. Both shut.
    Array.prototype.forEach.call(document.querySelectorAll(".qm-pub-side.is-open"), function (c) { c.classList.remove("is-open"); });
    var dr = panel.querySelector(".dr.is-open"), back = panel.querySelector(".dr-backdrop");
    if (dr) dr.classList.remove("is-open");
    if (back) back.hidden = true;
  }
  function open(p) {
    current = p;
    closeSheets();
    drawBar();
    frame.src = src(p.id);
    pane.hidden = false;
    panel.classList.add("is-viewing");
    renderList();
    window.scrollTo({ top: Math.max(0, pane.getBoundingClientRect().top + window.scrollY - 12), behavior: "smooth" });
  }
  // Back to the dashboard exactly as it was: the level tab that was open stays open.
  function close() {
    current = null;
    pane.hidden = true;
    frame.removeAttribute("src");
    panel.classList.remove("is-viewing");
    renderList();
    var row = document.getElementById("public-root-tabs");
    if (row) window.scrollTo({ top: Math.max(0, row.getBoundingClientRect().top + window.scrollY - 12), behavior: "smooth" });
  }
  function refresh() {
    return fetch("/api/watch/mine", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j) { last = j; renderList(); if (current) { var k = known(current.id); if (k) { current = k; drawBar(); } } } })
      .catch(function () {});
  }
  function src(id) { return "/explore/" + String(id).split("/").map(encodeURIComponent).join("/") + "?embed=1&view=1"; }
  function known(id) { return places().filter(function (p) { return p.id === id; })[0]; }

  // A place chosen in Sub-Groups. One of the member's own places goes to its level tab; any
  // other place opens in view mode (its Statistics, and the plans where it can be subscribed).
  function pick(level, id, name) {
    var tab = document.querySelector('#public-root-tabs [data-root][data-id="' + String(id).replace(/"/g, "") + '"]');
    if (tab && !tab.disabled) { closeSheets(); if (current) close(); tab.click(); return true; }
    open(known(id) || { id: id, level: level, name: name });
    return true;
  }

  frame.addEventListener("load", function () {
    fit();
    // The member may move to another place inside the pane (breadcrumb, "Rate now"): name it.
    try {
      var d = frame.contentDocument, id = d.body.getAttribute("data-location-id");
      if (current && id && id !== current.id) {
        current = known(id) || { id: id, name: (d.getElementById("ex-place-name") || {}).textContent || id };
        drawBar();
      }
    } catch (e) {}
    refresh();
    try {
      // The embedded page grows when the Board or a sheet opens: keep the frame as tall as it.
      new ResizeObserver(fit).observe(frame.contentDocument.body);
    } catch (e) { setTimeout(fit, 800); }
  });
  document.getElementById("qm-view-close").addEventListener("click", close);
  // Breadcrumb and level links inside the embedded page ask the parent to open a place.
  window.addEventListener("message", function (e) {
    if (e.origin !== window.location.origin || !e.data || e.data.type !== "qm-explore-open" || !current) return;
    var id = String(e.data.id || "");
    if (!id) return;
    var tab = document.querySelector('#public-root-tabs [data-root][data-id="' + id.replace(/"/g, "") + '"]');
    if (tab && !tab.disabled) { close(); tab.click(); return; }
    frame.src = src(id);
  });
  var row = document.getElementById("public-root-tabs");
  if (row) row.addEventListener("click", function (e) { if (e.target.closest("[data-root]") && current) close(); });
  window.QMView = { pick: pick, open: open, close: close, refresh: refresh };
  // The Sub-Groups drawer (dashboard.js previewPlace) hands a chosen place here on the Public
  // timeline. Returns false elsewhere so dashboard.js keeps its own preview.
  window.QMPreviewPlace = function (tab, level, id, name) {
    if (tab !== "public") return false;
    return pick(level, id, name);
  };
  refresh();
  document.addEventListener("qm-lang", function () { renderList(); drawBar(); });
})();
