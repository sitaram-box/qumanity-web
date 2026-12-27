/**
 * board.js — Collective Board (group-chat style feed of posts that are voted up from Village to Earth)
 * and the Q-Punch council popup. Global and Public tabs each get a board that follows the level tab chosen above it.
 */
(function () {
  "use strict";

  // 2026-12-02 (Collective Board layout fixes): hides the "Election sentiment" banner on
  // Global/Public country+state boards -- flip back to true to restore it unchanged.
  var ELECTION_SENTIMENT_ENABLED = false;

  // Localization (plan Step 6, board shell): T(key, English, vars) reads the current language at
  // call time; the board redraws on "qm-lang" (see the end of board()). Area "board".
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : Number(n).toLocaleString("en-IN"); }
  function levelName(level) { return level ? T("dash.level." + level, level.charAt(0).toUpperCase() + level.slice(1)) : level; }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function api(url, body) {
    var opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    return fetch(url, opt).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) { var err = new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong")); err.code = j.error_code || null; err.data = j; throw err; }
        return j;
      });
    });
  }
  function ago(iso) {
    var s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return T("board.time.just_now", "just now");
    if (s < 3600) return T("board.time.min_ago", "{n} min ago", { n: Math.floor(s / 60) });
    if (s < 86400) return T("board.time.h_ago", "{n} h ago", { n: Math.floor(s / 3600) });
    return T("board.time.d_ago", "{n} d ago", { n: Math.floor(s / 86400) });
  }
  function left(iso) {
    var s = (new Date(iso).getTime() - Date.now()) / 1000;
    if (s <= 0) return T("board.time.closing_now", "closing now");
    var d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    return d ? T("board.time.d_h_left", "{d}d {h}h left", { d: d, h: h }) : h ? T("board.time.h_m_left", "{h}h {m}m left", { h: h, m: m })
      : T("board.time.m_left", "{m}m left", { m: m });
  }
  function fmt(n) { return (n > 0 ? "+" : "") + N(n); }
  // "Oct 20 – Oct 27" (2026-10-27, Frozen Posts' missing exact timeline) -- the precise voting
  // window, alongside (not instead of) the existing relative "closed X ago" phrasing.
  function fmtDate(iso) {
    return window.QM && QM.i18n ? QM.i18n.fmtDate(iso, { month: "short", day: "numeric", year: undefined })
      : new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  // 2026-10-28 ("first impression" upgrade, empty-state problem): v.empty_prompt (board_core.py's
  // board_view()) replaces the old bare "Nothing is being voted on" string with the Founder's own
  // framing + a named call to action -- shown ABOVE the compose box, not instead of it. A real,
  // permanent welcome post also exists by this point (founder_core.seed_welcome_post(), called
  // from the same board route) under Frozen & elevated posts, same as any other council update;
  // this block is the live-tab half of the fix, independent of where that post itself sits.
  function emptyPromptBlock(prompt) {
    var box = el("div", "bd-empty-prompt");
    // The server sends English (the phone app shows it as is); the page shows the catalog's words.
    box.appendChild(el("p", "bd-empty-prompt-headline", "🌱 " + T("board.empty.headline", "This village hasn't spoken yet.")));
    box.appendChild(el("p", "bd-empty-prompt-body", T("board.empty.body", "“Every voice starts somewhere. Yours could be the first.” — The Founder")));
    box.appendChild(el("p", "bd-empty-prompt-cta", T("board.empty.cta", "Be the first to propose a change in your village")));
    return box;
  }

  // REACTION_ICON/reactionBar() (agree/disagree/read reactions on a subgroup chat message) are
  // removed along with their only caller, the in-board subgroupBubble()/renderChat() chat view
  // retired by 2026-11-25's Universal Inbox pass -- see loadSubgroups()'s own comment below.

  // ---- Q-Punch popup ----
  var qpModal = document.getElementById("qp-modal"), qpBody = document.getElementById("qp-body");
  function openQp(level) {
    qpModal.hidden = false; qpBody.innerHTML = ""; qpBody.appendChild(el("p", "qm-dash-empty", "Loading…"));
    api("/api/qpunch/" + level).then(function (d) {
      qpBody.innerHTML = "";
      qpBody.appendChild(el("p", "tb-place", d.label + " · " + d.group));
      var c = d.cycle;
      qpBody.appendChild(el("p", "qp-lead", d.level === "village"
        ? "Now: " + c.sign + " month — the " + c.sign + " leaders serve. Next month the " + "leaders of the next sign take over."
        : "Now: " + c.element + " leaders (" + c.sign + " month). Leaders of each element take the months of their signs."));
      if (d.qpunch_address) {
        var qa = d.qpunch_address, label = level.charAt(0).toUpperCase() + level.slice(1) + " Council";
        var line = !qa.reachable ? label + " (not yet reachable in this prototype) — " + qa.address
          : qa.seat_filled ? label + " — " + qa.address
          : label + " (received by the Founder until the first election) — " + qa.address;
        qpBody.appendChild(el("p", "qp-lead", line));
      }
      if (d.election) qpBody.appendChild(electionBlock(d.election, d.guide, level));
      // Q-Punch cascade (2026-11-16): a placeholder, filled in further down once the dedicated
      // cascade endpoints resolve -- appended here (not at the end) so the election block lands
      // in the same visual position the village election block occupies above.
      var cascadeHolder = el("div");
      qpBody.appendChild(cascadeHolder);
      // Upper House Sovereignty (2026-11-16): the People's Vote referendum card -- level-agnostic
      // (a People's Vote can happen at ANY level, village included, unlike the cascade election
      // above), so this is fetched and appended regardless of level.
      var peopleVoteHolder = el("div");
      qpBody.appendChild(peopleVoteHolder);
      d.seats.forEach(function (s) {
        var row = el("div", "qp-seat" + (s.filled ? " is-filled" : ""));
        row.appendChild(el("span", "qp-no", s.seat));
        var t = el("div", "qp-text");
        t.appendChild(el("b", "", s.title));
        t.appendChild(el("p", "", s.text));
        if (s.seat === 1) t.appendChild(el("small", "", "Founder · Admin"));
        if ((s.seat === 2 || s.seat === 3) && d.election) {
          var who = d.election.winners && d.election.winners[s.seat === 2 ? "male" : "female"];
          t.appendChild(el("small", "", who ? "🏆 " + who + " · term " + d.election.winners.term_start + " to " + d.election.winners.term_end
            : "Elected by " + d.election.sign + " members this month — results in week 4 (" + d.election.weeks[3].start + ")"));
        } else if (s.seat === 2 || s.seat === 3) t.appendChild(el("small", "", "Not elected yet — elections open at " + d.election_min.toLocaleString() + " residents"));
        if (s.seat === 5) {
          t.appendChild(el("div", "qp-counts", d.volunteers + " volunteer" + (d.volunteers === 1 ? "" : "s") + " · " + d.agents + " agent" + (d.agents === 1 ? "" : "s")));
          if (d.can_volunteer) {
            var f = el("form", "qp-vol"), i = el("input"); i.placeholder = "What do you do? e.g. vegetable seller"; i.maxLength = 80; i.required = true;
            var go = el("button", "sg-btn", "Register as volunteer"); go.type = "submit"; f.appendChild(i); f.appendChild(go);
            f.addEventListener("submit", function (e) { e.preventDefault(); api("/api/qpunch/volunteer", { skill: i.value }).then(function () { openQp(level); }).catch(function (er) { alert(er.message); }); });
            t.appendChild(f);
          } else if (d.is_volunteer) t.appendChild(el("small", "", "✓ You are registered as a volunteer here"));
          t.appendChild(referrerBlock(d.is_admin));
        }
        row.appendChild(t); qpBody.appendChild(row);
      });
      var pct = Math.min(100, Math.round(100 * d.residents / d.election_min));
      var prog = el("div", "qp-progress");
      prog.appendChild(el("small", "", "Council elections open at " + d.election_min.toLocaleString() + " residents · " + d.residents.toLocaleString() + " now"));
      var bar = el("div", "qp-bar"); var fill = el("i"); fill.style.width = Math.max(2, pct) + "%"; bar.appendChild(fill); prog.appendChild(bar);
      qpBody.appendChild(prog);

      var histBtn = el("button", "sg-btn", "💰 Group wallet — weekly history"); histBtn.type = "button"; histBtn.style.marginTop = "10px";
      var histBox = el("div", "qp-history"); histBox.hidden = true;
      histBtn.addEventListener("click", function () {
        histBox.hidden = !histBox.hidden;
        if (histBox.hidden || histBox.dataset.loaded) return;
        histBox.dataset.loaded = "1";
        api("/api/wallet/history/" + level + "/" + encodeURIComponent(d.group_id)).then(function (h) {
          histBox.innerHTML = "";
          histBox.appendChild(el("p", "tb-place", "Balance: " + h.balance_qoins + " Qoins"));
          if (!h.is_council) histBox.appendChild(el("p", "qm-dash-empty", "Full history is for council members; you see the last 3 months."));
          else if (h.older_weeks_hidden) histBox.appendChild(el("p", "qm-dash-empty", h.older_weeks_hidden + " older week(s) available to council members."));
          if (!h.weeks.length) histBox.appendChild(el("p", "qm-dash-empty", "No transactions yet."));
          h.weeks.forEach(function (wk) {
            var box = el("div", "wh-week");
            box.appendChild(el("b", "", wk.start + " – " + wk.end + " · " + (wk.change >= 0 ? "+" : "") + wk.change + " Qoins"));
            wk.rows.forEach(function (r) { box.appendChild(el("small", "", (r.amount >= 0 ? "+" : "") + r.amount + " · " + r.reason)); });
            histBox.appendChild(box);
          });
        }).catch(function (e) { histBox.innerHTML = ""; histBox.appendChild(el("p", "qm-dash-empty", e.message)); });
      });
      qpBody.appendChild(histBtn); qpBody.appendChild(histBox);

      peopleVoteHolder.appendChild(el("p", "qm-dash-empty", "Loading People's Vote…"));
      api("/api/people-vote/status?level=" + level + "&location_id=" + encodeURIComponent(d.group_id)).then(function (pv) {
        peopleVoteHolder.innerHTML = "";
        peopleVoteHolder.appendChild(peopleVoteBlock(pv.vote, pv.is_upper_house, level, d.group_id));
      }).catch(function (e) { peopleVoteHolder.innerHTML = ""; peopleVoteHolder.appendChild(el("p", "qm-dash-empty", e.message)); });

      // Q-Punch cascade, Phase 4 (2026-11-16): /api/qpunch/<level> above only ever populates
      // `election` for the single village pilot (see app.py's own api_qpunch()) -- every other
      // level's 8-seat element election lives behind the dedicated cascade endpoints instead.
      if (level !== "village") {
        cascadeHolder.appendChild(el("p", "qm-dash-empty", "Loading council election…"));
        Promise.all([
          api("/api/election/status?level=" + level + "&location_id=" + encodeURIComponent(d.group_id)),
          api("/api/election/candidates?level=" + level + "&location_id=" + encodeURIComponent(d.group_id)),
        ]).then(function (results) {
          cascadeHolder.innerHTML = "";
          cascadeHolder.appendChild(cascadeElectionBlock(results[0], results[1], level, d.group_id));
        }).catch(function (e) { cascadeHolder.innerHTML = ""; cascadeHolder.appendChild(el("p", "qm-dash-empty", e.message)); });
      }
    }).catch(function (e) { qpBody.innerHTML = ""; qpBody.appendChild(el("p", "qm-dash-empty", e.message)); });
  }

  // ---- Economic Engine, Member UI Task 1 (2026-11-25): the "Contact Agent" modal ----
  // One shared modal (like qp-modal above), opened from any village-level board's own
  // .bd-contact-agent button (wired per-board inside Board(), below). Always opens a Case against
  // the MEMBER'S OWN present Village -- POST /api/cases/create ignores any location the client
  // might send and reads the caller's own present_location_json server-side (app.py's
  // api_cases_create()), so this never needs to know which village's board is actually on screen.
  var contactAgentModal = document.getElementById("contact-agent-modal");
  var contactAgentForm = document.getElementById("contact-agent-form");
  var contactAgentError = document.getElementById("contact-agent-error");

  function openContactAgentModal() {
    if (!contactAgentModal) return;
    contactAgentError.hidden = true;
    contactAgentForm.reset();
    contactAgentModal.hidden = false;
    contactAgentForm.querySelector("textarea").focus();
  }

  if (contactAgentForm) {
    contactAgentForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var subject = contactAgentForm.querySelector("textarea").value.trim();
      contactAgentError.hidden = true;
      if (!subject) {
        contactAgentError.hidden = false;
        contactAgentError.textContent = "Please describe your demand or issue.";
        return;
      }
      var submitBtn = contactAgentForm.querySelector("button[type=submit]");
      submitBtn.disabled = true;
      // 2026-12-02: members no longer pick Commerce vs. Service Request themselves -- they just
      // describe their need (see the removed .ca-type-choice radios in dashboard.html) and the
      // Agent is meant to classify it on their end. case_core.py has no reclassify-after-creation
      // path or combined type yet, so every member-submitted Case is created as "service_request"
      // for now (the lower-consequence of the two -- no escrow/payment branch) until that Agent-
      // side classification is actually built.
      api("/api/cases/create", { case_type: "service_request", subject: subject })
        .then(function (c) {
          submitBtn.disabled = false;
          contactAgentModal.hidden = true;
          // Hands straight to the Home tab's Case Chat (dashboard.js) -- same bridge pattern
          // every other "open this chat" entry point in the app already uses.
          if (window.QMOpenHomeChat) window.QMOpenHomeChat("case", c.id);
        })
        .catch(function (err) {
          submitBtn.disabled = false;
          contactAgentError.hidden = false;
          contactAgentError.textContent = err.message;
        });
    });
  }

  // The monthly sign election (election_core.py) -- same card as the phone app's Q-Punch:
  // 4-week timeline, what this member should do, candidates, and the winners' 1-year term.
  function shortDate(iso) { return new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" }); }
  function electionBlock(e, g, level) {
    var box = el("div", "qp-elec qp-elec-" + (e.element || "").toLowerCase());
    var head = el("div", "qp-elec-head");
    head.appendChild(el("b", "", e.sign + " election · " + e.year));
    head.appendChild(el("small", "", "Week " + e.week + " of 4"));
    box.appendChild(head);
    var tl = el("div", "qp-elec-weeks");
    e.weeks.forEach(function (w) {
      var s = el("div", "qp-elec-week" + (w.week === e.week ? " is-now" : w.week < e.week ? " is-done" : ""));
      s.appendChild(el("b", "", w.week < e.week ? "✓" : String(w.week)));
      s.appendChild(el("span", "", w.title));
      s.appendChild(el("small", "", shortDate(w.start) + "–" + shortDate(w.end)));
      tl.appendChild(s);
    });
    box.appendChild(tl);
    var now = e.weeks.filter(function (w) { return w.week === e.week; })[0];
    if (now) box.appendChild(el("p", "qp-elec-text", now.text));
    if (g) box.appendChild(el("p", "qp-elec-guide" + (g.action ? " is-action" : ""), (g.action ? "📣 " : "ℹ️ ") + g.text));
    if (g && g.can_stand) {
      var f = el("form", "qp-vol qp-elec-form"), qs = {};
      [["reason", "Why are you standing?"], ["why_vote", "Why should members vote for you?"], ["changes", "What will you change?"]].forEach(function (q) {
        var i = el("input"); i.placeholder = q[1]; i.maxLength = 300; i.required = true; qs[q[0]] = i; f.appendChild(i);
      });
      var go = el("button", "sg-btn", "Stand as a candidate"); go.type = "submit"; f.appendChild(go);
      f.addEventListener("submit", function (ev) {
        ev.preventDefault();
        api("/api/election/nominate", { reason: qs.reason.value, why_vote: qs.why_vote.value, changes: qs.changes.value })
          .then(function () { openQp(level); }).catch(function (er) { alert(er.message); });
      });
      box.appendChild(f);
    }
    if (e.winners) {
      var w = el("div", "qp-elec-winners");
      w.appendChild(el("b", "", "New " + e.sign + " leaders"));
      if (e.winners.male) w.appendChild(el("p", "", "🏆 " + e.winners.male + " · Male Leader · " + e.winners.male_votes + " votes"));
      if (e.winners.female) w.appendChild(el("p", "", "🏆 " + e.winners.female + " · Female Leader · " + e.winners.female_votes + " votes"));
      w.appendChild(el("small", "", "Term of work: " + e.winners.term_start + " to " + e.winners.term_end + " (1 year)"));
      box.appendChild(w);
    }
    ["male", "female"].forEach(function (gender) {
      var list = e.candidates[gender] || [];
      box.appendChild(el("b", "qp-elec-sec", (gender === "male" ? "Male" : "Female") + " candidates" + (list.length ? " (" + list.length + ")" : "")));
      if (!list.length) box.appendChild(el("small", "", e.status === "nomination" ? "Candidates are coming forward this week." : "No candidates."));
      var canVote = g && g.can_vote && g.my_gender === gender && g.voted_genders.indexOf(gender) < 0;
      list.forEach(function (c) {
        var row = el("div", "qp-elec-cand" + (e.winners && e.winners[gender] === c.name ? " is-winner" : ""));
        var t = el("div", "");
        t.appendChild(el("b", "", c.name + (c.votes !== null ? " · " + c.votes + " votes" : "")));
        if (c.reason) t.appendChild(el("p", "", "“" + c.reason + "”"));
        if (c.changes) t.appendChild(el("small", "", "Plan: " + c.changes));
        row.appendChild(t);
        if (canVote) {
          var v = el("button", "sg-btn", "Vote"); v.type = "button";
          v.addEventListener("click", function () {
            if (!confirm("Vote for " + c.name + "? You can vote only once.")) return;
            api("/api/election/vote", { candidate_user_id: c.user_id, gender: gender }).then(function () { openQp(level); }).catch(function (er) { alert(er.message); });
          });
          row.appendChild(v);
        }
        box.appendChild(row);
      });
    });
    box.appendChild(el("small", "qp-elec-turnout", e.turnout + " of " + e.eligible_voters + " " + e.sign + " members have voted."));
    return box;
  }

  // ---- Q-Punch cascade, Phase 4 (2026-11-16): the Tehsil-to-Earth 8-seat (4 elements x 2
  // genders) election, replacing electionBlock()'s 12-sign shape for every level above village.
  // `status`/`candidatesData` are GET /api/election/status / /api/election/candidates's own
  // responses (election_core.cascade_status()/candidates_for_cycle_by_element()). ----
  var CASCADE_ELEMENTS = ["Fire", "Earth", "Air", "Water"];
  var CASCADE_ROTATION_LABEL = { 1: "Next quarter", 2: "Upcoming", 3: "Just finished" };

  function cascadeElectionBlock(status, candidatesData, level, locationId) {
    var box = el("div", "qp-cascade");
    var cycle = status.cycle, elig = status.eligibility, council = status.council;
    function reload() { openQp(level); }

    box.appendChild(el("p", "qp-lead",
      "Lower House: " + status.lower_house_size.toLocaleString() + " currently-serving member" + (status.lower_house_size === 1 ? "" : "s")
      + " · term length " + cycle.term_years + " years · status: " + cycle.status));

    if (council) {
      var active = council.active_element;
      var activeMembers = (council.members && council.members[active]) || {};
      var activeBox = el("div", "qp-elec qp-elec-" + (active || "").toLowerCase());
      activeBox.appendChild(el("b", "", (active || "—") + " Element leading the council"));
      activeBox.appendChild(el("p", "qp-elec-text",
        (activeMembers.male ? activeMembers.male.name : "—") + " (Male) and "
        + (activeMembers.female ? activeMembers.female.name : "—") + " (Female) are the active leaders this quarter."));
      if (council.head_user_id) {
        var headName = council.head_gender === "male"
          ? (activeMembers.male && activeMembers.male.name) : (activeMembers.female && activeMembers.female.name);
        activeBox.appendChild(el("p", "qp-elec-winners",
          council.head_gender === "male"
            ? "🏆 " + headName + " is the official Head — approved by 51%+ of the Upper House."
            : "⚡ " + headName + " holds the Head role with exceptional powers — the Male did not reach 51% Upper House approval this quarter."));
      } else if (council.approval) {
        activeBox.appendChild(el("p", "qp-elec-text",
          "Head approval voting is open until " + council.approval.approval_end + " — the Upper House is deciding whether the Male leads officially."));
      }
      box.appendChild(activeBox);

      // The other 6 members, with their rotation position relative to the active element.
      var rosterBox = el("div", "qp-cascade-roster");
      rosterBox.appendChild(el("b", "qp-elec-sec", "Full council"));
      var activeIdx = CASCADE_ELEMENTS.indexOf(active);
      CASCADE_ELEMENTS.forEach(function (element, idx) {
        if (element === active) return;
        var m = (council.members && council.members[element]) || {};
        var row = el("div", "qp-cascade-roster-row");
        row.appendChild(el("b", "", element));
        row.appendChild(el("span", "", (m.male ? m.male.name : "—") + " & " + (m.female ? m.female.name : "—")));
        var diff = activeIdx >= 0 ? (((idx - activeIdx) % 4) + 4) % 4 : null;
        row.appendChild(el("small", "", CASCADE_ROTATION_LABEL[diff] || ""));
        rosterBox.appendChild(row);
      });
      box.appendChild(rosterBox);

      // Upper House 51% Head-approval ballot -- shown only to a resident of this location who
      // hasn't already voted on it (see election_core.cascade_status()'s own is_upper_house/
      // approval fields; the server re-checks both regardless, this just avoids showing a ballot
      // the click would only fail on).
      if (council.approval && council.is_upper_house && !council.approval.already_voted) {
        var approvalBox = el("div", "qp-elec qp-elec-" + (active || "").toLowerCase());
        var maleName = activeMembers.male ? activeMembers.male.name : "the Male candidate";
        approvalBox.appendChild(el("b", "", "Approve " + maleName + " as official Head?"));
        var yes = el("button", "sg-btn", "✅ Approve"), no = el("button", "sg-btn", "❌ Reject");
        yes.type = no.type = "button";
        function sendApproval(approve) {
          api("/api/election/vote", { council_id: council.id, approve: approve }).then(reload).catch(function (er) { alert(er.message); });
        }
        yes.addEventListener("click", function () { sendApproval(true); });
        no.addEventListener("click", function () { sendApproval(false); });
        approvalBox.appendChild(yes); approvalBox.appendChild(no);
        box.appendChild(approvalBox);
      } else if (council.approval && council.approval.already_voted) {
        box.appendChild(el("p", "qp-elec-text", "✓ You've already voted on this quarter's Head approval."));
      }
    } else {
      box.appendChild(el("p", "qm-dash-empty", "No council elected yet for this " + level + " — the first election is underway."));
    }

    // Nomination -- not itemized in the Phase 4 brief, but without it a Lower House member has no
    // way at all to stand as a candidate here through the dashboard (the same form the village
    // election already shows during its own nomination week, one level down).
    if (cycle.status === "nomination") {
      if (elig.can_nominate) {
        var nf = el("form", "qp-vol qp-elec-form"), nqs = {};
        [["reason", "Why are you standing?"], ["why_vote", "Why should the Lower House vote for you?"], ["changes", "What will you change?"]].forEach(function (q) {
          var i = el("input"); i.placeholder = q[1]; i.maxLength = 300; i.required = true; nqs[q[0]] = i; nf.appendChild(i);
        });
        var nominateBtn = el("button", "sg-btn", "Stand as a candidate"); nominateBtn.type = "submit"; nf.appendChild(nominateBtn);
        nf.addEventListener("submit", function (ev) {
          ev.preventDefault();
          api("/api/election/nominate", {
            level: level, location_id: locationId,
            reason: nqs.reason.value, why_vote: nqs.why_vote.value, changes: nqs.changes.value,
          }).then(reload).catch(function (er) { alert(er.message); });
        });
        box.appendChild(nf);
      } else if (elig.already_nominated) {
        box.appendChild(el("p", "qp-elec-text", "✓ You've already submitted your candidacy for this cycle."));
      } else {
        box.appendChild(el("p", "qp-elec-text", elig.nominate_reason || "Nomination is open to this location's Lower House only."));
      }
    }

    // The Lower House's own ballot: 1 Male + 1 Female per element, 8 seats in all.
    if (cycle.status === "voting") {
      if (elig.can_vote) {
        CASCADE_ELEMENTS.forEach(function (element) {
          var sec = el("div", "qp-elec qp-elec-" + element.toLowerCase());
          sec.appendChild(el("b", "", element + " seat"));
          ["male", "female"].forEach(function (gender) {
            var list = ((candidatesData[element] || {})[gender]) || [];
            sec.appendChild(el("b", "qp-elec-sec", (gender === "male" ? "Male" : "Female") + " candidates" + (list.length ? " (" + list.length + ")" : "")));
            if (!list.length) sec.appendChild(el("small", "", "No candidates."));
            var alreadyVoted = elig.voted.some(function (v) { return v.gender === gender && v.element === element; });
            list.forEach(function (c) {
              var row = el("div", "qp-elec-cand");
              var t = el("div", "");
              t.appendChild(el("b", "", c.name));
              if (c.form_reason || c.manifest) t.appendChild(el("p", "", "“" + (c.form_reason || c.manifest) + "”"));
              if (c.form_changes) t.appendChild(el("small", "", "Plan: " + c.form_changes));
              row.appendChild(t);
              if (!alreadyVoted) {
                var v = el("button", "sg-btn", "Vote"); v.type = "button";
                v.addEventListener("click", function () {
                  if (!confirm("Vote for " + c.name + " as " + element + " " + gender + "? You can vote only once for this seat.")) return;
                  api("/api/election/vote", {
                    level: level, location_id: locationId, element: element,
                    candidate_user_id: c.user_id, gender: gender,
                  }).then(reload).catch(function (er) { alert(er.message); });
                });
                row.appendChild(v);
              }
              sec.appendChild(row);
            });
          });
          box.appendChild(sec);
        });
      } else {
        box.appendChild(el("p", "qp-elec-text", elig.vote_reason || "Voting is open to this location's Lower House only."));
      }
    }

    return box;
  }

  // ---- Upper House Sovereignty, Phase 4 (2026-11-16): the People's Vote referendum card --
  // level-agnostic (unlike cascadeElectionBlock above, a People's Vote exists at every level
  // including village). `vote` is GET /api/people-vote/status's own "vote" field (null if none
  // exists yet for this location); `isUpperHouse` is that same response's top-level flag. ----
  function peopleVoteBlock(vote, isUpperHouse, level, locationId) {
    var box = el("div", "qp-people-vote");
    function reload() { openQp(level); }

    if (vote) {
      var card = el("div", "qp-elec");
      card.appendChild(el("b", "", "📢 People's Vote: " + vote.title));
      if (vote.description) card.appendChild(el("p", "qp-elec-text", vote.description));
      if (vote.status === "open") {
        card.appendChild(el("small", "", "Voting open until " + vote.end_time + " — counts stay hidden until it closes."));
        if (isUpperHouse && !vote.already_voted) {
          var yes = el("button", "sg-btn", "✅ Yes"), no = el("button", "sg-btn", "❌ No");
          yes.type = no.type = "button";
          function cast(inFavour) {
            api("/api/people-vote/cast", { vote_id: vote.id, in_favour: inFavour }).then(reload).catch(function (er) { alert(er.message); });
          }
          yes.addEventListener("click", function () { cast(true); });
          no.addEventListener("click", function () { cast(false); });
          card.appendChild(yes); card.appendChild(no);
        } else if (vote.already_voted) {
          card.appendChild(el("small", "", "✓ You've already voted."));
        } else {
          card.appendChild(el("small", "", "Open to this location's own population only."));
        }
      } else {
        card.appendChild(el("p", "qp-elec-winners",
          (vote.status === "passed" ? "✅ PASSED" : "❌ FAILED") + " — " + vote.votes_for + " for, " + vote.votes_against + " against."
          + (vote.status === "passed" ? " Binding on the Q-Punch council." : "")));
      }
      box.appendChild(card);
    }

    // Starting a new one is only ever useful once there's no OPEN vote already -- initiate_
    // people_vote() itself also refuses a second open vote for the same location, this just
    // avoids showing a form that would only fail.
    if (!vote || vote.status !== "open") {
      var f = el("form", "qp-vol qp-elec-form"), ti = el("input"), de = el("input");
      ti.placeholder = "What should the council do? (title)"; ti.maxLength = 120; ti.required = true;
      de.placeholder = "Details (optional)"; de.maxLength = 500;
      var go = el("button", "sg-btn", "📢 Start a People's Vote"); go.type = "submit";
      f.appendChild(ti); f.appendChild(de); f.appendChild(go);
      f.addEventListener("submit", function (ev) {
        ev.preventDefault();
        api("/api/people-vote/initiate", { level: level, location_id: locationId, title: ti.value, description: de.value })
          .then(reload).catch(function (er) { alert(er.message); });
      });
      box.appendChild(f);
    }

    return box;
  }

  function referrerBlock(isAdmin) {
    var wrap = el("div", "qp-ref");
    api("/api/referrer/me").then(function (r) {
      if (r.code) {
        wrap.appendChild(el("small", "", "✓ Referral code: " + r.code.code + " · used " + r.code.uses + " time" + (r.code.uses === 1 ? "" : "s")));
      } else if (r.pending) {
        wrap.appendChild(el("small", "", "Application pending council review"));
      } else {
        var f = el("form", "qp-vol"), i = el("input"); i.placeholder = "Why do you want to be a referrer?"; i.maxLength = 300;
        var go = el("button", "sg-btn", "Apply to be a referrer"); go.type = "submit"; f.appendChild(i); f.appendChild(go);
        f.addEventListener("submit", function (e) {
          e.preventDefault();
          api("/api/referrer/apply", { note: i.value }).then(function () { wrap.innerHTML = ""; wrap.appendChild(el("small", "", "Application sent — waiting for council review")); }).catch(function (er) { alert(er.message); });
        });
        wrap.appendChild(f);
      }
      if (isAdmin) {
        api("/api/referrer/applications").then(function (a) {
          if (!a.applications.length) return;
          var box = el("div", "qp-pending");
          box.appendChild(el("small", "", a.applications.length + " referrer application" + (a.applications.length === 1 ? "" : "s") + " waiting"));
          a.applications.forEach(function (app_) {
            var row = el("div", "sg-row"); row.appendChild(el("span", "", app_.name + (app_.note ? " — " + app_.note : "")));
            var ok = el("button", "sg-btn", "Approve"), no = el("button", "sg-btn", "Decline"); ok.type = no.type = "button";
            ok.addEventListener("click", function () { api("/api/referrer/applications/" + app_.id + "/decide", { approve: true }).then(function (res) { alert("Approved — code " + res.code); openQp(level); }); });
            no.addEventListener("click", function () { api("/api/referrer/applications/" + app_.id + "/decide", { approve: false }).then(function () { openQp(level); }); });
            row.appendChild(ok); row.appendChild(no); box.appendChild(row);
          });
          wrap.appendChild(box);
        }).catch(function () {});
      }
    }).catch(function () {});
    return wrap;
  }

  // ---- one board ----
  // ---- Board translation, Step 4 (plan artifact MABLaSev3te19ppM6NNy4H, owner decisions B3, B5).
  // Stage 1 translates a card's heading line (title, author's name in the reader's script); stage
  // 2 translates the opened post. "Show translated" is remembered per post in this browser (B5).
  // The server caches every translation, so the same post costs nothing for the next reader.
  function postHeading(p) {
    if (p.title) return p.title;
    if (p.teaser) return p.teaser;
    var c = p.content || "";
    return c.length > 90 ? c.slice(0, 90) + "…" : c;
  }
  var trCache = {};
  function trKey(p) { return p.id + "|" + (p.edited_at || ""); }
  function trWanted(p) { try { return window.localStorage.getItem("qm_bd_tr_" + p.id) === "1"; } catch (e) { return false; } }
  function setTrWanted(p, on) {
    try { if (on) window.localStorage.setItem("qm_bd_tr_" + p.id, "1"); else window.localStorage.removeItem("qm_bd_tr_" + p.id); } catch (e) { /* private mode */ }
  }
  function trFetch(p, part) {
    var k = trKey(p);
    trCache[k] = trCache[k] || {};
    if (trCache[k][part]) return Promise.resolve(trCache[k][part]);
    return api("/api/board/" + p.id + "/translate", { part: part }).then(function (d) { trCache[k][part] = d; return d; });
  }
  function trErrorText(err) {
    var c = err && err.code;
    if (c === "translate.limit") return T("board.tr_limit", "You have translated many posts this hour. Please try again later.");
    if (c === "translate.paused") return T("board.tr_paused", "Translation is paused until next month.");
    return T("board.tr_unavailable", "Translation is not available right now.");
  }
  // A language's own name (हिन्दी, ಕನ್ನಡ ...); English is named in the page's language instead.
  function langNative(info) {
    if (!info) return "";
    if (info.code === "en") return T("board.lang_english", "English");
    return info.native || info.name;
  }
  // Draws the small line under a heading: the "Translate to ..." link, "Translating…", the error,
  // or "Machine translation from Hindi · Show original". run() does the work and calls done(ok).
  function trLine(box, p, run, showOriginal) {
    function link() {
      box.innerHTML = "";
      var a = el("button", "bd-tr-link", T("board.translate_link", "Translate to {lang}", { lang: langNative(p.translate_to) }));
      a.type = "button";
      a.addEventListener("click", function (e) { e.stopPropagation(); setTrWanted(p, true); go(); });
      box.appendChild(a);
    }
    function go() {
      box.innerHTML = "";
      box.appendChild(el("small", "bd-tr-busy", T("board.translating", "Translating…")));
      run().then(function () {
        box.innerHTML = "";
        box.appendChild(el("small", "bd-tr-label", T("board.machine_translation", "Machine translation from {lang}", { lang: langNative(p.lang_name) })));
        box.appendChild(document.createTextNode(" · "));
        var o = el("button", "bd-tr-link", T("board.show_original", "Show original"));
        o.type = "button";
        o.addEventListener("click", function (e) { e.stopPropagation(); setTrWanted(p, false); showOriginal(); link(); });
        box.appendChild(o);
      }).catch(function (err) {
        setTrWanted(p, false);
        showOriginal();
        link();
        box.appendChild(el("small", "bd-tr-error", trErrorText(err)));
      });
    }
    if (trWanted(p)) go(); else link();
  }
  function translateHead(p, box, apply) {
    trLine(box, p, function () { return trFetch(p, "head").then(apply); }, function () { apply(null); });
  }
  function translateRead(p, box, apply) {
    trLine(box, p, function () {
      return trFetch(p, "head").then(function (h) {
        if (p.content == null) { apply(h, null); return; }
        return trFetch(p, "body").then(function (b) { apply(h, b); });
      });
    }, function () { apply(null, null); });
  }

  function Board(root, opts) {
    // Always the viewer's OWN board. Other places are read on /explore/<Location ID> (2026-12-04,
    // Search plan step 4 removed the old pinned-location dock and /api/admin/board).
    var level = root.getAttribute("data-level");
    var titleEl = root.querySelector(".bd-title"), subEl = root.querySelector(".bd-sub"), feed = root.querySelector(".bd-feed");
    var note = root.querySelector(".bd-note");
    // LinkedIn-style compose redesign (2026-12-01): the Quill editor lives in one SHARED modal
    // (#bd-compose-modal) now, not inline in every board -- this trigger bar is all that sits in
    // the panel itself, which is what gives .bd-feed its height back to show more than one post at
    // a time. Never wired at all for a pinned/admin-dock board, since composeBar stays hidden
    // there (read-only view) and there'd be nothing to ever open.
    var composeBar = root.querySelector(".bd-compose-bar");
    var composeOpenBtn = composeBar.querySelector(".bd-compose-open");
    var composeOpenText = composeBar.querySelector(".bd-compose-open-text");
    var view = "live";                     // "live" (default) or "frozen" — each fills the whole board
    // Live / Frozen switch under the heading bar (owner 26 Dec 2026; was a button at the bottom).
    var switchBtns = Array.prototype.slice.call(root.querySelectorAll(".bd-switch-btn")), lastView = null;
    var self = {};
    var announceBanner = root.querySelector(".bd-announce-banner");
    var announceBannerText = announceBanner.querySelector(".bd-announce-banner-text");
    var announceBannerFull = announceBanner.querySelector(".bd-announce-banner-full");
    var announceRotateTimer = null, announceIndex = 0, announceItems = [];
    announceBanner.addEventListener("click", function () {
      if (!announceItems.length) return;
      var expanded = !announceBannerFull.hidden;
      announceBannerFull.hidden = expanded;
      if (!expanded) announceBannerFull.textContent = announceItems[announceIndex].body;
    });
    var qpBtn = root.querySelector(".bd-qp");
    qpBtn.addEventListener("click", function () { openQp(level); });
    // Economic Engine, Member UI Task 1 (2026-11-25): shown/hidden by render() below, by the
    // CURRENT level (v.level, not this closure's own `level` var -- the Public board's level can
    // change under the user via self.setLevel() as they drill the map down/up; see this file's
    // own module comment on that).
    var contactAgentBtn = root.querySelector(".bd-contact-agent");
    if (contactAgentBtn) contactAgentBtn.addEventListener("click", function () { openContactAgentModal(); });
    var groupsBtn = root.querySelector(".bd-groups");
    var reportBtn = root.querySelector(".bd-report-btn");
    reportBtn.addEventListener("click", function (e) { e.preventDefault(); openPostOrReportChoice(); });
    // 2026-10-27: opens the detailed Stats modal (dashboard.js) for THIS board's current
    // level/location, in place of the old scroll-to-sidebar behaviour -- `level` and `lastView`
    // are already tracked right here in this closure (lastView is set at the top of every
    // render()), so no new state or re-fetch is needed.
    var statsBtn = root.querySelector(".bd-stats");
    if (statsBtn) statsBtn.addEventListener("click", function () {
      if (lastView && window.QMOpenStatsModal) window.QMOpenStatsModal(level, lastView.group_id, lastView.group);
    });

    function section(text, small) { var h = el("div", "bd-sec", text); if (small) h.appendChild(el("small", "", small)); return h; }

    // A paid post's price is a number of Qoins (Qoin-only economy, 2026-12-22). No currency.
    function priceLine(v) {
      return v.post_price === 1 ? T("board.one_qoin", "1 Qoin") : T("board.n_qoins", "{n} Qoins", { n: N(v.post_price) });
    }

    function render(v) {
      // The place's name in the member's language (group_local, localization Step 5), English on hover.
      titleEl.textContent = v.group_local || v.group;
      titleEl.title = v.group_local ? v.group : "";
      subEl.innerHTML = "";
      subEl.appendChild(el("span", "bd-count", "\uD83D\uDC65 " + (v.members === 1 ? T("board.one_member", "1 member") : T("board.n_members", "{n} members", { n: v.members }))));
      subEl.appendChild(el("span", "bd-count", "\uD83D\uDD37 " + T("board.n_qoins", "{n} Qoins", { n: v.qoins })));
      if (ELECTION_SENTIMENT_ENABLED && (level === "country" || level === "state")) loadSentiment(level, v.group_id); else if (sentimentBox) sentimentBox.hidden = true;
      if (contactAgentBtn) contactAgentBtn.hidden = v.level !== "village";
      composeBar.hidden = !(v.can_post || v.can_pay_post);
      reportBtn.hidden = !v.can_post;
      composeOpenText.textContent = v.can_post ? T("board.share_with_village", "Share something with your village…")
        : v.can_pay_post ? T("board.write_your_post_price", "Write your post · {price}", { price: priceLine(v) }) : "";
      note.hidden = v.can_post || v.can_pay_post;
      note.textContent = T("board.posts_rise_note", "Posts are made in your Village and rise here through votes. You can read, vote and — after voting ends — comment.");
      feed.innerHTML = "";
      lastView = v;
      // 2026-10-28 (tutorial impact-framing): the one thing tutorial.js reads from outside this
      // closure -- the last board payload this panel loaded, keyed by the panel's own id ("bd-
      // public-board"/"bd-global-board") so the tour can quote a live number (or empty_prompt's
      // own CTA) without a fetch of its own. Read-only from outside; nothing here ever reads it back.
      window.QMBoardLastView = window.QMBoardLastView || {};
      window.QMBoardLastView[root.id] = v;
      var live = v.posts.filter(function (p) { return p.status === "active"; });
      var done = v.posts.filter(function (p) { return p.status !== "active"; }).sort(function (a, b) { return b.score - a.score; });
      switchBtns.forEach(function (b) {
        var on = b.getAttribute("data-bd-view") === view;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
        b.querySelector(".bd-switch-n").textContent = "(" + N(b.getAttribute("data-bd-view") === "live" ? live.length : done.length) + ")";
      });
      if (view === "live") {
        // The Live / Frozen switch above already names the list and counts it, so no section
        // line here (UI/UX pass, 26 Dec). One reminder for the whole list instead of one per card:
        // with open-before-vote on, a first vote starts by opening the post.
        if (live.some(function (p) { return p.locked_body; })) {
          feed.appendChild(el("p", "bd-feed-hint", T("board.read_then_vote", "Open the post to read it, then vote.")));
        }
        if (!live.length) {
          if (v.empty_prompt) feed.appendChild(emptyPromptBlock(v.empty_prompt));
          else feed.appendChild(el("p", "bd-empty", v.can_post ? T("board.nothing_voted_start", "Nothing is being voted on — start the conversation below.")
            : T("board.nothing_open_level", "Nothing is open for voting at this level.")));
        }
        // Newest post on top (owner 26 Dec 2026; was chat order with the newest at the bottom,
        // which left the top card half cut off). v.posts already arrives newest first.
        live.forEach(function (p) { feed.appendChild(p.post_kind === "council_update" ? bubble(p, v) : previewCard(p, v)); });
        feed.scrollTop = 0;
      } else {
        feed.appendChild(section(T("board.frozen_and_elevated", "❄️ Frozen & elevated posts"), T("board.best_scores_first", "best scores first · comments open")));
        if (!done.length) feed.appendChild(el("p", "bd-empty", T("board.no_closed_posts", "No closed posts yet.")));
        done.forEach(function (p, i) { feed.appendChild(p.post_kind === "council_update" ? bubble(p, v, i) : previewCard(p, v, i)); });
      }
      renderAnnouncements(v);
      renderReportInbox(v);
    }

    // Recognition stars (2026-10-17 - removed from this board's own UI 2026-10-27, per the
    // founder's ruling): recognition_stars rows are still written by settle() (board_core.py) --
    // that's an independent, permanent record other surfaces may still read -- this board itself
    // just no longer renders a "Recognised" block for them. The Frozen Posts section (below) is
    // the one place a positively-recognised post's own outcome shows now.

    // ---- Item 8: Announcements -- pinned banner (this panel) + right-sidebar card ----
    function showBannerItem() {
      if (!announceItems.length) { announceBanner.hidden = true; return; }
      announceBanner.hidden = false;
      announceBannerFull.hidden = true;
      var a = announceItems[announceIndex];
      announceBannerText.textContent = (a.title ? a.title + " — " : "") + a.body.slice(0, 80) + (a.body.length > 80 ? "…" : "");
    }

    function renderAnnouncements(v) {
      announceItems = v.announcements || [];
      announceIndex = 0;
      showBannerItem();
      clearInterval(announceRotateTimer);
      if (announceItems.length > 1) {
        announceRotateTimer = setInterval(function () {
          announceIndex = (announceIndex + 1) % announceItems.length;
          showBannerItem();
        }, 5000);
      }

      var sidebarPrefix = (v.level === "continent" || v.level === "country" || v.level === "earth") ? "qm-dg-stats" : "qm-dp-stats";
      var listEl = document.getElementById(sidebarPrefix + "-announce-list");
      var emptyEl = document.getElementById(sidebarPrefix + "-announce-empty");
      var viewAllBtn = document.getElementById(sidebarPrefix + "-announce-viewall");
      var newBtn = document.getElementById(sidebarPrefix + "-announce-new");
      if (!listEl) return;
      listEl.innerHTML = "";
      announceItems.slice(0, 5).forEach(function (a) {
        var li = el("li", "qm-announce-item");
        if (a.title) li.appendChild(el("b", "", a.title));
        li.appendChild(el("p", "", a.body.slice(0, 120) + (a.body.length > 120 ? "…" : "")));
        li.appendChild(el("small", "", (a.author_name || T("board.council", "Council")) + " · " + ago(a.created_at)));
        listEl.appendChild(li);
      });
      emptyEl.hidden = announceItems.length > 0;
      viewAllBtn.hidden = announceItems.length === 0;
      viewAllBtn.onclick = function () { openAnnounceViewAll(v.level, v.group_id); };
      newBtn.hidden = !v.can_publish_announcement;
      newBtn.onclick = function () { openAnnounceNew(v.level, v.group_id); };
    }

    // ---- Item 9: Report Inbox -- same sidebar, visible only to the council/admin holding
    // this exact location (reuses v.can_view_report_inbox, computed identically to
    // v.can_publish_announcement on the server; see docs/reports_design.md §2) ----
    function renderReportInbox(v) {
      var sidebarPrefix = (v.level === "continent" || v.level === "country" || v.level === "earth") ? "qm-dg-stats" : "qm-dp-stats";
      var section = document.getElementById(sidebarPrefix + "-reportinbox-section");
      if (!section) return;
      section.hidden = !v.can_view_report_inbox;
      if (!v.can_view_report_inbox) return;
      var listEl = document.getElementById(sidebarPrefix + "-reportinbox-list");
      var emptyEl = document.getElementById(sidebarPrefix + "-reportinbox-empty");
      api("/api/reports/inbox?location_level=" + v.level + "&location_id=" + encodeURIComponent(v.group_id)).then(function (d) {
        listEl.innerHTML = "";
        emptyEl.hidden = d.reports.length > 0;
        d.reports.forEach(function (r) {
          var li = el("li", "qm-announce-item");
          li.style.cursor = "pointer";
          li.appendChild(el("p", "", r.body_preview));
          li.appendChild(el("small", "", (r.author_name || T("board.citizen", "Citizen")) + " · " + T("board.sla", "SLA {left}", { left: left(r.sla_deadline) })));
          li.addEventListener("click", function () { openReportDetail(r.id); });
          listEl.appendChild(li);
        });
      }).catch(function () {});
    }

    var sentimentBox = el("div", "bd-sentiment"); sentimentBox.hidden = true;
    function loadSentiment(lvl, groupId) {
      if (!groupId) { sentimentBox.hidden = true; return; }
      api("/api/election-sentiment/" + lvl + "/" + encodeURIComponent(groupId)).then(function (s) {
        sentimentBox.hidden = false; sentimentBox.innerHTML = "";
        if (!s.visible) {
          sentimentBox.appendChild(el("b", "", T("board.sentiment_hidden", "📊 Election sentiment is not shown yet — {reason}", { reason: s.reason })));
        } else {
          sentimentBox.appendChild(el("b", "", T("board.sentiment_based_on", "📊 {label} sentiment · based on {n} responses", { label: s.label, n: s.total_responses })));
          s.parties.forEach(function (p) {
            var row = el("div", "bd-sentiment-row");
            row.appendChild(el("span", "", p.label));
            var bar = el("div", "bd-sentiment-bar"), fill = el("i"); fill.style.width = p.pct + "%"; bar.appendChild(fill);
            row.appendChild(bar); row.appendChild(el("b", "", p.pct + "%"));
            sentimentBox.appendChild(row);
          });
        }
        if (!sentimentBox.parentNode) root.querySelector(".bd-head").insertAdjacentElement("afterend", sentimentBox);
      }).catch(function () { sentimentBox.hidden = true; });
    }

    // post_kind badge text (2026-10-17) -- exact strings per the four combinations; 'member'
    // posts get no badge at all (function returns null, caller skips appending anything).
    function postBadge(p) {
      if (p.post_kind === "council_update") return T("board.badge_council_update", "Council Update");
      if (p.post_kind === "test") return p.is_demo_post ? T("board.badge_demo_test", "Demo · Test") : T("board.badge_admin_test", "Admin · Test");
      return null;
    }

    // The frozen test record (design doc Section 3/8): only ever rendered once a test post has
    // actually settled (p.test_record is only present on the payload for frozen/elevated test
    // posts -- board_core.py never attaches it to an active one). "Frozen" uses voting_end as the
    // settle moment, since there is no separate frozen_at column -- settle() runs lazily (any
    // board read, plus the weekly cron), usually very soon after voting_end, but not pinned to
    // the exact instant; this is an approximation, not a precise timestamp.
    function testRecordBlock(tr) {
      var box = el("div", "bd-test-record");
      box.appendChild(el("div", "bd-test-record-row", T("board.test.voting_window", "Voting window: {start} → {end}", { start: ago(tr.voting_start), end: ago(tr.voting_end) })));
      box.appendChild(el("div", "bd-test-record-row", T("board.test.final_score", "Final score {score}", { score: fmt(tr.final_score) })));
      box.appendChild(el("div", "bd-test-record-row", tr.reward_inr != null
        ? T("board.test.reward_not_credited", "Reward: {inr} Qoins (test — not credited)", { inr: tr.reward_inr })
        : T("board.test.no_reward", "No reward earned")));
      box.appendChild(el("div", "bd-test-record-row", T("board.test.voted_by_demo", "Voted by {n} demo users for testing purposes", { n: tr.demo_voter_count })));
      box.appendChild(el("div", "bd-test-record-row", T("board.test.frozen_ago", "Frozen {when}", { when: ago(tr.voting_end) })));
      return box;
    }

    // The real, credited equivalent of testRecordBlock() above (2026-10-27, Frozen Posts'
    // missing data) -- only ever present (p.reward) for an ordinary member post that actually
    // earned Qoins when its own voting window closed; see board_core.py's board_view().
    function rewardBlock(p) {
      var box = el("div", "bd-test-record");
      box.appendChild(el("div", "bd-test-record-row",
        T("board.voted_range", "Voted {start} – {end}", { start: fmtDate(p.created_at), end: fmtDate(p.voting_end) })));
      box.appendChild(el("div", "bd-test-record-row",
        p.reward.qoins === 1 ? T("board.reward_one", "Reward: 1 Qoin") : T("board.reward_many", "Reward: {n} Qoins", { n: N(p.reward.qoins) })));
      return box;
    }

    function bubble(p, v) {
      // Council updates only (2026-12-01, Collective Board overhaul) -- a council update is
      // never a proposal, so it keeps rendering full-inline here; every other post now goes
      // through previewCard()/openReadModal() below instead, feed-preview + full-read-modal.
      var b = el("article", "bd-post is-" + p.status);
      var head = el("div", "bd-post-head");
      if (window.QMAvatar) head.appendChild(window.QMAvatar.render({ name: p.author, gender: p.author_gender, profile_picture_url: p.author_profile_picture_url }, 28));
      head.appendChild(el("b", "", p.author));
      var badge = postBadge(p);
      if (badge) head.appendChild(el("span", "bd-badge bd-badge-" + p.post_kind, badge));
      head.appendChild(el("small", "", ago(p.created_at)));
      b.appendChild(head);
      b.appendChild(el("p", "bd-text", p.content));
      // No vote buttons, no score/countdown line -- thumbs up/down + counts instead, via the
      // existing generic reaction route (scope="board_post"); clicking the already-selected one
      // clears the reaction (same toggle behaviour as reactions_core.set_reaction's own
      // None-clears contract).
      var reactBar = el("div", "bd-reactions");
      [["agree", "👍"], ["disagree", "👎"]].forEach(function (x) {
        var count = (p.reactions && p.reactions[x[0]]) || 0;
        var mine = p.reactions && p.reactions.mine === x[0];
        var btn = el("button", "bd-react" + (mine ? " is-on" : ""), x[1] + " " + count);
        btn.type = "button";
        btn.addEventListener("click", function () {
          api("/api/reactions/board_post/" + p.id, { reaction: mine ? null : x[0] }).then(load).catch(function (e) { alert(e.message); });
        });
        reactBar.appendChild(btn);
      });
      b.appendChild(reactBar);
      return b;
    }

    // ---- Feed preview card (2026-12-01, Collective Board overhaul) -- title, author, Public ID,
    // timestamp and voting time-left only; NEVER the full body. Opens the shared full-read modal
    // (openReadModal, below) on click, which is where the actual content/votes/comments/edit live.
    function previewCard(p, v, rank) {
      var b = el("article", "bd-preview" + (p.mine ? " is-mine" : "") + " is-" + p.status);
      if (rank === 0 && p.score > 0) b.appendChild(el("span", "bd-crown", "🏆"));
      var head = el("div", "bd-preview-head");
      if (window.QMAvatar) head.appendChild(window.QMAvatar.render({ name: p.author, gender: p.author_gender, profile_picture_url: p.author_profile_picture_url }, 32));
      var who = el("div", "bd-preview-who");
      var whoName = el("b", "", p.author);
      who.appendChild(whoName);
      if (p.author_public_id) who.appendChild(el("small", "bd-preview-pid", T("board.id_prefix", "ID") + " " + p.author_public_id.replace(/(\d{4})(?=\d)/g, "$1 ")));
      head.appendChild(who);
      head.appendChild(el("small", "bd-preview-time", ago(p.created_at)));
      b.appendChild(head);
      var badge = postBadge(p);
      if (badge) b.appendChild(el("span", "bd-badge bd-badge-" + p.post_kind, badge));
      var titleEl = el("h4", "bd-preview-title", postHeading(p));
      b.appendChild(titleEl);
      var status = p.status === "active" ? "🗳️ " + left(p.voting_end)
        : p.elevated_to ? "⬆️ " + T("board.elevated_to", "Elevated to {level}", { level: levelName(p.elevated_to) })
        : "❄️ " + T("board.frozen_closed", "Frozen · closed {when}", { when: ago(p.voting_end) });
      var statusLine = el("div", "bd-preview-status");
      statusLine.appendChild(el("span", "", status));
      statusLine.appendChild(el("span", "", (p.status === "active" ? T("board.score", "Score") : T("board.final_score", "Final score")) + " " + fmt(p.score)));
      b.appendChild(statusLine);
      // Support / Neutral / Oppose on the card (dashboard v2 mockup). The server's rules still
      // decide: can_vote is false for the author, a member under 18 and a closed post. With the
      // open-before-vote rule on (locked_body), a first vote needs the post read, so the buttons
      // open it and the member votes there; a vote already cast can be changed from the card.
      if (p.status === "active" && p.can_vote) {
        var vrow = el("div", "bd-card-votes");
        [[1, "+1", "board.support", "Support"], [0, "0", "board.neutral", "Neutral"], [-1, "−1", "board.oppose", "Oppose"]].forEach(function (x) {
          var vb = el("button", "bd-card-vote" + (p.my_vote === x[0] ? " is-on" : ""));
          vb.type = "button";
          vb.setAttribute("aria-pressed", p.my_vote === x[0] ? "true" : "false");
          // Small round button with only the number (owner 26 Dec); the word stays for screen
          // readers and as the hover tip.
          vb.setAttribute("aria-label", x[1] + " " + T(x[2], x[3]));
          vb.title = T(x[2], x[3]);
          vb.appendChild(el("span", "bd-card-vote-mark", x[1]));
          vb.addEventListener("click", function (e) {
            e.stopPropagation();
            if (p.locked_body) { openReadModal(p, v); return; }
            vb.disabled = true;
            api("/api/board/vote", { post_id: p.id, value: x[0] }).then(function () { Lock.voted(p.id); })
              .catch(function (er) { vb.disabled = false; alert(er.message); });
          });
          vrow.appendChild(vb);
        });
        var vbar = el("div", "bd-bar bd-card-bar"), vfill = el("i");
        vfill.style.width = Math.max(0, Math.min(100, Math.round(100 * p.score / (p.threshold || 1)))) + "%";
        vbar.appendChild(vfill); vrow.appendChild(vbar);
        b.appendChild(vrow);
      }
      if (p.edited_at) b.appendChild(el("small", "bd-preview-edited", T("board.edited", "edited")));
      // Stage 1 (board translation Step 4): heading line in the reader's mother tongue.
      if (p.translate_to) {
        var tr = el("div", "bd-tr bd-tr-card");
        b.appendChild(tr);
        translateHead(p, tr, function (d) {
          if (d) { titleEl.textContent = d.title; whoName.textContent = d.author; }
          else { titleEl.textContent = postHeading(p); whoName.textContent = p.author; }
        });
      }
      b.addEventListener("click", function () { openReadModal(p, v); });
      return b;
    }

    // ---- Full-read modal (2026-12-01, Collective Board overhaul) -- everything bubble() used to
    // render inline for a votable post now lives here instead: full formatted body, vote buttons,
    // score bar, test/reward record, comments, and (when the payload says so) Edit/Delete. One
    // shared modal in the page (#bd-read-modal) -- action buttons are wired with .onclick (not
    // addEventListener) so re-opening a DIFFERENT post, possibly from a different Board instance
    // (bd-global vs bd-public), replaces the previous handlers instead of stacking duplicates.
    var readModal = document.getElementById("bd-read-modal");
    var readAuthorEl = document.getElementById("bd-read-author");
    var readMetaEl = document.getElementById("bd-read-meta");
    var readTitleEl = document.getElementById("bd-read-title");
    var readBodyEl = document.getElementById("bd-read-body");
    var readVotingEl = document.getElementById("bd-read-voting");
    var readActionsEl = document.getElementById("bd-read-actions");
    var readEditBtn = document.getElementById("bd-read-edit-btn");
    var readDeleteBtn = document.getElementById("bd-read-delete-btn");
    var readEditBox = document.getElementById("bd-read-edit");
    var readEditTitleInput = document.getElementById("bd-read-edit-title");
    var readSaveBtn = document.getElementById("bd-read-save-btn");
    var readCancelBtn = document.getElementById("bd-read-cancel-btn");
    var readCommentsEl = document.getElementById("bd-read-comments");
    var readTrEl = document.getElementById("bd-read-tr");
    var readEditor = null; // one lazily-created Quill instance, reused across every post this modal ever opens

    function renderReadView(p) {
      readEditBox.hidden = true;
      readBodyEl.hidden = false;
      readActionsEl.hidden = !(p.can_edit || p.can_delete);
      readEditBtn.hidden = !p.can_edit;
      readDeleteBtn.hidden = !p.can_delete;
      readAuthorEl.innerHTML = "";
      if (window.QMAvatar) readAuthorEl.appendChild(window.QMAvatar.render({ name: p.author, gender: p.author_gender, profile_picture_url: p.author_profile_picture_url }, 36));
      var who = el("div");
      var readWhoName = el("b", "", p.author);
      who.appendChild(readWhoName);
      if (p.author_public_id) who.appendChild(el("div", "bd-preview-pid", T("board.id_prefix", "ID") + " " + p.author_public_id.replace(/(\d{4})(?=\d)/g, "$1 ")));
      readAuthorEl.appendChild(who);
      // Report / Block (P0-2): on anyone else's post. Blocking closes the post and reloads the
      // board, which then leaves that member's posts out.
      if (!p.mine && window.QMSafety) readAuthorEl.appendChild(window.QMSafety.button({
        kind: "board_post", target_id: p.id, user_id: p.author_id, name: p.author,
        onBlocked: function () { closeReadModal(); load(); }
      }));
      readMetaEl.textContent = ago(p.created_at) + (p.edited_at ? " · " + T("board.edited_ago", "edited {when}", { when: ago(p.edited_at) }) : "");
      readTitleEl.textContent = p.title || "";
      readTitleEl.hidden = !p.title;
      readBodyEl.innerHTML = "";
      readBodyEl.appendChild(window.qmRenderBlockFormattedText(p.content || ""));
      // Stage 2 (board translation Step 4): heading and body in the reader's mother tongue.
      readTrEl.innerHTML = "";
      readTrEl.hidden = !p.translate_to;
      if (p.translate_to) translateRead(p, readTrEl, function (head, body) {
        readTitleEl.textContent = head ? head.title : (p.title || "");
        readTitleEl.hidden = !(head ? head.title : p.title);
        readWhoName.textContent = head ? head.author : p.author;
        readBodyEl.innerHTML = "";
        readBodyEl.appendChild(window.qmRenderBlockFormattedText(body ? body.content : (p.content || "")));
      });
      readVotingEl.innerHTML = "";
      if (p.origin) readVotingEl.appendChild(el("div", "bd-origin", "⬆️ " + T("board.escalated_from", "Escalated from {from} to {to} · final score {score}", { from: levelName(p.origin.from_level), to: levelName(p.origin.to_level), score: fmt(p.origin.score) })));
      var meta = el("div", "bd-meta");
      var status = p.status === "active" ? "🗳️ " + T("board.voting_left", "Voting · {left}", { left: left(p.voting_end) })
        : p.elevated_to ? "⬆️ " + T("board.elevated_to", "Elevated to {level}", { level: levelName(p.elevated_to) })
        : "❄️ " + T("board.frozen_voting_closed", "Frozen · voting closed {when}", { when: ago(p.voting_end) });
      meta.appendChild(el("span", "bd-status", status));
      meta.appendChild(el("span", "bd-score", (p.status === "active" ? T("board.score", "Score") : T("board.final_score", "Final score")) + " " + fmt(p.score)));
      readVotingEl.appendChild(meta);
      var bar = el("div", "bd-bar"), fill = el("i"); fill.style.width = Math.max(0, Math.min(100, Math.round(100 * p.score / p.threshold))) + "%";
      bar.appendChild(fill); readVotingEl.appendChild(bar);
      if (p.test_record) readVotingEl.appendChild(testRecordBlock(p.test_record));
      else if (p.reward) readVotingEl.appendChild(rewardBlock(p));
      else if (p.status !== "active") readVotingEl.appendChild(el("div", "bd-meta-timeline", T("board.voted_range", "Voted {start} – {end}", { start: fmtDate(p.created_at), end: fmtDate(p.voting_end) })));
      if (p.can_vote) {
        var votes = el("div", "bd-votes");
        // Same words as the card and the vote popup: +1 Support, 0 Neutral, −1 Oppose.
        [[1, "+1 " + T("board.support", "Support")], [0, "0 " + T("board.neutral", "Neutral")], [-1, "−1 " + T("board.oppose", "Oppose")]].forEach(function (x) {
          var btn = el("button", "bd-vote" + (p.my_vote === x[0] ? " is-on" : ""), x[1]); btn.type = "button";
          btn.addEventListener("click", function () {
            api("/api/board/vote", { post_id: p.id, value: x[0] }).then(function () { Lock.voted(p.id); load(); }).catch(function (e) { alert(e.message); });
          });
          votes.appendChild(btn);
        });
        readVotingEl.appendChild(votes);
      } else if (p.status === "active" && p.mine) {
        // Clarifies why no vote buttons show here -- can_vote already (correctly, unchanged)
        // excludes the post's own author; this just makes that visible instead of silent, since a
        // blank space where the vote buttons would be reads as broken rather than as a rule.
        readVotingEl.appendChild(el("p", "bd-note", T("board.no_self_vote", "You can't vote on your own post.")));
      }
      readCommentsEl.innerHTML = "";
      // Comments open only once voting has ended and the post is frozen (status 'freeze') --
      // the same rule board_core.add_comment() enforces. Elevated posts keep their old comments.
      if (p.status !== "active" && (p.status === "freeze" || p.comments.length)) {
        var cm = el("div", "bd-comments");
        cm.appendChild(el("small", "", p.comments.length ? (p.comments.length === 1 ? T("board.comments_one", "1 comment") : T("board.comments_many", "{n} comments", { n: N(p.comments.length) })) : T("board.no_comments", "No comments yet")));
        p.comments.forEach(function (c) {
          var r = el("div", "bd-comment");
          if (window.QMAvatar) r.appendChild(window.QMAvatar.render({ name: c.who, gender: c.gender, profile_picture_url: c.profile_picture_url }, 22));
          r.appendChild(el("b", "", c.who)); r.appendChild(el("span", "", " " + c.text));
          if (!c.mine && window.QMSafety) r.appendChild(window.QMSafety.button({
            kind: "board_comment", target_id: c.id, user_id: c.user_id, name: c.who,
            onBlocked: function () { closeReadModal(); load(); }
          }));
          cm.appendChild(r);
        });
        var f = el("form", "bd-cform"), i = el("input");
        f.hidden = p.status !== "freeze"; i.type = "text"; i.maxLength = 500; i.placeholder = T("board.comment_placeholder", "Write a comment…"); i.required = true;
        var go = el("button", "", T("board.send", "Send")); go.type = "submit"; f.appendChild(i); f.appendChild(go);
        f.addEventListener("submit", function (e) {
          e.preventDefault();
          api("/api/board/comment", { post_id: p.id, text: i.value }).then(function () { closeReadModal(); load(); }).catch(function (er) { alert(er.message); });
        });
        cm.appendChild(f); readCommentsEl.appendChild(cm);
      }
    }

    // Opening is a server call (board translation Step 3): POST /api/board/<id>/open returns the
    // body and sets the voting lock when this member still has to vote. 409 board.vote_pending
    // means another post is waiting for their vote: the vote popup for THAT post comes up, and
    // this one opens after the vote.
    function openReadModal(p) {
      return api("/api/board/" + p.id + "/open", {}).then(function (d) {
        var full = {};
        Object.keys(p).forEach(function (k) { full[k] = p[k]; });
        full.title = d.post.title; full.content = d.post.content; full.my_vote = d.post.my_vote; full.level = d.post.level;
        showReadModal(full, d.locked);
      }).catch(function (err) {
        if (err.code === "board.vote_pending") { Lock.askVote(err.data.pending, { board: self, post: p }); return; }
        alert(err.message);
      });
    }
    function showReadModal(p, locked) {
      renderReadView(p);
      readModal.hidden = false;
      Lock.opened(p, locked, self);
      readEditBtn.onclick = function () {
        readBodyEl.hidden = true;
        readActionsEl.hidden = true;
        readEditBox.hidden = false;
        readEditTitleInput.value = p.title || "";
        if (!readEditor) readEditor = window.QMBoardEditor.create(document.getElementById("bd-read-edit-editor"), { placeholder: T("board.edit_placeholder", "Edit your post…") });
        readEditor.setMarkup(p.content);
      };
      readCancelBtn.onclick = function () { renderReadView(p); };
      readSaveBtn.onclick = function () {
        if (!readEditor || readEditor.isEmpty()) { alert(T("board.write_something", "Write something to post")); return; }
        api("/api/board/" + p.id + "/edit", { title: readEditTitleInput.value, content: readEditor.getMarkup() })
          .then(function () { closeReadModal(); load(); })
          .catch(function (e) { alert(e.message); });
      };
      readDeleteBtn.onclick = function () {
        if (!window.confirm(T("board.delete_confirm", "Delete this post? This cannot be undone."))) return;
        api("/api/board/" + p.id + "/delete", {}).then(function () { closeReadModal(); load(); }).catch(function (e) { alert(e.message); });
      };
    }
    function closeReadModal() { Lock.close(); }

    // ---- Compose modal (2026-12-01, LinkedIn-style redesign) -- shared across every board on the
    // page, same .onsubmit-reassignment pattern as the read-modal's edit/delete buttons above, so
    // opening it from a DIFFERENT board (bd-global vs bd-public) replaces the previous submit
    // target instead of stacking handlers. Never opened at all for a pinned/admin-dock board
    // (composeOpenBtn only exists behind composeBar, which stays hidden there). -->
    var composeModal = document.getElementById("bd-compose-modal");
    var composeModalTitle = document.getElementById("bd-compose-title");
    var composeForm = document.getElementById("bd-compose-form");
    var composeTitleInput = document.getElementById("bd-compose-title-input");
    var composeTestToggleBox = document.getElementById("bd-compose-test-toggle");
    var composeTestCheckbox = document.getElementById("bd-compose-test-checkbox");
    var composeSubmitBtn = document.getElementById("bd-compose-submit-btn");
    var composeEditor = null; // one lazily-created Quill instance, reused for every board's compose modal

    // ---- "Written in: Hindi · change" (board translation plan Step 2, owner decision B4). The
    // server reads the language from the script (POST /api/board/detect-language, the same rule
    // create_post() uses), 600 ms after the author stops typing. Choosing from the list makes it
    // the author's choice: it is sent as lang_code and typing no longer changes it. Nothing chosen
    // means no lang_code is sent and the server detects it again when the post arrives.
    var langChip = document.getElementById("bd-compose-lang");
    var langNameEl = document.getElementById("bd-compose-lang-name");
    var langChangeBtn = document.getElementById("bd-compose-lang-change");
    var langSelect = document.getElementById("bd-compose-lang-select");
    var langState = { chosen: null, detected: null, choices: [], timer: null, seq: 0 };
    function langLabel(info) { return !info ? "" : (info.native && info.native !== info.name ? info.name + " · " + info.native : info.name); }
    function showLang() {
      var code = langState.chosen || langState.detected;
      var info = langState.choices.filter(function (c) { return c.code === code; })[0];
      langChip.hidden = !info;
      langNameEl.textContent = langLabel(info);
    }
    function fillLangSelect() {
      langSelect.innerHTML = "";
      langState.choices.forEach(function (c) {
        var o = el("option", "", langLabel(c)); o.value = c.code;
        if (c.code === (langState.chosen || langState.detected)) o.selected = true;
        langSelect.appendChild(o);
      });
    }
    function detectLangSoon() {
      if (langState.chosen) return;
      clearTimeout(langState.timer);
      langState.timer = setTimeout(function () {
        var seq = ++langState.seq;
        api("/api/board/detect-language", { title: composeTitleInput.value, content: composeEditor ? composeEditor.getMarkup() : "" })
          .then(function (d) {
            if (seq !== langState.seq || langState.chosen) return;   // an older answer, or the author has chosen
            langState.choices = d.choices || [];
            langState.detected = d.lang_code;
            showLang();
          }).catch(function () {});
      }, 600);
    }
    function resetLang() {
      clearTimeout(langState.timer);
      langState.seq++;
      langState.chosen = null; langState.detected = null;
      langChip.hidden = true; showChangeLink(true);
    }
    function showChangeLink(on) {
      // The "·" before "change" goes with it, so the open list never trails a lone dot.
      langChangeBtn.hidden = !on;
      langChangeBtn.previousElementSibling.hidden = !on;
      langSelect.hidden = on;
    }
    if (langChip) {
      langChangeBtn.addEventListener("click", function () {
        fillLangSelect();
        showChangeLink(false);
        langSelect.focus();
      });
      langSelect.addEventListener("change", function () {
        langState.chosen = langSelect.value;
        showChangeLink(true);
        showLang();
      });
      composeTitleInput.addEventListener("input", detectLangSoon);
    }

    function openComposeModal(v, lvl, reload) {
      composeModalTitle.textContent = v.can_post ? T("board.compose.share_title", "Share something with your village") : T("board.compose.write_title", "Write your post");
      composeTitleInput.value = "";
      if (!composeEditor) {
        composeEditor = window.QMBoardEditor.create(document.getElementById("bd-compose-editor"), { placeholder: T("board.compose.placeholder", "Write your post…") });
        if (langChip) composeEditor.quill.on("text-change", detectLangSoon);
      } else composeEditor.clear();
      if (langChip) resetLang();
      composeTestToggleBox.hidden = !v.is_admin;
      composeTestCheckbox.checked = false;
      composeSubmitBtn.textContent = v.can_post ? T("board.compose.post", "Post") : T("board.compose.post", "Post") + " · " + priceLine(v);
      composeModal.hidden = false;
      composeForm.onsubmit = function (e) {
        e.preventDefault();
        if (composeEditor.isEmpty()) { alert(T("board.write_something", "Write something to post")); return; }
        if (v.can_pay_post && !window.confirm(T("board.compose.wallet_confirm", "{price} — from your wallet. Continue?", { price: priceLine(v) }))) return;
        var postBody = { title: composeTitleInput.value, content: composeEditor.getMarkup(), level: lvl };
        if (langState.chosen) postBody.lang_code = langState.chosen;
        if (composeTestCheckbox.checked) postBody.is_test = true;
        api("/api/board/post", postBody).then(function () { composeModal.hidden = true; reload(); }).catch(function (er) { alert(er.message); });
      };
    }

    // renderChat()/subgroupBubble() (the in-board village-group chat view this panel used to
    // switch into, via self.setChat()) are removed as of 2026-11-25's Universal Inbox pass -- a
    // Governance Channel's conversation now opens on the dashboard's Home tab instead (see
    // loadSubgroups()'s own "Open chat" button, below in this file), so this board() instance
    // only ever renders the location's own Collective Board now, never a subgroup's chat.

    function load() {
      return api("/api/board/" + level).then(render).catch(function (e) {
        titleEl.textContent = T("board.title", "Collective Board"); subEl.textContent = ""; feed.innerHTML = ""; feed.appendChild(el("p", "bd-empty", e.message)); composeBar.hidden = true;
      });
    }
    composeOpenBtn.addEventListener("click", function () { if (lastView) openComposeModal(lastView, level, load); });
    // UI/UX Phase 2 (owner 27 Dec 2026): the deep ocean Send button beside "Report a concern"
    // opens the same compose window as the bar.
    var sendBtn = composeBar.querySelector(".bd-send-btn");
    if (sendBtn) sendBtn.addEventListener("click", function () { if (lastView) openComposeModal(lastView, level, load); });
    switchBtns.forEach(function (b) {
      b.addEventListener("click", function () {
        var want = b.getAttribute("data-bd-view");
        if (want === view) return;
        view = want; if (lastView) render(lastView);
        if (view === "frozen") feed.scrollTop = 0;
      });
    });
    // Live language switch: redraw this board's feed from the cached view (no refetch).
    document.addEventListener("qm-lang", function () { if (lastView) render(lastView); });
    self.setLevel = function (l) { view = "live"; level = l; root.setAttribute("data-level", l); return load(); };
    self.load = load;
    self.openPost = openReadModal;
    // The post with this id from the last board this instance drew, or null.
    self.findPost = function (id) {
      return lastView ? lastView.posts.filter(function (q) { return q.id === id; })[0] || null : null;
    };
    return self;
  }

  // ---- Item 8: shared "+ New Announcement" / "View all" modals (one pair, reused by
  // whichever panel's sidebar card opened them -- the target location travels with the call) ----
  var announceNewModal = document.getElementById("announce-new-modal");
  var announceNewForm = document.getElementById("announce-new-form");
  var announceNewError = document.getElementById("announce-new-error");
  var announceNewTarget = null; // {level, groupId}
  if (announceNewModal) {
    announceNewForm.addEventListener("submit", function (e) {
      e.preventDefault();
      announceNewError.hidden = true;
      if (!announceNewTarget) return;
      api("/api/announcements", {
        location_id: announceNewTarget.groupId, location_level: announceNewTarget.level,
        title: document.getElementById("announce-new-title-input").value.trim(),
        body: document.getElementById("announce-new-body").value.trim(),
        image_url: document.getElementById("announce-new-image").value.trim(),
      }).then(function () {
        announceNewForm.reset();
        announceNewModal.hidden = true;
        boardInstances.forEach(function (inst) { inst.load(); });
      }).catch(function (er) { announceNewError.textContent = er.message; announceNewError.hidden = false; });
    });
  }
  function openAnnounceNew(level, groupId) {
    announceNewTarget = { level: level, groupId: groupId };
    announceNewError.hidden = true;
    announceNewForm.reset();
    announceNewModal.hidden = false;
  }

  var announceViewAllModal = document.getElementById("announce-viewall-modal");
  function openAnnounceViewAll(level, groupId) {
    var listEl = document.getElementById("announce-viewall-list"), emptyEl = document.getElementById("announce-viewall-empty");
    listEl.innerHTML = ""; emptyEl.hidden = true;
    announceViewAllModal.hidden = false;
    api("/api/announcements/" + level + "/" + encodeURIComponent(groupId) + "?limit=20").then(function (d) {
      emptyEl.hidden = d.announcements.length > 0;
      d.announcements.forEach(function (a) {
        var li = el("li", "qm-announce-item");
        if (a.title) li.appendChild(el("b", "", a.title));
        li.appendChild(el("p", "", a.body));
        li.appendChild(el("small", "", (a.author_name || T("board.council", "Council")) + " · " + ago(a.created_at)));
        listEl.appendChild(li);
      });
    }).catch(function () { emptyEl.hidden = false; emptyEl.textContent = T("board.announce_load_failed", "Could not load announcements right now."); });
  }

  // ---- Item 9: Citizen Report (FIR) -- choice popup, submit modal, shared detail/reply modal ----
  var postOrReportModal = document.getElementById("post-or-report-modal");
  if (postOrReportModal) {
    document.getElementById("choose-make-post").addEventListener("click", function () { postOrReportModal.hidden = true; });
    document.getElementById("choose-submit-report").addEventListener("click", function () { postOrReportModal.hidden = true; openReportSubmit(); });
  }
  function openPostOrReportChoice() { postOrReportModal.hidden = false; }

  var reportNewModal = document.getElementById("report-new-modal");
  var reportNewForm = document.getElementById("report-new-form");
  var reportNewError = document.getElementById("report-new-error");
  var reportNewSuccess = document.getElementById("report-new-success");
  function openReportSubmit() {
    reportNewForm.hidden = false; reportNewError.hidden = true; reportNewSuccess.hidden = true;
    reportNewForm.reset();
    reportNewModal.hidden = false;
  }
  if (reportNewForm) {
    reportNewForm.addEventListener("submit", function (e) {
      e.preventDefault();
      reportNewError.hidden = true;
      api("/api/reports", {
        body: document.getElementById("report-new-body").value.trim(),
        anonymous: document.getElementById("report-new-anonymous").checked,
      }).then(function () {
        reportNewForm.hidden = true;
        reportNewSuccess.hidden = false;
      }).catch(function (er) { reportNewError.textContent = er.message; reportNewError.hidden = false; });
    });
  }

  var reportDetailModal = document.getElementById("report-detail-modal");
  var reportDetailMeta = document.getElementById("report-detail-meta");
  var reportDetailBody = document.getElementById("report-detail-body");
  var reportDetailTimeline = document.getElementById("report-detail-timeline");
  var reportDetailReply = document.getElementById("report-detail-reply");
  var reportReplyForm = document.getElementById("report-reply-form");
  var reportReplyType = document.getElementById("report-reply-type");
  var reportReplyDeadlineField = document.getElementById("report-reply-deadline-field");
  var reportReplyError = document.getElementById("report-reply-error");
  var reportEscalateBtn = document.getElementById("report-escalate-btn");
  var currentReportId = null;

  function openReportDetail(reportId) {
    currentReportId = reportId;
    reportDetailModal.hidden = false;
    reportDetailMeta.textContent = T("board.loading", "Loading…");
    reportDetailBody.textContent = "";
    reportDetailTimeline.innerHTML = "";
    reportDetailReply.hidden = true;
    api("/api/reports/" + reportId).then(renderReportDetail).catch(function (er) {
      reportDetailMeta.textContent = T("board.report.load_failed", "Could not load this report: {error}", { error: er.message });
    });
  }

  function renderReportDetail(d) {
    reportDetailMeta.textContent = (d.anonymous ? T("board.report.anonymous", "Anonymous Citizen") : d.author_name) + " · " + d.status + " · " + T("board.report.holder", "holder: {level}", { level: levelName(d.current_holder_level) }) + " · " + T("board.report.sla", "SLA {left}", { left: left(d.sla_deadline) });
    reportDetailBody.textContent = d.body;
    reportDetailTimeline.innerHTML = "";
    d.updates.forEach(function (u) {
      var li = el("li", "qm-report-update");
      li.appendChild(el("b", "", u.update_type + (u.author_name ? " — " + u.author_name : "")));
      if (u.message) li.appendChild(el("p", "", u.message));
      li.appendChild(el("small", "", ago(u.created_at)));
      reportDetailTimeline.appendChild(li);
    });
    reportDetailReply.hidden = !d.is_holder;
    reportEscalateBtn.hidden = !d.is_holder || d.current_holder_level === "earth" || d.status === "resolved" || d.status === "denied";
  }

  if (reportReplyType) {
    reportReplyType.addEventListener("change", function () {
      reportReplyDeadlineField.hidden = reportReplyType.value !== "needs_time";
    });
    reportReplyForm.addEventListener("submit", function (e) {
      e.preventDefault();
      reportReplyError.hidden = true;
      var type = reportReplyType.value;
      var newDeadline = document.getElementById("report-reply-deadline").value;
      if (type === "needs_time" && !newDeadline) {
        reportReplyError.textContent = T("board.report.choose_deadline", "Please choose a new deadline"); reportReplyError.hidden = false; return;
      }
      api("/api/reports/" + currentReportId + "/update", {
        update_type: type, message: document.getElementById("report-reply-message").value.trim(),
        new_deadline: type === "needs_time" ? newDeadline : undefined,
      }).then(function () {
        reportReplyForm.reset(); reportReplyDeadlineField.hidden = true;
        openReportDetail(currentReportId);
      }).catch(function (er) { reportReplyError.textContent = er.message; reportReplyError.hidden = false; });
    });
    reportEscalateBtn.addEventListener("click", function () {
      api("/api/reports/" + currentReportId + "/escalate", {}).then(function () { openReportDetail(currentReportId); })
        .catch(function (er) { reportReplyError.textContent = er.message; reportReplyError.hidden = false; });
    });
  }
  window.qmOpenReportDetail = openReportDetail;

  var boardInstances = [];
  // ---- The voting lock on the page (board translation Step 4; owner decisions B6, B9, B10).
  // A post this member still has to vote on cannot be closed: ×, Escape, Back, the backdrop and
  // opening another post all bring up the +1 / 0 / −1 popup. "–" minimises it to the floating bar,
  // which comes back after a refresh or on another device (GET /api/board/pending). The server
  // holds the lock (board_lock_core); this only shows it.
  var Lock = (function () {
    var modal = document.getElementById("bd-read-modal");
    var popup = document.getElementById("bd-vote-popup");
    if (!modal || !popup) {
      return { opened: function () {}, close: function () { if (modal) modal.hidden = true; }, voted: function () { if (modal) modal.hidden = true; },
               askVote: function () {}, refresh: function () {} };
    }
    var minBtn = document.getElementById("bd-read-min");
    var vpPost = document.getElementById("bd-vp-post"), vpErr = document.getElementById("bd-vp-error"), vpBack = document.getElementById("bd-vp-back");
    var vpButtons = Array.prototype.slice.call(popup.querySelectorAll("[data-vote]"));
    var bar = document.getElementById("bd-pending-bar"), barMsg = document.getElementById("bd-pending-msg"), barTitle = document.getElementById("bd-pending-title");
    var barOpen = document.getElementById("bd-pending-open"), barDismiss = document.getElementById("bd-pending-dismiss");
    var cur = null;        // {post, locked, board}: the post open in the read modal
    var popupFor = null;   // the post the popup asks about: {post_id, title, teaser, level}
    var next = null;       // {board, post}: the post the member tried to open instead
    var waiting = null;    // the bar's post (pending payload), or null
    var released = null;   // the bar's one-time "voting closed before you voted" notice
    var pushed = false, afterPop = null;

    function heading(x) { return x ? (x.title || x.teaser || "") : ""; }
    function asPending(p) {
      // The heading the member is reading: the translated one when they chose it for this post.
      var tr = trWanted(p) && trCache[trKey(p)] && trCache[trKey(p)].head;
      var title = tr ? tr.title : p.title;
      return { post_id: p.id, title: title, teaser: title ? null : postHeading(p), level: p.level || null };
    }

    function drawBar() {
      barDismiss.hidden = true; barOpen.hidden = false;
      if (waiting && !(cur && cur.post.id === waiting.post_id)) {
        barMsg.textContent = T("board.waiting_one", "1 post is waiting for your vote");
        barTitle.textContent = heading(waiting);
        bar.hidden = false;
      } else if (released) {
        var why = released.reason === "gone" ? T("board.released_gone", "This post was removed before you voted.")
          : released.reason === "moved" ? T("board.released_moved", "You moved away from this place, so this post no longer needs your vote.")
          : T("board.released_closed", "Voting closed on this post before you voted.");
        barMsg.textContent = why;
        barTitle.textContent = released.title || "";
        barOpen.hidden = true; barDismiss.hidden = false;
        bar.hidden = false;
      } else {
        bar.hidden = true;
      }
      document.body.classList.toggle("has-bd-pending", !bar.hidden);
    }

    function pushEntry() { if (!pushed) { history.pushState({ bdRead: true }, ""); pushed = true; } }
    // Close the read modal for real (no vote needed, or the vote is in). then() runs once the
    // history entry the modal added is gone, so a following open can add its own.
    function close(then) {
      modal.hidden = true;
      cur = null;
      minBtn.hidden = true;
      drawBar();
      if (pushed) { pushed = false; afterPop = then || function () {}; history.back(); }
      else if (then) then();
    }
    function requestClose() {
      if (cur && cur.locked) askVote(asPending(cur.post), null);
      else close();
    }
    function askVote(target, nextOpen) {
      popupFor = target;
      next = nextOpen;
      vpPost.textContent = heading(target);
      vpPost.hidden = !vpPost.textContent;
      if (target && trWanted({ id: target.post_id })) {
        trFetch({ id: target.post_id }, "head").then(function (h) { if (popupFor === target) vpPost.textContent = h.title; }).catch(function () {});
      }
      vpErr.hidden = true;
      vpButtons.forEach(function (b) { b.disabled = false; });
      popup.hidden = false;
      vpButtons[0].focus();
    }
    function backToReading() {
      var target = popupFor;
      popup.hidden = true;
      popupFor = null;
      next = null;
      if (!(cur && target && cur.post.id === target.post_id) && target) reopen(target);
    }
    function vote(value) {
      if (!popupFor) return;
      var id = popupFor.post_id;
      vpButtons.forEach(function (b) { b.disabled = true; });
      api("/api/board/vote", { post_id: id, value: value }).then(function () {
        popup.hidden = true;
        popupFor = null;
        voted(id);
      }).catch(function (err) {
        vpButtons.forEach(function (b) { b.disabled = false; });
        vpErr.textContent = err.message;
        vpErr.hidden = false;
      });
    }
    // The vote is in (from the popup or the modal's own buttons): release, close, redraw boards,
    // then open the post the member had tried to open, if any.
    function voted(id) {
      if (waiting && waiting.post_id === id) waiting = null;
      var then = next; next = null;
      var reload = function () {
        boardInstances.forEach(function (inst) { inst.load(); });
        if (then) then.board.openPost(then.post);
      };
      if (cur && cur.post.id === id) { cur.locked = false; close(reload); }
      else { drawBar(); reload(); }
    }
    function opened(p, locked, board) {
      cur = { post: p, locked: !!locked, board: board };
      minBtn.hidden = !locked;
      if (locked) { waiting = asPending(p); released = null; }
      drawBar();
      pushEntry();
    }
    function minimize() {
      if (!cur || !cur.locked) return;
      var p = cur.post;
      waiting = asPending(p);
      api("/api/board/" + p.id + "/minimize", {}).catch(function () { /* the lock stands either way */ });
      cur.locked = false;
      close();
    }
    // Open a pending post again: from a board already showing it, else from its board's list.
    function reopen(target) {
      for (var i = 0; i < boardInstances.length; i++) {
        var p = boardInstances[i].findPost(target.post_id);
        if (p) { boardInstances[i].openPost(p); return; }
      }
      if (!target.level || !boardInstances.length) return;
      api("/api/board/" + target.level).then(function (v) {
        var p = v.posts.filter(function (q) { return q.id === target.post_id; })[0];
        if (p) boardInstances[0].openPost(p);
      }).catch(function (err) { alert(err.message); });
    }
    function refresh() {
      api("/api/board/pending").then(function (d) {
        waiting = d.pending;
        released = d.released;
        drawBar();
        // Read in translation before the refresh: show the bar's heading translated too (the
        // server has it cached, so this costs nothing).
        var w = waiting;
        if (w && trWanted({ id: w.post_id })) {
          trFetch({ id: w.post_id }, "head").then(function (h) {
            if (waiting === w) { w.title = h.title; w.teaser = null; drawBar(); }
          }).catch(function () {});
        }
      }).catch(function () { /* the bar simply stays hidden */ });
    }

    // × / backdrop: in the capture phase, before dash_extras.js's page-wide modal closer.
    document.addEventListener("click", function (e) {
      if (modal.hidden || !modal.contains(e.target)) return;
      var closer = e.target.closest ? e.target.closest("[data-close]") : null;
      if (e.target === modal || (closer && modal.contains(closer))) {
        e.stopPropagation();
        e.preventDefault();
        requestClose();
      }
    }, true);
    window.addEventListener("keydown", function (e) {
      if (!popup.hidden) {
        var k = e.key;
        if (k === "Escape") { e.stopPropagation(); e.preventDefault(); backToReading(); }
        else if (k === "+" || k === "=" || k === "1") { e.preventDefault(); vote(1); }
        else if (k === "0") { e.preventDefault(); vote(0); }
        else if (k === "-" || k === "−" || k === "_") { e.preventDefault(); vote(-1); }
        else if (k === "Tab") {
          // keep focus inside the popup (alertdialog)
          var f = vpButtons.concat([vpBack]), at = f.indexOf(document.activeElement);
          e.preventDefault();
          f[(at + (e.shiftKey ? f.length - 1 : 1)) % f.length].focus();
        }
        return;
      }
      if (e.key === "Escape" && !modal.hidden) { e.stopPropagation(); e.preventDefault(); requestClose(); }
    }, true);
    // Back: the open post added a history entry; Back on a locked post asks for the vote and
    // puts the entry back, so Back never leaves the post.
    window.addEventListener("popstate", function () {
      if (afterPop) { var f = afterPop; afterPop = null; f(); return; }
      if (!pushed) return;
      pushed = false;
      if (modal.hidden) return;
      if (cur && cur.locked) { pushEntry(); askVote(asPending(cur.post), null); }
      else close();
    });
    vpButtons.forEach(function (b) { b.addEventListener("click", function () { vote(parseInt(b.getAttribute("data-vote"), 10)); }); });
    vpBack.addEventListener("click", backToReading);
    minBtn.addEventListener("click", minimize);
    barOpen.addEventListener("click", function () { if (waiting) reopen(waiting); });
    barDismiss.addEventListener("click", function () { released = null; drawBar(); });
    document.addEventListener("qm-lang", drawBar);

    return { opened: opened, close: close, voted: voted, askVote: askVote, refresh: refresh };
  })();

  var boards = [["bd-global", "global-root-tabs", "qm-dash-global"], ["bd-public", "public-root-tabs", "qm-dash-public"]];
  boards.forEach(function (cfg) {
    var root = document.getElementById(cfg[0] + "-board"); if (!root) return;
    var b = Board(root), tabs = document.getElementById(cfg[1]), panel = document.getElementById(cfg[2]);
    boardInstances.push(b);
    var CHILD = { earth: "continent", continent: "country", country: "zone", zone: "state", state: "district", district: "tehsil", tehsil: "village" };
    var CHILD_EN = { continent: "Continents", country: "Countries", zone: "Zones", state: "States", district: "Districts", tehsil: "Tehsils", village: "Villages" };
    var heading = document.getElementById(cfg[0] === "bd-public" ? "public-places-h" : "global-places-h"), tree = panel.querySelector(".qm-explorer-tree");
    var sgBox = document.getElementById("subgroups-box");
    function applyLevel(l) {
      var village = l === "village";
      if (heading) { heading.textContent = CHILD[l] ? T("search.levels." + CHILD[l], CHILD_EN[CHILD[l]]) : ""; heading.hidden = village; }
      tree.hidden = village;
      Array.prototype.forEach.call(panel.querySelectorAll(".qm-explorer-note"), function (n) { n.hidden = village; });
      if (sgBox && cfg[0] === "bd-public") sgBox.hidden = !village;
      // "Groups" reads oddly once you're below the village (societies/RWAs are the only real
      // "groups" below that level) -- Village keeps "Local Areas" (places within the village);
      // Tehsil and up (Tehsil/District/State/Zone/Country/Continent/Earth) reads "Sub-Groups"
      // (the places one level down, nested inside this one). Same button/drawer, label only.
      var groupsLabel = village ? T("dash.chat.local_areas", "Local Areas") : T("board.sub_groups", "Sub-Groups");
      var groupsBtnLabel = root.querySelector(".bd-groups-label");
      if (groupsBtnLabel) groupsBtnLabel.textContent = groupsLabel;
      var drGroupsLabel = panel.querySelector(".dr-groups-label");
      if (drGroupsLabel) drGroupsLabel.textContent = groupsLabel;
    }
    applyLevel(root.getAttribute("data-level"));
    document.addEventListener("qm-lang", function () { applyLevel(root.getAttribute("data-level")); });
    if (tabs) tabs.addEventListener("click", function (e) {
      var t = e.target.closest("[data-root]"); if (t && !t.disabled) { applyLevel(t.getAttribute("data-root")); b.setLevel(t.getAttribute("data-root")); }
    });
    document.querySelector('.qm-dash-tab[data-tab="' + cfg[2].replace("qm-dash-", "") + '"]').addEventListener("click", function () { b.load(); });

    // left drawer: places tree + (public) village groups
    var drawer = panel.querySelector(".dr"), back = panel.querySelector(".dr-backdrop");
    function setDrawer(open) { drawer.classList.toggle("is-open", open); back.hidden = !open; if (open && cfg[0] === "bd-public") loadSubgroups(); }
    root.querySelector(".bd-groups").addEventListener("click", function () { setDrawer(!drawer.classList.contains("is-open")); });
    // .bd-stats is now wired inside Board(root) itself, right after .bd-qp above -- opens the
    // detailed Stats modal instead of scrolling to the sidebar (2026-10-27).
    panel.querySelector(".dr-close").addEventListener("click", function () { setDrawer(false); });
    back.addEventListener("click", function () { setDrawer(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") setDrawer(false); });

    if (cfg[0] !== "bd-public") return;
    var box = document.getElementById("subgroups-box"), list = document.getElementById("subgroups-list"), empty = document.getElementById("subgroups-empty");
    var createForm = document.getElementById("subgroup-create");
    function loadSubgroups() {
      api("/api/subgroups").then(function (d) {
        box.hidden = root.getAttribute("data-level") !== "village"; list.innerHTML = ""; empty.hidden = d.groups.length > 0; createForm.hidden = !d.is_admin;
        d.groups.forEach(function (g) {
          var li = el("li", "sg-item"), row = el("div", "sg-row"), left_ = el("div");
          left_.appendChild(el("b", "", g.name)); left_.appendChild(el("small", "", (g.members === 1 ? T("board.members_one", "1 member") : T("board.members_many", "{n} members", { n: N(g.members) })) + (g.description ? " · " + g.description : "")));
          row.appendChild(left_);
          var btn = el("button", "sg-btn"); btn.type = "button";
          // Universal Inbox pass (2026-11-25): "Open chat" now goes straight to the dashboard's
          // Home tab instead of swapping this board's own feed for the channel's -- see board()'s
          // own comment above. The name is passed through as a fallback title for the one real
          // edge case that needs it: an admin opening a channel they hold no approved
          // subgroup_members row in, which chat_core.list_my_conversations() won't have listed.
          if (g.my_status === "approved" || d.is_admin) { btn.textContent = T("board.sg.open_chat", "Open chat"); btn.addEventListener("click", function () { setDrawer(false); window.QMOpenHomeChat("sub", g.id, g.name); }); }
          else if (g.my_status === "pending") { btn.textContent = T("board.sg.requested", "Requested"); btn.disabled = true; }
          else { btn.textContent = T("board.sg.ask_to_join", "Ask to join"); btn.addEventListener("click", function () { api("/api/subgroups/" + g.id + "/join", {}).then(loadSubgroups).catch(function (e) { alert(e.message); }); }); }
          row.appendChild(btn); li.appendChild(row);
          (g.pending || []).forEach(function (p) {
            var pr = el("div", "sg-pending"), r = el("div", "sg-row"); r.appendChild(el("span", "", T("board.sg.wants_to_join", "{name} wants to join", { name: p.name })));
            var ok = el("button", "sg-btn", T("dash.access.approve", "Approve")), no = el("button", "sg-btn", T("board.decline", "Decline")); ok.type = no.type = "button";
            ok.addEventListener("click", function () { api("/api/subgroups/" + g.id + "/decide", { user_id: p.user_id, approve: true }).then(loadSubgroups); });
            no.addEventListener("click", function () { api("/api/subgroups/" + g.id + "/decide", { user_id: p.user_id, approve: false }).then(loadSubgroups); });
            r.appendChild(ok); r.appendChild(no); pr.appendChild(r); li.appendChild(pr);
          });
          list.appendChild(li);
        });
      }).catch(function () {});
    }
    createForm.addEventListener("submit", function (e) {
      e.preventDefault();
      api("/api/subgroups", { name: document.getElementById("subgroup-name").value, admin_label: document.getElementById("subgroup-admin-label").value }).then(function () { document.getElementById("subgroup-name").value = ""; document.getElementById("subgroup-admin-label").value = ""; loadSubgroups(); }).catch(function (er) { alert(er.message); });
    });
  });

  // The floating bar: a post left open and unvoted before this page loaded (refresh, sign-out,
  // another device) or a one-time "voting closed before you voted" notice.
  Lock.refresh();

  // ---- Stats drawer ribbon (2026-12-02, Collective Board layout fixes): replaces the old
  // in-flow "Show/Hide Stats" button + grid-collapsing .stats-collapsed class with a slim fixed
  // tab at the right edge (.qm-stats-ribbon, see dashboard.css) that slides .qm-stats-col in/out
  // as an overlay -- collapsed by default for every location, independent of any Board instance,
  // so wired once here rather than inside Board() above.
  Array.prototype.forEach.call(document.querySelectorAll("[data-stats-ribbon]"), function (btn) {
    var col = btn.closest(".qm-dash-3col").querySelector(".qm-stats-col");
    btn.addEventListener("click", function () { col.classList.toggle("is-open"); });
    // 2026-12-02: clicking anywhere outside the open drawer (a post, empty space, the board
    // header, ...) closes it -- a plain document click listener rather than a dimmed
    // .dr-backdrop-style overlay, since the click still needs to reach and act on whatever was
    // actually clicked (e.g. opening a post), not just be swallowed by the drawer closing.
    document.addEventListener("click", function (e) {
      if (col.classList.contains("is-open") && !col.contains(e.target) && !btn.contains(e.target)) {
        col.classList.remove("is-open");
      }
    });
  });

  // ---- removed posts, kept in the author's Private timeline ----
  // UI/UX Phase 2 (owner 27 Dec 2026): each one has Delete. The first press asks "Delete for
  // good?" on the same button; the second deletes it. It leaves the member's list at once; the
  // server keeps it sealed for 180 days (IT Rules 2021) and then wipes it.
  var rl = document.getElementById("removed-list");
  function removedCount(n) {
    var c = document.getElementById("pv-removed-count");
    if (c) { c.textContent = n ? fmt(n) : ""; c.hidden = !n; }
    var empty = document.getElementById("removed-empty");
    if (empty) empty.hidden = n > 0;
  }
  if (rl) api("/api/board/removed").then(function (d) {
    var card = document.getElementById("removed-card");
    if (card) card.hidden = false;
    removedCount(d.posts.length);
    d.posts.forEach(function (p) {
      var li = el("li"); li.appendChild(el("b", "", p.level + " · " + p.group + " · score " + fmt(p.score))); li.appendChild(el("span", "", p.content));
      var del = el("button", "qm-btn qm-btn-ghost bd-removed-del", T("dash.removed.delete", "Delete"));
      del.type = "button";
      var armed = false;
      del.addEventListener("click", function () {
        if (!armed) {
          armed = true; del.textContent = T("dash.removed.delete_confirm", "Delete for good?"); del.classList.add("is-armed");
          setTimeout(function () { if (armed && document.body.contains(del)) { armed = false; del.textContent = T("dash.removed.delete", "Delete"); del.classList.remove("is-armed"); } }, 5000);
          return;
        }
        del.disabled = true;
        api("/api/board/" + p.id + "/discard", {}).then(function () {
          li.remove(); removedCount(rl.children.length);
        }).catch(function (e) { del.disabled = false; armed = false; del.textContent = T("dash.removed.delete", "Delete"); del.classList.remove("is-armed"); alertLine(li, e.message); });
      });
      li.appendChild(del);
      rl.appendChild(li);
    });
  }).catch(function () {});
  function alertLine(li, msg) { var m = li.querySelector(".bd-removed-err") || li.appendChild(el("small", "bd-removed-err")); m.textContent = msg; m.setAttribute("role", "alert"); }
})();
