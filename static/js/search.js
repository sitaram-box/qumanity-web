/**
 * search.js -- the dashboard's universal search (2026-12-04, Search plan step 3).
 *
 * The magnifying glass left of the language selector opens a dropdown (a full-screen sheet on a
 * phone). Typing asks GET /api/search, which answers places grouped by level, then people.
 * People are found by name only inside the searcher's Family, Friends and Second degree circles,
 * and anyone by an exact 12-digit Public ID or Account ID; that rule is enforced server-side in
 * search_core.search_people(), this file only shows what comes back.
 *
 * A place opens /explore/<Location ID>. A person opens the profile sheet, with Message and
 * Add to Family, which reuse the People panel's own routes (/api/people/open-chat, /message,
 * /groups, /invite). Recent searches live in this browser only (localStorage), never sent.
 *
 * Keyboard: "/" or Ctrl/Cmd+K opens; Up/Down move; Enter opens; Esc closes.
 * All user text goes in through textContent, never innerHTML. Interface text is keyed search.* for
 * the 12 language files (Search plan step 6); see T() below.
 */
(function () {
  "use strict";

  var btn = document.getElementById("qs-btn");
  if (!btn) return;

  var RECENT_KEY = "qm.search.recent.v1";
  var RECENT_MAX = 8;
  var LEVEL_PLURAL = {
    earth: "Earth", continent: "Continents", country: "Countries", zone: "Zones", state: "States",
    district: "Districts", tehsil: "Tehsils", village: "Villages"
  };
  var LEVEL_ONE = {
    earth: "Earth", continent: "continent", country: "country", zone: "zone", state: "state",
    district: "district", tehsil: "tehsil", village: "village"
  };
  var MATCH_NOTE = { inside: "part of the name", variant: "sounds like", typo: "closest spelling" };

  // Text goes through window.qmTr (static/js/qm_i18n.js) with the English as the fallback, keyed
  // search.* in static/locales/<code>.json (2026-12-04, Search plan step 6). {name}-style
  // placeholders are filled after translation, so a translator can move them.
  function T(key, fallback, vars) {
    var text = window.qmTr ? window.qmTr(key, fallback) : fallback;
    if (vars) Object.keys(vars).forEach(function (k) { text = text.split("{" + k + "}").join(vars[k]); });
    return text;
  }
  function levelPlural(level) { return T("search.levels." + level, LEVEL_PLURAL[level] || level); }
  function levelOne(level) { return T("search.level." + level, LEVEL_ONE[level] ? cap(LEVEL_ONE[level]) : level); }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function getJSON(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var err = new Error(j.error || T("search.error", "Something went wrong")); err.status = r.status; err.body = j; throw err; }
        return j;
      });
    });
  }
  function postJSON(url, body) {
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || T("search.error", "Something went wrong"));
        return j;
      });
    });
  }
  function spacedId(id) { return String(id || "").replace(/(\d{4})(?=\d)/g, "$1 "); }
  function exploreUrl(id) { return "/explore/" + String(id).split("/").map(encodeURIComponent).join("/"); }
  function personName(p) { return p.hidden ? T("search.private_member", "Private member") : p.name; }

  // ---- recent searches (this browser only) ----
  function readRecent() {
    try { var v = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); return Array.isArray(v) ? v : []; }
    catch (e) { return []; }
  }
  function writeRecent(list) {
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, RECENT_MAX))); } catch (e) { /* private mode */ }
  }
  function remember(entry) {
    var key = entry.kind + ":" + (entry.id || entry.public_id);
    writeRecent([entry].concat(readRecent().filter(function (r) { return r.kind + ":" + (r.id || r.public_id) !== key; })));
  }

  // ---- panel markup ----
  var panel = el("div", "qs-panel");
  panel.id = "qs-panel";
  panel.hidden = true;
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", T("search.panel_label", "Search places and people"));
  var bar = el("div", "qs-bar");
  var icon = el("span", "qs-bar-icon");
  icon.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>';
  var input = el("input", "qs-input");
  input.type = "search";
  input.id = "qs-input";
  input.placeholder = T("search.placeholder", "Search a place, or a person by name or Public ID");
  input.setAttribute("aria-label", T("search.label", "Search"));
  input.setAttribute("autocomplete", "off");
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-expanded", "true");
  input.setAttribute("aria-controls", "qs-results");
  var closeBtn = el("button", "qs-close", T("search.cancel", "Cancel"));
  closeBtn.type = "button";
  bar.appendChild(icon); bar.appendChild(input); bar.appendChild(closeBtn);
  var results = el("div", "qs-results");
  results.id = "qs-results";
  results.setAttribute("role", "listbox");
  panel.appendChild(bar);
  panel.appendChild(results);
  var backdrop = el("div", "qs-backdrop");
  backdrop.hidden = true;
  document.body.appendChild(backdrop);
  document.body.appendChild(panel);
  // The language table arrives after this file runs; relabel the fixed parts when it does.
  document.addEventListener("qm-lang", function () {
    panel.setAttribute("aria-label", T("search.panel_label", "Search places and people"));
    input.placeholder = T("search.placeholder", "Search a place, or a person by name or Public ID");
    input.setAttribute("aria-label", T("search.label", "Search"));
    closeBtn.textContent = T("search.cancel", "Cancel");
    btn.setAttribute("aria-label", T("search.label", "Search"));
    if (!panel.hidden && !input.value.trim()) renderRecent();
  });

  // ---- open / close ----
  var lastFocus = null;
  function open() {
    if (!panel.hidden) { input.focus(); return; }
    lastFocus = document.activeElement;
    panel.hidden = false;
    backdrop.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    document.body.classList.add("qs-open");
    position();
    if (!input.value.trim()) renderRecent();
    input.focus();
    input.select();
  }
  function close() {
    if (panel.hidden) return;
    panel.hidden = true;
    backdrop.hidden = true;
    btn.setAttribute("aria-expanded", "false");
    document.body.classList.remove("qs-open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  function position() {
    // Desktop: drop down under the icon, right-aligned to it. Phone: CSS makes it full-screen.
    var r = btn.getBoundingClientRect();
    panel.style.top = Math.round(r.bottom + 8) + "px";
    panel.style.right = Math.max(12, Math.round(window.innerWidth - r.right - 60)) + "px";
  }
  btn.addEventListener("click", function () { panel.hidden ? open() : close(); });
  closeBtn.addEventListener("click", close);
  backdrop.addEventListener("click", close);
  window.addEventListener("resize", function () { if (!panel.hidden) position(); });
  document.addEventListener("keydown", function (e) {
    var t = e.target, typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
    if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); open(); return; }
    if (e.key === "/" && !typing && panel.hidden && sheet.hidden) { e.preventDefault(); open(); }
  });

  // ---- keyboard navigation inside the list ----
  var active = -1;
  function options() { return Array.prototype.slice.call(results.querySelectorAll(".qs-item")); }
  function setActive(i) {
    var list = options();
    if (!list.length) { active = -1; input.removeAttribute("aria-activedescendant"); return; }
    active = (i + list.length) % list.length;
    list.forEach(function (o, k) { o.classList.toggle("is-active", k === active); o.setAttribute("aria-selected", k === active ? "true" : "false"); });
    input.setAttribute("aria-activedescendant", list[active].id);
    list[active].scrollIntoView({ block: "nearest" });
  }
  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive(active + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive(active < 0 ? -1 : active - 1); }
    else if (e.key === "Enter") {
      e.preventDefault();
      var list = options();
      var pick = list[active >= 0 ? active : 0];
      if (pick) pick.click();
    } else if (e.key === "Escape") { e.preventDefault(); close(); }
  });

  var seq = 0;
  function item(cls, onPick) {
    var row = el("div", "qs-item " + (cls || ""));
    row.id = "qs-opt-" + (++seq);
    row.setAttribute("role", "option");
    row.addEventListener("click", onPick);
    row.addEventListener("mousemove", function () {
      var i = options().indexOf(row);
      if (i !== active) setActive(i);
    });
    return row;
  }

  // ---- rendering ----
  function section(title, extra) {
    var h = el("div", "qs-section");
    h.appendChild(el("span", "", title));
    if (extra) h.appendChild(extra);
    results.appendChild(h);
  }
  function note(text, cls) { results.appendChild(el("p", "qs-note " + (cls || ""), text)); }

  function renderRecent() {
    results.innerHTML = "";
    active = -1;
    var list = readRecent();
    if (!list.length) {
      note(T("search.empty_help", "Type a village, tehsil, district, state or country. Find people in your Family, Friends and Second degree circles by name, or anyone by their 12-digit Public ID."));
      return;
    }
    var clear = el("button", "qs-link", T("search.clear", "Clear"));
    clear.type = "button";
    clear.addEventListener("click", function () { writeRecent([]); renderRecent(); input.focus(); });
    section(T("search.recent", "Recent"), clear);
    list.forEach(function (r) {
      if (r.kind === "place") {
        results.appendChild(placeRow({ id: r.id, name: r.name, level: r.level, context: r.context }, true));
      } else if (r.kind === "person") {
        var row = item("qs-person", function () { openPersonById(r.public_id); });
        row.appendChild(el("span", "qs-recent-icon", "🕘"));
        var t = el("div", "qs-text");
        t.appendChild(el("b", "", r.name));
        t.appendChild(el("small", "", T("search.person_id", "Person · ID {id}", { id: spacedId(r.public_id) })));
        row.appendChild(t);
        results.appendChild(row);
      }
    });
  }

  function placeRow(p, isRecent) {
    var row = item("qs-place", function () {
      remember({ kind: "place", id: p.id, name: p.name, level: p.level, context: p.context });
      window.location.href = exploreUrl(p.id);
    });
    row.appendChild(el("span", "qs-recent-icon", isRecent ? "🕘" : "📍"));
    var t = el("div", "qs-text");
    // English name first, then the place's own name in the member's language (name_local,
    // localization Step 5) -- a member may type either.
    var name = el("b", "", p.name_local && p.name_local !== p.name ? p.name + " / " + p.name_local : p.name);
    t.appendChild(name);
    var bits = [levelOne(p.level)];
    if (p.context) bits.push(p.context);
    t.appendChild(el("small", "", bits.join(" · ")));
    row.appendChild(t);
    var tags = el("div", "qs-tags");
    if (p.near) tags.appendChild(el("span", "qs-tag is-near", T("search.near_you", "near you")));
    if (p.via && p.via.name) tags.appendChild(el("span", "qs-tag", p.via.kind === "former"
      ? T("search.formerly", "formerly {name}", { name: p.via.name }) : T("search.also", "also {name}", { name: p.via.name })));
    if (MATCH_NOTE[p.match]) tags.appendChild(el("span", "qs-tag", T("search.match." + p.match, MATCH_NOTE[p.match])));
    if (tags.childNodes.length) row.appendChild(tags);
    return row;
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  function groupRow(g, query, container) {
    // "Rampur · 11 villages": expands in place to the exact-name list for that level, paged.
    var row = item("qs-group", function () { expandGroup(g, row, 0); });
    row.appendChild(el("span", "qs-recent-icon", "🗂️"));
    var t = el("div", "qs-text");
    t.appendChild(el("b", "", g.name));
    t.appendChild(el("small", "", T("search.group_count", "{count} {levels} with this name · show all",
      { count: g.count, levels: levelPlural(g.level).toLowerCase() })));
    row.appendChild(t);
    return row;
  }

  function expandGroup(g, anchor, offset) {
    var url = "/api/search?kind=places&exact=1&limit=20&level=" + g.level + "&offset=" + offset + "&q=" + encodeURIComponent(g.name);
    anchor.classList.add("is-loading");
    getJSON(url).then(function (d) {
      var grp = (d.groups || [])[0];
      var frag = document.createDocumentFragment();
      (grp ? grp.items : []).forEach(function (p) { frag.appendChild(placeRow(p)); });
      if (grp && grp.more) {
        var more = item("qs-more", function () { expandGroup(g, more, offset + 20); });
        more.appendChild(el("span", "qs-more-text", T("search.show_more_named", "Show more {levels} named {name}",
          { levels: levelPlural(g.level).toLowerCase(), name: g.name })));
        frag.appendChild(more);
      }
      var idx = options().indexOf(anchor);
      anchor.parentNode.replaceChild(frag, anchor);
      setActive(Math.max(0, idx));
    }).catch(function () { anchor.classList.remove("is-loading"); });
  }

  function moreRow(level, query) {
    var row = item("qs-more", function () { loadLevel(level, query, row, 0); });
    row.appendChild(el("span", "qs-more-text", T("search.more", "More {levels}", { levels: levelPlural(level).toLowerCase() })));
    return row;
  }
  function loadLevel(level, query, anchor, offset) {
    getJSON("/api/search?kind=places&limit=20&level=" + level + "&offset=" + offset + "&q=" + encodeURIComponent(query)).then(function (d) {
      var grp = (d.groups || [])[0];
      var frag = document.createDocumentFragment();
      // The first page repeats the rows already shown; skip those by id/name.
      var shown = {};
      Array.prototype.forEach.call(anchor.parentNode.querySelectorAll('[data-level="' + level + '"]'), function (n) { shown[n.getAttribute("data-key")] = true; });
      (grp ? grp.items : []).forEach(function (p) {
        var key = p.type === "group" ? "g:" + p.name : p.id;
        if (shown[key]) return;
        var r = p.type === "group" ? groupRow(p, query) : placeRow(p);
        r.setAttribute("data-level", level); r.setAttribute("data-key", key);
        frag.appendChild(r);
      });
      if (grp && grp.more) {
        var next = item("qs-more", function () { loadLevel(level, query, next, offset + 20); });
        next.appendChild(el("span", "qs-more-text", T("search.more", "More {levels}", { levels: levelPlural(level).toLowerCase() })));
        frag.appendChild(next);
      }
      var idx = options().indexOf(anchor);
      anchor.parentNode.replaceChild(frag, anchor);
      setActive(Math.max(0, idx));
    }).catch(function () {});
  }

  function personRow(p) {
    var row = item("qs-person", function () {
      if (p.public_id) remember({ kind: "person", public_id: p.public_id, name: personName(p) });
      openSheet(p);
    });
    if (window.QMAvatar) row.appendChild(window.QMAvatar.render({ name: personName(p), gender: p.gender, profile_picture_url: p.profile_picture_url }, 32));
    var t = el("div", "qs-text");
    t.appendChild(el("b", p.hidden ? "qs-private" : "", p.you ? T("search.you_suffix", "{name} (you)", { name: personName(p) }) : personName(p)));
    var bits = [];
    if (p.circle_label) bits.push(p.circle_label);
    else if (p.match === "id") bits.push(T("search.found_by_id", "Found by ID"));
    if (p.location) bits.push(p.location);
    t.appendChild(el("small", "", bits.join(" · ")));
    row.appendChild(t);
    return row;
  }

  function renderResults(d, query) {
    results.innerHTML = "";
    active = -1;
    if (d.read_as && d.read_as.length) {
      // "Puri, Orissa" -> "Inside Odisha (you typed Orissa)"
      note(T("search.inside", "Inside {places}", { places: d.read_as.map(function (r) {
        var names = (r.places || []).map(function (x) { return x.name; }).join(T("search.or", " or "));
        return names.toLowerCase() !== String(r.typed).toLowerCase()
          ? T("search.you_typed", "{names} (you typed {typed})", { names: names, typed: r.typed }) : names;
      }).join(", ") }), "is-readas");
    }
    var anyPlace = false;
    (d.groups || []).forEach(function (g) {
      if (!g.items.length) return;
      anyPlace = true;
      section(levelPlural(g.level));
      g.items.forEach(function (p) {
        var r = p.type === "group" ? groupRow(p, query) : placeRow(p);
        r.setAttribute("data-level", g.level); r.setAttribute("data-key", p.type === "group" ? "g:" + p.name : p.id);
        results.appendChild(r);
      });
      if (g.more) { var m = moreRow(g.level, query); results.appendChild(m); }
    });
    if ((d.people || []).length) {
      section(T("search.people", "People"));
      d.people.forEach(function (p) { results.appendChild(personRow(p)); });
    }
    if (!anyPlace && !(d.people || []).length) {
      note(d.detected === "public_id" ? T("search.no_public_id", "No one has that Public ID.")
        : T("search.no_match", "Nothing matches “{query}”.", { query: query }));
    }
    if (d.detected === "text" || d.detected === "empty") {
      note(T("search.people_hint", "People are found by name only in your Family, Friends and Second degree circles. Anyone can be found by their 12-digit Public ID."), "is-hint");
    }
    if (options().length) setActive(0);
  }

  var timer = null, inflight = 0;
  function run() {
    var q = input.value.trim();
    if (!q) { renderRecent(); return; }
    if (q.replace(/\s/g, "").length < 2) { results.innerHTML = ""; note(T("search.keep_typing", "Keep typing…")); return; }
    var mine = ++inflight;
    getJSON("/api/search?q=" + encodeURIComponent(q)).then(function (d) {
      if (mine !== inflight) return;
      renderResults(d, q);
    }).catch(function (e) {
      if (mine !== inflight) return;
      results.innerHTML = "";
      note(e.body && e.body.warming_up ? T("search.warming_up", "Search is getting ready. Try again in a minute.")
        : e.status === 429 ? T("search.too_fast", "You are searching very fast. Wait a moment and try again.")
        : (e.message || T("search.failed", "Search failed. Try again.")));
    });
  }
  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(run, 220); });

  function openPersonById(publicId) {
    getJSON("/api/search?kind=people&q=" + encodeURIComponent(publicId)).then(function (d) {
      if (d.people && d.people[0]) openSheet(d.people[0]);
      else { input.value = ""; results.innerHTML = ""; note(T("search.person_gone", "That person can no longer be found.")); }
    }).catch(function () {});
  }

  // ---- profile sheet: Message and Add to Family ----
  var sheet = el("div", "qs-sheet");
  sheet.id = "qs-sheet";
  sheet.hidden = true;
  var card = el("div", "qs-sheet-card");
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-modal", "true");
  card.setAttribute("aria-labelledby", "qs-sheet-name");
  sheet.appendChild(card);
  document.body.appendChild(sheet);
  sheet.addEventListener("click", function (e) { if (e.target === sheet) closeSheet(); });
  sheet.addEventListener("keydown", function (e) { if (e.key === "Escape") { e.stopPropagation(); closeSheet(); } });

  function closeSheet() { sheet.hidden = true; if (!panel.hidden) input.focus(); }

  function openSheet(p) {
    card.innerHTML = "";
    var x = el("button", "qs-sheet-close", "×");
    x.type = "button"; x.setAttribute("aria-label", T("search.close", "Close"));
    x.addEventListener("click", closeSheet);
    card.appendChild(x);
    var head = el("div", "qs-sheet-head");
    if (window.QMAvatar) head.appendChild(window.QMAvatar.render({ name: personName(p), gender: p.gender, profile_picture_url: p.profile_picture_url }, 64));
    var who = el("div");
    var nm = el("h3", p.hidden ? "qs-private" : "", personName(p));
    nm.id = "qs-sheet-name";
    who.appendChild(nm);
    if (p.public_id) who.appendChild(el("p", "qs-sheet-id", T("search.public_id", "Public ID {id}", { id: spacedId(p.public_id) })));
    head.appendChild(who);
    card.appendChild(head);
    var facts = [];
    if (p.gender) facts.push(T("search.gender." + p.gender, cap(p.gender === "both" ? "other" : p.gender)));
    if (p.age_group) facts.push(p.age_group);
    if (p.location) facts.push(p.location);
    if (facts.length) card.appendChild(el("p", "qs-sheet-facts", facts.join(" · ")));
    if (p.circle_label) card.appendChild(el("p", "qs-sheet-circle", T("search.in_circle", "In your {circle} circle", { circle: p.circle_label })));
    if (p.hidden) card.appendChild(el("p", "qs-sheet-note", T("search.hidden_note", "This member keeps their name private. Their Family can see it.")));
    if (p.chain) {
      var chain = ["zone", "state", "district", "tehsil", "village"].map(function (l) { return p.chain[l] && p.chain[l].name; }).filter(Boolean);
      if (chain.length) card.appendChild(el("p", "qs-sheet-note", T("search.staff_chain", "Lives in (staff view): {chain}", { chain: chain.join(" › ") })));
    }
    var status = el("p", "qs-sheet-status");
    status.setAttribute("role", "status");
    var actions = el("div", "qs-sheet-actions");
    if (p.you) {
      card.appendChild(el("p", "qs-sheet-note", T("search.this_is_you", "This is you.")));
    } else {
      var msg = el("button", "qm-btn qm-btn-primary", (p.can_open_chat ? "💬 " : "✉️ ") + T("search.message", "Message"));
      msg.type = "button";
      msg.addEventListener("click", function () { messageFlow(p, card, status, msg); });
      var fam = el("button", "qm-btn qm-btn-ghost", "👪 " + T("search.add_family", "Add to Family"));
      fam.type = "button";
      fam.addEventListener("click", function () { familyFlow(p, card, status, fam); });
      actions.appendChild(msg);
      actions.appendChild(fam);
      card.appendChild(actions);
    }
    card.appendChild(status);
    sheet.hidden = false;
    x.focus();
  }

  function messageFlow(p, cardEl, status, button) {
    status.textContent = "";
    if (p.can_open_chat) {
      button.disabled = true;
      postJSON("/api/people/open-chat", { user_id: p.user_id }).then(function (d) {
        closeSheet(); close();
        if (window.QMOpenHomeChat) window.QMOpenHomeChat("private", d.chat_id, personName(p));
      }).catch(function (e) { button.disabled = false; status.textContent = e.message; });
      return;
    }
    // Not connected yet: one message request, which they accept or decline.
    if (cardEl.querySelector(".qs-compose")) return;
    var box = el("div", "qs-compose");
    box.appendChild(el("label", "qs-compose-label", T("search.one_message", "One message to {name}. They can accept or decline it.", { name: personName(p) })));
    var ta = el("textarea", "qs-compose-text");
    ta.rows = 3; ta.maxLength = 500;
    var send = el("button", "qm-btn qm-btn-primary", T("search.send_request", "Send request"));
    send.type = "button";
    send.addEventListener("click", function () {
      var text = ta.value.trim();
      if (!text) { ta.focus(); return; }
      send.disabled = true;
      postJSON("/api/people/message", { user_id: p.user_id, text: text }).then(function () {
        box.remove();
        status.textContent = T("search.sent", "Sent. You can chat once they accept.");
      }).catch(function (e) { send.disabled = false; status.textContent = e.message; });
    });
    box.appendChild(ta); box.appendChild(send);
    cardEl.insertBefore(box, status);
    ta.focus();
  }

  function familyFlow(p, cardEl, status, button) {
    status.textContent = "";
    if (cardEl.querySelector(".qs-family")) return;
    button.disabled = true;
    getJSON("/api/people/groups").then(function (groups) {
      button.disabled = false;
      var owned = ((groups.family || {}).owned) || [];
      var box = el("div", "qs-family");
      function invite(groupId, groupName, btnEl) {
        btnEl.disabled = true;
        postJSON("/api/people/invite", { group_id: groupId, user_id: p.user_id }).then(function () {
          box.remove();
          status.textContent = T("search.invite_sent", "Invitation sent to join {group}.", { group: groupName });
        }).catch(function (e) { btnEl.disabled = false; status.textContent = e.message; });
      }
      if (!owned.length) {
        box.appendChild(el("p", "qs-compose-label", T("search.no_family_group", "You have no Family group yet. Make one called “My Family” and invite {name}?", { name: personName(p) })));
        var make = el("button", "qm-btn qm-btn-primary", T("search.create_invite", "Create and invite"));
        make.type = "button";
        make.addEventListener("click", function () {
          make.disabled = true;
          postJSON("/api/people/groups/create", { category: "custom", name: "My Family" }).then(function (d) {
            return postJSON("/api/people/groups/" + d.id + "/move", { category: "family" }).then(function () { invite(d.id, "My Family", make); });
          }).catch(function (e) { make.disabled = false; status.textContent = e.message; });
        });
        box.appendChild(make);
      } else {
        box.appendChild(el("p", "qs-compose-label", T("search.invite_to", "Invite {name} to:", { name: personName(p) })));
        owned.forEach(function (g) {
          var b = el("button", "qm-btn qm-btn-ghost qs-family-group", g.name + " · " + (g.members === 1
            ? T("search.one_member", "1 member") : T("search.members", "{count} members", { count: g.members })));
          b.type = "button";
          b.addEventListener("click", function () { invite(g.id, g.name, b); });
          box.appendChild(b);
        });
      }
      cardEl.insertBefore(box, status);
      var first = box.querySelector("button");
      if (first) first.focus();
    }).catch(function (e) { button.disabled = false; status.textContent = e.message; });
  }

  window.QMSearch = { open: open, close: close, openPerson: openSheet };
})();
