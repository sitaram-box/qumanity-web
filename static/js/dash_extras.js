/**
 * dash_extras.js — Kundali modal, Time-box popup, daily-language setting, modal plumbing for the dashboard.
 */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var tr = function (k, f) { return window.qmTr ? window.qmTr(k, f) : f; };
  // Localization plan Step 6: T(key, English, vars) reads the current language at call time, so
  // anything drawn with it is redrawn on "qm-lang" (see the end of this file).
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }
  // Zodiac terms arrive in English from the server; "zodiac.<kind>." + the lower-case English name
  // (DYNAMIC_KEYS in scripts/i18n_extract.py), seeded from static/data/zodiac_terms_i18n.json.
  function zodiacTerm(kind, name) { return name ? T("zodiac." + kind + "." + String(name).toLowerCase().replace(/\s+/g, "_"), name) : name; }
  // "Rohini (pada 2)" (timebox_core) -> the nakshatra's own name, pada kept.
  function nakshatraLabel(text) {
    var m = /^(.*) \(pada (\d)\)$/.exec(text || "");
    if (!m) return zodiacTerm("nakshatra", text);
    return zodiacTerm("nakshatra", m[1]) + " (" + T("dash.timebox.pada", "pada {n}", { n: N(Number(m[2])) }) + ")";
  }
  function planetLabel(name) { return zodiacTerm("planet", name); }
  function signLabel(name) {
    // "Aquarius 10°" (the rising sign with its degree): name the sign, keep the degree.
    var m = /^(\S+) (\d+°.*)$/.exec(name || "");
    return m ? zodiacTerm("sign", m[1]) + " " + m[2] : zodiacTerm("sign", name);
  }
  function tithiLabel(text) { return window.QM && QM.vedicDate ? QM.vedicDate.tithi(text) : text; }
  function elementLabel(name) { return zodiacTerm("element", name); }
  // "Mesha (Aries)" (timebox_core's Rashi (Sign)): in a language that has the sign's own name,
  // that name alone (it is the Rashi); otherwise as sent.
  function rashiLabel(text) {
    var m = /^(.*) \(([^)]+)\)$/.exec(text || "");
    if (!m) return text;
    var own = signLabel(m[2]);
    return own !== m[2] ? own : text;
  }
  // "Somavara (Monday)" -> the weekday's own name where the language has one.
  function vaarLabel(text) {
    var m = /^(.*) \(([^)]+)\)$/.exec(text || "");
    if (!m) return text;
    var own = zodiacTerm("weekday", m[2]);
    return own !== m[2] ? own : text;
  }
  // "Kartika (Shukla paksha)" -> lunar month + fortnight.
  function chandraMaasLabel(text) {
    // 2026-12-26: purnimanta month of the Vedic day, "Adhika " in front for an extra month.
    var m = /^(Adhika )?(\S+) \((Shukla|Krishna) paksha\)$/.exec(text || "");
    if (!m) return text;
    var paksha = m[3] === "Shukla" ? T("dash.timebox.shukla_paksha", "Shukla paksha") : T("dash.timebox.krishna_paksha", "Krishna paksha");
    var month = zodiacTerm("lunar_month", m[2]);
    if (m[1]) month = T("common.vedic.adhika", "Adhika {month}", { month: month });
    return month + " (" + paksha + ")";
  }

  function openModal(m) { m.hidden = false; }
  function closeModal(m) { m.hidden = true; }
  Array.prototype.forEach.call(document.querySelectorAll(".dq-modal"), function (m) {
    m.addEventListener("click", function (e) { if (e.target === m || e.target.hasAttribute("data-close")) closeModal(m); });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") Array.prototype.forEach.call(document.querySelectorAll(".dq-modal"), closeModal);
  });

  function api(url, body) {
    var opt = body !== undefined ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    return fetch(url, opt).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong")); return j; }); });
  }

  // ---- Item 10: Logout rating gate ----
  // First logout of the lunar cycle -> Rating screen; any later logout this same
  // cycle -> straight to the "Are you sure?" confirm (server tracks this, not the
  // browser, so it holds across devices/sessions too).
  var ratingModal = $("rating-modal"), logoutConfirmModal = $("logout-confirm-modal");
  var ratingStarsRow = $("rating-stars");
  var ratingStars = ratingStarsRow ? Array.prototype.slice.call(ratingStarsRow.querySelectorAll(".qm-star")) : [];
  var currentRating = 0;

  function paintStars(value) {
    ratingStars.forEach(function (btn) {
      btn.classList.toggle("is-filled", parseInt(btn.getAttribute("data-value"), 10) <= value);
    });
  }
  ratingStars.forEach(function (btn) {
    var v = parseInt(btn.getAttribute("data-value"), 10);
    btn.addEventListener("click", function () { currentRating = v; paintStars(currentRating); });
    btn.addEventListener("mouseenter", function () { paintStars(v); });
  });
  if (ratingStarsRow) ratingStarsRow.addEventListener("mouseleave", function () { paintStars(currentRating); });

  function openLogoutConfirm() {
    if (ratingModal) closeModal(ratingModal);
    openModal(logoutConfirmModal);
  }

  Array.prototype.forEach.call(document.querySelectorAll(".qm-logout-btn"), function (btn) {
    btn.addEventListener("click", function () {
      api("/api/user/review-status")
        .then(function (res) {
          if (res.reviewed || !ratingModal) {
            openModal(logoutConfirmModal);
          } else {
            currentRating = 0;
            paintStars(0);
            $("rating-review-text").value = "";
            openModal(ratingModal);
          }
        })
        .catch(function () { openModal(logoutConfirmModal); }); // never trap logout behind a failed check
    });
  });

  var ratingSkipBtn = $("rating-skip-btn"), ratingSubmitBtn = $("rating-submit-btn");
  if (ratingSkipBtn) ratingSkipBtn.addEventListener("click", openLogoutConfirm); // Skip never saves
  if (ratingSubmitBtn) ratingSubmitBtn.addEventListener("click", function () {
    var review = $("rating-review-text").value.trim();
    api("/api/user/review", { rating: currentRating || null, review: review || null })
      .then(openLogoutConfirm)
      .catch(openLogoutConfirm); // don't trap the user behind a failed save either
  });

  // ---- Unified notification bell (Commit 5): one bell, one dropdown, two sections --
  // Announcements (unread council broadcasts) and Notifications (unread personal chats +
  // pending people-requests). Badge = sum of both counts, from the same two polled endpoints
  // as before (no new polling). The ?with_items=1 fetch and the announcements-recent fetch are
  // both lazy: only made when the dropdown is opened, never on the 30s badge poll.
  var notifBtn = $("notif-btn"), notifBadge = $("notif-badge"), notifMenu = $("notif-menu"), notifWrap = $("notif-wrap");
  var notifAnnounceList = $("notif-announce-list"), notifPersonalList = $("notif-personal-list");
  var notifAnnounceViewAll = $("notif-announce-viewall"), notifPersonalViewAll = $("notif-personal-viewall");
  if (notifBtn) {
    var lastAnnounceTotal = 0, lastPersonalTotal = 0;

    function jumpToTab(tabName) {
      var tabBtn = document.querySelector('.qm-dash-tab[data-tab="' + tabName + '"]');
      if (tabBtn) tabBtn.click();
    }

    function paintBadge() {
      var total = lastAnnounceTotal + lastPersonalTotal;
      if (total > 0) { notifBadge.textContent = total > 99 ? "99+" : total; notifBadge.hidden = false; }
      else { notifBadge.hidden = true; }
    }
    function refreshAnnounceCount() {
      api("/api/announcements/unread-count").then(function (d) { lastAnnounceTotal = d.total; paintBadge(); }).catch(function () {});
    }
    function refreshPersonalCount() {
      api("/api/notifications/summary").then(function (d) { lastPersonalTotal = d.total; paintBadge(); }).catch(function () {});
    }

    function closeMenu() { notifMenu.hidden = true; notifBtn.setAttribute("aria-expanded", "false"); }

    function renderAnnounceSection(items) {
      notifAnnounceList.innerHTML = "";
      if (!items.length) {
        var li = el("li", "", T("dash.notif.no_unread_announcements", "No unread announcements")); li.style.padding = "9px 12px"; notifAnnounceList.appendChild(li);
        return;
      }
      items.forEach(function (a) {
        var li = el("li");
        var b = document.createElement("button"); b.type = "button";
        b.innerHTML = "<span></span>";
        b.firstChild.textContent = (a.title ? a.title + " — " : "") + a.body.slice(0, 60) + (a.body.length > 60 ? "…" : "");
        b.addEventListener("click", function () {
          api("/api/announcements/" + a.id + "/read", {}).then(function () {
            closeMenu();
            refreshAnnounceCount();
            var targetTab = (a.location_level === "continent" || a.location_level === "country" || a.location_level === "earth") ? "global" : "public";
            jumpToTab(targetTab);
          }).catch(function () {});
        });
        li.appendChild(b); notifAnnounceList.appendChild(li);
      });
    }

    function renderPersonalSection(items) {
      notifPersonalList.innerHTML = "";
      if (!items.length) {
        var li = el("li", "", T("dash.notif.nothing_new", "Nothing new")); li.style.padding = "9px 12px"; notifPersonalList.appendChild(li);
        return;
      }
      items.forEach(function (it) {
        var li = el("li");
        var b = document.createElement("button"); b.type = "button"; b.textContent = it.title || "Unknown";
        b.addEventListener("click", function () {
          var after = function () { closeMenu(); jumpToTab("personal"); setTimeout(refreshPersonalCount, 1000); };
          if (it.kind === "private" || it.kind === "group") {
            api("/api/notifications/mark-read", { kind: it.kind, id: it.id }).then(after).catch(after);
          } else if (it.kind === "council" || it.kind === "query") {
            // A reply to the member's own council message or Admin query: open it in /qmail,
            // which marks it read when the reply is fetched.
            closeMenu();
            window.location.href = "/qmail#" + it.kind + "-" + it.id;
          } else {
            after(); // pending people-request: no read-state to mark, just surface it
          }
        });
        li.appendChild(b); notifPersonalList.appendChild(li);
      });
    }

    notifBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      var opening = notifMenu.hidden;
      closeMenu();
      if (opening) {
        notifMenu.hidden = false; notifBtn.setAttribute("aria-expanded", "true");
        api("/api/announcements/unread-recent?limit=5").then(function (d) { renderAnnounceSection(d.announcements); }).catch(function () { renderAnnounceSection([]); });
        api("/api/notifications/summary?with_items=1").then(function (d) { renderPersonalSection(d.items || []); }).catch(function () { renderPersonalSection([]); });
      }
    });
    if (notifPersonalViewAll) notifPersonalViewAll.addEventListener("click", function () { closeMenu(); jumpToTab("personal"); });
    if (notifAnnounceViewAll) notifAnnounceViewAll.addEventListener("click", function () {
      closeMenu();
      var modal = $("announce-viewall-modal"), listEl = $("announce-viewall-list"), emptyEl = $("announce-viewall-empty");
      if (!modal) return;
      listEl.innerHTML = ""; emptyEl.hidden = true;
      modal.hidden = false;
      api("/api/announcements/unread-recent?limit=20").then(function (d) {
        emptyEl.hidden = d.announcements.length > 0;
        d.announcements.forEach(function (a) {
          var li = el("li", "qm-announce-item");
          if (a.title) li.appendChild(el("b", "", a.title));
          li.appendChild(el("p", "", a.body));
          listEl.appendChild(li);
        });
      }).catch(function () { emptyEl.hidden = false; emptyEl.textContent = T("dash.notif.could_not_load", "Could not load announcements right now."); });
    });
    document.addEventListener("click", function (e) { if (!notifWrap.contains(e.target)) closeMenu(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeMenu(); });

    refreshAnnounceCount();
    refreshPersonalCount();
    setInterval(function () { refreshAnnounceCount(); refreshPersonalCount(); }, 30000);
  }

  // ---- Public search ID + past Account IDs ----
  var scEl = $("pv-search-code");
  // Header copy (2026-12-01, Dashboard Redesign Phase 1): the SAME value as pv-search-code above,
  // just also mirrored into the header brand block -- one /api/people/me fetch, two display spots.
  var brandPidTextEl = $("qm-dash-brand-pid-text"), brandPidBtn = $("qm-dash-brand-pid");
  // 2026-12-02 (Public ID unification): d.public_id is the permanent users.public_id_12 -- the
  // same number printed on the Q-Card. d.search_code is only a server-side alias of it now.
  if (scEl) api("/api/people/me").then(function (d) {
    var publicId = d.public_id || d.search_code || "";
    var formatted = publicId ? publicId.replace(/(\d{4})(?=\d)/g, "$1 ") : "—";
    scEl.textContent = formatted;
    if (brandPidTextEl) brandPidTextEl.textContent = formatted;
    if (brandPidBtn) brandPidBtn.dataset.raw = publicId;
    var histBtn = $("account-history-btn"), histBox = $("account-history-box");
    function renderHistory() {
      histBox.innerHTML = "";
      d.account_history.forEach(function (a) {
        var loc = JSON.parse(a.present_location_json);
        var place = (loc.village || loc.district || loc.state || loc.country || {}).name || "";
        var row = el("div", "pv-field");
        var lbl = el("label", "", (a.is_current ? T("dash.account.active", "✅ Active") : T("dash.account.inactive", "⏸️ Inactive")) + " · " +
          (window.QM && QM.i18n ? QM.i18n.fmtDate(a.created_at) : new Date(a.created_at).toLocaleDateString()));
        row.appendChild(lbl);
        var line = el("span", "", a.account_id + " — " + place + " ");
        if (!a.is_current) {
          var sw = document.createElement("button"); sw.type = "button"; sw.className = "sg-btn"; sw.textContent = T("dash.account.switch_to_this", "Switch to this");
          sw.addEventListener("click", function () {
            api("/api/people/account-ids/switch", { row_id: a.id }).then(function () { location.reload(); }).catch(function (e) { alert(e.message); });
          });
          line.appendChild(sw);
        }
        row.appendChild(line);
        histBox.appendChild(row);
      });
      var reqBtn = el("button", "sg-btn", T("dash.account.request_new_id", "📍 Request new Account ID (moved to a new place)")); reqBtn.type = "button";
      reqBtn.addEventListener("click", function () {
        var state = window.prompt(T("dash.account.which_state", "What state/province have you moved to?")); if (!state) return;
        var village = window.prompt(T("dash.account.which_village", "Village/area name (if you know it — optional):"));
        var present = { state: { name: state } };
        if (village) present.village = { name: village };
        api("/api/people/account-ids/request", { present_location: present })
          .then(function () { alert(T("dash.account.request_sent", "Sent — a council member in your new area will review and confirm it.")); })
          .catch(function (e) { alert(e.message); });
      });
      histBox.appendChild(reqBtn);
    }
    histBtn.addEventListener("click", function () {
      histBox.hidden = !histBox.hidden;
      if (histBox.hidden || histBox.dataset.loaded) return;
      histBox.dataset.loaded = "1";
      renderHistory();
    });
  }).catch(function () {});

  // ---- Header Public ID: click to copy (2026-12-01, Dashboard Redesign Phase 1) ----
  if (brandPidBtn) brandPidBtn.addEventListener("click", function (e) {
    // Nested inside .qm-dash-brand, beside (not inside) the logo's own <a> -- stopPropagation
    // isn't strictly needed given the current markup, but keeps this button's click from ever
    // being treated as a logo click if the markup around it changes later.
    e.preventDefault();
    e.stopPropagation();
    var raw = brandPidBtn.dataset.raw;
    if (!raw) return;
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(raw);
    var icon = brandPidBtn.querySelector(".qm-dash-brand-copy-icon");
    var original = icon ? icon.textContent : null;
    brandPidBtn.classList.add("is-copied");
    if (icon) icon.textContent = "✓";
    clearTimeout(brandPidBtn._copyResetTimer);
    brandPidBtn._copyResetTimer = setTimeout(function () {
      brandPidBtn.classList.remove("is-copied");
      if (icon && original !== null) icon.textContent = original;
    }, 1500);
  });

  // ---- Election history ----
  var ehCard = $("election-history-card");
  if (ehCard) {
    function partySelect(id, value, parties) {
      var s_ = document.createElement("select"); s_.id = id;
      var blank = document.createElement("option"); blank.value = ""; blank.textContent = T("dash.election_history.not_recorded", "— not recorded —"); s_.appendChild(blank);
      parties.forEach(function (p) { var o = document.createElement("option"); o.value = p.code; o.textContent = p.label; if (p.code === value) o.selected = true; s_.appendChild(o); });
      return s_;
    }
    // A locked slot (a past election that's already been answered) renders as a read-only chip,
    // not a <select> -- matches election_core.save_party_history's own immutability rule exactly:
    // once a past slot has a real saved value, any attempt to change it is rejected server-side,
    // so the UI shouldn't offer to change it at all. A past slot with NO saved value yet (never
    // answered) still gets the normal editable dropdown, since that first save is still allowed.
    function partyLockedChip(value, parties) {
      var label = (parties.filter(function (p) { return p.code === value; })[0] || {}).label || value;
      return el("span", "eh-locked-chip", "🔒 " + label);
    }
    // Drawn by drawElectionHistory(d) so a language switch redraws it from the same answer.
    var ehData = null, years = [];
    function partyLabel(code, label) {
      // India's party names and "Not Voted" are catalogued; other countries keep their own names.
      return T("dash.party." + (code === "NOTVOTED" ? "notvoted" : ehCountry + "." + code.toLowerCase()), label);
    }
    var ehCountry = "ind";
    function drawElectionHistory(d) {
      ehCountry = String(d.country || "IND").toLowerCase();
      var parties = d.parties.map(function (p) { return { code: p[0], label: partyLabel(p[0], p[1]) }; });
      // Always the 2 most recent elections + the next one, rolling forward automatically
      // (election_core.loksabha_years) -- never a fixed year list.
      years = d.party.loksabha_years.map(String);
      var nextYear = years[years.length - 1];
      var lsRow = $("eh-loksabha");
      lsRow.innerHTML = "";
      years.forEach(function (y) {
        var value = d.party.loksabha[y] || "";
        var locked = y !== nextYear && !!value;
        var wrap = el("div", "pv-lang");
        wrap.appendChild(el("label", "", y === nextYear ? T("dash.election_history.year_planning", "{year} (planning to)", { year: y }) : y));
        wrap.appendChild(locked ? partyLockedChip(value, parties) : partySelect("eh-ls-" + y, value, parties));
        lsRow.appendChild(wrap);
      });
      var vsRow = $("eh-vidhansabha");
      vsRow.innerHTML = "";
      [["last", T("dash.election_history.last_election", "Last election")], ["next", T("dash.election_history.next_election", "Next election")]].forEach(function (k) {
        var value = d.party.vidhansabha[k[0]] || "";
        var locked = k[0] === "last" && !!value;
        var wrap = el("div", "pv-lang");
        wrap.appendChild(el("label", "", k[1]));
        wrap.appendChild(locked ? partyLockedChip(value, parties) : partySelect("eh-vs-" + k[0], value, parties));
        vsRow.appendChild(wrap);
      });
      var qp = $("eh-qpunch"); qp.innerHTML = ""; $("eh-qpunch-empty").hidden = d.qpunch.length > 0;
      d.qpunch.forEach(function (v) {
        var li = document.createElement("li");
        li.textContent = T("dash.election_history.qpunch_row", "{year} {sign} cycle: voted for {candidate}", { year: String(v.year), sign: signLabel(v.sign), candidate: v.candidate }) +
          " " + (v.won ? T("dash.election_history.won", "✅ Won") : T("dash.election_history.lost", "❌ Lost"));
        qp.appendChild(li);
      });
    }
    $("eh-save-btn").addEventListener("click", function () {
      var payload = { loksabha: {}, vidhansabha: {} };
      // Only read editable slots -- a locked slot has no <select> to read from anymore, and
      // resubmitting its already-saved value isn't needed (the backend only rejects a CHANGE).
      years.forEach(function (y) { var s_ = $("eh-ls-" + y); if (s_) payload.loksabha[y] = s_.value; });
      var vsLast = $("eh-vs-last"); if (vsLast) payload.vidhansabha.last = vsLast.value;
      var vsNext = $("eh-vs-next"); if (vsNext) payload.vidhansabha.next = vsNext.value;
      api("/api/election-history", payload).then(function () { $("eh-saved").hidden = false; setTimeout(function () { $("eh-saved").hidden = true; }, 2500); }).catch(function (e) { alert(e.message); });
    });
    document.addEventListener("qm-lang", function () {
      if (!ehData) return;
      // Keep what the member picked but has not saved yet (saved values stay as the server sent them).
      var picked = {};
      Array.prototype.forEach.call(ehCard.querySelectorAll("select"), function (sel) { picked[sel.id] = sel.value; });
      drawElectionHistory(ehData);
      Object.keys(picked).forEach(function (id) { var sel = $(id); if (sel) sel.value = picked[id]; });
    });
    api("/api/election-history").then(function (d) {
      ehData = d;
      drawElectionHistory(d);
    }).catch(function () {});
  }

  // ---- "Your Wallet" modal (2026-11-08, Phase 1 workstream 1.5) ----
  // Was an inline-toggled box on the Private tab's wallet card; now opens
  // #qm-wallet-history-modal instead (see that modal's own comment in dashboard.html for why it's
  // a new, small, dedicated modal rather than a repurposed #qm-stats-modal). The fetch/rendering
  // itself is unchanged -- same GET /api/wallet/history (session-scoped, no id -- never another
  // user's data), same week-grouped shape -- only its target element and the loading/error states
  // around it are new. Cached after the first successful load (box.dataset.loaded) so reopening
  // the modal never re-fetches needlessly; a failed load is NOT cached, so reopening retries.
  var whBtn = $("qm-wallet-history-btn");
  var whModal = $("qm-wallet-history-modal");
  if (whBtn && whModal) whBtn.addEventListener("click", function () {
    openModal(whModal);
    var box = $("qm-wallet-modal-history");
    var loading = $("qm-wallet-modal-loading");
    var error = $("qm-wallet-modal-error");
    var empty = $("qm-wallet-modal-empty");
    if (box.dataset.loaded) return; // already loaded this page view -- no duplicate request
    loading.hidden = false; error.hidden = true; empty.hidden = true; box.innerHTML = "";
    api("/api/wallet/history").then(function (h) {
      loading.hidden = true;
      box.dataset.loaded = "1";
      if (!h.weeks.length) { empty.hidden = false; return; }
      if (h.older_weeks_hidden) box.appendChild(el("p", "qm-dash-empty", T("dash.wallet.older_weeks_council_only", "{n} older week(s) — council members only.", { n: h.older_weeks_hidden })));
      h.weeks.forEach(function (wk) {
        var w = el("div", "wh-week");
        w.appendChild(el("b", "", wk.start + " – " + wk.end + " · " + (wk.change >= 0 ? "+" : "") + T("dash.stats.n_qoins", "{n} Qoins", { n: wk.change })));
        wk.rows.forEach(function (r) { w.appendChild(el("small", "", (r.amount >= 0 ? "+" : "") + N(r.amount) + " · " + r.reason)); });
        box.appendChild(w);
      });
    }).catch(function (e) {
      loading.hidden = true;
      error.hidden = false;
      error.textContent = e.message || T("dash.wallet.could_not_load_history", "Could not load your transaction history.");
    });
  });

  // ---- Kundali (North Indian style, Moon-based -- House 1 = the Moon's own sign) ----
  // The chart SVG itself is built server-side (kundali_analyser.chart_svg) from verified
  // ephemeris data; the client only injects it and renders the analysis around it.
  var kBtn = $("kundali-btn"), kModal = $("kundali-modal");
  var kundaliBuilt = false;
  // Draws the Kundali modal's chart notes, table and analysis from window.QM_KUNDALI. Planet,
  // sign and element names go through the catalog; it is drawn again after a language switch.
  // Owner 2026-12-26: three chart types, picked with the switch above the chart. Lagna (House 1 =
  // rising sign) opens first; without a recorded birth time the Moon chart opens instead (the
  // server sets k.basis). Houses in the chart, the table, House strength and Drishti all follow
  // the chart shown. More types can be added to BASIS_INFO once the server sends them in k.charts.
  var BASIS_INFO = {
    lagna: { caption: function () { return T("dash.kundali.caption_lagna", "North Indian style · House 1 (top) is your rising sign at birth (Lagna)."); },
             aria: function () { return T("dash.kundali.chart_aria_lagna", "Your birth chart in 12 houses, House 1 is your rising sign"); } },
    chandra: { caption: function () { return T("dash.kundali.chart_caption", "North Indian style · House 1 (top) is the sign the Moon occupies (Chandra Lagna)."); },
               aria: function () { return T("dash.kundali.chart_aria", "Your birth chart in 12 houses, House 1 is the sign of your Moon"); } },
    surya: { caption: function () { return T("dash.kundali.caption_surya", "North Indian style · House 1 (top) is the sign the Sun occupies (Surya Lagna)."); },
             aria: function () { return T("dash.kundali.chart_aria_surya", "Your birth chart in 12 houses, House 1 is the sign of your Sun"); } },
  };
  var kBasis = null;
  function kView(k, basis) { return (k.charts && k.charts[basis]) || k; }
  function drawBasisSwitch(k) {
    var box = $("kd-basis");
    if (!box) return;
    var bases = k.charts ? Object.keys(BASIS_INFO).filter(function (b) { return k.charts[b]; }) : [];
    box.hidden = bases.length < 2;
    // No recorded birth time: the server sends no Lagna chart. Its button stays in view but cannot
    // be picked, and says why, so members see that the chart exists once a birth time is added.
    var noTime = k.birth_time_known === false;
    if (noTime && bases.length) box.hidden = false;
    Array.prototype.forEach.call(box.querySelectorAll("[data-basis]"), function (b) {
      var on = b.getAttribute("data-basis") === kBasis;
      var missing = bases.indexOf(b.getAttribute("data-basis")) < 0;
      var locked = missing && noTime && b.getAttribute("data-basis") === "lagna";
      b.hidden = missing && !locked;
      b.classList.toggle("is-pending", locked);
      if (locked) {
        b.textContent = T("dash.kundali.basis_lagna_pending", "Lagna: add birth time");
        b.title = T("dash.kundali.lagna_needs_time", "Needs your birth time");
      } else if (b.getAttribute("data-basis") === "lagna") {
        b.textContent = T("dash.kundali.basis_lagna", "Lagna (rising sign)");
        b.removeAttribute("title");
      }
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-checked", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    });
    if (!box.__wired) {
      box.__wired = true;
      box.addEventListener("click", function (e) {
        var b = e.target.closest("[data-basis]");
        if (b && b.classList.contains("is-pending")) { addBirthTime(); return; }
        if (!b || b.getAttribute("data-basis") === kBasis) return;
        kBasis = b.getAttribute("data-basis");
        buildKundali();
        var now = box.querySelector('[data-basis="' + kBasis + '"]'); if (now) now.focus();
      });
      // Arrow keys move along the switch, as in any radio group.
      box.addEventListener("keydown", function (e) {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        var items = Array.prototype.filter.call(box.querySelectorAll("[data-basis]"), function (x) { return !x.hidden && !x.classList.contains("is-pending"); });
        var i = items.findIndex(function (x) { return x.getAttribute("data-basis") === kBasis; });
        var next = items[(i + (e.key === "ArrowRight" ? 1 : items.length - 1)) % items.length];
        if (next) { e.preventDefault(); next.click(); }
      });
    }
  }
  // Owner 2026-12-26: a member without a birth time sees the Lagna as pending, with a button that
  // goes straight to adding it. The "Birth date and time" form and its saving rules belong to
  // thread "Limit birth date and time changes" (window.QM_openBirthDetails / #birth-details-btn);
  // until it is there, Edit Profile opens. Once the time is saved, "qm-birth-time-saved" reloads
  // the page so the server's Lagna chart appears.
  function addBirthTime() {
    if (kModal) closeModal(kModal);
    if (typeof window.QM_openBirthDetails === "function") window.QM_openBirthDetails();
    else if ($("birth-details-btn")) $("birth-details-btn").click();
    else if ($("edit-profile-btn")) $("edit-profile-btn").click();
    document.dispatchEvent(new CustomEvent("qm-add-birth-time"));
  }
  document.addEventListener("qm-birth-time-saved", function () { window.location.reload(); });
  function buildKundali() {
    var k = window.QM_KUNDALI;
    if (!kBasis || !(k.charts && k.charts[kBasis])) kBasis = k.basis || "chandra";
    var v = kView(k, kBasis);
    drawBasisSwitch(k);
    var note = $("kd-basis-note");
    if (note) {
      note.hidden = k.birth_time_known !== false;
      var nb = $("kd-add-birth-time");
      if (nb && !nb.__wired) { nb.__wired = true; nb.addEventListener("click", addBirthTime); }
      $("kd-basis-text").textContent = T("dash.kundali.no_birth_time", "Your birth time is not recorded, so your Lagna (rising sign) is pending and the Lagna chart is not shown. The Moon's degree, nakshatra and pada are approximate (≈), and so are the Dasha dates.");
    }
    // The coloured chart drawn here (qm_kundali_chart.js) from the houses the server worked out;
    // the server's own SVG stays as the fallback.
    var ascRow = v.table.filter(function (r) { return r.point === "Ascendant"; })[0];
    if (window.QM && QM.kundaliChart && v.houses) {
      $("kundali-chart").innerHTML = "";
      var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      $("kundali-chart").appendChild(svg);
      var houses = [], pls = [];
      for (var hn = 1; hn <= 12; hn++) {
        var hh = v.houses[hn] || v.houses[String(hn)];
        houses.push({ n: hn, sign: hh.sign });
        hh.points.forEach(function (name) { pls.push({ name: name, house: hn, retro: false }); });
      }
      QM.kundaliChart.draw(svg, { houses: houses, planets: pls, ascHouse: ascRow ? ascRow.house : null,
        aria: (BASIS_INFO[kBasis] || BASIS_INFO.chandra).aria() });
      var key = document.createElement("div");
      $("kundali-chart").appendChild(key);
      // The birth data holds no retrograde flag, so the ℞ line is left out of this key.
      QM.kundaliChart.legend(key, { asc: !!ascRow, retro: false });
    } else $("kundali-chart").innerHTML = k.chart_svg;
    var cap = document.createElement("p"); cap.className = "qm-timeline-note";
    cap.textContent = (BASIS_INFO[kBasis] || BASIS_INFO.chandra).caption();
    $("kundali-chart").appendChild(cap);
    if (k.ascendant_note) {
      var ascNote = document.createElement("p"); ascNote.className = "qm-timeline-note";
      ascNote.textContent = k.ascendant_note;
      $("kundali-chart").appendChild(ascNote);
    }

    var tb = $("kundali-rows");
    tb.innerHTML = "";
    if (k.birth_time_known === false) {
      // Where the Lagna row would be: pending, with the same button.
      var pr = document.createElement("tr"); pr.className = "kd-row-pending";
      var c0 = document.createElement("td"); c0.textContent = planetLabel("Ascendant");
      var c1 = document.createElement("td"); c1.colSpan = 6;
      var pb = document.createElement("button"); pb.type = "button"; pb.className = "kd-pending-link";
      pb.textContent = T("dash.kundali.lagna_pending_row", "Pending: add your birth time to see your Lagna");
      pb.addEventListener("click", addBirthTime);
      c1.appendChild(pb); pr.appendChild(c0); pr.appendChild(c1); tb.appendChild(pr);
    }
    v.table.forEach(function (r) {
      var tr_ = document.createElement("tr");
      if (r.point === "Ascendant") tr_.className = "is-asc";
      // "≈": worked out from 12:00 noon because no birth time is recorded.
      var ap = r.approx ? "≈ " : "";
      [planetLabel(r.point), signLabel(r.sign), elementLabel(r.element), ap + r.degree, ap + zodiacTerm("nakshatra", r.nakshatra), ap + N(r.pada), N(r.house)].forEach(function (val) {
        var td = document.createElement("td"); td.textContent = val; tr_.appendChild(td);
      });
      tb.appendChild(tr_);
    });

    var elWrap = $("kd-elements");
    elWrap.innerHTML = "";
    var maxEl = Math.max.apply(null, Object.keys(k.elemental_balance.counts).map(function (e) { return k.elemental_balance.counts[e]; })) || 1;
    Object.keys(k.elemental_balance.counts).forEach(function (name) {
      var count = k.elemental_balance.counts[name];
      var row = el("div", "kd-el-row");
      row.appendChild(el("span", "kd-el-label", name === k.elemental_balance.dominant
        ? T("dash.kundali.element_dominant", "{element} (dominant)", { element: elementLabel(name) }) : elementLabel(name)));
      var track = el("div", "kd-el-track");
      var fill = el("div", "kd-el-fill"); fill.style.width = Math.round(100 * count / maxEl) + "%";
      // 2026-12-26: each bar in its element's colour, as in the chart above.
      if (window.QM && QM.kundaliChart && QM.kundaliChart.TONE[name]) fill.style.background = QM.kundaliChart.TONE[name].base;
      track.appendChild(fill); row.appendChild(track);
      row.appendChild(el("span", "kd-el-count", N(count)));
      elWrap.appendChild(row);
    });

    var housesWrap = $("kd-houses");
    housesWrap.innerHTML = "";
    for (var n = 1; n <= 12; n++) {
      var h = v.house_strength[n] || v.house_strength[String(n)];
      var card = el("div", "kd-house kd-house--" + h.status);
      card.appendChild(el("b", "", T("dash.kundali.house_n", "House {n}", { n: n }) + " · " + signLabel(h.sign)));
      var status = T("dash.house_status." + h.status, h.status.charAt(0).toUpperCase() + h.status.slice(1));
      card.appendChild(el("span", "", status + " — " + (h.occupants.length ? h.occupants.map(planetLabel).join(", ") : T("dash.kundali.house_empty", "empty"))));
      housesWrap.appendChild(card);
    }

    var aspWrap = $("kd-aspects");
    aspWrap.innerHTML = "";
    Object.keys(v.aspects).forEach(function (planet) {
      var row = el("p", "kd-aspect-row");
      row.appendChild(el("b", "", planetLabel(planet) + ": "));
      var houses = v.aspects[planet].map(N).join(", ");
      row.appendChild(document.createTextNode(v.aspects[planet].length > 1
        ? T("dash.kundali.views_houses", "views houses {houses}", { houses: houses })
        : T("dash.kundali.views_house", "views house {houses}", { houses: houses })));
      aspWrap.appendChild(row);
    });

    var dashaWrap = $("kd-dasha");
    dashaWrap.innerHTML = "";
    // Without a birth time the Moon's degree, and so every Dasha date, is approximate.
    var da = k.birth_time_known === false ? "≈ " : "";
    if (k.dasha.current) {
      dashaWrap.appendChild(el("p", "kd-dasha-current", T("dash.kundali.current_mahadasha", "Current Mahadasha: {lord} ({start} → {end})",
        { lord: planetLabel(k.dasha.current.lord), start: da + k.dasha.current.start, end: da + k.dasha.current.end })));
    }
    if (k.dasha.upcoming.length) {
      dashaWrap.appendChild(el("p", "qm-dash-empty", T("dash.kundali.upcoming_periods", "Upcoming periods:")));
      var list = el("ul", "kd-dasha-list");
      k.dasha.upcoming.forEach(function (p) {
        list.appendChild(el("li", "", planetLabel(p.lord) + ": " + da + p.start + " → " + da + p.end));
      });
      dashaWrap.appendChild(list);
    }
    kundaliBuilt = true;
  }
  if (kBtn && window.QM_KUNDALI) {
    kBtn.addEventListener("click", function () {
      if (!kundaliBuilt) buildKundali();
      openModal(kModal);
    });
  } else if (kBtn) { kBtn.disabled = true; }

  // ---- Private ID: hidden until the user types their PIN again ----
  var pcBtn = $("private-code-btn"), pcCode = $("private-code"), pcTimer = null;
  function hidePrivateCode() {
    pcCode.textContent = "•••••••••";
    pcBtn.__shown = false;
    pcBtn.textContent = T("dash.pv_identity_card.show", "Show");
  }
  if (pcBtn) pcBtn.addEventListener("click", function () {
    if (pcBtn.__shown) { hidePrivateCode(); return; }
    var pin = window.prompt(T("dash.private_id.enter_pin", "Enter your 5-digit PIN to show your Private ID"));
    if (!pin) return;
    fetch("/api/user/private-code", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin: pin }) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.private_id.could_not_show", "Could not show the ID")); return j; }); })
      .then(function (j) {
        pcCode.textContent = j.private_code.replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3");
        pcBtn.__shown = true; pcBtn.textContent = T("dash.private_id.hide", "Hide");
        clearTimeout(pcTimer); pcTimer = setTimeout(hidePrivateCode, 30000);
      })
      .catch(function (e) { alert(e.message); });
  });

  // ---- Update Birth Location (members with birth_time_known = 0 only) ----
  // Not self-service: queues identity_core's id_change_a ticket via /api/dashboard/identity-
  // request, same endpoint and payload shape register.js's own buildLocationPayload() already
  // builds. Continent/country are plain dropdowns (/api/world-data); for the 9 Sub-continent
  // countries, QMLocationWizard (location_select.js) takes over for Zone through Village --
  // the exact same widget the standalone /location-select demo and the registration wizard's
  // India map step already use, just fed subcontinent_states.json instead of india_states.json
  // so it also covers the other 8 countries.
  var blBtn = $("update-birth-location-btn"), blModal = $("birth-location-modal");
  if (blBtn && blModal) {
    var SUBCONTINENT_CODES = ["IND", "NPL", "BTN", "BGD", "MMR", "LKA", "PAK", "BLC", "AFG", "MDV"];
    var blContinent = $("bl-continent-select"), blCountry = $("bl-country-select"), blWizardBox = $("bl-wizard-container");
    var blForm = $("birth-location-form"), blError = $("bl-error"), blSuccess = $("bl-success");
    var blSubcontinentCache = null, blDistrictsCache = null, blConfirmedSel = null;

    function blResetForm() {
      blConfirmedSel = null;
      blWizardBox.hidden = true;
      blWizardBox.innerHTML = "";
      blCountry.innerHTML = '<option value="">Select a country…</option>';
      blCountry.disabled = true;
      blContinent.value = "";
      $("bl-reason").value = "";
      blError.hidden = true;
      blSuccess.hidden = true;
      // .qm-form sets its own `display: flex` (register.css), which an author rule always wins
      // over the UA default for [hidden] -- plain `.hidden = true/false` silently does nothing
      // on a form element with that class, so the display is toggled explicitly here instead.
      blForm.hidden = false;
      blForm.style.display = "";
    }

    blBtn.addEventListener("click", function () {
      blResetForm();
      openModal(blModal);
      if (blContinent.options.length <= 1) {
        fetch("/api/world-data").then(function (r) { return r.json(); }).then(function (d) {
          d.continents.forEach(function (c) {
            var o = document.createElement("option");
            o.value = c.id; o.textContent = c.name; o.dataset.countries = JSON.stringify(c.countries);
            blContinent.appendChild(o);
          });
        });
      }
    });

    blContinent.addEventListener("change", function () {
      blWizardBox.hidden = true; blWizardBox.innerHTML = ""; blConfirmedSel = null;
      blCountry.innerHTML = '<option value="">Select a country…</option>';
      blCountry.disabled = !blContinent.value;
      if (!blContinent.value) return;
      var countries = JSON.parse(blContinent.options[blContinent.selectedIndex].dataset.countries || "[]");
      countries.forEach(function (c) {
        var o = document.createElement("option");
        o.value = c.id; o.textContent = c.name; o.dataset.code = c.code;
        blCountry.appendChild(o);
      });
    });

    blCountry.addEventListener("change", function () {
      blWizardBox.hidden = true; blWizardBox.innerHTML = ""; blConfirmedSel = null;
      if (!blCountry.value) return;
      var code = blCountry.options[blCountry.selectedIndex].dataset.code;
      if (SUBCONTINENT_CODES.indexOf(code) === -1) return; // continent + country is enough
      blWizardBox.hidden = false;
      Promise.all([
        blSubcontinentCache || fetch("/api/subcontinent").then(function (r) { return r.json(); }),
        blDistrictsCache || fetch("/api/subcontinent/districts").then(function (r) { return r.json(); }),
      ]).then(function (res) {
        blSubcontinentCache = res[0]; blDistrictsCache = res[1];
        var countryData = null;
        blSubcontinentCache.countries.forEach(function (c) { if (c.id === blCountry.value) countryData = c; });
        if (!countryData) return;
        QMLocationWizard.create(blWizardBox, {
          zonesData: { zones: countryData.zones },
          districtsData: blDistrictsCache,
          fetchVillages: function (tehsilId) { return fetch("/api/india-villages/" + encodeURIComponent(tehsilId)).then(function (r) { return r.json(); }); },
          onCancel: function () { blConfirmedSel = null; },
          onConfirm: function (sel) { blConfirmedSel = sel; },
        });
      });
    });

    $("birth-location-cancel").addEventListener("click", function () { closeModal(blModal); });

    blForm.addEventListener("submit", function (e) {
      e.preventDefault();
      blError.hidden = true;
      if (!blContinent.value || !blCountry.value) { blError.textContent = T("dash.birth_location.pick_continent_country", "Pick a continent and country."); blError.hidden = false; return; }
      var countryOpt = blCountry.options[blCountry.selectedIndex];
      var isSubcontinent = SUBCONTINENT_CODES.indexOf(countryOpt.dataset.code) !== -1;
      if (isSubcontinent && !blConfirmedSel) { blError.textContent = T("dash.birth_location.finish_zone_to_village", "Finish choosing your Zone through Village below."); blError.hidden = false; return; }
      var birthLocation = {
        continent: { id: blContinent.value, name: blContinent.options[blContinent.selectedIndex].textContent },
        country: { id: blCountry.value, name: countryOpt.textContent },
      };
      if (isSubcontinent && blConfirmedSel) {
        birthLocation.zone = blConfirmedSel.zone; birthLocation.state = blConfirmedSel.state;
        birthLocation.district = blConfirmedSel.district; birthLocation.tehsil = blConfirmedSel.tehsil; birthLocation.village = blConfirmedSel.village;
      }
      var submitBtn = blForm.querySelector("button[type=submit]");
      submitBtn.disabled = true;
      api("/api/dashboard/identity-request", { request_type: "id_change_a", birth_location: birthLocation, reason: $("bl-reason").value })
        .then(function () { blForm.hidden = true; blForm.style.display = "none"; blSuccess.hidden = false; })
        .catch(function (err) { blError.textContent = err.message; blError.hidden = false; })
        .finally(function () { submitBtn.disabled = false; });
    });
  }

  // ---- Birth date and time (owner rule 26 Dec 2026, birth_change_core.py) ----
  // Adding a missing birth time saves at once (no approval) and the member still has one free
  // correction after it; that correction saves at once after they confirm. Any later time change and every
  // date change is a ticket for the council (Mentors where there is none), decided on proof; the
  // member uploads proof and talks to the reviewer in the waiting box. The server decides; this
  // form only asks it (preview) what a save would do and words the button from the answer.
  var bdBtn = $("birth-details-btn"), bdModal = $("birth-details-modal");
  if (bdBtn && bdModal) {
    var bdForm = $("birth-details-form"), bdDob = $("bd-dob"), bdTob = $("bd-tob");
    var bdRules = $("bd-rules"), bdOutcome = $("bd-outcome"), bdReasonField = $("bd-reason-field"), bdReason = $("bd-reason");
    var bdConfirm = $("bd-confirm"), bdActions = $("bd-actions"), bdSubmit = $("bd-submit");
    var bdError = $("bd-error"), bdSuccess = $("bd-success"), bdPending = $("bd-pending");
    var bdState = null, bdNext = "nothing", bdTimer = null;

    function bdWho(st) {
      var r = st && st.reviewer;
      if (r && r.kind === "council") return r.village_name
        ? T("dash.birth.reviewer_council_named", "the council of {village}", { village: r.village_name })
        : T("dash.birth.reviewer_council", "your village council");
      return T("dash.birth.reviewer_mentors", "Qumanity's Mentors (your village has no council yet)");
    }
    function bdP(text, cls) { var p = document.createElement("p"); p.className = cls || "qm-timeline-note"; p.textContent = text; return p; }
    function bdShowRules(st) {
      bdRules.innerHTML = "";
      if (!st.birth_time_known) {
        bdRules.appendChild(bdP(T("dash.birth.rule_add_free", "Your birth time is not added yet, so your chart has no Lagna (rising sign). Add it now, no approval needed. After adding it you can still correct it yourself once.")));
      } else if (st.free_time_change_left) {
        bdRules.appendChild(bdP(T("dash.birth.rule_free_left", "You can correct your birth time yourself once. After that, a change of birth time needs approval.")));
      } else {
        bdRules.appendChild(bdP(T("dash.birth.rule_free_used", "You have used your one free change of birth time. A new change needs approval.")));
      }
      bdRules.appendChild(bdP(T("dash.birth.rule_date", "A change of birth date always needs approval from {who}. Until then your current details stay in use.", { who: bdWho(st) })));
    }
    function bdShowPending(st) {
      var p = st.pending;
      bdPending.hidden = !p;
      bdForm.hidden = !!p; bdForm.style.display = p ? "none" : "";
      if (!p) return;
      var parts = [];
      if (p.dob) parts.push(T("dash.birth.pending_date", "date {date}", { date: p.dob }));
      if (p.tob) parts.push(T("dash.birth.pending_time", "time {time}", { time: p.tob }));
      $("bd-pending-text").textContent = T("dash.birth.pending", "Your request {ref} ({what}) is waiting for {who}. Your current details stay in use until it is approved.",
        { ref: p.ref, what: parts.join(", "), who: bdWho(st) });
      $("bd-proof-ask").hidden = !p.proof_asked || (p.proof || []).length > 0;
      var list = $("bd-notes"); list.innerHTML = "";
      (p.notes || []).forEach(function (n) {
        var li = document.createElement("li");
        li.className = "bd-note";
        li.classList.add(n.side === "staff" ? "bd-note-staff" : "bd-note-member");
        var who = document.createElement("b");
        who.textContent = n.side === "staff" ? T("dash.birth.note_reviewer", "Reviewer") : T("dash.birth.note_you", "You");
        li.appendChild(who);
        li.appendChild(document.createTextNode(" " + n.body));
        list.appendChild(li);
      });
      var proofs = (p.proof || []).map(function (a) { return a.filename; });
      $("bd-proof-list").textContent = proofs.length ? T("dash.birth.proof_sent", "Proof sent: {files}", { files: proofs.join(", ") }) : "";
    }
    // A chosen file -> {filename, content_type, data (base64)}; the server checks type and size.
    function bdReadFile(input) {
      var f = input.files && input.files[0];
      if (!f) return Promise.resolve(null);
      if (f.size > 2 * 1024 * 1024) return Promise.reject(new Error(T("dash.birth.proof_too_big", "The file is larger than 2 MB. Take a smaller photo.")));
      return new Promise(function (resolve, reject) {
        var r = new FileReader();
        r.onload = function () { resolve({ filename: f.name, content_type: f.type, data: String(r.result).split(",")[1] || "" }); };
        r.onerror = function () { reject(new Error(T("dash.js.something_went_wrong", "Something went wrong"))); };
        r.readAsDataURL(f);
      });
    }
    function bdPendingError(e) { var el = $("bd-pending-error"); el.textContent = e.message; el.hidden = false; }
    function bdOpen() {
      bdError.hidden = true; bdSuccess.hidden = true; bdConfirm.hidden = true; bdActions.hidden = false;
      bdReason.value = ""; bdReasonField.hidden = true; bdOutcome.textContent = ""; bdNext = "nothing";
      openModal(bdModal);
      api("/api/profile/birth").then(function (st) {
        bdState = st;
        bdDob.value = st.dob || ""; bdTob.value = st.tob || "";
        bdShowRules(st); bdShowPending(st); bdAsk();
      }).catch(function (e) { bdError.textContent = e.message; bdError.hidden = false; });
    }
    window.QM_openBirthDetails = bdOpen;
    bdBtn.addEventListener("click", bdOpen);

    function bdApply(outcome) {
      bdNext = outcome;
      bdReasonField.hidden = outcome !== "needs_approval";
      bdReason.required = outcome === "needs_approval";
      bdSubmit.disabled = outcome === "nothing";
      var msg = {
        nothing: "",
        add_time: T("dash.birth.out_add", "Saves now. Your Lagna chart appears straight away."),
        free_time_change: T("dash.birth.out_free", "Uses your one free change of birth time. Saves now."),
        needs_approval: T("dash.birth.out_approval", "Goes to {who} for approval.", { who: bdWho(bdState) }),
      }[outcome] || "";
      bdOutcome.textContent = msg;
      bdSubmit.textContent = outcome === "needs_approval" ? T("dash.birth.send", "Send for approval") : T("dash.birth.save", "Save");
    }
    function bdAsk() {
      clearTimeout(bdTimer);
      bdTimer = setTimeout(function () {
        if (!bdState || bdState.pending) return;
        api("/api/profile/birth", { preview: true, dob: bdDob.value, tob: bdTob.value })
          .then(function (r) { bdError.hidden = true; bdApply(r.outcome); })
          .catch(function (e) { bdApply("nothing"); bdError.textContent = e.message; bdError.hidden = false; });
      }, 200);
    }
    bdDob.addEventListener("input", bdAsk); bdTob.addEventListener("input", bdAsk);
    bdDob.addEventListener("change", bdAsk); bdTob.addEventListener("change", bdAsk);

    function bdSave(confirmFree) {
      bdError.hidden = true; bdSubmit.disabled = true;
      var fileIn = $("bd-first-proof");
      (bdNext === "needs_approval" ? bdReadFile(fileIn) : Promise.resolve(null))
        .then(function (att) {
          var body = { dob: bdDob.value, tob: bdTob.value, reason: bdReason.value, confirm_free: !!confirmFree };
          if (att) body.attachment = att;
          return api("/api/profile/birth", body);
        })
        .then(function (r) {
          bdForm.hidden = true; bdForm.style.display = "none"; bdRules.innerHTML = "";
          if (r.ref) {
            bdState = r.state; bdShowPending(r.state);
            bdSuccess.textContent = T("dash.birth.sent", "✓ Sent for approval as {ref}.", { ref: r.ref });
          } else {
            bdSuccess.textContent = T("dash.birth.saved", "✓ Birth time saved. Your chart is being redrawn.");
            // The Kundali is read once at page load; the chart thread's code reloads on this.
            setTimeout(function () { document.dispatchEvent(new CustomEvent("qm-birth-time-saved")); }, 900);
          }
          bdSuccess.hidden = false;
        })
        .catch(function (e) { bdError.textContent = e.message; bdError.hidden = false; })
        .finally(function () { bdSubmit.disabled = false; });
    }
    bdForm.addEventListener("submit", function (e) {
      e.preventDefault();
      if (bdNext === "needs_approval" && !bdReason.value.trim()) {
        bdError.textContent = T("dash.birth.need_reason", "Tell the council why your birth details should change."); bdError.hidden = false; bdReason.focus(); return;
      }
      if (bdNext === "free_time_change" || bdNext === "add_time") {
        $("bd-confirm-text").textContent = bdNext === "add_time"
          ? T("dash.birth.confirm_add", "Is this your correct birth time? After adding it, you can correct it yourself once. After that, every change needs approval, with proof.")
          : T("dash.birth.confirm_free_fix", "This is your one free correction of birth time. After it, every change of your birth time or date needs approval, with proof. Save this time?");
        bdConfirm.hidden = false; bdActions.hidden = true; $("bd-confirm-yes").focus(); return;
      }
      bdSave(false);
    });
    $("bd-confirm-no").addEventListener("click", function () { bdConfirm.hidden = true; bdActions.hidden = false; });
    $("bd-confirm-yes").addEventListener("click", function () { bdConfirm.hidden = true; bdActions.hidden = false; bdSave(true); });
    $("bd-proof-upload").addEventListener("click", function () {
      $("bd-pending-error").hidden = true;
      bdReadFile($("bd-proof-file")).then(function (att) {
        if (!att) throw new Error(T("dash.birth.proof_choose", "Choose a photo or PDF of the document first."));
        return api("/api/profile/birth/proof", { attachment: att });
      }).then(function (r) { $("bd-proof-file").value = ""; bdState = r.state; bdShowPending(r.state); }).catch(bdPendingError);
    });
    $("bd-reply-send").addEventListener("click", function () {
      $("bd-pending-error").hidden = true;
      api("/api/profile/birth/note", { body: $("bd-reply").value }).then(function (r) {
        $("bd-reply").value = ""; bdState = r.state; bdShowPending(r.state);
      }).catch(bdPendingError);
    });
    $("bd-pending-cancel").addEventListener("click", function () {
      api("/api/profile/birth/cancel", {}).then(function (r) {
        bdState = r.state; bdShowPending(r.state); bdShowRules(r.state); bdAsk();
      }).catch(function (e) { bdError.textContent = e.message; bdError.hidden = false; });
    });
  }

  // ---- Request Spiritual Path Change (2026-10-28) ----
  // Simple select + reason, unlike the birth-location wizard above -- no location picker needed,
  // see dashboard.html's religion-change-modal. Routed through the same /api/dashboard/identity-
  // request endpoint as every other council ticket, request_type "religion_change".
  var rcBtn = $("request-religion-change-btn"), rcModal = $("religion-change-modal");
  if (rcBtn && rcModal) {
    var rcForm = $("religion-change-form"), rcError = $("rc-error"), rcSuccess = $("rc-success");
    rcBtn.addEventListener("click", function () {
      rcForm.reset(); rcForm.hidden = false; rcForm.style.display = ""; rcError.hidden = true; rcSuccess.hidden = true;
      openModal(rcModal);
    });
    rcForm.addEventListener("submit", function (e) {
      e.preventDefault();
      rcError.hidden = true;
      var submitBtn = rcForm.querySelector("button[type=submit]");
      submitBtn.disabled = true;
      api("/api/dashboard/identity-request", {
        request_type: "religion_change",
        religion_belief: $("rc-religion-select").value,
        reason: $("rc-reason").value,
      })
        .then(function () { rcForm.hidden = true; rcForm.style.display = "none"; rcSuccess.hidden = false; })
        .catch(function (err) { rcError.textContent = err.message; rcError.hidden = false; })
        .finally(function () { submitBtn.disabled = false; });
    });
  }

  // ---- Preferred language: English or the mother tongue (owner's 2-language rule, 2026-12-06) ----
  // Same switch as the header's language menu (qm_i18n.js): saved server-side, applied without a
  // reload. The radios follow the header menu too, through the "qm-lang" event.
  var prefWrap = $("pref-lang-options");
  if (prefWrap && window.QM_LANGS) {
    window.QM_LANGS.forEach(function (l) {
      var label = document.createElement("label");
      label.style.cssText = "display:inline-flex;align-items:center;gap:4px;margin-right:12px;font-weight:400;text-transform:none;letter-spacing:0;";
      var radio = document.createElement("input");
      radio.type = "radio"; radio.name = "pref-lang"; radio.value = l.code;
      radio.checked = (window.QM_PREFERRED_LANG || "en") === l.code;
      radio.addEventListener("change", function () {
        if (window.QM && QM.i18n) QM.i18n.set(l.code);
      });
      label.appendChild(radio);
      label.appendChild(document.createTextNode(" " + l.native + (l.native !== l.name ? " (" + l.name + ")" : "")));
      prefWrap.appendChild(label);
    });
    document.addEventListener("qm-lang", function (e) {
      Array.prototype.forEach.call(prefWrap.querySelectorAll("input[name=pref-lang]"), function (r) { r.checked = r.value === e.detail; });
    });
  }

  // ---- Change PIN ----
  var pinForm = $("pin-change-form");
  if (pinForm) {
    var pinErr = $("pin-change-error"), pinOk = $("pin-change-success");
    pinForm.addEventListener("submit", function (e) {
      e.preventDefault();
      pinErr.hidden = true; pinOk.hidden = true;
      var current = $("pin-current").value, next = $("pin-new").value;
      api("/api/user/pin", { current_pin: current, new_pin: next })
        .then(function () {
          pinOk.hidden = false;
          pinForm.reset();
        })
        .catch(function (e) { pinErr.textContent = e.message; pinErr.hidden = false; });
    });
  }

  // ---- Time-box ----
  var tBtn = $("timebox-btn"), tModal = $("timebox-modal"), tBody = $("timebox-body"), timer = null, tData = null;

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function tile(label, value) { var t = el("div", "tb-tile"); t.appendChild(el("label", "", label)); t.appendChild(el("b", "", value || "—")); return t; }
  function weatherLabel(code) {
    var clear = T("dash.weather.clear", "Clear"), fog = T("dash.weather.fog", "Fog"), showers = T("dash.weather.showers", "Showers"),
        storm = T("dash.weather.thunderstorm", "Thunderstorm");
    return { 0: clear, 1: T("dash.weather.mostly_clear", "Mostly clear"), 2: T("dash.weather.partly_cloudy", "Partly cloudy"),
             3: T("dash.weather.overcast", "Overcast"), 45: fog, 48: fog, 51: T("dash.weather.light_drizzle", "Light drizzle"),
             53: T("dash.weather.drizzle", "Drizzle"), 55: T("dash.weather.heavy_drizzle", "Heavy drizzle"),
             61: T("dash.weather.light_rain", "Light rain"), 63: T("dash.weather.rain", "Rain"), 65: T("dash.weather.heavy_rain", "Heavy rain"),
             80: showers, 81: showers, 82: T("dash.weather.heavy_showers", "Heavy showers"), 95: storm, 96: storm, 99: storm }[code] || "—";
  }
  // The place's date in the page's language (d.date is English: "Saturday, 06 December 2026").
  function localDate(d) {
    if (!(window.QM && QM.i18n) || !d.iso) return d.date;
    try { return QM.i18n.fmtDate(d.iso, { weekday: "long", day: "2-digit", month: "long", year: "numeric", timeZone: d.timezone }); }
    catch (e) { return d.date; }
  }

  function clock() {
    if (!tData) return;
    var c = $("tb-clock-time"); if (!c) return;
    try {
      c.textContent = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: tData.timezone }).format(new Date());
    } catch (e) { c.textContent = tData.time; }
  }

  // Headline fields, always visible in the header (2026-12-01, Dashboard Redesign Phase 1) --
  // Present Day/Month/Year come straight from d.date (already "Weekday, DD Month YYYY"), Time
  // from d.time, Sun/Moon Sign from panchang's surya_maas/chandra_rashi ("Rashi (Sign)" -- just
  // the bracketed Sign half is shown here, the fuller Rashi name stays in the modal's own tiles).
  function signOnly(rashiAndSign) {
    var m = /\(([^)]+)\)/.exec(rashiAndSign || "");
    return m ? m[1] : (rashiAndSign || "—");
  }
  function renderInline(d) {
    var dateEl = $("tb-inline-date"), timeEl = $("tb-inline-time"), sunEl = $("tb-inline-sun"), moonEl = $("tb-inline-moon");
    if (dateEl) dateEl.textContent = localDate(d);
    if (timeEl) timeEl.textContent = d.time;
    if (sunEl) sunEl.textContent = "☉ " + signLabel(signOnly(d.panchang.surya_maas));
    if (moonEl) moonEl.textContent = "☾ " + signLabel(signOnly(d.panchang.chandra_rashi));
    // Dashboard v2 almanac strip: the tithi and the lunar month too (shown on wider screens).
    var tithiEl = $("tb-inline-tithi"), maasEl = $("tb-inline-maas");
    if (tithiEl) { tithiEl.textContent = tithiLabel(d.panchang.tithi || ""); tithiEl.hidden = !d.panchang.tithi; }
    if (maasEl) { maasEl.textContent = d.panchang.chandra_maas ? chandraMaasLabel(d.panchang.chandra_maas) : ""; maasEl.hidden = !d.panchang.chandra_maas; }
    // Owner 2026-12-26: the full Vedic date for the member's own place, on hover over the strip.
    var line = vedicLine(d);
    if (tithiEl && line) tithiEl.title = line;
    if (maasEl && line) maasEl.title = line;
  }
  function vedicLine(d) { return d.vedic && window.QM && QM.vedicDate ? QM.vedicDate.line(d.vedic) : ""; }

  var tWeather = null; // the last weather reading, so a language switch can redraw without refetching
  function weatherTile(c) {
    var t = tile(T("dash.timebox.weather", "Weather"), N(Math.round(c.temperature_2m)) + "°C · " + weatherLabel(c.weather_code));
    t.id = "tb-weather";
    return t;
  }
  // redraw: drawing the same reading again in a new language -- the weather is not fetched again.
  function render(d, redraw) {
    tData = d; tBody.innerHTML = "";
    renderInline(d);
    var top = el("div", "tb-clock");
    var big = el("span", "tb-time", d.time); big.id = "tb-clock-time"; top.appendChild(big);
    top.appendChild(el("span", "", localDate(d)));
    tBody.appendChild(top);
    tBody.appendChild(el("p", "tb-place", "📍 " + d.place + " · " + d.timezone + " (" + d.tz_abbr + ")"));
    tBody.appendChild(el("div", "tb-sec", T("dash.timebox.planets_today", "Planets today · 12 houses (rising sign {sign})", { sign: signLabel(d.sky.ascendant) })));
    // Owner 2026-12-26: the coloured North Indian chart (qm_kundali_chart.js), right under the
    // clock so a phone shows it before any scrolling. Houses are counted from the sign rising at
    // the member's place now; the degrees stay in the list further down.
    if (window.QM && QM.kundaliChart) {
      var fig = el("figure", "tb-chart");
      var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      fig.appendChild(svg);
      var key = el("div", "");
      fig.appendChild(key);
      tBody.appendChild(fig);
      var pls = [];
      d.sky.houses.forEach(function (h) { h.planets.forEach(function (x) { pls.push({ name: x.planet, house: h.n, retro: !!x.retro }); }); });
      QM.kundaliChart.draw(svg, { houses: d.sky.houses, planets: pls, ascHouse: 1,
        aria: T("dash.timebox.chart_aria", "Planets today in 12 houses, House 1 is the sign rising at your place ({sign})", { sign: signLabel(d.sky.ascendant) }) });
      QM.kundaliChart.legend(key, { asc: true });
    }
    var row = el("div", "tb-row");
    var wx = tile(T("dash.timebox.weather", "Weather"), T("dash.js.loading", "Loading…")); wx.id = "tb-weather"; row.appendChild(wx);
    row.appendChild(tile(T("dash.timebox.sunrise", "🌅 Sunrise"), d.sunrise)); row.appendChild(tile(T("dash.timebox.sunset", "🌇 Sunset"), d.sunset));
    tBody.appendChild(row);

    tBody.appendChild(el("div", "tb-sec", T("dash.timebox.vedic_calendar", "Vedic calendar")));
    if (vedicLine(d)) tBody.appendChild(el("p", "tb-vedic", vedicLine(d) + " (" + QM.vedicDate.since(d.vedic) + ")"));
    var p = d.panchang, vr = el("div", "tb-row");
    [[T("dash.timebox.tithi", "Tithi"), tithiLabel(p.tithi)], [T("dash.timebox.vaar", "Vaar"), vaarLabel(p.vaar)], [T("nakshatra", "Nakshatra"), nakshatraLabel(p.nakshatra)],
     [T("dash.timebox.chandra_maas", "Chandra Maas"), chandraMaasLabel(p.chandra_maas)], [T("dash.timebox.surya_maas", "Surya Maas"), rashiLabel(p.surya_maas)],
     [T("dash.timebox.chandra_rashi", "Chandra Rashi"), rashiLabel(p.chandra_rashi)]].forEach(function (x) { vr.appendChild(tile(x[0], x[1])); });
    tBody.appendChild(vr);

    tBody.appendChild(el("div", "tb-sec", T("dash.timebox.degrees_by_house", "Planets by house, with degrees")));
    var hs = el("div", "tb-houses");
    d.sky.houses.forEach(function (h) {
      var b = el("div", "tb-house" + (h.planets.length ? " has" : ""));
      b.appendChild(el("b", "", N(h.n) + ". " + signLabel(h.sign) + (h.asc ? " ↑" : "")));
      if (h.planets.length) h.planets.forEach(function (x) { b.appendChild(el("em", "", planetLabel(x.planet) + " " + x.text + (x.retro ? " ℞" : ""))); });
      hs.appendChild(b);
    });
    tBody.appendChild(hs);
    var refNote = T("dash.timebox.reference_point_note", "Location is the country's reference point until village coordinates are stored.");
    if (d.precision === "state") refNote = T("dash.timebox.state_centre_note", "Sunrise and the Vedic date use your state's centre until village coordinates are stored.");
    tBody.appendChild(el("p", "qm-timeline-note", d.note === "Location is the country's reference point until village coordinates are stored." || d.precision === "state" ? refNote : d.note));

    if (redraw && tWeather) { var old = $("tb-weather"); if (old) old.replaceWith(weatherTile(tWeather)); }
    else fetch("https://api.open-meteo.com/v1/forecast?latitude=" + d.lat + "&longitude=" + d.lng + "&current=temperature_2m,weather_code")
      .then(function (r) { return r.json(); })
      .then(function (w) {
        var c = w.current, t = $("tb-weather"); if (!t) return;
        tWeather = c;
        t.replaceWith(weatherTile(c));
      })
      .catch(function () { var t = $("tb-weather"); if (t) t.querySelector("b").textContent = T("dash.timebox.unavailable", "Unavailable"); });
    clock(); clearInterval(timer); timer = setInterval(clock, 1000);
  }

  function loadTimebox() {
    return fetch("/api/timebox").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (d) { render(d); })
      .catch(function () { if (tBody) { tBody.innerHTML = ""; tBody.appendChild(el("p", "qm-dash-empty", T("dash.timebox.could_not_load", "Could not load the time-box right now."))); } });
  }
  if (tBtn) {
    // Loaded immediately (2026-12-01, Dashboard Redesign Phase 1), not only on click, so the
    // header's inline Day/Month/Year/Time/Sun/Moon fields are populated right away rather than
    // staying at "—" until someone opens the modal.
    loadTimebox();
    // The Vedic day turns at sunrise where the member lives: fetch again just after it.
    var vedicTried = null;
    setInterval(function () {
      if (tData && tData.vedic && Date.now() > tData.vedic.until_ms + 5000 && vedicTried !== tData.vedic.until_ms) {
        vedicTried = tData.vedic.until_ms; loadTimebox();
      }
    }, 30000);
    tBtn.addEventListener("click", function () {
      openModal(tModal);
      if (!tData) loadTimebox();
    });
  }
  tModal.addEventListener("click", function () { if (tModal.hidden) clearInterval(timer); });

  // ---- Item 9: My Reports (Private tab) ----
  var myReportsList = $("qm-myreports-list"), myReportsEmpty = $("qm-myreports-empty");
  function slaLeft(iso) {
    var days = Math.ceil((new Date(iso).getTime() - Date.now()) / 86400000);
    return days <= 0 ? T("dash.reports.overdue", "overdue") : T("dash.reports.days_left", "{n}d left", { n: days });
  }
  if (myReportsList) {
    api("/api/reports/mine").then(function (d) {
      myReportsList.innerHTML = "";
      myReportsEmpty.hidden = d.reports.length > 0;
      d.reports.forEach(function (r) {
        var li = el("li", "qm-announce-item"); li.style.cursor = "pointer";
        li.appendChild(el("b", "", r.status.replace("_", " ")));
        li.appendChild(el("p", "", r.body.slice(0, 100) + (r.body.length > 100 ? "…" : "")));
        li.appendChild(el("small", "", T("dash.reports.holder_sla", "Holder: {level} · SLA {left}", { level: T("dash.level." + r.current_holder_level, r.current_holder_level), left: slaLeft(r.sla_deadline) })));
        li.addEventListener("click", function () { if (window.qmOpenReportDetail) window.qmOpenReportDetail(r.id); });
        myReportsList.appendChild(li);
      });
    }).catch(function () {});
  }

  // ---- Qmail activation + address-change banner (2026-10-18) ----
  var qmailInactive = $("qm-qmail-inactive"), qmailActive = $("qm-qmail-active");
  if (qmailInactive && qmailActive) {
    var qmailAddressEl = $("qm-qmail-address");
    var qmailBanner = $("qm-qmail-changed-banner");
    var qmailActivateBtn = $("qm-qmail-activate-btn");
    var qmailUsernameInput = $("qm-qmail-username-input");
    var qmailActivateErr = $("qm-qmail-activate-error");

    function renderQmailStatus(d) {
      qmailInactive.hidden = !!d.activated;
      qmailActive.hidden = !d.activated;
      if (!d.activated) return;
      qmailAddressEl.textContent = d.address || "";
      if (d.changed) {
        var until = window.QM && QM.i18n ? QM.i18n.fmtDate(d.changed.forward_until) : new Date(d.changed.forward_until).toLocaleDateString();
        qmailBanner.textContent = T("dash.qmail.address_changed", "Your Q-Mail address changed to {address}. Your old address ({old}) still works until {until}.",
          { address: d.address, old: d.changed.old_address, until: until });
        qmailBanner.hidden = false;
      } else {
        qmailBanner.hidden = true;
      }
    }

    api("/api/qmail/status").then(renderQmailStatus).catch(function () {});

    if (qmailActivateBtn) {
      qmailActivateBtn.addEventListener("click", function () {
        qmailActivateErr.hidden = true;
        api("/api/qmail/activate", { username: qmailUsernameInput.value }).then(function (d) {
          renderQmailStatus({ activated: true, address: d.address, changed: null });
        }).catch(function (err) {
          qmailActivateErr.textContent = err.message;
          qmailActivateErr.hidden = false;
        });
      });
    }
  }

  // ---- Live language switching (localization plan Step 6) ----
  // "qm-lang" fires once the page's words are loaded and after every switch: redraw what this
  // file built with T() -- the Kundali modal (now if open, else on its next opening), the
  // Time-box and its header fields, and the Private ID button.
  document.addEventListener("qm-lang", function () {
    if (window.QM_KUNDALI && kundaliBuilt) {
      if (kModal && !kModal.hidden) buildKundali(); else kundaliBuilt = false;
    }
    if (tData) render(tData, true);
    if (pcBtn) pcBtn.textContent = pcBtn.__shown ? T("dash.private_id.hide", "Hide") : T("dash.pv_identity_card.show", "Show");
  });
})();
