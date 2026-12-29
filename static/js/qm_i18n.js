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
 *   data-i18n-html="key"                  the element's content, which may hold <b>, <em>, <a> and
 *                                         similar (cleaned to that short list before use)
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
 * cookie; a signed-in member's is saved with POST /api/user/languages (only a language from the
 * member's own list, i18n_core.ui_languages). The next page the server draws is already in that language.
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
  // Right-to-left scripts (i18n_core.RTL_LANGS). Latin, Cyrillic and Greek need no extra font.
  var RTL = { ur: true, ar: true, fa: true, ps: true, prs: true, sd: true, dv: true, bal: true, skr: true, he: true };
  var FONTS = {
    hi: "Noto Sans Devanagari", mr: "Noto Sans Devanagari", bn: "Noto Sans Bengali", as: "Noto Sans Bengali",
    ur: "Noto Nastaliq Urdu", te: "Noto Sans Telugu", ta: "Noto Sans Tamil", gu: "Noto Sans Gujarati",
    kn: "Noto Sans Kannada", or: "Noto Sans Oriya", ml: "Noto Sans Malayalam", pa: "Noto Sans Gurmukhi",
    ne: "Noto Sans Devanagari", si: "Noto Sans Sinhala", ar: "Noto Naskh Arabic",
  };
  // Languages written in India use Indian number grouping (12,34,567, owner decision D5); the
  // others use their own country's grouping. Digits are always 0-9.
  var INDIAN = { en: true, hi: true, bn: true, ur: true, mr: true, te: true, ta: true, gu: true, kn: true,
    or: true, ml: true, pa: true, as: true, ne: true };

  var root = document.documentElement;
  var lang = (root.getAttribute("lang") || "en").toLowerCase();
  // The server swaps marked English for the page's language before sending it
  // (i18n_core.translate_html) and marks each swapped element data-i18n-tr. Those elements get
  // their English from the catalog when the visitor switches to English; every other element's
  // English is the text it was drawn with (which the page's own scripts may have just written).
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
    var en = tables.en || {};
    var text = (translated(key) ? tables[lang][key] : null) || fallback || en[key] || key;
    return fill(text, vars);
  }
  // True when `key` has its own text in the current language (not the English placeholder).
  function translated(key) {
    var own = tables[lang], en = tables.en || {};
    return !!(lang !== "en" && own && own[key] && own[key] !== en[key]);
  }

  // ---------- numbers and dates: 0-9 digits, Indian grouping (owner decision D5) ----------
  function locale() { return (lang === "en" ? "en" : lang) + (INDIAN[lang] ? "-IN" : "") + "-u-nu-latn"; }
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
  // 2026-12-28: some browsers have no date words for Odia, Assamese or Punjabi (Chrome gives
  // "December 28, 2026" or "2026 M12 27"). Then the date is built from our own month and weekday
  // names, day first, with 0-9 digits.
  function monthNames() {
    return [t("common.date.month_1", "January"), t("common.date.month_2", "February"), t("common.date.month_3", "March"),
      t("common.date.month_4", "April"), t("common.date.month_5", "May"), t("common.date.month_6", "June"),
      t("common.date.month_7", "July"), t("common.date.month_8", "August"), t("common.date.month_9", "September"),
      t("common.date.month_10", "October"), t("common.date.month_11", "November"), t("common.date.month_12", "December")];
  }
  function weekdayName(en) {
    var n = { Sunday: t("zodiac.weekday.sunday", "Sunday"), Monday: t("zodiac.weekday.monday", "Monday"),
      Tuesday: t("zodiac.weekday.tuesday", "Tuesday"), Wednesday: t("zodiac.weekday.wednesday", "Wednesday"),
      Thursday: t("zodiac.weekday.thursday", "Thursday"), Friday: t("zodiac.weekday.friday", "Friday"),
      Saturday: t("zodiac.weekday.saturday", "Saturday") };
    return n[en] || en;
  }
  function ownDate(date, o) {
    var parts = {};
    var en = Object.assign({}, o, { month: o.month ? "numeric" : undefined, weekday: o.weekday ? "long" : undefined });
    new Intl.DateTimeFormat("en-GB-u-nu-latn", en).formatToParts(date).forEach(function (p) { parts[p.type] = p.value; });
    var out = [String(Number(parts.day)), o.month ? monthNames()[Number(parts.month) - 1] : null, o.year ? parts.year : null]
      .filter(Boolean).join(" ");
    if (o.weekday) out = weekdayName(parts.weekday) + ", " + out;
    if (o.hour) out += ", " + parts.hour + ":" + parts.minute;
    return out;
  }
  function fmtDate(d, opts) {
    var date = d instanceof Date ? d : new Date(/^\d{4}-\d{2}-\d{2}$/.test(String(d)) ? d + "T00:00:00" : d);
    if (isNaN(date.getTime())) return String(d);
    var o = Object.assign({ numberingSystem: "latn", calendar: "gregory", day: "numeric", month: "long", year: "numeric" }, opts || {});
    try {
      var f = new Intl.DateTimeFormat(locale(), o), out = f.format(date);
      var got = f.resolvedOptions().locale.split("-")[0];
      if (lang !== "en" && (got !== lang || /\bM\d/.test(out))) return ownDate(date, o);
      return out;
    } catch (e) { return date.toDateString(); }
  }

  // ---------- applying to the page ----------
  function vars(el) {
    var raw = el.getAttribute("data-i18n-vars");
    if (!raw) return null;
    try { return JSON.parse(raw); } catch (e) { return null; }
  }
  // Urdu text runs right to left -- only where the text really is Urdu (owner decision D8).
  function setDir(el, key) {
    if (RTL[lang] && translated(key)) { if (!el.hasAttribute("dir") || el.__qmDir) { el.setAttribute("dir", "rtl"); el.__qmDir = true; } }
    else if (el.__qmDir) { el.removeAttribute("dir"); el.__qmDir = false; }
  }
  var INLINE = { B: 1, STRONG: 1, EM: 1, I: 1, BR: 1, A: 1, SMALL: 1, U: 1, MARK: 1, ABBR: 1, SUP: 1, SUB: 1 };
  // Translated inline markup, cut down to the tags above with class/title and, on <a>, only an
  // href the English text itself had (the same rule as i18n_core.sanitize_inline on the server).
  function cleanInline(markup, hrefs) {
    var tpl = document.createElement("template");
    tpl.innerHTML = markup;
    (function walk(node) {
      Array.prototype.slice.call(node.childNodes).forEach(function (c) {
        if (c.nodeType === 3) return;
        if (c.nodeType !== 1 || !INLINE[c.tagName]) { node.replaceChild(document.createTextNode(c.textContent), c); return; }
        Array.prototype.slice.call(c.attributes).forEach(function (a) {
          var ok = a.name === "class" || a.name === "title" || (c.tagName === "A" && (a.name === "target" || a.name === "rel" || (a.name === "href" && hrefs.indexOf(a.value) !== -1)));
          if (!ok) c.removeAttribute(a.name);
        });
        walk(c);
      });
    })(tpl.content);
    return tpl.innerHTML;
  }
  function englishOf(el, kind) {
    // Swapped by the server: the English is in the catalog. Otherwise: what the page was drawn with.
    if (el.hasAttribute("data-i18n-tr")) return null;
    return kind === "html" ? el.innerHTML : el.textContent;
  }
  // A tagged element whose text a page script has since replaced (a heading that now names a
  // place, a count) belongs to that script: switching language leaves it alone and the script
  // redraws it on "qm-lang". __qmLast is the text this file (or the server) last put there.
  function ownedByScript(el, html) {
    var last = html ? el.__qmLastHtml : el.__qmLast;
    return last !== undefined && (html ? el.innerHTML : el.textContent) !== last;
  }
  function applyOne(el) {
    var key = el.getAttribute("data-i18n");
    if (key && !ownedByScript(el, false)) {
      if (el.__qmEn === undefined) el.__qmEn = englishOf(el, "text");
      var text = t(key, el.__qmEn, vars(el));
      if (el.textContent !== text) el.textContent = text;
      el.__qmLast = el.textContent;
      setDir(el, key);
    }
    var hkey = el.getAttribute("data-i18n-html");
    if (hkey && !ownedByScript(el, true)) {
      if (el.__qmEnHtml === undefined) {
        el.__qmEnHtml = englishOf(el, "html");
        el.__qmHrefs = Array.prototype.map.call(el.querySelectorAll("a[href]"), function (a) { return a.getAttribute("href"); });
      }
      var markup = translated(hkey) ? tables[lang][hkey] : (el.__qmEnHtml !== null ? el.__qmEnHtml : (tables.en || {})[hkey]);
      if (markup != null) {
        var clean = markup === el.__qmEnHtml ? markup : cleanInline(markup, el.__qmHrefs || []);
        if (el.innerHTML !== clean) el.innerHTML = clean;
      }
      el.__qmLastHtml = el.innerHTML;
      setDir(el, hkey);
    }
    var attrs = el.getAttribute("data-i18n-attr");
    if (el.hasAttribute("data-i18n-ph")) attrs = (attrs ? attrs + "|" : "") + "placeholder:" + el.getAttribute("data-i18n-ph");
    if (attrs) {
      el.__qmEnAttr = el.__qmEnAttr || {};
      attrs.split("|").forEach(function (pair) {
        var i = pair.indexOf(":");
        if (i < 1) return;
        var name = pair.slice(0, i).trim(), k = pair.slice(i + 1).trim();
        if (el.__qmEnAttr[name] === undefined) el.__qmEnAttr[name] = el.hasAttribute("data-i18n-tr") ? null : el.getAttribute(name) || "";
        el.setAttribute(name, t(k, el.__qmEnAttr[name], vars(el)));
      });
    }
    if (el.hasAttribute("data-i18n-num")) el.textContent = fmtNum(el.getAttribute("data-i18n-num"));
    if (el.hasAttribute("data-i18n-date")) el.textContent = fmtDate(el.getAttribute("data-i18n-date"));
  }
  var SELECTOR = "[data-i18n],[data-i18n-html],[data-i18n-attr],[data-i18n-ph],[data-i18n-num],[data-i18n-date]";
  function apply(scope) {
    scope = scope || document;
    if (scope.nodeType === 1 && scope.matches(SELECTOR)) applyOne(scope);
    Array.prototype.forEach.call(scope.querySelectorAll ? scope.querySelectorAll(SELECTOR) : [], applyOne);
  }

  // What the server drew, noted before any page script runs (this file loads ahead of them), so
  // ownedByScript() can tell a script's text from the page's own.
  Array.prototype.forEach.call(document.querySelectorAll("[data-i18n]"), function (el) { el.__qmLast = el.textContent; });
  Array.prototype.forEach.call(document.querySelectorAll("[data-i18n-html]"), function (el) { el.__qmLastHtml = el.innerHTML; });

  // Content added later (chat rows, modals, cards built by script) is translated as it arrives.
  var observer = new MutationObserver(function (records) {
    records.forEach(function (r) {
      Array.prototype.forEach.call(r.addedNodes, function (n) { if (n.nodeType === 1) apply(n); });
    });
  });

  // ---------- fonts ----------
  var fontLinks = {};
  function loadFont(code) {
    // Vedic black-and-white pages (static/css/vedic.css) use serif faces per script, set as CSS
    // variables there; _vedic_head.html lists their stylesheets in window.QM_VEDIC_FONTS.
    var vedic = window.QM_VEDIC_FONTS && document.body && document.body.classList.contains("qm-vedic");
    if (vedic) {
      var url = window.QM_VEDIC_FONTS[code];
      if (url && !document.querySelector('link[href="' + url + '"]')) {
        var vlink = document.createElement("link");
        vlink.rel = "stylesheet";
        vlink.href = url;
        document.head.appendChild(vlink);
      }
      return;
    }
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
    style.textContent = 'html[lang="' + code + '"] [data-i18n], html[lang="' + code + '"] [data-i18n-html], html[lang="' + code + '"] [data-i18n-attr]' +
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
    // The English catalog is needed to tell real translations from English placeholders, and for
    // the elements the server swapped (data-i18n-tr) when switching back to English.
    var needed = [code === "en" ? null : load(code), (code !== "en" || document.querySelector("[data-i18n-tr]")) ? load("en") : null].filter(Boolean);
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
    // Visitors' menu (owner 29 Dec 2026): two choices, Indian Sub-continent and World; the chosen
    // group's languages show below them. Each opening starts again from the two choices.
    var tabs = menu.querySelectorAll("[data-qm-lang-tab]");
    function showGroup(group) {
      if (group) menu.setAttribute("data-qm-group", group); else menu.removeAttribute("data-qm-group");
      Array.prototype.forEach.call(tabs, function (t) {
        var on = t.getAttribute("data-qm-lang-tab") === group;
        t.classList.toggle("is-on", on);
        t.setAttribute("aria-pressed", on ? "true" : "false");
      });
      Array.prototype.forEach.call(menu.querySelectorAll("[data-qm-lang-in]"), function (li) {
        li.hidden = li.getAttribute("data-qm-lang-in") !== group;
      });
    }
    menu.addEventListener("click", function (e) {
      var t = e.target.closest("[data-qm-lang-tab]");
      if (!t) return;
      e.stopPropagation();
      showGroup(t.getAttribute("data-qm-lang-tab"));
      fit();
    });
    function close() { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); if (tabs.length) showGroup(null); }
    // Keep the open menu on screen (owner 27 Dec 2026): where the button sits near the left edge
    // (Q-Mail on phones), a right-aligned menu ran off the left side, so it opens rightwards instead.
    function fit() {
      menu.style.left = ""; menu.style.right = "";
      var r = menu.getBoundingClientRect(), vw = document.documentElement.clientWidth;
      if (r.left < 8) { menu.style.left = "0"; menu.style.right = "auto"; r = menu.getBoundingClientRect(); }
      if (r.right > vw - 8) {   // still too wide for the space: slide it back inside the screen
        var base = parseFloat(getComputedStyle(menu).right) || 0;
        menu.style.left = "auto"; menu.style.right = (base + r.right - (vw - 8)) + "px";
      }
    }
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var open = menu.hidden;
      close();
      if (open) { menu.hidden = false; btn.setAttribute("aria-expanded", "true"); fit(); }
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

  var readyResolve;
  QM.i18n = {
    get lang() { return lang; },
    t: t, fmtNum: fmtNum, fmtDate: fmtDate, apply: apply, set: set,
    // Resolves once the page's words are loaded and applied. A promise from the start, so a script
    // that runs before DOMContentLoaded can already wait on it (register.js does).
    ready: new Promise(function (resolve) { readyResolve = resolve; }),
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
    var first = initial !== lang ? set(initial) : show(lang);
    Promise.resolve(first).then(readyResolve, readyResolve);
    observer.observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
