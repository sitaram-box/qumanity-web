/* Shared-tablet idle sign-out (owner-approved rule, 26 Dec 2026).
 * Only served to the phone app on an 8-11 inch tablet ("QumanityTablet" in the user agent) while
 * someone is signed in: app.py _app_tablet_idle_script adds this file to the page. After 10 minutes
 * without a touch or key, a notice gives 60 seconds to stay; then the tablet signs out, so the next
 * person never picks up someone else's account. Time in the background counts too (the WebView
 * pauses timers, so the elapsed time is checked again when the app comes back).
 */
(function () {
  "use strict";
  var IDLE_MS = 10 * 60 * 1000, WARN_MS = 60 * 1000;
  var last = Date.now(), box = null, tick = null;
  function t(key, fallback) { return window.QM && QM.i18n ? QM.i18n.t(key, fallback) : fallback; }

  function signOut() { window.location.href = "/logout"; }
  function hide() { if (box) { box.remove(); box = null; } }
  function touched() { last = Date.now(); hide(); }

  function warn(leftMs) {
    if (!box) {
      box = document.createElement("div");
      box.className = "qm-idle";
      box.setAttribute("role", "alertdialog");
      box.innerHTML = '<div class="qm-idle-card"><p class="qm-idle-title"></p><p class="qm-idle-text"></p>' +
        '<button type="button" class="qm-idle-stay"></button></div>';
      box.querySelector(".qm-idle-title").textContent = t("tablet_idle_title", "Still here?");
      box.querySelector(".qm-idle-stay").textContent = t("tablet_idle_stay", "Stay signed in");
      box.querySelector(".qm-idle-stay").addEventListener("click", touched);
      document.body.appendChild(box);
    }
    var s = Math.max(0, Math.ceil(leftMs / 1000));
    box.querySelector(".qm-idle-text").textContent =
      t("tablet_idle_text", "This tablet signs out in {s} seconds so the next person can't use your account.").replace("{s}", s);
  }

  function check() {
    var idle = Date.now() - last;
    if (idle >= IDLE_MS + WARN_MS) return signOut();
    if (idle >= IDLE_MS) warn(IDLE_MS + WARN_MS - idle);
  }

  ["pointerdown", "keydown", "touchstart", "wheel"].forEach(function (ev) {
    document.addEventListener(ev, function () { if (!box) last = Date.now(); }, { passive: true, capture: true });
  });
  document.addEventListener("visibilitychange", function () { if (!document.hidden) check(); });
  tick = setInterval(check, 1000);

  var css = document.createElement("style");
  css.textContent = ".qm-idle{position:fixed;inset:0;z-index:99999;background:rgba(17,17,17,.45);display:grid;place-items:center}" +
    ".qm-idle-card{background:#FBFAF6;color:#111;border:1px solid #111;outline:1px solid #111;outline-offset:4px;max-width:420px;margin:24px;padding:24px 26px;text-align:center;font-family:'Noto Serif',Georgia,serif}" +
    ".qm-idle-title{font-size:22px;margin:0 0 8px}.qm-idle-text{color:#5E5E5E;margin:0 0 18px;line-height:1.5}" +
    ".qm-idle-stay{min-height:48px;padding:0 26px;border:1.5px solid #111;background:#111;color:#FBFAF6;font:600 16px 'Noto Serif',Georgia,serif;cursor:pointer}";
  document.head.appendChild(css);
})();
