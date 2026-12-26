/**
 * home_clock.js -- the homepage clock and Today's Panchang (UI/UX Phase 1, owner 2026-12-26).
 *
 * On the page: a real clock in India Standard Time (hour, minute and second hands) and three icons
 * under it: a chart, the Sun and the Moon. The Sun and Moon take the colour of the element of the
 * sign they are in today (Fire, Earth, Air, Water; the approved tattva colours) and, on hover,
 * focus or tap, show only that sign, element and house (owner 2026-12-26: no pop-up for them).
 * The chart icon opens the Today's Panchang pop-up: day, tithi, moon cycle and next Purnima/Amavasya, nakshatra,
 * sunrise/sunset, moonrise/moonset, solar and lunar month, Vikram Samvat year, a North Indian
 * 12-house chart for now, and every planet's sign, degree, nakshatra, house and motion. The homepage
 * chart is universal (owner 2026-12-26): House 1 is always Aries and House 12 Pisces, so a planet's
 * house is its sign's number. The member's own Kundali on the dashboard keeps its own first house.
 *
 * Data: GET /api/home/almanac (timebox_core.home_almanac) for New Delhi. The hands follow the
 * server's time (now_ms), so a phone set to the wrong time still shows IST. Fetched again every
 * minute while the pop-up is open, otherwise every 5 minutes and when the IST date changes.
 * Names arrive in English and go through the catalogue (zodiac.* in common, home.almanac.* in home).
 */
(function () {
  "use strict";

  var box = document.getElementById("hm-time");
  var dlg = document.getElementById("hm-sky");
  if (!box || !dlg || !window.fetch) return;

  var IST_MS = 5.5 * 3600 * 1000;
  var offset = 0;
  var data = null;
  var lastDate = null;
  var lastFetch = 0;
  var SVGNS = "http://www.w3.org/2000/svg";

  function $(id) { return document.getElementById(id); }
  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  function lang() { return (window.QM && QM.i18n && QM.i18n.lang) || document.documentElement.lang || "en"; }
  function num(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }
  // Years and small counts without a thousands separator ("2083", not "2,083").
  function plain(n) { try { return new Intl.NumberFormat(lang(), { useGrouping: false }).format(n); } catch (e) { return String(n); } }
  function slug(s) { return String(s).toLowerCase().replace(/\s+/g, "_"); }
  function term(kind, name) { return T("zodiac." + kind + "." + slug(name), name); }
  function setText(id, text) { var el = $(id); if (el) el.textContent = text; }
  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function tithiName(name) {
    var names = {
      Pratipada: T("home.almanac.tithi_pratipada", "Pratipada"), Dwitiya: T("home.almanac.tithi_dwitiya", "Dwitiya"),
      Tritiya: T("home.almanac.tithi_tritiya", "Tritiya"), Chaturthi: T("home.almanac.tithi_chaturthi", "Chaturthi"),
      Panchami: T("home.almanac.tithi_panchami", "Panchami"), Shashthi: T("home.almanac.tithi_shashthi", "Shashthi"),
      Saptami: T("home.almanac.tithi_saptami", "Saptami"), Ashtami: T("home.almanac.tithi_ashtami", "Ashtami"),
      Navami: T("home.almanac.tithi_navami", "Navami"), Dashami: T("home.almanac.tithi_dashami", "Dashami"),
      Ekadashi: T("home.almanac.tithi_ekadashi", "Ekadashi"), Dwadashi: T("home.almanac.tithi_dwadashi", "Dwadashi"),
      Trayodashi: T("home.almanac.tithi_trayodashi", "Trayodashi"), Chaturdashi: T("home.almanac.tithi_chaturdashi", "Chaturdashi"),
      Purnima: T("home.almanac.purnima", "Purnima"), Amavasya: T("home.almanac.amavasya", "Amavasya"),
    };
    return names[name] || name;
  }
  function paksha(p) { return p === "Shukla" ? T("home.almanac.shukla", "Shukla paksha") : T("home.almanac.krishna", "Krishna paksha"); }
  function elementName(e) {
    var names = { Fire: T("home.almanac.el_fire", "Agni · Fire"), Earth: T("home.almanac.el_earth", "Prithvi · Earth"),
      Air: T("home.almanac.el_air", "Vayu · Air"), Water: T("home.almanac.el_water", "Jala · Water") };
    return names[e] || e;
  }
  function elementShort(e) {
    var names = { Fire: T("home.almanac.el_fire_short", "Fire"), Earth: T("home.almanac.el_earth_short", "Earth"),
      Air: T("home.almanac.el_air_short", "Air"), Water: T("home.almanac.el_water_short", "Water") };
    return names[e] || e;
  }
  var EL_COLOUR = { Fire: "#D2582A", Earth: "#C9A227", Air: "#4C78A8", Water: "#7E95A8" };
  // Tattva shapes: Agni triangle, Prithvi square, Vayu circle, Jala crescent.
  function tattva(e) {
    var svg = document.createElementNS(SVGNS, "svg");
    svg.setAttribute("viewBox", "0 0 14 14"); svg.setAttribute("aria-hidden", "true");
    var shape;
    if (e === "Fire") { shape = document.createElementNS(SVGNS, "path"); shape.setAttribute("d", "M7 1.5L13 12.5H1z"); }
    else if (e === "Earth") { shape = document.createElementNS(SVGNS, "rect"); shape.setAttribute("x", "1.5"); shape.setAttribute("y", "1.5"); shape.setAttribute("width", "11"); shape.setAttribute("height", "11"); }
    else if (e === "Water") { shape = document.createElementNS(SVGNS, "path"); shape.setAttribute("d", "M1.5 4.5a5.5 5.5 0 0 0 11 0a5.5 2.6 0 0 1-11 0z"); }
    else { shape = document.createElementNS(SVGNS, "circle"); shape.setAttribute("cx", "7"); shape.setAttribute("cy", "7"); shape.setAttribute("r", "5.5"); }
    shape.setAttribute("fill", EL_COLOUR[e] || "#8C8C8C");
    svg.appendChild(shape);
    return svg;
  }
  function planetName(p) { return term("planet", p); }
  // "Sagittarius · Dhanu" in English; a language with its own sign name shows that name alone.
  function signRashi(sign, rashi) { var own = term("sign", sign); return own !== sign ? own : sign + " · " + rashi; }
  function vaarName(v) { return window.QM && QM.vedicDate ? QM.vedicDate.vaar(v) : v; }
  function fmtDate(iso, withTime) {
    var opts = { timeZone: "Asia/Kolkata", day: "numeric", month: withTime ? "short" : "long" };
    if (withTime) { opts.hour = "2-digit"; opts.minute = "2-digit"; opts.hourCycle = "h23"; }
    else { opts.weekday = "long"; opts.year = "numeric"; }
    try { return new Intl.DateTimeFormat(lang(), opts).format(new Date(iso)); }
    catch (e) { return new Date(iso).toDateString(); }
  }
  function riseSet(id, rs) {
    var el = $(id);
    el.textContent = "";
    [["↑", rs.rise, T("home.almanac.rise", "rise")], ["↓", rs.set, T("home.almanac.set", "set")]].forEach(function (p) {
      var s = document.createElement("span");
      var a = document.createElement("i"); a.textContent = p[0]; a.setAttribute("aria-hidden", "true");
      var sr = document.createElement("span"); sr.className = "hm-sr-only"; sr.textContent = p[2] + " ";
      s.appendChild(a); s.appendChild(sr);
      s.appendChild(document.createTextNode(p[1] || T("home.almanac.none_today", "not today")));
      el.appendChild(s);
    });
  }

  // ---- North Indian chart: fixed house cells, House 1 at the top, counted anticlockwise ----
  var CELLS = {
    1: [[200, 0], [300, 100], [200, 200], [100, 100]], 2: [[200, 0], [0, 0], [100, 100]], 3: [[0, 0], [0, 200], [100, 100]],
    4: [[0, 200], [100, 100], [200, 200], [100, 300]], 5: [[0, 400], [0, 200], [100, 300]], 6: [[0, 400], [100, 300], [200, 400]],
    7: [[200, 400], [300, 300], [200, 200], [100, 300]], 8: [[200, 400], [300, 300], [400, 400]], 9: [[400, 400], [300, 300], [400, 200]],
    10: [[400, 200], [300, 100], [200, 200], [300, 300]], 11: [[400, 200], [400, 0], [300, 100]], 12: [[400, 0], [200, 0], [300, 100]],
  };
  // Label points per house (same construction as kundali_analyser._NUMBER_POS, mirrored because
  // this chart counts houses anticlockwise).
  var LABEL_AT = { 1: [200, 30], 2: [100, 22], 3: [30, 72], 4: [34, 204], 5: [30, 336], 6: [100, 392],
    7: [200, 384], 8: [300, 392], 9: [370, 336], 10: [366, 204], 11: [370, 72], 12: [300, 22] };
  // The top and bottom corner triangles are wide and flat: their planets go just inside the label.
  var PLANETS_AT = { 2: [100, 58], 12: [300, 58], 6: [100, 350], 8: [300, 350] };
  var ABBR = { Sun: "Su", Moon: "Mo", Mars: "Ma", Mercury: "Me", Jupiter: "Ju", Venus: "Ve", Saturn: "Sa", Rahu: "Ra", Ketu: "Ke" };
  var SIGN_GLYPH = { Aries: "♈", Taurus: "♉", Gemini: "♊", Cancer: "♋", Leo: "♌", Virgo: "♍", Libra: "♎",
    Scorpio: "♏", Sagittarius: "♐", Capricorn: "♑", Aquarius: "♒", Pisces: "♓" };
  var SIGN_EL = { Aries: "Fire", Leo: "Fire", Sagittarius: "Fire", Taurus: "Earth", Virgo: "Earth", Capricorn: "Earth",
    Gemini: "Air", Libra: "Air", Aquarius: "Air", Cancer: "Water", Scorpio: "Water", Pisces: "Water" };
  function svgEl(tag, attrs, text) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function drawChart(sky) {
    var svg = $("hm-chart");
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    svg.appendChild(svgEl("polygon", { points: CELLS[1].join(" "), class: "hm-chart-asc" }));
    svg.appendChild(svgEl("rect", { x: 1, y: 1, width: 398, height: 398, class: "hm-chart-line" }));
    [[0, 0, 400, 400], [400, 0, 0, 400], [200, 0, 0, 200], [200, 0, 400, 200], [400, 200, 200, 400], [0, 200, 200, 400]].forEach(function (l) {
      svg.appendChild(svgEl("line", { x1: l[0], y1: l[1], x2: l[2], y2: l[3], class: "hm-chart-line" }));
    });
    var byHouse = {};
    sky.planets.forEach(function (p) { (byHouse[p.house] = byHouse[p.house] || []).push(p); });
    sky.houses.forEach(function (h) {
      var c = CELLS[h.n], cx = 0, cy = 0;
      c.forEach(function (pt) { cx += pt[0] / c.length; cy += pt[1] / c.length; });
      if (PLANETS_AT[h.n]) { cx = PLANETS_AT[h.n][0]; cy = PLANETS_AT[h.n][1]; }
      var kite = c.length === 4;
      // House number (= sign number on this universal chart) and the sign's glyph in its element
      // colour, in the free corner of each cell (outer tip of a kite, outer corner of a triangle),
      // clear of the chart's lines; the planets sit at the cell's centre.
      var lp = LABEL_AT[h.n];
      var lab = svgEl("text", { x: lp[0], y: lp[1], class: "hm-chart-num" });
      var gl = svgEl("tspan", { class: "hm-chart-glyph", fill: EL_COLOUR[SIGN_EL[h.sign]] }, SIGN_GLYPH[h.sign] + "\uFE0E");
      var title = svgEl("title", {}, term("sign", h.sign));
      lab.appendChild(gl); lab.appendChild(document.createTextNode(" " + num(h.n))); lab.appendChild(title);
      svg.appendChild(lab);
      var pls = byHouse[h.n] || [];
      var lines = [];
      for (var i = 0; i < pls.length; i += 2) lines.push(pls.slice(i, i + 2));
      var y0 = cy - (lines.length - 1) * 8 + (kite ? -6 : 0);
      lines.forEach(function (row, r) {
        var t = svgEl("text", { x: cx.toFixed(1), y: (y0 + r * 17 + 5).toFixed(1), class: "hm-chart-pl" });
        row.forEach(function (p, j) {
          if (j) t.appendChild(document.createTextNode(" "));
          var ts = svgEl("tspan", {}, T("home.almanac.abbr_" + p.name.toLowerCase(), ABBR[p.name]) + (p.retrograde ? "℞" : ""));
          t.appendChild(ts);
        });
        svg.appendChild(t);
      });
    });
    svg.setAttribute("aria-label", T("home.almanac.chart_aria_fixed", "Today's chart, House 1 Aries to House 12 Pisces"));
  }

  function planetRows(sky) {
    var tb = $("hm-sky-planets");
    tb.textContent = "";
    sky.planets.forEach(function (p) {
      var tr = document.createElement("tr");
      if (p.retrograde) tr.className = "is-retro";
      var c1 = document.createElement("td"); c1.textContent = planetName(p.name);
      var c2 = document.createElement("td");
      var dot = document.createElement("i"); dot.className = "hm-el-dot"; dot.style.background = EL_COLOUR[p.element]; dot.setAttribute("title", elementName(p.element));
      c2.appendChild(dot); c2.appendChild(document.createTextNode(signRashi(p.sign, p.rashi)));
      var c3 = document.createElement("td"); c3.className = "num";
      var deg = Math.floor(p.degree), min = Math.round((p.degree - deg) * 60);
      if (min === 60) { deg += 1; min = 0; }
      c3.textContent = num(deg) + "°" + pad(min) + "′";
      var c4 = document.createElement("td"); c4.textContent = term("nakshatra", p.nakshatra);
      var c5 = document.createElement("td"); c5.className = "num"; c5.textContent = num(p.house);
      var c6 = document.createElement("td");
      c6.textContent = p.retrograde ? "℞ " + T("home.almanac.retrograde", "Retrograde") : T("home.almanac.direct", "Direct");
      [c1, c2, c3, c4, c5, c6].forEach(function (c) { tr.appendChild(c); });
      tb.appendChild(tr);
    });
  }

  function render() {
    if (!data) return;
    var d = data, sky = d.sky;
    var sun = sky.planets.filter(function (p) { return p.name === "Sun"; })[0];
    var moon = sky.planets.filter(function (p) { return p.name === "Moon"; })[0];
    // The two icons on the page.
    var sunBtn = $("hm-sky-sun"), moonBtn = $("hm-sky-moon");
    sunBtn.setAttribute("data-el", sun.element);
    moonBtn.setAttribute("data-el", moon.element);
    var sunLabel = T("home.almanac.sun_in", "Sun in {sign} ({element})", { sign: term("sign", sun.sign), element: elementName(sun.element) });
    var moonLabel = T("home.almanac.moon_in", "Moon in {sign} ({element})", { sign: term("sign", moon.sign), element: elementName(moon.element) });
    // The tip on the page: "Leo · Fire", then the house (no pop-up for these two icons).
    [[sun, "hm-sky-sun-tip"], [moon, "hm-sky-moon-tip"]].forEach(function (it) {
      var tip = $(it[1]), p = it[0];
      tip.textContent = "";
      var b = document.createElement("b");
      b.textContent = term("sign", p.sign) + " · " + elementShort(p.element);
      var h = document.createElement("span");
      h.textContent = T("home.almanac.house_n", "House {n}", { n: num(p.house) }) + (p.retrograde ? " · ℞" : "");
      tip.appendChild(b); tip.appendChild(h);
    });

    // The pop-up.
    setText("hm-sky-when", fmtDate(d.date + "T12:00:00+05:30", false) + " · " + vaarName(d.vaar));
    var els = $("hm-sky-elements");
    els.textContent = "";
    [[sunLabel, sun.element], [moonLabel, moon.element],
     [T("home.almanac.rising_in", "Rising at New Delhi now: {sign} ({element})", { sign: term("sign", sky.ascendant.sign), element: elementName(sky.ascendant.element) }), sky.ascendant.element]
    ].forEach(function (it) {
      var li = document.createElement("li");
      li.appendChild(tattva(it[1]));
      li.appendChild(document.createTextNode(it[0]));
      els.appendChild(li);
    });
    if (window.QM && QM.vedicDate && d.vedic) {
      setText("hm-vedic-line", QM.vedicDate.line(d.vedic));
      setText("hm-vedic-since", "(" + QM.vedicDate.since(d.vedic) + ", " + T("home.almanac.new_delhi", "New Delhi") + ")");
    }
    setText("hm-pan-day", fmtDate(d.date + "T12:00:00+05:30", false) + " · " + vaarName(d.vaar));
    setText("hm-pan-tithi", paksha(d.tithi.paksha) + " " + tithiName(d.tithi.name));
    var cyc = $("hm-pan-cycle");
    cyc.textContent = T("home.almanac.cycle_name", "{start} Purnima to {end} Amavasya",
      { start: term("lunar_month", d.cycle.start_month), end: term("lunar_month", d.cycle.end_month) });
    var next = document.createElement("small");
    next.textContent = d.next_phase.phase === "Purnima"
      ? T("home.almanac.next_purnima", "Next Purnima {when}", { when: fmtDate(d.next_phase.at, true) })
      : T("home.almanac.next_amavasya", "Next Amavasya {when}", { when: fmtDate(d.next_phase.at, true) });
    cyc.appendChild(next);
    setText("hm-pan-nak", term("nakshatra", d.nakshatra.name) + " · " + T("home.almanac.pada", "pada {n}", { n: num(d.nakshatra.pada) }));
    riseSet("hm-pan-sun", d.sun);
    riseSet("hm-pan-moon", d.moon);
    setText("hm-pan-solar", term("sign", d.solar_month.sign) !== d.solar_month.sign ? term("sign", d.solar_month.sign)
      : d.solar_month.rashi + " (" + d.solar_month.sign + ")");
    // 2026-12-26: purnimanta month of the Vedic day, as in the Vedic date line and on the dashboard.
    if (d.vedic) {
      var vm = term("lunar_month", d.vedic.month);
      if (d.vedic.adhika) vm = T("common.vedic.adhika", "Adhika {month}", { month: vm });
      setText("hm-pan-lunar", vm + " · " + T("home.almanac.purnimanta", "month ending at Purnima"));
    } else setText("hm-pan-lunar", term("lunar_month", d.lunar_month) + " · " + T("home.almanac.amanta", "month ending at Amavasya"));
    setText("hm-pan-year", T("home.almanac.year_value", "Vikram Samvat {vs} · {ce} CE",
      { vs: String(d.vedic ? d.vedic.vikram_samvat : d.year.vikram_samvat), ce: String(d.year.ce) }));
    drawChart(sky);
    planetRows(sky);
    box.hidden = false;
  }

  var vedicTried = null;
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var hands = Array.prototype.slice.call(box.querySelectorAll("[data-hand]"));
  function tick() {
    var ist = new Date(Date.now() + offset + IST_MS);   // read with getUTC* = IST wall time
    var h = ist.getUTCHours(), m = ist.getUTCMinutes(), s = ist.getUTCSeconds();
    var deg = { h: (h % 12) * 30 + m * 0.5, m: m * 6 + s * 0.1, s: s * 6 };
    hands.forEach(function (el) { el.setAttribute("transform", "rotate(" + deg[el.getAttribute("data-hand")] + " 50 50)"); });
    setText("hm-time-digital", pad(h) + ":" + pad(m) + ":" + pad(s));
    // Owner 2026-12-26: the date with the clock, as DD-MMM-YYYY (26-Dec-2026), in India time.
    setText("hm-date", pad(ist.getUTCDate()) + "-" + MON[ist.getUTCMonth()] + "-" + ist.getUTCFullYear());
    if (s === 0 || !lastDate) $("hm-dial").setAttribute("aria-label", T("home.almanac.clock_aria", "Clock: {time} India Standard Time", { time: pad(h) + ":" + pad(m) }));
    var ymd = ist.getUTCFullYear() + "-" + pad(ist.getUTCMonth() + 1) + "-" + pad(ist.getUTCDate());
    signChanges(Date.now() + offset);
    // The Vedic day turns at sunrise: fetch the new date a minute after it (the server caches per minute).
    if (data && data.vedic && Date.now() + offset > data.vedic.until_ms + 61000 && vedicTried !== data.vedic.until_ms) {
      vedicTried = data.vedic.until_ms; load();   // once per sunrise; the 5-minute refresh covers a failed try
    }
    var every = dlg.open ? 60 * 1000 : 5 * 60 * 1000;
    if ((lastDate && ymd !== lastDate) || Date.now() - lastFetch > every) load();
    lastDate = ymd;
  }

  // Owner 2026-12-26: the Sun and Moon icons change colour at the exact moment they enter a new
  // sign, while the page stays open (e.g. Moon Cancer -> Leo: Water blue -> Fire red). The server
  // sends when that happens (sky.changes); the clock tick switches the icon on that second, then
  // fetches the fresh sky.
  var SIGN_ORDER = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
  function signChanges(nowMs) {
    if (!data || !data.sky || !data.sky.changes) return;
    var changed = false;
    Object.keys(data.sky.changes).forEach(function (name) {
      var c = data.sky.changes[name];
      if (!c || nowMs < c.at_ms) return;
      data.sky.planets.forEach(function (p) {
        if (p.name !== name) return;
        p.sign = c.sign; p.element = c.element; p.house = SIGN_ORDER.indexOf(c.sign) + 1; p.degree = 0;
      });
      delete data.sky.changes[name];
      changed = true;
    });
    if (changed) { render(); setTimeout(load, 2000); }
  }

  function load() {
    lastFetch = Date.now();
    return fetch("/api/home/almanac", { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { offset = d.now_ms - Date.now(); data = d; render(); })
      .catch(function () { /* keep the last Panchang; the clock keeps running */ });
  }

  function open() {
    if (typeof dlg.showModal !== "function") return;
    if (Date.now() - lastFetch > 60 * 1000) load();
    dlg.showModal();
  }
  $("hm-sky-chart").addEventListener("click", open);
  // Sun and Moon: hover or keyboard focus shows the tip (CSS); a tap or click pins it until the
  // next tap elsewhere, which is how touch screens see it.
  var tipBtns = [$("hm-sky-sun"), $("hm-sky-moon")];
  function pin(btn, on) { btn.classList.toggle("is-tip", on); btn.setAttribute("aria-expanded", on ? "true" : "false"); }
  tipBtns.forEach(function (btn) {
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var on = !btn.classList.contains("is-tip");
      tipBtns.forEach(function (b) { pin(b, false); });
      pin(btn, on);
    });
  });
  document.addEventListener("click", function () { tipBtns.forEach(function (b) { pin(b, false); }); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") tipBtns.forEach(function (b) { pin(b, false); }); });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
  document.addEventListener("qm-lang", render);

  load();
  tick();
  setInterval(tick, 1000);
})();
