/**
 * elements-dashboard.js — Elemental Dashboard (Part 7): a location-level
 * selector over /api/global/elements' all_locations list, plus the
 * current + upcoming lunar timeline from /api/lunar/phase.
 */
(function () {
  "use strict";

  // Localization (plan Step 8): T(key, English, vars) reads the current language at call time;
  // cards and the lunar list redraw on "qm-lang". Area "explore"; zodiac words from "common".
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }
  function slug(s) { return String(s).toLowerCase().replace(/\s+/g, "_"); }
  function term(kind, name) { return name ? T("zodiac." + kind + "." + slug(name), name) : name; }
  function esc(s) { var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
  var lunarData = null;

  var levelSelect = document.getElementById("location-level");
  var cardsEl = document.getElementById("dashboard-cards");
  var emptyEl = document.getElementById("dashboard-empty");

  var allLocations = [];

  // Deep-link from the homepage scoreboard: ?level=zone&id=IND/CS&name=Central%20State --
  // pre-select that level and highlight+scroll to the matching card once rendered.
  var params = new URLSearchParams(location.search);
  var targetLevel = params.get("level");
  var targetId = params.get("id");
  var targetName = params.get("name");
  if (targetLevel) levelSelect.value = targetLevel;

  function renderCards(level) {
    var rows = allLocations.filter(function (r) { return r.location_type === level; });
    cardsEl.innerHTML = "";
    emptyEl.hidden = rows.length !== 0;

    rows.forEach(function (r) {
      var card = document.createElement("div");
      card.className = "el-card";
      var isTarget = targetLevel === level && targetId === r.location_id;
      if (isTarget) card.className += " el-card--target";

      var h3 = document.createElement("h3");
      h3.textContent = isTarget && targetName ? targetName
        : (level === "earth" ? T("explore.elements.opt_earth", "Earth") : r.location_id);
      var sub = document.createElement("p");
      sub.className = "el-card-sub";
      sub.textContent = r.total_users === 1 ? T("explore.elements.one_user", "{n} user registered", { n: N(1) })
        : T("explore.elements.users_registered", "{n} users registered", { n: N(r.total_users) });
      card.appendChild(h3);
      card.appendChild(sub);

      [
        ["fire", term("element", "Fire"), r.fire_count, r.fire_percentage],
        ["earth", term("element", "Earth"), r.earth_count, r.earth_percentage],
        ["air", term("element", "Air"), r.air_count, r.air_percentage],
        ["water", term("element", "Water"), r.water_count, r.water_percentage],
      ].forEach(function (row) {
        var div = document.createElement("div");
        div.className = "el-stat-row";
        div.innerHTML =
          '<span><span class="el-dot dot--' + row[0] + '"></span>' + esc(row[1]) + "</span>" +
          "<span>" + esc(N(row[2])) + (row[3] === null || row[3] === undefined ? "" : " (" + esc(N(row[3])) + "%)") + "</span>";  // no share for a hidden (<5) count
        card.appendChild(div);
      });

      cardsEl.appendChild(card);
    });
    var target = cardsEl.querySelector(".el-card--target");
    if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  levelSelect.addEventListener("change", function () { renderCards(levelSelect.value); });

  function loadElements() {
    fetch("/api/global/elements")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        allLocations = data.all_locations || [];
        renderCards(levelSelect.value);
      })
      .catch(function (err) { console.error("Failed to load elemental data", err); });
  }

  function loadLunar() {
    fetch("/api/lunar/phase")
      .then(function (r) { return r.json(); })
      .then(function (data) { lunarData = data; renderLunar(); })
      .catch(function (err) { console.error("Failed to load lunar data", err); });
  }

  // The server gives each event in UTC; show it in Indian time (the homepage clock's zone), 24-hour.
  function whenIst(e) {
    if (!e.date) return "";
    var fmt = function (d, o) { return window.QM && QM.i18n ? QM.i18n.fmtDate(d, o) : d.toDateString(); };
    if (!e.time) return window.QM && QM.i18n ? QM.i18n.fmtDate(e.date) : e.date;
    var d = new Date(e.date + "T" + (String(e.time).length === 5 ? e.time + ":00" : e.time) + "Z");
    if (isNaN(d.getTime())) return e.date + " " + e.time + " UTC";
    return fmt(d, { timeZone: "Asia/Kolkata" }) + ", " +
      fmt(d, { timeZone: "Asia/Kolkata", day: undefined, month: undefined, year: undefined, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) + " IST";
  }

  function renderLunar() {
    var data = lunarData;
    if (!data) return;
    var c = data.current;
    document.getElementById("lunar-current").textContent = T("explore.elements.current_phase", "Current phase: {phase} ({n}% illuminated)",
      { phase: term("moon_phase", c.phase_name), n: N(Math.round(c.illuminated_fraction * 100)) });

    var list = document.getElementById("lunar-upcoming");
    list.innerHTML = "";
    (data.upcoming || []).forEach(function (e) {
      var li = document.createElement("li");
      li.innerHTML =
        '<span class="le-type">' + esc(term("moon_phase", e.event_type)) + (e.zodiac_sign ? " · " + esc(term("sign", e.zodiac_sign)) : "") + "</span>" +
        '<span class="le-date">' + esc(whenIst(e)) + "</span>";
      list.appendChild(li);
    });
  }

  document.addEventListener("qm-lang", function () {
    if (allLocations.length) renderCards(levelSelect.value);
    renderLunar();
  });

  loadElements();
  loadLunar();
})();
