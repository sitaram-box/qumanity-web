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
  function canAct() { return !!(data && data.staff && data.staff.can_act); }
  function locationPath() { return locationId.split("/").map(encodeURIComponent).join("/"); }
  function postJSON(path, payload) {
    return fetch("/api/explore/" + locationPath() + path, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || "That did not work. Please try again.");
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
    // English name, then the place's own name in the member's language when there is one
    // (name_local, localization Step 5).
    $("ex-place-name").textContent = p.name_local && p.name_local !== p.name ? p.name + " / " + p.name_local : p.name;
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
    if (canAct()) {
      var mod = el("button", "ex-mod-btn", "Moderate");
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
    if (p.origin) meta.appendChild(el("div", "", "⬆️ Escalated from " + p.origin.from_level + " to " + p.origin.to_level + " · final score " + fmt(p.origin.score)));
    if (p.post_kind !== "council_update") meta.appendChild(el("div", "", statusText(p) + " · " + (p.status === "active" ? "Score " : "Final score ") + fmt(p.score)));
    if (p.reward) meta.appendChild(el("div", "", "Earned " + count(p.reward.qoins) + " Qoins for " + data.place.name));
    meta.appendChild(el("div", "ex-read-note", "Read only. Voting and comments are for residents."));
    var modBox = $("ex-read-mod");
    modBox.innerHTML = "";
    modBox.hidden = !canAct();
    var comments = $("ex-read-comments");
    comments.innerHTML = "";
    if (p.comments && p.comments.length) {
      comments.appendChild(el("p", "ex-section", plural(p.comments.length, "comment")));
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
    box.appendChild(el("p", "ex-section", "Moderate · " + data.staff.role_label));
    box.appendChild(el("p", "ex-mod-help", "Returning a post takes it off this board for everyone. Its author sees it in their returned posts, with your reason. This is recorded in the staff log."));
    box.appendChild(reasonBox("ex-mod-reason", "Reason the author will see (5 to 500 characters)"));
    var row = el("div", "ex-form-actions");
    var btn = el("button", "qm-btn ex-danger", "Return post to its author");
    btn.type = "button";
    var msg = el("span", "ex-form-msg");
    btn.addEventListener("click", function () {
      var reason = $("ex-mod-reason").value.trim();
      if (reason.length < 5) { msg.textContent = "Give a reason of at least 5 characters."; return; }
      btn.disabled = true;
      postJSON("/moderate/post", { post_id: p.id, reason: reason }).then(function () {
        closeRead();
        flash("Post returned to its author.");
        load();
      }).catch(function (e) { msg.textContent = e.message; btn.disabled = false; });
    });
    row.appendChild(btn);
    row.appendChild(msg);
    box.appendChild(row);
  }

  function hideCommentButton(c, row) {
    var b = el("button", "ex-link-btn", "Hide");
    b.type = "button";
    b.title = "Hide this comment";
    b.addEventListener("click", function () {
      if (row.querySelector(".ex-hide-form")) return;
      var f = el("div", "ex-hide-form");
      var t = reasonBox("", "Why hide this comment? (5 to 500 characters)");
      var ok = el("button", "qm-btn ex-danger", "Hide comment");
      ok.type = "button";
      var msg = el("span", "ex-form-msg");
      ok.addEventListener("click", function () {
        var reason = t.value.trim();
        if (reason.length < 5) { msg.textContent = "Give a reason of at least 5 characters."; return; }
        ok.disabled = true;
        postJSON("/moderate/comment", { comment_id: c.id, reason: reason }).then(function () {
          row.remove();
          flash("Comment hidden.");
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
        ? "To: " + heads.map(function (h) { return h.title + " " + h.name; }).join(", ") + " (" + data.place.name + " council)"
        : "No council is serving in " + data.place.name + " right now. Your message will wait in its council inbox."));
    } else {
      f.appendChild(el("p", "ex-compose-to", "Shown to everyone in " + data.place.name + " as an official notice. Residents also see it on their dashboard."));
    }
    var title = input(council ? "ex-council-subject" : "ex-notice-title", council ? "Subject (optional)" : "Title (optional)", council ? 150 : 120);
    var text = el("textarea", "ex-input");
    text.rows = 4;
    text.maxLength = 4000;
    text.placeholder = council ? "Your message to the council (5 to 4000 characters)" : "The notice (5 to 4000 characters)";
    f.appendChild(title);
    f.appendChild(text);
    var actions = el("div", "ex-form-actions");
    var send = el("button", "qm-btn qm-btn-primary", council ? "Send to council" : "Publish notice");
    send.type = "button";
    var cancel = el("button", "qm-btn qm-btn-ghost", "Cancel");
    cancel.type = "button";
    var msg = el("span", "ex-form-msg");
    cancel.addEventListener("click", function () { f.remove(); });
    send.addEventListener("click", function () {
      var body = text.value.trim();
      if (body.length < 5) { msg.textContent = "Write at least 5 characters."; return; }
      send.disabled = true;
      var payload = council ? { subject: title.value.trim(), body: body } : { title: title.value.trim(), body: body };
      postJSON(council ? "/message-council" : "/notice", payload).then(function () {
        f.remove();
        flash(council ? "Message sent to the council." : "Official notice published.");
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
      bar.appendChild(el("p", "ex-staff-note", "Staff tools: " + s.reason));
      return;
    }
    bar.className = "ex-staff";
    var head = el("div", "ex-staff-head");
    head.appendChild(el("span", "ex-staff-label", "Staff tools · " + s.role_label));
    var actions = el("div", "ex-staff-actions");
    [["notice", "📣 Publish Official Notice"], ["council", "✉️ Message Council"]].forEach(function (a) {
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
    bar.appendChild(el("p", "ex-staff-note", "You can moderate, publish notices and message the council here. Posting and voting stay with residents. Every action is recorded in the staff log."));
  }

  function renderNotices() {
    var box = $("ex-notices");
    var list = data.notices || [];
    box.innerHTML = "";
    box.hidden = !list.length;
    list.forEach(function (n) {
      var item = el("div", "ex-notice");
      item.appendChild(el("span", "ex-notice-tag", "📣 Official notice · " + ago(n.at)));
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
    fetch("/api/explore/" + locationPath(), { credentials: "same-origin" })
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
        renderStaff();
        renderNotices();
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
