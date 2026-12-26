/**
 * qm_vedic_date.js -- one line with today's Vedic date (owner 2026-12-26), shared by the homepage
 * Panchang pop-up and the dashboard time-box, so the two always read the same way:
 *   विक्रम संवत् 2083, शाक संवत् 1948, पौष मास, कृष्ण पक्ष, कृष्ण तृतीया तिथि, शनिवार, हेमन्त ऋतु, दक्षिणायन।
 * The server works it out (timebox_core.vedic_date: the day runs sunrise to sunrise at the place,
 * purnimanta months, adhika months, Vikram/Shaka samvat) and sends English names; this file only
 * names them in the page's language. Numbers stay 0-9 in every language (owner).
 *   QM.vedicDate.line(v)   -> the sentence
 *   QM.vedicDate.since(v)  -> "from sunrise at 07:13"
 */
(function () {
  "use strict";
  function T(key, fallback, vars) {
    if (window.QM && window.QM.i18n) return window.QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? vars[k] : m; });
  }
  function monthName(m) { return T("zodiac.lunar_month." + String(m).toLowerCase(), m); }
  function pakshaName(p) { return p === "Shukla" ? T("common.vedic.shukla", "Shukla") : T("common.vedic.krishna", "Krishna"); }
  function tithiName(x) {
    var n = {
      Pratipada: T("common.vedic.tithi_pratipada", "Pratipada"),
      Dwitiya: T("common.vedic.tithi_dwitiya", "Dwitiya"),
      Tritiya: T("common.vedic.tithi_tritiya", "Tritiya"),
      Chaturthi: T("common.vedic.tithi_chaturthi", "Chaturthi"),
      Panchami: T("common.vedic.tithi_panchami", "Panchami"),
      Shashthi: T("common.vedic.tithi_shashthi", "Shashthi"),
      Saptami: T("common.vedic.tithi_saptami", "Saptami"),
      Ashtami: T("common.vedic.tithi_ashtami", "Ashtami"),
      Navami: T("common.vedic.tithi_navami", "Navami"),
      Dashami: T("common.vedic.tithi_dashami", "Dashami"),
      Ekadashi: T("common.vedic.tithi_ekadashi", "Ekadashi"),
      Dwadashi: T("common.vedic.tithi_dwadashi", "Dwadashi"),
      Trayodashi: T("common.vedic.tithi_trayodashi", "Trayodashi"),
      Chaturdashi: T("common.vedic.tithi_chaturdashi", "Chaturdashi"),
      Purnima: T("common.vedic.tithi_purnima", "Purnima"),
      Amavasya: T("common.vedic.tithi_amavasya", "Amavasya")
    };
    return n[x] || x;
  }
  function vaarName(x) {
    var n = {
      Ravivara: T("common.vedic.vaar_ravivara", "Ravivara"),
      Somavara: T("common.vedic.vaar_somavara", "Somavara"),
      Mangalavara: T("common.vedic.vaar_mangalavara", "Mangalavara"),
      Budhavara: T("common.vedic.vaar_budhavara", "Budhavara"),
      Guruvara: T("common.vedic.vaar_guruvara", "Guruvara"),
      Shukravara: T("common.vedic.vaar_shukravara", "Shukravara"),
      Shanivara: T("common.vedic.vaar_shanivara", "Shanivara")
    };
    return n[x] || x;
  }
  function rituName(x) {
    var n = {
      Vasanta: T("common.vedic.ritu_vasanta", "Vasanta"),
      Grishma: T("common.vedic.ritu_grishma", "Grishma"),
      Varsha: T("common.vedic.ritu_varsha", "Varsha"),
      Sharad: T("common.vedic.ritu_sharad", "Sharad"),
      Hemanta: T("common.vedic.ritu_hemanta", "Hemanta"),
      Shishira: T("common.vedic.ritu_shishira", "Shishira")
    };
    return n[x] || x;
  }
  function ayanaName(x) {
    var n = {
      Uttarayana: T("common.vedic.ayana_uttarayana", "Uttarayana"),
      Dakshinayana: T("common.vedic.ayana_dakshinayana", "Dakshinayana")
    };
    return n[x] || x;
  }
  // "Krishna Tritiya" (timebox_core's tithi text) in the page's language.
  function tithiText(text) {
    var m = /^(Shukla|Krishna) (\S+)$/.exec(text || "");
    if (!m) return text;
    return (m[2] === "Purnima" || m[2] === "Amavasya") ? tithiName(m[2]) : pakshaName(m[1]) + " " + tithiName(m[2]);
  }
  function line(v) {
    if (!v) return "";
    var month = v.adhika ? T("common.vedic.adhika", "Adhika {month}", { month: monthName(v.month) }) : monthName(v.month);
    var full = (v.tithi === "Purnima" || v.tithi === "Amavasya") ? tithiName(v.tithi) : pakshaName(v.paksha) + " " + tithiName(v.tithi);
    return T("common.vedic.line", "Vikram Samvat {vs}, Shaka Samvat {ss}, {month} month, {paksha} paksha, {tithi} tithi, {vaar}, {ritu} ritu, {ayana}.", {
      vs: String(v.vikram_samvat), ss: String(v.shaka_samvat), month: month, paksha: pakshaName(v.paksha),
      tithi: full, vaar: vaarName(v.vaar), ritu: rituName(v.ritu), ayana: ayanaName(v.ayana)
    });
  }
  function since(v) { return v && v.sunrise ? T("common.vedic.since", "from sunrise at {time}", { time: v.sunrise }) : ""; }
  window.QM = window.QM || {};
  window.QM.vedicDate = { line: line, since: since, tithi: tithiText, vaar: vaarName };
})();
