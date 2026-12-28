/* Public side column as six headings, one open at a time (UI/UX Phase 2, owner approved
   27 Dec 2026): At a glance, Who lives here, Q-Punch council, <place> statistics,
   Announcements, Report Inbox. The blocks inside keep their ids, so dashboard.js and board.js
   fill and hide them exactly as before; a heading whose blocks are all hidden is hidden too.
   Long sections scroll inside their own box. Below 1100 px the column is a bottom sheet
   (the pull tab opens it, Close or Escape shuts it). */
(function () {
  "use strict";

  function setup(root) {
    var items = Array.prototype.slice.call(root.querySelectorAll(":scope > .pa-item"));
    if (!items.length) return;
    // Open on arrival (owner 28 Dec 2026): Public "Who lives here"; Global the map and "Who lives
    // here". The first heading the member opens closes them; from then on one at a time.
    var defaults = (root.getAttribute("data-pa-open") || "").split(/\s+/).filter(Boolean);
    var chosen = null;

    function btnOf(it) { return it.querySelector(".pa-btn"); }
    function bodyOf(it) { return it.querySelector(".pa-body"); }
    function visible() { return items.filter(function (it) { return !it.hidden; }); }

    function open(it, remember) {
      var set = Array.isArray(it) ? it : [it];
      items.forEach(function (x) {
        var on = set.indexOf(x) >= 0;
        x.classList.toggle("is-open", on);
        btnOf(x).setAttribute("aria-expanded", on ? "true" : "false");
        bodyOf(x).hidden = !on;
      });
      if (it && remember) chosen = it.getAttribute("data-pa-item");
      // Two open at once (the arrival defaults): the column scrolls as one instead of squeezing.
      root.classList.toggle("pa--multi", set.filter(Boolean).length > 1);
    }

    // A heading shows only while at least one of its blocks is shown.
    function refresh() {
      items.forEach(function (it) {
        var kids = Array.prototype.slice.call(bodyOf(it).children);
        it.hidden = !kids.some(function (k) { return !k.hidden && k.tagName !== "SCRIPT"; });
      });
      var vis = visible(), cur = items.filter(function (x) { return x.classList.contains("is-open") && !x.hidden; });
      // Until the member picks a heading, the default headings that are shown are open, or else
      // the first shown heading (blocks appear as the place's numbers arrive).
      if (!chosen) {
        var want = vis.filter(function (x) { return defaults.indexOf(x.getAttribute("data-pa-item")) >= 0; });
        if (!want.length && vis[0]) want = [vis[0]];
        var same = want.length === cur.length && want.every(function (x) { return cur.indexOf(x) >= 0; });
        if (!same) open(want, false);
      } else if (!cur.length && vis[0]) {
        open(vis.filter(function (x) { return x.getAttribute("data-pa-item") === chosen; })[0] || vis[0], false);
      }
      var list = root.querySelector('[id$="-reportinbox-list"]'), badge = root.querySelector('[id$="-pa-inbox-count"]');
      if (list && badge) { var n = list.children.length; badge.textContent = n ? String(n) : ""; badge.hidden = !n; }
    }

    items.forEach(function (it) {
      btnOf(it).addEventListener("click", function () {
        if (it.classList.contains("is-open") && chosen) return;   // one is always open
        open(it, true);
      });
      btnOf(it).addEventListener("keydown", function (e) {
        var vis = visible(), i = vis.indexOf(it), to = null;
        if (e.key === "ArrowDown") to = vis[(i + 1) % vis.length];
        else if (e.key === "ArrowUp") to = vis[(i - 1 + vis.length) % vis.length];
        else if (e.key === "Home") to = vis[0];
        else if (e.key === "End") to = vis[vis.length - 1];
        if (to) { e.preventDefault(); btnOf(to).focus(); }
      });
    });

    var pending = false;
    new MutationObserver(function () {
      if (pending) return;
      pending = true;
      requestAnimationFrame(function () { pending = false; refresh(); });
    }).observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"] });
    refresh();
  }

  function sheet(col) {
    var close = col.querySelector(".pa-sheet-close");
    if (close) close.addEventListener("click", function (e) { e.stopPropagation(); col.classList.remove("is-open"); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") col.classList.remove("is-open"); });
  }

  // The board ends above the timeline bar, so "Report a concern" and Send are never under it
  // (owner 27 Dec 2026: on upright tablets the old fixed height ran past the bar). Only the board
  // on screen is measured; the page can still scroll if the screen is very short (min 360 px).
  function fitBoards() {
    var dock = document.querySelector(".qm-dock");
    var dockH = dock && getComputedStyle(dock).display !== "none" ? dock.getBoundingClientRect().height : 0;
    var pending = document.body.classList.contains("has-bd-pending") ? 96 : 0;
    Array.prototype.forEach.call(document.querySelectorAll(".qm-dash-3col .bd"), function (bd) {
      if (!bd.offsetParent) return;
      var top = bd.getBoundingClientRect().top + window.scrollY;
      var h = Math.max(360, Math.floor(window.innerHeight - top - dockH - pending - 14));
      bd.style.height = h + "px";
    });
    // Wide screens: the side column also ends just above the timeline bar.
    Array.prototype.forEach.call(document.querySelectorAll(".qm-pub-side"), function (col) {
      if (!col.offsetParent || window.innerWidth < 1100) { col.style.maxHeight = ""; return; }
      var top = col.getBoundingClientRect().top + window.scrollY;
      col.style.maxHeight = Math.max(360, Math.floor(window.innerHeight - top - dockH - 14)) + "px";
    });
  }
  var fitTimer = null;
  function fitSoon() { clearTimeout(fitTimer); fitTimer = setTimeout(fitBoards, 60); }

  function init() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-pa]"), setup);
    Array.prototype.forEach.call(document.querySelectorAll(".qm-pub-side"), sheet);
    fitSoon();
    window.addEventListener("resize", fitSoon);
    window.addEventListener("load", fitSoon);
    document.addEventListener("click", function (e) { if (e.target.closest && e.target.closest(".qm-dash-tab, .qm-location-tabs-row button, .bd-switch-btn")) fitSoon(); });
    new MutationObserver(fitSoon).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
