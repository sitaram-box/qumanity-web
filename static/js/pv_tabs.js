// The Private account's tabs (UI/UX Phase 2, owner 27 Dec 2026): Identity, Q-Mail, Locations,
// Reports, Removed, Settings and, for the Admin only, Admin. One open at a time (WAI-ARIA tabs:
// arrow keys, Home and End); the last one opened is remembered for this browser tab. The Reports
// and Removed tabs show how many items their lists hold. The Public ID has a Copy button.
(function () {
  "use strict";
  var list = document.querySelector(".pv-tablist");
  if (!list) return;
  var tabs = Array.prototype.slice.call(list.querySelectorAll('[role="tab"]'));
  var KEY = "qm.pv.tab";

  function T(key, fallback) { return window.QM && QM.i18n && QM.i18n.t ? QM.i18n.t(key, fallback) : fallback; }

  function open(tab, focus) {
    tabs.forEach(function (t) {
      var on = t === tab;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      t.classList.toggle("is-active", on);
      var panel = document.getElementById(t.getAttribute("aria-controls"));
      if (panel) panel.hidden = !on;
    });
    if (focus) tab.focus();
    try { sessionStorage.setItem(KEY, tab.getAttribute("data-pv-tab")); } catch (e) { /* private mode */ }
  }
  // Other scripts can ask for a tab: window.QMPrivateTab("identity").
  window.QMPrivateTab = function (name) {
    var t = tabs.filter(function (x) { return x.getAttribute("data-pv-tab") === name; })[0];
    if (t) open(t, false);
  };

  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { open(tab, false); });
    tab.addEventListener("keydown", function (e) {
      var j = { ArrowRight: i + 1, ArrowLeft: i - 1, ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
      if (j === undefined) return;
      e.preventDefault();
      open(tabs[(j + tabs.length) % tabs.length], true);
    });
  });
  var saved = null;
  try { saved = sessionStorage.getItem(KEY); } catch (e) { /* private mode */ }
  var first = tabs.filter(function (t) { return t.getAttribute("data-pv-tab") === saved; })[0] || tabs[0];
  open(first, false);

  // The two columns fill the screen between the header and the timeline dock (tablets and desktops).
  var layout = document.querySelector("#qm-dash-private .pv-layout");
  function fit() {
    if (!layout || !layout.offsetParent) return;
    var top = layout.getBoundingClientRect().top + window.scrollY;
    layout.style.setProperty("--pv-top", Math.round(top) + "px");
  }
  fit();
  window.addEventListener("resize", fit);
  window.addEventListener("load", fit);
  document.addEventListener("click", function (e) { if (e.target.closest && e.target.closest('.qm-dash-tab[data-tab="private"]')) setTimeout(fit, 0); });
  if (window.MutationObserver) {
    var panelEl = document.getElementById("qm-dash-private");
    if (panelEl) new MutationObserver(function () { setTimeout(fit, 0); }).observe(panelEl, { childList: true });
  }

  // Counts on the Reports and Removed tabs follow their lists.
  function watch(listId, countId) {
    var ul = document.getElementById(listId), n = document.getElementById(countId);
    if (!ul || !n) return;
    var draw = function () {
      var c = ul.children.length;
      n.textContent = c ? String(c) : ""; n.hidden = !c;
    };
    draw();
    if (window.MutationObserver) new MutationObserver(draw).observe(ul, { childList: true });
  }
  watch("qm-myreports-list", "pv-reports-count");
  watch("removed-list", "pv-removed-count");

  // Copy the Public ID (digits only).
  var copy = document.getElementById("pv-pid-copy");
  if (copy) copy.addEventListener("click", function () {
    var code = document.getElementById("pv-search-code");
    var text = code ? code.textContent.replace(/\D/g, "") : "";
    if (!text || !navigator.clipboard) return;
    navigator.clipboard.writeText(text).then(function () {
      var was = copy.textContent;
      copy.textContent = T("dash.pv.copied", "Copied");
      setTimeout(function () { copy.textContent = was; }, 1600);
    }).catch(function () {});
  });
})();
