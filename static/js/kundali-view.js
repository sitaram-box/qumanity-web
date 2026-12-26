/**
 * kundali-view.js — the "private account kundali view" (Part 10 checklist
 * item): fetches a previously-registered user's saved kundali and renders
 * it, independent of the registration wizard's in-memory state.
 *
 * Localization (plan Step 8): signs, planets, elements and nakshatras arrive in English from the
 * server and are shown through the catalog ("zodiac.<kind>.<name>", seeded from
 * static/data/zodiac_terms_i18n.json). The summary is built here from the same fields, so it reads
 * in the page's language; the server's English kundali_summary stays for the phone app.
 */
(function () {
  "use strict";

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }
  function term(kind, name) {
    return name ? T("zodiac." + kind + "." + String(name).toLowerCase().replace(/\s+/g, "_"), name) : name;
  }

  var zodiac = null;

  function summary(z) {
    var vars = { sign: term("sign", z.sun_sign), element: term("element", z.sun_element), moon: term("sign", z.moon_sign),
      nakshatra: term("nakshatra", z.moon_nakshatra), ascendant: term("sign", z.ascendant_sign) };
    var parts = [z.moon_nakshatra ? T("dash.kundali_page.summary_moon_nak", "You are a {sign} ({element}) with a {moon} Moon in {nakshatra} nakshatra.", vars)
      : T("dash.kundali_page.summary_moon", "You are a {sign} ({element}) with a {moon} Moon.", vars)];
    if (z.ascendant_sign) parts.push(T("dash.kundali_page.summary_asc", "Your ascendant (rising sign) is {ascendant}.", vars));
    parts.push(T("dash.kundali_page.summary_element", "Your birth-date element is {element} — this anchors your place in Qumanity's elemental governance cycle, independent of your Vedic kundali above.", vars));
    return parts.join(" ");
  }

  function render(z) {
    document.getElementById("k-sun-sign").textContent = term("sign", z.sun_sign);
    document.getElementById("k-sun-element").textContent = term("element", z.sun_element);
    document.getElementById("k-moon-sign").textContent = term("sign", z.moon_sign);
    document.getElementById("k-moon-nakshatra").textContent = term("nakshatra", z.moon_nakshatra);
    document.getElementById("k-ascendant").textContent = term("sign", z.ascendant_sign);
    // No recorded birth time: the rising sign is not known, so its line is hidden (2026-12-26).
    document.getElementById("k-ascendant").parentNode.hidden = z.birth_time_known === false;
    document.getElementById("k-summary-text").textContent = z.sun_sign ? summary(z) : (z.kundali_summary || "");

    var list = document.getElementById("k-planetary-list");
    list.innerHTML = "";
    Object.keys(z.planetary_positions || {}).forEach(function (name) {
      var p = z.planetary_positions[name];
      var li = document.createElement("li");
      li.textContent = term("planet", name) + ": " + term("sign", p.sign) + " (" + N(p.degree) + "°)";
      list.appendChild(li);
    });

    var precision = z.birth_chart && z.birth_chart.ephemeris ? z.birth_chart.ephemeris.location_precision : null;
    var precisionText = precision ? T("dash.kundali_page.precision." + precision, precision.replace(/_/g, " ")) : "";
    document.getElementById("k-precision-note").textContent = precision
      ? T("dash.kundali_page.precision_note", "Ascendant & houses used a {precision} birth location — approximate, not your exact birthplace.", { precision: precisionText })
      : "";
  }

  fetch("/api/user/zodiac/" + window.QM_USER_ID)
    .then(function (r) { return r.json(); })
    .then(function (z) { zodiac = z; render(z); })
    .catch(function (err) {
      console.error("Failed to load kundali", err);
    });

  // "qm-lang": the page's words loaded, or the language was switched.
  document.addEventListener("qm-lang", function () { if (zodiac) render(zodiac); });
})();
