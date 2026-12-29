/* Status screens (owner-approved design, 29 Dec 2026). Plain JS, no framework.

   QMStatus.boardButton(btn)            - wires a board header's Status button (badge = statuses not seen yet)
   QMStatus.refreshBadge(btn, level)    - refreshes that badge for the level the board shows now
   QMStatus.openList({level, place})    - the list sheet: own status pinned, New, Seen, "Results at 6:00 AM"
   QMStatus.openViewer(list, index)     - full-screen viewer with up / down / seen (Pranam for remembrance)
   QMStatus.mountFamilyRow(el)          - Family Status row in the Personal (Family) tab
   QMStatus.renderFreeze(el, level, id) - Statuses half of the board's Frozen view (counts + Top-5 tags)
   QMStatus.mountHistory(el)            - Private account "Status history" card (numbers only)

   Scores are never shown while a round is open: the server does not send them (status_core.status_json).
   A vote cannot be changed, so every vote goes through a confirmation strip first. */
(function () {
  "use strict";

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function btn(cls, text, label) {
    var b = el("button", cls, text);
    b.type = "button";
    if (label) b.setAttribute("aria-label", label);
    return b;
  }
  function getJSON(url, opts) {
    return fetch(url, Object.assign({ credentials: "same-origin" }, opts || {})).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) { var e = new Error(errText(d)); e.data = d; throw e; }
        return d;
      });
    });
  }
  function errText(d) {
    if (d && d.error_code) return T("status.err." + d.error_code.replace(/^status\./, ""), d.error || "Something went wrong.");
    return (d && d.error) || T("status.err.generic", "Something went wrong. Try again.");
  }

  var LEVEL_EN = { village: "Village", tehsil: "Tehsil", district: "District", state: "State", zone: "Zone",
                   country: "Country", continent: "Continent", earth: "Earth" };
  function levelName(lv) { return T("dash.level." + lv, LEVEL_EN[lv] || lv); }

  function timeOf(iso) {
    var d = new Date(iso);
    try {
      return d.toLocaleTimeString((window.QM && QM.i18n && QM.i18n.lang) || undefined, { hour: "numeric", minute: "2-digit" });
    } catch (e) { return d.toTimeString().slice(0, 5); }
  }
  function dateOf(iso) {
    if (window.QM && QM.i18n && QM.i18n.fmtDate) return QM.i18n.fmtDate(iso);
    return new Date(iso).toLocaleDateString();
  }
  function hoursLeft(iso) {
    var ms = new Date(iso) - Date.now();
    if (ms <= 0) return T("status.waiting_round", "Waiting for the round");
    var h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000);
    return h >= 1 ? T("status.hours_left", "{n} h left", { n: N(h) }) : T("status.minutes_left", "{n} min left", { n: N(Math.max(1, m)) });
  }
  var VOTE_ICON = { "1": "▲", "-1": "▼", "0": "🙏" };
  function voteName(v, kind) {
    if (kind === "remembrance") return T("status.pranam", "Pranam");
    return v === 1 ? T("status.vote_up", "Up") : v === -1 ? T("status.vote_down", "Down") : T("status.vote_seen", "Seen");
  }
  function outcomeName(o) {
    return {
      top5: T("status.out.top5", "Top 5"), earth_top5: T("status.out.earth_top5", "Top 5 on Earth"),
      frozen: T("status.out.frozen", "Frozen"), removed: T("status.out.removed", "Removed"),
      ended: T("status.out.ended", "Run ended")
    }[o] || o;
  }
  // The server already names the relation in the member's language, from their own Family Tree.
  function relationName(r) { return r || ""; }

  /* A small picture of a status: its first image, or its text on the theme's colours. */
  function thumb(s, big) {
    var t = el("div", "st-thumb" + (big ? " st-thumb-big" : ""));
    if (s.media_count) {
      var img = el("img");
      img.alt = "";
      img.loading = "lazy";
      img.src = "/api/status/" + s.id + "/image/0?thumb=1&v=" + (s.edit_count || 0);
      t.appendChild(img);
    } else {
      t.classList.add("st-thumb-text");
      t.textContent = (s.text || "").slice(0, 60);
    }
    if (s.kind === "remembrance") t.classList.add("is-remembrance");
    return t;
  }

  // ---------------------------------------------------------------- modal helper
  function sheet(id, title) {
    var m = document.getElementById(id);
    if (m) { m.remove(); }
    m = el("div", "dq-modal st-sheet");
    m.id = id;
    m.setAttribute("role", "dialog");
    m.setAttribute("aria-modal", "true");
    m.setAttribute("data-qm-keep-emoji", "");
    var box = el("div", "dq-modal-box st-sheet-box");
    var close = btn("dq-modal-close", "×", T("status.close", "Close"));
    close.addEventListener("click", function () { m.remove(); });
    m.addEventListener("click", function (e) { if (e.target === m) m.remove(); });
    box.appendChild(close);
    box.appendChild(el("h3", "st-sheet-title", title));
    m.appendChild(box);
    document.body.appendChild(m);
    return { modal: m, box: box };
  }

  // ---------------------------------------------------------------- list sheet
  var lastListOpts = null;
  function openList(opts) {
    lastListOpts = opts;
    var level = opts.level || "village";
    var s = sheet("status-list-sheet", T("status.list.title", "Status · {place}", { place: opts.place || levelName(level) }));
    var info = el("p", "st-sheet-sub", T("status.list.loading", "Loading…"));
    s.box.appendChild(info);
    if (level === "village") {
      var add = btn("qm-btn qm-btn-primary st-add", "＋ " + T("status.post", "Post a status"));
      add.addEventListener("click", function () {
        if (!window.QMStatus.openComposer) return;
        window.QMStatus.openComposer({ onPosted: function () { openList(opts); if (opts.onChange) opts.onChange(); } });
      });
      s.box.appendChild(add);
    } else {
      s.box.appendChild(el("p", "st-hint", T("status.list.climb_note", "Statuses start in a village and reach here as one of the Top 5 of the level below.")));
    }
    var body = el("div", "st-list");
    s.box.appendChild(body);
    // Owner 29 Dec 2026: at village level the list has its own section for the family's statuses
    // (open for voting, wherever the relative lives), apart from the village's. A relative living in
    // the same village is shown once, under family.
    var fam = level === "village" ? getJSON("/api/status/family").catch(function () { return { statuses: [] }; })
                                  : Promise.resolve({ statuses: [] });
    Promise.all([getJSON("/api/status/level/" + encodeURIComponent(level)), fam]).then(function (res) {
      var d = res[0], family = res[1].statuses || [];
      info.textContent = T("status.list.results_at", "Open for 24 hours · results at {time} each morning",
                           { time: timeOf(d.next_round_at) });
      var famIds = {};
      family.forEach(function (x) { famIds[x.id] = true; });
      var mine = d.statuses.filter(function (x) { return x.role === "author"; });
      var rest = d.statuses.filter(function (x) { return x.role !== "author" && !famIds[x.id]; });
      var fresh = rest.filter(function (x) { return !x.seen; });
      var seen = rest.filter(function (x) { return x.seen; });
      var famNew = family.filter(function (x) { return !x.seen; }), famSeen = family.filter(function (x) { return x.seen; });
      var all = mine.concat(famNew, famSeen, fresh, seen);
      var place = level === "village" ? T("status.list.my_village", "My village") : (opts.place || levelName(level));
      function group(title, items, cls) {
        if (!items.length) return;
        body.appendChild(el("h4", "st-group" + (cls ? " " + cls : ""), title + " (" + N(items.length) + ")"));
        var grid = el("div", "st-grid");
        items.forEach(function (x) { grid.appendChild(listItem(x, all)); });
        body.appendChild(grid);
      }
      group(T("status.list.yours", "Your status"), mine);
      group(T("status.list.family", "My family · open for voting"), famNew.concat(famSeen), "st-group-family");
      group(place + " · " + T("status.list.new", "New"), fresh);
      group(place + " · " + T("status.list.seen", "Seen"), seen);
      if (!all.length) body.appendChild(el("p", "qm-dash-empty", T("status.list.empty", "No statuses here right now.")));
    }).catch(function (e) { info.textContent = e.message; });
  }

  function listItem(x, all) {
    var b = btn("st-item" + (x.seen || x.role === "author" ? "" : " is-new"));
    b.appendChild(thumb(x));
    var meta = el("span", "st-item-meta");
    meta.appendChild(el("b", "st-item-name", x.role === "author" ? T("status.you", "You") : x.author.name));
    if (x.relation) meta.appendChild(el("small", "st-item-rel", relationName(x.relation)));
    var line = x.round.state === "open" ? hoursLeft(x.round.closes_at) : T("status.waiting_round", "Waiting for the round");
    if (x.my_vote != null) line = VOTE_ICON[String(x.my_vote)] + " " + T("status.voted", "Voted");
    else if (x.seen && x.can_vote) line += " · " + T("status.not_voted_yet", "not voted yet");
    meta.appendChild(el("small", "st-item-line", line));
    b.appendChild(meta);
    b.addEventListener("click", function () { openViewer(all, all.indexOf(x)); });
    return b;
  }

  // ---------------------------------------------------------------- viewer
  // Owner rule 29 Dec 2026: each picture shows for 5 seconds, then the next one (or the next
  // member's status) comes by itself. Tapping moves on at once. Looking without voting is not a
  // vote: the member may come back and vote later while voting is open. The clock stops while a
  // vote is being confirmed, while the status is being edited and while the page is hidden.
  var SHOW_MS = 5000;
  var V = null;

  function stopTimer() {
    if (!V) return;
    clearTimeout(V.timer);
    V.timer = null;
    var on = V.bars.querySelector(".stv-bar.is-on i");
    if (on) { var w = getComputedStyle(on).width; on.style.animation = "none"; on.style.width = w; }
  }
  function startTimer(ms) {
    if (!V) return;
    clearTimeout(V.timer);
    ms = ms || SHOW_MS;
    var on = V.bars.querySelector(".stv-bar.is-on i");
    if (on) {
      on.style.animation = "none"; on.style.width = "0";
      void on.offsetWidth;   // restart the fill
      on.style.animation = "stv-fill " + ms + "ms linear forwards";
    }
    V.timer = setTimeout(function () { if (V && !V.paused) step(1); }, ms);
  }
  document.addEventListener("visibilitychange", function () {
    if (!V) return;
    if (document.hidden) { V.paused = true; stopTimer(); } else if (V.paused && !V.confirming) { V.paused = false; startTimer(); }
  });   // { list, i, img, data, root, ... }

  function openViewer(list, index) {
    closeViewer();
    var root = el("div", "stv");
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("data-qm-keep-emoji", "");
    root.innerHTML = "";
    var bars = el("div", "stv-bars");
    var head = el("div", "stv-head");
    var who = el("div", "stv-who");
    var close = btn("stv-close", "×", T("status.close", "Close"));
    close.addEventListener("click", closeViewer);
    var tools = el("span", "stv-tools");
    // Report or block: the status pauses while the dialog is open and goes on after it closes.
    tools.addEventListener("click", function () { if (V) { V.confirming = true; stopTimer(); watchSafety(); } }, true);
    head.appendChild(who);
    head.appendChild(tools);
    head.appendChild(close);
    var stage = el("div", "stv-stage");
    var img = el("img", "stv-img");
    img.alt = "";
    var textCard = el("div", "stv-textcard");
    var prev = btn("stv-tap stv-prev", "", T("status.prev", "Previous"));
    var next = btn("stv-tap stv-next", "", T("status.next", "Next"));
    prev.addEventListener("click", function () { step(-1); });
    next.addEventListener("click", function () { step(1); });
    stage.appendChild(img);
    stage.appendChild(textCard);
    stage.appendChild(prev);
    stage.appendChild(next);
    var caption = el("p", "stv-caption");
    var foot = el("div", "stv-foot");
    root.appendChild(bars);
    root.appendChild(head);
    root.appendChild(stage);
    root.appendChild(caption);
    root.appendChild(foot);
    document.body.appendChild(root);
    document.body.classList.add("stv-open");
    V = { list: list, i: index, img: 0, root: root, bars: bars, who: who, tools: tools, imgEl: img, textCard: textCard,
          caption: caption, foot: foot, changed: false };
    document.addEventListener("keydown", onKey);
    load();
  }

  function watchSafety() {
    var seen = false;
    var t = setInterval(function () {
      var open = !!document.querySelector(".qs-back");
      if (open) { seen = true; return; }
      if (!seen && !V) { clearInterval(t); return; }
      if (seen || !V) {
        clearInterval(t);
        if (V && V.confirming) { V.confirming = false; if (!V.paused) startTimer(); }
      }
    }, 250);
  }

  function onKey(e) {
    if (!V) return;
    if (document.querySelector(".qs-back")) return;   // the Report dialog has the keys
    if (e.key === "Escape") closeViewer();
    else if (e.key === "ArrowRight") step(1);
    else if (e.key === "ArrowLeft") step(-1);
  }

  function closeViewer() {
    if (!V) return;
    var changed = V.changed;
    V.root.remove();
    document.body.classList.remove("stv-open");
    document.removeEventListener("keydown", onKey);
    clearTimeout(V.timer);
    V = null;
    if (changed) {
      if (document.getElementById("status-list-sheet") && lastListOpts) openList(lastListOpts);
      refreshAllBadges();
      document.querySelectorAll("[data-st-family-row]").forEach(function (r) { mountFamilyRow(r); });
    }
  }

  function step(dir) {
    if (!V || !V.data) return;
    var n = Math.max(1, V.data.media_count || 0);
    if (dir > 0 && V.img < n - 1) { V.img++; paintImage(); return; }
    if (dir < 0 && V.img > 0) { V.img--; paintImage(); return; }
    var j = V.i + dir;
    if (j < 0) return;
    if (j >= V.list.length) { closeViewer(); return; }
    V.i = j; V.img = dir > 0 ? 0 : -1;
    load();
  }

  function load() {
    var s = V.list[V.i];
    V.data = null;
    V.foot.innerHTML = "";
    V.who.textContent = "";
    // An archived status comes from the Freeze list as it is; a live one is opened (and marked seen).
    var p = s.role === "archive" ? Promise.resolve(s) : getJSON("/api/status/" + s.id);
    p.then(function (d) {
      if (!V) return;
      if (s.role !== "archive" && !s.seen) { s.seen = true; V.changed = true; }
      V.data = d;
      if (V.img < 0) V.img = Math.max(0, (d.media_count || 1) - 1);
      paintHead();
      paintImage();
      paintFoot();
    }).catch(function (e) {
      if (!V) return;
      V.foot.appendChild(el("p", "stv-err", e.message));
    });
  }

  function paintHead() {
    var d = V.data;
    V.who.innerHTML = "";
    V.who.appendChild(el("b", "stv-name", d.role === "author" ? T("status.you", "You") : d.author.name));
    var bits = [];
    if (d.relation) bits.push(relationName(d.relation));
    bits.push(levelName(d.round.level) + (d.round.location_name ? " · " + d.round.location_name : ""));
    if (d.round.state === "open") bits.push(hoursLeft(d.round.closes_at));
    if (d.edited) bits.push(T("status.edited", "Edited"));
    V.who.appendChild(el("small", "stv-where", bits.join(" · ")));
    V.tools.innerHTML = "";
    if (d.role !== "author" && d.author && d.author.id && window.QMSafety) {
      V.tools.appendChild(window.QMSafety.button({
        kind: "status", target_id: d.id, user_id: d.author.id, name: d.author.name,
        onBlocked: function () { if (V) V.changed = true; closeViewer(); }
      }));
    }
  }

  function paintImage() {
    var d = V.data, n = d.media_count || 0;
    V.bars.innerHTML = "";
    for (var k = 0; k < Math.max(1, n); k++) {
      var seg = el("span", "stv-bar" + (k < V.img ? " is-done" : k === V.img ? " is-on" : ""));
      seg.appendChild(el("i"));
      V.bars.appendChild(seg);
    }
    if (n) {
      V.imgEl.hidden = false;
      V.textCard.hidden = true;
      V.imgEl.src = "/api/status/" + d.id + "/image/" + V.img + "?v=" + (d.edit_count || 0);
    } else {
      V.imgEl.hidden = true;
      V.textCard.hidden = false;
      V.textCard.textContent = d.text || "";
    }
    // A designed card already shows its words; a photo status shows them under the picture.
    var showCaption = n && !d.theme && d.text;
    V.caption.hidden = !showCaption;
    V.caption.textContent = showCaption ? d.text : "";
    if (!V.confirming && !V.paused) startTimer();
  }

  function paintFoot() {
    var d = V.data, f = V.foot;
    f.innerHTML = "";
    if (d.role === "archive" || d.round.state === "ranked") { f.appendChild(resultBlock(d)); return; }
    if (d.role === "author") {
      f.appendChild(el("p", "stv-note", d.round.state === "open"
        ? T("status.own_open", "Your status. Votes stay hidden until the round at {time}.", { time: timeOf(d.next_round_at) })
        : T("status.own_waiting", "Voting has closed. Your result comes at {time}.", { time: timeOf(d.next_round_at) })));
      // Owner rule 29 Dec 2026: edit for 1 hour after posting; delete any time during the 24 hours
      // in the village; neither once the status has climbed higher.
      var acts = el("div", "stv-own-acts");
      if (d.can_edit) {
        var ed = btn("stv-edit", T("status.edit_until", "Edit (until {time})", { time: timeOf(d.edit_until) }));
        ed.addEventListener("click", function () {
          if (!window.QMStatus.openComposer) return;
          V.paused = true; stopTimer();
          window.QMStatus.openComposer({ edit: d, onPosted: function () { V.paused = false; V.changed = true; V.img = 0; load(); } });
        });
        acts.appendChild(ed);
      }
      f.appendChild(acts);
      if (!d.can_delete) {
        f.appendChild(el("p", "stv-hint", T("status.locked_after_village", "This status has left the village, so it can no longer be edited or deleted.")));
        return;
      }
      var del = btn("stv-del", T("status.delete", "Delete my status"));
      acts.appendChild(del);
      del.addEventListener("click", function () { confirmStrip(f, T("status.delete_confirm", "Delete this status? It cannot be brought back."),
        T("status.delete", "Delete my status"), function () {
          return getJSON("/api/status/" + d.id, { method: "DELETE" }).then(function () {
            V.changed = true;
            V.list.splice(V.i, 1);
            if (!V.list.length) { closeViewer(); return; }
            if (V.i >= V.list.length) V.i = V.list.length - 1;
            V.img = 0;
            load();
          });
        }); });
      return;
    }
    if (d.my_vote != null) {
      f.appendChild(lockedVote(d.my_vote, d.kind, d));
      return;
    }
    if (!d.can_vote) {
      f.appendChild(el("p", "stv-note", d.round.state === "open"
        ? T("status.view_only", "You can see this status. Voting is for people living here and, in the village, the author's family.")
        : T("status.own_waiting_other", "Voting has closed. Results at {time}.", { time: timeOf(d.next_round_at) })));
      return;
    }
    var row = el("div", "stv-votes");
    var opts = d.kind === "remembrance" ? [[0, "🙏"]] : [[1, "▲"], [-1, "▼"]];
    opts.forEach(function (o) {
      var b = btn("stv-vote stv-vote-" + (o[0] === 1 ? "up" : o[0] === -1 ? "down" : "seen"));
      b.appendChild(el("span", "stv-vote-ico", o[1]));
      b.appendChild(el("span", "stv-vote-txt", voteName(o[0], d.kind)));
      b.addEventListener("click", function () {
        confirmStrip(f, T("status.vote_confirm", "Give {vote}? A vote cannot be changed.", { vote: o[1] + " " + voteName(o[0], d.kind) }),
          T("status.vote_yes", "Yes, give it"), function () {
            return getJSON("/api/status/" + d.id + "/vote", {
              method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value: o[0] })
            }).then(function (r) {
              d.my_vote = r.my_vote; d.can_vote = false; V.list[V.i].my_vote = r.my_vote; V.changed = true;
              V.confirming = false;
              paintFoot();
              startTimer(1500);   // a moment to see "You gave", then the next status
            });
          }, function () { paintFoot(); });
      });
      row.appendChild(b);
    });
    f.appendChild(row);
    f.appendChild(el("p", "stv-hint", d.kind === "remembrance"
      ? T("status.remembrance_note", "A remembrance status is not scored and does not climb.")
      : T("status.vote_note_look", "Vote ▲ or ▼, or just look: it moves on in 5 seconds and you can come back to vote. A vote is final; scores show at {time}.", { time: timeOf(d.next_round_at) })));
  }

  function lockedVote(v, kind, d) {
    var box = el("div", "stv-locked");
    box.appendChild(el("span", "stv-locked-ico", kind === "remembrance" ? "🙏" : VOTE_ICON[String(v)]));
    box.appendChild(el("span", null, T("status.you_voted", "You gave {vote}. Votes cannot be changed.", { vote: voteName(v, kind) })));
    if (d && d.next_round_at && kind !== "remembrance") {
      box.appendChild(el("small", "stv-hint", T("status.results_at", "Results at {time}.", { time: timeOf(d.next_round_at) })));
    }
    return box;
  }

  function confirmStrip(container, question, yesText, onYes, onNo) {
    if (V) { V.confirming = true; stopTimer(); }
    container.innerHTML = "";
    var strip = el("div", "stv-confirm");
    strip.appendChild(el("p", null, question));
    var row = el("div", "stv-confirm-row");
    var no = btn("stv-no", T("status.cancel", "Cancel"));
    var yes = btn("stv-yes", yesText);
    var err = el("p", "stv-err");
    err.hidden = true;
    no.addEventListener("click", function () {
      if (V) { V.confirming = false; }
      if (onNo) onNo(); else paintFoot();
      if (V && !V.paused) startTimer();
    });
    yes.addEventListener("click", function () {
      yes.disabled = no.disabled = true;
      onYes().catch(function (e) { err.textContent = e.message; err.hidden = false; no.disabled = false; });
    });
    row.appendChild(no);
    row.appendChild(yes);
    strip.appendChild(row);
    strip.appendChild(err);
    container.appendChild(strip);
    yes.focus();
  }

  function resultBlock(d) {
    var box = el("div", "stv-result");
    var r = d.round;
    if (r.outcome) {
      var top = el("p", "stv-result-main");
      if (r.top5) top.appendChild(el("span", "st-tag st-tag-top", outcomeName(r.outcome)));
      else top.appendChild(el("span", "st-tag", outcomeName(r.outcome)));
      top.appendChild(el("span", null, " " + T("status.rank_of", "Rank {rank} of {n} · score {score}",
        { rank: N(r.rank), n: N(r.cohort), score: (r.score > 0 ? "+" : "") + N(r.score) })));
      box.appendChild(top);
      if (r.counts) {
        box.appendChild(el("small", "stv-hint", d.kind === "remembrance"
          ? T("status.counts_pranam", "🙏 {pranam} · seen by {views}", { pranam: r.counts.pranam, views: r.counts.views })
          : T("status.counts", "▲ {up} · ▼ {down} · seen by {views} · looked without voting {no_vote}",
              { up: r.counts.up, down: r.counts.down, views: r.counts.views, no_vote: r.counts.no_vote })));
      }
    }
    if (d.journey && d.journey.length > 1) {
      var j = el("ol", "stv-journey");
      d.journey.forEach(function (x) {
        var li = el("li", x.top5 ? "is-top" : "");
        li.textContent = levelName(x.level) + (x.top5 ? " · " + T("status.out.top5", "Top 5") + " #" + N(x.rank) : " · " + outcomeName(x.outcome));
        j.appendChild(li);
      });
      box.appendChild(j);
    }
    if (d.kept_until) box.appendChild(el("small", "stv-hint", T("status.kept_until", "Kept in the Freeze archive until {date}.", { date: dateOf(d.kept_until) })));
    return box;
  }

  // ---------------------------------------------------------------- board button + badge
  var buttons = [];
  function boardButton(b, getLevel, getPlace) {
    if (!b || b._stWired) return;
    b._stWired = true;
    b._stLevel = getLevel;
    buttons.push(b);
    b.addEventListener("click", function () {
      openList({ level: getLevel(), place: getPlace ? getPlace() : "", onChange: function () { refreshBadge(b); } });
    });
  }
  function refreshBadge(b) {
    if (!b || !b._stLevel) return;
    var level = b._stLevel();
    var badge = b.querySelector(".bd-status-n");
    getJSON("/api/status/level/" + encodeURIComponent(level)).then(function (d) {
      var n = d.statuses.filter(function (x) { return x.role !== "author" && !x.seen; }).length;
      if (badge) { badge.hidden = !n; badge.textContent = n > 9 ? "9+" : String(n); }
      b.classList.toggle("has-new", !!n);
    }).catch(function () { if (badge) badge.hidden = true; });
  }
  function refreshAllBadges() { buttons.forEach(refreshBadge); }

  // ---------------------------------------------------------------- family row
  function mountFamilyRow(root) {
    if (!root) return;
    root.setAttribute("data-st-family-row", "");
    getJSON("/api/status/family").then(function (d) {
      root.innerHTML = "";
      if (!d.statuses.length) { root.hidden = true; return; }
      root.hidden = false;
      root.appendChild(el("h4", "st-fam-title", T("status.family.title", "Family statuses")));
      var row = el("div", "st-fam-row");
      d.statuses.forEach(function (x, i) {
        var b = btn("st-fam-item" + (x.seen ? "" : " is-new"));
        var ring = el("span", "st-fam-ring");
        ring.appendChild(thumb(x));
        b.appendChild(ring);
        b.appendChild(el("span", "st-fam-name", x.author.name));
        if (x.relation) b.appendChild(el("small", "st-fam-rel", relationName(x.relation)));
        b.addEventListener("click", function () { openViewer(d.statuses, i); });
        row.appendChild(b);
      });
      root.appendChild(row);
    }).catch(function () { root.hidden = true; });
  }

  // ---------------------------------------------------------------- Freeze (board Frozen view)
  function renderFreeze(root, level, locationId) {
    root.innerHTML = "";
    var info = el("p", "st-hint", T("status.list.loading", "Loading…"));
    root.appendChild(info);
    var url = "/api/status/freeze/" + encodeURIComponent(level) + (locationId ? "?location_id=" + encodeURIComponent(locationId) : "");
    getJSON(url).then(function (d) {
      root.innerHTML = "";
      var c = d.counts || {};
      var head = el("div", "st-freeze-head");
      head.appendChild(el("span", "st-freeze-n", T("status.freeze.frozen_now", "Frozen now: {n}", { n: c.frozen_now != null ? c.frozen_now : 0 })));
      head.appendChild(el("span", "st-freeze-n", T("status.freeze.top5_now", "Top 5: {n}", { n: c.top5_now != null ? c.top5_now : 0 })));
      root.appendChild(head);
      root.appendChild(el("p", "st-hint", T("status.freeze.note", "Statuses with a positive score stay here for one year. Their numbers are kept for ever.")));
      if (!d.statuses.length) { root.appendChild(el("p", "bd-empty", T("status.freeze.empty", "No frozen statuses here yet."))); return; }
      var grid = el("div", "st-grid st-freeze-grid");
      d.statuses.forEach(function (x, i) {
        var b = btn("st-item st-freeze-item");
        b.appendChild(thumb(x));
        var meta = el("span", "st-item-meta");
        meta.appendChild(el("b", "st-item-name", x.author.name));
        var tag = el("span", "st-tag" + (x.round.top5 ? " st-tag-top" : ""), x.round.top5
          ? T("status.out.top5", "Top 5") + " #" + N(x.round.rank) : outcomeName(x.round.outcome));
        meta.appendChild(tag);
        meta.appendChild(el("small", "st-item-line", T("status.score", "Score {score}", { score: (x.round.score > 0 ? "+" : "") + N(x.round.score) })
          + " · " + dateOf(x.created_at)));
        b.appendChild(meta);
        b.addEventListener("click", function () { openViewer(d.statuses, i); });
        grid.appendChild(b);
      });
      root.appendChild(grid);
    }).catch(function (e) { info.textContent = e.message; });
  }

  // ---------------------------------------------------------------- Private: Status history
  function mountHistory(root, year) {
    if (!root) return;
    var url = "/api/status/history" + (year ? "?year=" + encodeURIComponent(year) : "");
    getJSON(url).then(function (d) {
      root.innerHTML = "";
      var h = el("h3");
      h.appendChild(el("span", "pv-ico", "📊"));
      h.appendChild(document.createTextNode(" " + T("status.history.title", "Status history")));
      h.appendChild(el("small", "pv-hint", " " + T("status.history.only_you", "numbers only, seen only by you")));
      root.appendChild(h);
      var top = el("div", "st-hist-top");
      if (d.years.length > 1) {
        var sel = el("select", "st-hist-year");
        sel.setAttribute("aria-label", T("status.history.year", "Year"));
        d.years.forEach(function (y) { var o = el("option", null, String(y)); o.value = y; o.selected = y === d.year; sel.appendChild(o); });
        sel.addEventListener("change", function () { mountHistory(root, sel.value); });
        top.appendChild(sel);
      } else {
        top.appendChild(el("b", "st-hist-yearlabel", String(d.year)));
      }
      top.appendChild(el("span", "st-hist-pill", T("status.history.posted", "Posted: {n}", { n: N(d.posted) })));
      top.appendChild(el("span", "st-hist-pill st-hist-qoins", T("status.history.qoins", "Qoins earned: {n}", { n: N(d.qoins) })));
      root.appendChild(top);
      var rows = d.levels.filter(function (r) { return r.reached || r.top5 || r.frozen || r.removed || r.ended || r.frozen_now; });
      if (!rows.length) {
        root.appendChild(el("p", "qm-dash-empty", T("status.history.empty", "No statuses this year yet.")));
      } else {
        var wrap = el("div", "st-hist-wrap");
        var tbl = el("table", "st-hist");
        var thead = el("tr");
        [T("status.history.level", "Level"), T("status.history.reached", "Reached"), T("status.out.top5", "Top 5"),
         T("status.history.in_freeze", "In Freeze now"), T("status.out.removed", "Removed")].forEach(function (t) { thead.appendChild(el("th", null, t)); });
        tbl.appendChild(thead);
        rows.forEach(function (r) {
          var tr = el("tr");
          tr.appendChild(el("th", null, levelName(r.level)));
          [r.reached, r.top5, r.frozen_now, r.removed + r.ended].forEach(function (n) { tr.appendChild(el("td", null, N(n))); });
          tbl.appendChild(tr);
        });
        wrap.appendChild(tbl);
        root.appendChild(wrap);
      }
      if (d.notices && d.notices.length) {
        root.appendChild(el("h4", "st-group", T("status.history.recent", "Recent results")));
        var ul = el("ul", "st-notices");
        d.notices.slice(0, 6).forEach(function (n) {
          var li = el("li", "st-notice st-notice-" + n.kind);
          li.appendChild(el("b", null, outcomeName(n.kind)));
          li.appendChild(document.createTextNode(" · " + levelName(n.level) + (n.location_name ? " " + n.location_name : "")
            + (n.score != null ? " · " + T("status.score", "Score {score}", { score: (n.score > 0 ? "+" : "") + N(n.score) }) : "")));
          li.appendChild(el("small", null, " " + dateOf(n.created_at)));
          ul.appendChild(li);
        });
        root.appendChild(ul);
      }
    }).catch(function () { root.hidden = true; });
  }

  window.QMStatus = window.QMStatus || {};
  window.QMStatus.openList = openList;
  window.QMStatus.openViewer = openViewer;
  window.QMStatus.boardButton = boardButton;
  window.QMStatus.refreshBadge = refreshBadge;
  window.QMStatus.mountFamilyRow = mountFamilyRow;
  window.QMStatus.renderFreeze = renderFreeze;
  window.QMStatus.mountHistory = mountHistory;

  document.addEventListener("DOMContentLoaded", function () {
    mountFamilyRow(document.getElementById("family-status-row"));
    mountHistory(document.getElementById("status-history-card"));
  });
})();
