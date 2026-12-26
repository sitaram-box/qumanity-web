/**
 * register_map.js — the large map on the registration "Your places" step (2026-12-02 redesign,
 * commit 2). Built the same way as the homepage hero map (home_hero_map.js): Leaflet with no tile
 * server, GeoJSON shapes on a dark background, names in tooltips built from text nodes.
 *
 * Three views, shown as a breadcrumb over the map:
 *   earth         -- every country (world_borders.geojson); the 10 Sub-continent countries tinted
 *   subcontinent  -- the Sub-continent's countries (subcontinent_countries.geojson), plus dot
 *                    markers for Maldives and Balochistan, which have no polygon in the data
 *   india         -- 37 states filled by zone colour (india_states.geojson) inside the official
 *                    outline (india_outline.geojson)
 * Below State there are no shapes in the data, so districts, tehsils and villages are picked from
 * the search menus beside the map.
 *
 * Clicking a country or an Indian state calls opts.onPick({ level: "country"|"state", id }).
 * Two pins mark the chosen places: gold for where you were born, saffron for where you live.
 * The page scrolls normally over the map on phones (no drag there); + and − buttons zoom.
 *
 * Usage:
 *   var m = QMRegisterMap.create(el, { onPick: fn, subcontinent: [ids] });
 *   m.show("india", { fit: "state", id: "WS.GJ" });   // switch view and zoom to a shape
 *   m.setPins({ birth: {lat, lng} | null, present: {lat, lng} | null }, activeTarget);
 *   m.setSelected({ birth: [ids], present: [ids] });   // outline the chosen shapes
 *   m.resize();
 */
(function (global) {
  "use strict";

  var SAFFRON = "#FF9933", GOLD = "#D4AF37", INK = "#0b0d22", MUTED = "#2a2f5e", SUB = "#5a4a1f";
  var INDIA = "#3a3f7a", LINE = "#ffffff", SEL_LINE = "#fff7e0", DOT_LINE = "#ffffff";
  // Black-and-white theme (owner approved the v2 Registration mockups, 26 Dec 2026): paper and
  // greys for the land, ink lines, Present = solid ink, Birth = dark grey. No colour on the map.
  if (global.document && document.body && document.body.classList.contains("qm-vedic")) {
    SAFFRON = "#111111"; GOLD = "#5E5E5E"; INK = "#5E5E5E"; MUTED = "#F1EEE7"; SUB = "#DEDAD1";
    INDIA = "#E6E3DC"; LINE = "#8C8C8C"; SEL_LINE = "#111111"; DOT_LINE = "#111111";
  }
  var POINT_ONLY = [
    { id: "O_AS_MDV", name: "Maldives", latlng: [3.2, 73.2] },
    { id: "O_AS_BLC", name: "Balochistan", latlng: [28.4, 65.6] },
  ];
  var EARTH_FRAME = [[-56, -168], [76, 178]];
  var TARGET_COLOR = { birth: GOLD, present: SAFFRON };
  // Words come from the catalog (reg_map_*); place names stay as the map data has them, with the
  // native name added by opts.localName(id) when the page has one (localization plan Step 4).
  function T(key, fallback) { return global.QM && global.QM.i18n ? global.QM.i18n.t(key, fallback) : fallback; }

  function create(el, opts) {
    opts = opts || {};
    var subIds = opts.subcontinent || [];
    var touch = !!(global.matchMedia && global.matchMedia("(pointer: coarse)").matches);
    var map = L.map(el, {
      zoomControl: false, attributionControl: false, dragging: !touch, scrollWheelZoom: false,
      doubleClickZoom: false, touchZoom: false, boxZoom: false, keyboard: false, tap: false,
      zoomSnap: 0.25, center: [22.6, 80.5], zoom: 4, minZoom: 1, maxZoom: 9,
    });

    var cache = {};
    var view = null, layer = null, requestNo = 0;
    var shapes = {};          // id -> Leaflet layer in the current view
    var selected = { birth: [], present: [] };
    var target = "birth";
    var pinLayer = L.layerGroup().addTo(map);

    // ---- Overlay controls: breadcrumb, zoom buttons, legend, live status ----
    var crumb = document.createElement("nav");
    crumb.className = "qm-map-crumb";
    crumb.setAttribute("aria-label", T("reg_map_level", "Map level"));
    var crumbBtns = {};
    [["earth", T("reg_map_earth", "Earth")], ["subcontinent", T("reg_map_subcontinent", "Sub-continent")], ["india", T("reg_map_india", "India")]].forEach(function (c) {
      var b = document.createElement("button");
      b.type = "button"; b.textContent = c[1]; b.setAttribute("data-view", c[0]);
      b.addEventListener("click", function () { show(c[0]); });
      crumb.appendChild(b); crumbBtns[c[0]] = b;
    });
    var zoom = document.createElement("div");
    zoom.className = "qm-map-zoom";
    [["+", T("reg_map_zoom_in", "Zoom in"), function () { map.zoomIn(0.75); }], ["−", T("reg_map_zoom_out", "Zoom out"), function () { map.zoomOut(0.75); }],
      ["⌂", T("reg_map_fit", "Fit to view"), function () { fit(); }]].forEach(function (z) {
      var b = document.createElement("button");
      b.type = "button"; b.textContent = z[0]; b.setAttribute("aria-label", z[1]); b.title = z[1];
      b.addEventListener("click", z[2]);
      zoom.appendChild(b);
    });
    var legend = document.createElement("p");
    legend.className = "qm-map-legend";
    [["birth", T("reg_born_in", "Born in")], ["present", T("reg_live_in", "Live in")]].forEach(function (l) {
      var s = document.createElement("span");
      var i = document.createElement("i"); i.style.background = TARGET_COLOR[l[0]];
      // The words get their own element: a data-i18n swap on the outer span would drop the swatch.
      var w = document.createElement("span"); w.textContent = l[1];
      s.appendChild(i); s.appendChild(w);
      legend.appendChild(s);
    });
    var status = document.createElement("p");
    status.className = "qm-sr-only";
    status.setAttribute("aria-live", "polite");
    [crumb, zoom, legend, status].forEach(function (n) {
      L.DomEvent.disableClickPropagation(n);
      el.appendChild(n);
    });

    function getJSON(name) {
      if (!cache[name]) {
        cache[name] = fetch("/static/data/" + name).then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        });
        cache[name].catch(function () { delete cache[name]; });
      }
      return cache[name];
    }

    function tip(name, id) {
      var w = document.createElement("div");
      var local = opts.localName ? opts.localName(id) : "";
      var b = document.createElement("b"); b.textContent = local && local !== name ? name + " / " + local : name; w.appendChild(b);
      var s = document.createElement("span"); s.textContent = T("reg_map_click", "Click to choose"); w.appendChild(s);
      return w;
    }

    function isSelected(id) { return selected.birth.indexOf(id) !== -1 || selected.present.indexOf(id) !== -1; }
    function selColor(id) { return selected.present.indexOf(id) !== -1 ? SAFFRON : GOLD; }

    function baseStyle(id, fill, opacity) {
      if (isSelected(id)) return { fillColor: selColor(id), fillOpacity: 0.85, color: SEL_LINE, weight: 2, opacity: 1 };
      return { fillColor: fill, fillOpacity: opacity, color: LINE, weight: 0.5, opacity: LINE === "#ffffff" ? 0.45 : 0.9 };
    }

    // Each view is built into its own `reg` (id -> {layer, restyle}); show() swaps it in.
    function wire(reg, lyr, id, name, level, restyle) {
      reg[id] = { layer: lyr, restyle: restyle };
      lyr.bindTooltip(tip(name, id), { sticky: true, className: "qm-map-tip", direction: "top", offset: [0, -8] });
      lyr.on("mouseover", function () {
        if (lyr.setStyle) lyr.setStyle({ fillColor: TARGET_COLOR[target], fillOpacity: 0.7, weight: 1.6, opacity: 1, color: SEL_LINE });
      });
      lyr.on("mouseout", function () { restyle(); });
      lyr.on("click", function () { if (opts.onPick) opts.onPick({ level: level, id: id }); });
    }

    function earthLayer(reg) {
      return getJSON("world_borders.geojson").then(function (d) {
        var feats = d.features.filter(function (f) { return f.properties.qm_country_id; });
        var group = L.geoJSON({ type: "FeatureCollection", features: feats }, {
          style: function (f) {
            var id = f.properties.qm_country_id;
            return baseStyle(id, subIds.indexOf(id) !== -1 ? SUB : MUTED, subIds.indexOf(id) !== -1 ? 0.75 : 0.6);
          },
          onEachFeature: function (f, lyr) {
            var id = f.properties.qm_country_id;
            wire(reg, lyr, id, f.properties.name, "country", function () { group.resetStyle(lyr); });
          },
        });
        return group;
      });
    }

    function subcontinentLayer(reg) {
      return getJSON("subcontinent_countries.geojson").then(function (d) {
        var group = L.geoJSON(d, {
          style: function (f) { return baseStyle(f.properties.qm_country_id, f.properties.qm_country_id === "O_AS_IND" ? INDIA : MUTED, 0.75); },
          onEachFeature: function (f, lyr) {
            wire(reg, lyr, f.properties.qm_country_id, f.properties.name, "country", function () { group.resetStyle(lyr); });
          },
        });
        var dots = POINT_ONLY.map(function (p) {
          var dot = L.circleMarker(p.latlng, { radius: 7, color: DOT_LINE, weight: 1, fillColor: DOT_LINE === "#ffffff" ? GOLD : "#FFFFFF", fillOpacity: 0.85 });
          var restyle = function () {
            dot.setStyle(isSelected(p.id) ? { fillColor: selColor(p.id), radius: 9, weight: 2 } : { fillColor: DOT_LINE === "#ffffff" ? GOLD : "#FFFFFF", radius: 7, weight: 1.5 });
          };
          wire(reg, dot, p.id, p.name, "country", restyle);
          restyle();
          return dot;
        });
        return L.featureGroup([group].concat(dots));
      });
    }

    function indiaLayer(reg) {
      return Promise.all([getJSON("india_states.geojson"), getJSON("india_outline.geojson")]).then(function (d) {
        var states = L.geoJSON(d[0], {
          style: function (f) {
            var st = baseStyle(f.properties.qm_state_id, f.properties.qm_zone_color, 0.32);
            if (!isSelected(f.properties.qm_state_id)) { st.color = INK; st.weight = 0.9; st.opacity = 0.9; }
            return st;
          },
          onEachFeature: function (f, lyr) {
            wire(reg, lyr, f.properties.qm_state_id, f.properties.name, "state", function () { states.resetStyle(lyr); });
          },
        });
        var outline = L.geoJSON(d[1], { interactive: false, style: { fill: false, color: GOLD, weight: 1.6, opacity: 1 } });
        return L.featureGroup([states, outline]);
      });
    }

    function fit(focusId) {
      map.invalidateSize();
      try {
        var s = focusId && shapes[focusId];
        if (s && s.layer.getBounds) map.fitBounds(s.layer.getBounds(), { padding: [40, 40], maxZoom: view === "india" ? 5 : 4.5, animate: true });
        else if (s && s.layer.getLatLng) map.setView(s.layer.getLatLng(), 4.5, { animate: true });
        else if (view === "earth") map.fitBounds(EARTH_FRAME, { padding: [4, 4], animate: false });
        else if (layer) map.fitBounds(layer.getBounds(), { padding: [12, 12], animate: false });
      } catch (e) { /* empty layer */ }
    }

    // Switch view (if needed) and optionally zoom to one shape. Returns a Promise.
    function show(next, o) {
      o = o || {};
      Object.keys(crumbBtns).forEach(function (k) {
        crumbBtns[k].classList.toggle("is-current", k === next);
        if (k === next) crumbBtns[k].setAttribute("aria-current", "true"); else crumbBtns[k].removeAttribute("aria-current");
      });
      if (next === view && layer) { fit(o.id); return Promise.resolve(); }
      var mine = ++requestNo;
      el.setAttribute("aria-busy", "true");
      var reg = {};
      var make = next === "india" ? indiaLayer(reg) : next === "subcontinent" ? subcontinentLayer(reg) : earthLayer(reg);
      return make.then(function (group) {
        if (mine !== requestNo) return;
        if (layer) map.removeLayer(layer);
        shapes = reg;
        view = next;
        layer = group.addTo(map);
        restyleAll();
        fit(o.id);
        status.textContent = { earth: T("reg_map_showing_earth", "Showing the whole Earth"),
          subcontinent: T("reg_map_showing_sub", "Showing the Indian Sub-continent"), india: T("reg_map_showing_india", "Showing India's states") }[next];
      }).catch(function () {
        status.textContent = T("reg_map_failed", "The map couldn't load. You can still choose from the menus.");
      }).then(function () { if (mine === requestNo) el.removeAttribute("aria-busy"); });
    }

    function restyleAll() { Object.keys(shapes).forEach(function (k) { shapes[k].restyle(); }); }

    function pinIcon(t) {
      return L.divIcon({ className: "qm-map-pin qm-map-pin-" + t, html: "<i></i>", iconSize: [22, 22], iconAnchor: [11, 11] });
    }

    return {
      show: show,
      view: function () { return view; },
      setTarget: function (t) { target = t; },
      setSelected: function (sel) { selected = { birth: sel.birth || [], present: sel.present || [] }; restyleAll(); },
      setPins: function (pins) {
        pinLayer.clearLayers();
        ["birth", "present"].forEach(function (t) {
          var p = pins[t];
          if (p && p.lat !== undefined && p.lat !== null) {
            L.marker([p.lat, p.lng], { icon: pinIcon(t), interactive: false, keyboard: false, zIndexOffset: t === "present" ? 1000 : 500 }).addTo(pinLayer);
          }
        });
      },
      // Centre of a shape in the current view (used for a pin when no better point is known).
      centerOf: function (id) {
        var s = shapes[id];
        if (!s) return null;
        var c = s.layer.getLatLng ? s.layer.getLatLng() : s.layer.getBounds().getCenter();
        return { lat: c.lat, lng: c.lng };
      },
      resize: function () { map.invalidateSize(); },
      fit: fit,
    };
  }

  global.QMRegisterMap = { create: create };
})(window);
