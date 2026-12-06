/**
 * home_hero_map.js -- the homepage hero's flat map + live stat tiles (2026-12-02, homepage
 * redesign Step 2). Replaces the 3D globe as the first thing a visitor sees.
 *
 * One Leaflet map with no tiles (same approach as india_map.js / subcontinent_map.js: GeoJSON on
 * a dark background, no external tile server) whose layer is swapped by the #hm-scope dropdown:
 *   india        -- 37 states filled by zone colour, thin state borders, bold zone borders
 *                   (static/data/india_zones.geojson, built by scripts/build_india_zones.py)
 *   subcontinent -- the 8 countries with outlines + labelled markers for Maldives and
 *                   Balochistan, which have no polygon in the shipped data
 *   continent    -- Asia (always Asia, owner decision) from world_borders.geojson
 *   earth        -- every country in world_borders.geojson, Asia tinted
 * The world file is only fetched once someone picks Asia or Earth.
 *
 * Numbers come from GET /api/home/stats?scope=..., which counts by BIRTH location and already
 * suppresses every count from 1 to 4 to "<5" -- this file only displays what it's given.
 * Hovering a state/country shows its name and count. The choice is kept in the URL (?view=) so
 * a view can be shared, and announced as a "qm:hero-scope" event for the rest of the page.
 * Static map: no drag or zoom, so it never traps page scrolling on a phone.
 */
(function () {
  "use strict";

  var el = document.getElementById("hm-hero-map");
  var select = document.getElementById("hm-scope");
  var tilesEl = document.getElementById("hm-hero-tiles");
  var legendEl = document.getElementById("hm-map-legend");
  var statusEl = document.getElementById("hm-map-status");
  if (!el || !select || !tilesEl || typeof L === "undefined") return;

  var VIEW_FOR_SCOPE = { india: "india", subcontinent: "subcontinent", continent: "asia", earth: "earth" };
  var SCOPE_FOR_VIEW = { india: "india", subcontinent: "subcontinent", asia: "continent", earth: "earth" };
  var SUBCONTINENT = ["O_AS_IND", "O_AS_NPL", "O_AS_BTN", "O_AS_BGD", "O_AS_MMR", "O_AS_LKA", "O_AS_PAK", "O_AS_BLC", "O_AS_AFG", "O_AS_MDV"];
  // Countries in the Sub-continent list with no polygon in subcontinent_countries.geojson.
  var POINT_ONLY = [
    { id: "O_AS_MDV", name: "Maldives", latlng: [3.2, 73.2] },
    { id: "O_AS_BLC", name: "Balochistan", latlng: [28.4, 65.6] },
  ];
  var SAFFRON = "#FF9933", GOLD = "#D4AF37", INK = "#0b0d22", MUTED = "#2a2f5e";
  // Words come from the catalog (home.map.*, home.fact.*, home.zone.*); English is the fallback.
  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? fmt(vars[k]) : m; });
  }
  function bornIn(scope, label) {
    if (scope === "india") return T("home.map.born_india", "Humans born in India");
    if (scope === "subcontinent") return T("home.map.born_subcontinent", "Humans born in the Sub-continent");
    if (scope === "continent") return T("home.map.born_asia", "Humans born in Asia");
    if (scope === "earth") return T("home.map.born_earth", "Humans born on Earth");
    return T("home.map.born_in", "Humans born in {place}", { place: label });
  }
  function scopeName(st) {
    var names = { india: T("home.hm_scope.india", "India"), subcontinent: T("home.map.scope_subcontinent", "Indian Sub-continent"),
      continent: T("home.map.scope_asia", "Asia"), earth: T("home.hm_scope.earth", "Earth") };
    return names[st.scope] || st.label;
  }
  // One key per fact the server sends (api_home_stats); an unknown key shows the server's English.
  function factLabel(f) {
    var en = { zones: "Zones", states: "States & UTs", countries: "Countries", india_share: "Born in India",
      subcontinent_share: "From the Sub-continent", continents: "Continents", villages: "Villages mapped" };
    return en[f.key] ? T("home.fact." + f.key, en[f.key]) : f.label;
  }
  var ZONE_EN = { "IND/CS": "Central", "IND/ES": "East", "IND/NS": "North", "IND/SS": "South", "IND/WS": "West" };
  function zoneLabel(p) {
    var en = ZONE_EN[p.qm_zone_id];
    return en ? T("home.zone." + en.toLowerCase(), en) : p.qm_zone_name.replace(/ State$/, "").replace(/ India$/, "");
  }

  var map = L.map(el, {
    zoomControl: false, attributionControl: false, dragging: false, scrollWheelZoom: false,
    doubleClickZoom: false, touchZoom: false, boxZoom: false, keyboard: false, tap: false,
    zoomSnap: 0.1, center: [22.6, 80.5], zoom: 4,
  });

  var dataCache = {};   // url -> Promise<geojson>
  var statsCache = {};  // scope -> Promise<stats>
  var layer = null;
  var current = null;
  var requestNo = 0;
  var drawnLang = null;

  function getJSON(url, cache) {
    if (!cache[url]) {
      cache[url] = fetch(url, { credentials: "same-origin" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
      cache[url].catch(function () { delete cache[url]; });
    }
    return cache[url];
  }
  function geo(name) { return getJSON("/static/data/" + name, dataCache); }
  function stats(scope) { return getJSON("/api/home/stats?scope=" + scope, statsCache); }

  function fmt(v) {
    if (v === null || v === undefined) return "—";
    if (typeof v !== "number") return String(v);
    return window.QM && QM.i18n ? QM.i18n.fmtNum(v) : v.toLocaleString("en-IN");
  }
  function humans(v) {
    if (v === "<5") return T("home.map.humans_few", "fewer than 5 humans");
    if (v === 1) return T("home.map.humans_one", "1 human");
    return T("home.map.humans_n", "{n} humans", { n: typeof v === "number" ? v : 0 });
  }
  function tip(name, count) {
    // Tooltip content is built from text nodes -- names come from data files, never as HTML.
    var wrap = document.createElement("div");
    wrap.setAttribute("dir", "auto");
    var b = document.createElement("b"); b.textContent = name; wrap.appendChild(b);
    wrap.appendChild(document.createElement("br"));
    wrap.appendChild(document.createTextNode(T("home.map.born_here", "{humans} born here", { humans: humans(count) })));
    return wrap;
  }

  // ---- Layers per scope ----
  function indiaLayer(st) {
    return Promise.all([geo("india_states.geojson"), geo("india_zones.geojson")]).then(function (d) {
      var counts = (st.regions && st.regions.counts) || {};
      var states = L.geoJSON(d[0], {
        style: function (f) {
          return { fillColor: f.properties.qm_zone_color, fillOpacity: 0.68, color: "#ffffff", weight: 0.6, opacity: 0.55 };
        },
        onEachFeature: function (f, lyr) {
          lyr.bindTooltip(tip(f.properties.name, counts[f.properties.qm_state_id]), { sticky: true, className: "hm-map-tip" });
          lyr.on("mouseover", function () { lyr.setStyle({ fillOpacity: 0.8, weight: 1.2, opacity: 1 }); });
          lyr.on("mouseout", function () { states.resetStyle(lyr); });
        },
      });
      var zones = L.geoJSON(d[1], { interactive: false, style: { fill: false, color: INK, weight: 2.4, opacity: 0.95 } });
      var outline = L.geoJSON(d[1], { interactive: false, style: { fill: false, color: GOLD, weight: 1.4, opacity: 1 } });
      setLegend(d[1].features.map(function (f) {
        var zc = st.zones ? st.zones[f.properties.qm_zone_id] : null;
        return { color: f.properties.qm_zone_color, label: zoneLabel(f.properties), count: zc };
      }));
      return L.featureGroup([states, zones, outline]);
    });
  }

  function subcontinentLayer(st) {
    return geo("subcontinent_countries.geojson").then(function (d) {
      var counts = (st.regions && st.regions.counts) || {};
      var countries = L.geoJSON(d, {
        style: function (f) {
          var india = f.properties.qm_country_id === "O_AS_IND";
          return { fillColor: india ? SAFFRON : GOLD, fillOpacity: india ? 0.6 : 0.42, color: "#ffffff", weight: 0.8, opacity: 0.7 };
        },
        onEachFeature: function (f, lyr) {
          lyr.bindTooltip(tip(f.properties.name, counts[f.properties.qm_country_id]), { sticky: true, className: "hm-map-tip" });
          lyr.on("mouseover", function () { lyr.setStyle({ fillOpacity: 0.8 }); });
          lyr.on("mouseout", function () { countries.resetStyle(lyr); });
        },
      });
      var dots = POINT_ONLY.map(function (p) {
        return L.circleMarker(p.latlng, { radius: 5, color: "#ffffff", weight: 1, fillColor: GOLD, fillOpacity: 0.9 })
          .bindTooltip(tip(p.name, counts[p.id]), { className: "hm-map-tip" });
      });
      setLegend([{ color: SAFFRON, label: T("home.hm_scope.india", "India") },
        { color: GOLD, label: T("home.map.legend_other_sub", "Other Sub-continent countries") }]);
      return L.featureGroup([countries].concat(dots));
    });
  }

  function worldLayer(st, asiaOnly) {
    return geo("world_borders.geojson").then(function (d) {
      var counts = (st.regions && st.regions.counts) || {};
      var feats = asiaOnly ? { type: "FeatureCollection", features: d.features.filter(function (f) { return f.properties.qm_continent_code === "AS"; }) } : d;
      var countries = L.geoJSON(feats, {
        style: function (f) {
          var id = f.properties.qm_country_id;
          var sub = SUBCONTINENT.indexOf(id) !== -1;
          var asia = f.properties.qm_continent_code === "AS";
          var fill = id === "O_AS_IND" ? SAFFRON : sub ? GOLD : (asia && !asiaOnly) ? "#7b6a3a" : MUTED;
          return { fillColor: fill, fillOpacity: sub ? 0.5 : 0.55, color: "#ffffff", weight: 0.4, opacity: 0.45 };
        },
        onEachFeature: function (f, lyr) {
          lyr.bindTooltip(tip(f.properties.name, counts[f.properties.qm_country_id]), { sticky: true, className: "hm-map-tip" });
          lyr.on("mouseover", function () { lyr.setStyle({ fillOpacity: 0.85, weight: 1, opacity: 1 }); });
          lyr.on("mouseout", function () { countries.resetStyle(lyr); });
        },
      });
      var india = { color: SAFFRON, label: T("home.hm_scope.india", "India") };
      var sub = { color: GOLD, label: T("home.hm_scope.sub_continent", "Sub-continent") };
      setLegend(asiaOnly
        ? [india, sub, { color: MUTED, label: T("home.map.legend_rest_asia", "Rest of Asia") }]
        : [india, sub, { color: "#7b6a3a", label: T("home.map.legend_rest_asia", "Rest of Asia") },
          { color: MUTED, label: T("home.map.legend_rest_world", "Rest of the world") }]);
      return countries;
    });
  }

  function setLegend(items) {
    if (!legendEl) return;
    legendEl.textContent = "";
    items.forEach(function (it) {
      var li = document.createElement("li");
      var sw = document.createElement("i"); sw.style.background = it.color; li.appendChild(sw);
      li.appendChild(document.createTextNode(it.label));
      if (it.count !== undefined && it.count !== null) {
        var n = document.createElement("span"); n.textContent = fmt(it.count); li.appendChild(n);
      }
      legendEl.appendChild(li);
    });
  }

  // ---- Stat tiles ----
  function renderTiles(st) {
    tilesEl.textContent = "";
    var main = document.createElement("div");
    main.className = "hm-tile hm-tile-main";
    var b = document.createElement("b"); b.textContent = fmt(st.total_humans);
    var s = document.createElement("span"); s.textContent = bornIn(st.scope, st.label); s.setAttribute("dir", "auto");
    main.appendChild(b); main.appendChild(s);
    tilesEl.appendChild(main);
    (st.facts || []).forEach(function (f) {
      var t = document.createElement("div");
      t.className = "hm-tile";
      var fb = document.createElement("b"); fb.textContent = fmt(f.value) + (f.suffix || "");
      var fs = document.createElement("span"); fs.textContent = factLabel(f); fs.setAttribute("dir", "auto");
      t.appendChild(fb); t.appendChild(fs);
      tilesEl.appendChild(t);
    });
    tilesEl.setAttribute("data-count", String((st.facts || []).length + 1));
  }
  function renderTilesLoading() {
    Array.prototype.forEach.call(tilesEl.querySelectorAll("b"), function (b) { b.classList.add("is-loading"); });
  }

  // Asia and Earth get fixed frames: Russia and Fiji cross the 180th meridian, so fitting to the
  // data's own bounds would stretch the frame across the whole world and push Asia to one side.
  var FRAMES = { continent: [[-11, 25], [62, 150]], earth: [[-56, -168], [76, 178]] };

  function fit(group, scope) {
    map.invalidateSize();
    try {
      if (FRAMES[scope]) map.fitBounds(FRAMES[scope], { padding: [4, 4], animate: false });
      else map.fitBounds(group.getBounds(), { padding: scope === "india" ? [10, 10] : [6, 6], animate: false });
    } catch (e) { /* empty layer */ }
  }

  function show(scope, push) {
    if (!SCOPE_FOR_VIEW[VIEW_FOR_SCOPE[scope]]) scope = "india";
    current = scope;
    drawnLang = window.QM && QM.i18n ? QM.i18n.lang : "en";
    var mine = ++requestNo;
    select.value = scope;
    el.setAttribute("aria-busy", "true");
    renderTilesLoading();
    if (push) {
      try {
        var url = new URL(window.location.href);
        if (scope === "india") url.searchParams.delete("view"); else url.searchParams.set("view", VIEW_FOR_SCOPE[scope]);
        history.replaceState(history.state, "", url.pathname + url.search + url.hash);
      } catch (e) { /* old browser: the dropdown still works */ }
    }
    stats(scope).then(function (st) {
      if (mine !== requestNo) return null;
      renderTiles(st);
      var make = scope === "india" ? indiaLayer(st) : scope === "subcontinent" ? subcontinentLayer(st) : worldLayer(st, scope === "continent");
      return make.then(function (group) {
        if (mine !== requestNo) return;
        if (layer) map.removeLayer(layer);
        layer = group.addTo(map);
        fit(group, scope);
        var place = scopeName(st), people = humans(st.total_humans);
        el.setAttribute("aria-label", T("home.map.aria", "Map of {place}. {humans} born here have registered.", { place: place, humans: people }));
        if (statusEl) statusEl.textContent = T("home.map.status", "{place}: {humans}.", { place: place, humans: people });
        try { document.dispatchEvent(new CustomEvent("qm:hero-scope", { detail: st })); } catch (e) { /* IE */ }
      });
    }).catch(function () {
      if (mine !== requestNo) return;
      tilesEl.textContent = "";
      var p = document.createElement("p");
      p.className = "hm-tile-error";
      p.setAttribute("dir", "auto");
      p.textContent = T("home.map.load_failed", "Live numbers couldn't load just now. Please try again in a moment.");
      tilesEl.appendChild(p);
    }).then(function () {
      if (mine === requestNo) el.removeAttribute("aria-busy");
    });
  }

  select.addEventListener("change", function () { show(select.value, true); });
  // A language switch redraws the tiles, legend and tooltips in the new language (data is cached).
  document.addEventListener("qm-lang", function (e) { if (current && e.detail !== drawnLang) show(current, false); });
  // Lets the #live breakdown's own "Area" dropdown move the map too (home_live_breakdown.js).
  window.QMHeroMap = { show: function (scope) { show(scope, true); } };
  var resizeTimer = null;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { if (layer) fit(layer, current); }, 150);
  });

  var initialView = null;
  try { initialView = new URL(window.location.href).searchParams.get("view"); } catch (e) { /* ignore */ }
  show(SCOPE_FOR_VIEW[initialView] || "india", false);
})();
