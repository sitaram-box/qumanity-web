/**
 * board_qpunch.js — the Q-Punch council sheet opened by a Collective Board's "Q-Punch" button,
 * redesigned 28 Dec 2026 (owner: make the Statistics and Q-Punch contents comfortable to view).
 * Moved out of board.js, where it was one long English-only scroll.
 *
 * One sheet, four tabs:
 *   Council       how close the group is to its election, the council address, the five seats
 *                 (volunteer and referrer sign-up sit behind buttons on seat 5).
 *   Election      village: the monthly sign election (4 weeks, what this member should do,
 *                 candidates, winners). Tehsil to Earth: the 8-seat element council.
 *   People's Vote the open referendum, or a button to start one.
 *   Wallet        the group wallet's weekly history (drawn by board_stats.js).
 *
 * Same endpoints and the same actions as before: /api/qpunch/<level>, /api/qpunch/volunteer,
 * /api/election/{status,candidates,nominate,vote}, /api/people-vote/{status,initiate,cast},
 * /api/referrer/{me,apply,applications}, /api/wallet/history. The server still sends English
 * (the phone app's own screens read the same answer); every word here comes from area "board"
 * (board.qp.*), and the server's English is shown only for reasons it alone knows.
 */
(function () {
  "use strict";

  var sheet = document.getElementById("qp-modal");
  if (!sheet) return;

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : Number(n).toLocaleString("en-IN"); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function $(id) { return document.getElementById(id); }
  function api(url, body) {
    var opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    return fetch(url, opt).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.message || j.error || T("dash.js.something_went_wrong", "Something went wrong"));
        return j;
      });
    });
  }
  function levelName(level) { return T("dash.level." + level, level.charAt(0).toUpperCase() + level.slice(1)); }
  function signName(s) { return s ? T("zodiac.sign." + String(s).toLowerCase(), s) : ""; }
  function elementName(e) { return e ? T("zodiac.element." + String(e).toLowerCase(), e) : ""; }
  function shortDate(iso) {
    var day = String(iso).slice(0, 10);
    if (window.QM && QM.i18n && QM.i18n.fmtDate) return QM.i18n.fmtDate(day, { month: "short", year: undefined });
    var d = new Date(day + "T00:00:00");
    return isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  }

  var ELEMENTS = ["Fire", "Earth", "Air", "Water"];
  var ELEMENT_COLOURS = { Fire: "#D2582A", Earth: "#C9A227", Air: "#A8D08D", Water: "#3D7FD1" };

  function card(cls, title, sub) {
    var c = el("section", "bsh-card" + (cls ? " " + cls : ""));
    if (title) {
      var h = el("div", "bsh-card-head");
      h.appendChild(el("h3", "bsh-card-title", title));
      if (sub) h.appendChild(sub instanceof Node ? sub : el("span", "bsh-card-sub", sub));
      c.appendChild(h);
    }
    return c;
  }
  function note(text, cls) { return el("p", "bsh-note" + (cls ? " " + cls : ""), text); }
  function btn(text, cls) { var b = el("button", "bsh-btn" + (cls ? " " + cls : ""), text); b.type = "button"; return b; }
  function errorLine() { var p = el("p", "bsh-error"); p.hidden = true; p.setAttribute("role", "alert"); return p; }
  function fail(line) { return function (er) { line.textContent = er.message; line.hidden = false; }; }
  // A short form that opens from a button: [{name, label, max, optional}], submit text, onSubmit(values) -> Promise.
  function expander(openText, fields, submitText, onSubmit) {
    var wrap = el("div", "bqp-exp");
    var opener = btn(openText, "is-ghost");
    var form = el("form", "bqp-form"); form.hidden = true;
    var inputs = {};
    fields.forEach(function (f) {
      var lab = el("label", "bqp-field");
      lab.appendChild(el("span", "", f.label));
      var i = el(f.long ? "textarea" : "input"); i.maxLength = f.max || 300; i.required = !f.optional; if (f.long) i.rows = 3;
      inputs[f.name] = i; lab.appendChild(i); form.appendChild(lab);
    });
    var row = el("div", "bqp-form-row");
    var go = el("button", "bsh-btn", submitText); go.type = "submit";
    var cancel = btn(T("board.qp.cancel", "Cancel"), "is-ghost");
    row.appendChild(go); row.appendChild(cancel); form.appendChild(row);
    var err = errorLine(); form.appendChild(err);
    opener.addEventListener("click", function () { form.hidden = false; opener.hidden = true; var first = form.querySelector("input,textarea"); if (first) first.focus(); });
    cancel.addEventListener("click", function () { form.hidden = true; opener.hidden = false; err.hidden = true; });
    form.addEventListener("submit", function (e) {
      e.preventDefault(); err.hidden = true; go.disabled = true;
      var vals = {}; Object.keys(inputs).forEach(function (k) { vals[k] = inputs[k].value.trim(); });
      onSubmit(vals).catch(fail(err)).then(function () { go.disabled = false; });
    });
    wrap.appendChild(opener); wrap.appendChild(form);
    return wrap;
  }
  function progress(value, max) {
    var b = el("span", "bst-bar"), f = el("i");
    f.style.width = Math.max(2, Math.min(100, 100 * value / (max || 1))) + "%";
    b.appendChild(f); return b;
  }

  var level = null, d = null, loaded = {}, placeName = null;
  var tabs = Array.prototype.slice.call(sheet.querySelectorAll(".bsh-tab"));
  function showTab(name, focus) {
    tabs.forEach(function (t) {
      var on = t.getAttribute("data-tab") === name;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute("aria-controls")).hidden = !on;
      if (on && focus) t.focus();
    });
    $("bqp-body").scrollTop = 0;
    if (d) lazy(name);
  }
  tabs.forEach(function (t, i) {
    t.addEventListener("click", function () { showTab(t.getAttribute("data-tab")); });
    t.addEventListener("keydown", function (e) {
      var k = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (document.dir === "rtl") k = -k;
      if (!k) return;
      e.preventDefault();
      showTab(tabs[(i + k + tabs.length) % tabs.length].getAttribute("data-tab"), true);
    });
  });
  function currentTab() { var t = tabs.filter(function (x) { return x.getAttribute("aria-selected") === "true"; })[0]; return t ? t.getAttribute("data-tab") : "council"; }

  // ---- header ----
  function drawHead() {
    $("bqp-kicker").textContent = T("board.qp.kicker", "Q-Punch council") + " · " + levelName(level);
    $("bqp-title").textContent = placeName || (d ? d.group : T("board.st.loading", "Loading…"));
    var words = { council: T("board.qp.tab_council", "Council"), election: T("board.qp.tab_election", "Election"),
      vote: T("board.qp.tab_vote", "People's Vote"), wallet: T("board.qp.tab_wallet", "Wallet") };
    tabs.forEach(function (t) { t.textContent = words[t.getAttribute("data-tab")] || t.getAttribute("data-en"); });
    var now = $("bqp-now");
    now.textContent = "";
    if (!d) return;
    var c = d.cycle || {};
    now.appendChild(el("span", "bqp-now-dot"));
    now.appendChild(el("span", "", d.level === "village"
      ? T("board.qp.now_village", "{sign} month: the {sign} leaders serve", { sign: signName(c.sign) })
      : T("board.qp.now_group", "{element} leaders serve ({sign} month)", { element: elementName(c.element), sign: signName(c.sign) })));
  }

  // ---- Council tab ----
  function seatText(s) {
    var village = d.level === "village", c = d.cycle || {};
    var lead = village ? signName(c.sign) : elementName(c.element);
    switch (s.seat) {
      case 1: return [T("board.qp.seat1_title", "Founder"), T("board.qp.seat1_text", "Guides and protects every group, from the village to the whole Earth. The Founder's own identity is kept private.")];
      case 2: return [T("board.qp.seat2_title", "{lead} Male Leader", { lead: lead }), village
        ? T("board.qp.seat2_text_village", "In the {sign} month, the man elected by {sign} members leads the village. He serves for this month, then steps aside. Next year he may stand again, or stand for the council above.", { sign: lead })
        : T("board.qp.seat2_text_group", "In a {element} month, the man elected for {element} leads this group. He serves for this month, then steps aside. Next year he may stand again, or stand for the council above.", { element: lead })];
      case 3: return [T("board.qp.seat3_title", "{lead} Female Leader", { lead: lead }), village
        ? T("board.qp.seat3_text_village", "The woman elected by {sign} members leads alongside him for the same month. Voters first read each candidate's record, conduct and promises.", { sign: lead })
        : T("board.qp.seat3_text_group", "The woman elected for {element} leads alongside him for the same month. Voters first read each candidate's record, conduct and promises.", { element: lead })];
      case 4: return [T("board.qp.seat4_title", "Managers"), T("board.qp.seat4_text", "A team the council hires to run every service of this group. This one seat can hold many managers.")];
      case 5: return [T("board.qp.seat5_title", "Agents and Volunteers"), (village
        ? T("board.qp.seat5_text_vol", "Volunteers are local people who serve and earn: vegetable sellers, skilled workers, people looking for work. Anyone can register.") + " " : "")
        + T("board.qp.seat5_text_agent", "Agents are hired for professional work: they act on requests, give permissions and settle people's matters directly.")];
    }
    return [s.title, s.text];
  }

  // Village elections (owner rule, 28 Dec 2026): every village starts by itself in the zodiac month
  // it reaches {min} real members, then holds one every month. Only the Founder can pause one.
  function villageState() { return (d && d.election_state) || null; }
  function villageStateText(st) {
    var v = { min: N(st.min), n: N(st.members) };
    switch (st.state) {
      case "running": return T("board.qp.state_running", "Council elections run here every zodiac month, by themselves.");
      case "starting": return T("board.qp.state_starting", "This village has reached {min} real members. Its first council election begins on {date}.", { min: v.min, date: shortDate(st.first_nomination_start) });
      case "paused": return T("board.qp.state_paused", "The Founder has paused this village's council elections.");
      case "demo": return T("board.qp.state_demo", "This is a demo election: only demo accounts take part. Real elections start by themselves when {min} real members live here ({n} now).", v);
    }
    return T("board.qp.state_waiting", "Council elections start by themselves in the zodiac month this village reaches {min} real members ({n} now).", v);
  }
  function villageChip(st) {
    if (st.state === "running") return [true, T("board.qp.open", "Open")];
    if (st.state === "paused") return [false, T("board.qp.paused", "Paused")];
    if (st.state === "demo") return [false, T("board.qp.demo", "Demo")];
    return [false, T("board.qp.not_yet", "Not yet")];
  }

  function drawCouncil() {
    var box = $("bqp-council-main");
    box.innerHTML = "";
    if (!d) return;
    var vst = villageState();
    var chip = vst ? villageChip(vst) : [d.election_open, d.election_open ? T("board.qp.open", "Open") : T("board.qp.not_yet", "Not yet")];
    var prog = card("bqp-progress", T("board.qp.elections_title", "Council election"),
      el("span", "bst-chip" + (chip[0] ? " is-on" : ""), chip[1]));
    var line = el("p", "bst-road-line");
    line.appendChild(el("b", "", N(d.residents)));
    line.appendChild(document.createTextNode(" " + T("board.qp.of_residents", "of {min} residents", { min: N(d.election_min) })));
    prog.appendChild(line);
    prog.appendChild(progress(d.residents, d.election_min));
    prog.appendChild(note(vst ? villageStateText(vst) : d.election_open
      ? T("board.qp.elections_open_note", "Enough people live here: the council is chosen by election.")
      : T("board.qp.elections_note", "The council election opens when {min} people live here.", { min: N(d.election_min) })));
    box.appendChild(prog);

    if (d.qpunch_address) {
      var qa = d.qpunch_address;
      var ad = card("bqp-address", T("board.qp.address_title", "Write to this council"));
      ad.appendChild(el("p", "bqp-address-line", qa.address));
      ad.appendChild(note(!qa.reachable ? T("board.qp.address_not_yet", "This address cannot receive Q-Mail yet.")
        : qa.seat_filled ? T("board.qp.address_ok", "Q-Mail sent here reaches the serving leaders.")
        : T("board.qp.address_founder", "Until the first election, the Founder receives Q-Mail sent here.")));
      box.appendChild(ad);
    }

    var seats = el("ol", "bqp-seats");
    (d.seats || []).forEach(function (s) {
      var words = seatText(s);
      var li = el("li", "bqp-seat bqp-seat-" + s.seat);
      li.appendChild(el("span", "bqp-seat-no", N(s.seat)));
      var body = el("div", "bqp-seat-body");
      body.appendChild(el("h4", "bqp-seat-title", words[0]));
      body.appendChild(el("p", "bqp-seat-text", words[1]));
      if (s.seat === 2 || s.seat === 3) {
        var who = d.election && d.election.winners && d.election.winners[s.seat === 2 ? "male" : "female"];
        var st = who ? T("board.qp.serving", "Serving: {name} · {from} to {to}", { name: who, from: shortDate(d.election.winners.term_start), to: shortDate(d.election.winners.term_end) })
          : d.election ? T("board.qp.elected_this_month", "Chosen by {sign} members this month. Results in week 4 ({date}).", { sign: signName(d.election.sign), date: shortDate(d.election.weeks[3].start) })
          : T("board.qp.not_elected", "Empty until the first election ({min} residents).", { min: N(d.election_min) });
        body.appendChild(el("p", "bqp-seat-status" + (who ? " is-filled" : ""), st));
      }
      if (s.seat === 5) {
        var chips = el("div", "bqp-chips");
        chips.appendChild(el("span", "bst-chip", T("board.qp.n_volunteers", "Volunteers: {n}", { n: N(d.volunteers) })));
        chips.appendChild(el("span", "bst-chip", T("board.qp.n_agents", "Agents: {n}", { n: N(d.agents) })));
        body.appendChild(chips);
        if (d.can_volunteer) {
          body.appendChild(expander(T("board.qp.volunteer_btn", "Register as a volunteer"),
            [{ name: "skill", label: T("board.qp.volunteer_q", "What work do you do? For example: vegetable seller"), max: 80 }],
            T("board.qp.volunteer_send", "Register"),
            function (v) { return api("/api/qpunch/volunteer", { skill: v.skill }).then(reload); }));
        } else if (d.is_volunteer) body.appendChild(el("p", "bqp-seat-status is-filled", T("board.qp.you_volunteer", "You are registered as a volunteer here.")));
        body.appendChild(referrerBlock(d.is_admin));
      }
      li.appendChild(body);
      seats.appendChild(li);
    });
    var seatCard = card("bqp-seats-card", T("board.qp.seats_title", "The five seats"));
    seatCard.appendChild(seats);
    box.appendChild(seatCard);
  }

  function referrerBlock(isAdmin) {
    var wrap = el("div", "bqp-ref");
    api("/api/referrer/me").then(function (r) {
      if (r.code) {
        wrap.appendChild(el("p", "bqp-seat-status is-filled", T("board.qp.ref_code", "Your referral code: {code} · used {n} times", { code: r.code.code, n: N(r.code.uses) })));
      } else if (r.pending) {
        wrap.appendChild(el("p", "bqp-seat-status", T("board.qp.ref_pending", "Your referrer request is waiting for the council.")));
      } else {
        wrap.appendChild(expander(T("board.qp.ref_btn", "Become a referrer"),
          [{ name: "note", label: T("board.qp.ref_q", "Why do you want to bring people in?"), max: 300, optional: true, long: true }],
          T("board.qp.ref_send", "Send request"),
          function (v) { return api("/api/referrer/apply", { note: v.note }).then(function () { wrap.innerHTML = ""; wrap.appendChild(el("p", "bqp-seat-status", T("board.qp.ref_sent", "Request sent. The council will look at it."))); }); }));
      }
      if (isAdmin) {
        api("/api/referrer/applications").then(function (a) {
          if (!a.applications.length) return;
          var box = el("div", "bqp-pending");
          box.appendChild(el("p", "bqp-seat-status", T("board.qp.ref_waiting", "Referrer requests waiting: {n}", { n: N(a.applications.length) })));
          a.applications.forEach(function (app_) {
            var row = el("div", "bqp-pending-row");
            row.appendChild(el("span", "", app_.name + (app_.note ? " — " + app_.note : "")));
            var ok = btn(T("board.qp.approve", "Approve")), no = btn(T("board.qp.decline", "Decline"), "is-ghost");
            ok.addEventListener("click", function () { api("/api/referrer/applications/" + app_.id + "/decide", { approve: true }).then(reload); });
            no.addEventListener("click", function () { api("/api/referrer/applications/" + app_.id + "/decide", { approve: false }).then(reload); });
            row.appendChild(ok); row.appendChild(no); box.appendChild(row);
          });
          wrap.appendChild(box);
        }).catch(function () {});
      }
    }).catch(function () {});
    return wrap;
  }

  // ---- Election tab ----
  function guideText(g, e) {
    var sign = signName(e.sign);
    switch (g.role) {
      case "outside": return T("board.qp.g_outside", "This election is for the people who live in this village.");
      case "watch": return g.my_sign && g.my_sign !== e.sign
        ? T("board.qp.g_watch", "This month belongs to {sign}. Your sign, {mine}, has its own month: then you can stand in week 1 and vote in weeks 2-3.", { sign: sign, mine: signName(g.my_sign) })
        : g.text;
      case "candidate": return e.status === "voting"
        ? T("board.qp.g_candidate_voting", "You are a candidate. Members of your sign are voting now.")
        : T("board.qp.g_candidate", "You are a candidate this month. Voting is in weeks 2-3.");
      case "can_stand": return T("board.qp.g_can_stand", "It is your sign's month. You can stand as a candidate this week.");
      case "can_vote": return T("board.qp.g_can_vote", "It is your sign's month. Vote now for one candidate.");
      case "voted": return T("board.qp.g_voted", "Thank you, your vote is counted. Results come in week 4.");
      case "results": return T("board.qp.g_results", "Voting is over. The new leaders are below.");
    }
    return g.text;
  }
  function weekWords(w, sign) {
    var v = { sign: sign };
    switch (w.week) {
      case 1: return [T("board.qp.week1_title", "Candidates come forward"), T("board.qp.week1_text", "{sign} men and women aged 25 to 60 who live here stand as candidates and share their record, promises and plans.", v)];
      case 2: return [T("board.qp.week2_title", "Voting opens"), T("board.qp.week2_text", "Every {sign} member aged 5 or more who lives here votes once: men for a male candidate, women for a female candidate.", v)];
      case 3: return [T("board.qp.week3_title", "Voting continues"), T("board.qp.week3_text", "Read each candidate's record before you choose. Voting closes at the end of this week.", v)];
      case 4: return [T("board.qp.week4_title", "Results and new leaders"), T("board.qp.week4_text", "The man and the woman with the most votes become the {sign} leaders of the village for one year.", v)];
    }
    return [w.title, w.text];
  }

  function villageElection(e, g) {
    var box = el("div", "bqp-elec");
    var sign = signName(e.sign);
    var head = card("bqp-elec-head", T("board.qp.elec_title", "{sign} election {year}", { sign: sign, year: String(N(e.year)).replace(/[,٬\s]/g, "") }),
      el("span", "bst-chip is-on", T("board.qp.week_n", "Week {n} of 4", { n: N(e.week) })));
    if (e.demo) head.appendChild(note(villageStateText(e.state)));
    var steps = el("ol", "bqp-steps");
    e.weeks.forEach(function (w) {
      var ww = weekWords(w, sign);
      var li = el("li", "bqp-step" + (w.week === e.week ? " is-now" : w.week < e.week ? " is-done" : ""));
      if (w.week === e.week) li.setAttribute("aria-current", "step");
      li.appendChild(el("span", "bqp-step-no", w.week < e.week ? "✓" : N(w.week)));
      var t = el("div", "bqp-step-body");
      t.appendChild(el("b", "", ww[0]));
      t.appendChild(el("small", "", shortDate(w.start) + " – " + shortDate(w.end)));
      li.appendChild(t);
      steps.appendChild(li);
    });
    head.appendChild(steps);
    var now = e.weeks.filter(function (w) { return w.week === e.week; })[0];
    if (now) head.appendChild(el("p", "bqp-elec-text", weekWords(now, sign)[1]));
    box.appendChild(head);

    if (g) {
      var call = el("div", "bqp-callout" + (g.action ? " is-action" : ""));
      call.appendChild(el("b", "", g.action ? T("board.qp.for_you", "For you") : T("board.qp.good_to_know", "Good to know")));
      call.appendChild(el("p", "", guideText(g, e)));
      if (g.can_stand) {
        call.appendChild(expander(T("board.qp.stand_btn", "Stand as a candidate"), [
          { name: "reason", label: T("board.qp.q_reason", "Why are you standing?"), long: true },
          { name: "why_vote", label: T("board.qp.q_why_vote", "Why should members vote for you?"), long: true },
          { name: "changes", label: T("board.qp.q_changes", "What will you change?"), long: true },
        ], T("board.qp.stand_send", "Send my candidacy"), function (v) { return api("/api/election/nominate", v).then(reload); }));
      }
      box.appendChild(call);
    }

    if (e.winners) {
      var w = card("bqp-winners", T("board.qp.new_leaders", "New {sign} leaders", { sign: sign }));
      if (e.winners.male) w.appendChild(winnerRow(e.winners.male, T("board.qp.male_leader", "Male Leader"), e.winners.male_votes));
      if (e.winners.female) w.appendChild(winnerRow(e.winners.female, T("board.qp.female_leader", "Female Leader"), e.winners.female_votes));
      w.appendChild(note(T("board.qp.term", "Term: {from} to {to} (1 year)", { from: shortDate(e.winners.term_start), to: shortDate(e.winners.term_end) })));
      box.appendChild(w);
    }

    var cands = el("div", "bqp-cand-grid");
    ["male", "female"].forEach(function (gender) {
      var list = e.candidates[gender] || [];
      var c = card("bqp-cands", gender === "male" ? T("board.qp.male_cands", "Male candidates") : T("board.qp.female_cands", "Female candidates"),
        list.length ? el("span", "bst-chip", N(list.length)) : null);
      if (!list.length) c.appendChild(el("p", "bsh-empty", e.status === "nomination" ? T("board.qp.cands_coming", "Candidates are coming forward this week.") : T("board.qp.no_cands", "No candidates.")));
      var canVote = g && g.can_vote && g.my_gender === gender && g.voted_genders.indexOf(gender) < 0;
      list.forEach(function (cd) {
        c.appendChild(candidateRow(cd.name, cd.votes, cd.reason, cd.changes, e.winners && e.winners[gender] === cd.name, canVote ? function () {
          if (!confirm(T("board.qp.confirm_vote", "Vote for {name}? You can vote only once.", { name: cd.name }))) return Promise.resolve();
          return api("/api/election/vote", { candidate_user_id: cd.user_id, gender: gender }).then(reload);
        } : null));
      });
      cands.appendChild(c);
    });
    box.appendChild(cands);

    var turnout = card("bqp-turnout", T("board.qp.turnout", "Turnout"));
    var tl = el("p", "bst-road-line");
    tl.appendChild(el("b", "", N(e.turnout)));
    tl.appendChild(document.createTextNode(" " + T("board.qp.of_voters", "of {n} {sign} members have voted", { n: N(e.eligible_voters), sign: sign })));
    turnout.appendChild(tl);
    turnout.appendChild(progress(e.turnout, e.eligible_voters || 1));
    box.appendChild(turnout);
    return box;
  }
  function winnerRow(name, role, votes) {
    var r = el("div", "bqp-winner");
    r.appendChild(el("span", "bqp-winner-mark", "★"));
    var t = el("div", "");
    t.appendChild(el("b", "", name));
    t.appendChild(el("small", "", role + (votes !== undefined && votes !== null ? " · " + T("board.qp.n_votes", "{n} votes", { n: N(votes) }) : "")));
    r.appendChild(t);
    return r;
  }
  function candidateRow(name, votes, reason, plan, isWinner, onVote) {
    var row = el("div", "bqp-cand" + (isWinner ? " is-winner" : ""));
    var t = el("div", "bqp-cand-body");
    var top = el("div", "bqp-cand-top");
    top.appendChild(el("b", "", name));
    if (votes !== null && votes !== undefined) top.appendChild(el("span", "bst-chip", T("board.qp.n_votes", "{n} votes", { n: N(votes) })));
    t.appendChild(top);
    if (reason) t.appendChild(el("p", "bqp-cand-quote", "“" + reason + "”"));
    if (plan) t.appendChild(el("p", "bqp-cand-plan", T("board.qp.plan", "Plan: {text}", { text: plan })));
    row.appendChild(t);
    if (onVote) {
      var v = btn(T("board.qp.vote", "Vote")), err = errorLine();
      v.addEventListener("click", function () { err.hidden = true; v.disabled = true; onVote().catch(fail(err)).then(function () { v.disabled = false; }); });
      row.appendChild(v); t.appendChild(err);
    }
    return row;
  }

  function statusWords(st) {
    switch (st) {
      case "nomination": return T("board.qp.status_nomination", "Candidates coming forward");
      case "voting": return T("board.qp.status_voting", "Voting");
      case "results": return T("board.qp.status_results", "Results");
      case "completed": return T("board.qp.status_completed", "Finished");
    }
    return st || "";
  }
  function cascadeElection(status, cands) {
    var box = el("div", "bqp-elec");
    var cycle = status.cycle || {}, elig = status.eligibility || {}, council = status.council;
    var head = card("bqp-elec-head", T("board.qp.cascade_title", "Council of eight"),
      el("span", "bst-chip is-on", statusWords(cycle.status)));
    head.appendChild(el("p", "bqp-elec-text", T("board.qp.cascade_intro", "One man and one woman for each element: Fire, Earth, Air and Water. The Lower House votes.")));
    var facts = el("div", "bqp-facts");
    [[T("board.qp.lower_house", "Lower House"), N(status.lower_house_size || 0)], [T("board.qp.term_years", "Term"), T("board.qp.n_years", "{n} years", { n: N(cycle.term_years || 0) })]]
      .forEach(function (f) { var x = el("div", "bqp-fact"); x.appendChild(el("small", "", f[0])); x.appendChild(el("b", "", f[1])); facts.appendChild(x); });
    head.appendChild(facts);
    box.appendChild(head);

    if (council) {
      var active = council.active_element, am = (council.members && council.members[active]) || {};
      var lead = card("bqp-lead", T("board.qp.leading", "{element} leads the council now", { element: elementName(active) || "—" }));
      lead.style.setProperty("--bqp-el", ELEMENT_COLOURS[active] || "#0C2D52");
      lead.appendChild(winnerRow(am.male ? am.male.name : "—", T("board.qp.male_leader", "Male Leader")));
      lead.appendChild(winnerRow(am.female ? am.female.name : "—", T("board.qp.female_leader", "Female Leader")));
      if (council.head_user_id) {
        var headName = council.head_gender === "male" ? (am.male && am.male.name) : (am.female && am.female.name);
        lead.appendChild(note(council.head_gender === "male"
          ? T("board.qp.head_male", "{name} is the Head, approved by more than half of the Upper House.", { name: headName })
          : T("board.qp.head_female", "{name} holds the Head role with special powers, because the man did not reach half of the Upper House this quarter.", { name: headName })));
      } else if (council.approval) {
        lead.appendChild(note(T("board.qp.approval_open", "The Upper House is voting until {date} on whether the man becomes Head.", { date: shortDate(council.approval.approval_end) })));
      }
      box.appendChild(lead);

      var roster = card("bqp-roster", T("board.qp.full_council", "Full council"));
      var ai = ELEMENTS.indexOf(active);
      var ROT = { 1: T("board.qp.rot_next", "Next quarter"), 2: T("board.qp.rot_later", "Later"), 3: T("board.qp.rot_done", "Just served") };
      ELEMENTS.forEach(function (element, idx) {
        if (element === active) return;
        var m = (council.members && council.members[element]) || {};
        var row = el("div", "bqp-roster-row");
        var mark = el("span", "bst-tattva bst-tattva-" + element.toLowerCase()); mark.style.background = ELEMENT_COLOURS[element];
        row.appendChild(mark);
        row.appendChild(el("b", "", elementName(element)));
        row.appendChild(el("span", "", (m.male ? m.male.name : "—") + " · " + (m.female ? m.female.name : "—")));
        var diff = ai >= 0 ? (((idx - ai) % 4) + 4) % 4 : null;
        row.appendChild(el("small", "", ROT[diff] || ""));
        roster.appendChild(row);
      });
      box.appendChild(roster);

      if (council.approval && council.is_upper_house && !council.approval.already_voted) {
        var ap = card("bqp-approve", T("board.qp.approve_q", "Should {name} be the Head?", { name: am.male ? am.male.name : T("board.qp.the_man", "the man") }));
        var row2 = el("div", "bqp-form-row"), err = errorLine();
        var yes = btn(T("board.qp.yes", "Yes")), no = btn(T("board.qp.no", "No"), "is-ghost");
        function send(v) { return function () { err.hidden = true; api("/api/election/vote", { council_id: council.id, approve: v }).then(reload).catch(fail(err)); }; }
        yes.addEventListener("click", send(true)); no.addEventListener("click", send(false));
        row2.appendChild(yes); row2.appendChild(no); ap.appendChild(row2); ap.appendChild(err);
        box.appendChild(ap);
      } else if (council.approval && council.approval.already_voted) {
        box.appendChild(note(T("board.qp.approve_done", "You have voted on this quarter's Head.")));
      }
    } else {
      var none = card("bqp-none"); none.appendChild(el("p", "bst-private-text", T("board.qp.no_council", "No council has been elected here yet. The first election is under way."))); box.appendChild(none);
    }

    if (cycle.status === "nomination") {
      var nc = card("bqp-nominate", T("board.qp.stand_title", "Stand for this council"));
      if (elig.can_nominate) {
        nc.appendChild(expander(T("board.qp.stand_btn", "Stand as a candidate"), [
          { name: "reason", label: T("board.qp.q_reason", "Why are you standing?"), long: true },
          { name: "why_vote", label: T("board.qp.q_why_vote_lh", "Why should the Lower House vote for you?"), long: true },
          { name: "changes", label: T("board.qp.q_changes", "What will you change?"), long: true },
        ], T("board.qp.stand_send", "Send my candidacy"), function (v) {
          return api("/api/election/nominate", { level: level, location_id: d.group_id, reason: v.reason, why_vote: v.why_vote, changes: v.changes }).then(reload);
        }));
      } else if (elig.already_nominated) nc.appendChild(note(T("board.qp.already_stood", "Your candidacy for this election has been sent.")));
      else nc.appendChild(note(elig.nominate_reason || T("board.qp.lower_house_only_stand", "Only members of this place's Lower House can stand.")));
      box.appendChild(nc);
    }

    if (cycle.status === "voting") {
      if (elig.can_vote) {
        var grid = el("div", "bqp-cand-grid");
        ELEMENTS.forEach(function (element) {
          var sec = card("bqp-cands", T("board.qp.element_seat", "{element} seats", { element: elementName(element) }));
          sec.style.setProperty("--bqp-el", ELEMENT_COLOURS[element]);
          ["male", "female"].forEach(function (gender) {
            var list = ((cands[element] || {})[gender]) || [];
            sec.appendChild(el("h4", "bqp-sub", gender === "male" ? T("board.qp.male_cands", "Male candidates") : T("board.qp.female_cands", "Female candidates")));
            if (!list.length) sec.appendChild(el("p", "bsh-empty", T("board.qp.no_cands", "No candidates.")));
            var voted = (elig.voted || []).some(function (v) { return v.gender === gender && v.element === element; });
            list.forEach(function (c) {
              sec.appendChild(candidateRow(c.name, null, c.form_reason || c.manifest, c.form_changes, false, voted ? null : function () {
                if (!confirm(T("board.qp.confirm_vote_seat", "Vote for {name} for this seat? You can vote only once for each seat.", { name: c.name }))) return Promise.resolve();
                return api("/api/election/vote", { level: level, location_id: d.group_id, element: element, candidate_user_id: c.user_id, gender: gender }).then(reload);
              }));
            });
          });
          grid.appendChild(sec);
        });
        box.appendChild(grid);
      } else {
        box.appendChild(note(elig.vote_reason || T("board.qp.lower_house_only_vote", "Only members of this place's Lower House can vote.")));
      }
    }
    return box;
  }

  function drawElection() {
    var box = $("bqp-election-main");
    if (!d) return;
    if (d.level === "village") {
      box.innerHTML = "";
      if (d.election) box.appendChild(villageElection(d.election, d.guide));
      else {
        var c = card("bqp-none", T("board.qp.no_election_title", "No election this month"));
        c.appendChild(note(villageState() ? villageStateText(villageState())
          : T("board.qp.no_election", "The monthly election starts when {min} people live in this village. {n} live here now.", { min: N(d.election_min), n: N(d.residents) })));
        c.appendChild(progress(d.residents, d.election_min));
        box.appendChild(c);
      }
      return;
    }
    if (loaded.election === "done" && loaded.electionData) { box.innerHTML = ""; box.appendChild(cascadeElection(loaded.electionData[0], loaded.electionData[1])); return; }
    if (loaded.election) return;
    loaded.election = "loading";
    box.innerHTML = ""; box.appendChild(note(T("board.st.loading", "Loading…")));
    var key = d.group_id;
    Promise.all([
      api("/api/election/status?level=" + level + "&location_id=" + encodeURIComponent(d.group_id)),
      api("/api/election/candidates?level=" + level + "&location_id=" + encodeURIComponent(d.group_id)),
    ]).then(function (r) {
      if (!d || d.group_id !== key) return;
      loaded.election = "done"; loaded.electionData = r;
      box.innerHTML = ""; box.appendChild(cascadeElection(r[0], r[1]));
    }).catch(function (e) { loaded.election = null; box.innerHTML = ""; box.appendChild(el("p", "bsh-empty", e.message)); });
  }

  // ---- People's Vote tab ----
  function drawVote() {
    var box = $("bqp-vote-main");
    if (!d) return;
    if (loaded.vote === "done") return paintVote(box, loaded.voteData);
    if (loaded.vote) return;
    loaded.vote = "loading";
    box.innerHTML = ""; box.appendChild(note(T("board.st.loading", "Loading…")));
    var key = d.group_id;
    api("/api/people-vote/status?level=" + level + "&location_id=" + encodeURIComponent(d.group_id)).then(function (pv) {
      if (!d || d.group_id !== key) return;
      loaded.vote = "done"; loaded.voteData = pv; paintVote(box, pv);
    }).catch(function (e) { loaded.vote = null; box.innerHTML = ""; box.appendChild(el("p", "bsh-empty", e.message)); });
  }
  function paintVote(box, pv) {
    box.innerHTML = "";
    var intro = card("bqp-pv-intro", T("board.qp.pv_title", "People's Vote"));
    intro.appendChild(note(T("board.qp.pv_intro", "The people who live here can put a question to the vote. If it passes, the council must follow it.")));
    box.appendChild(intro);
    var vote = pv.vote;
    if (vote) {
      var c = card("bqp-pv", vote.title, el("span", "bst-chip" + (vote.status === "open" ? " is-on" : ""),
        vote.status === "open" ? T("board.qp.pv_open", "Open") : vote.status === "passed" ? T("board.qp.pv_passed", "Passed") : T("board.qp.pv_failed", "Not passed")));
      if (vote.description) c.appendChild(el("p", "bqp-elec-text", vote.description));
      if (vote.status === "open") {
        c.appendChild(note(T("board.qp.pv_until", "Voting is open until {date}. The count stays hidden until it closes.", { date: shortDate(vote.end_time) })));
        if (pv.is_upper_house && !vote.already_voted) {
          var row = el("div", "bqp-form-row"), err = errorLine();
          var yes = btn(T("board.qp.yes", "Yes")), no = btn(T("board.qp.no", "No"), "is-ghost");
          function cast(v) { return function () { err.hidden = true; api("/api/people-vote/cast", { vote_id: vote.id, in_favour: v }).then(reload).catch(fail(err)); }; }
          yes.addEventListener("click", cast(true)); no.addEventListener("click", cast(false));
          row.appendChild(yes); row.appendChild(no); c.appendChild(row); c.appendChild(err);
        } else if (vote.already_voted) c.appendChild(el("p", "bqp-seat-status is-filled", T("board.qp.pv_voted", "You have voted.")));
        else c.appendChild(note(T("board.qp.pv_residents_only", "Only the people who live here can vote.")));
      } else {
        c.appendChild(el("p", "bqp-pv-result", T("board.qp.pv_result", "{yes} for, {no} against", { yes: N(vote.votes_for), no: N(vote.votes_against) })));
        if (vote.status === "passed") c.appendChild(note(T("board.qp.pv_binding", "The Q-Punch council must follow this decision.")));
      }
      box.appendChild(c);
    } else {
      box.appendChild(el("p", "bsh-empty", T("board.qp.pv_none", "No People's Vote is open here.")));
    }
    if (!vote || vote.status !== "open") {
      box.appendChild(expander(T("board.qp.pv_start", "Start a People's Vote"), [
        { name: "title", label: T("board.qp.pv_q_title", "What should the council do?"), max: 120 },
        { name: "description", label: T("board.qp.pv_q_details", "Details (if you wish)"), max: 500, optional: true, long: true },
      ], T("board.qp.pv_send", "Start the vote"), function (v) {
        return api("/api/people-vote/initiate", { level: level, location_id: d.group_id, title: v.title, description: v.description }).then(reload);
      }));
    }
  }

  // ---- Wallet tab ----
  function drawWallet() {
    var box = $("bqp-wallet-main");
    if (!d) return;
    if (loaded.wallet === "done") { if (window.QMWalletHistory) QMWalletHistory.draw(box, loaded.walletData); return; }
    if (loaded.wallet) return;
    loaded.wallet = "loading";
    box.innerHTML = ""; box.appendChild(note(T("board.st.loading", "Loading…")));
    var key = d.group_id;
    api("/api/wallet/history/" + level + "/" + encodeURIComponent(d.group_id)).then(function (h) {
      if (!d || d.group_id !== key) return;
      loaded.wallet = "done"; loaded.walletData = h;
      if (window.QMWalletHistory) QMWalletHistory.draw(box, h);
    }).catch(function (e) { loaded.wallet = null; box.innerHTML = ""; box.appendChild(el("p", "bsh-empty", e.message)); });
  }

  function lazy(name) {
    if (name === "election") drawElection();
    else if (name === "vote") drawVote();
    else if (name === "wallet") drawWallet();
  }

  // Urdu reads right to left: mirror the whole sheet, like the site does for translated labels.
  function setDir() { var l = window.QM && QM.i18n ? QM.i18n.lang : "en"; sheet.setAttribute("dir", l === "ur" ? "rtl" : "ltr"); }
  function drawAll() {
    setDir();
    if (!level) return;
    drawHead(); drawCouncil();
    ["election", "vote", "wallet"].forEach(function (n) { if (loaded[n] === "done" || (n === "election" && d && d.level === "village")) lazy(n); });
  }

  function load(keepTab) {
    var tab = keepTab ? currentTab() : "council";
    api("/api/qpunch/" + level).then(function (res) {
      d = res; loaded = {};
      drawHead(); drawCouncil();
      if (d.level === "village") drawElection();
      showTab(tab);
    }).catch(function (e) {
      var box = $("bqp-council-main"); box.innerHTML = ""; box.appendChild(el("p", "bsh-empty", e.message));
    });
  }
  function reload() { load(true); }

  function open(lv, name) {
    level = lv; d = null; loaded = {}; placeName = name || null;
    ["council", "election", "vote", "wallet"].forEach(function (n) { $("bqp-" + n + "-main").innerHTML = ""; });
    $("bqp-council-main").appendChild(note(T("board.st.loading", "Loading…")));
    setDir();
    drawHead();
    showTab("council");
    sheet.hidden = false;
    setTimeout(function () { var c = sheet.querySelector(".bsh-close"); if (c) c.focus(); }, 30);
    load(false);
  }

  document.addEventListener("qm-lang", drawAll);
  window.QMOpenQpunch = open;
})();
