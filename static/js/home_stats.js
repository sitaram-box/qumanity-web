/**
 * home_stats.js -- the Statistics panel over the homepage (UI/UX Phase 1 Step 2, owner D3;
 * redesigned 27 Dec 2026 after the owner's phone review: the old row of drop-downs ran off the
 * screen and did not match the homepage's ocean colours).
 *
 * Opens at /#stats (the Statistics icon is a plain link to it) and closes with ×, Escape or the
 * browser's Back button. It is the only place statistics live on the public site.
 *
 *   Levels: Earth > Continent > Country > Zone > State > District > Tehsil > Village.
 *   Place card: the path so far (wraps, every name taps back up to it), the place you are on in
 *           yellow with its level, an ↑ button one level up, the total and the count basis.
 *   Places: every place one level down (the same location lists the registration form uses) with
 *           its members, biggest first, places with no members yet after them; a find box for long
 *           lists; a tap goes down. This replaces the drop-downs and the old Ranking tab.
 *   Basis:  Birth place (default) or Where they live now. A birth place is recorded down to State
 *           only (account_core.validate_birth_location), so District and below always count where
 *           people live now; the note under the switch says so in words (a disabled button's
 *           tooltip never shows on a phone). The Places list below a State also counts where
 *           people live now, and says so.
 *   Numbers: GET /api/location/stats/<level>/<id>?basis=&children=1 -- every count from 1 to 4
 *           arrives as the string "<5" (5 and more already rounded to 5) and is never turned back
 *           into a number here.
 *   Map:    plain SVG drawn from the site's own GeoJSON files (no tiles, no map library).
 *   Phones and upright tablets show one part at a time (Numbers / Places / Map tabs); wider
 *   screens show all three.
 *
 * Every place name and count is written with textContent, never as HTML.
 */
(function () {
  "use strict";

  var dlg = document.getElementById("hm-stats");
  var openLink = document.getElementById("hm-stats-open");
  if (!dlg || typeof dlg.showModal !== "function") return;

  var LEVELS = ["earth", "continent", "country", "zone", "state", "district", "tehsil", "village"];
  var BELOW_BIRTH = { district: 1, tehsil: 1, village: 1 };   // birth place stops at State
  var INDIA = "O_AS_IND";
  var ZONE_ORDER = ["IND/CS", "IND/ES", "IND/NS", "IND/SS", "IND/WS"];
  var EL_COLOUR = { Fire: "#D2582A", Earth: "#C9A227", Air: "#A8D08D", Water: "#3D7FD1" };   // the tattva colours used site-wide (owner D2)
  var SIGN_EL = { Aries: "Fire", Leo: "Fire", Sagittarius: "Fire", Taurus: "Earth", Virgo: "Earth", Capricorn: "Earth",
    Gemini: "Air", Libra: "Air", Aquarius: "Air", Cancer: "Water", Scorpio: "Water", Pisces: "Water" };
  var SIGN_GLYPH = { Aries: "♈", Taurus: "♉", Gemini: "♊", Cancer: "♋", Leo: "♌", Virgo: "♍", Libra: "♎",
    Scorpio: "♏", Sagittarius: "♐", Capricorn: "♑", Aquarius: "♒", Pisces: "♓" };
  var SVGNS = "http://www.w3.org/2000/svg";
  var LIST_MAX = 250;       // rows drawn at once; the find box reaches the rest

  var path = {};            // level -> {id, name, name_local}
  var basis = "birth";
  var view = "bd";
  var requestNo = 0;
  var cache = {};
  var places = [];          // [{id, name, name_local, n}] for the Places list

  function $(id) { return document.getElementById(id); }
  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  function fmt(n) {
    if (typeof n !== "number") return n === "<5" ? "<5" : String(n === undefined || n === null ? "—" : n);
    return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : n.toLocaleString("en-IN");
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function placeName(p) { return (p && (p.name_local || p.name)) || ""; }
  function getJSON(url) {
    if (!cache[url]) {
      cache[url] = fetch(url, { credentials: "same-origin" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
      cache[url].catch(function () { delete cache[url]; });
    }
    return cache[url];
  }
  function levelLabel(level) {
    var names = {
      earth: T("home.stats.lv_earth", "Earth"), continent: T("home.stats.lv_continent", "Continent"),
      country: T("home.stats.lv_country", "Country"), zone: T("home.stats.lv_zone", "Zone"),
      state: T("home.stats.lv_state", "State"), district: T("home.stats.lv_district", "District"),
      tehsil: T("home.stats.lv_tehsil", "Tehsil"), village: T("home.stats.lv_village", "Village"),
    };
    return names[level] || level;
  }
  function levelPlural(level) {
    var names = {
      continent: T("home.stats.pl_continent", "continents"), country: T("home.stats.pl_country", "countries"),
      zone: T("home.stats.pl_zone", "zones"), state: T("home.stats.pl_state", "states"),
      district: T("home.stats.pl_district", "districts"), tehsil: T("home.stats.pl_tehsil", "tehsils"),
      village: T("home.stats.pl_village", "villages"),
    };
    return names[level] || level;
  }
  function current() {
    for (var i = LEVELS.length - 1; i >= 0; i--) if (path[LEVELS[i]]) return LEVELS[i];
    return "earth";
  }
  function hereName() { return placeName(path[current()]) || T("home.stats.lv_earth", "Earth"); }

  // ---- Place lists (no counts) ----
  function world() { return getJSON("/api/world-data"); }
  function sub() { return getJSON("/api/subcontinent"); }
  function districtsFile() { return getJSON("/api/subcontinent/districts"); }
  function subCountry(id) {
    return sub().then(function (d) { return (d.countries || []).filter(function (c) { return c.id === id; })[0] || null; });
  }
  function districtRecord(stateId, districtId) {
    return districtsFile().then(function (d) {
      var st = (d.states || {})[stateId];
      return st ? (st.districts || []).filter(function (x) { return x.id === districtId; })[0] || null : null;
    });
  }
  // Promise of [{id, name, name_local}] of the places at `level` under the chosen path, or null
  // when the level does not apply there (e.g. no zones outside the Sub-continent). A district whose
  // villages hang straight off it has no tehsil level: its Places list shows the villages.
  function optionsFor(level) {
    if (level === "continent") return world().then(function (w) { return w.continents || []; });
    if (level === "country") {
      if (!path.continent) return Promise.resolve(null);
      return world().then(function (w) {
        var c = (w.continents || []).filter(function (x) { return x.id === path.continent.id; })[0];
        return c ? c.countries || [] : [];
      });
    }
    if (level === "zone") {
      if (!path.country) return Promise.resolve(null);
      return subCountry(path.country.id).then(function (c) { return c ? c.zones || [] : null; });
    }
    if (level === "state") {
      if (!path.zone) return Promise.resolve(null);
      return subCountry(path.country.id).then(function (c) {
        var z = c && (c.zones || []).filter(function (x) { return x.id === path.zone.id; })[0];
        return z ? z.states || [] : [];
      });
    }
    if (level === "district") {
      if (!path.state) return Promise.resolve(null);
      return districtsFile().then(function (d) { var st = (d.states || {})[path.state.id]; return st ? st.districts || [] : []; });
    }
    if (level === "tehsil") {
      if (!path.district) return Promise.resolve(null);
      return districtRecord(path.state.id, path.district.id).then(function (dr) {
        if (!dr || dr.direct_villages) return null;
        return dr.tehsils || [];
      });
    }
    if (level === "village") {
      if (!path.district) return Promise.resolve(null);
      return districtRecord(path.state.id, path.district.id).then(function (dr) {
        var parent = dr && dr.direct_villages ? path.district.id : (path.tehsil && path.tehsil.id);
        if (!parent) return null;
        return getJSON("/api/india-villages/" + encodeURIComponent(parent)).then(function (v) { return v.villages || []; });
      });
    }
    return Promise.resolve(null);
  }
  // The level one step down from the current place, skipping Tehsil where a district has none.
  function nextLevel() {
    var cur = current();
    var lv = LEVELS[LEVELS.indexOf(cur) + 1];
    if (lv !== "tehsil") return Promise.resolve(lv || null);
    return optionsFor("tehsil").then(function (list) { return list === null ? "village" : "tehsil"; });
  }
  // A place picked from a map or a member-count row carries only the English name; fill in the
  // page language's name from the same list the Places use.
  function localizePath() {
    var jobs = LEVELS.slice(1).filter(function (lv) { return path[lv] && !path[lv].name_local; }).map(function (lv) {
      return optionsFor(lv).then(function (list) {
        var hit = (list || []).filter(function (x) { return path[lv] && x.id === path[lv].id; })[0];
        if (hit && hit.name_local) path[lv].name_local = hit.name_local;
      }).catch(function () {});
    });
    return Promise.all(jobs);
  }

  // ---- Place card ----
  function drawPlace() {
    var cur = current();
    var nav = $("hm-path");
    nav.textContent = "";
    var above = LEVELS.slice(0, LEVELS.indexOf(cur)).filter(function (lv) { return lv === "earth" || path[lv]; });
    above.forEach(function (lv, i) {
      if (i) nav.appendChild(el("span", "hs-crumb-sep", "›"));
      var b = el("button", "hs-crumb", lv === "earth" ? T("home.stats.lv_earth", "Earth") : placeName(path[lv]));
      b.type = "button";
      b.setAttribute("dir", "auto");
      b.setAttribute("aria-label", levelLabel(lv) + ": " + b.textContent);
      b.addEventListener("click", function () { goUpTo(lv); });
      nav.appendChild(b);
    });
    nav.hidden = !above.length;
    $("hs-here-level").textContent = cur === "earth" ? T("home.stats.whole_world", "The whole world") : levelLabel(cur);
    $("hs-here-name").textContent = hereName();
    var up = $("hs-up");
    up.hidden = cur === "earth";
    if (above.length) {
      var parent = above[above.length - 1];
      var pn = parent === "earth" ? T("home.stats.lv_earth", "Earth") : placeName(path[parent]);
      up.setAttribute("aria-label", T("home.stats.up", "Up one level, to {place}", { place: pn }));
      up.title = up.getAttribute("aria-label");
    }
  }
  $("hs-up").addEventListener("click", function () {
    var cur = current();
    var above = LEVELS.slice(0, LEVELS.indexOf(cur)).filter(function (lv) { return lv === "earth" || path[lv]; });
    if (above.length) goUpTo(above[above.length - 1]);
  });

  // Move to `level` = place p: keeps the levels above, clears the ones below.
  function go(level, p) {
    var i = LEVELS.indexOf(level);
    LEVELS.forEach(function (lv, j) { if (j > i) delete path[lv]; });
    if (p) path[level] = { id: p.id, name: p.name, name_local: p.name_local };
    refresh();
  }
  function goUpTo(level) {
    var i = LEVELS.indexOf(level);
    LEVELS.forEach(function (lv, j) { if (j > i) delete path[lv]; });
    refresh();
  }
  // From a map tap or a Places row: a child of the current place, known by id.
  function goChild(level, id, name, nameLocal) {
    if (level === "country" && !path.continent) {
      // On the Earth view a country tap also picks its continent.
      var cont = "O_" + id.split("_")[1];
      return world().then(function (w) {
        var c = (w.continents || []).filter(function (x) { return x.id === cont; })[0];
        if (c) path.continent = { id: c.id, name: c.name, name_local: c.name_local };
        go("country", { id: id, name: name, name_local: nameLocal });
      });
    }
    if (level === "state" && !path.zone) {
      return subCountry(path.country.id).then(function (c) {
        (c && c.zones || []).forEach(function (z) {
          (z.states || []).forEach(function (s) { if (s.id === id) path.zone = { id: z.id, name: z.name, name_local: z.name_local }; });
        });
        go("state", { id: id, name: name, name_local: nameLocal });
      });
    }
    go(level, { id: id, name: name, name_local: nameLocal });
    return Promise.resolve();
  }

  // ---- Basis ----
  function drawBasis() {
    var cur = current();
    var forced = BELOW_BIRTH[cur];
    var eff = forced ? "present" : basis;
    Array.prototype.forEach.call(dlg.querySelectorAll(".hs-seg-btn"), function (b) {
      var me = b.getAttribute("data-basis");
      b.setAttribute("aria-pressed", me === eff ? "true" : "false");
      b.disabled = !!(forced && me === "birth");
    });
    var note = $("hs-basis-note");
    note.hidden = !forced;
    note.textContent = forced ? T("home.stats.birth_to_state", "Birth place is recorded down to State, so this level counts where people live now.") : "";
    return eff;
  }
  Array.prototype.forEach.call(dlg.querySelectorAll(".hs-seg-btn"), function (b) {
    b.addEventListener("click", function () { if (!b.disabled) { basis = b.getAttribute("data-basis"); refresh(); } });
  });

  // ---- Numbers ----
  function bornOrLiving(eff, name) {
    return eff === "birth"
      ? T("home.stats.total_born", "registered humans born in {place}", { place: name })
      : T("home.stats.total_living", "registered humans living in {place}", { place: name });
  }
  function bars(container, rows) {
    container.textContent = "";
    var total = rows.reduce(function (s, r) { return s + (typeof r.n === "number" ? r.n : 0); }, 0);
    rows.forEach(function (r) {
      var row = el("div", "hs-bar");
      var ico = el("span", "hs-bar-ico");
      if (r.icon) ico.appendChild(r.icon);
      if (r.glyph) { ico.textContent = r.glyph + "︎"; ico.style.color = r.colour || ""; }
      row.appendChild(ico);
      var lab = el("span", "", r.label); lab.setAttribute("dir", "auto"); row.appendChild(lab);
      var track = el("span", "hs-bar-track"), fill = el("span", "hs-bar-fill");
      fill.style.width = (r.n === "<5" ? 2 : total > 0 && typeof r.n === "number" ? Math.round(100 * r.n / total) : 0) + "%";
      if (r.colour) fill.style.background = r.colour;
      track.appendChild(fill); row.appendChild(track);
      row.appendChild(el("span", "hs-bar-val", fmt(r.n)));
      container.appendChild(row);
    });
  }
  function tattva(e) {
    var svg = document.createElementNS(SVGNS, "svg");
    svg.setAttribute("viewBox", "0 0 14 14"); svg.setAttribute("aria-hidden", "true");
    var s;
    if (e === "Fire") { s = document.createElementNS(SVGNS, "path"); s.setAttribute("d", "M7 1.5L13 12.5H1z"); }
    else if (e === "Earth") { s = document.createElementNS(SVGNS, "rect"); s.setAttribute("x", "1.5"); s.setAttribute("y", "1.5"); s.setAttribute("width", "11"); s.setAttribute("height", "11"); }
    else if (e === "Water") { s = document.createElementNS(SVGNS, "path"); s.setAttribute("d", "M1.5 4.5a5.5 5.5 0 0 0 11 0a5.5 2.6 0 0 1-11 0z"); }
    else { s = document.createElementNS(SVGNS, "circle"); s.setAttribute("cx", "7"); s.setAttribute("cy", "7"); s.setAttribute("r", "5.5"); }
    s.setAttribute("fill", EL_COLOUR[e] || "#C9DAEA");
    svg.appendChild(s);
    return svg;
  }
  function elementLabel(e) {
    var names = { Fire: T("home.stats.el_fire", "Agni · Fire"), Earth: T("home.stats.el_earth", "Prithvi · Earth"),
      Air: T("home.stats.el_air", "Vayu · Air"), Water: T("home.stats.el_water", "Jala · Water") };
    return names[e] || e;
  }
  function genderLabel(g) {
    var names = { male: T("home.gender.male", "Male"), female: T("home.gender.female", "Female"), both: T("home.gender.both", "Third gender") };
    return names[g] || g;
  }
  var GENDER_GLYPH = { male: "♂", female: "♀", both: "⚥" };

  function renderStats(st, eff, name) {
    $("hm-total").textContent = fmt(st.total_humans);
    $("hm-total-label").textContent = bornOrLiving(eff, name);
    var msg = $("hm-stats-msg");
    msg.hidden = st.total_humans !== 0;
    msg.textContent = T("home.stats.none_yet", "No members here yet. Be the first: create your account.");
    var g = st.gender || {};
    bars($("hm-bd-gender"), ["male", "female", "both"].filter(function (k) { return k in g; }).map(function (k) {
      return { label: genderLabel(k), n: g[k], glyph: GENDER_GLYPH[k] };
    }));
    bars($("hm-bd-age"), (st.age_bands || []).map(function (a) { return { label: a.label, n: a.count }; }));
    var e = st.elements || {};
    bars($("hm-bd-element"), ["Fire", "Earth", "Air", "Water"].filter(function (k) { return k in e; }).map(function (k) {
      return { label: elementLabel(k), n: e[k], icon: tattva(k), colour: EL_COLOUR[k] };
    }));
    var s = st.signs || {};
    var ORDER = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
    bars($("hm-bd-sign"), ORDER.filter(function (k) { return k in s; }).map(function (k) {
      return { label: T("zodiac.sign." + k.toLowerCase(), k), n: s[k], glyph: SIGN_GLYPH[k], colour: EL_COLOUR[SIGN_EL[k]] };
    }));
  }

  // ---- Places one level down ----
  function weight(n) { return typeof n === "number" ? n : n === "<5" ? 2.5 : 0; }
  function normFind(s) {
    s = String(s || "").toLowerCase();
    if (s.normalize) s = s.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    return s.replace(/[\s.\-'’()]/g, "");
  }
  function renderPlaces(childLevel, list, kids, livingNote) {
    var cur = current();
    $("hs-places-title").textContent = childLevel
      ? T("home.stats.places_in", "All {places} of {place}", { places: levelPlural(childLevel), place: hereName() })
      : T("home.stats.places_none_title", "Places");
    var counts = {};
    (kids || []).forEach(function (k) { counts[k.id] = k.count; });
    places = (list || []).map(function (p) { return { id: p.id, name: p.name, name_local: p.name_local, n: counts[p.id] || 0 }; });
    // Members counted at a place that the list does not carry (an old or provisional id) still show.
    var known = {};
    places.forEach(function (p) { known[p.id] = 1; });
    (kids || []).forEach(function (k) { if (!known[k.id]) places.push({ id: k.id, name: k.name, n: k.count, extra: true }); });
    places.sort(function (a, b) { return weight(b.n) - weight(a.n) || placeName(a).localeCompare(placeName(b)); });
    var note = $("hs-places-note");
    note.hidden = !livingNote;
    note.textContent = livingNote ? T("home.stats.places_living", "Birth places stop at the state, so these counts are for where people live now.") : "";
    drawChips(childLevel);
    var input = $("hs-find-input");
    $("hs-find").hidden = places.length <= 8;
    input.value = "";
    drawList(childLevel);
    input.oninput = function () { drawList(childLevel); };
    if (!childLevel) {
      $("hm-rank-list").textContent = "";
      $("hm-rank-list").appendChild(el("li", "is-note", cur === "village"
        ? T("home.stats.places_village", "A village is the smallest place on Qumanity.")
        : T("home.stats.places_no_smaller", "No smaller places are listed for {place} yet.", { place: hereName() })));
    }
  }
  // "Go to": the biggest places one level down, right under the place's name, so the way down is
  // in sight at every level (owner 28 Dec 2026: from Earth there seemed to be no way to a continent).
  function drawChips(childLevel) {
    var CHIPS = window.matchMedia && window.matchMedia("(max-width: 600px)").matches ? 4 : 6;   // phones: one or two rows
    var box = $("hs-down"), row = $("hs-down-chips");
    row.textContent = "";
    box.hidden = !childLevel || !places.length;
    if (box.hidden) return;
    var withMembers = places.filter(function (p) { return weight(p.n) > 0; });
    var pick = (withMembers.length ? withMembers : places).slice(0, CHIPS);
    pick.forEach(function (p) {
      var b = el("button", "hs-chipgo");
      b.type = "button";
      b.setAttribute("data-chip", p.id);
      var nm = el("span", "", placeName(p)); nm.setAttribute("dir", "auto");
      b.appendChild(nm);
      if (weight(p.n) > 0) b.appendChild(el("b", "", fmt(p.n)));
      b.addEventListener("click", function () { goChild(childLevel, p.id, p.name, p.name_local); });
      row.appendChild(b);
    });
    if (places.length > pick.length) {
      var all = el("button", "hs-chipgo is-all", T("home.stats.see_all", "See all {n} {places}", { n: fmt(places.length), places: levelPlural(childLevel) }) + " ›");
      all.type = "button";
      all.addEventListener("click", showAllPlaces);
      row.appendChild(all);
    }
  }
  function showAllPlaces() {
    viewTo("rank");
    var card = $("hm-rank");
    var narrow = window.matchMedia && window.matchMedia("(max-width: 900px)").matches;
    var target = narrow ? dlg.querySelector(".hs-tabs") : card;
    if (target && target.scrollIntoView) target.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  function drawList(childLevel) {
    var ol = $("hm-rank-list");
    ol.textContent = "";
    if (!childLevel) return;
    var q = normFind($("hs-find-input").value);
    var hits = q ? places.filter(function (p) { return normFind(p.name).indexOf(q) !== -1 || normFind(p.name_local).indexOf(q) !== -1; }) : places;
    var top = places.reduce(function (m, p) { return Math.max(m, weight(p.n)); }, 0);
    hits.slice(0, LIST_MAX).forEach(function (p) {
      var li = el("li");
      var b = el("button", "hs-go");
      b.type = "button";
      b.setAttribute("data-place", p.id);
      var nm = el("span", "hs-go-name");
      nm.appendChild(el("span", "", placeName(p)));
      nm.firstChild.setAttribute("dir", "auto");
      if (weight(p.n) > 0 && top > 0) {
        var bar = el("span", "hs-go-bar");
        bar.style.width = Math.max(2, Math.round(100 * weight(p.n) / top)) + "%";
        nm.appendChild(bar);
      }
      b.appendChild(nm);
      b.appendChild(el("span", "hs-go-n" + (p.n === 0 ? " is-zero" : ""), fmt(p.n)));
      b.appendChild(el("span", "hs-go-arrow", "›"));
      b.setAttribute("aria-label", placeName(p) + ", " + T("home.stats.members_n", "{n} members", { n: fmt(p.n) }));
      b.addEventListener("click", function () { goChild(childLevel, p.id, p.name, p.name_local); });
      li.appendChild(b);
      ol.appendChild(li);
    });
    if (!hits.length) ol.appendChild(el("li", "is-note", q
      ? T("home.stats.find_none", "No place here matches “{q}”.", { q: $("hs-find-input").value })
      : T("home.stats.places_no_smaller", "No smaller places are listed for {place} yet.", { place: hereName() })));
    var more = $("hs-list-more");
    more.hidden = hits.length <= LIST_MAX;
    more.textContent = more.hidden ? "" : T("home.stats.list_more", "Showing {n} of {total}. Type a name to find the rest.", { n: fmt(LIST_MAX), total: fmt(hits.length) });
  }

  // ---- Search any place (owner 28 Dec 2026: "select and view the statistics easily and fast") ----
  // One list of every continent, country, zone, state, district and tehsil the site knows, each
  // with the chain of places above it, built once from the same three files the lists use.
  // A pick sets the whole path at once. Villages are reached from their tehsil's Places list.
  var index = null;
  function buildIndex() {
    if (index) return index;
    index = Promise.all([world(), sub(), districtsFile()]).then(function (r) {
      var out = [];
      var w = r[0], sc = r[1], df = r[2];
      var P = function (x) { return { id: x.id, name: x.name, name_local: x.name_local }; };
      var countryChain = {};
      (w.continents || []).forEach(function (c) {
        out.push({ level: "continent", p: P(c), chain: { continent: P(c) } });
        (c.countries || []).forEach(function (k) {
          var ch = { continent: P(c), country: P(k) };
          countryChain[k.id] = ch;
          out.push({ level: "country", p: P(k), chain: ch });
        });
      });
      var stateChain = {};
      (sc.countries || []).forEach(function (k) {
        var base = countryChain[k.id] || { continent: { id: "O_AS", name: "Asia" }, country: P(k) };
        (k.zones || []).forEach(function (z) {
          var zc = { continent: base.continent, country: base.country, zone: P(z) };
          out.push({ level: "zone", p: P(z), chain: zc });
          (z.states || []).forEach(function (st) {
            var stc = { continent: base.continent, country: base.country, zone: P(z), state: P(st) };
            stateChain[st.id] = stc;
            out.push({ level: "state", p: P(st), chain: stc });
          });
        });
      });
      Object.keys(df.states || {}).forEach(function (sid) {
        var stc = stateChain[sid];
        if (!stc) return;
        (df.states[sid].districts || []).forEach(function (d) {
          var dc = Object.assign({}, stc, { district: P(d) });
          out.push({ level: "district", p: P(d), chain: dc });
          (d.tehsils || []).forEach(function (t) {
            out.push({ level: "tehsil", p: P(t), chain: Object.assign({}, dc, { tehsil: P(t) }) });
          });
        });
      });
      out.forEach(function (e) { e.k1 = normFind(e.p.name); e.k2 = normFind(e.p.name_local); });
      return out;
    });
    index.catch(function () { index = null; });
    return index;
  }
  var RANK = { continent: 0, country: 1, zone: 2, state: 3, district: 4, tehsil: 5 };
  var jumpHits = [], jumpActive = -1;
  function jumpSearch() {
    var input = $("hs-jump-input"), list = $("hs-jump-list");
    var raw = input.value.trim(), q = normFind(raw);
    if (!q) { closeJump(); return; }
    buildIndex().then(function (all) {
      if (normFind(input.value.trim()) !== q) return;
      var hits = [];
      all.forEach(function (e) {
        var a = e.k1.indexOf(q), b = e.k2 ? e.k2.indexOf(q) : -1;
        if (a === -1 && b === -1) return;
        var start = a === 0 || b === 0;
        var exact = e.k1 === q || e.k2 === q;
        hits.push({ e: e, score: (exact ? 0 : start ? 10 : 20) + RANK[e.level] });
      });
      hits.sort(function (x, y) { return x.score - y.score || placeName(x.e.p).localeCompare(placeName(y.e.p)); });
      jumpHits = hits.slice(0, 12).map(function (h) { return h.e; });
      jumpActive = -1;
      list.textContent = "";
      jumpHits.forEach(function (e, i) {
        var li = el("li");
        li.setAttribute("role", "presentation");
        var b = el("button", "hs-jump-go");
        b.type = "button";
        b.setAttribute("role", "option");
        b.id = "hs-jump-opt-" + i;
        var nm = el("span", "", placeName(e.p)); nm.setAttribute("dir", "auto");
        b.appendChild(nm);
        var sm = el("small");
        sm.appendChild(el("b", "", levelLabel(e.level)));
        var up = LEVELS.slice(1, LEVELS.indexOf(e.level)).filter(function (lv) { return e.chain[lv] && lv !== "zone"; })
          .reverse().map(function (lv) { return placeName(e.chain[lv]); });
        if (up.length) sm.appendChild(document.createTextNode(" · " + up.join(" · ")));
        b.appendChild(sm);
        b.addEventListener("click", function () { jumpTo(e); });
        li.appendChild(b);
        list.appendChild(li);
      });
      if (!jumpHits.length) list.appendChild(el("li", "is-note", T("home.stats.search_none", "No place matches “{q}”. Try another spelling.", { q: raw })));
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }).catch(function () {});
  }
  function closeJump() {
    $("hs-jump-list").hidden = true;
    $("hs-jump-list").textContent = "";
    $("hs-jump-input").setAttribute("aria-expanded", "false");
    $("hs-jump-input").removeAttribute("aria-activedescendant");
    jumpHits = []; jumpActive = -1;
  }
  function jumpTo(e) {
    path = {};
    LEVELS.slice(1).forEach(function (lv) { if (e.chain[lv]) path[lv] = Object.assign({}, e.chain[lv]); });
    $("hs-jump-input").value = "";
    closeJump();
    refresh();
    if (dlg.scrollTo) dlg.scrollTo({ top: 0, behavior: "smooth" });
  }
  function moveActive(d) {
    if (!jumpHits.length) return;
    jumpActive = (jumpActive + d + jumpHits.length) % jumpHits.length;
    Array.prototype.forEach.call($("hs-jump-list").querySelectorAll(".hs-jump-go"), function (b, i) {
      b.classList.toggle("is-active", i === jumpActive);
      if (i === jumpActive) { $("hs-jump-input").setAttribute("aria-activedescendant", b.id); b.scrollIntoView({ block: "nearest" }); }
    });
  }
  (function () {
    var input = $("hs-jump-input"), timer = null;
    input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(jumpSearch, 120); });
    input.addEventListener("focus", function () { buildIndex(); });
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown") { ev.preventDefault(); moveActive(1); }
      else if (ev.key === "ArrowUp") { ev.preventDefault(); moveActive(-1); }
      else if (ev.key === "Enter") {
        ev.preventDefault();
        var e = jumpHits[jumpActive >= 0 ? jumpActive : 0];
        if (e) jumpTo(e);
      } else if (ev.key === "Escape" && !$("hs-jump-list").hidden) { ev.preventDefault(); ev.stopPropagation(); closeJump(); }
    });
    document.addEventListener("click", function (ev) { if (!$("hs-jump").contains(ev.target)) closeJump(); });
  })();

  // ---- Tabs (phones and upright tablets) ----
  function viewTo(which) {
    view = which;
    dlg.setAttribute("data-view", which);
    [["hm-tab-bd", "bd"], ["hm-tab-rank", "rank"], ["hs-tab-map", "map"]].forEach(function (t) {
      $(t[0]).setAttribute("aria-selected", t[1] === which ? "true" : "false");
    });
  }
  $("hm-tab-bd").addEventListener("click", function () { viewTo("bd"); });
  $("hm-tab-rank").addEventListener("click", function () { viewTo("rank"); });
  $("hs-tab-map").addEventListener("click", function () { viewTo("map"); });

  // ---- Map (plain SVG) ----
  var W = 600;
  function rings(geom) {
    if (!geom) return [];
    if (geom.type === "Polygon") return geom.coordinates;
    if (geom.type === "MultiPolygon") return [].concat.apply([], geom.coordinates);
    return [];
  }
  // Equirectangular, squashed by cos(middle latitude), fitted into the square with a margin.
  // wrap (Asia, owner 28 Dec 2026): Russia's far east crosses the 180° line, so its few points
  // at -170° stretched the Asia map across the whole Earth and left Asia a small patch. With wrap,
  // longitudes west of -30° are counted east of 180° instead, so Asia stays in one piece.
  function projector(features, focus, wrap) {
    var minX = 999, maxX = -999, minY = 999, maxY = -999;
    var lon = wrap ? function (x) { return x < -30 ? x + 360 : x; } : function (x) { return x; };
    (focus || features).forEach(function (f) {
      rings(f.geometry).forEach(function (r) {
        r.forEach(function (pt) {
          var x = lon(pt[0]);
          if (x < minX) minX = x; if (x > maxX) maxX = x;
          if (pt[1] < minY) minY = pt[1]; if (pt[1] > maxY) maxY = pt[1];
        });
      });
    });
    if (minX > maxX) { minX = -180; maxX = 180; minY = -60; maxY = 80; }
    var k = Math.cos(((minY + maxY) / 2) * Math.PI / 180);
    var w = (maxX - minX) * k || 1, h = (maxY - minY) || 1;
    var pad = 18, s = (W - 2 * pad) / Math.max(w, h);
    var ox = (W - w * s) / 2, oy = (W - h * s) / 2;
    return function (pt) { return [ox + (lon(pt[0]) - minX) * k * s, oy + (maxY - pt[1]) * s]; };
  }
  function pathD(geom, P) {
    return rings(geom).map(function (r) {
      return r.map(function (pt, i) { var q = P(pt); return (i ? "L" : "M") + q[0].toFixed(1) + " " + q[1].toFixed(1); }).join("") + "Z";
    }).join("");
  }
  function drawMap(features, opts) {
    var svg = $("hm-map");
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var P = projector(features, opts.focus, opts.wrap);
    features.forEach(function (f) {
      var d = pathD(f.geometry, P);
      if (!d) return;
      var p = document.createElementNS(SVGNS, "path");
      p.setAttribute("d", d);
      p.setAttribute("class", "f " + (opts.cls ? opts.cls(f) : ""));
      var t = document.createElementNS(SVGNS, "title");
      t.textContent = opts.name ? opts.name(f) : (f.properties.name || "");
      p.appendChild(t);
      if (opts.onClick && opts.clickable && opts.clickable(f)) {
        p.classList.add("go");
        p.setAttribute("tabindex", "0");
        p.setAttribute("role", "button");
        p.addEventListener("click", function () { opts.onClick(f); });
        p.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); opts.onClick(f); } });
      }
      svg.appendChild(p);
    });
    (opts.after || []).forEach(function (f) {
      var p = document.createElementNS(SVGNS, "path");
      p.setAttribute("d", pathD(f.geometry, P));
      p.setAttribute("class", "f edge");
      svg.appendChild(p);
    });
    svg.setAttribute("aria-label", opts.label || "");
    $("hm-map-cap").textContent = opts.caption || "";
  }
  function geo(name) { return getJSON("/static/data/" + name); }
  function norm(s) { return String(s || "").toLowerCase().replace(/[^a-z]/g, ""); }

  function renderMap() {
    var cur = current();
    var here = placeName(path[cur]) || T("home.stats.lv_earth", "Earth");
    var tapHint = T("home.stats.map_tap", "{place} highlighted · tap a place to go down a level", { place: here });
    var india = path.country && path.country.id === INDIA;
    var inSub = path.country && /^O_AS_(IND|NPL|BTN|BGD|MMR|LKA|PAK|BLC|AFG|MDV)$/.test(path.country.id);
    if (cur === "earth" || cur === "continent" || (cur === "country" && !inSub)) {
      // World view: the whole Earth, one continent, or one country outside India.
      return geo("world_borders.geojson").then(function (d) {
        var feats = d.features;
        var cont = path.continent ? path.continent.id.split("_")[1] : null;
        if (cur === "continent") feats = feats.filter(function (f) { return f.properties.qm_continent_code === cont; });
        var focus = cur === "country" ? feats.filter(function (f) { return f.properties.qm_country_id === path.country.id; }) : null;
        if (cur === "country" && focus && !focus.length) focus = null;
        // Asia: frame the lived-in part (Turkey to Japan, Indonesia to Kazakhstan) so India and
        // its neighbours are large and clear; Russia's empty north and far east run off the edge.
        var asiaBox = cont === "AS" && cur === "continent" ? [{ geometry: { type: "Polygon", coordinates: [[[26, -11], [146, -11], [146, 56], [26, 56], [26, -11]]] } }] : null;
        if (cur === "country") feats = feats.filter(function (f) { return f.properties.qm_continent_code === cont; });
        drawMap(feats, {
          focus: focus && focus.length ? focus : asiaBox,
          wrap: cont === "AS" || cont === "OC",
          cls: function (f) {
            if (path.country && f.properties.qm_country_id === path.country.id) return "on";
            if (cur === "earth") return "z" + ("ASEUAFNASAOCAN".indexOf(f.properties.qm_continent_code) / 2 % 5);
            return "z1";
          },
          clickable: function (f) { return cur !== "country" || f.properties.qm_country_id !== path.country.id; },
          onClick: function (f) { goChild("country", f.properties.qm_country_id, f.properties.name); },
          label: T("home.stats.map_aria", "Map of {place}", { place: here }),
          caption: cur === "country" ? T("home.stats.map_no_detail", "{place} highlighted · no state map yet for this country", { place: here }) : tapHint,
        });
      });
    }
    if (india && (cur === "country" || cur === "zone")) {
      return geo("india_states.geojson").then(function (d) {
        drawMap(d.features, {
          cls: function (f) {
            var z = f.properties.qm_zone_id;
            if (cur === "zone") return z === path.zone.id ? "z4" : "dim";
            return "z" + Math.max(0, ZONE_ORDER.indexOf(z));
          },
          clickable: function () { return true; },
          onClick: function (f) { goChild("state", f.properties.qm_state_id, f.properties.name); },
          label: T("home.stats.map_aria", "Map of {place}", { place: here }), caption: tapHint,
        });
      });
    }
    // State and below: India's states with the chosen one in ink outline, zoomed to it, and its
    // districts (2011 census shapes; matched to our districts by name, so a few may not tap).
    if (india && path.state) {
      return Promise.all([geo("india_states.geojson"), getJSON("/api/india/state-districts/" + encodeURIComponent(path.state.id)).catch(function () { return { features: [] }; }),
        optionsFor("district")]).then(function (r) {
        var stateF = r[0].features.filter(function (f) { return f.properties.qm_state_id === path.state.id; });
        var dists = (r[1].features || []).filter(function (f) { return f.properties && f.properties.district; });
        var list = r[2] || [];
        var byName = {};
        list.forEach(function (x) { byName[norm(x.name)] = x; });
        var chosen = path.district ? norm(path.district.name) : null;
        var others = r[0].features.filter(function (f) { return f.properties.qm_state_id !== path.state.id; });
        drawMap(others.concat(dists.length ? dists : stateF), {
          focus: stateF.length ? stateF : null,
          cls: function (f) {
            if (!f.properties.district) return f.properties.qm_state_id === path.state.id ? "z2" : "dim";
            return chosen && norm(f.properties.district) === chosen ? "on" : "z1";
          },
          name: function (f) { return f.properties.district || f.properties.name; },
          clickable: function (f) { return !!(f.properties.district && byName[norm(f.properties.district)]); },
          onClick: function (f) { var x = byName[norm(f.properties.district)]; if (x) go("district", x); },
          after: stateF,
          label: T("home.stats.map_aria", "Map of {place}", { place: here }),
          caption: path.district ? T("home.stats.map_district", "{place}: the map stops at the district; the Places list goes on to tehsils and villages", { place: placeName(path.district) }) : tapHint,
        });
      });
    }
    // Outside India below country level: the Sub-continent outline with the country in ink.
    return geo("subcontinent_countries.geojson").then(function (d) {
      var focus = d.features.filter(function (f) { return path.country && f.properties.qm_country_id === path.country.id; });
      drawMap(d.features, {
        focus: focus.length ? focus : null,
        cls: function (f) { return path.country && f.properties.qm_country_id === path.country.id ? "on" : "dim"; },
        label: T("home.stats.map_aria", "Map of {place}", { place: here }),
        caption: T("home.stats.map_no_detail", "{place} highlighted · no state map yet for this country", { place: here }),
      });
    });
  }

  // ---- Refresh everything for the current path and basis ----
  function refresh() {
    var mine = ++requestNo;
    var cur = current();
    var eff = drawBasis();
    drawPlace();
    // The map caption and the place card wait for the page language's names.
    var named = localizePath();
    named.then(function () {
      if (mine !== requestNo) return;
      drawPlace();
      return renderMap();
    }).catch(function () { $("hm-map-cap").textContent = T("home.stats.map_failed", "The map couldn't load just now."); });
    var id = cur === "earth" ? "earth" : path[cur].id;
    var statsUrl = function (b) { return "/api/location/stats/" + cur + "/" + encodeURIComponent(id) + "?basis=" + b + "&children=1"; };
    $("hm-bd").setAttribute("aria-busy", "true");
    $("hm-rank").setAttribute("aria-busy", "true");
    var stats = getJSON(statsUrl(eff));
    Promise.all([stats, named]).then(function (r) { if (mine === requestNo) renderStats(r[0], eff, hereName()); })
      .catch(function () {
        if (mine !== requestNo) return;
        $("hm-total").textContent = "—";
        $("hm-total-label").textContent = T("home.map.load_failed", "Live numbers couldn't load just now. Please try again in a moment.");
      })
      .then(function () { if (mine === requestNo) $("hm-bd").removeAttribute("aria-busy"); });
    // Places: birth places stop at State, so counts for districts and below always come from
    // where people live now (one more request only when the basis is Birth place at a State).
    Promise.all([nextLevel(), named]).then(function (r0) {
      var childLevel = r0[0];
      if (!childLevel) return [childLevel, null, [], false];
      var living = eff === "birth" && BELOW_BIRTH[childLevel];
      return Promise.all([optionsFor(childLevel), (living ? getJSON(statsUrl("present")) : stats).catch(function () { return {}; })])
        .then(function (r) { return [childLevel, r[0], (r[1] && r[1].children) || [], living]; });
    }).then(function (r) {
      if (mine !== requestNo) return;
      renderPlaces(r[0], r[1], r[2], r[3]);
    }).catch(function () {
      if (mine === requestNo) renderPlaces(null, [], [], false);
    }).then(function () { if (mine === requestNo) $("hm-rank").removeAttribute("aria-busy"); });
  }

  // ---- Opening and closing (/#stats) ----
  var started = false;
  var pushedByUs = false;
  function show() {
    if (dlg.open) return;
    if (!started) {
      started = true;
      // First view: India by birth place, as the old homepage showed.
      path = { continent: { id: "O_AS", name: "Asia" }, country: { id: INDIA, name: "India" } };
      refresh();
    }
    dlg.showModal();
    // Focus the panel itself, not the × (a ring on the × at every opening looks like a fault).
    try { dlg.focus({ preventScroll: true }); } catch (e) { dlg.focus(); }
    dlg.scrollTop = 0;
  }
  function hide() { if (dlg.open) dlg.close(); }
  function syncToHash() { if (location.hash === "#stats") show(); else hide(); }
  if (openLink) openLink.addEventListener("click", function (e) {
    e.preventDefault();
    if (location.hash !== "#stats") { history.pushState(null, "", "#stats"); pushedByUs = true; }
    show();
  });
  function closeByUser() {
    if (location.hash === "#stats") {
      if (pushedByUs) { pushedByUs = false; history.back(); return; }
      history.replaceState(null, "", location.pathname + location.search);
    }
    hide();
  }
  $("hm-stats-close").addEventListener("click", closeByUser);
  dlg.addEventListener("cancel", function (e) { e.preventDefault(); closeByUser(); });
  window.addEventListener("hashchange", syncToHash);
  window.addEventListener("popstate", syncToHash);
  // A new language: place names come again in that language.
  document.addEventListener("qm-lang", function () {
    if (!started) return;
    cache = {};
    index = null;
    LEVELS.forEach(function (lv) { if (path[lv]) delete path[lv].name_local; });
    refresh();
  });
  syncToHash();
})();
