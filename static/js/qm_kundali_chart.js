/**
 * qm_kundali_chart.js -- one North Indian 12-house chart for every page (owner 2026-12-26).
 *
 * Each house is filled with the colour of the element of the sign it holds (the approved tattva
 * tones: Agni/Fire #D2582A, Prithvi/Earth #C9A227, Vayu/Air #A8D08D, Jala/Water #3D7FD1), so the
 * four triangles of Fire, Earth, Air and Water can be seen at a glance. Each house also carries the
 * element's tattva shape (Fire triangle, Earth square, Air circle, Water crescent) and the sign's
 * number and name, so the chart does not rely on colour alone. Planets are written in full, in the
 * page's language, on white tags with kumkum text; retrograde planets carry ℞ and a dashed
 * border, and the Ascendant (Lagna, the sign rising in the east) gets a haldi gold tag.
 *
 * The house cells are fixed: House 1 at the top, counted anticlockwise (North Indian style). The
 * number in each house is its SIGN's number (Aries 1 ... Pisces 12), as in a printed kundali.
 *
 *   QM.kundaliChart.draw(svg, {
 *     houses:  [{n: 1, sign: "Aries"}, ...],            // 12 entries, house number -> sign
 *     planets: [{name: "Sun", house: 9, retro: false}],  // English planet names
 *     ascHouse: 1,                                       // house of the Ascendant (gold tag), or none
 *     aria:    "Today's chart ..."                       // label read by screen readers
 *   });
 *   QM.kundaliChart.legend(element, {asc: true, retro: true}); // the key under the chart
 *
 * Used by the homepage Panchang pop-up (home_clock.js; House 1 always Aries), the dashboard
 * Time-box "Planets today" (houses from the sign rising at the member's place) and the member's
 * Kundali (houses from the member's own birth chart).
 */
(function () {
  "use strict";
  var QM = window.QM = window.QM || {};
  var NS = "http://www.w3.org/2000/svg";

  var SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
  var ELEMENT = { Aries: "Fire", Leo: "Fire", Sagittarius: "Fire", Taurus: "Earth", Virgo: "Earth", Capricorn: "Earth",
    Gemini: "Air", Libra: "Air", Aquarius: "Air", Cancer: "Water", Scorpio: "Water", Pisces: "Water" };
  // Base tone (the tattva colour), and a lighter tone for the centre of each house's gradient.
  // Owner 2026-12-26 (second pass): Vayu/Air sage green and Jala/Water clear blue, so the two are
  // easy to tell apart (also for colour-blind readers); labels are black on these fills.
  var TONE = {
    Fire: { base: "#D2582A", light: "#EC9A72" },
    Earth: { base: "#C9A227", light: "#E6CB6E" },
    Air: { base: "#A8D08D", light: "#CDE6BC" },
    Water: { base: "#3D7FD1", light: "#8DB8EA" },
  };
  var KUMKUM = "#7B1E1E", HALDI = "#F2B705";

  // House cells on a 400 x 400 square (same construction as the earlier charts).
  var CELLS = {
    1: [[200, 0], [300, 100], [200, 200], [100, 100]], 2: [[200, 0], [0, 0], [100, 100]], 3: [[0, 0], [0, 200], [100, 100]],
    4: [[0, 200], [100, 100], [200, 200], [100, 300]], 5: [[0, 400], [0, 200], [100, 300]], 6: [[0, 400], [100, 300], [200, 400]],
    7: [[200, 400], [300, 300], [200, 200], [100, 300]], 8: [[200, 400], [300, 300], [400, 400]], 9: [[400, 400], [300, 300], [400, 200]],
    10: [[400, 200], [300, 100], [200, 200], [300, 300]], 11: [[400, 200], [400, 0], [300, 100]], 12: [[400, 0], [200, 0], [300, 100]],
  };
  // Where each house's block (label, then planet tags) sits: centre x, centre y, widest row, and
  // the tallest the block may be before the type gets smaller.
  var SLOT = {
    1: [200, 96, 132, 150], 4: [100, 200, 132, 150], 7: [200, 304, 132, 150], 10: [300, 200, 132, 150],
    2: [100, 38, 116, 62], 12: [300, 38, 116, 62], 6: [100, 362, 116, 62], 8: [300, 362, 116, 62],
    3: [34, 100, 60, 120], 5: [34, 300, 60, 120], 9: [366, 300, 60, 120], 11: [366, 100, 60, 120],
  };

  function T(key, fallback, vars) {
    if (QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  function num(n) { return QM.i18n && QM.i18n.fmtNum ? QM.i18n.fmtNum(n) : String(n); }
  function slug(s) { return String(s).toLowerCase().replace(/\s+/g, "_"); }
  function term(kind, name) { return T("zodiac." + kind + "." + slug(name), name); }
  function el(tag, attrs, text) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) if (attrs[k] !== undefined) e.setAttribute(k, attrs[k]);
    if (text !== undefined) e.textContent = text;
    return e;
  }

  // Text width: measured in a hidden SVG on the page (works while the chart's own dialog is
  // closed), with an estimate as a fallback.
  var meter = null;
  function width(text, size, weight) {
    try {
      if (!meter) {
        meter = el("svg", { width: "0", height: "0", "aria-hidden": "true" });
        meter.style.cssText = "position:absolute;left:-9999px;top:0;visibility:hidden";
        meter.appendChild(el("text", { class: "qmk-measure" }));
        document.body.appendChild(meter);
      }
      var t = meter.firstChild;
      t.setAttribute("font-size", size); t.setAttribute("font-weight", weight || "400");
      t.textContent = text;
      var w = t.getComputedTextLength();
      if (w > 0) return w;
    } catch (e) { /* fall through */ }
    return String(text).length * size * 0.6;
  }

  // Tattva shape centred on (x, y), size s.
  function tattva(element, x, y, s, attrs) {
    var h = s / 2, shape;
    if (element === "Fire") shape = el("path", { d: "M" + x + " " + (y - h) + "L" + (x + h) + " " + (y + h * 0.8) + "H" + (x - h) + "Z" });
    else if (element === "Earth") shape = el("rect", { x: x - h * 0.85, y: y - h * 0.85, width: s * 0.85, height: s * 0.85 });
    else if (element === "Water") shape = el("path", { d: "M" + (x - h) + " " + (y - h * 0.3) + "a" + h + " " + h + " 0 0 0 " + s + " 0a" + h + " " + (h * 0.5) + " 0 0 1 -" + s + " 0z" });
    else shape = el("circle", { cx: x, cy: y, r: h * 0.9 });
    for (var k in attrs) shape.setAttribute(k, attrs[k]);
    return shape;
  }

  function defs(svg, uid) {
    var d = el("defs", {});
    Object.keys(TONE).forEach(function (e) {
      var g = el("radialGradient", { id: uid + "-" + e, cx: "50%", cy: "50%", r: "75%" });
      g.appendChild(el("stop", { offset: "0%", "stop-color": TONE[e].light }));
      g.appendChild(el("stop", { offset: "100%", "stop-color": TONE[e].base }));
      d.appendChild(g);
    });
    svg.appendChild(d);
  }

  var uidCount = 0;
  function draw(svg, opts) {
    if (!svg) return;
    var uid = svg.getAttribute("data-qmk") || ("qmk" + (++uidCount));
    svg.setAttribute("data-qmk", uid);
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    svg.setAttribute("viewBox", "-6 -6 412 412");
    svg.classList.add("qmk-chart");
    defs(svg, uid);

    var signOf = {};
    (opts.houses || []).forEach(function (h) { signOf[h.n] = h.sign; });
    var byHouse = {};
    (opts.planets || []).forEach(function (p) { (byHouse[p.house] = byHouse[p.house] || []).push(p); });

    // Frame: kumkum outer line with a thin haldi gold line inside (pothi double margin).
    svg.appendChild(el("rect", { x: -4, y: -4, width: 408, height: 408, fill: "#FFFFFF", stroke: KUMKUM, "stroke-width": 3 }));

    // 1. The twelve coloured houses.
    for (var n = 1; n <= 12; n++) {
      var sign = signOf[n] || SIGNS[n - 1];
      var e = ELEMENT[sign];
      var g = el("g", { class: "qmk-house qmk-" + e.toLowerCase(), "data-house": n });
      var pts = byHouse[n] || [];
      var names = pts.map(function (p) { return term("planet", p.name) + (p.retro ? " ℞" : ""); });
      g.appendChild(el("title", {}, T("common.chart.house_title", "House {n}: {sign} ({element}). {planets}", {
        n: num(n), sign: term("sign", sign), element: term("element", e),
        planets: names.length ? names.join(", ") : T("common.chart.no_planet", "No planet"),
      })));
      g.appendChild(el("polygon", { points: CELLS[n].join(" "), fill: "url(#" + uid + "-" + e + ")" }));
      svg.appendChild(g);
    }
    // 2. White lines between the houses, then the gold inner frame.
    var lines = el("g", { stroke: "#FFFFFF", "stroke-width": 3, "stroke-linecap": "round", fill: "none" });
    [[0, 0, 400, 400], [400, 0, 0, 400]].forEach(function (l) {
      lines.appendChild(el("line", { x1: l[0], y1: l[1], x2: l[2], y2: l[3] }));
    });
    lines.appendChild(el("polygon", { points: "200,0 400,200 200,400 0,200" }));
    svg.appendChild(lines);
    svg.appendChild(el("rect", { x: 0, y: 0, width: 400, height: 400, fill: "none", stroke: HALDI, "stroke-width": 2 }));

    // 3. Each house's label and planets.
    for (var h = 1; h <= 12; h++) block(svg, h, signOf[h] || SIGNS[h - 1], byHouse[h] || [], opts.ascHouse === h);

    svg.setAttribute("role", "img");
    if (opts.aria) svg.setAttribute("aria-label", opts.aria);
  }

  function block(svg, h, sign, planets, isAsc) {
    var e = ELEMENT[sign], slot = SLOT[h];
    var cx = slot[0], cy = slot[1], maxW = slot[2], maxH = slot[3];
    var signNo = num(SIGNS.indexOf(sign) + 1), signName = term("sign", sign);

    // Tags: the Ascendant first, then the planets.
    var tags = [];
    if (isAsc) tags.push({ text: term("planet", "Ascendant"), lagna: true });
    planets.forEach(function (p) { tags.push({ text: term("planet", p.name) + (p.retro ? " ℞" : ""), retro: p.retro }); });

    // Try the largest type first; step down until the block fits its house.
    var sizes = [13.5, 12.5, 11.5, 10.5, 9.5];
    var lay = null;
    for (var s = 0; s < sizes.length; s++) {
      lay = layout(tags, sizes[s], maxW, signNo, signName);
      if (lay.h <= maxH && lay.fitsW) break;
    }
    var y = cy - lay.h / 2;
    var g = el("g", { class: "qmk-block", "aria-hidden": "true" });

    // Label: tattva shape, sign number (bold), sign name -- black, with a faint white halo.
    var ls = lay.labelSize;
    lay.labelLines.forEach(function (line, i) {
      var ly = y + ls * 0.85 + i * (ls + 2);
      var lw = line.w, x0 = cx - lw / 2;
      if (line.shape) {
        g.appendChild(tattva(e, x0 + ls * 0.4, ly - ls * 0.33, ls * 0.8,
          { fill: "#FFFFFF", stroke: "#111111", "stroke-width": 1.4 }));
        x0 += ls * 0.8 + 4;
      }
      var t = el("text", { x: x0, y: ly, "font-size": ls, class: "qmk-label", fill: "#111111", stroke: "rgba(255,255,255,0.7)",
        "stroke-width": 2.5, "stroke-linejoin": "round", "paint-order": "stroke" });
      if (line.num) t.appendChild(el("tspan", { "font-weight": "700" }, line.num + (line.name ? " " : "")));
      if (line.name) t.appendChild(el("tspan", { "font-weight": "600" }, line.name));
      g.appendChild(t);
    });
    y += lay.labelH + (lay.rows.length ? 5 : 0);

    // Planet tags, row by row, each row centred.
    var th = lay.size + 7;
    lay.rows.forEach(function (row) {
      var rw = row.reduce(function (a, t) { return a + t.w; }, 0) + (row.length - 1) * 4;
      var x = cx - rw / 2;
      row.forEach(function (t) {
        g.appendChild(el("rect", { x: x.toFixed(1), y: y.toFixed(1), width: t.w.toFixed(1), height: th, rx: 2,
          fill: t.lagna ? HALDI : "#FFFFFF", stroke: KUMKUM, "stroke-width": t.lagna ? 1.4 : 1,
          "stroke-dasharray": t.retro ? "3 2" : undefined, class: "qmk-tag" }));
        g.appendChild(el("text", { x: (x + t.w / 2).toFixed(1), y: (y + th / 2 + lay.size * 0.36).toFixed(1),
          "font-size": lay.size, "font-weight": "700", fill: KUMKUM, "text-anchor": "middle", class: "qmk-planet" }, t.text));
        x += t.w + 4;
      });
      y += th + 3;
    });
    svg.appendChild(g);
  }

  function layout(tags, size, maxW, signNo, signName) {
    var labelSize = Math.max(10.5, size - 0.5);
    var shapeW = labelSize * 0.8 + 4;
    var full = shapeW + width(signNo + " " + signName, labelSize, "700");
    var labelLines = full <= maxW
      ? [{ shape: true, num: signNo, name: signName, w: full }]
      : [{ shape: true, num: signNo, w: shapeW + width(signNo, labelSize, "700") },
         { name: signName, w: width(signName, labelSize, "600") }];
    var labelH = labelLines.length * (labelSize + 2);
    var fitsW = labelLines.every(function (l) { return l.w <= maxW + 6; });
    var rows = [], row = [], rw = 0;
    tags.forEach(function (t) {
      var w = width(t.text, size, "700") + 10;
      t = { text: t.text, lagna: t.lagna, retro: t.retro, w: w };
      if (w > maxW) fitsW = false;
      if (row.length && rw + 4 + w > maxW) { rows.push(row); row = []; rw = 0; }
      row.push(t); rw += (row.length > 1 ? 4 : 0) + w;
    });
    if (row.length) rows.push(row);
    var h = labelH + (rows.length ? 5 + rows.length * (size + 10) - 3 : 0);
    return { size: size, labelSize: labelSize, labelLines: labelLines, labelH: labelH, rows: rows, h: h, fitsW: fitsW };
  }

  // The key under a chart: the four elements with their shapes and signs, ℞ and the Lagna tag.
  function legend(box, opts) {
    if (!box) return;
    opts = opts || {};
    box.textContent = "";
    box.classList.add("qmk-legend");
    ["Fire", "Earth", "Air", "Water"].forEach(function (e) {
      var item = document.createElement("span");
      item.className = "qmk-key";
      var sw = el("svg", { viewBox: "0 0 20 20", width: "20", height: "20", "aria-hidden": "true" });
      sw.appendChild(el("rect", { x: 0, y: 0, width: 20, height: 20, fill: TONE[e].base }));
      sw.appendChild(tattva(e, 10, 10.6, 11, { fill: "#FFFFFF", stroke: "#111111", "stroke-width": 1 }));
      item.appendChild(sw);
      var b = document.createElement("b");
      b.textContent = term("element", e);
      item.appendChild(b);
      var signs = SIGNS.filter(function (s) { return ELEMENT[s] === e; })
        .map(function (s) { return num(SIGNS.indexOf(s) + 1) + " " + term("sign", s); });
      item.appendChild(document.createTextNode(" " + signs.join(", ")));
      box.appendChild(item);
    });
    if (opts.retro !== false) {
    var r = document.createElement("span");
    r.className = "qmk-key qmk-key-tag";
    var rt = document.createElement("i"); rt.className = "qmk-tag-sample is-retro"; rt.textContent = "℞";
    r.appendChild(rt);
    r.appendChild(document.createTextNode(" " + T("common.chart.retro_key", "Retrograde (moving backwards)")));
    box.appendChild(r);
    }
    if (opts.asc) {
      var l = document.createElement("span");
      l.className = "qmk-key qmk-key-tag";
      var lt = document.createElement("i"); lt.className = "qmk-tag-sample is-lagna"; lt.textContent = term("planet", "Ascendant");
      l.appendChild(lt);
      l.appendChild(document.createTextNode(" " + T("common.chart.asc_key", "Lagna: the sign rising in the east")));
      box.appendChild(l);
    }
    var nb = document.createElement("span");
    nb.className = "qmk-key qmk-key-note";
    nb.textContent = T("common.chart.number_key", "The number in each house is its sign's number (Aries 1 to Pisces 12).");
    box.appendChild(nb);
  }

  QM.kundaliChart = { draw: draw, legend: legend, ELEMENT: ELEMENT, TONE: TONE };
})();
