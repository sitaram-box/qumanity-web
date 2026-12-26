/**
 * logo_nav.js — consistent logo click behavior sitewide (rewritten 2026-11-29, Admin request:
 * the logo should actually go somewhere now, server-rendered per page via `{{ logo_href }}` on
 * the logo's own <a> -- see app.py's inject_logo_href()). Three modes, set via
 * <body data-logo-nav="...">:
 *
 * "home" (default; Homepage, About, Login): if already on "/", clicking just scrolls to top
 * instead of a no-op full reload; everywhere else the <a href> (already `/`) navigates normally.
 *
 * "dashboard-private" (Dashboard, Qmail): if already on /dashboard/<account_id>, jumps straight
 * to the Private tab client-side instead of reloading; everywhere else the <a href>
 * (/dashboard/<account_id>#private) navigates there, and dashboard.js's own boot code reads that
 * hash. (2026-12-01: the URL gained the member's own Account ID as a path segment -- see app.py's
 * dashboard_for_account() -- so this checks a path PREFIX now, not an exact "/dashboard" match.)
 *
 * "confirm-exit" (Registration): clicking the logo opens a confirm popup before leaving, since
 * the wizard holds in-progress, not-yet-saved data.
 */
(function () {
  "use strict";
  var mode = document.body.getAttribute("data-logo-nav") || "home";

  function scrollTop() {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function jumpToPrivateTab() {
    var tab = document.querySelector('.qm-dash-tab[data-tab="private"]');
    if (tab) tab.click();
  }

  function buildConfirmPopup() {
    var backdrop = document.createElement("div");
    backdrop.className = "qm-confirm-backdrop";
    backdrop.hidden = true;

    var box = document.createElement("div");
    box.className = "qm-confirm-box";

    var p = document.createElement("p");
    p.textContent = "Do you really want to exit and cancel the registration process?";

    var actions = document.createElement("div");
    actions.className = "qm-confirm-actions";

    var cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "qm-btn qm-btn-ghost";
    cancelBtn.textContent = "Cancel & Continue";

    var exitBtn = document.createElement("button");
    exitBtn.type = "button";
    exitBtn.className = "qm-btn qm-btn-primary";
    exitBtn.textContent = "Yes, Exit";

    actions.appendChild(cancelBtn);
    actions.appendChild(exitBtn);
    box.appendChild(p);
    box.appendChild(actions);
    backdrop.appendChild(box);
    document.body.appendChild(backdrop);

    function close() { backdrop.hidden = true; }
    cancelBtn.addEventListener("click", close);
    backdrop.addEventListener("click", function (e) { if (e.target === backdrop) close(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !backdrop.hidden) close(); });
    exitBtn.addEventListener("click", function () {
      try { sessionStorage.removeItem("qm_reg_draft"); } catch (e) {}
      window.location.href = "/";
    });

    return backdrop;
  }

  var confirmPopup = mode === "confirm-exit" ? buildConfirmPopup() : null;

  function wireLogo(el) {
    if (!el) return;
    el.addEventListener("click", function (e) {
      if (mode === "confirm-exit") {
        e.preventDefault();
        confirmPopup.hidden = false;
        return;
      }
      if (mode === "dashboard-private" && window.location.pathname.indexOf("/dashboard/") === 0) {
        e.preventDefault();
        jumpToPrivateTab();
        return;
      }
      if (mode === "home" && window.location.pathname === "/") {
        e.preventDefault();
        scrollTop();
        return;
      }
      // Otherwise let the <a href> (logo_href, set server-side) navigate normally.
    });
  }

  // .qm-dash-brand-logo (2026-12-01): the dashboard header's own logo link -- added when its
  // image stopped using the shared .qm-logo class (which forced a 60x60 square box, wrong for
  // this wide lockup SVG; see dashboard.css's .qm-dash-header-logo). Deliberately just the logo's
  // own <a> -- not the wrapping .qm-dash-brand block, which also holds the name/Public-ID copy
  // button below the logo and must never trigger this navigation-jump behavior on a copy click.
  Array.prototype.forEach.call(document.querySelectorAll(".qm-logo, .hm-brand, .qm-dash-brand-logo, a.qm-brand"), wireLogo);
})();
