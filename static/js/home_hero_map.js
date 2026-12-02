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
  var NOUN = { india: "in India", subcontinent: "in the Sub-continent", continent: "in Asia", earth: "on Earth" };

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
    return typeof v === "number" ? v.toLocaleString("en-US") : String(v);
  }
  function humans(v) {
    if (v === "<5") return "fewer than 5 humans";
    if (v === 1) return "1 human";
    return fmt(v || 0) + " humans";
  }
  function tip(name, count) {
    // Tooltip content is built from text nodes -- names come from data files, never as HTML.
    var wrap = document.createElement("div");
    var b = document.createElement("b"); b.textContent = name; wrap.appendChild(b);
    wrap.appendChild(document.createElement("br"));
    wrap.appendChild(document.createTextNode(humans(count) + " born here"));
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
        return { color: f.properties.qm_zone_color, label: f.properties.qm_zone_name.replace(/ State$/, "").replace(/ India$/, ""), count: zc };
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
      setLegend([{ color: SAFFRON, label: "India" }, { color: GOLD, label: "Other Sub-continent countries" }]);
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
      setLegend(asiaOnly
        ? [{ color: SAFFRON, label: "India" }, { color: GOLD, label: "Sub-continent" }, { color: MUTED, label: "Rest of Asia" }]
        : [{ color: SAFFRON, label: "India" }, { color: GOLD, label: "Sub-continent" }, { color: "#7b6a3a", label: "Rest of Asia" }, { color: MUTED, label: "Rest of the world" }]);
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
    var s = document.createElement("span"); s.textContent = "Humans born " + (NOUN[st.scope] || "in " + st.label);
    main.appendChild(b); main.appendChild(s);
    tilesEl.appendChild(main);
    (st.facts || []).forEach(function (f) {
      var t = document.createElement("div");
      t.className = "hm-tile";
      var fb = document.createElement("b"); fb.textContent = fmt(f.value) + (f.suffix || "");
      var fs = document.createElement("span"); fs.textContent = f.label;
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
        el.setAttribute("aria-label", "Map of " + st.label + ". " + humans(st.total_humans) + " born here have registered.");
        if (statusEl) statusEl.textContent = st.label + ": " + humans(st.total_humans) + ".";
        try { document.dispatchEvent(new CustomEvent("qm:hero-scope", { detail: st })); } catch (e) { /* IE */ }
      });
    }).catch(function () {
      if (mine !== requestNo) return;
      tilesEl.textContent = "";
      var p = document.createElement("p");
      p.className = "hm-tile-error";
      p.textContent = "Live numbers couldn't load just now. Please try again in a moment.";
      tilesEl.appendChild(p);
    }).then(function () {
      if (mine === requestNo) el.removeAttribute("aria-busy");
    });
  }

  select.addEventListener("change", function () { show(select.value, true); });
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
