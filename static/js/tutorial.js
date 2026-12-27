/**
 * tutorial.js — the 4-stop Dashboard tour (2026-12-02 registration redesign, commit 4). A
 * spotlight walkthrough over the live dashboard, not a separate slideshow: each stop dims the
 * page, cuts a highlighted hole around one real element, switches tabs for it if needed, and
 * shows a short popup with "Step X of 4" + Back / Next / Skip.
 *
 *   1. The bottom bar      -- your timelines (a Global Account has three, everyone else four)
 *   2. Your place          -- the row of place tabs (village up to zone, or country up to Earth)
 *   3. Your timeline       -- the board feed, with a live line from the board already on screen
 *   4. Your Private ID     -- the Identity card on the Private tab, and how to replay the tour
 *
 * Kept short on purpose: tours of 3-4 steps are finished far more often than long ones; the rest
 * is taught by the Getting started checklist when the member actually uses each part.
 *
 * Shown once (review_core.py's tour status, shared with the phone app's own tour -- GET/POST
 * /api/onboarding[/tour]); replayable any time from the Private tab's "Tutorial" button. A brand-new
 * member sees the first-day welcome first (welcome.js), which starts this tour itself when it ends.
 * Members who finished the old 5-step tour keep their "done" status, so they don't see it again
 * unless they press Tutorial. A stop whose target isn't on screen is skipped, never blocking.
 */
(function () {
  "use strict";

  function $(sel, root) { return (root || document).querySelector(sel); }
  function T(key, fallback) { return window.qmTr ? window.qmTr(key, fallback) : fallback; }
  function hasPublic() { return !!document.getElementById("qm-dash-public"); }

  var STEPS = [
    {
      key: "nav", tab: null, selector: ".qm-bottom-nav",
      title: function () { return T("tour_nav_title", "Your timelines"); },
      body: function () {
        return hasPublic()
          ? T("tour_nav_body4", "Four timelines of your life: Global, Public, Personal and Private. Everything in Qumanity happens inside one of them.")
          : T("tour_nav_body3", "Three timelines of your life: Global, Personal and Private. Everything in Qumanity happens inside one of them.");
      },
    },
    {
      key: "place",
      tab: function () { return hasPublic() ? "public" : "global"; },
      selector: function () { return hasPublic() ? "#public-root-tabs" : "#global-root-tabs"; },
      title: function () { return T("tour_place_title", "This is where you live on Qumanity"); },
      body: function () {
        return hasPublic()
          ? T("tour_place_body_pub", "Your village first, then each bigger place around it. Tap one to see what is happening there.")
          : T("tour_place_body_glob", "Your country first, then your continent and Earth. Tap one to see what is happening there.");
      },
    },
    {
      key: "timeline",
      tab: function () { return hasPublic() ? "public" : "global"; },
      selector: function () { return hasPublic() ? "#bd-public-board .bd-feed" : "#bd-global-board .bd-feed"; },
      title: function () { return T("tour_feed_title", "Your timeline"); },
      body: function () {
        return T("tour_feed_body", "Everything that happens here shows up newest first. A post that holds up for seven days climbs to the next place up, carrying your name with it.");
      },
      // A live line from the board already on screen (board.js keeps window.QMBoardLastView); left
      // out when there is nothing loaded yet, so it never shows a stale or placeholder number.
      stat: function () {
        var v = window.QMBoardLastView && window.QMBoardLastView[hasPublic() ? "bd-public-board" : "bd-global-board"];
        if (!v) return null;
        if (v.empty_prompt) return "🌱 " + v.empty_prompt.cta;
        var live = (v.posts || []).filter(function (p) { return p.status === "active"; }).length;
        if (!live) return null;
        return "📊 " + T("tour_feed_live", "Right now: {n} being voted on in {g}.")
          .replace("{n}", live + " " + (live === 1 ? T("tour_post", "post") : T("tour_posts", "posts")))
          .replace("{g}", v.group);
      },
    },
    {
      key: "private", tab: "private", selector: "#pv-identity-card",
      title: function () { return T("tour_pid_title", "Your Private ID lives here"); },
      body: function () {
        return T("tour_pid_body", "Press Show to see it whenever you need it. Keep it to yourself. You can replay this tour any time with the Tutorial button above.");
      },
      nextLabel: function () { return T("tour_finish", "Got it"); },
    },
  ];

  function val(x) { return typeof x === "function" ? x() : x; }

  var overlay, spotlight, popup, state = null;

  function build() {
    overlay = document.createElement("div");
    overlay.className = "qm-tour-overlay";
    spotlight = document.createElement("div");
    spotlight.className = "qm-tour-spotlight";
    popup = document.createElement("div");
    popup.className = "qm-tour-popup";
    popup.setAttribute("role", "dialog");
    popup.setAttribute("aria-modal", "true");
    popup.setAttribute("aria-labelledby", "qm-tour-title");
    document.body.appendChild(overlay);
    document.body.appendChild(spotlight);
    document.body.appendChild(popup);
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    document.addEventListener("keydown", onKey);
  }

  function onKey(e) {
    if (!state) return;
    if (e.key === "Escape") endTour("skipped");
    else if (e.key === "ArrowRight") go(1);
    else if (e.key === "ArrowLeft") go(-1);
  }

  function activateTab(tabName) {
    if (!tabName) return;
    var btn = document.querySelector('.qm-dash-tab[data-tab="' + tabName + '"]');
    if (btn && !btn.classList.contains("is-active")) btn.click();
  }

  function isVisible(el) {
    if (!el) return false;
    var r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return false;
    // A fixed element (the bottom bar) has no offsetParent but is still on screen.
    return el.offsetParent !== null || getComputedStyle(el).position === "fixed";
  }

  function targetOf(step) {
    var t = $(val(step.selector));
    // UI/UX Phase 2: a target inside a closed Private tab opens that tab first.
    var p = t && t.closest && t.closest(".pv-panel[hidden]");
    if (p && window.QMPrivateTab) window.QMPrivateTab(p.id.replace("pv-panel-", ""));
    return t;
  }

  function reposition() {
    if (!state) return;
    var el = targetOf(state.steps[state.index]);
    if (!isVisible(el)) return;
    var r = el.getBoundingClientRect();
    var pad = 8;
    // Clamp the hole to the viewport so a tall feed doesn't push the outline off screen.
    var top = Math.max(4, r.top - pad), bottom = Math.min(window.innerHeight - 4, r.bottom + pad);
    spotlight.style.top = top + "px";
    spotlight.style.left = (r.left - pad) + "px";
    spotlight.style.width = (r.width + pad * 2) + "px";
    spotlight.style.height = Math.max(0, bottom - top) + "px";

    var popupW = Math.min(360, window.innerWidth - 32);
    popup.style.width = popupW + "px";
    var popupH = popup.getBoundingClientRect().height || 180;
    var margin = 12;
    // Below the target if it fits, else above it, else over its lower part (a tall feed on a phone).
    var popupTop = bottom + 12;
    if (popupTop + popupH > window.innerHeight - margin) popupTop = top - 12 - popupH;
    if (popupTop < margin) popupTop = window.innerHeight - popupH - margin - 72;
    popupTop = Math.max(margin, Math.min(popupTop, window.innerHeight - popupH - margin));
    var popupLeft = Math.min(Math.max(margin, r.left), window.innerWidth - popupW - margin);
    popup.style.top = popupTop + "px";
    popup.style.left = popupLeft + "px";
  }

  function button(cls, text, onClick) {
    var b = document.createElement("button");
    b.type = "button"; b.className = cls; b.textContent = text;
    b.addEventListener("click", onClick);
    return b;
  }

  function render() {
    var step = state.steps[state.index];
    popup.innerHTML = "";

    var head = document.createElement("div");
    head.className = "qm-tour-head";
    var stepNum = document.createElement("span");
    stepNum.className = "qm-tour-stepnum";
    stepNum.textContent = T("tour_step_of", "Step {i} of {n}").replace("{i}", state.index + 1).replace("{n}", state.steps.length);
    head.appendChild(stepNum);
    var exitBtn = button("qm-tour-exit", "×", function () { endTour("skipped"); });
    exitBtn.setAttribute("aria-label", T("tour_close", "Close the tour"));
    head.appendChild(exitBtn);
    popup.appendChild(head);

    var title = document.createElement("h4");
    title.id = "qm-tour-title";
    title.textContent = val(step.title);
    popup.appendChild(title);
    var body = document.createElement("p");
    body.textContent = val(step.body);
    popup.appendChild(body);

    if (typeof step.stat === "function") {
      var statText = step.stat();
      if (statText) {
        var stat = document.createElement("p");
        stat.className = "qm-tour-stat";
        stat.textContent = statText;
        popup.appendChild(stat);
      }
    }

    var dots = document.createElement("div");
    dots.className = "qm-tour-dots";
    dots.setAttribute("aria-hidden", "true");
    for (var i = 0; i < state.steps.length; i++) {
      var d = document.createElement("i");
      if (i <= state.index) d.className = "is-on";
      dots.appendChild(d);
    }

    var actions = document.createElement("div");
    actions.className = "qm-tour-actions";
    actions.appendChild(dots);
    if (state.index === 0) {
      actions.appendChild(button("qm-btn qm-btn-ghost", T("tour_skip", "Skip"), function () { endTour("skipped"); }));
    } else {
      actions.appendChild(button("qm-btn qm-btn-ghost", T("tour_back", "Back"), function () { go(-1); }));
    }
    var last = state.index === state.steps.length - 1;
    var next = button("qm-btn qm-btn-primary", val(step.nextLabel) || T("tour_next", "Next"), function () {
      if (last) endTour("done"); else go(1);
    });
    actions.appendChild(next);
    popup.appendChild(actions);

    var el = targetOf(step);
    if (el) el.scrollIntoView({ block: "center", behavior: "auto" });
    requestAnimationFrame(function () { requestAnimationFrame(reposition); next.focus({ preventScroll: true }); });
  }

  // Moves to the next (dir 1) or previous (dir -1) stop whose target is on screen.
  function go(dir) {
    var i = state.index + dir;
    while (i >= 0 && i < state.steps.length) {
      activateTab(val(state.steps[i].tab));
      if (isVisible(targetOf(state.steps[i]))) { state.index = i; render(); return; }
      i += dir;
    }
    if (dir > 0) endTour("done");
    else if (state.index >= 0) activateTab(val(state.steps[state.index].tab));
  }

  function endTour(status) {
    if (overlay) overlay.remove();
    if (spotlight) spotlight.remove();
    if (popup) popup.remove();
    overlay = spotlight = popup = null;
    window.removeEventListener("resize", reposition);
    window.removeEventListener("scroll", reposition, true);
    document.removeEventListener("keydown", onKey);
    var ended = state;
    state = null;
    if (!ended) return;
    if (ended.onEnd) {  // a Getting started guide (getting_started.js), not the tour
      ended.onEnd(status);
      return;
    }
    // The tour ends on the Private tab, where the Getting started checklist lives.
    activateTab("private");
    fetch("/api/onboarding/tour", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: status }),
    }).catch(function () {}).then(function () {
      document.dispatchEvent(new CustomEvent("qm:tour-ended", { detail: { status: status } }));
    });
  }

  function start() {
    if (state) return;
    build();
    state = { index: -1, steps: STEPS };
    go(1);
  }

  // A short guide with the same spotlight, used by each Getting started task (getting_started.js).
  // steps: [{tab, selector, title, body, nextLabel}] (strings or functions); onEnd(status) gets
  // "done" when the last step's button is pressed, "skipped" when it is closed. Never touches the
  // tour's own saved status.
  function guide(steps, onEnd) {
    if (state) return;
    build();
    state = { index: -1, steps: steps, onEnd: onEnd || function () {} };
    go(1);
  }

  window.QumanityTutorial = { start: start, guide: guide };

  var replayBtn = document.getElementById("tutorial-replay-btn");
  if (replayBtn) replayBtn.addEventListener("click", start);

  // A brand-new member sees the first-day welcome first (welcome.js), which starts the tour itself.
  if (document.getElementById("qm-dash-private")) {
    // Wait for the page's words (qm_i18n.js), so nothing here shows in English first (localization Step 4).
    var wordsReady = window.QM && QM.i18n && QM.i18n.ready ? QM.i18n.ready.catch(function () {}) : Promise.resolve();
    Promise.all([fetch("/api/onboarding").then(function (r) { return r.json(); }), wordsReady]).then(function (res) {
      var d = res[0];
      if (!d.tour && d.welcome !== "pending") start();
    }).catch(function () {});
  }
})();
