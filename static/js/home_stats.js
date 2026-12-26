/**
 * home_stats.js -- the Statistics panel over the homepage (UI/UX Phase 1 Step 2, owner D3).
 *
 * Opens at /#stats (the Statistics icon is a plain link to it) and closes with ×, Escape or the
 * browser's Back button. It is the only place statistics live on the public site.
 *
 *   Path:   Earth > Continent > Country > Zone > State > District > Tehsil > Village. Each step is a
 *           drop-down of the places under the step before it (the same location data the
 *           registration form uses), the current step is solid ink, steps not chosen are dashed.
 *   Basis:  Birth place (default) or Where they live now. A birth place is recorded down to State
 *           only (account_core.validate_birth_location), so District and below always count where
 *           people live now, and the switch says so.
 *   Numbers: GET /api/location/stats/<level>/<id>?basis=&children=1 -- every count from 1 to 4
 *           arrives as the string "<5" and is never turned back into a number here.
 *   Map:    plain SVG drawn from the site's own GeoJSON files (no tiles, no map library): the world,
 *           India's states in five greys by zone, and a state's districts. Tapping a country, state
 *           or district goes down a level.
 *   Ranking: the places one level down, biggest first (replaces the old India Scoreboard).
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
  var EL_COLOUR = { Fire: "#D2582A", Earth: "#C9A227", Air: "#4C78A8", Water: "#7E95A8" };
  var SIGN_EL = { Aries: "Fire", Leo: "Fire", Sagittarius: "Fire", Taurus: "Earth", Virgo: "Earth", Capricorn: "Earth",
    Gemini: "Air", Libra: "Air", Aquarius: "Air", Cancer: "Water", Scorpio: "Water", Pisces: "Water" };
  var SIGN_GLYPH = { Aries: "♈", Taurus: "♉", Gemini: "♊", Cancer: "♋", Leo: "♌", Virgo: "♍", Libra: "♎",
    Scorpio: "♏", Sagittarius: "♐", Capricorn: "♑", Aquarius: "♒", Pisces: "♓" };
  var SVGNS = "http://www.w3.org/2000/svg";

  var path = {};            // level -> {id, name}
  var basis = "birth";
  var tab = "bd";
  var requestNo = 0;
  var lastStats = null;
  var cache = {};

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

  // ---- Place lists for the drop-downs (no counts) ----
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
  // Promise of [{id, name, name_local}] for the drop-down at `level`, or null when the level does
  // not apply to the chosen place (e.g. no zones outside the Sub-continent).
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
        if (!dr || dr.direct_villages) return null;   // villages hang straight off this district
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

  // ---- Path chips ----
  function drawPath() {
    var nav = $("hm-path");
    nav.textContent = "";
    var cur = current();
    // On a phone the path scrolls sideways: keep the chosen place in sight.
    setTimeout(function () {
      var c = nav.querySelector(".hm-chip.is-current");
      if (c && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = Math.max(0, c.offsetLeft - nav.offsetLeft - 24);
    }, 0);
    LEVELS.forEach(function (level, i) {
      if (i) nav.appendChild(el("span", "hm-path-sep", "›"));
      var chip = el("span", "hm-chip");
      chip.appendChild(el("span", "hm-chip-k", levelLabel(level)));
      nav.appendChild(chip);
      if (level === "earth") {
        var b = el("button", "", T("home.stats.lv_earth", "Earth"));
        b.type = "button";
        b.addEventListener("click", function () { go("earth", null); });
        chip.appendChild(b);
        chip.classList.add("is-static");
        if (cur === "earth") chip.classList.add("is-current");
        return;
      }
      var sel = el("select");
      sel.setAttribute("aria-label", levelLabel(level));
      chip.appendChild(sel);
      if (path[level]) {
        var o = el("option", "", placeName(path[level])); o.value = path[level].id; sel.appendChild(o);
        if (level === cur) chip.classList.add("is-current");
      } else {
        sel.appendChild(el("option", "", "—"));
        chip.classList.add("is-off");
        sel.disabled = true;
      }
      optionsFor(level).then(function (list) {
        if (!list) { if (!path[level]) { chip.classList.add("is-off"); sel.disabled = true; } return; }
        if (!list.length && !path[level]) return;
        var chosen = path[level] ? path[level].id : "";
        sel.textContent = "";
        if (!chosen) {
          var ph = el("option", "", T("home.stats.choose", "Choose")); ph.value = ""; sel.appendChild(ph);
          chip.classList.remove("is-off"); chip.classList.add("is-empty");
        }
        list.forEach(function (p) {
          var o = el("option", "", placeName(p)); o.value = p.id;
          if (p.id === chosen) o.selected = true;
          sel.appendChild(o);
        });
        sel.disabled = false;
        sel.onchange = function () {
          var p = list.filter(function (x) { return x.id === sel.value; })[0];
          if (p) go(level, p);
        };
      }).catch(function () { /* the chip just stays as it is */ });
    });
  }

  // Move to `level` = place p (null for Earth): keeps the levels above, clears the ones below.
  function go(level, p) {
    var i = LEVELS.indexOf(level);
    LEVELS.forEach(function (lv, j) { if (j > i) delete path[lv]; });
    if (p) path[level] = { id: p.id, name: p.name, name_local: p.name_local };
    refresh();
  }
  // From a map tap or a ranking row: a child of the current place, known by id.
  function goChild(level, id, name) {
    if (level === "country") {
      // On the Earth view a country tap also picks its continent.
      var cont = "O_" + id.split("_")[1];
      return world().then(function (w) {
        var c = (w.continents || []).filter(function (x) { return x.id === cont; })[0];
        if (c) path.continent = { id: c.id, name: c.name, name_local: c.name_local };
        go("country", { id: id, name: name });
      });
    }
    if (level === "state" && !path.zone) {
      return subCountry(path.country.id).then(function (c) {
        (c && c.zones || []).forEach(function (z) {
          (z.states || []).forEach(function (s) { if (s.id === id) path.zone = { id: z.id, name: z.name, name_local: z.name_local }; });
        });
        go("state", { id: id, name: name });
      });
    }
    go(level, { id: id, name: name });
    return Promise.resolve();
  }

  // ---- Basis ----
  function drawBasis() {
    var forced = BELOW_BIRTH[current()];
    var eff = forced ? "present" : basis;
    Array.prototype.forEach.call(dlg.querySelectorAll(".hm-seg-btn"), function (b) {
      var me = b.getAttribute("data-basis");
      b.setAttribute("aria-pressed", me === eff ? "true" : "false");
      b.disabled = !!(forced && me === "birth");
      if (b.disabled) b.title = T("home.stats.birth_to_state", "Birth place is recorded down to State, so this level counts where people live now.");
      else b.removeAttribute("title");
    });
    return eff;
  }
  Array.prototype.forEach.call(dlg.querySelectorAll(".hm-seg-btn"), function (b) {
    b.addEventListener("click", function () { basis = b.getAttribute("data-basis"); refresh(); });
  });

  // ---- Numbers ----
  function bornOrLiving(eff, name) {
    return eff === "birth"
      ? T("home.stats.total_born", "registered humans born in {place}", { place: name })
      : T("home.stats.total_living", "registered humans living in {place}", { place: name });
  }
  function bars(container, rows, opts) {
    container.textContent = "";
    var total = rows.reduce(function (s, r) { return s + (typeof r.n === "number" ? r.n : 0); }, 0);
    rows.forEach(function (r) {
      var row = el("div", "hm-bar");
      var ico = el("span", "hm-bar-ico");
      if (r.icon) ico.appendChild(r.icon);
      if (r.glyph) { ico.textContent = r.glyph + "︎"; ico.style.color = r.colour || ""; }
      row.appendChild(ico);
      var lab = el("span", "", r.label); lab.setAttribute("dir", "auto"); row.appendChild(lab);
      var track = el("span", "hm-bar-track"), fill = el("span", "hm-bar-fill");
      fill.style.display = "block";
      fill.style.width = (r.n === "<5" ? 2 : total > 0 && typeof r.n === "number" ? Math.round(100 * r.n / total) : 0) + "%";
      track.appendChild(fill); row.appendChild(track);
      row.appendChild(el("span", "hm-bar-val", fmt(r.n)));
      container.appendChild(row);
      if (opts && opts.compact) row.classList.add("is-compact");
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
    s.setAttribute("fill", EL_COLOUR[e] || "#8C8C8C");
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
    lastStats = { st: st, eff: eff, name: name };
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
    bars($("hm-bd-element"), ["Fire", "Earth", "Air", "Water"].filter(function (k) { return k in e; }).map(function (k) { return { label: elementLabel(k), n: e[k], icon: tattva(k) }; }));
    var s = st.signs || {};
    var ORDER = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
    bars($("hm-bd-sign"), ORDER.filter(function (k) { return k in s; }).map(function (k) {
      return { label: T("zodiac.sign." + k.toLowerCase(), k), n: s[k], glyph: SIGN_GLYPH[k], colour: EL_COLOUR[SIGN_EL[k]] };
    }));
    renderRank(st);
  }

  function renderRank(st) {
    var kids = st.children || [];
    var cur = current();
    var childLevel = LEVELS[LEVELS.indexOf(cur) + 1];
    var tabBtn = $("hm-tab-rank");
    tabBtn.hidden = !childLevel;
    if (childLevel) tabBtn.textContent = T("home.stats.tab_ranking", "Ranking: {places} of {place}", { places: levelPlural(childLevel), place: placeName(path[cur]) || T("home.stats.lv_earth", "Earth") });
    var list = $("hm-rank-list");
    list.textContent = "";
    kids.forEach(function (k) {
      var li = el("li");
      var b = el("button", "", k.name); b.type = "button"; b.setAttribute("dir", "auto");
      b.addEventListener("click", function () { tabTo("bd"); goChild(k.level, k.id, k.name); });
      li.appendChild(b);
      li.appendChild(el("span", "v", fmt(k.count)));
      list.appendChild(li);
    });
    if (!kids.length) {
      // Birth places are recorded only down to state, so below a state "Birth place" has nothing to rank.
      var below = LEVELS.indexOf(childLevel) > LEVELS.indexOf("state");
      list.appendChild(el("li", "is-note", basis === "birth" && below
        ? T("home.stats.rank_birth_state", "Birth places are recorded only down to the state. Choose “Where they live now” to rank these places.")
        : T("home.stats.rank_empty", "No members in any of them yet.")));
    }
    if (!childLevel && tab === "rank") tabTo("bd");
  }

  function tabTo(which) {
    tab = which;
    $("hm-tab-bd").setAttribute("aria-selected", which === "bd" ? "true" : "false");
    $("hm-tab-rank").setAttribute("aria-selected", which === "rank" ? "true" : "false");
    $("hm-bd").hidden = which !== "bd";
    $("hm-rank").hidden = which !== "rank";
  }
  $("hm-tab-bd").addEventListener("click", function () { tabTo("bd"); });
  $("hm-tab-rank").addEventListener("click", function () { tabTo("rank"); });

  // ---- Map (plain SVG) ----
  var W = 600;
  function rings(geom) {
    if (!geom) return [];
    if (geom.type === "Polygon") return geom.coordinates;
    if (geom.type === "MultiPolygon") return [].concat.apply([], geom.coordinates);
    return [];
  }
  // Equirectangular, squashed by cos(middle latitude), fitted into the square with a margin.
  function projector(features, focus) {
    var minX = 999, maxX = -999, minY = 999, maxY = -999;
    (focus || features).forEach(function (f) {
      rings(f.geometry).forEach(function (r) {
        r.forEach(function (pt) {
          if (pt[0] < minX) minX = pt[0]; if (pt[0] > maxX) maxX = pt[0];
          if (pt[1] < minY) minY = pt[1]; if (pt[1] > maxY) maxY = pt[1];
        });
      });
    });
    if (minX > maxX) { minX = -180; maxX = 180; minY = -60; maxY = 80; }
    var k = Math.cos(((minY + maxY) / 2) * Math.PI / 180);
    var w = (maxX - minX) * k || 1, h = (maxY - minY) || 1;
    var pad = 18, s = (W - 2 * pad) / Math.max(w, h);
    var ox = (W - w * s) / 2, oy = (W - h * s) / 2;
    return function (pt) { return [ox + (pt[0] - minX) * k * s, oy + (maxY - pt[1]) * s]; };
  }
  function pathD(geom, P) {
    return rings(geom).map(function (r) {
      return r.map(function (pt, i) { var q = P(pt); return (i ? "L" : "M") + q[0].toFixed(1) + " " + q[1].toFixed(1); }).join("") + "Z";
    }).join("");
  }
  function drawMap(features, opts) {
    var svg = $("hm-map");
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var P = projector(features, opts.focus);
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
        if (cur === "country") feats = feats.filter(function (f) { return f.properties.qm_continent_code === cont; });
        drawMap(feats, {
          focus: focus && focus.length ? focus : null,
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
          caption: path.district ? T("home.stats.map_district", "{place}: the map stays on the district; use the lists for tehsils and villages", { place: placeName(path.district) }) : tapHint,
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
    drawPath();
    var id = cur === "earth" ? "O" : path[cur].id;
    var name = placeName(path[cur]) || T("home.stats.lv_earth", "Earth");
    $("hm-bd").setAttribute("aria-busy", "true");
    getJSON("/api/location/stats/" + cur + "/" + encodeURIComponent(id) + "?basis=" + eff + "&children=1")
      .then(function (st) { if (mine === requestNo) renderStats(st, eff, name); })
      .catch(function () {
        if (mine !== requestNo) return;
        $("hm-total").textContent = "—";
        $("hm-total-label").textContent = T("home.map.load_failed", "Live numbers couldn't load just now. Please try again in a moment.");
      })
      .then(function () { if (mine === requestNo) $("hm-bd").removeAttribute("aria-busy"); });
    renderMap().catch(function () { $("hm-map-cap").textContent = T("home.stats.map_failed", "The map couldn't load just now."); });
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
      world().then(function (w) {
        var asia = (w.continents || []).filter(function (c) { return c.id === "O_AS"; })[0];
        if (asia && asia.name_local) { path.continent.name_local = asia.name_local; drawPath(); }
      }).catch(function () {});
      refresh();
    }
    dlg.showModal();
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
  document.addEventListener("qm-lang", function () { if (started) refresh(); });
  syncToHash();
})();
