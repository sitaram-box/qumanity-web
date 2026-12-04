/**
 * explore.js -- the /explore/<Location ID> page (2026-12-04, Search plan step 2).
 *
 * Read-only on purpose: this file has no vote, post, comment, edit or delete code at all, and
 * /api/explore/<id> sends every can_* flag as false anyway. It is a separate renderer, not a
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
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function exploreUrl(id) { return "/explore/" + id.split("/").map(encodeURIComponent).join("/"); }
  function count(n) { return typeof n === "number" ? n.toLocaleString() : String(n); }
  function plural(n, word) { return count(n) + " " + word + (n === 1 ? "" : "s"); }
  function fmt(score) { return (score > 0 ? "+" : "") + score; }
  function ago(iso) {
    if (!iso) return "";
    var s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + "m ago";
    if (s < 86400) return Math.floor(s / 3600) + "h ago";
    if (s < 86400 * 30) return Math.floor(s / 86400) + "d ago";
    return new Date(iso).toLocaleDateString();
  }
  function left(iso) {
    var s = (new Date(iso).getTime() - Date.now()) / 1000;
    if (s <= 0) return "closing";
    if (s < 3600) return Math.ceil(s / 60) + "m left";
    if (s < 86400) return Math.floor(s / 3600) + "h left";
    return Math.floor(s / 86400) + "d left";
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
      var item = last ? el("span", "ex-crumb is-current", c.name) : el("a", "ex-crumb", c.name);
      if (!last) { item.href = exploreUrl(c.id); item.setAttribute("data-id", c.id); }
      item.title = c.label + " · " + c.id;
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
      strip.appendChild(el("p", "ex-levels-empty", "Public levels (Zone down to Village) sit inside a " + data.place.label + ". Search for a state, district or village to open one."));
      return;
    }
    shown.forEach(function (l) {
      var c = byLevel[l];
      var current = c.id === data.place.id;
      var chip = el(current ? "span" : "a", "ex-level" + (current ? " is-current" : ""));
      if (!current) { chip.href = exploreUrl(c.id); chip.setAttribute("data-id", c.id); }
      chip.appendChild(el("small", "", c.label));
      chip.appendChild(el("b", "", c.name));
      strip.appendChild(chip);
    });
  }

  // ---- place header + banner ----
  function renderPlace() {
    var p = data.place;
    document.title = p.name + " — Qumanity Explore";
    $("ex-place-level").textContent = p.label;
    $("ex-place-name").textContent = p.name;
    $("ex-place-id").textContent = "Location ID " + p.id;
    var counts = $("ex-place-counts");
    counts.innerHTML = "";
    if (data.board) {
      counts.appendChild(el("span", "ex-count", "👥 " + count(data.board.members) + " member" + (data.board.members === 1 ? "" : "s")));
      counts.appendChild(el("span", "ex-count", "🔷 " + count(data.board.qoins) + " Qoins"));
    }
    var banner = $("ex-banner");
    banner.hidden = false;
    banner.innerHTML = "";
    if (data.resident) {
      banner.className = "ex-banner is-home";
      banner.appendChild(document.createTextNode(p.level === "earth"
        ? "Everyone lives on Earth. To post and vote, use your Dashboard. "
        : "This is your " + p.label + ". To post and vote, use your Dashboard. "));
      var a = el("a", "", "Open Dashboard");
      a.href = "/dashboard";
      a.target = "_top";
      banner.appendChild(a);
    } else {
      banner.className = "ex-banner";
      banner.textContent = "You are visiting " + p.name + ". Posting and voting are for residents.";
    }
  }

  // ---- read-only Collective Board ----
  function badge(p) {
    if (p.post_kind === "council_update") return "Council Update";
    if (p.post_kind === "test") return p.is_demo_post ? "Demo · Test" : "Admin · Test";
    return null;
  }

  function who(name, publicId, isPrivate) {
    var w = el("div", "bd-preview-who");
    w.appendChild(el("b", isPrivate ? "ex-private" : "", name));
    if (publicId) w.appendChild(el("small", "bd-preview-pid", "ID " + publicId.replace(/(\d{4})(?=\d)/g, "$1 ")));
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
      line.appendChild(el("span", "", (p.status === "active" ? "Score " : "Final score ") + fmt(p.score)));
    }
    b.appendChild(line);
    b.tabIndex = 0;
    b.setAttribute("role", "button");
    b.addEventListener("click", function () { openRead(p); });
    b.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openRead(p); } });
    return b;
  }

  function statusText(p) {
    return p.status === "active" ? "🗳️ Voting · " + left(p.voting_end)
      : p.elevated_to ? "⬆️ Elevated to " + p.elevated_to : "❄️ Frozen · closed " + ago(p.voting_end);
  }

  function renderBoard() {
    var v = data.board;
    var feed = $("ex-feed");
    var toggle = $("ex-toggle");
    feed.innerHTML = "";
    if (!v) { feed.appendChild(el("p", "bd-empty", "This place has no Collective Board.")); toggle.hidden = true; return; }
    $("ex-board-title").textContent = v.group + " · Collective Board";
    var live = v.posts.filter(function (p) { return p.status === "active"; });
    var done = v.posts.filter(function (p) { return p.status !== "active"; }).sort(function (a, b) { return b.score - a.score; });
    toggle.hidden = false;
    if (view === "live") {
      toggle.textContent = "Frozen posts (" + done.length + ")";
      feed.appendChild(el("p", "ex-section", "🗳️ Open for voting · " + plural(live.length, "post")));
      if (!live.length) feed.appendChild(el("p", "bd-empty", "Nothing is open for voting here right now."));
      live.forEach(function (p) { feed.appendChild(card(p)); });
    } else {
      toggle.textContent = "← Back to open posts";
      feed.appendChild(el("p", "ex-section", "❄️ Frozen & elevated · best scores first"));
      if (!done.length) feed.appendChild(el("p", "bd-empty", "No closed posts yet."));
      done.forEach(function (p) { feed.appendChild(card(p)); });
    }
  }

  // ---- full post (read-only) ----
  var modal = $("ex-read-modal");
  function openRead(p) {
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
    if (p.origin) meta.appendChild(el("div", "", "⬆️ Escalated from " + p.origin.from_level + " to " + p.origin.to_level + " · final score " + fmt(p.origin.score)));
    if (p.post_kind !== "council_update") meta.appendChild(el("div", "", statusText(p) + " · " + (p.status === "active" ? "Score " : "Final score ") + fmt(p.score)));
    if (p.reward) meta.appendChild(el("div", "", "Earned " + count(p.reward.qoins) + " Qoins for " + data.place.name));
    meta.appendChild(el("div", "ex-read-note", "Read only. Voting and comments are for residents."));
    var comments = $("ex-read-comments");
    comments.innerHTML = "";
    if (p.comments && p.comments.length) {
      comments.appendChild(el("p", "ex-section", plural(p.comments.length, "comment")));
      p.comments.forEach(function (c) {
        var row = el("div", "ex-comment");
        row.appendChild(avatar(c.who, c.gender, c.profile_picture_url, 24));
        var t = el("div");
        t.appendChild(el("b", c.private ? "ex-private" : "", c.who));
        t.appendChild(el("small", "", " · " + ago(c.at)));
        t.appendChild(el("p", "", c.text));
        row.appendChild(t);
        comments.appendChild(row);
      });
    }
    modal.hidden = false;
    $("ex-read-close").focus();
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
    total.appendChild(el("span", "", "members live here"));
    out.appendChild(total);
    if (s.total_humans === 0) { out.appendChild(el("p", "ex-stats-note", "Nobody has joined from here yet.")); return; }
    out.appendChild(bars("Gender", [["Male", s.gender.male], ["Female", s.gender.female], ["Both", s.gender.both]]));
    out.appendChild(bars("Age", s.age_bands.map(function (b) { return [b.label, b.count]; })));
    out.appendChild(bars("Elements", Object.keys(s.elements).map(function (k) { return [k, s.elements[k]]; })));
    if (s.karma_total != null) {
      var k = el("div", "ex-stat-total is-small");
      k.appendChild(el("b", "", count(s.karma_total)));
      k.appendChild(el("span", "", "karma earned by members here"));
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

  function load() {
    fetch("/api/explore/" + locationId.split("/").map(encodeURIComponent).join("/"), { credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { return { status: r.status, body: j }; }); })
      .then(function (res) {
        if (res.status !== 200) { showError(res.body.error || "This place could not be opened.", res.body.warming_up); return; }
        data = res.body;
        tab = tab || data.tab;
        $("ex-loading").hidden = true;
        $("ex-grid").hidden = false;
        renderCrumbs();
        renderPlace();
        renderLevels();
        renderBoard();
        renderStats();
      })
      .catch(function () { showError("This place could not be opened. Check your connection and reload.", false); });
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
  load();
})();
