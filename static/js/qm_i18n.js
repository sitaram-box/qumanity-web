/**
 * qm_i18n.js -- the one interface-language loader for every page (localization plan Step 2,
 * 2026-12-06). Replaces i18n.js (dashboard), home_i18n.js (homepage) and the copies inside
 * register.js and future.js.
 *
 * The server decides the page's language (i18n_core.resolve_lang) and writes it into
 * <html lang>; this script reads it from there, never from localStorage. Loaded by
 * templates/partials/_i18n.html, which passes the page's text areas and the catalog version.
 *
 * Text comes from static/locales/<lang>/<area>.json (scripts/i18n_extract.py). Lookup order:
 * the language's text, then the English master, then the text the page was drawn with.
 *
 * Markup:
 *   data-i18n="key"                       the element's text
 *   data-i18n-attr="placeholder:key|title:key|aria-label:key"   attributes
 *   data-i18n-ph="key"                    old form of data-i18n-attr="placeholder:key" (register.html)
 *   data-i18n-vars='{"n": 5, "name": "Asha"}'   fills {n} and {name}; numbers get lakh/crore grouping
 *   data-i18n-num="1234567"               a number shown as 12,34,567
 *   data-i18n-date="2026-12-06"           a date shown in the page's language
 * IDs, PINs and phone numbers are never given data-i18n-num, so they are never reformatted.
 *
 * Script API: QM.i18n.t(key, fallback, vars), .fmtNum(n, opts), .fmtDate(d, opts), .apply(root),
 * .set(code), .lang. window.qmTr(key, fallback) and the "qm-lang" event (detail = the code) stay
 * for the scripts written against i18n.js.
 *
 * Switching language never reloads the page: a signed-out visitor's choice goes into the qm_lang
 * cookie; a signed-in member's is saved with POST /api/user/languages (English or the mother
 * tongue only). The next page the server draws is already in that language.
 */
(function () {
  "use strict";

  var QM = (window.QM = window.QM || {});
  if (QM.i18n) return; // loaded twice: keep the first

  var me = document.currentScript;
  var cfg = {
    areas: ((me && me.getAttribute("data-areas")) || "common").split(/\s+/).filter(Boolean),
    version: (me && me.getAttribute("data-version")) || "",
    signedIn: !!(me && me.getAttribute("data-signed-in") === "true"),
  };
  var COOKIE = "qm_lang";
  var RTL = { ur: true };
  var FONTS = {
    hi: "Noto Sans Devanagari", mr: "Noto Sans Devanagari", bn: "Noto Sans Bengali", as: "Noto Sans Bengali",
    ur: "Noto Nastaliq Urdu", te: "Noto Sans Telugu", ta: "Noto Sans Tamil", gu: "Noto Sans Gujarati",
    kn: "Noto Sans Kannada", or: "Noto Sans Oriya", ml: "Noto Sans Malayalam", pa: "Noto Sans Gurmukhi",
  };

  var root = document.documentElement;
  var lang = (root.getAttribute("lang") || "en").toLowerCase();
  // Until a page's template prints its text through t() (Step 3 onward), the server draws it in
  // English whatever <html lang> says, and that English -- what the page's own scripts may have
  // just written -- wins over the catalog. A template that prints translated text marks <html>
  // with data-i18n-drawn; its English then comes from the catalog when the visitor switches.
  var drawnInEnglish = !root.hasAttribute("data-i18n-drawn");
  var tables = {}; // {lang: {key: text}} once loaded
  var loading = {};

  // ---------- lookup ----------
  function fill(text, vars) {
    if (!vars) return text;
    return String(text).replace(/\{(\w+)\}/g, function (m, name) {
      if (!Object.prototype.hasOwnProperty.call(vars, name)) return m;
      var v = vars[name];
      return typeof v === "number" ? fmtNum(v) : String(v);
    });
  }

  function t(key, fallback, vars) {
    var own = lang === "en" ? {} : tables[lang] || {}, en = tables.en || {};
    var text = own[key] || fallback || en[key] || key;
    return fill(text, vars);
  }

  // ---------- numbers and dates: 0-9 digits, Indian grouping (owner decision D5) ----------
  function locale() { return (lang === "en" ? "en" : lang) + "-IN-u-nu-latn"; }
  var numCache = {};
  function fmtNum(n, opts) {
    var x = typeof n === "number" ? n : Number(n);
    if (!isFinite(x)) return String(n);
    var k = lang + JSON.stringify(opts || {});
    try {
      if (!numCache[k]) numCache[k] = new Intl.NumberFormat(locale(), Object.assign({ numberingSystem: "latn" }, opts || {}));
      return numCache[k].format(x);
    } catch (e) { return String(x); }
  }
  function fmtDate(d, opts) {
    var date = d instanceof Date ? d : new Date(/^\d{4}-\d{2}-\d{2}$/.test(String(d)) ? d + "T00:00:00" : d);
    if (isNaN(date.getTime())) return String(d);
    try {
      return new Intl.DateTimeFormat(locale(), Object.assign({ numberingSystem: "latn", calendar: "gregory", day: "numeric", month: "long", year: "numeric" }, opts || {})).format(date);
    } catch (e) { return date.toDateString(); }
  }

  // ---------- applying to the page ----------
  function vars(el) {
    var raw = el.getAttribute("data-i18n-vars");
    if (!raw) return null;
    try { return JSON.parse(raw); } catch (e) { return null; }
  }
  function setDir(el) {
    if (RTL[lang]) { el.setAttribute("dir", "rtl"); el.__qmDir = true; }
    else if (el.__qmDir) { el.removeAttribute("dir"); el.__qmDir = false; }
  }
  function applyOne(el) {
    var key = el.getAttribute("data-i18n");
    if (key) {
      if (el.__qmEn === undefined) el.__qmEn = drawnInEnglish ? el.textContent : null;
      var text = t(key, el.__qmEn, vars(el));
      if (el.textContent !== text) el.textContent = text;
      setDir(el);
    }
    var attrs = el.getAttribute("data-i18n-attr");
    if (el.hasAttribute("data-i18n-ph")) attrs = (attrs ? attrs + "|" : "") + "placeholder:" + el.getAttribute("data-i18n-ph");
    if (attrs) {
      el.__qmEnAttr = el.__qmEnAttr || {};
      attrs.split("|").forEach(function (pair) {
        var i = pair.indexOf(":");
        if (i < 1) return;
        var name = pair.slice(0, i).trim(), k = pair.slice(i + 1).trim();
        if (el.__qmEnAttr[name] === undefined) el.__qmEnAttr[name] = drawnInEnglish ? el.getAttribute(name) || "" : null;
        el.setAttribute(name, t(k, el.__qmEnAttr[name], vars(el)));
      });
    }
    if (el.hasAttribute("data-i18n-num")) el.textContent = fmtNum(el.getAttribute("data-i18n-num"));
    if (el.hasAttribute("data-i18n-date")) el.textContent = fmtDate(el.getAttribute("data-i18n-date"));
  }
  var SELECTOR = "[data-i18n],[data-i18n-attr],[data-i18n-ph],[data-i18n-num],[data-i18n-date]";
  function apply(scope) {
    scope = scope || document;
    if (scope.nodeType === 1 && scope.matches(SELECTOR)) applyOne(scope);
    Array.prototype.forEach.call(scope.querySelectorAll ? scope.querySelectorAll(SELECTOR) : [], applyOne);
  }

  // Content added later (chat rows, modals, cards built by script) is translated as it arrives.
  var observer = new MutationObserver(function (records) {
    records.forEach(function (r) {
      Array.prototype.forEach.call(r.addedNodes, function (n) { if (n.nodeType === 1) apply(n); });
    });
  });

  // ---------- fonts ----------
  var fontLinks = {};
  function loadFont(code) {
    var family = FONTS[code];
    if (!family || fontLinks[family]) return;
    var link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "https://fonts.googleapis.com/css2?family=" + family.replace(/ /g, "+") + ":wght@400;600;700&display=swap";
    document.head.appendChild(link);
    fontLinks[family] = true;
    // Translated text uses the script's Noto face, so phones without that script's own font still
    // show real letters; text the page shows in English keeps the page's own fonts.
    var style = document.createElement("style");
    style.textContent = 'html[lang="' + code + '"] [data-i18n], html[lang="' + code + '"] [data-i18n-attr], html[lang="' + code + '"] .qm-lang-native' +
      ' { font-family: "' + family + '", system-ui, -apple-system, "Segoe UI", sans-serif; }';
    document.head.appendChild(style);
  }

  // ---------- loading text ----------
  function load(code) {
    if (tables[code]) return Promise.resolve(tables[code]);
    if (loading[code]) return loading[code];
    var q = cfg.version ? "?v=" + encodeURIComponent(cfg.version) : "";
    loading[code] = Promise.all(cfg.areas.map(function (area) {
      return fetch("/static/locales/" + code + "/" + area + ".json" + q)
        .then(function (r) { return r.ok ? r.json() : {}; })
        .catch(function () { return {}; });
    })).then(function (parts) {
      var table = {};
      parts.forEach(function (p) { Object.assign(table, p); });
      tables[code] = table;
      return table;
    });
    return loading[code];
  }

  function show(code) {
    lang = code;
    root.setAttribute("lang", code);
    if (code !== "en") loadFont(code);
    // The English catalog is only needed when the page itself is not in English.
    var needed = [code === "en" ? null : load(code), drawnInEnglish ? null : load("en")].filter(Boolean);
    return Promise.all(needed).then(function () {
      apply(document);
      updatePickers();
      document.dispatchEvent(new CustomEvent("qm-lang", { detail: code }));
    });
  }

  // ---------- switching ----------
  function writeCookie(code) {
    document.cookie = COOKIE + "=" + code + "; path=/; max-age=31536000; samesite=lax" + (location.protocol === "https:" ? "; secure" : "");
  }
  function dropLangParam() {
    // A ?lang= in the address would win over the new choice on the next reload.
    try {
      var url = new URL(location.href);
      if (url.searchParams.has("lang")) {
        url.searchParams.delete("lang");
        history.replaceState(history.state, "", url.pathname + url.search + url.hash);
      }
    } catch (e) { /* old browser: leave the address alone */ }
  }
  function set(code) {
    code = String(code || "").toLowerCase();
    if (code === lang) return Promise.resolve(code);
    var previous = lang;
    dropLangParam();
    if (cfg.signedIn) {
      return fetch("/api/user/languages", {
        method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin",
        body: JSON.stringify({ preferred: code }),
      }).then(function (r) {
        if (!r.ok) throw new Error("not allowed");
        return show(code);
      }).catch(function () { return show(previous); });
    }
    writeCookie(code);
    return show(code);
  }

  // ---------- the picker (templates/partials/_lang_picker.html) ----------
  var pickers = [];
  function updatePickers() {
    pickers.forEach(function (p) {
      var active = null;
      Array.prototype.forEach.call(p.menu.querySelectorAll("button[data-code]"), function (b) {
        var on = b.getAttribute("data-code") === lang;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
        if (on) active = b;
      });
      var label = p.btn.querySelector(".qm-lang-current");
      if (label && active) label.textContent = active.getAttribute("data-native") || "";
    });
  }
  function initPicker(wrap) {
    var btn = wrap.querySelector("[data-qm-lang-btn]"), menu = wrap.querySelector("[data-qm-lang-menu]");
    if (!btn || !menu || wrap.__qmPicker) return;
    wrap.__qmPicker = true;
    var p = { btn: btn, menu: menu };
    pickers.push(p);
    function close() { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); }
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var open = menu.hidden;
      close();
      if (open) { menu.hidden = false; btn.setAttribute("aria-expanded", "true"); }
    });
    menu.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-code]");
      if (!b) return;
      close();
      set(b.getAttribute("data-code"));
    });
    document.addEventListener("click", function (e) { if (!wrap.contains(e.target)) close(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
  }

  QM.i18n = {
    get lang() { return lang; },
    t: t, fmtNum: fmtNum, fmtDate: fmtDate, apply: apply, set: set,
    ready: null,
  };
  window.qmTr = function (key, fallback) { return t(key, fallback); };

  function start() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-qm-lang-picker]"), initPicker);
    // One-time move of a signed-out visitor's old browser-only choice (home_i18n.js kept it in
    // localStorage) into the cookie the server reads.
    var initial = lang;
    if (!cfg.signedIn && initial === "en" && document.cookie.indexOf(COOKIE + "=") === -1) {
      try {
        var old = localStorage.getItem("qm_home_lang");
        localStorage.removeItem("qm_home_lang");
        if (old && old !== "en" && document.querySelector("[data-qm-lang-picker] button[data-code='" + old + "']")) initial = old;
      } catch (e) { /* private mode */ }
    }
    if (initial !== lang) { QM.i18n.ready = set(initial); }
    else { QM.i18n.ready = show(lang); }
    observer.observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
