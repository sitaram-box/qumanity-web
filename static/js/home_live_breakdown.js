/**
 * home_live_breakdown.js -- the homepage's #live "Who is here, right now" panel (2026-12-02,
 * homepage redesign Step 3). Replaces the old globe + Sub-continent/Country tabs (earth.js).
 *
 * It shows the full gender / age / element / zodiac breakdown for whichever area the hero map is
 * showing. home_hero_map.js announces every change as a "qm:hero-scope" event carrying the
 * GET /api/home/stats payload, so this file never fetches the same numbers twice. Its own "Area"
 * dropdown calls window.QMHeroMap.show(), which moves the map and fires the event again, so the
 * two dropdowns can't disagree. If the hero map couldn't start (e.g. Leaflet failed to load),
 * it fetches /api/home/stats itself instead.
 *
 * Counts arrive already suppressed: anything from 1 to 4 is the string "<5". Those rows get a
 * thin stub bar and are left out of the percentages, never turned back into a number.
 */
(function () {
  "use strict";

  var panel = document.getElementById("hm-breakdown");
  var select = document.getElementById("hm-bd-scope");
  if (!panel || !select) return;

  var titleEl = document.getElementById("hm-bd-title");
  var totalEl = document.getElementById("hm-bd-total");
  var totalLabelEl = document.getElementById("hm-bd-total-label");
  var emptyEl = document.getElementById("hm-bd-empty");
  var lists = {
    gender: document.getElementById("hm-bd-gender"),
    age: document.getElementById("hm-bd-age"),
    element: document.getElementById("hm-bd-element"),
    sign: document.getElementById("hm-bd-sign"),
  };

  // Words come from the catalog: home.gender.*, home.bd.*, zodiac.element.*, zodiac.sign.* (the
  // keys built from a variable are listed in scripts/i18n_extract.py DYNAMIC_KEYS).
  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  var GENDER_LABELS = { male: "Male", female: "Female", both: "Third gender" };
  function genderLabel(g) { return GENDER_LABELS[g] ? T("home.gender." + g, GENDER_LABELS[g]) : g; }
  // Element and sign names arrive in English (elemental_core.ELEMENTS / ZODIAC_RANGES).
  function zodiacLabel(kind, name) { return T("zodiac." + kind + "." + String(name).toLowerCase(), name); }
  function totalLabel(scope, label) {
    if (scope === "india") return T("home.bd.total_india", "registered humans born in India");
    if (scope === "subcontinent") return T("home.bd.total_subcontinent", "registered humans born in the Sub-continent");
    if (scope === "continent") return T("home.bd.total_asia", "registered humans born in Asia");
    if (scope === "earth") return T("home.bd.total_earth", "registered humans born on Earth");
    return T("home.bd.total_in", "registered humans born in {place}", { place: label });
  }
  function scopeTitle(st) {
    var names = { india: T("home.hm_scope.india", "India"), subcontinent: T("home.map.scope_subcontinent", "Indian Sub-continent"),
      continent: T("home.map.scope_asia", "Asia"), earth: T("home.hm_scope.earth", "Earth") };
    return names[st.scope] || st.label || "";
  }
  var lastStats = null;
  var SCOPE_FOR_VIEW = { india: "india", subcontinent: "subcontinent", asia: "continent", earth: "earth" };
  var requestNo = 0;

  function fmt(n) {
    if (typeof n !== "number") return String(n);
    return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : n.toLocaleString("en-IN");
  }

  function renderRows(container, pairs) {
    container.textContent = "";
    var total = pairs.reduce(function (sum, p) { return sum + (typeof p[1] === "number" ? p[1] : 0); }, 0);
    pairs.forEach(function (pair) {
      var n = pair[1];
      var pct = typeof n === "number" && total > 0 ? Math.round((n / total) * 100) : 0;
      var row = document.createElement("div");
      row.className = "hm-bar";
      var label = document.createElement("span");
      label.className = "hm-bar-label";
      label.setAttribute("dir", "auto");
      label.textContent = pair[0];
      var track = document.createElement("div");
      track.className = "hm-bar-track";
      var fill = document.createElement("div");
      fill.className = "hm-bar-fill";
      fill.style.width = (n === "<5" ? 2 : pct) + "%";
      track.appendChild(fill);
      var value = document.createElement("span");
      value.className = "hm-bar-value";
      value.textContent = fmt(n);
      row.appendChild(label);
      row.appendChild(track);
      row.appendChild(value);
      container.appendChild(row);
    });
  }

  function render(st) {
    lastStats = st;
    var b = st.breakdown || {};
    select.value = st.scope;
    titleEl.textContent = scopeTitle(st);
    totalEl.textContent = fmt(st.total_humans);
    totalLabelEl.textContent = totalLabel(st.scope, st.label);
    emptyEl.hidden = st.total_humans !== 0;
    var gender = b.gender || {};
    renderRows(lists.gender, Object.keys(gender).map(function (g) { return [genderLabel(g), gender[g]]; }));
    renderRows(lists.age, (b.age_bands || []).map(function (a) { return [a.label, a.count]; }));
    var el = b.elements || {}, sg = b.signs || {};
    renderRows(lists.element, Object.keys(el).map(function (k) { return [zodiacLabel("element", k), el[k]]; }));
    renderRows(lists.sign, Object.keys(sg).map(function (k) { return [zodiacLabel("sign", k), sg[k]]; }));
    panel.removeAttribute("aria-busy");
  }

  // Fallback only: used when the hero map isn't running.
  function load(scope) {
    var mine = ++requestNo;
    panel.setAttribute("aria-busy", "true");
    fetch("/api/home/stats?scope=" + encodeURIComponent(scope))
      .then(function (res) { if (!res.ok) throw new Error(res.status); return res.json(); })
      .then(function (st) { if (mine === requestNo) render(st); })
      .catch(function () {
        if (mine !== requestNo) return;
        panel.removeAttribute("aria-busy");
        totalEl.textContent = "—";
        totalLabelEl.textContent = T("home.map.load_failed", "Live numbers couldn't load just now. Please try again in a moment.");
      });
  }

  document.addEventListener("qm:hero-scope", function (e) {
    if (e.detail) { requestNo++; render(e.detail); }
  });

  // A language switch redraws the last numbers in the new language. The hero map redraws itself
  // and fires qm:hero-scope again, so this only matters when the map isn't running.
  document.addEventListener("qm-lang", function () { if (lastStats && !window.QMHeroMap) render(lastStats); });

  select.addEventListener("change", function () {
    panel.setAttribute("aria-busy", "true");
    if (window.QMHeroMap) window.QMHeroMap.show(select.value);
    else load(select.value);
  });

  if (!window.QMHeroMap) {
    var view = null;
    try { view = new URL(window.location.href).searchParams.get("view"); } catch (e) { /* ignore */ }
    load(SCOPE_FOR_VIEW[view] || "india");
  }
})();
