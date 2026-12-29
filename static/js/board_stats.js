/**
 * board_stats.js — the Statistics sheet opened by a Collective Board's "Stats" button (and by the
 * side panel's click-through), redesigned 28 Dec 2026 (owner: "very poor design ... make it
 * comfortable to view").
 *
 * One sheet, three tabs:
 *   Overview  members, Qoins and Karma tiles; the village's road to 120 members; every place one
 *             level down with its members; Request to Join (filled by dashboard.js).
 *   People    women and men, the four age groups, the four elements (tattva) and the 12 signs.
 *             Hidden as a whole at 1-4 members, the same privacy rule as everywhere.
 *   Qoins     the group wallet's balance and its week-by-week transactions.
 *
 * Data comes from the same public endpoints as before (/api/location/stats, /api/earth/stats,
 * /api/wallet/balance, /api/karma/collective, /api/wallet/history): counts arrive already rounded
 * to 5 or as "<5" from the server and are shown exactly as sent.
 *
 * dashboard.js's openStatsModal() calls window.QMBoardStats.open(level, id, name) and then fills
 * the Request to Join block itself. Words are in area "board" (board.st.*).
 */
(function () {
  "use strict";

  var sheet = document.getElementById("qm-stats-modal");
  if (!sheet) return;

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : Number(n).toLocaleString("en-IN"); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function $(id) { return document.getElementById(id); }
  function getJSON(url) { return fetch(url).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || ""); return j; }); }); }

  function isSmall(v) { return v === "<5"; }
  function count(v) { return isSmall(v) ? "<5" : N(v || 0); }
  // A "<5" bar is drawn as 2 so it reads as "a little"; the number shown is always "<5".
  function size(v) { return isSmall(v) ? 2 : (typeof v === "number" ? v : 0); }

  var LEVEL_CHILD = { earth: "continent", continent: "country", country: "state", state: "district", district: "tehsil", tehsil: "village" };
  var VILLAGE_GOAL = 120;
  var ELEMENTS = ["Fire", "Earth", "Air", "Water"];
  // The owner-approved tattva colours (same as the dashboard and the homepage).
  var ELEMENT_COLOURS = { Fire: "#D2582A", Earth: "#C9A227", Air: "#A8D08D", Water: "#3D7FD1" };
  var SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
  var SIGN_ELEMENT = { Aries: "Fire", Leo: "Fire", Sagittarius: "Fire", Taurus: "Earth", Virgo: "Earth", Capricorn: "Earth",
    Gemini: "Air", Libra: "Air", Aquarius: "Air", Cancer: "Water", Scorpio: "Water", Pisces: "Water" };
  var AGE_KEY = { A1: "dash.age_short.balak", A2: "dash.age_short.yuvak", A3: "dash.age_short.varishth", A4: "dash.age_short.vridh" };
  var AGE_EN = { A1: "Balak", A2: "Yuvak", A3: "Varishth", A4: "Vridh" };

  function levelName(level) { return T("dash.level." + level, level.charAt(0).toUpperCase() + level.slice(1)); }
  function signName(s) { return T("zodiac.sign." + s.toLowerCase(), s); }
  function elementName(e) { return T("zodiac.element." + e.toLowerCase(), e); }
  function qoins(n) { return n === 1 || n === -1 ? T("board.st.one_qoin", "{n} Qoin", { n: N(n) }) : T("board.st.n_qoins", "{n} Qoins", { n: N(n) }); }

  // The place this sheet is showing, and what came back for it (kept so a language switch redraws).
  var cur = null, data = {}, loaded = {};

  // ---- tabs ----
  var tabs = Array.prototype.slice.call(sheet.querySelectorAll(".bsh-tab"));
  function showTab(name, focus) {
    tabs.forEach(function (t) {
      var on = t.getAttribute("data-tab") === name;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute("aria-controls")).hidden = !on;
      if (on && focus) t.focus();
    });
    $("bst-body").scrollTop = 0;
    if (name === "qoins") loadQoins();
  }
  tabs.forEach(function (t, i) {
    t.addEventListener("click", function () { showTab(t.getAttribute("data-tab")); });
    t.addEventListener("keydown", function (e) {
      var d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (document.dir === "rtl") d = -d;
      if (!d) return;
      e.preventDefault();
      showTab(tabs[(i + d + tabs.length) % tabs.length].getAttribute("data-tab"), true);
    });
  });

  // ---- drawing ----
  function card(cls, title, sub) {
    var c = el("section", "bsh-card" + (cls ? " " + cls : ""));
    if (title) {
      var h = el("div", "bsh-card-head");
      h.appendChild(el("h3", "bsh-card-title", title));
      if (sub) h.appendChild(el("span", "bsh-card-sub", sub));
      c.appendChild(h);
    }
    return c;
  }
  function bar(value, max, colour) {
    var b = el("span", "bst-bar"), f = el("i");
    f.style.width = (max ? Math.max(3, 100 * size(value) / max) : 0) + "%";
    if (colour) f.style.background = colour;
    b.appendChild(f);
    return b;
  }

  function drawHead() {
    $("bst-kicker").textContent = T("board.st.kicker", "Statistics") + " · " + levelName(cur.level);
    $("bst-title").textContent = cur.name || levelName(cur.level);
    var words = { overview: T("board.st.tab_overview", "Overview"), people: T("board.st.tab_people", "People"), qoins: T("board.st.tab_qoins", "Qoins") };
    tabs.forEach(function (t) { t.textContent = words[t.getAttribute("data-tab")] || t.getAttribute("data-en"); });
  }

  function tile(label, value, note) {
    var t = el("div", "bst-tile");
    t.appendChild(el("span", "bst-tile-label", label));
    t.appendChild(el("b", "bst-tile-n", value));
    if (note) t.appendChild(el("small", "bst-tile-note", note));
    return t;
  }

  function drawOverview() {
    var box = $("bst-overview-main");
    box.innerHTML = "";
    var s = data.stats || {}, w = data.wallet, k = data.karma;
    var tiles = el("div", "bst-tiles");
    tiles.appendChild(tile(T("board.st.members", "Members"), s.total_humans === undefined ? "…" : count(s.total_humans), T("board.st.members_note", "living here")));
    tiles.appendChild(tile(T("board.st.qoins", "Qoins"), w ? N(w.qoin_count || 0) : "…", T("board.st.qoins_note", "in the group wallet")));
    tiles.appendChild(tile(T("board.st.karma", "Karma"), k ? N(k.points || 0) : "…", T("board.st.karma_note", "earned together")));
    box.appendChild(tiles);

    if (cur.level === "village" && s.total_humans !== undefined) {
      var total = s.total_humans, known = typeof total === "number";
      var road = card("bst-road", T("board.st.road_title", "Road to the village council"));
      var line = el("p", "bst-road-line");
      line.appendChild(el("b", "", count(total)));
      line.appendChild(document.createTextNode(" " + T("board.st.road_of", "of {goal} members", { goal: N(VILLAGE_GOAL) })));
      if (known && total < VILLAGE_GOAL) line.appendChild(el("span", "bst-chip", T("board.st.road_to_go", "{n} to go", { n: N(VILLAGE_GOAL - total) })));
      road.appendChild(line);
      road.appendChild(bar(known ? Math.min(total, VILLAGE_GOAL) : total, VILLAGE_GOAL));
      road.appendChild(el("p", "bsh-note", known && total >= VILLAGE_GOAL
        ? T("board.st.road_reached", "Goal reached: the village council can open.")
        : T("board.st.road_note", "The village council opens at {goal} members, with at least 5 men and 5 women of each sign.", { goal: N(VILLAGE_GOAL) })));
      box.appendChild(road);
    }

    var kids = data.children;
    if (LEVEL_CHILD[cur.level] && cur.level !== "earth" && kids && kids.length) {
      var placesCard = card("bst-places", T("board.st.places_title", "Places in {place}", { place: cur.name || levelName(cur.level) }),
        T("board.st.places_sub", "{n} with members", { n: N(kids.length) }));
      var max = 0;
      kids.forEach(function (c) { if (size(c.count) > max) max = size(c.count); });
      var list = el("ol", "bst-places-list");
      kids.slice(0, 12).forEach(function (c) {
        var li = el("li", "bst-place");
        li.appendChild(el("span", "bst-place-name", c.name_local || c.name));
        li.appendChild(el("b", "bst-place-n", count(c.count)));
        li.appendChild(bar(c.count, max));
        list.appendChild(li);
      });
      placesCard.appendChild(list);
      if (kids.length > 12) placesCard.appendChild(el("p", "bsh-note", T("board.st.places_more", "and {n} more", { n: N(kids.length - 12) })));
      box.appendChild(placesCard);
    }

    var st = data.status;
    if (st) {
      var stCard = card("bst-status", T("board.st.status_title", "Statuses"), T("board.st.status_sub", "Numbers only. Statuses themselves are seen only by people who live here."));
      var grid = el("div", "bst-st-grid");
      [[T("board.st.status_open", "Open for voting now"), st.open_now],
       [cur.level === "village" ? T("board.st.status_posted_year", "Posted here in {year}", { year: String(st.year) }) : T("board.st.status_reached_year", "Reached here in {year}", { year: String(st.year) }), st.arrived_this_year],
       [T("board.st.status_top5_year", "Top 5 here in {year}", { year: String(st.year) }), st.top5_this_year],
       [T("board.st.status_frozen", "Kept in Freeze now"), st.frozen_now]].forEach(function (r) {
        var c = el("div", "bst-st-cell");
        c.appendChild(el("b", "bst-st-n", count(r[1])));
        c.appendChild(el("span", "bst-st-label", r[0]));
        grid.appendChild(c);
      });
      stCard.appendChild(grid);
      box.appendChild(stCard);
    }
  }

  function drawPeople() {
    var box = $("bst-people-main");
    box.innerHTML = "";
    var s = data.stats;
    if (!s) { box.appendChild(el("p", "bsh-note", T("board.st.loading", "Loading…"))); return; }
    var total = s.total_humans;
    if (!total || isSmall(total)) {
      var p = card("bst-private");
      p.appendChild(el("p", "bst-private-text", isSmall(total)
        ? T("board.st.fewer_than_5", "Fewer than 5 members live here. To protect them, the details stay hidden until there are 5 or more.")
        : T("board.st.no_one_yet", "No one has registered here yet.")));
      box.appendChild(p);
      return;
    }
    var grid = el("div", "bst-grid");

    // Women and men
    var g = s.gender || {}, f = g.female || 0, m = g.male || 0;
    var sex = card("bst-sex", T("board.st.women_men", "Women and men"));
    var split = el("div", "bst-split");
    var sf = el("i", "bst-split-f"), sm = el("i", "bst-split-m");
    var sum = size(f) + size(m) || 1;
    sf.style.flexGrow = size(f) / sum; sm.style.flexGrow = size(m) / sum;
    split.appendChild(sf); split.appendChild(sm);
    sex.appendChild(split);
    var legend = el("div", "bst-split-legend");
    [["f", T("board.st.women", "Women"), f], ["m", T("board.st.men", "Men"), m]].forEach(function (r) {
      var it = el("div", "bst-split-item bst-split-item-" + r[0]);
      it.appendChild(el("span", "bst-dot"));
      it.appendChild(el("span", "", r[1]));
      it.appendChild(el("b", "", count(r[2])));
      legend.appendChild(it);
    });
    sex.appendChild(legend);
    if (g.both && g.both !== 0) sex.appendChild(el("p", "bsh-note", T("board.st.third_gender", "Third gender: {n}", { n: count(g.both) })));
    grid.appendChild(sex);

    // Elements
    var els = card("bst-els", T("board.st.elements", "Elements"));
    var ewrap = el("div", "bst-el-grid"), emax = 0;
    ELEMENTS.forEach(function (e) { if (size((s.elements || {})[e]) > emax) emax = size((s.elements || {})[e]); });
    ELEMENTS.forEach(function (e) {
      var v = (s.elements || {})[e];
      var c = el("div", "bst-el bst-el-" + e.toLowerCase());
      var mark = el("span", "bst-tattva bst-tattva-" + e.toLowerCase()); mark.style.background = ELEMENT_COLOURS[e];
      c.appendChild(mark);
      c.appendChild(el("b", "bst-el-n", count(v)));
      c.appendChild(el("span", "bst-el-name", elementName(e)));
      c.appendChild(bar(v, emax, ELEMENT_COLOURS[e]));
      ewrap.appendChild(c);
    });
    els.appendChild(ewrap);
    grid.appendChild(els);

    // Age groups
    var ages = card("bst-ages", T("board.st.age_groups", "Age groups"));
    var bands = s.age_bands || [], amax = 0;
    bands.forEach(function (b) { if (size(b.count) > amax) amax = size(b.count); });
    bands.forEach(function (b) {
      var row = el("div", "bst-row");
      var lab = el("span", "bst-row-label");
      lab.appendChild(el("span", "", T(AGE_KEY[b.code] || "", AGE_EN[b.code] || b.label)));
      lab.appendChild(el("small", "", b.label));
      row.appendChild(lab);
      row.appendChild(bar(b.count, amax));
      row.appendChild(el("b", "bst-row-n", count(b.count)));
      ages.appendChild(row);
    });
    grid.appendChild(ages);

    // Signs
    var signs = card("bst-signs", T("board.st.signs", "Zodiac signs"));
    var sgrid = el("div", "bst-sign-grid"), smax = 0;
    SIGNS.forEach(function (z) { if (size((s.signs || {})[z]) > smax) smax = size((s.signs || {})[z]); });
    SIGNS.forEach(function (z) {
      var v = (s.signs || {})[z];
      var c = el("div", "bst-sign");
      var se = SIGN_ELEMENT[z], gl = el("span", "bst-sign-glyph bst-tattva bst-tattva-" + se.toLowerCase());
      gl.style.background = ELEMENT_COLOURS[se]; gl.title = elementName(se);
      c.appendChild(gl);
      c.appendChild(el("span", "bst-sign-name", signName(z)));
      c.appendChild(el("b", "bst-sign-n", count(v)));
      c.appendChild(bar(v, smax, ELEMENT_COLOURS[SIGN_ELEMENT[z]]));
      sgrid.appendChild(c);
    });
    signs.appendChild(sgrid);
    grid.appendChild(signs);

    box.appendChild(grid);
    box.appendChild(el("p", "bsh-note bst-round-note", T("board.st.round_note", "Counts are rounded to the nearest 5; under 5 shows as <5.")));
  }

  // Wallet reasons arrive as codes ("free_registration_location"); the known ones get words,
  // any other code is shown with its underscores turned into spaces.
  function reasonWords(code) {
    switch (code) {
      case "free_registration_location": return T("board.st.reason_new_member", "A new member joined");
      case "free_registration_referrer": return T("board.st.reason_referrer", "Brought in a new member");
      case "free_registration_self": return T("board.st.reason_joined", "Joined Qumanity");
      case "welcome_bonus": return T("board.st.reason_welcome", "Welcome Qoins");
      case "referral_volume_bonus": return T("board.st.reason_referral_bonus", "Referral bonus");
      case "supplier_amount": return T("board.st.reason_supplier", "Paid to a supplier");
    }
    return null;
  }
  function reasonText(code) {
    code = String(code || "");
    var m = /^case:(\d+)$/.exec(code);
    if (m) return T("board.st.reason_case", "Service request {n}", { n: m[1] });
    var known = reasonWords(code);
    if (known) return known;
    var words = code.replace(/[_:]+/g, " ").trim();
    return words.charAt(0).toUpperCase() + words.slice(1);
  }

  // The weekly wallet history, shared with the Q-Punch sheet's Wallet tab (board_qpunch.js).
  function drawHistory(box, h) {
    box.innerHTML = "";
    var head = el("div", "bwh-balance");
    head.appendChild(el("span", "", T("board.st.balance", "Balance")));
    head.appendChild(el("b", "", qoins(h.balance_qoins || 0)));
    box.appendChild(head);
    if (!h.is_council) box.appendChild(el("p", "bsh-note", T("board.st.last_3_months", "You see the last 3 months. The full history is for council members.")));
    else if (h.older_weeks_hidden) box.appendChild(el("p", "bsh-note", T("board.st.older_weeks", "{n} older weeks are kept for council members.", { n: N(h.older_weeks_hidden) })));
    var weeks = h.weeks || [];
    if (!weeks.length) { box.appendChild(el("p", "bsh-empty", T("board.st.no_tx", "No Qoins have come in or gone out yet."))); return; }
    var list = el("ol", "bwh-weeks");
    weeks.forEach(function (wk) {
      var li = el("li", "bwh-week");
      var wh = el("div", "bwh-week-head");
      wh.appendChild(el("span", "bwh-dates", shortDate(wk.start) + " – " + shortDate(wk.end)));
      wh.appendChild(el("b", "bwh-change " + (wk.change >= 0 ? "is-in" : "is-out"), (wk.change > 0 ? "+" : "") + qoins(wk.change)));
      li.appendChild(wh);
      var rows = el("ul", "bwh-rows");
      // Rows with the same reason, sign and day become one line ("A new member joined ×5").
      var groups = [];
      (wk.rows || []).forEach(function (r) {
        var day = String(r.at || "").slice(0, 10), last = groups[groups.length - 1];
        if (last && last.reason === r.reason && last.day === day && (last.amount >= 0) === (r.amount >= 0)) { last.amount += r.amount; last.n += 1; }
        else groups.push({ reason: r.reason, day: day, amount: r.amount, n: 1 });
      });
      groups.forEach(function (r) {
        var row = el("li", "bwh-row");
        row.appendChild(el("b", "bwh-amt " + (r.amount >= 0 ? "is-in" : "is-out"), (r.amount > 0 ? "+" : "") + N(r.amount)));
        var why = el("span", "bwh-reason", reasonText(r.reason));
        if (r.n > 1) why.appendChild(el("span", "bst-chip bwh-times", T("board.st.times", "×{n}", { n: N(r.n) })));
        row.appendChild(why);
        if (r.day) row.appendChild(el("small", "bwh-when", shortDate(r.day)));
        rows.appendChild(row);
      });
      li.appendChild(rows);
      list.appendChild(li);
    });
    box.appendChild(list);
  }
  function shortDate(iso) {
    var day = String(iso).slice(0, 10);
    if (window.QM && QM.i18n && QM.i18n.fmtDate) return QM.i18n.fmtDate(day, { month: "short", year: undefined });
    var d = new Date(day + "T00:00:00");
    return isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  }

  window.QMWalletHistory = { draw: drawHistory, qoins: qoins };

  function loadQoins() {
    if (!cur || loaded.qoins === cur.key) { if (data.history) drawHistory($("bst-qoins-main"), data.history); return; }
    loaded.qoins = cur.key;
    var key = cur.key, box = $("bst-qoins-main");
    box.innerHTML = ""; box.appendChild(el("p", "bsh-note", T("board.st.loading", "Loading…")));
    getJSON("/api/wallet/history/" + cur.level + "/" + encodeURIComponent(cur.id)).then(function (h) {
      if (!cur || cur.key !== key) return;
      data.history = h; drawHistory(box, h);
    }).catch(function () { if (cur && cur.key === key) { box.innerHTML = ""; box.appendChild(el("p", "bsh-empty", T("board.st.no_tx", "No Qoins have come in or gone out yet."))); } });
  }

  // Urdu reads right to left: mirror the whole sheet, like the site does for translated labels.
  function setDir() { var l = window.QM && QM.i18n ? QM.i18n.lang : "en"; sheet.setAttribute("dir", l === "ur" ? "rtl" : "ltr"); }
  function drawAll() { setDir(); if (!cur) return; drawHead(); drawOverview(); drawPeople(); if (data.history) drawHistory($("bst-qoins-main"), data.history); }

  function open(level, id, name) {
    cur = { level: level, id: id, name: name, key: level + ":" + id };
    data = {}; loaded = {};
    showTab("overview");
    drawAll();
    var key = cur.key, child = LEVEL_CHILD[level];
    var statsUrl = level === "earth" ? "/api/earth/stats"
      : "/api/location/stats/" + level + "/" + encodeURIComponent(id) + "?basis=present" + (child && level !== "earth" ? "&children=" + child : "");
    function done(field) { return function (v) { if (!cur || cur.key !== key) return; data[field] = v; if (field === "stats") data.children = v.children || null; drawOverview(); if (field === "stats") drawPeople(); }; }
    getJSON(statsUrl).then(done("stats")).catch(function () { done("stats")({ total_humans: 0 }); });
    getJSON("/api/wallet/balance/" + level + "/" + encodeURIComponent(id)).then(done("wallet")).catch(function () {});
    getJSON("/api/karma/collective/" + level + "/" + encodeURIComponent(id)).then(done("karma")).catch(function () {});
    getJSON("/api/status/stats/" + level + "/" + encodeURIComponent(id)).then(done("status")).catch(function () {});
    setTimeout(function () { var c = sheet.querySelector(".bsh-close"); if (c) c.focus(); }, 30);
  }

  document.addEventListener("qm-lang", drawAll);
  window.QMBoardStats = { open: open };
})();
