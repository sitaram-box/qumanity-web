/* Public side column as six headings, one open at a time (UI/UX Phase 2, owner approved
   27 Dec 2026): At a glance, Who lives here, Q-Punch council, <place> statistics,
   Announcements, Report Inbox. The blocks inside keep their ids, so dashboard.js and board.js
   fill and hide them exactly as before; a heading whose blocks are all hidden is hidden too.
   Long sections scroll inside their own box. Below 1100 px the column is a bottom sheet
   (the pull tab opens it, Close or Escape shuts it). */
(function () {
  "use strict";
  var KEY = "qm.pub.acc";

  function setup(root) {
    var items = Array.prototype.slice.call(root.querySelectorAll(":scope > .pa-item"));
    if (!items.length) return;
    var chosen = null;
    try { chosen = sessionStorage.getItem(KEY); } catch (e) { /* private mode */ }

    function btnOf(it) { return it.querySelector(".pa-btn"); }
    function bodyOf(it) { return it.querySelector(".pa-body"); }
    function visible() { return items.filter(function (it) { return !it.hidden; }); }

    function open(it, remember) {
      items.forEach(function (x) {
        var on = x === it;
        x.classList.toggle("is-open", on);
        btnOf(x).setAttribute("aria-expanded", on ? "true" : "false");
        bodyOf(x).hidden = !on;
      });
      if (it && remember) {
        chosen = it.getAttribute("data-pa-item");
        try { sessionStorage.setItem(KEY, chosen); } catch (e) { /* ignore */ }
      }
    }

    // A heading shows only while at least one of its blocks is shown.
    function refresh() {
      items.forEach(function (it) {
        var kids = Array.prototype.slice.call(bodyOf(it).children);
        it.hidden = !kids.some(function (k) { return !k.hidden && k.tagName !== "SCRIPT"; });
      });
      var vis = visible(), cur = items.filter(function (x) { return x.classList.contains("is-open") && !x.hidden; })[0];
      // Until the member picks a heading, the first shown heading is the open one (blocks
      // appear as the place's numbers arrive, so the first one can change while loading).
      if (!cur || !chosen) {
        var want = vis.filter(function (x) { return x.getAttribute("data-pa-item") === chosen; })[0];
        var pick = want || vis[0] || null;
        if (pick !== cur) open(pick, false);
      }
      var list = root.querySelector('[id$="-reportinbox-list"]'), badge = root.querySelector('[id$="-pa-inbox-count"]');
      if (list && badge) { var n = list.children.length; badge.textContent = n ? String(n) : ""; badge.hidden = !n; }
    }

    items.forEach(function (it) {
      btnOf(it).addEventListener("click", function () {
        if (it.classList.contains("is-open")) return;   // one is always open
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
