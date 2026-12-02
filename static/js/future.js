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
 *
 * Without JavaScript the slides are plain scrolling sections (html.qmf-no-js in future.css).
 * If d3 or the map file fails to load, the deck still works over a static CSS orb.
 * prefers-reduced-motion: the camera jumps instead of flying, text crossfades, no idle spin.
 */
(function () {
  "use strict";

  // ==================== Slide states (same order as the <section>s in future.html) ====================
  // cam: [longitude, latitude, zoom] -- zoom 1 shows the whole Earth.
  // borders: 0 faint .. 1 hard country lines.  india: 0..1 gold highlight.  dim: 0..1 how far the
  // rest of the land fades back.  warm: 0..1 gold rim on the globe.  spin: slow idle rotation.
  var DELHI_NW = [77.1, 28.75]; // North West Delhi Q-Map pilot -- same centre qmap.js uses
  var SLIDES = [
    { name: "Now",              cam: [40, 12, 1],                          borders: 0,   india: 0,   dim: 0,   warm: 0,   spin: true },
    { name: "Fragmentation",    cam: [30, 24, 1.3],                        borders: 1,   india: 0,   dim: 0,   warm: 0 },
    { name: "Opacity",          cam: [-10, 32, 1.3],                       borders: 0.6, india: 0,   dim: 0.4, warm: 0 },
    { name: "Where it begins",  cam: [80, 22, 2.8],                        borders: 0.3, india: 1,   dim: 0.7, warm: 0.4 },
    { name: "Village to Earth", cam: [DELHI_NW[0], DELHI_NW[1], 4.5],       borders: 0.3, india: 1,   dim: 0.7, warm: 0.4 },
    { name: "One open record",  cam: [60, 20, 1.3],                        borders: 0.2, india: 1,   dim: 0.3, warm: 0.6 },
    { name: "Identity",         cam: [79, 27.5, 4],                        borders: 0.3, india: 1,   dim: 0.7, warm: 0.6 },
    { name: "Councils",         cam: [80, 22, 2.8],                        borders: 0.3, india: 1,   dim: 0.7, warm: 0.6 },
    { name: "Karma",            cam: [DELHI_NW[0], DELHI_NW[1], 4],        borders: 0.3, india: 1,   dim: 0.7, warm: 0.6 },
    { name: "2126",             cam: [20, 15, 1],                          borders: 0,   india: 0.5, dim: 0,   warm: 1,   spin: true },
    { name: "Today",            cam: [80, 22, 2.4],                        borders: 0.3, india: 1,   dim: 0.6, warm: 0.8 },
    { name: "Your part",        cam: [80, 22, 1.6],                        borders: 0.2, india: 1,   dim: 0.4, warm: 1 }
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
    announce.textContent = "Slide " + (index + 1) + " of " + N + ": " + (title ? title.textContent : "");
    if (opts.updateHash !== false && history.replaceState) {
      history.replaceState(null, "", "#" + (index + 1));
    }
    closeRail();
    globe.goTo(SLIDES[index], !!opts.instant || reducedMotion());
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
    var ready = false, world = null, india = null, others = null, projection, path, graticule;
    var W = 0, H = 0, dpr = 1;
    // Live, drawn state. Starts on slide 1 so the first frame never flies in from nowhere.
    var state = { lon: SLIDES[0].cam[0], lat: SLIDES[0].cam[1], k: SLIDES[0].cam[2], borders: 0, india: 0, dim: 0, warm: 0 };
    var from = null, to = null, t0 = 0, spin = false, raf = 0, lastFrame = 0;

    function lerp(a, b, t) { return a + (b - a) * t; }
    function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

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
          world = res[0].features.map(rewind);
          india = { type: "FeatureCollection", features: res[1].features.map(rewind) };
          others = { type: "FeatureCollection", features: world.filter(function (f) { return !(f.properties && f.properties.iso3 === "IND"); }) };
          projection = d3.geoOrthographic().clipAngle(90).precision(0.5);
          path = d3.geoPath(projection, ctx);
          graticule = d3.geoGraticule10();
          ready = true;
          root.classList.add("qmf-globe-on");
          fallback.hidden = true;
          resize();
        })
        .catch(function (err) {
          if (window.console) console.warn("[future] globe unavailable, using static fallback:", err);
        });
    }

    function goTo(s, instant) {
      spin = !!s.spin;
      var target = { lon: s.cam[0], lat: s.cam[1], k: s.cam[2], borders: s.borders, india: s.india, dim: s.dim, warm: s.warm };
      // Fly the short way round.
      while (target.lon - state.lon > 180) target.lon -= 360;
      while (target.lon - state.lon < -180) target.lon += 360;
      if (instant) { state = target; from = to = null; kick(); return; }
      from = Object.assign({}, state);
      to = target;
      t0 = performance.now();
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
        state = {
          lon: lerp(from.lon, to.lon, e),
          lat: lerp(from.lat, to.lat, e),
          k: Math.exp(lerp(Math.log(from.k), Math.log(to.k), e)) * (1 - dip),
          borders: lerp(from.borders, to.borders, e),
          india: lerp(from.india, to.india, e),
          dim: lerp(from.dim, to.dim, e),
          warm: lerp(from.warm, to.warm, e)
        };
        if (t >= 1) { state = to; from = to = null; }
      } else if (spin && !reducedMotion()) {
        var dt = lastFrame ? Math.min(64, now - lastFrame) : 16;
        state.lon += dt * 0.006; // about 6 degrees a second
      }
      lastFrame = now;
      draw();
      if ((from && to) || (spin && !reducedMotion())) kick();
      else lastFrame = 0;
    }

    function kick() {
      if (!ready || raf || document.hidden) return;
      raf = requestAnimationFrame(tick);
    }

    function draw() {
      var g = frameGeometry(), r = g.r * state.k;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      projection.rotate([-state.lon, -state.lat]).scale(r).translate([g.cx, g.cy]);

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
      ctx.beginPath(); path(others);
      ctx.fillStyle = "rgba(38,48,86," + (1 - 0.55 * state.dim) + ")";
      ctx.fill();
      ctx.strokeStyle = "rgba(200,208,232," + (0.12 + 0.5 * state.borders) + ")";
      ctx.lineWidth = 0.6 + 0.6 * state.borders;
      ctx.stroke();

      if (india) {
        ctx.beginPath(); path(india);
        ctx.fillStyle = "rgba(38,48,86," + (1 - 0.55 * state.dim) * (1 - state.india) + ")";
        ctx.fill();
        if (state.india > 0.01) {
          ctx.fillStyle = "rgba(245,184,61," + 0.5 * state.india + ")";
          ctx.fill();
          ctx.strokeStyle = "rgba(240,196,90," + state.india + ")";
          ctx.lineWidth = 1.5;
          ctx.stroke();
        } else {
          ctx.strokeStyle = "rgba(200,208,232," + (0.12 + 0.5 * state.borders) + ")";
          ctx.lineWidth = 0.6 + 0.6 * state.borders;
          ctx.stroke();
        }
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

  // ==================== Start ====================
  var start = slideFromHash();
  show(start === null ? 0 : start, { instant: true, updateHash: start !== null });
  globe.init();
})();
