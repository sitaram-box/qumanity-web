/**
 * getting_started.js — the Getting started checklist at the top of the Dashboard's Private tab
 * (2026-12-02 registration redesign, commit 5). Server side: getting_started_core.py and
 * GET/POST /api/onboarding/checklist, shared with the phone app.
 *
 * Five tasks, each opening its own 2-3 step guide with the tour's spotlight
 * (QumanityTutorial.guide in tutorial.js), so Personal, Public and Global are explained at the
 * moment the member uses them. A new member's 9 welcome Qoins are held until all five are done.
 * "Skip for now" hides the card until the next sign-in; a "Getting started" button beside
 * Tutorial brings it back any time, and a dot on the Private tab marks that tasks are left.
 */
(function () {
  "use strict";

  var panel = document.getElementById("qm-dash-private");
  if (!panel) return;

  function T(key, fallback) { return window.qmTr ? window.qmTr(key, fallback) : fallback; }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function visible(sel) {
    var n = $(sel);
    if (!n) return false;
    var r = n.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  function clickRoot(rowId, root) {
    var b = $("#" + rowId + ' [data-root="' + root + '"]');
    if (b && !b.classList.contains("is-active") && !b.disabled) b.click();
  }

  var state = null, card = null, resumeBtn = null, celebrating = false;

  function api(body) {
    return fetch("/api/onboarding/checklist", body ? {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    } : undefined).then(function (r) { return r.ok ? r.json() : null; });
  }

  // ---- The tasks: label, which timeline it belongs to, and its guide -------------------------

  function placeName() {
    var b = $("#public-root-tabs .qm-panel-tab.is-active") || $('#public-root-tabs [data-root="village"]');
    return b ? b.textContent.replace(/^[^\wÀ-ɏऀ-ॿ]+/, "").trim() : "";
  }
  function countryName() {
    var b = $('#global-root-tabs [data-root="country"]');
    var nm = b && b.querySelector(".qm-lvl-name");  /* the name only, not the "Country" label before it */
    if (nm) return nm.textContent.trim();
    return b ? b.textContent.replace(/^[^\wÀ-ɏऀ-ॿ]+/, "").trim() : "";
  }

  var TASKS = {
    key: {
      label: function () { return T("gs_key", "Save your Private ID"); },
      tag: "private",
      guide: function () {
        return [{
          tab: "private", selector: "#pv-identity-card",
          title: T("gs_key_t", "Your Private ID lives here"),
          body: T("gs_key_b", "Press Show to see it. Write it down or save it somewhere only you can open."),
          nextLabel: T("gs_done", "Done"),
        }];
      },
    },
    family: {
      label: function () { return T("gs_family", "Add one family member"); },
      tag: "personal",
      guide: function () {
        return [
          {
            tab: "personal", selector: "#personal-top-tabs",
            title: T("gs_family_t1", "Your Personal timeline"),
            body: T("gs_family_b1", "Your family, your friends and the groups you make. Only the people in each one can see it."),
          },
          {
            tab: "personal",
            selector: function () { return visible("#family-activate-start-btn") ? "#family-activate-start-btn" : "#pt-family-panel"; },
            title: T("gs_family_t2", "Start with your parents"),
            body: T("gs_family_b2", "Press Activate Family Timeline and tell us about your parents. If they are already on Qumanity, you join their family instead of starting a new one."),
            nextLabel: T("gs_got_it", "Got it"),
          },
        ];
      },
    },
    public: {
      label: function () {
        if (state && state.global_account) return T("gs_public_glob", "Explore your country");
        var v = placeName();
        return v ? T("gs_public_named", "Read or vote on a post in {v}").replace("{v}", v) : T("gs_public", "Read or vote on a post in your village");
      },
      tag: function () { return state && state.global_account ? "global" : "public"; },
      seen: "public",
      guide: function () {
        if (state && state.global_account) {
          return [
            {
              tab: function () { clickRoot("global-root-tabs", "country"); return "global"; }, selector: "#bd-global-board .bd-feed",
              title: T("gs_country_t1", "Your country's timeline"),
              body: T("gs_country_b1", "Posts from members across {c}, newest first. Vote on any live post: the ones that hold up for seven days climb higher.").replace("{c}", countryName() || T("gs_your_country", "your country")),
            },
            {
              tab: "global", selector: "#global-root-tabs",
              title: T("gs_country_t2", "Go wider any time"),
              body: T("gs_country_b2", "Your continent and Earth have timelines too. Tap one to see what is happening there."),
              nextLabel: T("gs_done", "Done"),
            },
          ];
        }
        return [
          {
            tab: function () { clickRoot("public-root-tabs", "village"); return "public"; }, selector: "#bd-public-board .bd-feed",
            title: T("gs_public_t1", "Your village timeline"),
            body: T("gs_public_b1", "Posts from people who live in {v}. Vote on any live post: one that holds up for seven days climbs to the next place up.").replace("{v}", placeName() || T("gs_your_village", "your village")),
          },
          {
            tab: "public", selector: "#bd-public-board .bd-compose-bar",
            title: T("gs_public_t2", "Or say something yourself"),
            body: T("gs_public_b2", "Share an idea or a problem with your village. Nothing changes here until someone starts it."),
            nextLabel: T("gs_done", "Done"),
          },
        ];
      },
    },
    global: {
      label: function () {
        var c = countryName();
        return c ? T("gs_global_named", "See how {c} compares on Earth").replace("{c}", c) : T("gs_global", "See how your country compares on Earth");
      },
      tag: "global",
      seen: "global",
      guide: function () {
        return [
          {
            tab: "global", selector: "#global-root-tabs",
            title: T("gs_global_t1", "Your place in the world"),
            body: T("gs_global_b1", "Your country, your continent and Earth. Every member of Qumanity lives on one of these timelines."),
          },
          {
            tab: function () { clickRoot("global-root-tabs", "earth"); return "global"; }, selector: "#bd-global-board .bd-stats",
            title: T("gs_global_t2", "Compare with Stats"),
            body: T("gs_global_b2", "Stats shows who lives in each place: how many members, their ages, elements and star signs. Open it on any country, continent or Earth."),
            nextLabel: T("gs_done", "Done"),
          },
        ];
      },
    },
    contact: {
      label: function () { return T("gs_contact", "Add an email or phone for account recovery"); },
      tag: "private",
      guide: function () {
        return [{
          tab: "private", selector: "#edit-profile-btn",
          title: T("gs_contact_t", "A way back in"),
          body: T("gs_contact_b", "If you ever forget your PIN, an email or phone number helps you get back into your account. Add one in Edit Profile."),
          nextLabel: T("gs_open_edit", "Open Edit Profile"),
        }];
      },
      after: function (status) {
        if (status !== "done") return;
        var b = $("#edit-profile-btn");
        if (b) b.click();
        setTimeout(function () { var i = $("#edit-email"); if (i) i.focus(); }, 150);
      },
    },
  };
  var TAG_LABEL = {
    private: function () { return T("tab_private", "Private"); },
    personal: function () { return T("tab_personal", "Personal"); },
    public: function () { return T("tab_public", "Public"); },
    global: function () { return T("tab_global", "Global"); },
  };

  function openTask(key) {
    var task = TASKS[key];
    if (!task || !window.QumanityTutorial || !window.QumanityTutorial.guide) return;
    window.QumanityTutorial.guide(task.guide(), function (status) {
      var back = function () {
        var tab = document.querySelector('.qm-dash-tab[data-tab="private"]');
        if (tab && !tab.classList.contains("is-active") && key !== "contact") tab.click();
        if (task.after) task.after(status);
      };
      if (status === "done" && task.seen) api({ seen: task.seen }).then(apply).then(back, back);
      else { back(); refresh(); }
    });
  }

  // ---- Rendering -----------------------------------------------------------------------------

  function ensureResumeButton() {
    if (resumeBtn) return resumeBtn;
    var actions = $(".pv-hero-actions", panel);
    if (!actions) return null;
    resumeBtn = el("button", "qm-btn qm-btn-ghost gs-resume");
    resumeBtn.type = "button";
    resumeBtn.id = "gs-resume-btn";
    resumeBtn.addEventListener("click", function () {
      api({ skip: false }).then(function (d) { apply(d); if (card) card.scrollIntoView({ block: "center", behavior: "smooth" }); });
    });
    actions.appendChild(resumeBtn);
    return resumeBtn;
  }

  function setDot(on) {
    var tab = document.querySelector('.qm-dash-tab[data-tab="private"]');
    if (tab) tab.classList.toggle("gs-has-dot", !!on);
  }

  function ensureCard() {
    if (card) return card;
    card = el("section", "gs-card");
    card.id = "gs-card";
    card.setAttribute("aria-labelledby", "gs-title");
    // UI/UX Phase 2 (27 Dec 2026): above the one-screen Private account (profile column + tabs).
    var layout = $(".pv-layout", panel);
    var hero = $(".pv-hero", panel);
    if (layout) panel.insertBefore(card, layout);
    else if (hero && hero.nextSibling) hero.parentNode.insertBefore(card, hero.nextSibling);
    else panel.insertBefore(card, panel.firstChild);
    return card;
  }

  function removeCard() {
    if (card) card.remove();
    card = null;
  }

  function render() {
    var d = state;
    var left = d.total - d.done_count;
    var showCard = !d.complete && !d.skipped;
    setDot(!d.complete);

    var rb = ensureResumeButton();
    if (rb) {
      rb.hidden = d.complete || !d.skipped;
      rb.textContent = "🧭 " + T("gs_resume", "Getting started {i}/{n}").replace("{i}", d.done_count).replace("{n}", d.total);
    }
    if (!showCard) { if (!celebrating) removeCard(); return; }

    var c = ensureCard();
    c.innerHTML = "";

    var head = el("div", "gs-head");
    var h = el("h3", "gs-title", T("gs_title", "Getting started"));
    h.id = "gs-title";
    head.appendChild(h);
    head.appendChild(el("span", "gs-count", T("gs_count", "{i} of {n}").replace("{i}", d.done_count).replace("{n}", d.total)));
    var skip = el("button", "gs-skip", T("gs_skip", "Skip for now"));
    skip.type = "button";
    skip.title = T("gs_skip_hint", "Hide this until you next sign in. You can bring it back from Getting started above.");
    skip.addEventListener("click", function () { api({ skip: true }).then(apply); });
    head.appendChild(skip);
    c.appendChild(head);

    var bar = el("div", "gs-bar");
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", String(d.total));
    bar.setAttribute("aria-valuenow", String(d.done_count));
    var fill = el("i");
    fill.style.width = Math.round(100 * d.done_count / d.total) + "%";
    bar.appendChild(fill);
    c.appendChild(bar);

    if (d.bonus && d.bonus.status === "held") {
      var bonus = el("p", "gs-bonus");
      bonus.appendChild(el("span", "gs-coin", String(d.bonus.amount)));
      bonus.appendChild(document.createTextNode(
        (left === 1 ? T("gs_bonus_1", "One task left for your {n} welcome Qoins.")
          : T("gs_bonus", "Your {n} welcome Qoins are waiting. Finish all {t} tasks to get them.")).replace("{n}", d.bonus.amount).replace("{t}", d.total)));
      c.appendChild(bonus);
    }

    var list = el("ul", "gs-list");
    d.tasks.forEach(function (t) {
      var task = TASKS[t.key];
      if (!task) return;
      var li = el("li", t.done ? "is-done" : "");
      var btn = el("button", "gs-task");
      btn.type = "button";
      btn.disabled = !!t.done;
      btn.appendChild(el("span", "gs-check", t.done ? "✓" : ""));
      btn.appendChild(el("span", "gs-label", task.label()));
      var tag = typeof task.tag === "function" ? task.tag() : task.tag;
      btn.appendChild(el("span", "gs-tag gs-tag-" + tag, TAG_LABEL[tag]()));
      if (!t.done) btn.appendChild(el("span", "gs-go", "›"));
      if (t.done) btn.setAttribute("aria-label", task.label() + " — " + T("gs_done_sr", "done"));
      btn.addEventListener("click", function () { openTask(t.key); });
      li.appendChild(btn);
      list.appendChild(li);
    });
    c.appendChild(list);
  }

  function celebrate(d) {
    celebrating = true;
    var c = ensureCard();
    c.innerHTML = "";
    c.classList.add("gs-card--done");
    c.appendChild(el("div", "gs-big-coin", String(d.bonus.amount)));
    c.appendChild(el("h3", "gs-title", T("gs_all_done", "You're all set")));
    c.appendChild(el("p", "gs-done-text", T("gs_credited", "{n} welcome Qoins are now in your wallet. Use them to request a service, trade, or support your village.").replace("{n}", d.bonus.amount)));
    var ok = el("button", "qm-btn qm-btn-primary", T("gs_thanks", "Thank you"));
    ok.type = "button";
    ok.addEventListener("click", function () { celebrating = false; removeCard(); });
    c.appendChild(ok);
    c.scrollIntoView({ block: "center", behavior: "smooth" });
    // The wallet card on this tab shows the new balance straight away.
    fetch("/api/wallet/balance").then(function (r) { return r.json(); }).then(function (w) {
      var b = document.getElementById("qm-wallet-balance");
      var m = document.getElementById("qm-wallet-modal-balance");
      if (b) b.textContent = w.balance_qoins;
      if (m) m.textContent = w.balance_qoins;
    }).catch(function () {});
  }

  function apply(d) {
    if (!d || !d.tasks) return d;
    state = d;
    render();
    if (d.credited_now && d.bonus && d.bonus.amount) celebrate(d);
    return d;
  }

  // Wait for the page's words (qm_i18n.js), so nothing here shows in English first (localization Step 4).
  var wordsReady = window.QM && QM.i18n && QM.i18n.ready ? QM.i18n.ready.catch(function () {}) : Promise.resolve();
  function refresh() { return Promise.all([api(), wordsReady]).then(function (res) { return apply(res[0]); }).catch(function () {}); }
  // The dashboard's language menu redraws the checklist in the new language.
  document.addEventListener("qm-lang", function () { if (state) render(); });

  // Wait while the first-day welcome is open; it hands over to the tour, which ends on this tab.
  document.addEventListener("qm:tour-ended", refresh);
  window.addEventListener("focus", function () { if (state && !state.complete) refresh(); });
  window.QumanityChecklist = { refresh: refresh };
  refresh();
})();
