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

  var GENDER_LABELS = { male: "Male", female: "Female", both: "Third gender" };
  var NOUN = { india: "in India", subcontinent: "in the Sub-continent", continent: "in Asia", earth: "on Earth" };
  var SCOPE_FOR_VIEW = { india: "india", subcontinent: "subcontinent", asia: "continent", earth: "earth" };
  var requestNo = 0;

  function fmt(n) { return typeof n === "number" ? n.toLocaleString("en-US") : String(n); }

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
    var b = st.breakdown || {};
    select.value = st.scope;
    titleEl.textContent = st.label || "";
    totalEl.textContent = fmt(st.total_humans);
    totalLabelEl.textContent = "registered humans born " + (NOUN[st.scope] || "in " + st.label);
    emptyEl.hidden = st.total_humans !== 0;
    var gender = b.gender || {};
    renderRows(lists.gender, Object.keys(gender).map(function (g) { return [GENDER_LABELS[g] || g, gender[g]]; }));
    renderRows(lists.age, (b.age_bands || []).map(function (a) { return [a.label, a.count]; }));
    var el = b.elements || {}, sg = b.signs || {};
    renderRows(lists.element, Object.keys(el).map(function (k) { return [k, el[k]]; }));
    renderRows(lists.sign, Object.keys(sg).map(function (k) { return [k, sg[k]]; }));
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
        totalLabelEl.textContent = "Live numbers couldn't load just now. Please try again in a moment.";
      });
  }

  document.addEventListener("qm:hero-scope", function (e) {
    if (e.detail) { requestNo++; render(e.detail); }
  });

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
