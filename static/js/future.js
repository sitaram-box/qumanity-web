/**
 * future.js — the Future page as a twelve-slide presentation (templates/future.html, rebuilt
 * 2026-12-02; replaces the 2026-11-08 Three.js/GSAP scroll scene).
 *
 * Two independent parts:
 *
 *  1. Deck controller. One slide on screen at a time; the page itself never scrolls. Moves on
 *     ArrowDown/Right, PageDown, Space, Enter (next), ArrowUp/Left, PageUp, Shift+Space (back),
 *     Home/End, one wheel or trackpad gesture, a vertical swipe, the Continue/Back buttons and the
 *     slide rail. Esc goes back to the homepage. Keys and the wheel are left alone while the
 *     visitor is in the floating support chat (#qs-root) or any form field. The current slide is
 *     kept in the URL hash (/future#7) so refresh and shared links land on the same slide.
 *
 *     Wheel gesture lock: wheel deltas add up until they pass WHEEL_THRESHOLD, which moves one
 *     slide; then input stays locked until the move has finished AND the wheel has been quiet for
 *     WHEEL_QUIET_MS. A Mac trackpad keeps firing momentum events for a second or more after the
 *     fingers lift, and this quiet-gap rule is what stops one flick from skipping several slides.
 *
 *  2. Globe. A d3-geo orthographic projection drawn on one <canvas>, using the same
 *     static/data/world_borders.geojson the site already ships, so India and Delhi have real
 *     borders (the old Earth texture had none). Each slide in SLIDES below is a target state:
 *     camera (lon, lat, zoom) plus layer strengths (borders, India highlight, dimming of other
 *     land, idle spin). Changing slide tweens from wherever the globe is now to that state, so
 *     jumping 2 -> 9 from the rail or a link is the same code path as pressing Continue.
 *     The canvas only redraws while something is moving, and stops when the tab is hidden.
 *     On top of the map, illustrative dot fields and per-slide geo overlays (OVERLAYS: eight
 *     rings, threads to other continents, birthplace-to-home arc, karma sparks, the 2126
 *     network) build once the camera has landed. Text-heavy visuals (ID card, council ladder,
 *     karma ledgers, live numbers) are plain HTML inside their slide in future.html.
 *
 *  3. Live numbers. Slide 11 reads /api/home/stats?scope=india once and counts up the totals.
 *
 *  4. Language (2026-12-04, Search plan step 6). Every text on the page carries a future.* key.
 *     A visitor who picked a language on the homepage (home_i18n.js, "qm_home_lang") or on the
 *     dashboard (i18n.js, "qm_ui_lang") sees it here too, from the same
 *     static/locales/<code>.json files; a key missing from one keeps its English.
 *
 * Without JavaScript the slides are plain scrolling sections (html.qmf-no-js in future.css).
 * If d3 or the map file fails to load, the deck still works over a static CSS orb.
 * prefers-reduced-motion: the camera jumps instead of flying, text crossfades, no idle spin.
 */
(function () {
  "use strict";

  // ==================== Language (part 4 above) ====================
  var futureT = {};
  function futureText(key, fallback) { return futureT[key] || fallback; }
  (function applySavedLanguage() {
    var lang = "en";
    try { lang = localStorage.getItem("qm_home_lang") || localStorage.getItem("qm_ui_lang") || "en"; } catch (e) {}
    if (!/^[a-z]{2,3}$/.test(lang) || lang === "en") return;
    fetch("/static/locales/" + lang + ".json")
      .then(function (r) { if (!r.ok) throw new Error("no locale file"); return r.json(); })
      .then(function (data) {
        futureT = data || {};
        document.documentElement.setAttribute("lang", lang);
        Array.prototype.forEach.call(document.querySelectorAll("[data-i18n]"), function (el) {
          var text = futureT[el.getAttribute("data-i18n")];
          if (text) el.textContent = text;
        });
      })
      .catch(function () { /* no file for this language yet: the page stays in English */ });
  })();

  // ==================== Slide states (same order as the <section>s in future.html) ====================
  // cam: [longitude, latitude, zoom] -- zoom 1 shows the whole Earth.
  // borders: 0 faint .. 1 hard country lines.  india: 0..1 gold highlight.  dim: 0..1 how far the
  // rest of the land fades back.  warm: 0..1 gold rim on the globe.  spin: slow idle rotation.
  // wdots / idots: 0..1 strength of the world and India village-dot fields.  lit: 0..1 turns the
  // world dots from cold grey to gold.  overlay: the geo-anchored drawing built after the camera
  // lands (see OVERLAYS in the globe section); the slide's HTML panel, if any, lives in its
  // <section> in future.html.
  var DELHI_NW = [77.1, 28.75]; // North West Delhi Q-Map pilot -- same centre qmap.js uses
  var BIRTHPLACE = [80.95, 26.85]; // example birthplace for the Identity slide (Lucknow district)
  var SLIDES = [
    { name: "Now",              cam: [40, 12, 1],                     borders: 0,   india: 0,   dim: 0,   warm: 0,   wdots: 1,   idots: 0, lit: 0, spin: true },
    { name: "Fragmentation",    cam: [30, 24, 1.3],                   borders: 1,   india: 0,   dim: 0,   warm: 0,   wdots: 0.8, idots: 0, lit: 0 },
    { name: "Opacity",          cam: [-10, 32, 1.3],                  borders: 0.6, india: 0,   dim: 0.4, warm: 0,   wdots: 0.4, idots: 0, lit: 0 },
    { name: "Where it begins",  cam: [80, 22, 2.8],                   borders: 0.3, india: 1,   dim: 0.7, warm: 0.4, wdots: 0,   idots: 1, lit: 0 },
    { name: "Village to Earth", cam: [DELHI_NW[0], DELHI_NW[1], 4.5], borders: 0.3, india: 1,   dim: 0.7, warm: 0.4, wdots: 0,   idots: 0.6, lit: 0, overlay: "rings" },
    { name: "One open record",  cam: [60, 20, 1.3],                   borders: 0.2, india: 1,   dim: 0.3, warm: 0.6, wdots: 0,   idots: 1, lit: 0, overlay: "threads" },
    { name: "Identity",         cam: [79, 27.5, 4],                   borders: 0.3, india: 1,   dim: 0.7, warm: 0.6, wdots: 0,   idots: 0.4, lit: 0, overlay: "pins" },
    { name: "Councils",         cam: [84, 22, 2.8],                   borders: 0.3, india: 1,   dim: 0.7, warm: 0.6, wdots: 0,   idots: 1, lit: 0 },
    { name: "Karma",            cam: [DELHI_NW[0], DELHI_NW[1], 4],   borders: 0.3, india: 1,   dim: 0.7, warm: 0.6, wdots: 0,   idots: 0.6, lit: 0, overlay: "karma" },
    { name: "2126",             cam: [20, 15, 1],                     borders: 0,   india: 0.5, dim: 0,   warm: 1,   wdots: 1,   idots: 1, lit: 1, overlay: "network", spin: true },
    { name: "Today",            cam: [80, 22, 2.4],                   borders: 0.3, india: 1,   dim: 0.6, warm: 0.8, wdots: 0,   idots: 1, lit: 0 },
    { name: "Your part",        cam: [80, 22, 1.6],                   borders: 0.2, india: 1,   dim: 0.4, warm: 1,   wdots: 0,   idots: 1, lit: 0 }
  ];

  var MOVE_MS = 1400;          // camera flight
  var LOCK_MS = 900;           // minimum time between slide changes
  var WHEEL_THRESHOLD = 40;    // px of accumulated wheel delta that counts as one gesture
  var WHEEL_QUIET_MS = 150;    // wheel must be silent this long before the next gesture counts
  var SWIPE_MIN = 50;          // px

  var root = document.documentElement;
  var slides = Array.prototype.slice.call(document.querySelectorAll(".qmf-slide"));
  var N = slides.length;
  var railItems = Array.prototype.slice.call(document.querySelectorAll(".qmf-rail-item"));
  var rail = document.getElementById("qmf-rail");
  var counterBtn = document.getElementById("qmf-counter");
  var counterCur = document.getElementById("qmf-counter-cur");
  var fill = document.getElementById("qmf-progress-fill");
  var prevBtn = document.getElementById("qmf-prev");
  var nextBtn = document.getElementById("qmf-next");
  var announce = document.getElementById("qmf-announce");
  var homeUrl = document.getElementById("qmf-back").getAttribute("href");
  var motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  function reducedMotion() { return motionQuery.matches; }

  root.classList.add("qmf-deck-on");

  // ==================== Deck controller ====================
  var current = -1;
  var lockedUntil = 0;

  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function slideFromHash() {
    var n = parseInt((location.hash || "").replace("#", ""), 10);
    return n >= 1 && n <= N ? n - 1 : null;
  }

  function show(index, opts) {
    opts = opts || {};
    index = Math.max(0, Math.min(N - 1, index));
    if (index === current) return false;
    current = index;

    slides.forEach(function (el, i) {
      var on = i === index;
      el.classList.toggle("is-active", on);
      el.setAttribute("aria-hidden", on ? "false" : "true");
      if ("inert" in el) el.inert = !on;
    });
    railItems.forEach(function (a, i) {
      if (i === index) a.setAttribute("aria-current", "step"); else a.removeAttribute("aria-current");
    });
    counterCur.textContent = pad(index + 1);
    fill.style.width = ((index + 1) / N) * 100 + "%";
    root.classList.toggle("qmf-at-start", index === 0);
    root.classList.toggle("qmf-at-end", index === N - 1);

    var title = slides[index].querySelector(".qmf-title");
    announce.textContent = futureText("future.slide_of", "Slide {n} of {total}").replace("{n}", index + 1).replace("{total}", N) +
      ": " + (title ? title.textContent : "");
    if (opts.updateHash !== false && history.replaceState) {
      history.replaceState(null, "", "#" + (index + 1));
    }
    closeRail();
    globe.goTo(SLIDES[index], !!opts.instant || reducedMotion());
    live.onSlide(index);
    lockedUntil = performance.now() + (opts.instant ? 0 : reducedMotion() ? 250 : LOCK_MS);
    return true;
  }

  function step(delta) {
    if (performance.now() < lockedUntil) return false;
    return show(current + delta);
  }

  prevBtn.addEventListener("click", function () { show(current - 1); });
  nextBtn.addEventListener("click", function () { show(current + 1); });

  // Slide rail: a list of links (#1..#12) so it also works as plain anchors without JS.
  railItems.forEach(function (a) {
    a.addEventListener("click", function (e) {
      e.preventDefault();
      show(parseInt(a.getAttribute("data-slide"), 10));
    });
  });
  function closeRail() {
    rail.classList.remove("is-open");
    counterBtn.setAttribute("aria-expanded", "false");
  }
  counterBtn.addEventListener("click", function () {
    var open = !rail.classList.contains("is-open");
    rail.classList.toggle("is-open", open);
    counterBtn.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.addEventListener("click", function (e) {
    if (rail.classList.contains("is-open") && !rail.contains(e.target) && !counterBtn.contains(e.target)) closeRail();
  });

  window.addEventListener("hashchange", function () {
    var i = slideFromHash();
    if (i !== null) show(i, { updateHash: false });
  });

  // Events from the support chat or a form field are never presentation input.
  function isForeign(target) {
    if (!target || !target.closest) return false;
    return !!target.closest("#qs-root, input, textarea, select, [contenteditable]");
  }
  function supportChatOpen() {
    var panel = document.getElementById("qs-panel");
    return !!(panel && !panel.hidden);
  }

  document.addEventListener("keydown", function (e) {
    if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || isForeign(e.target)) return;
    var k = e.key;
    var onControl = e.target && e.target.closest && e.target.closest("a, button");
    if (k === "Escape") {
      if (rail.classList.contains("is-open")) { closeRail(); return; }
      if (supportChatOpen()) return;
      window.location.href = homeUrl;
      return;
    }
    // Space and Enter keep their native meaning on a focused link or button.
    if ((k === " " || k === "Enter") && onControl) return;
    var delta = 0;
    if (k === "ArrowDown" || k === "ArrowRight" || k === "PageDown" || k === "Enter" || (k === " " && !e.shiftKey)) delta = 1;
    else if (k === "ArrowUp" || k === "ArrowLeft" || k === "PageUp" || (k === " " && e.shiftKey)) delta = -1;
    else if (k === "Home") { e.preventDefault(); show(0); return; }
    else if (k === "End") { e.preventDefault(); show(N - 1); return; }
    if (!delta) return;
    e.preventDefault();
    if (!e.repeat || performance.now() >= lockedUntil) step(delta);
  });

  var wheelSum = 0, lastWheel = 0, wheelLocked = false;
  window.addEventListener("wheel", function (e) {
    if (e.ctrlKey || isForeign(e.target)) return; // ctrl+wheel is pinch-zoom
    e.preventDefault();
    var now = performance.now();
    var quiet = now - lastWheel > WHEEL_QUIET_MS;
    lastWheel = now;
    if (wheelLocked) {
      if (quiet && now >= lockedUntil) wheelLocked = false; else return;
    }
    if (quiet) wheelSum = 0;
    var dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY; // Firefox line mode
    wheelSum += dy;
    if (Math.abs(wheelSum) >= WHEEL_THRESHOLD) {
      var dir = wheelSum > 0 ? 1 : -1;
      wheelSum = 0;
      wheelLocked = true;
      if (!step(dir)) wheelLocked = now < lockedUntil;
    }
  }, { passive: false });

  var touchY = null, touchX = null;
  document.addEventListener("touchstart", function (e) {
    if (isForeign(e.target) || e.touches.length !== 1) { touchY = null; return; }
    touchY = e.touches[0].clientY; touchX = e.touches[0].clientX;
  }, { passive: true });
  document.addEventListener("touchend", function (e) {
    if (touchY === null) return;
    var dy = touchY - e.changedTouches[0].clientY, dx = touchX - e.changedTouches[0].clientX;
    touchY = null;
    if (Math.abs(dy) >= SWIPE_MIN && Math.abs(dy) > Math.abs(dx)) step(dy > 0 ? 1 : -1);
  }, { passive: true });

  // ==================== Globe ====================
  var globe = (function () {
    var canvas = document.getElementById("qmf-globe");
    var fallback = document.getElementById("qmf-fallback");
    var ctx = canvas.getContext && canvas.getContext("2d");
    var ready = false, india = null, others = null, projection, path, graticule;
    var worldDots = [], indiaDots = [];
    var W = 0, H = 0, dpr = 1;
    var LAYERS = ["borders", "india", "dim", "warm", "wdots", "idots", "lit"];
    // Live, drawn state. Starts on slide 1 so the first frame never flies in from nowhere.
    var state = targetOf(SLIDES[0]);
    var from = null, to = null, t0 = 0, spin = false, raf = 0, lastFrame = 0;
    // The current geo overlay and the one fading out behind it.
    var overlay = null, overlayStart = 0, leaving = null, leavingStart = 0;
    var BUILD_DELAY = MOVE_MS - 300, BUILD_MS = 1600, FADE_MS = 350;

    function targetOf(s) {
      var t = { lon: s.cam[0], lat: s.cam[1], k: s.cam[2] };
      LAYERS.forEach(function (key) { t[key] = s[key] || 0; });
      return t;
    }
    function lerp(a, b, t) { return a + (b - a) * t; }
    function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
    function clamp01(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
    function animating() { return !reducedMotion(); }

    function resize() {
      dpr = Math.min(2, window.devicePixelRatio || 1);
      W = window.innerWidth; H = window.innerHeight;
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      kick();
    }

    // Where the globe sits: right of the text on wide screens, upper half on phones.
    function frameGeometry() {
      if (W >= 900) return { cx: W * 0.62, cy: H * 0.5, r: Math.min(W * 0.3, H * 0.42) };
      return { cx: W * 0.5, cy: H * 0.3, r: Math.min(W * 0.44, H * 0.24) };
    }

    // GeoJSON written counter-clockwise (RFC 7946) reads to d3-geo as "everything except this
    // country", which would flood the globe -- flip any polygon whose area exceeds a hemisphere.
    function rewind(feature) {
      if (d3.geoArea(feature) <= 2 * Math.PI) return feature;
      var g = feature.geometry;
      if (g.type === "Polygon") g.coordinates = g.coordinates.map(function (r) { return r.slice().reverse(); });
      else if (g.type === "MultiPolygon") g.coordinates = g.coordinates.map(function (p) { return p.map(function (r) { return r.slice().reverse(); }); });
      return feature;
    }

    // Seeded so every visitor sees the same constellation (and screenshots stay comparable).
    function rng(seed) {
      var s = seed;
      return function () { s = (s * 16807) % 2147483647; return (s - 1) / 2147483646; };
    }

    // Illustrative dot fields: points scattered over land (world) and inside India. They stand
    // for "places", not real villages or members -- the slides never present them as data.
    function buildDots(world) {
      var small = W < 640, r = rng(20261202);
      var boxes = world.map(function (f) { return { f: f, b: d3.geoBounds(f) }; });
      function onLand(p) {
        for (var i = 0; i < boxes.length; i++) {
          var b = boxes[i].b;
          if (p[1] < b[0][1] || p[1] > b[1][1]) continue;
          if (b[0][0] <= b[1][0] && (p[0] < b[0][0] || p[0] > b[1][0])) continue;
          if (d3.geoContains(boxes[i].f, p)) return true;
        }
        return false;
      }
      var want = small ? 160 : 300, tries = 0;
      while (worldDots.length < want && tries++ < want * 12) {
        var p = [r() * 360 - 180, r() * 130 - 55];
        if (onLand(p)) worldDots.push({ p: p, ph: r() * 6.28 });
      }
      want = small ? 130 : 260; tries = 0;
      while (indiaDots.length < want && tries++ < want * 12) {
        var q = [68 + r() * 30, 7 + r() * 30];
        if (d3.geoContains(india, q)) indiaDots.push({ p: q, ph: r() * 6.28 });
      }
    }

    function init() {
      if (!ctx || !window.d3) return;
      function getJson(url) {
        return fetch(url).then(function (r) { if (!r.ok) throw new Error("map " + r.status); return r.json(); });
      }
      // India is drawn from india_outline.geojson -- the same official outline the homepage's
      // India map uses -- not from the world file's generic boundary. It is painted last, on top
      // of the neighbouring countries, so it is always shown whole.
      Promise.all([getJson(canvas.getAttribute("data-world-url")), getJson(canvas.getAttribute("data-india-url"))])
        .then(function (res) {
          var world = res[0].features.map(rewind);
          india = { type: "FeatureCollection", features: res[1].features.map(rewind) };
          others = { type: "FeatureCollection", features: world.filter(function (f) { return !(f.properties && f.properties.iso3 === "IND"); }) };
          projection = d3.geoOrthographic().clipAngle(90).precision(0.5);
          path = d3.geoPath(projection, ctx);
          graticule = d3.geoGraticule10();
          W = window.innerWidth; H = window.innerHeight;
          buildDots(world);
          ready = true;
          root.classList.add("qmf-globe-on");
          fallback.hidden = true;
          overlayStart = performance.now() - (BUILD_DELAY + BUILD_MS); // first slide: already built
          resize();
        })
        .catch(function (err) {
          if (window.console) console.warn("[future] globe unavailable, using static fallback:", err);
        });
    }

    function goTo(s, instant) {
      spin = !!s.spin;
      var target = targetOf(s);
      // Fly the short way round.
      while (target.lon - state.lon > 180) target.lon -= 360;
      while (target.lon - state.lon < -180) target.lon += 360;
      var now = performance.now();
      if (overlay !== (s.overlay || null)) {
        leaving = overlay; leavingStart = now;
        overlay = s.overlay || null;
        overlayStart = instant ? now - (BUILD_DELAY + BUILD_MS) : now;
      }
      if (instant) { state = target; from = to = null; kick(); return; }
      from = Object.assign({}, state);
      to = target;
      t0 = now;
      kick();
    }

    function tick(now) {
      raf = 0;
      if (from && to) {
        var t = Math.min(1, (now - t0) / MOVE_MS), e = ease(t);
        // Distant hops pull the camera back mid-flight (a gentle "fly-to" arc), so the viewer
        // sees where they are going instead of a blur of zoomed-in land.
        var dist = d3.geoDistance([from.lon, from.lat], [to.lon, to.lat]);
        var dip = Math.min(0.55, dist / 2.2) * Math.sin(Math.PI * t);
        var next = {
          lon: lerp(from.lon, to.lon, e),
          lat: lerp(from.lat, to.lat, e),
          k: Math.exp(lerp(Math.log(from.k), Math.log(to.k), e)) * (1 - dip)
        };
        LAYERS.forEach(function (key) { next[key] = lerp(from[key], to[key], e); });
        state = next;
        if (t >= 1) { state = to; from = to = null; }
      } else if (spin && animating()) {
        var dt = lastFrame ? Math.min(64, now - lastFrame) : 16;
        state.lon += dt * 0.006; // about 6 degrees a second
      }
      lastFrame = now;
      draw(now);
      var building = overlay && now - overlayStart < BUILD_DELAY + BUILD_MS;
      var fading = leaving && now - leavingStart < FADE_MS;
      var ambient = animating() && (state.wdots > 0.01 || OVERLAYS[overlay] && OVERLAYS[overlay].ambient);
      if ((from && to) || (spin && animating()) || building || fading || ambient) kick();
      else lastFrame = 0;
    }

    function kick() {
      if (!ready || raf || document.hidden) return;
      raf = requestAnimationFrame(tick);
    }

    // [x, y] on screen, or null when the point is on the far side of the globe.
    var viewCenter = [0, 0]; // the lon/lat at the middle of the visible hemisphere, set per frame
    function screen(p) {
      return d3.geoDistance(p, viewCenter) < Math.PI / 2 - 0.01 ? projection(p) : null;
    }

    function dot(x, y, r, color) {
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fill();
    }

    // A great-circle arc drawn up to `t` (0..1) of its length.
    function arc(a, b, t, color, width) {
      var ip = d3.geoInterpolate(a, b), pen = false, steps = 32;
      ctx.strokeStyle = color; ctx.lineWidth = width;
      ctx.beginPath();
      for (var i = 0; i <= steps * t; i++) {
        var q = screen(ip(i / steps));
        if (!q) { pen = false; continue; }
        if (pen) ctx.lineTo(q[0], q[1]); else ctx.moveTo(q[0], q[1]);
        pen = true;
      }
      ctx.stroke();
    }

    function label(text, x, y, alpha, align) {
      ctx.font = "600 13px Inter, system-ui, sans-serif";
      ctx.textAlign = align || "left";
      ctx.lineWidth = 4; ctx.strokeStyle = "rgba(10,10,26," + 0.85 * alpha + ")";
      ctx.strokeText(text, x, y);
      ctx.fillStyle = "rgba(245,245,220," + alpha + ")";
      ctx.fillText(text, x, y);
      ctx.textAlign = "left";
    }

    function textOf(selector) {
      var el = document.querySelector(selector);
      return el ? el.textContent.trim() : "";
    }

    // Geo-anchored overlays. Each draw(p, a, now): p = build progress 0..1, a = opacity 0..1.
    var THREAD_FROM = [[77.1, 28.75], [72.88, 19.08], [88.36, 22.57], [77.59, 12.97]];
    var THREAD_TO = [[36.82, -1.29], [31.24, 30.04], [2.35, 48.86], [-74.0, 40.71], [-46.63, -23.55], [116.4, 39.9], [151.21, -33.87], [103.82, 1.35]];
    var OVERLAYS = {
      // Slide 5: eight rings ripple out from one village; level names come from the slide's own
      // <ol class="qmf-levels"> so they translate with the page.
      rings: {
        draw: function (p, a) {
          var c = screen(DELHI_NW);
          if (!c) return;
          var names = Array.prototype.map.call(document.querySelectorAll("#qmf-levels li"), function (li) { return li.textContent.trim(); });
          var base = Math.min(W, H) * (W >= 900 ? 0.045 : 0.035);
          for (var i = 0; i < names.length; i++) {
            var s = clamp01(p * (names.length + 1) - i);
            if (s <= 0) break;
            var rr = 14 + base * i * (0.7 + 0.3 * s);
            ctx.beginPath(); ctx.arc(c[0], c[1], rr, 0, 2 * Math.PI);
            ctx.strokeStyle = "rgba(240,196,90," + a * s * (0.95 - i * 0.08) + ")";
            ctx.lineWidth = i === 0 ? 2 : 1.2;
            ctx.stroke();
            label(names[i], c[0] + rr * 0.72 + 6, c[1] - rr * 0.72, a * s);
          }
          dot(c[0], c[1], 5, "rgba(255,214,120," + a + ")");
        }
      },
      // Slide 6: threads grow from Indian cities to every inhabited continent, one after another.
      threads: {
        ambient: true,
        draw: function (p, a, now) {
          THREAD_TO.forEach(function (b, i) {
            var s = clamp01(p * 1.6 - i * 0.08);
            if (s <= 0) return;
            var src = THREAD_FROM[i % THREAD_FROM.length];
            arc(src, b, ease(s), "rgba(240,196,90," + 0.85 * a + ")", 1.4);
            if (s >= 1) {
              var q = screen(b);
              if (q) dot(q[0], q[1], 2.5 + Math.sin(now / 500 + i), "rgba(255,214,120," + a + ")");
            }
          });
        }
      },
      // Slide 7: birthplace and home joined by an arc; labels come from the ID card panel.
      pins: {
        draw: function (p, a) {
          arc(BIRTHPLACE, DELHI_NW, ease(clamp01(p * 1.4)), "rgba(240,196,90," + a + ")", 2);
          [[BIRTHPLACE, "#qmf-pin-birth"], [DELHI_NW, "#qmf-pin-home"]].forEach(function (pin, i) {
            var q = screen(pin[0]), s = clamp01(p * 3 - i * 1.2);
            if (!q || s <= 0) return;
            dot(q[0], q[1], 7, "rgba(255,153,51," + a * s + ")");
            dot(q[0], q[1], 3, "rgba(10,10,26," + a * s + ")");
            label(textOf(pin[1]), q[0] + (i ? -12 : 12), q[1] + 4, a * s, i ? "right" : "left");
          });
        }
      },
      // Slide 9: sparks of service drift into one village, which glows brighter as they land.
      karma: {
        ambient: true,
        draw: function (p, a, now) {
          var c = screen(DELHI_NW);
          if (!c) return;
          var R = Math.min(W, H) * 0.16;
          for (var i = 0; i < 9; i++) {
            var u = animating() ? ((now / 1800 + i / 9) % 1) : i / 9;
            var ang = i * 2.39 + (animating() ? now / 4000 : 0);
            var rr = R * (1 - u);
            dot(c[0] + Math.cos(ang) * rr, c[1] + Math.sin(ang) * rr, 2.6, "rgba(255,214,120," + a * p * (0.3 + 0.7 * u) + ")");
          }
          var glow = ctx.createRadialGradient(c[0], c[1], 0, c[0], c[1], 26);
          glow.addColorStop(0, "rgba(255,214,120," + 0.55 * a * p + ")");
          glow.addColorStop(1, "rgba(255,214,120,0)");
          ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(c[0], c[1], 26, 0, 2 * Math.PI); ctx.fill();
          dot(c[0], c[1], 5, "rgba(255,214,120," + a + ")");
        }
      },
      // Slide 10: the vision -- every place threaded to its neighbours.
      network: {
        draw: function (p, a) {
          ctx.globalCompositeOperation = "lighter";
          for (var i = 0; i < worldDots.length; i += 2) {
            var b = worldDots[(i * 7 + 3) % worldDots.length];
            var s = clamp01(p * 1.5 - (i / worldDots.length) * 0.5);
            if (s > 0 && d3.geoDistance(worldDots[i].p, b.p) < 0.9) arc(worldDots[i].p, b.p, s, "rgba(240,196,90," + 0.28 * a + ")", 0.8);
          }
          ctx.globalCompositeOperation = "source-over";
        }
      }
    };

    function drawDots(list, strength, now, warmth) {
      if (strength < 0.01) return;
      var tw = animating();
      var r = Math.round(lerp(176, 255, warmth)), g = Math.round(lerp(184, 204, warmth)), b = Math.round(lerp(214, 110, warmth));
      ctx.fillStyle = "rgb(" + r + "," + g + "," + b + ")";
      for (var i = 0; i < list.length; i++) {
        var q = screen(list[i].p);
        if (!q) continue;
        ctx.globalAlpha = strength * (tw && warmth < 0.5 ? 0.45 + 0.4 * Math.sin(now / 700 + list[i].ph) : 0.9);
        ctx.fillRect(q[0] - 1.2, q[1] - 1.2, 2.4, 2.4);
      }
      ctx.globalAlpha = 1;
    }

    function draw(now) {
      var g = frameGeometry(), r = g.r * state.k;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      projection.rotate([-state.lon, -state.lat]).scale(r).translate([g.cx, g.cy]);
      viewCenter = [state.lon, state.lat];

      // Halo, then ocean, lit from the upper left.
      var halo = ctx.createRadialGradient(g.cx, g.cy, r * 0.9, g.cx, g.cy, r * 1.25);
      halo.addColorStop(0, "rgba(212,175,55," + (0.1 + 0.18 * state.warm) + ")");
      halo.addColorStop(1, "rgba(212,175,55,0)");
      ctx.fillStyle = halo;
      ctx.beginPath(); ctx.arc(g.cx, g.cy, r * 1.25, 0, 2 * Math.PI); ctx.fill();

      var sea = ctx.createRadialGradient(g.cx - r * 0.35, g.cy - r * 0.35, 0, g.cx, g.cy, r);
      sea.addColorStop(0, "#17214a"); sea.addColorStop(1, "#0a0f22");
      ctx.beginPath(); path({ type: "Sphere" }); ctx.fillStyle = sea; ctx.fill();

      ctx.beginPath(); path(graticule);
      ctx.strokeStyle = "rgba(140,150,200,0.07)"; ctx.lineWidth = 1; ctx.stroke();

      // Other land: fades back as India comes forward.
      var borderStroke = "rgba(200,208,232," + (0.12 + 0.5 * state.borders) + ")";
      ctx.beginPath(); path(others);
      ctx.fillStyle = "rgba(38,48,86," + (1 - 0.55 * state.dim) + ")";
      ctx.fill();
      ctx.strokeStyle = borderStroke;
      ctx.lineWidth = 0.6 + 0.6 * state.borders;
      ctx.stroke();

      ctx.beginPath(); path(india);
      ctx.fillStyle = "rgba(38,48,86," + (1 - 0.55 * state.dim) * (1 - state.india) + ")";
      ctx.fill();
      if (state.india > 0.01) {
        ctx.fillStyle = "rgba(245,184,61," + 0.5 * state.india + ")";
        ctx.fill();
        ctx.strokeStyle = "rgba(240,196,90," + state.india + ")";
        ctx.lineWidth = 1.5;
      } else {
        ctx.strokeStyle = borderStroke;
        ctx.lineWidth = 0.6 + 0.6 * state.borders;
      }
      ctx.stroke();

      drawDots(worldDots, state.wdots, now, state.lit);
      drawDots(indiaDots, state.idots, now, 1);

      if (leaving && OVERLAYS[leaving]) {
        var fa = 1 - (now - leavingStart) / FADE_MS;
        if (fa > 0) OVERLAYS[leaving].draw(1, fa, now); else leaving = null;
      }
      if (overlay && OVERLAYS[overlay]) {
        var p = animating() ? clamp01((now - overlayStart - BUILD_DELAY) / BUILD_MS) : 1;
        if (p > 0) OVERLAYS[overlay].draw(p, 1, now);
      }

      // Rim light.
      ctx.beginPath(); path({ type: "Sphere" });
      ctx.strokeStyle = "rgba(212,175,55," + (0.25 + 0.45 * state.warm) + ")";
      ctx.lineWidth = 1.2; ctx.stroke();
    }

    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) kick(); });

    return { init: init, goTo: goTo };
  })();

  // ==================== Live numbers (slide 11) ====================
  // Reads the same /api/home/stats?scope=india the homepage hero uses. Person counts arrive
  // already suppressed by the server (1-4 -> "<5"); this only displays them, and counts up
  // numbers when the slide comes into view. If the request fails the panel stays hidden and the
  // slide's sentence still stands on its own.
  var live = (function () {
    var panel = document.getElementById("qmf-live");
    var data = null, shownFor = -1;
    var LIVE_SLIDE = 10;

    function fmt(n) { return Number(n).toLocaleString("en-US"); } // same as home.js

    function countUp(el, value) {
      if (typeof value !== "number" || reducedMotion()) { el.textContent = typeof value === "number" ? fmt(value) : String(value); return; }
      var t0 = performance.now(), dur = 1400;
      (function frame(now) {
        var t = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - t, 3);
        el.textContent = fmt(Math.round(value * e));
        if (t < 1) requestAnimationFrame(frame);
      })(t0);
    }

    function render() {
      if (!panel || !data) return;
      Array.prototype.forEach.call(panel.querySelectorAll("[data-live]"), function (el) {
        var v = data[el.getAttribute("data-live")];
        var item = el.closest(".qmf-live-item");
        if (v === undefined || v === null) { if (item) item.hidden = true; return; }
        if (item) item.hidden = false;
        // Start after the camera has landed and the slide text is in.
        el.textContent = typeof v === "number" ? "0" : String(v);
        setTimeout(function () { countUp(el, v); }, reducedMotion() ? 0 : 900);
      });
    }

    function onSlide(index) {
      if (index === LIVE_SLIDE && data && shownFor !== index) { shownFor = index; render(); }
      if (index !== LIVE_SLIDE) shownFor = -1;
    }

    function init() {
      if (!panel) return;
      fetch(panel.getAttribute("data-src"), { headers: { Accept: "application/json" } })
        .then(function (r) { if (!r.ok) throw new Error("stats " + r.status); return r.json(); })
        .then(function (json) {
          var facts = {};
          (json.facts || []).forEach(function (f) { facts[f.key] = f.value; });
          data = { total: json.total_humans, states: facts.states, villages: facts.villages };
          panel.hidden = false;
          if (current === LIVE_SLIDE) { shownFor = current; render(); }
        })
        .catch(function (err) {
          if (window.console) console.warn("[future] live numbers unavailable:", err);
        });
    }

    return { init: init, onSlide: onSlide };
  })();

  // ==================== Start ====================
  var start = slideFromHash();
  show(start === null ? 0 : start, { instant: true, updateHash: start !== null });
  globe.init();
  live.init();
})();
