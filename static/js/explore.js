/**
 * explore.js -- the /explore/<Location ID> page (2026-12-04, Search plan step 2).
 *
 * Read-only on purpose: this file has no vote, post, comment, edit or delete code at all, and
 * /api/explore/<id> sends every can_* flag as false anyway. The one exception is the staff tools
 * (2026-12-04, Search plan step 5): when data.staff.can_act is true, a Mentor, a Manager in their
 * area or a council member in their sign's month may return a post to its author, hide a comment,
 * publish an official notice and message the council. The server checks the same scope again and
 * logs every action; nothing here can post or vote as a member. It is a separate renderer, not a
 * reuse of board.js, because board.js is wired to the dashboard's own modals and sidebar ids.
 * Post bodies go through window.qmRenderBlockFormattedText (qmail_format.js), which never uses
 * innerHTML for user text.
 */
(function () {
  "use strict";

  var body = document.body;
  var locationId = body.getAttribute("data-location-id");
  var PUBLIC_LEVELS = ["village", "tehsil", "district", "state", "zone"];
  var GLOBAL_LEVELS = ["country", "continent", "earth"];
  var data = null;
  var tab = null;
  var view = "live";

  function $(id) { return document.getElementById(id); }
  // Localization (plan Step 8): T(key, English, vars) reads the current language at call time;
  // the page redraws on "qm-lang" (end of file). Area "explore". Member-written posts, comments
  // and notices are never translated here.
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function levelLabel(level, english) { return level ? T("search.level." + level, english || level) : english; }
  function placeName(c) {
    if (c.level === "earth") return T("search.level.earth", c.name);
    return c.name_local && c.name_local !== c.name ? c.name_local : c.name;
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function exploreUrl(id) { return "/explore/" + id.split("/").map(encodeURIComponent).join("/"); }
  function count(n) { return typeof n === "number" ? (window.QM && QM.i18n ? QM.i18n.fmtNum(n) : n.toLocaleString()) : String(n); }
  function fmt(score) { return (score > 0 ? "+" : "") + score; }
  function ago(iso) {
    if (!iso) return "";
    var s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return T("explore.ex.just_now", "just now");
    if (s < 3600) return T("explore.ex.min_ago", "{n}m ago", { n: count(Math.floor(s / 60)) });
    if (s < 86400) return T("explore.ex.hours_ago", "{n}h ago", { n: count(Math.floor(s / 3600)) });
    if (s < 86400 * 30) return T("explore.ex.days_ago", "{n}d ago", { n: count(Math.floor(s / 86400)) });
    return window.QM && QM.i18n ? QM.i18n.fmtDate(iso) : new Date(iso).toLocaleDateString();
  }
  function left(iso) {
    var s = (new Date(iso).getTime() - Date.now()) / 1000;
    if (s <= 0) return T("explore.ex.closing", "closing");
    if (s < 3600) return T("explore.ex.min_left", "{n}m left", { n: count(Math.ceil(s / 60)) });
    if (s < 86400) return T("explore.ex.hours_left", "{n}h left", { n: count(Math.floor(s / 3600)) });
    return T("explore.ex.days_left", "{n}d left", { n: count(Math.floor(s / 86400)) });
  }
  function roleLabel(s) { return s.role ? T("explore.role." + s.role, s.role_label || s.role) : (s.role_label || ""); }
  function canAct() { return !!(data && data.staff && data.staff.can_act); }
  function locationPath() { return locationId.split("/").map(encodeURIComponent).join("/"); }
  function postJSON(path, payload) {
    return fetch("/api/explore/" + locationPath() + path, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || T("explore.ex.failed", "That did not work. Please try again."));
        return j;
      });
    });
  }
  function avatar(name, gender, url, size) {
    return window.QMAvatar ? window.QMAvatar.render({ name: name, gender: gender, profile_picture_url: url }, size) : el("span");
  }

  // ---- chain: breadcrumb + Public/Global level strip ----
  function renderCrumbs() {
    var nav = $("ex-crumbs");
    nav.innerHTML = "";
    data.breadcrumb.forEach(function (c, i) {
      if (i) nav.appendChild(el("span", "ex-crumb-sep", "›"));
      var last = i === data.breadcrumb.length - 1;
      var item = last ? el("span", "ex-crumb is-current", placeName(c)) : el("a", "ex-crumb", placeName(c));
      if (!last) { item.href = exploreUrl(c.id); item.setAttribute("data-id", c.id); }
      item.title = levelLabel(c.level, c.label) + " · " + c.name + " · " + c.id;
      if (last) item.setAttribute("aria-current", "page");
      nav.appendChild(item);
    });
  }

  function renderLevels() {
    ["public", "global"].forEach(function (t) {
      var b = $("ex-tab-" + t);
      b.classList.toggle("is-active", t === tab);
      b.setAttribute("aria-selected", t === tab ? "true" : "false");
    });
    var strip = $("ex-levels");
    strip.innerHTML = "";
    var order = tab === "public" ? PUBLIC_LEVELS : GLOBAL_LEVELS;
    var byLevel = {};
    data.breadcrumb.forEach(function (c) { byLevel[c.level] = c; });
    var shown = order.filter(function (l) { return byLevel[l]; });
    if (!shown.length) {
      strip.appendChild(el("p", "ex-levels-empty", T("explore.ex.levels_empty", "Public levels (Zone down to Village) sit inside a {level}. Search for a state, district or village to open one.", { level: levelLabel(data.place.level, data.place.label) })));
      return;
    }
    shown.forEach(function (l) {
      var c = byLevel[l];
      var current = c.id === data.place.id;
      var chip = el(current ? "span" : "a", "ex-level" + (current ? " is-current" : ""));
      if (!current) { chip.href = exploreUrl(c.id); chip.setAttribute("data-id", c.id); }
      chip.appendChild(el("small", "", levelLabel(c.level, c.label)));
      chip.appendChild(el("b", "", placeName(c)));
      strip.appendChild(chip);
    });
  }

  // ---- place header + banner ----
  function renderPlace() {
    var p = data.place;
    document.title = placeName(p) + " — Qumanity " + T("explore.page.explore", "Explore");
    $("ex-place-level").textContent = levelLabel(p.level, p.label);
    // English name, then the place's own name in the member's language when there is one
    // (name_local, localization Step 5).
    $("ex-place-name").textContent = p.name_local && p.name_local !== p.name ? p.name + " / " + p.name_local : p.name;
    $("ex-place-id").textContent = T("explore.ex.location_id", "Location ID {id}", { id: p.id });
    var counts = $("ex-place-counts");
    counts.innerHTML = "";
    var head = data.board || data.summary;
    if (head) {
      counts.appendChild(el("span", "ex-count", "👥 " + (head.members === 1 ? T("explore.ex.one_member", "{n} member", { n: count(1) })
        : T("explore.ex.members_count", "{n} members", { n: count(head.members) }))));
      counts.appendChild(el("span", "ex-count", "🔷 " + T("explore.ex.qoins", "{n} Qoins", { n: count(head.qoins) })));
    }
    var banner = $("ex-banner");
    banner.hidden = false;
    banner.innerHTML = "";
    if (data.resident) {
      banner.className = "ex-banner is-home";
      banner.appendChild(document.createTextNode(p.level === "earth"
        ? T("explore.ex.everyone_earth", "Everyone lives on Earth. To post and vote, use your Dashboard.") + " "
        : T("explore.ex.this_is_your", "This is your {level}. To post and vote, use your Dashboard.", { level: levelLabel(p.level, p.label) }) + " "));
      var a = el("a", "", T("explore.ex.open_dashboard", "Open Dashboard"));
      a.href = "/dashboard";
      a.target = "_top";
      banner.appendChild(a);
    } else if (data.access && data.access.feedback && data.access.feedback.id === p.id) {
      // Owner, 29 Dec 2026: after a paid watch ends, its rating (and Perception) comes first.
      banner.className = "ex-banner is-due";
      banner.textContent = data.access.feedback.needs_perception
        ? (data.access.feedback.needs_rating
          ? T("explore.watch.due_both", "Your subscription to {place} has ended. Please rate it and give your Perception below. You can subscribe to another place after that.", { place: placeName(p) })
          : T("explore.watch.due_perception", "Your subscription to {place} has ended. Please give your Perception below. You can subscribe to another place after that.", { place: placeName(p) }))
        : T("explore.watch.due_rating", "Your subscription to {place} has ended. Please rate it below. You can subscribe to another place after that.", { place: placeName(p) });
    } else if (data.access && data.access.mode === "none" && data.access.ended) {
      banner.className = "ex-banner is-access";
      banner.textContent = T("explore.watch.ended", "Your subscription to {place} has ended. You can rate it below.", { place: placeName(p) });
    } else if (data.access && data.access.mode === "watch") {
      banner.className = "ex-banner is-access";
      banner.textContent = T("explore.watch.watching_until", "Subscribed until {date}", { date: day(data.access.ends_at) })
        + " · " + T("explore.watch.read_only", "Read only");
    } else {
      banner.className = "ex-banner";
      banner.textContent = T("explore.ex.visiting", "You are visiting {place}. Posting and voting are for residents.", { place: placeName(p) });
    }
  }

  function day(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    try { return d.toLocaleDateString((window.QM && QM.i18n && QM.i18n.lang) || "en", { day: "numeric", month: "short" }); }
    catch (e) { return d.toDateString(); }
  }

  // ---- watching another place for Qoins (owner, 28 Dec 2026) ----
  function renderLocked(feed) {
    var a = data.access || {};
    var box = el("div", "ex-lock");
    var head = el("div", "ex-lock-head");
    head.appendChild(el("span", "ex-lock-icon", "🔒"));
    var txt = el("div", "");
    txt.appendChild(el("b", "", T("explore.page.collective_board", "Collective Board")));
    if (a.closed === "closed_level") {
      txt.appendChild(el("p", "", T("explore.watch.closed_level", "Tehsil and village boards are open only to the people who live there.")));
    } else if (a.closed === "abroad_district") {
      txt.appendChild(el("p", "", T("explore.watch.closed_abroad_district", "In another country you can read boards down to State. District boards are for members living in that country.")));
    } else if (a.closed === "no_birth_link") {
      txt.appendChild(el("p", "", T("explore.watch.closed_no_birth", "You can subscribe to places in another country only if you or a parent were born in that country. Statistics stay open to everyone.")));
    } else if (a.closed === "continent" || !a.plans) {
      txt.appendChild(el("p", "", T("explore.watch.closed_other", "This board is open only to the people who live here.")));
    } else {
      var n = data.locked && data.locked.posts_week;
      txt.appendChild(el("p", "", n === 0 ? T("explore.watch.no_posts_week", "No posts this week. Subscribe to this place to read its board.")
        : T("explore.watch.posts_week", "About {n} posts this week. Subscribe to this place to read them.", { n: count(n) })));
    }
    head.appendChild(txt);
    box.appendChild(head);
    if (a.plans) box.appendChild(planPicker());
    feed.appendChild(box);
  }

  var chosenDays = 7;
  function planPicker() {
    var a = data.access, wrap = el("div", "ex-plans-wrap");
    wrap.appendChild(el("p", "ex-plan-group", a.plans.group === "home"
      ? T("explore.watch.group_home", "In your own country") : T("explore.watch.group_abroad", "In another country")));
    var row = el("div", "ex-plans");
    a.plans.plans.forEach(function (pl) {
      var b = el("button", "ex-plan" + (pl.days === chosenDays ? " is-on" : ""));
      b.type = "button";
      b.setAttribute("aria-pressed", pl.days === chosenDays ? "true" : "false");
      b.appendChild(el("span", "", pl.days === 1 ? T("explore.watch.one_day", "1 day") : T("explore.watch.n_days", "{n} days", { n: count(pl.days) })));
      b.appendChild(el("big", "", count(pl.qoins)));
      b.appendChild(el("span", "", pl.qoins === 1 ? "Qoin" : "Qoins"));
      b.addEventListener("click", function () { chosenDays = pl.days; renderBoard(); });
      row.appendChild(b);
    });
    wrap.appendChild(row);
    var price = priceOf(chosenDays);
    if (data.locked) {
      wrap.appendChild(el("p", "ex-plan-note", T("explore.watch.wallet_note",
        "Your wallet: {n} Qoins. Read only: you can read posts and comments, not vote or post. The Qoins go to {place}'s collective wallet.",
        { n: count(data.locked.wallet), place: placeName(data.place) })));
    }
    if (a.feedback) {
      // Owner, 29 Dec 2026: the last watch must be rated before the next one is bought.
      row.classList.add("is-busy");
      var due = a.feedback;
      if (due.id === data.place.id) {
        wrap.appendChild(el("p", "ex-plan-note ex-busy", T("explore.watch.rate_first_here",
          "Rate this place below first. Then you can subscribe to it, or another place, again.")));
      } else {
        wrap.appendChild(el("p", "ex-plan-note ex-busy", T("explore.watch.rate_first",
          "Before you subscribe to another place, rate {place}, where your last subscription ended.", { place: due.name || due.id })));
        var link = el("a", "ex-watch-btn ex-watch-link", T("explore.watch.go_rate", "Rate {place} now", { place: due.name || due.id }));
        link.href = "/explore/" + due.id.split("/").map(encodeURIComponent).join("/") + (body.getAttribute("data-embed") === "1" ? "?embed=1" + (body.classList.contains("ex-one-place") ? "&view=1" : "") : "");
        wrap.appendChild(link);
      }
      return wrap;
    }
    if (a.busy) {
      // One paid place at a time (owner, 29 Dec 2026): the plans show, but buying waits for the end.
      row.classList.add("is-busy");
      var note = el("p", "ex-plan-note ex-busy", T("explore.watch.busy",
        "You are subscribed to {place} until {date}. You can subscribe to one place at a time, so you can subscribe to this place after that.",
        { place: a.busy.name || a.busy.id, date: day(a.busy.ends_at) }));
      wrap.appendChild(note);
      return wrap;
    }
    var go = el("button", "ex-watch-btn", T("explore.watch.cta", "Subscribe to {place} for {days} · {n} Qoins",
      { place: placeName(data.place), days: chosenDays === 1 ? T("explore.watch.one_day", "1 day") : T("explore.watch.n_days", "{n} days", { n: count(chosenDays) }), n: count(price) }));
    go.type = "button";
    go.addEventListener("click", openConfirm);
    wrap.appendChild(go);
    return wrap;
  }
  function priceOf(days) {
    var p = (data.access.plans.plans || []).filter(function (x) { return x.days === days; })[0];
    return p ? p.qoins : 0;
  }

  var wmodal = $("ex-watch-modal");
  function kv(k, v) { var r = el("div", "ex-kv"); r.appendChild(el("span", "", k)); r.appendChild(el("b", "", v)); return r; }
  function openConfirm() {
    var a = data.access, card = $("ex-watch-card");
    card.innerHTML = "";
    var price = priceOf(chosenDays);
    card.appendChild(el("h3", "", T("explore.watch.confirm_title", "Subscribe to {place}?", { place: placeName(data.place) })));
    var start = new Date();
    var end = new Date(start.getTime() + chosenDays * 86400000);
    card.appendChild(kv(T("explore.watch.plan", "Plan"), chosenDays === 1 ? T("explore.watch.one_day", "1 day") : T("explore.watch.n_days", "{n} days", { n: count(chosenDays) })));
    card.appendChild(kv(T("explore.watch.from_to", "From – to"), day(start.toISOString()) + " – " + day(end.toISOString())));
    card.appendChild(kv(T("explore.watch.price", "Price"), count(price) + (price === 1 ? " Qoin" : " Qoins")));
    var wallet = data.locked ? data.locked.wallet : null;
    if (wallet != null) card.appendChild(kv(T("explore.watch.wallet_after", "Wallet after"), count(Math.max(0, wallet - price)) + " Qoins"));
    card.appendChild(el("p", "ex-plan-note", T("explore.watch.terms", "You can subscribe to one place at a time. It does not renew by itself and there are no refunds. When it ends, rate this place (and give your Perception where asked) before you subscribe to another place.")));
    var msg = el("p", "ex-watch-msg", "");
    var pay = el("button", "ex-watch-btn", T("explore.watch.pay", "Pay {n} Qoins and subscribe", { n: count(price) }));
    pay.type = "button";
    var key = "w" + Date.now() + Math.random().toString(36).slice(2, 8);
    pay.addEventListener("click", function () {
      pay.disabled = true;
      msg.textContent = "";
      fetch("/api/watch", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ location_id: data.place.id, days: chosenDays, idem_key: key }) })
        .then(function (r) { return r.json().then(function (j) { return { status: r.status, body: j }; }); })
        .then(function (res) {
          if (res.status === 201) { closeConfirm(); flashMsg(T("explore.watch.done", "You are subscribed to {place}.", { place: placeName(data.place) })); load(); return; }
          if (res.body.error_code === "minor.spend") { askApproval(card, msg, res.body); return; }
          msg.textContent = res.body.error_code ? T("explore." + res.body.error_code, res.body.error) : (res.body.error || "");
          pay.disabled = false;
        })
        .catch(function () { msg.textContent = T("explore.ex.cannot_open_conn", "This place could not be opened. Check your connection and reload."); pay.disabled = false; });
    });
    var no = el("button", "ex-watch-btn is-ghost", T("explore.watch.not_now", "Not now"));
    no.type = "button";
    no.addEventListener("click", closeConfirm);
    card.appendChild(msg);
    card.appendChild(pay);
    card.appendChild(no);
    wmodal.hidden = false;
  }
  function askApproval(card, msg, info) {
    msg.textContent = T("explore.watch.minor", "Members under 18 need a guardian's or the council's approval to spend Qoins.");
    var ask = el("button", "ex-watch-btn", T("explore.watch.ask_approval", "Ask for approval"));
    ask.type = "button";
    ask.addEventListener("click", function () {
      ask.disabled = true;
      postJSONRaw("/api/minor/spend", { amount: info.amount, purpose: info.purpose }).then(function (res) {
        msg.textContent = res.ok ? T("explore.watch.asked", "Request sent. Come back here once it is approved.") : (res.body.error || "");
        if (!res.ok) ask.disabled = false;
      });
    });
    card.insertBefore(ask, msg.nextSibling);
  }
  function postJSONRaw(url, payload) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, body: j }; }); });
  }
  function closeConfirm() { wmodal.hidden = true; }
  $("ex-watch-modal").addEventListener("click", function (e) { if (e.target === wmodal) closeConfirm(); });
  function flashMsg(t) { if (typeof flash === "function") flash(t); }

  // ---- Perception Calculator beside the rating (owner, 28 Dec 2026). Its own rule: a free
  // Pro/Anti vote once a year (1 Oct - 31 Dec) by anyone not born here; last year's tally is shown
  // only when the Founder opens it. Country pages of the 10 countries and India's zones. ----
  function renderPerception() {
    var box = $("ex-perception"), pc = data.perception;
    box.innerHTML = "";
    box.hidden = !pc;
    if (!pc) return;
    box.appendChild(el("h2", "ex-stats-title", T("explore.perception.title", "Perception")));
    box.appendChild(el("p", "ex-stats-note", T("explore.perception.note",
      "A yearly Pro or Anti vote by members born elsewhere. Voting is open 1 October to 31 December.")));
    if (pc.pro_count === null || pc.pro_pct === undefined) {
      box.appendChild(el("p", "ex-stats-note", T("explore.perception.hidden", "Results for {year} are not shown yet.", { year: String(pc.voting_year) })));
    } else if (pc.pro_pct === null) {
      box.appendChild(el("p", "ex-stats-note", T("explore.perception.few", "Fewer than 5 votes in {year}.", { year: String(pc.voting_year) })));
    } else {
      box.appendChild(el("p", "ex-perc-year", T("explore.perception.results_for", "Results for {year}", { year: String(pc.voting_year) })));
      [["pro", "👍 " + T("explore.perception.pro", "Pro"), pc.pro_pct], ["anti", "👎 " + T("explore.perception.anti", "Anti"), pc.anti_pct]].forEach(function (r) {
        var row = el("div", "ex-stat-row ex-perc-row is-" + r[0]);
        row.appendChild(el("span", "", r[1]));
        var bar = el("div", "ex-stat-bar"), fill = el("i");
        fill.style.width = r[2] + "%";
        bar.appendChild(fill);
        row.appendChild(bar);
        row.appendChild(el("b", "", r[2] + "%"));
        box.appendChild(row);
      });
    }
    var msg = el("p", "ex-watch-msg", "");
    if (pc.my_vote) {
      box.appendChild(el("p", "ex-rating-mine", pc.my_vote === "pro"
        ? T("explore.perception.you_voted_pro", "You voted Pro this year.")
        : T("explore.perception.you_voted_anti", "You voted Anti this year.")));
    } else if (pc.can_vote) {
      var row2 = el("div", "ex-perc-vote");
      [["pro", "👍 " + T("explore.perception.vote_pro", "Vote Pro")], ["anti", "👎 " + T("explore.perception.vote_anti", "Vote Anti")]].forEach(function (v) {
        var b = el("button", "ex-watch-btn is-ghost", v[1]);
        b.type = "button";
        b.addEventListener("click", function () {
          b.disabled = true;
          postJSONRaw("/api/perception/" + pc.kind + "/" + locationPath() + "/vote", { vote: v[0] }).then(function (res) {
            if (res.ok) { pc.my_vote = v[0]; pc.can_vote = false; renderPerception(); load(); return; }
            msg.textContent = res.body.error || ""; b.disabled = false;
          });
        });
        row2.appendChild(b);
      });
      box.appendChild(row2);
      box.appendChild(el("p", "ex-stats-note", T("explore.perception.once", "One vote a year. It cannot be changed.")));
    } else if (pc.vote_reason) {
      box.appendChild(el("p", "ex-stats-note", PERC_REASON[pc.vote_reason] ? PERC_REASON[pc.vote_reason]() : pc.vote_reason));
    }
    box.appendChild(msg);
  }
  var PERC_REASON = {
    "Perception voting opens October 1.": function () { return T("explore.perception.opens", "Voting opens on 1 October."); },
    "You can't vote Perception on your own birth country.": function () { return T("explore.perception.own_country", "You were born in this country, so you do not vote here."); },
    "You can't vote Perception on your own birth zone.": function () { return T("explore.perception.own_zone", "You were born in this zone, so you do not vote here."); },
    "You've already voted this year.": function () { return T("explore.perception.already", "You have already voted this year."); },
    watching: function () { return T("explore.perception.watching", "You can give your Perception when your subscription ends."); },
    subscribe_first: function () { return T("explore.perception.subscribe_first", "Subscribe to this place to give your Perception after it ends."); }
  };

  // ---- Community Rating ----
  var RATING_REASON = {
    no_access: "Subscribe to this place to rate it.", watching: "You can rate this place when your subscription ends.", demo: "Demo accounts do not rate.", minor: "Rating opens at 18.",
    new_account: "Rating opens 7 days after you join.", wait: "You can change your rating once every 30 days.",
    daily: "You have given 10 new ratings today. Try again tomorrow."
  };
  function stars(n, cls) {
    var s = el("span", "ex-stars " + (cls || ""));
    for (var i = 1; i <= 5; i++) s.appendChild(el("span", i <= n ? "is-on" : "", "★"));
    return s;
  }
  function renderRating() {
    var box = $("ex-rating");
    var r = data.rating;
    box.innerHTML = "";
    box.hidden = !r;
    if (!r) return;
    box.appendChild(el("h2", "ex-stats-title", T("explore.rating.title", "Community Rating")));
    var top = el("div", "ex-rating-top");
    if (r.shown) {
      top.appendChild(el("b", "ex-rating-score", (window.QM && QM.i18n ? QM.i18n.fmtNum(r.score, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : r.score.toFixed(1))));
      var side = el("div", "");
      side.appendChild(stars(Math.round(r.score)));
      side.appendChild(el("p", "ex-stats-note", T("explore.rating.from_n", "from {n} outside members", { n: count(r.raters) })));
      top.appendChild(side);
      box.appendChild(top);
      [5, 4, 3, 2, 1].forEach(function (k) {
        var row = el("div", "ex-stat-row");
        row.appendChild(el("span", "", String(k) + "★"));
        var bar = el("div", "ex-stat-bar"), fill = el("i");
        fill.style.width = (r.bars[k] || 0) + "%";
        bar.appendChild(fill);
        row.appendChild(bar);
        row.appendChild(el("b", "", (r.bars[k] || 0) + "%"));
        box.appendChild(row);
      });
    } else {
      top.appendChild(el("b", "ex-rating-score is-none", "–"));
      top.appendChild(el("p", "ex-stats-note", T("explore.rating.hidden", "Shown once {n} outside members have rated.", { n: count(r.min_raters || 5) })));
      box.appendChild(top);
    }
    var me = r.me || {};
    if (me.my_stars) {
      var mine = el("div", "ex-rating-mine");
      mine.appendChild(el("span", "", T("explore.rating.yours", "Your rating:") + " "));
      mine.appendChild(stars(me.my_stars, "is-small"));
      box.appendChild(mine);
      if (me.next_change) box.appendChild(el("p", "ex-stats-note", T("explore.rating.next_change", "You can change it again on {date}.", { date: day(me.next_change) })));
    }
    if (me.can_rate) {
      var pick = el("div", "ex-rate");
      pick.appendChild(el("span", "", T("explore.rating.rate_this", "Rate {place}:", { place: placeName(data.place) }) + " "));
      var msg = el("p", "ex-watch-msg", "");
      for (var i = 1; i <= 5; i++) (function (n) {
        var b = el("button", "ex-rate-star", "★");
        b.type = "button";
        b.setAttribute("aria-label", T("explore.rating.n_stars", "{n} stars", { n: count(n) }));
        b.addEventListener("click", function () {
          postJSONRaw("/api/places/" + locationPath() + "/rating", { stars: n }).then(function (res) {
            if (res.ok) { data.rating = res.body; renderRating(); load(); return; }
            msg.textContent = res.body.error_code ? T("explore." + res.body.error_code, res.body.error) : (res.body.error || "");
          });
        });
        pick.appendChild(b);
      })(i);
      box.appendChild(pick);
      box.appendChild(msg);
    } else if (!me.my_stars && me.reason && me.reason !== "resident" && me.reason !== "level") {
      box.appendChild(el("p", "ex-stats-note", T("explore.rating.err." + me.reason, RATING_REASON[me.reason] || "")));
    }
  }

  // ---- read-only Collective Board ----
  function badge(p) {
    if (p.post_kind === "council_update") return T("explore.ex.council_update", "Council Update");
    if (p.post_kind === "test") return p.is_demo_post ? T("explore.ex.demo_test", "Demo · Test") : T("explore.ex.admin_test", "Admin · Test");
    return null;
  }

  function who(name, publicId, isPrivate) {
    var w = el("div", "bd-preview-who");
    w.appendChild(el("b", isPrivate ? "ex-private" : "", name));
    if (publicId) w.appendChild(el("small", "bd-preview-pid", T("explore.ex.id", "ID") + " " + publicId.replace(/(\d{4})(?=\d)/g, "$1 ")));
    return w;
  }

  function card(p) {
    var b = el("article", "bd-preview ex-post is-" + p.status);
    var head = el("div", "bd-preview-head");
    head.appendChild(avatar(p.author, p.author_gender, p.author_profile_picture_url, 32));
    head.appendChild(who(p.author, p.author_public_id, p.author_private));
    head.appendChild(el("small", "bd-preview-time", ago(p.created_at)));
    b.appendChild(head);
    var bg = badge(p);
    if (bg) b.appendChild(el("span", "bd-badge bd-badge-" + p.post_kind, bg));
    b.appendChild(el("h4", "bd-preview-title", p.title || (p.content.length > 90 ? p.content.slice(0, 90) + "…" : p.content)));
    var line = el("div", "bd-preview-status");
    if (p.post_kind === "council_update") {
      var r = p.reactions || {};
      line.appendChild(el("span", "", "👍 " + (r.agree || 0) + "  👎 " + (r.disagree || 0)));
    } else {
      line.appendChild(el("span", "", statusText(p)));
      line.appendChild(el("span", "", (p.status === "active" ? T("explore.ex.score", "Score {n}", { n: fmt(p.score) }) : T("explore.ex.final_score", "Final score {n}", { n: fmt(p.score) }))));
    }
    b.appendChild(line);
    if (canAct()) {
      var mod = el("button", "ex-mod-btn", T("explore.ex.moderate", "Moderate"));
      mod.type = "button";
      mod.addEventListener("click", function (e) { e.stopPropagation(); openRead(p, true); });
      b.appendChild(mod);
    }
    b.tabIndex = 0;
    b.setAttribute("role", "button");
    b.addEventListener("click", function () { openRead(p); });
    b.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openRead(p); } });
    return b;
  }

  function statusText(p) {
    return p.status === "active" ? T("explore.ex.voting", "🗳️ Voting · {left}", { left: left(p.voting_end) })
      : p.elevated_to ? T("explore.ex.elevated_to", "⬆️ Elevated to {level}", { level: levelLabel(p.elevated_to, p.elevated_to) })
      : T("explore.ex.frozen_closed", "❄️ Frozen · closed {ago}", { ago: ago(p.voting_end) });
  }

  function renderBoard() {
    var v = data.board;
    var feed = $("ex-feed");
    var toggle = $("ex-toggle");
    feed.innerHTML = "";
    if (!v && data.access && data.access.mode === "none") { renderLocked(feed); toggle.hidden = true; return; }
    if (!v) { feed.appendChild(el("p", "bd-empty", T("explore.ex.no_board", "This place has no Collective Board."))); toggle.hidden = true; return; }
    $("ex-board-title").textContent = (v.group_local || v.group) + " · " + T("explore.page.collective_board", "Collective Board");
    var live = v.posts.filter(function (p) { return p.status === "active"; });
    var done = v.posts.filter(function (p) { return p.status !== "active"; }).sort(function (a, b) { return b.score - a.score; });
    toggle.hidden = false;
    if (view === "live") {
      toggle.textContent = T("explore.ex.frozen_posts", "Frozen posts ({n})", { n: count(done.length) });
      feed.appendChild(el("p", "ex-section", live.length === 1 ? T("explore.ex.open_one", "🗳️ Open for voting · 1 post")
        : T("explore.ex.open_n", "🗳️ Open for voting · {n} posts", { n: count(live.length) })));
      if (!live.length) feed.appendChild(el("p", "bd-empty", T("explore.ex.nothing_open", "Nothing is open for voting here right now.")));
      live.forEach(function (p) { feed.appendChild(card(p)); });
    } else {
      toggle.textContent = T("explore.ex.back_to_open", "← Back to open posts");
      feed.appendChild(el("p", "ex-section", T("explore.ex.frozen_section", "❄️ Frozen & elevated · best scores first")));
      if (!done.length) feed.appendChild(el("p", "bd-empty", T("explore.ex.no_closed", "No closed posts yet.")));
      done.forEach(function (p) { feed.appendChild(card(p)); });
    }
  }

  // ---- full post (read-only) ----
  var modal = $("ex-read-modal");
  function openRead(p, moderate) {
    var author = $("ex-read-author");
    author.innerHTML = "";
    author.appendChild(avatar(p.author, p.author_gender, p.author_profile_picture_url, 36));
    author.appendChild(who(p.author, p.author_public_id, p.author_private));
    $("ex-read-title").textContent = p.title || "";
    $("ex-read-title").hidden = !p.title;
    var bodyEl = $("ex-read-body");
    bodyEl.innerHTML = "";
    if (window.qmRenderBlockFormattedText) bodyEl.appendChild(window.qmRenderBlockFormattedText(p.content));
    else bodyEl.textContent = p.content;
    var meta = $("ex-read-meta");
    meta.innerHTML = "";
    if (p.origin) meta.appendChild(el("div", "", T("explore.ex.escalated", "⬆️ Escalated from {from} to {to} · final score {n}",
      { from: levelLabel(p.origin.from_level, p.origin.from_level), to: levelLabel(p.origin.to_level, p.origin.to_level), n: fmt(p.origin.score) })));
    if (p.post_kind !== "council_update") meta.appendChild(el("div", "", statusText(p) + " · " + (p.status === "active" ? T("explore.ex.score", "Score {n}", { n: fmt(p.score) }) : T("explore.ex.final_score", "Final score {n}", { n: fmt(p.score) }))));
    if (p.reward) meta.appendChild(el("div", "", T("explore.ex.earned", "Earned {n} Qoins for {place}", { n: count(p.reward.qoins), place: placeName(data.place) })));
    meta.appendChild(el("div", "ex-read-note", T("explore.ex.read_only", "Read only. Voting and comments are for residents.")));
    var modBox = $("ex-read-mod");
    modBox.innerHTML = "";
    modBox.hidden = !canAct();
    var comments = $("ex-read-comments");
    comments.innerHTML = "";
    if (p.comments && p.comments.length) {
      comments.appendChild(el("p", "ex-section", p.comments.length === 1 ? T("explore.ex.one_comment", "1 comment") : T("explore.ex.comments_count", "{n} comments", { n: count(p.comments.length) })));
      p.comments.forEach(function (c) {
        var row = el("div", "ex-comment");
        row.appendChild(avatar(c.who, c.gender, c.profile_picture_url, 24));
        var t = el("div", "ex-comment-text");
        t.appendChild(el("b", c.private ? "ex-private" : "", c.who));
        t.appendChild(el("small", "", " · " + ago(c.at)));
        t.appendChild(el("p", "", c.text));
        row.appendChild(t);
        if (canAct() && c.id) row.appendChild(hideCommentButton(c, row));
        comments.appendChild(row);
      });
    }
    if (canAct()) renderModeration(p, modBox);
    modal.hidden = false;
    if (moderate && canAct()) { modBox.scrollIntoView({ block: "nearest" }); $("ex-mod-reason").focus(); }
    else $("ex-read-close").focus();
  }

  // ---- staff: moderation inside the full post ----
  function reasonBox(id, placeholder) {
    var t = el("textarea", "ex-input");
    t.id = id;
    t.rows = 2;
    t.maxLength = 500;
    t.placeholder = placeholder;
    return t;
  }

  function renderModeration(p, box) {
    box.appendChild(el("p", "ex-section", T("explore.ex.moderate_as", "Moderate · {role}", { role: roleLabel(data.staff) })));
    box.appendChild(el("p", "ex-mod-help", T("explore.ex.moderate_help", "Returning a post takes it off this board for everyone. Its author sees it in their returned posts, with your reason. This is recorded in the staff log.")));
    box.appendChild(reasonBox("ex-mod-reason", T("explore.ex.reason_ph", "Reason the author will see (5 to 500 characters)")));
    var row = el("div", "ex-form-actions");
    var btn = el("button", "qm-btn ex-danger", T("explore.ex.return_post", "Return post to its author"));
    btn.type = "button";
    var msg = el("span", "ex-form-msg");
    btn.addEventListener("click", function () {
      var reason = $("ex-mod-reason").value.trim();
      if (reason.length < 5) { msg.textContent = T("explore.ex.reason_min", "Give a reason of at least 5 characters."); return; }
      btn.disabled = true;
      postJSON("/moderate/post", { post_id: p.id, reason: reason }).then(function () {
        closeRead();
        flash(T("explore.ex.post_returned", "Post returned to its author."));
        load();
      }).catch(function (e) { msg.textContent = e.message; btn.disabled = false; });
    });
    row.appendChild(btn);
    row.appendChild(msg);
    box.appendChild(row);
  }

  function hideCommentButton(c, row) {
    var b = el("button", "ex-link-btn", T("explore.ex.hide", "Hide"));
    b.type = "button";
    b.title = T("explore.ex.hide_comment_title", "Hide this comment");
    b.addEventListener("click", function () {
      if (row.querySelector(".ex-hide-form")) return;
      var f = el("div", "ex-hide-form");
      var t = reasonBox("", T("explore.ex.hide_reason_ph", "Why hide this comment? (5 to 500 characters)"));
      var ok = el("button", "qm-btn ex-danger", T("explore.ex.hide_comment", "Hide comment"));
      ok.type = "button";
      var msg = el("span", "ex-form-msg");
      ok.addEventListener("click", function () {
        var reason = t.value.trim();
        if (reason.length < 5) { msg.textContent = T("explore.ex.reason_min", "Give a reason of at least 5 characters."); return; }
        ok.disabled = true;
        postJSON("/moderate/comment", { comment_id: c.id, reason: reason }).then(function () {
          row.remove();
          flash(T("explore.ex.comment_hidden", "Comment hidden."));
          load();
        }).catch(function (e) { msg.textContent = e.message; ok.disabled = false; });
      });
      f.appendChild(t);
      var actions = el("div", "ex-form-actions");
      actions.appendChild(ok);
      actions.appendChild(msg);
      f.appendChild(actions);
      row.querySelector(".ex-comment-text").appendChild(f);
      t.focus();
    });
    return b;
  }

  // ---- staff: tools bar (notice, council) and the official notices list ----
  function flash(text) {
    var f = $("ex-flash");
    if (!f) { f = el("div", "ex-flash"); f.id = "ex-flash"; f.setAttribute("role", "status"); document.body.appendChild(f); }
    f.textContent = text;
    f.classList.add("is-on");
    clearTimeout(flash.t);
    flash.t = setTimeout(function () { f.classList.remove("is-on"); }, 3500);
  }

  function input(id, placeholder, max) {
    var i = el("input", "ex-input");
    i.id = id;
    i.type = "text";
    i.maxLength = max;
    i.placeholder = placeholder;
    return i;
  }

  function composeForm(kind) {
    var f = el("div", "ex-compose");
    var council = kind === "council";
    if (council) {
      var heads = data.staff.council || [];
      f.appendChild(el("p", "ex-compose-to", heads.length
        ? T("explore.ex.council_to", "To: {names} ({place} council)", { names: heads.map(function (h) { return h.title + " " + h.name; }).join(", "), place: placeName(data.place) })
        : T("explore.ex.no_council", "No council is serving in {place} right now. Your message will wait in its council inbox.", { place: placeName(data.place) })));
    } else {
      f.appendChild(el("p", "ex-compose-to", T("explore.ex.notice_to", "Shown to everyone in {place} as an official notice. Residents also see it on their dashboard.", { place: placeName(data.place) })));
    }
    var title = input(council ? "ex-council-subject" : "ex-notice-title", council ? T("explore.ex.subject_ph", "Subject (optional)") : T("explore.ex.title_ph", "Title (optional)"), council ? 150 : 120);
    var text = el("textarea", "ex-input");
    text.rows = 4;
    text.maxLength = 4000;
    text.placeholder = council ? T("explore.ex.council_msg_ph", "Your message to the council (5 to 4000 characters)") : T("explore.ex.notice_ph", "The notice (5 to 4000 characters)");
    f.appendChild(title);
    f.appendChild(text);
    var actions = el("div", "ex-form-actions");
    var send = el("button", "qm-btn qm-btn-primary", council ? T("explore.ex.send_council", "Send to council") : T("explore.ex.publish_notice", "Publish notice"));
    send.type = "button";
    var cancel = el("button", "qm-btn qm-btn-ghost", T("explore.ex.cancel", "Cancel"));
    cancel.type = "button";
    var msg = el("span", "ex-form-msg");
    cancel.addEventListener("click", function () { f.remove(); });
    send.addEventListener("click", function () {
      var body = text.value.trim();
      if (body.length < 5) { msg.textContent = T("explore.ex.min_5", "Write at least 5 characters."); return; }
      send.disabled = true;
      var payload = council ? { subject: title.value.trim(), body: body } : { title: title.value.trim(), body: body };
      postJSON(council ? "/message-council" : "/notice", payload).then(function () {
        f.remove();
        flash(council ? T("explore.ex.council_sent", "Message sent to the council.") : T("explore.ex.notice_published", "Official notice published."));
        if (!council) load();
      }).catch(function (e) { msg.textContent = e.message; send.disabled = false; });
    });
    actions.appendChild(send);
    actions.appendChild(cancel);
    actions.appendChild(msg);
    f.appendChild(actions);
    setTimeout(function () { text.focus(); }, 0);
    return f;
  }

  function renderStaff() {
    var bar = $("ex-staff");
    var s = data.staff;
    bar.innerHTML = "";
    bar.hidden = !s;
    if (!s) return;
    if (!s.can_act) {
      bar.className = "ex-staff is-locked";
      bar.appendChild(el("p", "ex-staff-note", T("explore.ex.staff_tools_reason", "Staff tools: {reason}", { reason: s.reason })));
      return;
    }
    bar.className = "ex-staff";
    var head = el("div", "ex-staff-head");
    head.appendChild(el("span", "ex-staff-label", T("explore.ex.staff_tools_as", "Staff tools · {role}", { role: roleLabel(s) })));
    var actions = el("div", "ex-staff-actions");
    [["notice", T("explore.ex.publish_official", "📣 Publish Official Notice")], ["council", T("explore.ex.message_council", "✉️ Message Council")]].forEach(function (a) {
      var b = el("button", "qm-btn qm-btn-ghost ex-staff-btn", a[1]);
      b.type = "button";
      b.setAttribute("data-staff", a[0]);
      b.addEventListener("click", function () {
        var open = bar.querySelector(".ex-compose");
        var same = open && open.getAttribute("data-kind") === a[0];
        if (open) open.remove();
        if (same) return;
        var f = composeForm(a[0]);
        f.setAttribute("data-kind", a[0]);
        bar.appendChild(f);
      });
      actions.appendChild(b);
    });
    head.appendChild(actions);
    bar.appendChild(head);
    bar.appendChild(el("p", "ex-staff-note", T("explore.ex.staff_note", "You can moderate, publish notices and message the council here. Posting and voting stay with residents. Every action is recorded in the staff log.")));
  }

  function renderNotices() {
    var box = $("ex-notices");
    var list = data.notices || [];
    box.innerHTML = "";
    box.hidden = !list.length;
    list.forEach(function (n) {
      var item = el("div", "ex-notice");
      item.appendChild(el("span", "ex-notice-tag", T("explore.ex.official_notice", "📣 Official notice · {ago}", { ago: ago(n.at) })));
      if (n.title) item.appendChild(el("b", "ex-notice-title", n.title));
      item.appendChild(el("p", "ex-notice-body", n.body));
      box.appendChild(item);
    });
  }
  function closeRead() { modal.hidden = true; }
  $("ex-read-close").addEventListener("click", closeRead);
  modal.addEventListener("click", function (e) { if (e.target === modal) closeRead(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !modal.hidden) closeRead(); });

  // ---- statistics sidebar ----
  function bars(title, rows) {
    var box = el("div", "ex-stat-block");
    box.appendChild(el("h3", "", title));
    var nums = rows.map(function (r) { return typeof r[1] === "number" ? r[1] : 0; });
    var max = Math.max.apply(null, nums.concat([1]));
    rows.forEach(function (r) {
      var row = el("div", "ex-stat-row");
      row.appendChild(el("span", "", r[0]));
      var bar = el("div", "ex-stat-bar"), fill = el("i");
      fill.style.width = (typeof r[1] === "number" ? Math.round(r[1] / max * 100) : 0) + "%";
      bar.appendChild(fill);
      row.appendChild(bar);
      row.appendChild(el("b", "", count(r[1])));
      box.appendChild(row);
    });
    return box;
  }

  function renderStats() {
    var s = data.stats;
    var out = $("ex-stats-body");
    out.innerHTML = "";
    var total = el("div", "ex-stat-total");
    total.appendChild(el("b", "", count(s.total_humans)));
    total.appendChild(el("span", "", T("explore.ex.members_live_here", "members live here")));
    out.appendChild(total);
    if (s.total_humans === 0) { out.appendChild(el("p", "ex-stats-note", T("explore.ex.nobody_yet", "Nobody has joined from here yet."))); return; }
    out.appendChild(bars(T("explore.ex.gender", "Gender"), [[T("search.gender.male", "Male"), s.gender.male], [T("search.gender.female", "Female"), s.gender.female], [T("explore.ex.gender_both", "Both"), s.gender.both]]));
    out.appendChild(bars(T("explore.ex.age", "Age"), s.age_bands.map(function (b) { return [b.label, b.count]; })));
    out.appendChild(bars(T("explore.ex.elements", "Elements"), Object.keys(s.elements).map(function (k) { return [T("zodiac.element." + k.toLowerCase(), k), s.elements[k]]; })));
    if (s.karma_total != null) {
      var k = el("div", "ex-stat-total is-small");
      k.appendChild(el("b", "", count(s.karma_total)));
      k.appendChild(el("span", "", T("explore.ex.karma_here", "Karma earned by members here")));
      out.appendChild(k);
    }
  }

  // ---- load ----
  function showError(msg, retry) {
    var p = $("ex-loading");
    p.hidden = false;
    p.textContent = msg;
    if (retry) setTimeout(load, 15000);
  }

  function renderAll() {
    renderCrumbs();
    renderPlace();
    renderLevels();
    renderStaff();
    renderNotices();
    renderBoard();
    renderRating();
    renderPerception();
    renderStats();
  }

  function load() {
    fetch("/api/explore/" + locationPath(), { credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { return { status: r.status, body: j }; }); })
      .then(function (res) {
        if (res.status !== 200) { showError(res.body.error || T("explore.ex.cannot_open", "This place could not be opened."), res.body.warming_up); return; }
        data = res.body;
        tab = tab || data.tab;
        $("ex-loading").hidden = true;
        $("ex-grid").hidden = false;
        renderAll();
      })
      .catch(function () { showError(T("explore.ex.cannot_open_conn", "This place could not be opened. Check your connection and reload."), false); });
  }

  // Inside the Back Office Location Explorer (?embed=1): moving to another level goes through the
  // Back Office, which writes the audit record first and then loads the new board here.
  if (body.getAttribute("data-embed") === "1" && window.parent !== window) {
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest("a[data-id]");
      if (!a) return;
      e.preventDefault();
      window.parent.postMessage({ type: "qm-explore-open", id: a.getAttribute("data-id") }, window.location.origin);
    });
  }

  $("ex-tab-public").addEventListener("click", function () { if (data) { tab = "public"; renderLevels(); } });
  $("ex-tab-global").addEventListener("click", function () { if (data) { tab = "global"; renderLevels(); } });
  $("ex-toggle").addEventListener("click", function () { view = view === "live" ? "done" : "live"; renderBoard(); });
  // Language switch: place names come from the server in the new language, so load again.
  // The first "qm-lang" (words loaded) just redraws what is on screen.
  var loadedLang = window.QM && QM.i18n ? QM.i18n.lang : "en";
  document.addEventListener("qm-lang", function (e) {
    if (!data) return;
    if (e.detail && e.detail !== loadedLang) { loadedLang = e.detail; load(); return; }
    renderAll();
  });
  load();
})();
