/**
 * dashboard.js — 4-tab dashboard shell + Edit Profile request queueing.
 *
 * Private is fully built out; Global/Public have real sub-tabs wired to
 * the user's present location (Earth/Continent/Country and Zone/State/
 * District/Tehsil/Village respectively, via /api/location/stats/<level>/
 * <id>?basis=present — see app.py); Personal is an honest "Coming Soon"
 * placeholder, matching Karma Summary/Recent Activities' same pattern
 * elsewhere on this page (no backing system built for either yet).
 */
(function () {
  "use strict";

  // 2026-12-02 (Collective Board layout fixes): the Perception Calculator is useless with this
  // few members to vote -- hidden everywhere (Public zone + Global country cards) until there's
  // enough turnout to activate it. Flip this back to true to restore it unchanged; nothing below
  // it was deleted.
  var PERCEPTION_CALC_ENABLED = false;

  // Localization plan Step 6: every word this file writes goes through the page's catalog (area
  // "dash", plus "common" for zodiac terms). T() falls back to the English when qm_i18n.js isn't
  // on the page. Text built from a variable uses a key the extractor's DYNAMIC_KEYS lists.
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  // Numbers keep 0-9 digits with lakh/crore grouping (plan D5).
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : Number(n).toLocaleString("en-IN"); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }

  var tabs = Array.prototype.slice.call(document.querySelectorAll(".qm-dash-tab"));
  var panels = {
    // "home" (2026-11-24, Chat-as-Dashboard Phase 2 Step 2; turned into the Universal Inbox
    // overlay by the Dashboard Redesign Phase 1, 2026-12-01): no tab button targets this key any
    // more (there's no `.qm-dash-tab[data-tab="home"]` left in the DOM), so the click loop below
    // never SHOWS it -- it only ever hides it, same as every other panel, whenever a real tab is
    // clicked. Showing it is QMOpenHomeChat()'s job now, further down this file.
    home: document.getElementById("qm-dash-home"),
    private: document.getElementById("qm-dash-private"),
    personal: document.getElementById("qm-dash-personal"),
    public: document.getElementById("qm-dash-public"),
    global: document.getElementById("qm-dash-global"),
  };
  var homeOverlayBackdrop = document.getElementById("qm-home-overlay-backdrop");

  function closeHomeOverlay() {
    if (panels.home) panels.home.hidden = true;
    if (homeOverlayBackdrop) homeOverlayBackdrop.hidden = true;
  }

  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      var name = tab.getAttribute("data-tab");
      tabs.forEach(function (t) {
        t.classList.toggle("is-active", t === tab);
        // UI/UX Phase 2 (27 Dec 2026): the bottom tiles are a WAI-ARIA tablist.
        if (t.getAttribute("role") === "tab") { t.setAttribute("aria-selected", t === tab ? "true" : "false"); t.tabIndex = t === tab ? 0 : -1; }
      });
      Object.keys(panels).forEach(function (key) {
        var panel = panels[key];
        if (panel) panel.hidden = key !== name;
      });
      closeHomeOverlay();
    });
  });

  // Arrow keys, Home and End move between the timeline tiles and open the one they reach.
  var dockTabs = tabs.filter(function (t) { return t.getAttribute("role") === "tab"; });
  dockTabs.forEach(function (tab, i) {
    tab.addEventListener("keydown", function (e) {
      var j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: dockTabs.length - 1 }[e.key];
      if (j === undefined) return;
      e.preventDefault();
      var next = dockTabs[(j + dockTabs.length) % dockTabs.length];
      next.focus(); next.click();
    });
  });

  var homeOverlayCloseBtn = document.getElementById("qm-home-overlay-close");
  if (homeOverlayCloseBtn) homeOverlayCloseBtn.addEventListener("click", closeHomeOverlay);
  if (homeOverlayBackdrop) homeOverlayBackdrop.addEventListener("click", closeHomeOverlay);

  // Deep link from elsewhere (logo_nav.js's "dashboard-private" mode lands here via
  // /dashboard#private) -- reuses the exact same click handler above rather than duplicating the
  // tab/panel-switching logic.
  if (window.location.hash === "#private") {
    var privateTab = document.querySelector('.qm-dash-tab[data-tab="private"]');
    if (privateTab) privateTab.click();
  }

  // ==================== Home tab: Unified Chat (Chat-as-Dashboard Phase 2 Step 2, 2026-11-24) ====================
  // Promoted verbatim from the standalone /chat page (templates/chat.html + static/js/chat.js,
  // now retired -- app.py's /chat redirects here). The ONLY thing dropped is that page's own
  // icon rail (Activity/Chat/Channels/Karma/Profile) -- always non-functional placeholders (see
  // that file's own module docstring), now replaced by this dashboard's real one above. Every
  // other function below -- the aggregator fetch, the list/filter/presence/feed/composer/Members-
  // panel/Karma-badge logic -- is unchanged. `el()` is reused from this file's own top-of-file
  // helper (identical signature) rather than redefined a second time.
  function $(id) { return document.getElementById(id); }
  function chatApi(url, body) {
    var opt = body !== undefined
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : {};
    return fetch(url, opt).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong"));
        return j;
      });
    });
  }
  function chatAgo(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    var sameDay = d.toDateString() === new Date().toDateString();
    return sameDay ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : d.toLocaleDateString();
  }

  // Label maps are functions so each call reads the current language (live switching, Step 6).
  function chatKindLabel(kind) {
    return {
      private: T("dash.chat.kind_private", "Private chat"), group: T("dash.chat.kind_group", "Group chat"),
      family: T("dash.chat.kind_family", "Family group"), sub: T("dash.chat.kind_sub", "Council Chat"),
      local: T("dash.chat.kind_local", "Local Area"), case: T("dash.chat.kind_case", "Case"),
    }[kind];
  }

  // ---- Economic Engine, Member UI Task 2 (2026-11-25): Cases on the Home tab ----
  // kind:'case' rows are NOT produced by chat_core.list_my_conversations() -- they're fetched
  // separately (GET /api/cases/my-cases) and merged into chatState.conversations by
  // loadConversations() below, each carrying case_type/status/agent_user_id/escrow_amount
  // alongside the normal row shape every other kind already has.
  function caseTypeLabel(type) {
    return { commerce: T("dash.case.type_commerce", "Commerce"), service_request: T("dash.case.type_service_request", "Service Request") }[type] || type;
  }
  function caseStatusLabel(status) {
    return {
      created: T("dash.case.status_created", "Pending Agent"), agent_assigned: T("dash.case.status_agent_assigned", "Agent Assigned"),
      supplier_contacted: T("dash.case.status_supplier_contacted", "Supplier Contacted"),
      pending_supplier: T("dash.case.status_pending_supplier", "Awaiting Supplier"),
      pending_payment: T("dash.case.status_pending_payment", "Pending Payment"), in_progress: T("dash.case.status_in_progress", "In Progress"),
      resolved: T("dash.case.status_resolved", "Resolved"), disputed: T("dash.case.status_disputed", "Disputed"),
      escalated: T("dash.case.status_escalated", "Escalated"), cancelled: T("dash.case.status_cancelled", "Cancelled"),
    }[status] || status || T("dash.case.status_created", "Pending Agent");
  }
  function caseRoleLabel(role) {
    return {
      member: T("dash.case.role_member", "You"), agent: T("dash.case.role_agent", "Agent"), supplier: T("dash.case.role_supplier", "Supplier"),
      system: T("dash.case.role_system", "System"), council: T("dash.case.role_council", "Council"),
      manager: T("dash.case.role_staff", "Qumanity staff"), mentor: T("dash.case.role_staff", "Qumanity staff"),
    }[role] || role;
  }
  // "CASE-VIL-1042" (the brief's own example format) -- VIL today since every Case opens at
  // Village level (case_core.py); the location_level prefix keeps this correct if that ever
  // changes rather than hardcoding "VIL".
  function caseDisplayId(c) {
    return "CASE-" + (c.location_level || "village").slice(0, 3).toUpperCase() + "-" + c.id;
  }
  // Row subtitle (2026-11-25, Universal Inbox pass): kind-aware label (private chats never had a
  // member count worth showing -- chat_core.list_my_conversations() leaves member_count null for
  // them) plus "· N members" from the aggregator's own count, wherever it has one. 'sub' and
  // 'local' are the two pane:'channel' kinds, now split into their own "Council"/"Local Area"
  // wording (and their own filter + section, see matchesChatTypeFilter()/renderChatList() below) --
  // they used to share one "Channel" label before Task 4 of this pass told them apart.
  function chatRowSubtitle(c) {
    if (c.kind === "case") {
      return caseTypeLabel(c.case_type) + " · " + caseStatusLabel(c.status);
    }
    var lvl = { level: levelLabel(c.location_level) };
    var base = c.pane === "channel" && c.location_level
      ? (c.kind === "sub" ? T("dash.chat.level_council", "{level} Council", lvl)
        : c.kind === "local" ? T("dash.chat.level_local_area", "{level} Local Area", lvl)
        : T("dash.chat.level_channel", "{level} Channel", lvl))
      : (chatKindLabel(c.kind) || T("dash.chat.chat", "Chat"));
    if (c.member_count != null) {
      base += " · " + (c.member_count === 1 ? T("dash.chat.one_member", "1 member")
        : T("dash.chat.n_members", "{n} members", { n: c.member_count }));
    }
    return base;
  }

  // ---- Per-kind message routes -- mirrors Qumanity_App/mobile/src/api/qumanity.ts exactly ----
  var CHAT_ROUTE = {
    sub: function (id) { return "/api/chat/" + id; },
    local: function (id) { return "/api/local-areas/" + id + "/chat"; },
    family: function (id) { return "/api/family-groups/" + id + "/messages"; },
    group: function (id) { return "/api/people/groups/" + id + "/messages"; },
    private: function (id) { return "/api/people/chats/" + id; },
  };

  var CHAT_PRESENCE_COLOR = { green: "#3DBE6B", yellow: "#F2B705", grey: "#8A97A3", red: "#E0483E" };
  function presenceLabel(status) {
    return { green: T("dash.chat.presence_green", "Active now"), yellow: T("dash.chat.presence_yellow", "Away"),
             grey: T("dash.chat.presence_grey", "Offline"), red: T("dash.chat.presence_red", "Busy") }[status] || "";
  }

  var chatState = {
    conversations: [],
    filter: "all",
    typeFilter: "all",  // 2026-11-25: "all" | "private" | "groups" | "councils" -- see
                        // matchesChatTypeFilter() below. Independent of `filter` (read status).
    showHidden: false,  // 2026-11-25: flips the list between the normal view and a review-only
                         // view of just the hidden rows (see renderChatList()/the toggle below).
    active: null,       // the open conversation's own row from chatState.conversations
    activeMembers: [],  // [{user_id, name}], refreshed each time a conversation opens
  };

  function loadConversations() {
    // Cases are fetched from their own endpoint and merged in here (2026-11-25) rather than
    // taught to chat_core.list_my_conversations() -- see this file's own Economic Engine comment
    // above. `all=1` so a Case stays visible (resolved/cancelled, history included) once it's
    // reached a terminal status, same as every other kind here never disappears on its own.
    return Promise.all([
      chatApi("/api/chat/conversations"),
      chatApi("/api/cases/my-cases?all=1"),
    ]).then(function (results) {
      var cases = results[1].cases.map(function (c) {
        return {
          kind: "case", id: c.id, title: caseDisplayId(c), pane: "channel",
          location_id: c.location_id, location_level: c.location_level,
          last_message_at: c.updated_at, unread_count: 0, hidden: false, member_count: null,
          case_type: c.case_type, status: c.status, agent_user_id: c.agent_user_id,
          escrow_amount: c.escrow_amount,
        };
      });
      chatState.conversations = results[0].conversations.concat(cases);
      renderChatList();
      refreshPrivatePresence();
    });
  }

  function matchesChatFilter(c) {
    if (chatState.filter === "unread") return c.unread_count > 0;
    if (chatState.filter === "mentions") return false; // no @mention detection exists yet
    return true;
  }

  // Hidden chats (2026-11-25): hideConversation()/unhideConversation() both just flip the flag on
  // the matching chatState.conversations row in place and re-render -- a full loadConversations()
  // round trip isn't needed since the server-side change is a single, already-applied write.
  function hideConversation(c) {
    chatApi("/api/chat/conversations/" + c.kind + "/" + c.id + "/hide", {}).then(function () {
      c.hidden = true;
      renderChatList();
    }).catch(function () { /* the row stays visible; the user can just try again */ });
  }
  function unhideConversation(c) {
    chatApi("/api/chat/conversations/" + c.kind + "/" + c.id + "/unhide", {}).then(function () {
      c.hidden = false;
      renderChatList();
    }).catch(function () { /* the row stays in the hidden view; the user can just try again */ });
  }

  var chatHiddenToggle = $("qm-chat-hidden-toggle");
  if (chatHiddenToggle) {
    chatHiddenToggle.addEventListener("click", function () {
      chatState.showHidden = !chatState.showHidden;
      chatHiddenToggle.textContent = chatState.showHidden ? T("dash.chat.back_to_chats", "← Back to chats") : T("dash.chat.show_hidden_chats", "Show Hidden Chats");
      chatHiddenToggle.classList.toggle("is-active", chatState.showHidden);
      renderChatList();
    });
  }

  // Chat-type filter (2026-11-25, Universal Inbox pass): a SECOND, independent filter row
  // alongside the existing read-status one (All/Unread/Mentions) -- the two combine with AND in
  // renderChatList() below, not either/or. "groups" covers personal groups AND family units (both
  // chat_core pane:'private', the opening brief's own "Family Groups, Friend Groups, Business
  // Groups" bucketed together). "areas" and "councils" were one combined "councils" bucket until
  // this pass split them -- both are still pane:'channel' rows, just different kinds now filtered
  // (and sectioned, see renderChatList()) separately: kind:'local' (Local Areas) vs kind:'sub'
  // (Governance Channels, administered by a village/cascade council).
  function matchesChatTypeFilter(c) {
    if (chatState.typeFilter === "private") return c.kind === "private";
    if (chatState.typeFilter === "groups") return c.kind === "group" || c.kind === "family";
    if (chatState.typeFilter === "areas") return c.kind === "local";
    if (chatState.typeFilter === "councils") return c.kind === "sub";
    if (chatState.typeFilter === "cases") return c.kind === "case";
    return true;
  }
  document.querySelectorAll(".qm-chat-type-filter-tab").forEach(function (tab) {
    tab.addEventListener("click", function () {
      document.querySelectorAll(".qm-chat-type-filter-tab").forEach(function (t) {
        t.classList.toggle("is-active", t === tab);
        t.setAttribute("aria-selected", t === tab ? "true" : "false");
      });
      chatState.typeFilter = tab.getAttribute("data-type-filter");
      renderChatList();
    });
  });

  function renderChatList() {
    var list = $("qm-chat-list");
    if (!list) return;
    list.innerHTML = "";
    var visible = chatState.conversations
      .filter(function (c) { return chatState.showHidden ? c.hidden : !c.hidden; })
      .filter(matchesChatFilter)
      .filter(matchesChatTypeFilter);
    if (!visible.length) {
      var emptyText = chatState.showHidden ? T("dash.chat.no_hidden_chats", "No hidden chats.")
        : chatState.filter === "unread" ? T("dash.chat.no_unread", "No unread conversations.")
        : chatState.filter === "mentions" ? T("dash.chat.no_mentions", "No mentions yet.")
        : T("dash.chat.nothing_here_yet", "Nothing here yet.");
      list.appendChild(el("p", "qm-chat-empty", emptyText));
      return;
    }

    var caseItems = visible.filter(function (c) { return c.kind === "case"; });
    var privateItems = visible.filter(function (c) { return c.pane === "private"; });
    var councilItems = visible.filter(function (c) { return c.kind === "sub"; });
    var areaItems = visible.filter(function (c) { return c.kind === "local"; });

    // Section order (2026-11-25): Council Chats, then Local Areas, then Private -- the opening
    // brief asks specifically for council/channel chats at the TOP of the list. These were one
    // merged "Council Chats" section grouped only by location until Task 4 of this pass split them
    // by kind to match the filter bar's own Councils/Areas split -- renderChannelSection() is the
    // shared location-grouping logic both sections still use underneath their own title.
    function renderChannelSection(title, items) {
      if (!items.length) return;
      list.appendChild(el("div", "qm-chat-list-section-title", title));
      var groups = {};
      var order = [];
      items.forEach(function (c) {
        var key = (c.location_level || "") + ":" + (c.location_id || "");
        if (!groups[key]) { groups[key] = []; order.push(key); }
        groups[key].push(c);
      });
      order.forEach(function (key) {
        var group = groups[key];
        var level = group[0].location_level;
        var label = level ? levelLabel(level) + " · " + group[0].location_id : T("dash.chat.channel", "Channel");
        list.appendChild(el("div", "qm-chat-list-group-label", label));
        group.forEach(function (c) { list.appendChild(buildChatRow(c)); });
      });
    }
    // My Cases (2026-11-25): listed flat, newest-updated first (no location sub-grouping -- a
    // Member's own Cases are never shared with anyone else to group by), ahead of Council Chats
    // for the same "most actionable first" reasoning that already put Councils/Areas above Private.
    if (caseItems.length) {
      list.appendChild(el("div", "qm-chat-list-section-title", T("dash.chat.my_cases", "My Cases")));
      caseItems.forEach(function (c) { list.appendChild(buildChatRow(c)); });
    }
    renderChannelSection(T("dash.chat.council_chats", "Council Chats"), councilItems);
    renderChannelSection(T("dash.chat.local_areas", "Local Areas"), areaItems);

    if (privateItems.length) {
      list.appendChild(el("div", "qm-chat-list-section-title", T("dash.chat.private", "Private")));
      privateItems.forEach(function (c) { list.appendChild(buildChatRow(c)); });
    }
  }

  function buildChatRow(c) {
    var row = el("button", "qm-chat-row" + (chatState.active && chatState.active.kind === c.kind && chatState.active.id === c.id ? " is-active" : ""));
    row.type = "button";
    row.setAttribute("data-kind", c.kind);
    row.setAttribute("data-id", c.id);

    var avatar = c.kind === "case"
      ? el("span", "qm-chat-row-avatar qm-chat-row-avatar--case", "📋")
      : el("span", "qm-chat-row-avatar", (c.title || "?").trim().charAt(0).toUpperCase());
    if (c.pane === "private") {
      var dot = el("span", "qm-presence-dot qm-presence-dot--grey");
      dot.setAttribute("data-presence-for", c.other_user_id);
      avatar.appendChild(dot);
    }
    row.appendChild(avatar);

    var body = el("div", "qm-chat-row-body");
    var titleRow = el("div", "qm-chat-row-title-row");
    titleRow.appendChild(el("span", "qm-chat-row-title", c.title));
    titleRow.appendChild(el("span", "qm-chat-row-time", chatAgo(c.last_message_at)));
    body.appendChild(titleRow);
    var sub = el("div", "qm-chat-row-sub", chatRowSubtitle(c));
    body.appendChild(sub);
    row.appendChild(body);

    if (c.unread_count > 0) row.appendChild(el("span", "qm-chat-row-badge", String(c.unread_count)));

    // Hide/Restore (2026-11-25): ✕ only ever appears on hover (CSS) in the normal view, and never
    // exits the group or deletes the contact -- see chat_core.set_conversation_hidden()'s own
    // docstring. The hidden view shows a Restore (↺) action in its place instead. Not offered on a
    // Case row at all (2026-11-25) -- chat_core.set_conversation_hidden() only backs the five kinds
    // chat_core.list_my_conversations() itself produces; a Case lives outside that aggregator
    // entirely (see loadConversations()), so there's nowhere for a per-user hide flag to persist.
    if (c.kind !== "case") {
      var hideBtn = el("span", "qm-chat-row-hide-btn" + (chatState.showHidden ? " is-restore" : ""), chatState.showHidden ? "↺" : "✕");
      hideBtn.setAttribute("role", "button");
      hideBtn.setAttribute("title", chatState.showHidden ? T("dash.chat.restore_to_list", "Restore to chat list") : T("dash.chat.hide_from_list", "Hide from chat list"));
      hideBtn.setAttribute("aria-label", chatState.showHidden ? T("dash.chat.restore_chat", "Restore chat") : T("dash.chat.hide_chat", "Hide chat"));
      hideBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        if (chatState.showHidden) unhideConversation(c); else hideConversation(c);
      });
      row.appendChild(hideBtn);
    }

    row.addEventListener("click", function () { openConversation(c); });
    return row;
  }

  function refreshPrivatePresence() {
    var ids = chatState.conversations.filter(function (c) { return c.pane === "private" && c.other_user_id; }).map(function (c) { return c.other_user_id; });
    if (!ids.length) return;
    chatApi("/api/presence/batch?user_ids=" + ids.join(",")).then(function (r) {
      Object.keys(r.statuses).forEach(function (uid) {
        document.querySelectorAll('[data-presence-for="' + uid + '"]').forEach(function (dot) {
          dot.className = "qm-presence-dot qm-presence-dot--" + r.statuses[uid];
          dot.title = presenceLabel(r.statuses[uid]);
        });
      });
    }).catch(function () { /* presence is advisory; a failed fetch just leaves the grey default */ });
  }

  document.querySelectorAll(".qm-chat-filter-tab").forEach(function (tab) {
    tab.addEventListener("click", function () {
      document.querySelectorAll(".qm-chat-filter-tab").forEach(function (t) {
        t.classList.toggle("is-active", t === tab);
        t.setAttribute("aria-selected", t === tab ? "true" : "false");
      });
      chatState.filter = tab.getAttribute("data-filter");
      renderChatList();
    });
  });

  function openConversation(c) {
    chatState.active = c;
    renderChatList();
    $("qm-chat-feed-empty").hidden = true;
    $("qm-chat-feed-active").hidden = false;

    // Case Chat (2026-11-25) has its own header/feed/composer wiring -- a Case is a status-driven
    // object (TID Comments log, status bar, Pay to Escrow), not a flat chat -- see
    // openCaseConversation() below. Everything from here down is unchanged for every other kind.
    if (c.kind === "case") {
      openCaseConversation(c);
      return;
    }
    $("qm-case-status-bar").hidden = true;
    $("qm-chat-members-btn").hidden = false;
    $("qm-chat-feed-name").textContent = c.title;
    $("qm-chat-feed-desc").textContent = c.pane === "channel"
      ? (c.location_level ? c.location_level.charAt(0).toUpperCase() + c.location_level.slice(1) + " · " + c.location_id : "")
      : "";
    // Temporary Member badge (Step 3, 2026-11-24) -- chat_core.list_my_conversations()'s own
    // `membership` field, 'channel'-pane rows only.
    $("qm-chat-feed-temp-badge").hidden = c.membership !== "temporary";
    $("qm-chat-messages").innerHTML = "<p class=\"qm-chat-empty\">" + T("dash.js.loading", "Loading…") + "</p>";

    var oldSafety = document.getElementById("qm-chat-safety-btn");
    if (oldSafety) oldSafety.parentNode.removeChild(oldSafety);
    chatApi(CHAT_ROUTE[c.kind](c.id)).then(function (r) {
      // Report / Block (P0-2) on a one-to-one private chat. Blocking hides their lines from you.
      if (c.kind === "private" && r.with_user_id && window.QMSafety && chatState.active === c) {
        var sb = window.QMSafety.button({ kind: "chat", target_id: c.id, user_id: r.with_user_id, name: r.with,
          onBlocked: function () { openConversation(c); } });
        sb.id = "qm-chat-safety-btn";
        var mb = $("qm-chat-members-btn");
        mb.parentNode.insertBefore(sb, mb);
      }
      chatState.activeMembers = (r.extra && r.extra.members) || [];
      $("qm-chat-members-count").textContent = chatState.activeMembers.length ? String(chatState.activeMembers.length) : "";
      renderChatMessages(r.messages || [], c.pane === "channel");
    }).catch(function (e) {
      $("qm-chat-messages").innerHTML = "";
      $("qm-chat-messages").appendChild(el("p", "qm-chat-empty", e.message));
    });
  }

  // ---- Economic Engine, Member UI Task 2 (2026-11-25): the Case Chat ----
  // The header shows the Case ID + Status (qm-chat-feed-name/-desc, reused); the Assigned Agent
  // is shown as a yes/no ("Agent assigned" / "Waiting for an Agent") rather than a name -- no
  // endpoint anywhere in this codebase resolves a user id to a display name for someone who isn't
  // already a fellow chat/group member, and adding one is out of scope for this pass (flagged,
  // not silently built around). The feed is GET /api/cases/<id>/logs (NOT chat_core's per-kind
  // CHAT_ROUTE -- a Case's TID Comments log is a different shape and a different endpoint from
  // every other kind's messages); the composer POSTs /api/cases/<id>/message.
  function openCaseConversation(c) {
    $("qm-chat-feed-temp-badge").hidden = true;
    $("qm-chat-members-btn").hidden = true;
    $("qm-chat-feed-name").textContent = c.title;
    $("qm-chat-feed-desc").textContent = caseTypeLabel(c.case_type) || "";
    renderCaseStatusBar(c);
    $("qm-chat-messages").innerHTML = "<p class=\"qm-chat-empty\">" + T("dash.js.loading", "Loading…") + "</p>";
    chatApi("/api/cases/" + c.id + "/logs").then(function (r) {
      renderCaseLog(r.logs || []);
    }).catch(function (e) {
      $("qm-chat-messages").innerHTML = "";
      $("qm-chat-messages").appendChild(el("p", "qm-chat-empty", e.message));
    });
  }

  function renderCaseStatusBar(c) {
    var bar = $("qm-case-status-bar");
    bar.hidden = false;
    $("qm-case-status-text").textContent =
      caseStatusLabel(c.status) + " · " +
      (c.agent_user_id ? T("dash.case.agent_assigned", "Agent assigned") : T("dash.case.waiting_for_agent", "Waiting for an Agent"));
    // "Pay to Escrow" (brief's own wording) -- POST /api/cases/<id>/pay, a Member-facing route
    // added alongside this UI (app.py) since the existing /api/agent/cases/<id>/status is
    // Agent/council-only; case_core.update_status() now also accepts the Case's own Member, but
    // ONLY for this exact pending_payment -> in_progress transition. See the app.py diff's own note.
    $("qm-case-pay-btn").hidden = c.status !== "pending_payment";
  }

  function renderCaseLog(logs) {
    var box = $("qm-chat-messages");
    box.innerHTML = "";
    if (!logs.length) { box.appendChild(el("p", "qm-chat-empty", T("dash.case.no_activity", "No activity yet."))); return; }
    logs.forEach(function (l) {
      // Automated/system entries (the brief's own examples: "[System] Agent assigned",
      // "[System] Escrow locked: 500 Qoins") render as a single centered line, never a bubble --
      // every log_type except 'comment' is one of these (case_core.py's LOG_TYPES).
      if (l.log_type !== "comment") {
        box.appendChild(el("div", "qm-chat-system-log", "⚙️ [" + T("dash.case.role_system", "System") + "] " + (l.message || l.log_type)));
        return;
      }
      var mine = l.author_user_id === QM_USER_ID;
      var row = el("div", "qm-chat-message" + (mine ? " qm-chat-message--mine" : ""));
      if (!mine) row.appendChild(el("div", "qm-chat-message-who", caseRoleLabel(l.author_role)));
      var bubble = el("div", "qm-chat-message-bubble");
      bubble.appendChild(el("span", "qm-chat-message-text", l.message));
      row.appendChild(bubble);
      row.appendChild(el("div", "qm-chat-message-at", chatAgo(l.created_at)));
      box.appendChild(row);
    });
    box.scrollTop = box.scrollHeight;
  }

  var casePayBtn = $("qm-case-pay-btn");
  if (casePayBtn) {
    casePayBtn.addEventListener("click", function () {
      if (!chatState.active || chatState.active.kind !== "case") return;
      var amountStr = window.prompt(T("dash.case.escrow_prompt", "How many Qoins should be locked in escrow for this Case? (Ask the Agent for the agreed price.)"));
      if (amountStr == null) return;
      var amount = parseInt(amountStr, 10);
      if (!amount || amount <= 0) { window.alert(T("dash.case.escrow_whole_number", "Enter a whole number of Qoins greater than 0.")); return; }
      casePayBtn.disabled = true;
      chatApi("/api/cases/" + chatState.active.id + "/pay", { amount: amount }).then(function (updated) {
        casePayBtn.disabled = false;
        chatState.active.status = updated.status;
        chatState.active.escrow_amount = updated.escrow_amount;
        openCaseConversation(chatState.active);
        renderChatList();
      }).catch(function (err) {
        casePayBtn.disabled = false;
        window.alert(err.message);
      });
    });
  }

  // Universal Inbox bridge (originally built 2026-11-25 for the Family Tree's own 💬 icon; this
  // same pass generalizes it to every group/channel type -- social.js's Friend/Business/Custom
  // group rows and 1:1 rows, board.js's subgroup "Open chat" button). Every one of these used to
  // open a second, local chat surface of its own -- now all retired -- instead of the one real
  // Unified Chat feed. Opens it as a fixed overlay on top of whichever timeline is currently
  // active (Dashboard Redesign Phase 1, 2026-12-01) -- there's no "home" tab to click any more --
  // and opens that exact conversation once the list has it. chatState.conversations is almost
  // always already populated (loadConversations() below runs on page load regardless of which
  // timeline is active) -- the re-fetch is only a fallback for the rare case a conversation's
  // very first message was just sent and hasn't been aggregated yet.
  //
  // `title` (optional): used ONLY if chat_core.list_my_conversations() doesn't surface this
  // conversation for THIS user at all -- e.g. the Founder/an admin opening a Governance Channel
  // they're not an approved member of, which board_core's own chat routes allow but the
  // aggregator's membership-based query doesn't list. Builds a minimal synthetic row so Open Chat
  // still works for them, exactly as it did before this pass routed it through Home.
  window.QMOpenHomeChat = function (kind, id, title) {
    if (panels.home) panels.home.hidden = false;
    if (homeOverlayBackdrop) homeOverlayBackdrop.hidden = false;
    function tryOpen() {
      var match = chatState.conversations.filter(function (x) { return x.kind === kind && x.id === id; })[0];
      if (match) { openConversation(match); return true; }
      return false;
    }
    if (tryOpen()) return;
    loadConversations().then(function () {
      if (tryOpen()) return;
      if (kind && id != null) openConversation({ kind: kind, id: id, title: title || T("dash.chat.chat", "Chat"), pane: "channel" });
    });
  };

  function renderChatMessages(messages, isChannel) {
    var box = $("qm-chat-messages");
    box.innerHTML = "";
    messages.forEach(function (m) {
      var row = el("div", "qm-chat-message" + (m.mine ? " qm-chat-message--mine" : ""));
      if (!m.mine) row.appendChild(el("div", "qm-chat-message-who", m.who || ""));
      var bubble = el("div", "qm-chat-message-bubble");
      bubble.appendChild(el("span", "qm-chat-message-text", m.text));
      var badge = el("span", "qm-karma-badge");
      badge.hidden = true; // filled in by applyKarmaBadges() once the lookup resolves, Governance pane only
      badge.setAttribute("data-karma-for", m.user_id || "");
      bubble.appendChild(badge);
      row.appendChild(bubble);
      row.appendChild(el("div", "qm-chat-message-at", chatAgo(m.at)));
      box.appendChild(row);
    });
    box.scrollTop = box.scrollHeight;
    if (isChannel) applyKarmaBadges(messages);
  }

  function applyKarmaBadges(messages) {
    var ids = Array.from(new Set(messages.map(function (m) { return m.user_id; }).filter(Boolean)));
    if (!ids.length) return;
    var since = new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString();
    chatApi("/api/karma/recent?user_ids=" + ids.join(",") + "&since=" + encodeURIComponent(since)).then(function (r) {
      Object.keys(r.karma).forEach(function (uid) {
        var entry = r.karma[uid];
        document.querySelectorAll('[data-karma-for="' + uid + '"]').forEach(function (badge) {
          badge.hidden = false;
          badge.textContent = "✦ +" + entry.points + " Karma";
          badge.title = entry.reason + " · " + chatAgo(entry.at);
        });
      });
    }).catch(function () { /* the badge is a bonus; a failed lookup just means no badge shows */ });
  }

  var chatComposer = $("qm-chat-composer");
  if (chatComposer) {
    chatComposer.addEventListener("submit", function (e) {
      e.preventDefault();
      if (!chatState.active) return;
      var input = $("qm-chat-input");
      var text = input.value.trim();
      if (!text) return;
      input.disabled = true;
      // Case Chat (2026-11-25): a different endpoint and a different body key (`message`, not
      // `text`) -- POST /api/cases/<id>/message, not CHAT_ROUTE's per-kind table.
      var isCase = chatState.active.kind === "case";
      var send = isCase
        ? chatApi("/api/cases/" + chatState.active.id + "/message", { message: text })
        : chatApi(CHAT_ROUTE[chatState.active.kind](chatState.active.id), { text: text });
      send.then(function () {
        input.value = "";
        input.disabled = false;
        if (isCase) openCaseConversation(chatState.active); else openConversation(chatState.active); // reload so the new message (and anyone else's since) shows
      }).catch(function (err) {
        input.disabled = false;
        window.alert(err.message);
      });
    });
  }

  var chatMembersBtn = $("qm-chat-members-btn");
  if (chatMembersBtn) {
    chatMembersBtn.addEventListener("click", function () {
      if (!chatState.active) return;
      var overlay = $("qm-chat-members-overlay");
      var listEl = $("qm-chat-members-list");
      listEl.innerHTML = "<p class=\"qm-chat-empty\">" + T("dash.js.loading", "Loading…") + "</p>";
      overlay.hidden = false;

      chatMembersFor(chatState.active).then(function (members) {
        listEl.innerHTML = "";
        if (!members.length) {
          listEl.appendChild(el("p", "qm-chat-empty", T("dash.chat.no_other_members", "No other members yet.")));
          return;
        }
        members.forEach(function (m) {
          var row = el("div", "qm-chat-members-row");
          var avatar = el("span", "qm-chat-row-avatar", (m.name || "?").trim().charAt(0).toUpperCase());
          var dot = el("span", "qm-presence-dot qm-presence-dot--grey");
          dot.setAttribute("data-presence-for", m.user_id);
          avatar.appendChild(dot);
          row.appendChild(avatar);
          row.appendChild(el("span", "qm-chat-members-name", m.name));
          listEl.appendChild(row);
        });
        var ids = members.map(function (m) { return m.user_id; });
        chatApi("/api/presence/batch?user_ids=" + ids.join(",")).then(function (r) {
          Object.keys(r.statuses).forEach(function (uid) {
            listEl.querySelectorAll('[data-presence-for="' + uid + '"]').forEach(function (dot) {
              dot.className = "qm-presence-dot qm-presence-dot--" + r.statuses[uid];
              dot.title = presenceLabel(r.statuses[uid]);
            });
          });
        }).catch(function () { /* advisory only */ });
      });
    });
  }

  function chatMembersFor(c) {
    if (c.kind === "family" || c.kind === "group") return Promise.resolve(chatState.activeMembers);
    if (c.kind === "private") return Promise.resolve(c.other_user_id ? [{ user_id: c.other_user_id, name: c.title }] : []);
    if (c.kind === "local") return chatApi("/api/local-areas/" + c.id + "/members").then(function (r) { return r.members; });
    return chatApi("/api/subgroups/" + c.id + "/members").then(function (r) { return r.members; }); // kind === 'sub'
  }

  var chatMembersClose = $("qm-chat-members-close");
  if (chatMembersClose) chatMembersClose.addEventListener("click", function () { $("qm-chat-members-overlay").hidden = true; });

  if ($("qm-chat-list")) {
    loadConversations();
    // Same 30-second cadence dash_extras.js's own notification poll already uses elsewhere on
    // this page -- not a new, more aggressive loop. Keeps running regardless of which rail tab
    // is active, same as that poll.
    setInterval(loadConversations, 30000);
  }

  // ---- Statistics Dashboard Upgrade (2026-11-16) ----
  // Both /api/location/stats/<level>/<id> and /api/earth/stats return small-count-suppressed
  // person-counts: any true value of 1-4 comes back as the literal string "<5", never a number
  // (app.py's _suppress_small_count) -- so every helper below must treat "<5" as "a real but
  // UNKNOWABLE small number", never coerce it to 0 or fabricate a percentage from it.
  //
  // Dict-shaped fields (gender/elements/signs) are NOT returned in a stable order: Flask's
  // jsonify() alphabetizes dict keys on the wire (confirmed directly: jsonify({"male":11,
  // "female":7,"both":0}) -> {"both":0,"female":7,"male":11}), independent of the Python dict's
  // own insertion order -- this, not a display bug, is why "Third gender" used to render first.
  // age_bands is a JSON ARRAY, so it was never affected. Fix: every one of these three fields is
  // now walked in an explicit, hardcoded order below -- Object.keys() on any of them is never
  // trusted again.
  function isSuppressed(v) { return v === "<5"; }
  function formatCount(v) { return isSuppressed(v) ? "<5" : N(v); }

  // A suppressed slice/bar's TRUE value (1-4) is deliberately unknowable -- 2 is just a plausible
  // stand-in used ONLY to size its wedge/bar so it reads as "a small amount" relative to the rest,
  // never shown as a number anywhere; the displayed label is always the literal "<5".
  var SUPPRESSED_SIZE_ESTIMATE = 2;

  function sliceFraction(value, total) {
    if (isSuppressed(total) || !total) return 0;
    return Math.max(0, (isSuppressed(value) ? SUPPRESSED_SIZE_ESTIMATE : value) / total);
  }

  // null means "can't be computed" (either side suppressed, or no total) -- callers render "<5"
  // in that case rather than a fabricated number.
  function computePct(value, total) {
    if (isSuppressed(value) || isSuppressed(total) || !total) return null;
    return Math.round((value / total) * 100);
  }
  function pctLabel(value, total) {
    var pct = computePct(value, total);
    return pct === null ? "<5" : N(pct) + "%";
  }
  function countAndPctLabel(value, total) {
    var pct = computePct(value, total);
    return pct === null ? formatCount(value) : formatCount(value) + " · " + N(pct) + "%";
  }

  // "dash.gender." + the key; "zodiac.element." / "zodiac.sign." + the lower-case English name
  // (DYNAMIC_KEYS in scripts/i18n_extract.py). Chart colours and order stay keyed by English.
  function genderLabel(key) {
    return { male: T("dash.gender.male", "Male"), female: T("dash.gender.female", "Female"), both: T("dash.gender.both", "Third gender") }[key] || key;
  }
  function elementLabel(name) { return T("zodiac.element." + String(name).toLowerCase(), name); }
  function signLabel(name) { return T("zodiac.sign." + String(name).toLowerCase(), name); }
  var GENDER_ORDER = ["female", "male", "both"];
  // Dashboard v2 (Vedic theme): the owner-approved tattva colours and ink/grey for gender.
  var VEDIC = document.body.classList.contains("qm-vedic");
  var GENDER_COLORS = VEDIC ? { female: "#111111", male: "#8C8C8C", both: "#5E5E5E" }
    : { female: "#E85D9E", male: "#4FA3E0", both: "#B08BF0" };

  var ELEMENT_ORDER = ["Fire", "Earth", "Air", "Water"];
  var ELEMENT_COLORS = VEDIC ? { Fire: "#D2582A", Earth: "#C9A227", Air: "#A8D08D", Water: "#3D7FD1" }  // Agni, Prithvi, Vayu, Jala
    : { Fire: "#FF5B45", Earth: "#5FB85C", Air: "#4FC3D9", Water: "#4A7FE0" };

  // Canonical Aries->Pisces wheel order and element groupings, matching zodiac_core.py's own
  // ZODIAC_RANGES -- reused here rather than re-derived, so the two can never drift apart.
  var ZODIAC_ORDER = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio",
                       "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
  var SIGN_ELEMENT = {
    Aries: "Fire", Leo: "Fire", Sagittarius: "Fire",
    Taurus: "Earth", Virgo: "Earth", Capricorn: "Earth",
    Gemini: "Air", Libra: "Air", Aquarius: "Air",
    Cancer: "Water", Scorpio: "Water", Pisces: "Water",
  };
  // Same grouping, element-first -- matches the Phone App's statsCharts.logic.ts ELEMENT_SIGNS,
  // which is what the four-pies design (2026-11-20) is built from.
  var ELEMENT_SIGNS = {
    Fire: ["Aries", "Leo", "Sagittarius"],
    Earth: ["Taurus", "Virgo", "Capricorn"],
    Air: ["Gemini", "Libra", "Aquarius"],
    Water: ["Cancer", "Scorpio", "Pisces"],
  };

  function hexToHsl(hex) {
    var r = parseInt(hex.slice(1, 3), 16) / 255, g = parseInt(hex.slice(3, 5), 16) / 255, b = parseInt(hex.slice(5, 7), 16) / 255;
    var max = Math.max(r, g, b), min = Math.min(r, g, b), h = 0, s = 0, l = (max + min) / 2;
    if (max !== min) {
      var d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
      else if (max === g) h = (b - r) / d + 2;
      else h = (r - g) / d + 4;
      h *= 60;
    }
    return { h: h, s: s * 100, l: l * 100 };
  }
  function hslToHex(h, s, l) {
    s /= 100; l /= 100;
    var c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = l - c / 2, r, g, b;
    if (h < 60) { r = c; g = x; b = 0; } else if (h < 120) { r = x; g = c; b = 0; }
    else if (h < 180) { r = 0; g = c; b = x; } else if (h < 240) { r = 0; g = x; b = c; }
    else if (h < 300) { r = x; g = 0; b = c; } else { r = c; g = 0; b = x; }
    var toHex = function (v) { var n = Math.round((v + m) * 255); return ("0" + n.toString(16)).slice(-2); };
    return "#" + toHex(r) + toHex(g) + toHex(b);
  }

  // Three shades per element (slightly darker / base / slightly lighter), assigned in wheel order
  // so e.g. Aries/Leo/Sagittarius -- the three Fire signs -- read as a visually related family
  // without being identical, same idea as a single-hue sequential palette.
  var SIGN_COLORS = (function () {
    var seen = {}, colors = {};
    ZODIAC_ORDER.forEach(function (sign) {
      var element = SIGN_ELEMENT[sign], idx = seen[element] || 0;
      var hsl = hexToHsl(ELEMENT_COLORS[element]);
      var delta = [-12, 0, 14][idx] || 0;
      colors[sign] = hslToHex(hsl.h, hsl.s, Math.max(15, Math.min(85, hsl.l + delta)));
      seen[element] = idx + 1;
    });
    return colors;
  })();

  // Builds a donut (ring) chart as inline SVG: one <circle> per slice, stroke-dasharray/-dashoffset
  // carving out its own arc of the ring -- the standard lightweight, no-library SVG donut technique.
  // slices: [{frac (0..1 of the full circle), color, title}].
  function buildDonutSVG(slices, size, strokeWidth) {
    var r = (size - strokeWidth) / 2, cx = size / 2, cy = size / 2, circumference = 2 * Math.PI * r;
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 " + size + " " + size);
    svg.setAttribute("class", "qm-donut-svg");
    var offset = 0;
    slices.forEach(function (s) {
      if (s.frac <= 0) return;
      var len = s.frac * circumference;
      var circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", cx); circle.setAttribute("cy", cy); circle.setAttribute("r", r);
      circle.setAttribute("fill", "none");
      circle.setAttribute("stroke", s.color);
      circle.setAttribute("stroke-width", strokeWidth);
      circle.setAttribute("stroke-dasharray", len + " " + (circumference - len));
      circle.setAttribute("stroke-dashoffset", -offset);
      circle.setAttribute("transform", "rotate(-90 " + cx + " " + cy + ")");
      circle.setAttribute("class", "qm-donut-slice");
      var title = document.createElementNS("http://www.w3.org/2000/svg", "title");
      title.textContent = s.title;
      circle.appendChild(title);
      svg.appendChild(circle);
      offset += len;
    });
    return svg;
  }

  // Filled pie wedges as inline SVG <path> elements, starting at 12 o'clock, clockwise -- the
  // Phone App's own per-element pie design (components/statsCharts.logic.ts's pieWedges()),
  // ported here for the four-element Zodiac layout (2026-11-20). Unlike buildDonutSVG() above,
  // slices here are shares of THIS pie's own total (one element's 3 signs), not of everyone --
  // the caller passes raw sign counts and this normalizes them itself, same as the mobile logic.
  // A single slice covering the whole pie is drawn as a full circle, since an arc path can't.
  function buildPieSVG(slices, size) {
    var r = size / 2, cx = r, cy = r;
    var total = slices.reduce(function (s, x) { return s + Math.max(0, x.frac); }, 0);
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 " + size + " " + size);
    svg.setAttribute("class", "qm-pie-svg");
    var bg = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    bg.setAttribute("cx", cx); bg.setAttribute("cy", cy); bg.setAttribute("r", r);
    bg.setAttribute("class", "qm-pie-bg");
    svg.appendChild(bg);
    if (total <= 0) return svg;
    function point(a) { return (cx + r * Math.sin(a)).toFixed(3) + " " + (cy - r * Math.cos(a)).toFixed(3); }
    var angle = 0;
    slices.forEach(function (s) {
      if (s.frac <= 0) return;
      var share = s.frac / total, node, title;
      if (share >= 0.9999) {
        node = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        node.setAttribute("cx", cx); node.setAttribute("cy", cy); node.setAttribute("r", r);
      } else {
        var start = angle;
        angle += share * 2 * Math.PI;
        var large = share > 0.5 ? 1 : 0;
        node = document.createElementNS("http://www.w3.org/2000/svg", "path");
        node.setAttribute("d", "M" + cx + " " + cy + " L" + point(start) + " A" + r + " " + r + " 0 " + large + " 1 " + point(angle) + " Z");
        node.setAttribute("class", "qm-pie-wedge");
      }
      node.setAttribute("fill", s.color);
      title = document.createElementNS("http://www.w3.org/2000/svg", "title");
      title.textContent = s.title;
      node.appendChild(title);
      svg.appendChild(node);
    });
    return svg;
  }

  function legendRow(color, label, value, total, element) {
    var row = el("div", "qm-legend-row");
    // element: Fire/Earth/Air/Water gives the swatch its tattva shape (dashboard_v2.css).
    var swatch = el("span", "qm-legend-swatch" + (element ? " qm-tattva qm-tattva-" + element.toLowerCase() : "")); swatch.style.background = color;
    row.appendChild(swatch);
    row.appendChild(el("span", "qm-legend-label", label));
    row.appendChild(el("span", "qm-legend-pct", pctLabel(value, total)));
    return row;
  }

  function renderGenderBars(prefix, stats) {
    var container = document.getElementById(prefix + "-gender-list");
    if (!container) return;
    container.innerHTML = "";
    var total = stats.total_humans;
    GENDER_ORDER.forEach(function (key) {
      var value = stats.gender[key];
      var row = el("div", "qm-stat-row");
      row.appendChild(el("span", "qm-stat-row-label", genderLabel(key)));
      var barWrap = el("div", "qm-stat-row-bar");
      var barFill = el("div", "qm-stat-row-bar-fill");
      barFill.style.width = (sliceFraction(value, total) * 100) + "%";
      barFill.style.background = GENDER_COLORS[key];
      barWrap.appendChild(barFill);
      row.appendChild(barWrap);
      row.appendChild(el("span", "qm-stat-row-value", countAndPctLabel(value, total)));
      container.appendChild(row);
    });
  }

  function renderAgeColumns(prefix, stats) {
    var container = document.getElementById(prefix + "-age-chart");
    if (!container) return;
    container.innerHTML = "";
    var total = stats.total_humans;
    stats.age_bands.forEach(function (band) {
      var col = el("div", "qm-age-col");
      col.appendChild(el("div", "qm-age-col-value", countAndPctLabel(band.count, total)));
      var track = el("div", "qm-age-col-track");
      var fill = el("div", "qm-age-col-fill");
      fill.style.height = Math.max(sliceFraction(band.count, total) * 100, band.count === 0 ? 0 : 3) + "%";
      track.appendChild(fill);
      col.appendChild(track);
      col.appendChild(el("div", "qm-age-col-label", band.label));
      container.appendChild(col);
    });
  }

  function renderElementDonut(prefix, stats) {
    var chart = document.getElementById(prefix + "-element-chart"), legend = document.getElementById(prefix + "-element-legend");
    if (!chart || !legend) return;
    chart.innerHTML = ""; legend.innerHTML = "";
    var total = stats.total_humans;
    chart.appendChild(buildDonutSVG(ELEMENT_ORDER.map(function (name) {
      return { frac: sliceFraction(stats.elements[name], total), color: ELEMENT_COLORS[name], title: elementLabel(name) };
    }), 120, 20));
    ELEMENT_ORDER.forEach(function (name) { legend.appendChild(legendRow(ELEMENT_COLORS[name], elementLabel(name), stats.elements[name], total, name)); });
  }

  // Four small pies, one per element, each showing its own 3 signs -- matches the Phone App's
  // design (app/place/[level]/[id].tsx's SignPies, 2026-11-18), replacing the single 12-slice
  // donut this used to be. Each pie's wedges are sized by the 3 signs relative to EACH OTHER
  // (buildPieSVG normalizes within the element); every displayed percentage (the cell title and
  // each legend row) is still of everyone here, same as before -- only the wedge geometry's own
  // denominator changed, matching the Phone App's identical choice.
  function renderZodiacPies(prefix, stats) {
    var chart = document.getElementById(prefix + "-sign-chart"), legend = document.getElementById(prefix + "-sign-legend");
    if (!chart || !legend) return;
    chart.innerHTML = ""; legend.innerHTML = "";
    var total = stats.total_humans;
    var grid = el("div", "qm-sign-grid");
    ELEMENT_ORDER.forEach(function (name) {
      var signs = ELEMENT_SIGNS[name];
      var cell = el("div", "qm-sign-cell");
      var title = el("div", "qm-sign-cell-title", elementLabel(name) + " · " + pctLabel(stats.elements[name], total));
      title.style.color = ELEMENT_COLORS[name];
      cell.appendChild(title);
      cell.appendChild(buildPieSVG(signs.map(function (s) {
        return { frac: isSuppressed(stats.signs[s]) ? SUPPRESSED_SIZE_ESTIMATE : (stats.signs[s] || 0), color: SIGN_COLORS[s], title: signLabel(s) };
      }), 104));
      var cellLegend = el("div", "qm-sign-cell-legend");
      signs.forEach(function (s) { cellLegend.appendChild(legendRow(SIGN_COLORS[s], signLabel(s), stats.signs[s], total)); });
      cell.appendChild(cellLegend);
      grid.appendChild(cell);
    });
    chart.appendChild(grid);
  }

  // Road to activation (dashboard v2, owner approved 26 Dec 2026): a village's members against the
  // goal. It uses the panel's own total, so it never shows a figure the rest of the panel hides
  // (1-4 stays "<5", and any rounding the stats answer applies carries over). The goal is the
  // owner's first-villages figure (decision D15, 22 Dec 2026).
  var VILLAGE_GOAL = 120;
  function renderRoad(prefix, stats) {
    var box = document.getElementById(prefix + "-road");
    var panel = document.getElementById(prefix + "-content");
    if (!box) return;
    box.hidden = !(panel && panel.dataset.level === "village");
    if (box.hidden) return;
    var total = stats.total_humans, known = typeof total === "number";
    document.getElementById(prefix + "-road-n").textContent = formatCount(total);
    document.getElementById(prefix + "-road-of").textContent = T("dash.v2.of_goal", "of {goal} members", { goal: N(VILLAGE_GOAL) });
    var share = known ? Math.min(total, VILLAGE_GOAL) / VILLAGE_GOAL : (isSuppressed(total) ? SUPPRESSED_SIZE_ESTIMATE / VILLAGE_GOAL : 0);
    document.getElementById(prefix + "-road-fill").style.width = (share * 100) + "%";
    var togo = document.getElementById(prefix + "-road-togo");
    togo.textContent = known && total < VILLAGE_GOAL ? T("dash.v2.to_go", "{n} to go", { n: N(VILLAGE_GOAL - total) }) : "";
    document.getElementById(prefix + "-road-note").textContent = known && total >= VILLAGE_GOAL
      ? T("dash.v2.road_reached", "Goal reached: the village council can open.")
      : T("dash.v2.road_note", "The village council opens at {goal} members, with at least 5 men and 5 women for each sign.", { goal: N(VILLAGE_GOAL) });
  }

  // Who lives here (dashboard v2 mockup): one compact card from the same stats answer as the
  // charts below it, so its numbers are the same public (rounded, "<5") figures.
  var AGE_KEYS = { A1: "dash.age_short.balak", A2: "dash.age_short.yuvak", A3: "dash.age_short.varishth", A4: "dash.age_short.vridh" };
  var AGE_EN = { A1: "Balak", A2: "Yuvak", A3: "Varishth", A4: "Vridh" };
  function renderWho(prefix, stats) {
    var box = document.getElementById(prefix + "-who");
    if (!box) return;
    var total = stats.total_humans;
    box.hidden = !total || isSuppressed(total) || !stats.gender;
    if (box.hidden) return;
    var f = stats.gender.female, m = stats.gender.male;
    document.getElementById(prefix + "-who-sex-label").textContent = genderLabel("female") + " · " + genderLabel("male");
    document.getElementById(prefix + "-who-sex-n").textContent = formatCount(f) + " · " + formatCount(m);
    document.getElementById(prefix + "-who-split-f").style.width = (sliceFraction(f, total) * 100) + "%";
    document.getElementById(prefix + "-who-split-m").style.width = (sliceFraction(m, total) * 100) + "%";
    var ages = document.getElementById(prefix + "-who-ages"); ages.innerHTML = "";
    (stats.age_bands || []).forEach(function (band) {
      var row = el("div", "qm-who-row");
      row.appendChild(el("span", "", T(AGE_KEYS[band.code] || "", AGE_EN[band.code] || band.label) + " (" + band.label + ")"));
      row.appendChild(el("b", "", formatCount(band.count)));
      ages.appendChild(row);
    });
    var els = document.getElementById(prefix + "-who-els"); els.innerHTML = "";
    ELEMENT_ORDER.forEach(function (name) {
      var cell = el("div", "qm-who-el");
      var mark = el("span", "qm-legend-swatch qm-tattva qm-tattva-" + name.toLowerCase()); mark.style.background = ELEMENT_COLORS[name];
      cell.appendChild(mark);
      cell.appendChild(el("b", "", formatCount((stats.elements || {})[name])));
      cell.appendChild(el("small", "", elementLabel(name)));
      els.appendChild(cell);
    });
  }

  // Where members live (dashboard v2 mockup): India's states shaded by members living there.
  // Counts come from the stats API (children=state), already suppressed/rounded there: "<5" gets
  // the lightest grey, never a number. Drawn as plain SVG from static/data/india_states.geojson.
  var INDIA_ID = "O_AS_IND", whereShapes = null;
  function whereStateShapes() {
    if (!whereShapes) whereShapes = fetch("/static/data/india_states.geojson").then(function (r) { return r.json(); });
    return whereShapes;
  }
  var worldShapes = null;
  function whereWorldShapes() {
    if (!worldShapes) worldShapes = fetch("/static/data/world_borders.geojson").then(function (r) { return r.json(); });
    return worldShapes;
  }
  // Where members live: India's states (country level) or a continent's countries (continent
  // level, owner 28 Dec 2026: the Asia map large and clear), shaded by members living there.
  // Asia is framed on its lived-in part, and Russia's far east (past 180°) is kept in one piece.
  function renderWhere(prefix, level, id) {
    var box = document.getElementById(prefix + "-where");
    if (!box) return;
    box.hidden = true;
    var india = level === "country" && id === INDIA_ID, cont = level === "continent" ? String(id).split("_")[1] : null;
    if (!india && !cont) return;
    var child = india ? "state" : "country";
    Promise.all([india ? whereStateShapes() : whereWorldShapes(),
      fetch("/api/location/stats/" + level + "/" + encodeURIComponent(id) + "?basis=present&children=" + child).then(function (r) { return r.json(); })])
      .then(function (res) {
        var feats = res[0].features, counts = {}, max = 0;
        if (cont) feats = feats.filter(function (f) { return f.properties.qm_continent_code === cont; });
        if (!feats.length) return;
        function keyOf(f) { return india ? f.properties.qm_state_id : f.properties.qm_country_id; }
        (res[1].children || []).forEach(function (c) { counts[c.id] = c; if (typeof c.count === "number" && c.count > max) max = c.count; });
        var wrap = cont === "AS" || cont === "OC";
        function lon(x) { return wrap && x < -30 ? x + 360 : x; }
        function each(geom, fn) {
          var polys = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
          polys.forEach(function (poly) { poly.forEach(function (ring) { fn(ring); }); });
        }
        var minX = 999, maxX = -999, minY = 999, maxY = -999;
        if (cont === "AS") { minY = -11; maxY = 56; }
        else feats.forEach(function (f) { each(f.geometry, function (ring) { ring.forEach(function (pt) {
          if (pt[1] < minY) minY = pt[1]; if (pt[1] > maxY) maxY = pt[1]; }); }); });
        var K = Math.cos(((minY + maxY) / 2) * Math.PI / 180);
        if (cont === "AS") { minX = 26 * K; maxX = 146 * K; }
        else feats.forEach(function (f) { each(f.geometry, function (ring) { ring.forEach(function (pt) {
          var x = lon(pt[0]) * K; if (x < minX) minX = x; if (x > maxX) maxX = x; }); }); });
        var W = 300, S = W / (maxX - minX), H = Math.round((maxY - minY) * S);
        var NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg");
        svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("class", "qm-where-svg" + (cont ? " qm-where-svg--world" : ""));
        feats.forEach(function (f) {
          var d = "";
          each(f.geometry, function (ring) {
            ring.forEach(function (pt, i) { d += (i ? "L" : "M") + ((lon(pt[0]) * K - minX) * S).toFixed(1) + "," + ((-pt[1] + maxY) * S).toFixed(1); });
            d += "Z";
          });
          var c = counts[keyOf(f)], n = c ? c.count : 0;
          var fill = isSuppressed(n) ? "#DEDAD1" : (typeof n === "number" && n > 0)
            ? "rgb(" + [0, 1, 2].map(function () { return Math.round(190 - 173 * (n / (max || 1))); }).join(",") + ")" : "#F4F1EA";
          var path = document.createElementNS(NS, "path");
          path.setAttribute("d", d); path.setAttribute("fill", fill);
          var t = document.createElementNS(NS, "title"); t.textContent = f.properties.name + ": " + formatCount(n); path.appendChild(t);
          svg.appendChild(path);
        });
        var map = document.getElementById(prefix + "-where-map"); map.innerHTML = ""; map.appendChild(svg);
        var top = document.getElementById(prefix + "-where-top"); top.innerHTML = "";
        (res[1].children || []).slice(0, 3).forEach(function (c) {
          var row = el("div", "qm-who-row"); row.appendChild(el("span", "", c.name)); row.appendChild(el("b", "", formatCount(c.count))); top.appendChild(row);
        });
        box.hidden = false;
      })
      .catch(function (err) { console.error("Where members live: could not draw the map", err); });
  }

  function renderRegisteredStats(prefix, stats) {
    renderRoad(prefix, stats);
    renderWho(prefix, stats);
    var totalEl = document.getElementById(prefix + "-total");
    if (!totalEl) return;
    totalEl.textContent = formatCount(stats.total_humans);
    var trulyEmpty = stats.total_humans === 0, suppressedTotal = isSuppressed(stats.total_humans);
    var emptyNote = document.getElementById(prefix + "-empty-note");
    if (emptyNote) {
      emptyNote.hidden = !(trulyEmpty || suppressedTotal);
      // A location with 1-4 people hides every breakdown outright, not just the raw numbers --
      // showing "<5" split four ways across gender/age/element/sign rows would still visually
      // narrow down who's who far more than the flat total alone, defeating the suppression this
      // is meant to provide. Same message either way; only the wording differs.
      emptyNote.textContent = suppressedTotal
        ? T("dash.stats.fewer_than_5", "Fewer than 5 registered here — detailed breakdown hidden to protect their privacy.")
        : T("dash.page.no_one_has_registered_here", "No one has registered here yet.");
    }
    ["gender", "age", "element", "sign"].forEach(function (key) {
      var section = document.getElementById(prefix + "-" + key + "-section");
      if (section) section.hidden = trulyEmpty || suppressedTotal;
    });
    if (trulyEmpty || suppressedTotal) return;
    renderGenderBars(prefix, stats);
    renderAgeColumns(prefix, stats);
    renderElementDonut(prefix, stats);
    renderZodiacPies(prefix, stats);
  }

  // The last stats each panel drew, so a language switch can redraw them without a new request.
  var lastStats = {};
  function loadStatsFor(prefix, url) {
    fetch(url)
      .then(function (r) { return r.json(); })
      .then(function (stats) { lastStats[prefix] = stats; renderRegisteredStats(prefix, stats); })
      .catch(function (err) { console.error("Failed to load dashboard stats from " + url, err); });
  }

  function loadWalletBalanceFor(prefix, locationType, locationId, showCurrency) {
    var el = document.getElementById(prefix + "-wallet");
    if (!el) return;
    fetch("/api/wallet/balance/" + locationType + "/" + encodeURIComponent(locationId))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        // 2026-10-27: qoin_count is the PUBLIC figure every viewer gets back (board_core.py's own
        // board header already keys off it, never the private balance_qoins -- council/admin
        // only, and simply absent from this response for anyone else).
        // 2026-11-01: the always-on sidebar (qm-dg-stats/qm-dp-stats) now shows Qoins only, never
        // a currency figure -- that's what clicking it (openStatsModal) is for. showCurrency is
        // true only there, and even then the total value only appears when the server actually sent
        // balance_qoins (council/admin) -- never derived client-side from qoin_count, which would
        // just be re-inventing the same leak this gate exists to prevent. Qoin-only (2026-12-22):
        // the value is a number of Qoins, never a rupee figure.
        var n = data.qoin_count || 0;
        el.textContent = T("dash.stats.n_qoins", "{n} Qoins", { n: n });
        if (showCurrency && data.balance_qoins !== undefined) {
          el.textContent += " · " + T("dash.stats.qoin_value", "total value {n}", { n: N(data.balance_qoins) });
        }
      })
      .catch(function (err) { console.error("Failed to load wallet balance for " + prefix, err); });
  }

  // 2026-11-01: modal-only transaction list -- same GET /api/wallet/history/<level>/<id> and the
  // same week-grouped rendering board.js's Q-Punch panel's "Group wallet — weekly history" button
  // already uses, just always-open instead of toggled, and targeting the stats modal's own list.
  function loadWalletHistoryFor(prefix, locationType, locationId) {
    var list = document.getElementById(prefix + "-tx-list");
    var empty = document.getElementById(prefix + "-tx-empty");
    var note = document.getElementById(prefix + "-tx-note");
    if (!list) return;
    list.innerHTML = ""; empty.hidden = true; note.hidden = true;
    fetch("/api/wallet/history/" + locationType + "/" + encodeURIComponent(locationId))
      .then(function (r) { return r.json(); })
      .then(function (h) {
        if (!h.is_council) { note.textContent = T("dash.stats.last_3_months", "Showing the last 3 months; full history is for council members."); note.hidden = false; }
        else if (h.older_weeks_hidden) { note.textContent = T("dash.stats.older_weeks_hidden", "{n} older week(s) available to council members.", { n: h.older_weeks_hidden }); note.hidden = false; }
        empty.hidden = (h.weeks || []).length !== 0;
        (h.weeks || []).forEach(function (wk) {
          var box = el("div", "wh-week");
          box.appendChild(el("b", "", wk.start + " – " + wk.end + " · " + (wk.change >= 0 ? "+" : "") + T("dash.stats.n_qoins", "{n} Qoins", { n: wk.change })));
          wk.rows.forEach(function (r) {
            var when = new Date((r.at || "").replace(" ", "T"));
            var whenText = isNaN(when.getTime()) ? r.at : when.toLocaleString();
            box.appendChild(el("small", "", (r.amount >= 0 ? "+" : "") + N(r.amount) + " · " + r.reason + " · " + whenText));
          });
          list.appendChild(box);
        });
      })
      .catch(function (err) { console.error("Failed to load wallet history for " + prefix, err); });
  }

  function loadCollectiveKarmaFor(prefix, locationType, locationId) {
    var el = document.getElementById(prefix + "-karma");
    if (!el) return;
    fetch("/api/karma/collective/" + locationType + "/" + encodeURIComponent(locationId))
      .then(function (r) { return r.json(); })
      .then(function (data) { el.textContent = N(data.points); })
      .catch(function (err) { console.error("Failed to load collective karma for " + prefix, err); });
  }

  // ==================== Detailed Stats modal (2026-10-27) ====================
  // The "📊 Stats" button on a board used to just scroll to this same data already loading,
  // cramped, in the permanent explorer sidebar (qm-dp-stats/qm-dg-stats) -- it still does that
  // job for the explorer tree itself, untouched. This is a SEPARATE, spacious view of the exact
  // same three endpoints (loadStatsFor/loadWalletBalanceFor/loadCollectiveKarmaFor, reused
  // unchanged -- they're already generic over `prefix`), reusing the `stat_block` Jinja macro a
  // second time with prefix "qm-stats-modal" so no new rendering code was needed, just a new
  // target.
  var statsModal = document.getElementById("qm-stats-modal");
  if (statsModal) {
    statsModal.addEventListener("click", function (e) {
      if (e.target === statsModal || e.target.hasAttribute("data-close")) statsModal.hidden = true;
    });
  }

  function openStatsModal(level, locationId, name) {
    if (!statsModal) return;
    document.getElementById("qm-stats-modal-heading").textContent = name ? "📊 " + name : "Statistics";
    // stat_block's Announcements/Report Inbox sections are only ever populated by board.js's
    // renderAnnouncements()/renderReportInbox(), which are hardcoded to the sidebar's own two
    // prefixes -- nothing fills them in for this modal's prefix, so they'd just sit empty
    // forever. Hidden here rather than shown stale, keeping this view to the five items it's
    // actually for (the explorer sidebar still carries both, unaffected).
    ["announce", "reportinbox"].forEach(function (s) {
      var section = document.getElementById("qm-stats-modal-" + s + "-section");
      if (section) section.hidden = true;
    });
    statsModal.hidden = false;
    // "earth" has its own dedicated endpoint (no karma/wallet-shape difference -- just not part
    // of _LOCATION_STATS_LEVELS in app.py, the same special case renderGlobalExplorer() already
    // carves out for the sidebar version of this exact data).
    var statsUrl = level === "earth" ? "/api/earth/stats" : "/api/location/stats/" + level + "/" + encodeURIComponent(locationId) + "?basis=present";
    loadStatsFor("qm-stats-modal", statsUrl);
    loadWalletBalanceFor("qm-stats-modal", level, locationId, true);
    loadCollectiveKarmaFor("qm-stats-modal", level, locationId);
    loadWalletHistoryFor("qm-stats-modal", level, locationId);
    renderRequestJoin(level, locationId);
  }
  window.QMOpenStatsModal = openStatsModal;

  // ---- Request to Join (Chat-as-Dashboard Phase 2, Steps 2-3, 2026-11-24) ----
  // Wired to chat_core.py's 3-strike escalation (GET/POST /api/chat/temporary-access). "Home"
  // here means the viewer's OWN present-location chain at this exact level -- comparing against
  // window.QM_PRESENT_LOCATION, the same global this file already reads for the explorer
  // sidebar's own siblings-of-my-own-chain scoping, never re-derived a second way.
  function isHomeLocation(level, locationId) {
    var node = presentLocation[level];
    return !!(node && String(node.id) === String(locationId));
  }

  function levelLabel(level) {
    return level ? T("dash.level." + level, level.charAt(0).toUpperCase() + level.slice(1)) : level;
  }

  var requestJoinTarget = null; // {level, locationId} -- set when the reason modal opens, read on submit

  function renderRequestJoin(level, locationId) {
    var section = document.getElementById("qm-stats-modal-request-join");
    if (!section) return;
    if (level === "earth" || isHomeLocation(level, locationId)) { section.hidden = true; return; }
    section.hidden = false;
    var idEl = document.getElementById("qm-stats-modal-request-join-id");
    var statusEl = document.getElementById("qm-stats-modal-request-join-status");
    var btn = document.getElementById("qm-stats-modal-request-join-btn");
    idEl.textContent = T("dash.stats.location_id", "Location ID: {id}", { id: locationId });
    statusEl.hidden = true;
    btn.hidden = true;

    fetch("/api/chat/temporary-access").then(function (r) { return r.json(); }).then(function (data) {
      var mine = (data.requests || []).filter(function (r) { return r.location_level === level && r.location_id === locationId; });
      var live = mine.filter(function (r) { return r.status === "pending" || r.status === "active"; })[0];
      var deniedFinal = mine.filter(function (r) { return r.status === "denied_final"; })[0];
      if (live) {
        statusEl.hidden = false;
        if (live.status === "active") {
          statusEl.textContent = T("dash.stats.temporary_member", "✅ Temporary Member");
        } else {
          // strike_count counts REJECTIONS so far -- the attempt currently in progress is
          // strike_count + 1 (the exact arithmetic chat_core.decide_temporary_access() itself
          // uses for the strike it's about to log).
          var strikeNumber = (live.strike_count || 0) + 1;
          statusEl.textContent = T("dash.stats.pending_strike", "⏳ Pending (Strike {n}: {level} Council)",
            { n: strikeNumber, level: levelLabel(live.decision_level || level) });
        }
      } else if (deniedFinal) {
        statusEl.hidden = false;
        statusEl.textContent = T("dash.stats.denied_final", "🚫 Denied Final — this location can't be requested again.");
      } else {
        btn.hidden = false;
      }
    }).catch(function () { /* advisory only -- a failed lookup just leaves the button hidden */ });

    btn.onclick = function () {
      requestJoinTarget = { level: level, locationId: locationId };
      document.getElementById("qm-request-join-location").textContent = levelLabel(level) + " · " + T("dash.stats.location_id", "Location ID: {id}", { id: locationId });
      document.getElementById("qm-request-join-reason").value = "";
      document.getElementById("qm-request-join-error").hidden = true;
      document.getElementById("qm-request-join-modal").hidden = false;
    };
  }

  var requestJoinSubmitBtn = document.getElementById("qm-request-join-submit");
  if (requestJoinSubmitBtn) {
    requestJoinSubmitBtn.addEventListener("click", function () {
      if (!requestJoinTarget) return;
      var reason = document.getElementById("qm-request-join-reason").value.trim();
      var errEl = document.getElementById("qm-request-join-error");
      errEl.hidden = true;
      requestJoinSubmitBtn.disabled = true;
      fetch("/api/chat/temporary-access", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ location_level: requestJoinTarget.level, location_id: requestJoinTarget.locationId, reason: reason }),
      }).then(function (r) {
        return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong")); return j; });
      }).then(function () {
        requestJoinSubmitBtn.disabled = false;
        document.getElementById("qm-request-join-modal").hidden = true;
        renderRequestJoin(requestJoinTarget.level, requestJoinTarget.locationId);
      }).catch(function (e) {
        requestJoinSubmitBtn.disabled = false;
        errEl.hidden = false;
        errEl.textContent = e.message;
      });
    });
  }

  // ---- The Approver View (Step 3, 2026-11-24) ----
  // A third section in the existing notifications dropdown -- dash_extras.js already owns
  // opening/closing #notif-menu; this just refreshes its own section's content, same trigger
  // (the dropdown's own open) dash_extras.js's Announcements/Notifications sections already use.
  function toApprovalLocationDict(level, locationId) {
    // decide_temporary_access() only ever reads the DEEPEST level's own id out of this dict
    // (id_generator.location_path_for()'s own documented behavior, confirmed by reading it --
    // "the path is just the deepest selected level's id", names included or not) -- a one-key
    // object is the real, full contract here, not a shorthand for something bigger.
    var obj = {};
    obj[level] = { id: locationId };
    return obj;
  }

  function decideAccessRequest(requestId, approve, locationName, clickedBtn, otherBtn) {
    clickedBtn.disabled = true;
    otherBtn.disabled = true;
    fetch("/api/chat/temporary-access/" + requestId + "/decide", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approve: approve, location_name: locationName }),
    }).then(function (r) {
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.js.something_went_wrong", "Something went wrong")); return j; });
    }).then(function () {
      renderAccessRequests();
    }).catch(function (e) {
      clickedBtn.disabled = false;
      otherBtn.disabled = false;
      window.alert(e.message);
    });
  }

  function renderAccessRequests() {
    var section = document.getElementById("notif-access-requests-section");
    var list = document.getElementById("notif-access-requests-list");
    if (!section || !list) return;
    fetch("/api/chat/temporary-access/pending").then(function (r) { return r.json(); }).then(function (data) {
      var rows = data.requests || [];
      section.hidden = rows.length === 0;
      list.innerHTML = "";
      rows.forEach(function (r) {
        var li = el("li", "qm-access-request-row");
        var strikeNumber = (r.strike_count || 0) + 1;
        li.appendChild(el("div", "qm-access-request-head", r.requester_name + " → " + levelLabel(r.location_level) + " (" + r.location_id + ")"));
        li.appendChild(el("div", "qm-access-request-meta", T("dash.access.strike_decided_at", "Strike {n} · decided at {level} level",
          { n: strikeNumber, level: levelLabel(r.decision_level) })));
        if (r.reason) li.appendChild(el("p", "qm-access-request-reason", "“" + r.reason + "”"));

        var actions = el("div", "qm-access-request-actions");
        var approveBtn = el("button", "qm-btn qm-btn-primary", T("dash.access.approve", "Approve"));
        approveBtn.type = "button";
        var denyBtn = el("button", "qm-btn qm-btn-ghost", T("dash.access.deny", "Deny"));
        denyBtn.type = "button";
        actions.appendChild(approveBtn);
        actions.appendChild(denyBtn);
        li.appendChild(actions);
        list.appendChild(li);

        denyBtn.addEventListener("click", function () { decideAccessRequest(r.id, false, null, denyBtn, approveBtn); });
        approveBtn.addEventListener("click", function () {
          decideAccessRequest(r.id, true, toApprovalLocationDict(r.location_level, r.location_id), approveBtn, denyBtn);
        });
      });
    }).catch(function () { /* advisory only */ });
  }

  var notifBtnForAccessRequests = document.getElementById("notif-btn");
  if (notifBtnForAccessRequests) notifBtnForAccessRequests.addEventListener("click", renderAccessRequests);

  // 2026-11-01: the always-on sidebar itself (not just its "📊 Stats" board-header button) now
  // opens the same modal -- one delegated listener per sidebar rather than re-binding on every
  // selectLocation() call; the level/id/name it needs are read from data-* attributes that
  // selectLocation() (and the "earth" root case in renderGlobalExplorer()) keep current. Clicks on
  // an actual control inside the panel (View all / + New Announcement) are left alone.
  ["qm-dg-stats", "qm-dp-stats"].forEach(function (prefix) {
    var panel = document.getElementById(prefix + "-content");
    if (!panel) return;
    panel.classList.add("qm-stats-panel--clickable");
    panel.addEventListener("click", function (e) {
      if (e.target.closest("button, a")) return;
      if (!panel.dataset.level || !panel.dataset.locationId) return;
      openStatsModal(panel.dataset.level, panel.dataset.locationId, panel.dataset.name || null);
    });
  });

  // ==================== Location explorer (Global / Public tabs) ====================
  // A left-sidebar tree scoped to the user's own present-location lineage
  // (siblings at each level, not a free-roam browser of the whole Earth --
  // see docs/DASHBOARD_REDESIGN_PLAN.md). Reuses the same static JSON
  // endpoints register.js's own location pickers already consume; the one
  // per-tehsil village fetch stays lazy (fetched on expand/on root load),
  // everything else is fetched once and cached.
  var presentLocation = window.QM_PRESENT_LOCATION || {};
  var pilotVillageId = window.QM_PILOT_VILLAGE_ID || "";
  var worldData = null, indiaStates = null, indiaDistricts = null;
  // The 9 Indian Sub-continent countries have a Public timeline (zones down to
  // villages); indiaStates/indiaDistricts hold all of them, zones tagged with
  // their country_id.
  var SUBCONTINENT_CODES = ["IND", "NPL", "BTN", "BGD", "MMR", "LKA", "PAK", "BLC", "AFG", "MDV"];
  // Mirrors perception_core.SUBCONTINENT_COUNTRY_IDS / app.SUBCONTINENT_COUNTRY_IDS -- Country
  // Perception is only offered for these 10, matching the Founder's own UI scoping.
  var PERCEPTION_COUNTRY_IDS = [
    "O_AS_IND", "O_AS_NPL", "O_AS_BTN", "O_AS_BGD", "O_AS_MMR",
    "O_AS_LKA", "O_AS_PAK", "O_AS_BLC", "O_AS_AFG", "O_AS_MDV",
  ];
  var INDIA_COUNTRY_ID = "O_AS_IND";

  function loadTreeData() {
    var needsWorld = !!document.getElementById("global-explorer-tree");
    var needsIndia = !!document.getElementById("public-explorer-tree") ||
      (needsWorld && presentLocation.country && SUBCONTINENT_CODES.indexOf(presentLocation.country.code) !== -1);
    var jobs = [];
    if (needsWorld) jobs.push(fetch("/api/world-data").then(function (r) { return r.json(); }).then(function (d) { worldData = d; }));
    if (needsIndia) {
      jobs.push(fetch("/api/subcontinent").then(function (r) { return r.json(); }).then(function (d) {
        indiaStates = { zones: [] };
        d.countries.forEach(function (country) {
          country.zones.forEach(function (zone) {
            indiaStates.zones.push(Object.assign({ country_id: country.id }, zone));
          });
        });
      }));
      jobs.push(fetch("/api/subcontinent/districts").then(function (r) { return r.json(); }).then(function (d) { indiaDistricts = d; }));
    }
    return Promise.all(jobs);
  }

  function findContinentById(id) {
    return (worldData.continents || []).filter(function (c) { return c.id === id; })[0] || null;
  }
  function findZoneById(id) {
    return (indiaStates.zones || []).filter(function (z) { return z.id === id; })[0] || null;
  }
  function findDistrictById(stateId, districtId) {
    var stateData = indiaDistricts.states[stateId];
    if (!stateData) return null;
    return (stateData.districts || []).filter(function (d) { return d.id === districtId; })[0] || null;
  }

  // ---- Generic tree node: a toggle (if it has children) + a selectable
  // label. Children are built lazily on first expand -- getChildren may
  // return an array (already-cached data) or a Promise (the one live
  // per-tehsil village fetch). ----
  // A place's name in the page's language when the server sent one (name_local), else English.
  function placeName(node) { return node ? (node.name_local || node.name) : ""; }

  function buildNode(tab, label, idText, onSelect, getChildren, depth) {
    var li = document.createElement("li");
    li.className = "qm-explorer-node";

    var row = document.createElement("div");
    row.className = "qm-explorer-row";
    row.style.paddingLeft = (depth * 14) + "px";

    var toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "qm-explorer-toggle";

    var labelBtn = document.createElement("button");
    labelBtn.type = "button";
    labelBtn.className = "qm-explorer-label";
    // `label` may be the place itself ({name, name_local}): the name shows in the page's language
    // and the English name is one hover away (owner decision D6, localization Step 5).
    if (label && typeof label === "object") {
      labelBtn.textContent = placeName(label);
      if (label.name_local && label.name_local !== label.name) labelBtn.title = label.name;
    } else {
      labelBtn.textContent = label;
    }
    // Chat-as-Dashboard Phase 2 Step 2 (2026-11-24): the Location ID shown alongside every node,
    // not just the user's own -- "Request to Join" (the stats modal, selectLocation() below)
    // needs the viewer to actually see the id they're requesting against, same reason the old
    // Phase 1 proposal called this out as a real missing piece, not a cosmetic one.
    if (idText) {
      var idSpan = document.createElement("span");
      idSpan.className = "qm-explorer-node-id";
      idSpan.textContent = " (" + idText + ")";
      labelBtn.appendChild(idSpan);
    }

    var childList = document.createElement("ul");
    childList.className = "qm-explorer-tree";
    childList.hidden = true;
    var expanded = false, loaded = false;

    if (getChildren) {
      toggle.textContent = "▸";
      toggle.addEventListener("click", function () {
        if (!loaded) {
          loaded = true;
          var result = getChildren();
          var apply = function (items) { items.forEach(function (node) { childList.appendChild(node.li); }); };
          if (result && typeof result.then === "function") result.then(apply);
          else apply(result);
        }
        expanded = !expanded;
        childList.hidden = !expanded;
        toggle.textContent = expanded ? "▾" : "▸";
      });
    } else {
      toggle.disabled = true;
    }

    labelBtn.addEventListener("click", function () {
      var container = document.getElementById(tab + "-explorer-tree");
      Array.prototype.slice.call(container.querySelectorAll(".qm-explorer-label.is-active")).forEach(function (b) {
        b.classList.remove("is-active");
      });
      labelBtn.classList.add("is-active");
      onSelect();
    });

    row.appendChild(toggle);
    row.appendChild(labelBtn);
    li.appendChild(row);
    li.appendChild(childList);
    return { li: li, labelBtn: labelBtn };
  }

  function villageNode(tab, village, depth) {
    return buildNode(tab, village, village.id, function () { selectLocation(tab, "village", village.id, placeName(village)); }, null, depth);
  }
  function tehsilNode(tab, tehsil, depth) {
    return buildNode(tab, tehsil, tehsil.id, function () { selectLocation(tab, "tehsil", tehsil.id, placeName(tehsil)); }, function () {
      return fetch("/api/india-villages/" + encodeURIComponent(tehsil.id))
        .then(function (r) { return r.json(); })
        .then(function (data) { return (data.villages || []).map(function (v) { return villageNode(tab, v, depth + 1); }); });
    }, depth);
  }
  // A district's children: its tehsils, plus any villages that hang straight
  // off it (some countries have no tehsil tier there) -- fetched on demand.
  function districtChildren(tab, district, depth) {
    var tehsilNodes = (district.tehsils || []).map(function (t) { return tehsilNode(tab, t, depth); });
    if (!district.direct_villages) return tehsilNodes;
    return fetch("/api/india-villages/" + encodeURIComponent(district.id))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        return tehsilNodes.concat((data.villages || []).map(function (v) { return villageNode(tab, v, depth); }));
      });
  }
  function districtNode(tab, district, depth) {
    return buildNode(tab, district, district.id, function () { selectLocation(tab, "district", district.id, placeName(district)); }, function () {
      return districtChildren(tab, district, depth + 1);
    }, depth);
  }
  function stateNode(tab, state, depth) {
    return buildNode(tab, state, state.id, function () { selectLocation(tab, "state", state.id, placeName(state)); }, function () {
      var stateData = indiaDistricts.states[state.id];
      return (stateData ? stateData.districts : []).map(function (d) { return districtNode(tab, d, depth + 1); });
    }, depth);
  }
  function countryLeafNode(tab, country, depth) {
    return buildNode(tab, country, country.id, function () { selectLocation(tab, "country", country.id, placeName(country)); }, null, depth);
  }
  function continentNode(tab, continent, depth) {
    return buildNode(tab, continent, continent.id, function () { selectLocation(tab, "continent", continent.id, placeName(continent)); }, function () {
      return (continent.countries || []).map(function (c) { return countryLeafNode(tab, c, depth + 1); });
    }, depth);
  }

  function renderTreeRoot(containerId, nodes, emptyMessage) {
    var container = document.getElementById(containerId);
    container.innerHTML = "";
    Array.prototype.forEach.call(container.parentElement.querySelectorAll(".qm-explorer-note"), function (n) { n.remove(); });
    if (!nodes.length) {
      if (!emptyMessage) return;
      var note = document.createElement("p");
      note.className = "qm-explorer-note";
      note.textContent = emptyMessage;
      container.parentElement.insertBefore(note, container);
      return;
    }
    nodes.forEach(function (node) { container.appendChild(node.li); });
  }

  function renderGlobalExplorer(root) {
    if (root === "earth") {
      renderTreeRoot("global-explorer-tree", (worldData.continents || []).map(function (c) { return continentNode("global", c, 0); }), T("dash.explorer.no_continents", "No continents available."));
      loadStatsFor("qm-dg-stats", "/api/earth/stats");
      loadWalletBalanceFor("qm-dg-stats", "earth", "EARTH");
      loadCollectiveKarmaFor("qm-dg-stats", "earth", "EARTH");
      headingState["qm-dg-stats"] = { earth: true };
      drawStatsHeading("qm-dg-stats");
      var earthPanel = document.getElementById("qm-dg-stats-content");
      if (earthPanel) { earthPanel.dataset.level = "earth"; earthPanel.dataset.locationId = "EARTH"; earthPanel.dataset.name = "Earth"; }
    } else if (root === "continent") {
      var continent = presentLocation.continent && findContinentById(presentLocation.continent.id);
      renderTreeRoot("global-explorer-tree", continent ? continent.countries.map(function (c) { return countryLeafNode("global", c, 0); }) : [], T("dash.explorer.continent_not_set", "Continent not set."));
      if (presentLocation.continent) selectLocation("global", "continent", presentLocation.continent.id, placeName(presentLocation.continent));
    } else if (root === "country") {
      if (presentLocation.country && SUBCONTINENT_CODES.indexOf(presentLocation.country.code) !== -1) {
        renderTreeRoot("global-explorer-tree", (indiaStates.zones || []).filter(function (z) {
          return z.country_id === presentLocation.country.id;
        }).map(function (z) {
          return buildNode("global", z, z.id, function () { selectLocation("global", "zone", z.id, placeName(z)); }, function () {
            return (z.states || []).map(function (s) { return stateNode("global", s, 1); });
          }, 0);
        }), T("dash.explorer.no_zones", "No zones available."));
      } else {
        renderTreeRoot("global-explorer-tree", [], T("dash.explorer.no_breakdown_country", "No further breakdown available for this country."));
      }
      if (presentLocation.country) selectLocation("global", "country", presentLocation.country.id, placeName(presentLocation.country));
    }
  }

  function renderPublicExplorer(root) {
    var p = presentLocation;
    if (root === "zone" && p.zone) {
      var zone = findZoneById(p.zone.id);
      renderTreeRoot("public-explorer-tree", zone ? zone.states.map(function (s) { return stateNode("public", s, 0); }) : [], T("dash.explorer.zone_not_found", "Zone not found."));
      selectLocation("public", "zone", p.zone.id, placeName(p.zone));
    } else if (root === "state" && p.state) {
      var stateData = indiaDistricts.states[p.state.id];
      renderTreeRoot("public-explorer-tree", stateData ? stateData.districts.map(function (d) { return districtNode("public", d, 0); }) : [], T("dash.explorer.state_not_found", "State not found."));
      selectLocation("public", "state", p.state.id, placeName(p.state));
    } else if (root === "district" && p.district) {
      var district = findDistrictById(p.state.id, p.district.id);
      if (district) {
        Promise.resolve(districtChildren("public", district, 0)).then(function (nodes) {
          renderTreeRoot("public-explorer-tree", nodes, T("dash.explorer.no_tehsils_or_villages", "No tehsils or villages found."));
        });
      } else {
        renderTreeRoot("public-explorer-tree", [], T("dash.explorer.district_not_found", "District not found."));
      }
      selectLocation("public", "district", p.district.id, placeName(p.district));
    } else if (root === "tehsil" && p.tehsil) {
      document.getElementById("public-explorer-tree").innerHTML = "";
      fetch("/api/india-villages/" + encodeURIComponent(p.tehsil.id))
        .then(function (r) { return r.json(); })
        .then(function (data) {
          renderTreeRoot("public-explorer-tree", (data.villages || []).map(function (v) { return villageNode("public", v, 0); }), T("dash.explorer.no_villages", "No villages found."));
        });
      selectLocation("public", "tehsil", p.tehsil.id, placeName(p.tehsil));
    } else if (root === "village" && p.village) {
      renderTreeRoot("public-explorer-tree", [], "");
      selectLocation("public", "village", p.village.id, placeName(p.village));
    }
  }

  // The level the page opens on is the tab marked active in the template (the lowest level the
  // member has, since the 1 Dec 2026 tab reversal), so the board, the side panel and the strip agree.
  function activeRoot(groupId, fallback) {
    var btn = document.querySelector("#" + groupId + " .qm-panel-tab.is-active");
    return (btn && btn.getAttribute("data-root")) || fallback;
  }

  function wireRootTabs(groupId, onPick) {
    var group = document.getElementById(groupId);
    if (!group) return;
    var buttons = Array.prototype.slice.call(group.querySelectorAll(".qm-panel-tab"));
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (btn.disabled) return;
        buttons.forEach(function (b) { b.classList.toggle("is-active", b === btn); });
        onPick(btn.getAttribute("data-root"));
      });
    });
  }

  // What each stats heading shows: {earth: true} or {name: the place's name}. Kept so the heading
  // can be redrawn in a new language (the place name itself is redrawn after the place data reloads).
  var headingState = {};
  function drawStatsHeading(prefix) {
    var h = document.getElementById(prefix + "-heading"), st = headingState[prefix];
    if (!h || !st) return;
    h.textContent = st.earth ? T("dash.stats.earth_statistics", "🌍 Earth statistics")
      : st.name ? "📊 " + st.name : T("dash.page.statistics", "Statistics");
    // The Public side column's heading and its phone sheet title name the place (UI/UX Phase 2).
    var lab = document.getElementById(prefix + "-pa-stats-label");
    if (lab) {
      lab.removeAttribute("data-i18n");
      lab.textContent = st.name ? T("dash.pa.place_statistics", "{place} statistics", { place: st.name }) : T("dash.page.statistics", "Statistics");
    }
    var sh = document.getElementById(prefix + "-sheet-title");
    if (sh) { sh.removeAttribute("data-i18n"); sh.textContent = st.name || T("dash.page.statistics", "Statistics"); }
  }

  function selectLocation(tab, level, id, name) {
    var prefix = tab === "global" ? "qm-dg-stats" : "qm-dp-stats";
    headingState[prefix] = { name: name || "" };
    drawStatsHeading(prefix);
    var panel = document.getElementById(prefix + "-content");
    if (panel) { panel.dataset.level = level; panel.dataset.locationId = id; panel.dataset.name = name || ""; }
    loadStatsFor(prefix, "/api/location/stats/" + level + "/" + encodeURIComponent(id) + "?basis=present");
    renderWhere(prefix, level, id);
    loadWalletBalanceFor(prefix, level, id);
    loadCollectiveKarmaFor(prefix, level, id);
    if (tab === "public") {
      var isVillage = level === "village";
      var mc = document.getElementById("qm-village-members-card"); if (mc) mc.hidden = !isVillage;
      document.getElementById("qm-elections-card").hidden = !(isVillage && id === pilotVillageId);
      if (isVillage && document.getElementById("qm-village-member-list")) loadVillageMembers(id);

      var zoneCard = document.getElementById("qm-perception-zone-card");
      if (zoneCard) {
        var zone = PERCEPTION_CALC_ENABLED && level === "zone" ? findZoneById(id) : null;
        if (zone && zone.country_id === INDIA_COUNTRY_ID) {
          zoneCard.hidden = false;
          currentZonePerceptionId = id;
          loadZonePerception(id, name);
        } else {
          zoneCard.hidden = true;
        }
      }
    }
    if (tab === "global") {
      var countryCard = document.getElementById("qm-perception-country-card");
      if (countryCard) {
        if (PERCEPTION_CALC_ENABLED && level === "country" && PERCEPTION_COUNTRY_IDS.indexOf(id) !== -1) {
          countryCard.hidden = false;
          currentCountryPerceptionId = id;
          loadCountryPerception(id, name);
        } else {
          countryCard.hidden = true;
        }
      }
    }
  }

  // ---- Perception Calculator (annual Pro/Anti sentiment, see docs/perception_calculator.md) ----
  function renderPerception(prefix, name, data) {
    document.getElementById(prefix + "-name").textContent = name;
    document.getElementById(prefix + "-year").textContent = data.voting_year;
    var resultsBox = document.getElementById(prefix + "-results");
    if (!data.results_visible) {
      if (resultsBox) { resultsBox.hidden = true; }
      var hiddenNote = document.getElementById(prefix + "-hidden-note");
      if (hiddenNote) { hiddenNote.hidden = false; hiddenNote.textContent = "📊 " + (data.results_reason || T("dash.perception.results_not_shown", "Results are not shown yet.")); }
    } else {
      if (resultsBox) { resultsBox.hidden = false; }
      var hiddenNote2 = document.getElementById(prefix + "-hidden-note");
      if (hiddenNote2) { hiddenNote2.hidden = true; }
      var total = data.pro_count + data.anti_count;
      var proPct = total > 0 ? Math.round((data.pro_count / total) * 100) : 0;
      var antiPct = total > 0 ? Math.round((data.anti_count / total) * 100) : 0;
      document.getElementById(prefix + "-pro-bar").style.width = proPct + "%";
      document.getElementById(prefix + "-anti-bar").style.width = antiPct + "%";
      document.getElementById(prefix + "-pro-count").textContent = data.pro_count;
      document.getElementById(prefix + "-anti-count").textContent = data.anti_count;
    }

    var voteBlock = document.getElementById(prefix + "-vote-block");
    var note = document.getElementById(prefix + "-note");
    if (data.my_vote) {
      voteBlock.hidden = true;
      note.textContent = T("dash.perception.you_voted", "You voted {vote} this year.", { vote: data.my_vote });
    } else if (data.can_vote) {
      voteBlock.hidden = false;
      note.textContent = "";
    } else {
      voteBlock.hidden = true;
      note.textContent = data.vote_reason || "";
    }
  }

  function loadCountryPerception(countryId, name) {
    fetch("/api/perception/country/" + encodeURIComponent(countryId))
      .then(function (r) { return r.json(); })
      .then(function (data) { renderPerception("qm-perception-country", name, data); })
      .catch(function (err) { console.error("Failed to load country perception", err); });
  }

  function loadZonePerception(zoneId, name) {
    fetch("/api/perception/zone/" + encodeURIComponent(zoneId))
      .then(function (r) { return r.json(); })
      .then(function (data) { renderPerception("qm-perception-zone", name, data); })
      .catch(function (err) { console.error("Failed to load zone perception", err); });
  }

  function wirePerceptionVoting(prefix, kind, getCurrentId) {
    var block = document.getElementById(prefix + "-vote-block");
    if (!block) return;
    block.querySelectorAll("button[data-vote]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = getCurrentId();
        if (!id) return;
        fetch("/api/perception/" + kind + "/" + encodeURIComponent(id) + "/vote", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ vote: btn.getAttribute("data-vote") }),
        })
          .then(function (res) { return res.json().then(function (body) { return { ok: res.ok, body: body }; }); })
          .then(function (result) {
            if (!result.ok) throw new Error(result.body.error || T("dash.perception.could_not_vote", "Could not cast Perception vote"));
            var name = document.getElementById(prefix + "-name").textContent;
            if (kind === "country") loadCountryPerception(id, name); else loadZonePerception(id, name);
          })
          .catch(function (err) { alert(err.message); });
      });
    });
  }
  var currentCountryPerceptionId = null, currentZonePerceptionId = null;
  wirePerceptionVoting("qm-perception-country", "country", function () { return currentCountryPerceptionId; });
  wirePerceptionVoting("qm-perception-zone", "zone", function () { return currentZonePerceptionId; });

  // ---- Village member directory + profile popup (privacy-scoped: name/
  // gender/age category only, see /api/location/members/village in app.py). ----
  var villageMembersCache = [];
  function loadVillageMembers(villageId) {
    fetch("/api/location/members/village/" + encodeURIComponent(villageId))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        villageMembersCache = data.members || [];
        renderVillageMembers(villageMembersCache);
      })
      .catch(function (err) { console.error("Failed to load village members", err); });
  }
  function renderVillageMembers(members) {
    var list = document.getElementById("qm-village-member-list");
    var empty = document.getElementById("qm-village-members-empty");
    list.innerHTML = "";
    empty.hidden = members.length !== 0;
    members.forEach(function (m) {
      var li = document.createElement("li");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "qm-member-row";
      // textContent, not innerHTML: a name is member-typed text.
      btn.textContent = m.name;
      if (m.private) {
        // A hidden member is "Private member", with no gender or age and no popup.
        btn.disabled = true;
      } else {
        var meta = document.createElement("span");
        meta.className = "qm-member-meta";
        meta.textContent = "(" + m.gender + ", " + m.age_category + ")";
        btn.appendChild(document.createTextNode(" "));
        btn.appendChild(meta);
        btn.addEventListener("click", function () { openMemberPopup(m); });
      }
      li.appendChild(btn);
      list.appendChild(li);
    });
  }
  var memberSearch = document.getElementById("qm-village-search");
  if (memberSearch) {
    memberSearch.addEventListener("input", function () {
      var q = memberSearch.value.trim().toLowerCase();
      renderVillageMembers(!q ? villageMembersCache : villageMembersCache.filter(function (m) {
        return m.name.toLowerCase().indexOf(q) !== -1;
      }));
    });
  }

  var memberPopup = document.createElement("div");
  memberPopup.className = "qm-gate-message qm-edit-modal";
  memberPopup.hidden = true;
  memberPopup.innerHTML =
    '<h3 id="qm-member-popup-name"></h3>' +
    '<p id="qm-member-popup-meta"></p>' +
    '<div class="qm-member-popup-actions">' +
    '<button type="button" class="qm-btn qm-btn-ghost" disabled data-i18n="dash.member_popup.send_message">✉️ Send Message</button>' +
    '<button type="button" class="qm-btn qm-btn-ghost" disabled data-i18n="dash.member_popup.add_friend">🤝 Add Friend</button>' +
    '<button type="button" class="qm-btn qm-btn-ghost" disabled data-i18n="dash.member_popup.add_family">👪 Add Family</button>' +
    '<p class="qm-member-popup-note" data-i18n="dash.member_popup.coming_soon">Coming soon — Message Box &amp; connections ship in a later update.</p>' +
    '</div>' +
    '<div class="qm-summary-actions" style="margin-top:14px;"><button type="button" class="qm-btn qm-btn-ghost" id="qm-member-popup-close" data-i18n="dash.member_popup.close">Close</button></div>';
  document.body.appendChild(memberPopup);
  memberPopup.querySelector("#qm-member-popup-close").addEventListener("click", function () { memberPopup.hidden = true; });

  // /api/location/members/village sends the age category's short English name.
  function ageShortLabel(name) {
    return { Balak: T("dash.age_short.balak", "Balak"), Yuvak: T("dash.age_short.yuvak", "Yuvak"),
             Varishth: T("dash.age_short.varishth", "Varishth"), Vridh: T("dash.age_short.vridh", "Vridh") }[name] || name;
  }

  function openMemberPopup(member) {
    memberPopup.querySelector("#qm-member-popup-name").textContent = member.name;
    memberPopup.querySelector("#qm-member-popup-meta").textContent = genderLabel(member.gender) + " · " + ageShortLabel(member.age_category);
    memberPopup.hidden = false;
  }

  // ---- Live language switching (localization plan Step 6) ----
  // qm_i18n.js fires "qm-lang" once the page's words are loaded and again after every switch.
  // Tagged template text switches by itself; this redraws what this file built with T(): the
  // stats panels and headings, the chat list, an open Edit Profile form. Place names come from
  // the server in the page's language (name_local), so after a real switch the place data is
  // fetched again and the open explorer tab, the place tabs and the Private tab's Locations
  // table are drawn from it. The explorer goes back to the tab's own place (not a deeper pick).
  var placeLang = (document.documentElement.getAttribute("lang") || "en").toLowerCase();

  function placeNodeInto(target, node, fallback) {
    target.textContent = "";
    if (node && node.name_local && node.name_local !== node.name) {
      var span = el("span", "", node.name_local);
      span.title = node.name;
      target.appendChild(span);
    } else {
      target.appendChild(document.createTextNode(node && node.name ? node.name : fallback));
    }
  }

  function redrawPlaceTabs() {
    ["global-root-tabs", "public-root-tabs"].forEach(function (groupId) {
      var group = document.getElementById(groupId);
      if (!group) return;
      Array.prototype.forEach.call(group.querySelectorAll(".qm-panel-tab[data-root]"), function (btn) {
        var root = btn.getAttribute("data-root");
        if (root === "earth") return; // tagged in the template, switches by itself
        if (!btn.hasAttribute("data-emoji")) btn.setAttribute("data-emoji", btn.textContent.trim().split(/\s+/)[0]);
        var label = el("span");
        placeNodeInto(label, presentLocation[root], levelLabel(root));
        btn.textContent = btn.getAttribute("data-emoji") + " ";
        btn.appendChild(label);
      });
    });
  }

  function redrawLocationsTable(me) {
    Array.prototype.forEach.call(document.querySelectorAll("td[data-place-side]"), function (td) {
      var struct = td.getAttribute("data-place-side") === "birth" ? me.birth_location_struct : me.present_location_struct;
      placeNodeInto(td, (struct || {})[td.getAttribute("data-place-level")], "—");
    });
  }

  function reopenExplorerTabs() {
    [["global-root-tabs", renderGlobalExplorer], ["public-root-tabs", renderPublicExplorer]].forEach(function (pair) {
      var group = document.getElementById(pair[0]);
      var active = group && group.querySelector(".qm-panel-tab.is-active");
      if (active && !active.disabled) pair[1](active.getAttribute("data-root"));
    });
  }

  function reloadPlacesIn(code) {
    placeLang = code;
    var me = fetch("/api/me", { credentials: "same-origin" }).then(function (r) { if (!r.ok) throw new Error(); return r.json(); });
    var trees = (document.getElementById("global-explorer-tree") || document.getElementById("public-explorer-tree")) ? loadTreeData() : null;
    me.then(function (data) {
      if (code !== placeLang) return; // switched again meanwhile
      if (data.present_location_struct) {
        Object.keys(presentLocation).forEach(function (k) { delete presentLocation[k]; });
        Object.assign(presentLocation, data.present_location_struct);
      }
      redrawPlaceTabs();
      redrawLocationsTable(data);
      return trees;
    }).then(function () {
      if (code === placeLang && trees) reopenExplorerTabs();
    }).catch(function (err) { console.error("Failed to reload place names", err); });
  }

  document.addEventListener("qm-lang", function (e) {
    var code = String((e && e.detail) || (window.QM && QM.i18n && QM.i18n.lang) || "en").toLowerCase();
    Object.keys(lastStats).forEach(function (prefix) { renderRegisteredStats(prefix, lastStats[prefix]); });
    Object.keys(headingState).forEach(drawStatsHeading);
    if (chatHiddenToggle) chatHiddenToggle.textContent = chatState.showHidden ? T("dash.chat.back_to_chats", "← Back to chats") : T("dash.chat.show_hidden_chats", "Show Hidden Chats");
    if (chatState.conversations && chatState.conversations.length) renderChatList();
    if (editModal && !editModal.hidden && editState) { peRenderPending(); peRefresh(); }
    if (qp5DetailsToggle && qp5Details) qp5DetailsToggle.textContent = !qp5Details.hidden ? T("dash.election.hide_details", "Hide election details ▴") : T("dash.election.view_details", "View election details ▾");
    if (electionsCard && !electionsCard.hidden) { loadElectionStatus(); loadElectionCouncil(); loadElectionSummary(); }
    if (code !== placeLang) reloadPlacesIn(code);
  });

  if (document.getElementById("global-explorer-tree") || document.getElementById("public-explorer-tree")) {
    loadTreeData().then(function () {
      if (document.getElementById("global-explorer-tree")) {
        wireRootTabs("global-root-tabs", renderGlobalExplorer);
        renderGlobalExplorer(activeRoot("global-root-tabs", "earth"));
      }
      if (document.getElementById("public-explorer-tree")) {
        wireRootTabs("public-root-tabs", renderPublicExplorer);
        renderPublicExplorer(activeRoot("public-root-tabs", "zone"));
      }
    }).catch(function (err) { console.error("Failed to load dashboard explorer data", err); });
  }

  // ---- Edit Profile (2026-12-03): add now, change with approval. The tags, the "Currently:"
  // line and the reason box are hints only -- POST /api/profile/save (profile_edit_core.py)
  // decides add vs change from the saved values itself. ----
  var editBtn = document.getElementById("edit-profile-btn");
  var editModal = document.getElementById("edit-profile-modal");
  var editForm = document.getElementById("edit-profile-form");
  var editCancel = document.getElementById("edit-profile-cancel");
  var editError = document.getElementById("edit-profile-error");
  var editSuccess = document.getElementById("edit-profile-success");
  var editSubmit = document.getElementById("edit-profile-submit");
  var editReasonWrap = document.getElementById("edit-reason-wrap");
  var editReasonLabel = document.getElementById("edit-reason-label");
  var editReason = document.getElementById("edit-reason");
  var editPending = document.getElementById("edit-pending");
  var editPendingText = document.getElementById("edit-pending-text");
  var editPendingCancel = document.getElementById("edit-pending-cancel");
  function editLabel(field) {
    return { name: T("dash.edit.field_name", "name"), middle_name: T("dash.edit.field_middle_name", "middle name"),
             email: T("dash.edit.field_email", "email"), phone: T("dash.edit.field_phone", "phone") }[field] || field;
  }
  var editInputs = Array.prototype.slice.call(editForm.querySelectorAll("input[data-field]"));
  var editState = null;

  function peClean(v) { return String(v || "").replace(/\s+/g, " ").trim(); }
  function peSame(field, a, b) {
    a = peClean(a); b = peClean(b);
    if (field === "email") return a.toLowerCase() === b.toLowerCase();
    if (field === "phone") return a.replace(/\D/g, "") === b.replace(/\D/g, "");
    return a === b;
  }
  function peKind(field, value) {
    var saved = editState ? editState.values[field] : "";
    if (peSame(field, saved, value)) return null;
    return peClean(saved) ? "change" : "add";
  }
  function peSetTag(field, text, cls) {
    var tag = editForm.querySelector('[data-tag-for="' + field + '"]');
    if (!tag) return;
    tag.hidden = !text;
    tag.textContent = text || "";
    tag.className = "pe-tag" + (cls ? " " + cls : "");
  }

  function peRefresh() {
    var changes = [], adds = 0;
    editInputs.forEach(function (inp) {
      var field = inp.getAttribute("data-field");
      var kind = peKind(field, inp.value);
      var current = editForm.querySelector('[data-current-for="' + field + '"]');
      if (kind === "add") { adds++; peSetTag(field, T("dash.edit.tag_adding", "Adding · saves now"), "pe-tag-add"); }
      else if (kind === "change") {
        changes.push(editLabel(field));
        peSetTag(field, peClean(inp.value) ? T("dash.edit.tag_changing", "Changing · needs approval") : T("dash.edit.tag_removing", "Removing · needs approval"), "pe-tag-change");
      }
      else if (editState && (field === "email" || field === "phone") && editState.values[field] && !editState.verified[field]) peSetTag(field, T("dash.edit.tag_unverified", "Unverified"), "pe-tag-unverified");
      else peSetTag(field, "", "");
      if (current) {
        current.hidden = kind !== "change";
        current.textContent = kind === "change" ? T("dash.edit.currently", "Currently: {value}", { value: editState.values[field] }) : "";
      }
      inp.classList.toggle("pe-input-add", kind === "add");
      inp.classList.toggle("pe-input-change", kind === "change");
    });
    editReasonWrap.hidden = !changes.length;
    editReasonLabel.textContent = T("dash.edit.reason_for", "Reason for the {fields} change", { fields: changes.join(T("dash.edit.and", " and ")) });
    editSubmit.textContent = changes.length ? (adds ? T("dash.edit.save_and_send", "Save and send change") : T("dash.edit.send_for_approval", "Send change for approval")) : T("dash.edit.save", "Save");
    editSubmit.disabled = !changes.length && !adds;
  }

  function peRenderPending() {
    var p = editState && editState.pending;
    editPending.hidden = !p;
    if (!p) return;
    var parts = Object.keys(p.fields).map(function (f) {
      return editLabel(f) + " → " + (p.fields[f] || T("dash.edit.remove", "(remove)"));
    });
    editPendingText.textContent = T("dash.edit.waiting_for_mentor", "Waiting for a Mentor ({ref}): {changes}.", { ref: p.ref, changes: parts.join(", ") });
  }

  function peApplyState(state) {
    editState = state;
    editInputs.forEach(function (inp) { inp.value = state.values[inp.getAttribute("data-field")] || ""; });
    editReason.value = "";
    peRenderPending();
    peRefresh();
  }

  function peLoad() {
    return fetch("/api/profile/save")
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.edit.could_not_load", "Could not load your details")); return j; }); })
      .then(peApplyState)
      .catch(function (err) { editError.textContent = err.message; editError.hidden = false; });
  }

  editInputs.forEach(function (inp) { inp.addEventListener("input", peRefresh); });

  editBtn.addEventListener("click", function () {
    editError.hidden = true;
    editSuccess.hidden = true;
    editModal.hidden = false;
    peLoad();
  });
  editCancel.addEventListener("click", function () { editModal.hidden = true; });

  editPendingCancel.addEventListener("click", function () {
    editError.hidden = true;
    fetch("/api/profile/save/cancel", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("dash.edit.could_not_cancel", "Could not cancel")); return j; }); })
      .then(function (j) { peApplyState(j.state); editSuccess.textContent = T("dash.edit.request_cancelled", "Request cancelled."); editSuccess.hidden = false; })
      .catch(function (err) { editError.textContent = err.message; editError.hidden = false; });
  });

  editForm.addEventListener("submit", function (e) {
    e.preventDefault();
    editError.hidden = true;
    editSuccess.hidden = true;
    var body = { reason: editReason.value.trim() };
    // Only fields that differ from what's saved are sent -- an untouched field is never a request.
    editInputs.forEach(function (inp) {
      var field = inp.getAttribute("data-field");
      if (peKind(field, inp.value)) body[field] = inp.value.trim();
    });
    editSubmit.disabled = true;
    fetch("/api/profile/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (res) {
        return res.json().then(function (j) { return { ok: res.ok, body: j }; });
      })
      .then(function (result) {
        if (!result.ok) throw new Error(result.body.error || T("dash.edit.could_not_save", "Could not save"));
        var r = result.body, msg = [];
        if (r.saved.length) msg.push(T("dash.edit.saved_fields", "Saved: {fields}.", { fields: r.saved.map(editLabel).join(", ") }));
        if (r.queued.length) {
          msg.push(T("dash.edit.sent_for_approval", "Sent for approval ({ref}): {fields}. Your current details keep working until then.",
            { ref: r.ref, fields: r.queued.map(editLabel).join(", ") }));
        }
        peApplyState(r.state);
        editSuccess.textContent = msg.join(" ");
        editSuccess.hidden = false;
        if (window.QumanityChecklist && window.QumanityChecklist.refresh) window.QumanityChecklist.refresh();
      })
      .catch(function (err) {
        editError.textContent = err.message;
        editError.hidden = false;
        peRefresh();
      });
  });

  // ---- Profile picture (2026-10-20): self-service, uploads immediately -- unlike Edit Profile
  // above, this never goes through council approval (see profile_picture_core.py). ----
  var avatarInput = document.getElementById("pv-avatar-input");
  var avatarUploadBtn = document.getElementById("pv-avatar-upload-btn");
  var avatarEl = document.getElementById("pv-avatar");
  var avatarInitialEl = document.getElementById("pv-avatar-initial");
  var avatarErrorEl = document.getElementById("pv-avatar-error");
  if (avatarUploadBtn) {
    avatarUploadBtn.addEventListener("click", function () { avatarInput.click(); });
    avatarInput.addEventListener("change", function () {
      var file = avatarInput.files[0];
      if (!file) return;
      avatarErrorEl.hidden = true;
      var formData = new FormData();
      formData.append("picture", file);
      avatarUploadBtn.disabled = true;
      fetch("/api/profile/picture", { method: "POST", body: formData })
        .then(function (res) { return res.json().then(function (body) { return { ok: res.ok, body: body }; }); })
        .then(function (result) {
          avatarUploadBtn.disabled = false;
          if (!result.ok) throw new Error(result.body.error || T("dash.edit.could_not_upload_picture", "Could not upload picture"));
          avatarEl.style.backgroundImage = "url('/api/users/" + QM_USER_ID + "/profile-picture?v=" + Date.now() + "')";
          avatarInitialEl.hidden = true;
        })
        .catch(function (err) {
          avatarUploadBtn.disabled = false;
          avatarErrorEl.textContent = err.message;
          avatarErrorEl.hidden = false;
        });
    });
  }

  // ---- Qoins Wallet (Private tab) ----
  var walletBalanceEl = document.getElementById("qm-wallet-balance");

  function loadWallet() {
    if (!walletBalanceEl) return;
    fetch("/api/wallet/balance")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        // 2026-11-08: the always-visible card shows ONLY the Qoin count + locked-share note now
        // (Phase 1 workstream 1.5) -- the per-transaction list moved into #qm-wallet-history-modal
        // (dash_extras.js's openWalletHistoryModal()), which fetches its own history separately
        // (GET /api/wallet/history) only when actually opened, so a visitor who never opens it
        // never pays for that second request. The modal's own balance/locked-note line is mirrored
        // from this SAME response (no second /api/wallet/balance call needed when it opens).
        walletBalanceEl.textContent = N(data.balance_qoins);
        document.getElementById("qm-wallet-locked-note").hidden = !data.has_locked_share;
        var modalBalanceEl = document.getElementById("qm-wallet-modal-balance");
        var modalLockedEl = document.getElementById("qm-wallet-modal-locked-note");
        if (modalBalanceEl) modalBalanceEl.textContent = N(data.balance_qoins);
        if (modalLockedEl) modalLockedEl.hidden = !data.has_locked_share;
      })
      .catch(function (err) { console.error("Failed to load wallet", err); });
  }
  loadWallet();

  // ---- Your Karma (Private tab) — a Social Credit score, never money, separate from Qoins ----
  var karmaTotalEl = document.getElementById("qm-karma-total");

  function loadKarma() {
    if (!karmaTotalEl) return;
    fetch("/api/karma/me")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        karmaTotalEl.textContent = N(data.score.total);
        document.getElementById("qm-karma-commercial").textContent = N(data.score.commercial);
        document.getElementById("qm-karma-noncommercial").textContent = N(data.score.noncommercial);
        var list = document.getElementById("qm-karma-history-list");
        var empty = document.getElementById("qm-karma-history-empty");
        list.innerHTML = "";
        (data.history || []).forEach(function (entry) {
          var li = document.createElement("li");
          var sign = entry.points >= 0 ? "+" : "";
          li.textContent = sign + N(entry.points) + " — " + entry.reason;
          list.appendChild(li);
        });
        empty.hidden = (data.history || []).length !== 0;
      })
      .catch(function (err) { console.error("Failed to load karma", err); });
  }
  loadKarma();

  var karmaHistoryBtn = document.getElementById("qm-karma-history-btn");
  if (karmaHistoryBtn) {
    karmaHistoryBtn.addEventListener("click", function () {
      var list = document.getElementById("qm-karma-history-list");
      var empty = document.getElementById("qm-karma-history-empty");
      var showing = !list.hidden;
      list.hidden = showing;
      empty.hidden = showing || list.children.length !== 0;
    });
  }

  // ---- Village Council Elections (Public → Village sub-tab) ----
  var electionsCard = document.getElementById("qm-elections-card");
  var lastElectionEligibility = null;

  // 2026-12-02 (Q-Punch 5-profile widget): Mentor/Manager/Agent are static placeholder seats
  // (no backend data, see templates/dashboard.html); Nayak/Nayika are the two real seats, filled
  // in from whichever village_council row is both this cycle's own zodiac sign AND currently
  // "leadership" status (council_term_status() in election_core.py) -- i.e. the sign's actually-
  // serving winner, not necessarily THIS year's row, since a sign's own cycle is still in
  // nomination/voting (and therefore has no winner yet) for most of its own month. Needs both
  // /api/election/status (for the cycle's sign) and /api/election/council (for the roster), which
  // load independently, so each loader below just calls this again once its own data lands.
  var lastElectionCycle = null;
  var lastElectionCouncilRows = null;
  function electionPhaseLabel(status) {
    return { nomination: T("dash.election.phase_nomination", "nomination"), voting: T("dash.election.phase_voting", "voting"),
             closed: T("dash.election.phase_closed", "closed") }[status] || status;
  }
  function renderQp5Seats() {
    if (!lastElectionCycle) return;
    var sign = lastElectionCycle.zodiac_sign;
    var seat = (lastElectionCouncilRows || [])
      .filter(function (s) { return s.zodiac_sign === sign && s.term_status === "leadership"; })
      .sort(function (a, b) { return b.year - a.year; })[0] || null;
    function fill(prefix, role, name) {
      var nameEl = document.getElementById(prefix + "-name");
      var badgeEl = document.getElementById(prefix + "-badge");
      if (!nameEl || !badgeEl) return;
      nameEl.textContent = name || T("dash.election.seat_empty", "Seat empty");
      nameEl.classList.toggle("qp5-name--empty", !name);
      badgeEl.textContent = name ? T("dash.election.active_role", "Active {role}", { role: role })
        : lastElectionCycle.status === "nomination" ? T("dash.election.nomination_open", "Nomination open")
        : lastElectionCycle.status === "voting" ? T("dash.election.voting_now", "Voting now")
        : T("dash.election.awaiting_results", "Awaiting results");
    }
    fill("qp5-nayak", T("dash.election.nayak", "Nayak"), seat && seat.male_head_name);
    fill("qp5-nayika", T("dash.election.nayika", "Nayika"), seat && seat.female_head_name);
  }

  var qp5DetailsToggle = document.getElementById("qp5-details-toggle");
  var qp5Details = document.getElementById("qp5-details");
  if (qp5DetailsToggle && qp5Details) {
    qp5DetailsToggle.addEventListener("click", function () {
      var opening = qp5Details.hidden;
      qp5Details.hidden = !opening;
      qp5DetailsToggle.setAttribute("aria-expanded", String(opening));
      qp5DetailsToggle.textContent = opening ? T("dash.election.hide_details", "Hide election details ▴") : T("dash.election.view_details", "View election details ▾");
    });
  }

  function loadElectionCandidates() {
    fetch("/api/election/candidates")
      .then(function (r) { return r.json(); })
      .then(function (candidates) {
        var container = document.getElementById("qm-election-candidates");
        var empty = document.getElementById("qm-election-candidates-empty");
        container.innerHTML = "";
        if (candidates.restricted) {
          empty.hidden = false;
          empty.textContent = candidates.your_sign
            ? T("dash.election.candidates_restricted", "This cycle's candidates are only shown to members born under {sign}.", { sign: signLabel(candidates.cycle_sign) })
            : T("dash.election.sign_in_to_see", "Sign in to see this cycle's candidates.");
          return;
        }
        var total = (candidates.male || []).length + (candidates.female || []).length;
        empty.hidden = total !== 0;
        empty.textContent = T("dash.election.no_candidates", "No approved candidates yet.");

        ["male", "female"].forEach(function (gender) {
          (candidates[gender] || []).forEach(function (c) {
            var row = document.createElement("div");
            row.className = "qm-candidate-row";
            var karmaTotal = c.karma ? c.karma.total : 0;
            var report = document.createElement("div");
            report.className = "qm-candidate-report";
            var head = document.createElement("strong");
            head.textContent = c.name;
            report.appendChild(head);
            report.appendChild(document.createTextNode(
              " (" + genderLabel(gender) + ") · " + T("dash.election.karma_score", "Karma Score: {n}", { n: karmaTotal })
            ));
            var dl = document.createElement("dl");
            [
              [T("dash.election.why_running", "Why running"), c.form_reason || c.manifest || ""],
              [T("dash.election.why_vote_for_me", "Why vote for me"), c.form_why_vote || ""],
              [T("dash.election.what_ill_change", "What I'll change"), c.form_changes || ""],
            ].concat(c.form_past_work ? [[T("dash.election.past_work", "Past work"), c.form_past_work]] : [])
              .forEach(function (pair) {
                var dt = document.createElement("dt");
                dt.textContent = pair[0];
                var dd = document.createElement("dd");
                dd.textContent = pair[1];
                dl.appendChild(dt);
                dl.appendChild(dd);
              });
            report.appendChild(dl);
            row.appendChild(report);

            var eligibility = lastElectionEligibility;
            var canVote = eligibility && eligibility.can_vote && eligibility.voted_genders.indexOf(gender) === -1;
            if (canVote) {
              var btn = document.createElement("button");
              btn.type = "button";
              btn.className = "qm-btn qm-btn-ghost";
              btn.textContent = T("dash.election.vote", "Vote");
              btn.addEventListener("click", function () {
                fetch("/api/election/vote", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ candidate_user_id: c.user_id, gender: gender }),
                })
                  .then(function (res) { return res.json().then(function (body) { return { ok: res.ok, body: body }; }); })
                  .then(function (result) {
                    if (!result.ok) throw new Error(result.body.error || T("dash.election.could_not_vote", "Could not vote"));
                    loadElectionStatus();
                    loadElectionCandidates();
                    loadElectionSummary();
                  })
                  .catch(function (err) { alert(err.message); });
              });
              row.appendChild(btn);
            }
            container.appendChild(row);
          });
        });
      })
      .catch(function (err) { console.error("Failed to load candidates", err); });
  }

  function loadElectionCouncil() {
    fetch("/api/election/council")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var list = document.getElementById("qm-election-council");
        var empty = document.getElementById("qm-election-council-empty");
        list.innerHTML = "";
        empty.hidden = data.council.length !== 0;
        lastElectionCouncilRows = data.council;
        renderQp5Seats();
        data.council.forEach(function (seat) {
          var li = document.createElement("li");
          li.textContent = T("dash.election.council_row", "{sign} {year} — Nayak: {nayak}, Nayika: {nayika} ({status})", {
            sign: signLabel(seat.zodiac_sign), year: String(seat.year), nayak: seat.male_head_name || "—",
            nayika: seat.female_head_name || "—", status: seat.term_status,
          });
          list.appendChild(li);
        });
      })
      .catch(function (err) { console.error("Failed to load council", err); });
  }

  function loadElectionStatus() {
    fetch("/api/election/status")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        lastElectionEligibility = data.eligibility;
        lastElectionCycle = data.cycle;
        renderQp5Seats();
        document.getElementById("qm-election-sign").textContent = signLabel(data.cycle.zodiac_sign) + " (" + elementLabel(data.cycle.element) + ")";
        document.getElementById("qm-election-phase").textContent = electionPhaseLabel(data.cycle.status);
        document.getElementById("qm-election-window").textContent =
          T("dash.election.window", "Nomination {n_start} – {n_end} · Voting {v_start} – {v_end}", {
            n_start: data.cycle.nomination_start, n_end: data.cycle.nomination_end,
            v_start: data.cycle.voting_start, v_end: data.cycle.voting_end,
          });
        // The 4-week rhythm and what THIS member should do (same guide as Q-Punch and the phone app).
        var guideEl = document.getElementById("qm-election-guide");
        if (!guideEl) {
          guideEl = document.createElement("p");
          guideEl.id = "qm-election-guide";
          guideEl.className = "qp-elec-guide";
          document.getElementById("qm-election-window").insertAdjacentElement("afterend", guideEl);
        }
        if (data.guide) {
          var wk = (data.weeks || []).filter(function (w) { return w.week === data.week; })[0];
          guideEl.textContent = (data.guide.action ? "📣 " : "ℹ️ ") + T("dash.election.week_of_4", "Week {n} of 4", { n: data.week }) +
            (wk ? " · " + wk.title : "") + " — " + data.guide.text;
          guideEl.classList.toggle("is-action", !!data.guide.action);
        }

        var nominateBlock = document.getElementById("qm-election-nominate-block");
        var nominateNote = document.getElementById("qm-election-nominate-note");
        nominateBlock.hidden = !data.eligibility.can_nominate;
        if (data.eligibility.already_nominated) {
          nominateNote.textContent = T("dash.election.already_nominated", "You've submitted a nomination for this cycle.");
          nominateNote.hidden = false;
        } else if (!data.eligibility.can_nominate && data.eligibility.nominate_reason) {
          nominateNote.textContent = data.eligibility.nominate_reason;
          nominateNote.hidden = false;
        } else {
          nominateNote.hidden = true;
        }
        loadElectionCandidates();
      })
      .catch(function (err) { console.error("Failed to load election status", err); });
  }

  // 2026-10-28 (Q-Punch transparency): turnout while voting is open, a results bar chart once the
  // cycle closes, and the 4-week progress strip. election_core.election_summary() already backs
  // the Q-Punch POPUP's own electionBlock() (static/js/board.js, via GET /api/qpunch/<level>) in
  // plain text -- turnout as a sentence, winners/candidates as a "N votes" suffix, no chart -- but
  // GET /api/election/summary, the dedicated endpoint for this same data, was never called from
  // the main board page at all. This reuses .qp-elec-weeks/.qp-elec-week (board.js's own classes
  // for the identical concept) rather than inventing a second visual language for it.
  function renderElectionWeeks(summary) {
    var box = document.getElementById("qm-election-weeks");
    box.innerHTML = "";
    var tl = el("div", "qp-elec-weeks");
    (summary.weeks || []).forEach(function (w) {
      var s = el("div", "qp-elec-week" + (w.week === summary.week ? " is-now" : w.week < summary.week ? " is-done" : ""));
      s.appendChild(el("b", "", w.week < summary.week ? "✓" : String(w.week)));
      s.appendChild(el("span", "", w.title));
      tl.appendChild(s);
    });
    box.appendChild(tl);
  }

  function renderElectionTurnout(summary) {
    var box = document.getElementById("qm-election-turnout");
    if (summary.status === "nomination") { box.hidden = true; return; }
    box.hidden = false;
    var pct = summary.eligible_voters > 0 ? Math.round((summary.turnout / summary.eligible_voters) * 100) : 0;
    document.getElementById("qm-election-turnout-text").textContent =
      T("dash.election.turnout", "👥 Turnout: {voted} / {eligible} eligible voted ({pct}%)",
        { voted: summary.turnout, eligible: summary.eligible_voters, pct: pct });
    document.getElementById("qm-election-turnout-fill").style.width = pct + "%";
    var note = document.getElementById("qm-election-turnout-note");
    note.textContent = summary.status === "closed"
      ? T("dash.election.voting_closed", "Voting closed — final turnout for {sign} {year}.", { sign: signLabel(summary.sign), year: String(summary.year) })
      : T("dash.election.counted_live", "Votes are counted live — results stay sealed until voting closes.");
  }

  function renderElectionResults(summary) {
    var box = document.getElementById("qm-election-results");
    if (summary.status !== "closed") { box.hidden = true; return; }
    box.hidden = false;
    var body = document.getElementById("qm-election-results-body");
    body.innerHTML = "";
    var winners = summary.winners || {};
    ["male", "female"].forEach(function (gender) {
      var cands = (summary.candidates && summary.candidates[gender]) || [];
      if (!cands.length) return;
      var maxVotes = Math.max.apply(null, cands.map(function (c) { return c.votes || 0; }).concat([1]));
      var seat = gender === "male" ? T("dash.election.nayak", "Nayak") : T("dash.election.nayika", "Nayika");
      body.appendChild(el("h4", "qp-results-seat", seat + (winners[gender] ? " — " + winners[gender] : "")));
      cands.slice().sort(function (a, b) { return (b.votes || 0) - (a.votes || 0); }).forEach(function (c) {
        var votes = c.votes || 0;
        var row = el("div", "qp-results-row");
        row.appendChild(el("span", "qp-results-name", c.name));
        var bar = el("div", "qp-results-bar");
        var fill = el("div", "qp-results-fill");
        fill.style.width = Math.round((votes / maxVotes) * 100) + "%";
        bar.appendChild(fill);
        row.appendChild(bar);
        row.appendChild(el("span", "qp-results-count", votes === 1 ? T("dash.election.one_vote", "1 vote") : T("dash.election.n_votes", "{n} votes", { n: votes })));
        body.appendChild(row);
      });
    });
  }

  function loadElectionSummary() {
    fetch("/api/election/summary")
      .then(function (r) { return r.json(); })
      .then(function (summary) {
        renderElectionWeeks(summary);
        renderElectionTurnout(summary);
        renderElectionResults(summary);
      })
      .catch(function (err) { console.error("Failed to load election summary", err); });
  }

  if (electionsCard) {
    loadElectionStatus();
    loadElectionCouncil();
    loadElectionSummary();

    var nominateForm = document.getElementById("qm-election-nominate-form");
    nominateForm.addEventListener("submit", function (e) {
      e.preventDefault();
      fetch("/api/election/nominate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reason: document.getElementById("qm-election-reason").value.trim(),
          why_vote: document.getElementById("qm-election-why-vote").value.trim(),
          changes: document.getElementById("qm-election-changes").value.trim(),
          past_work: document.getElementById("qm-election-past-work").value.trim(),
        }),
      })
        .then(function (res) { return res.json().then(function (body) { return { ok: res.ok, body: body }; }); })
        .then(function (result) {
          if (!result.ok) throw new Error(result.body.error || T("dash.election.could_not_nominate", "Could not submit nomination"));
          loadElectionStatus();
        })
        .catch(function (err) { alert(err.message); });
    });
  }

  // ---- Post Testing cycle admin panel (2026-10-17, docs/test_cycle_design.md) -- the markup
  // only exists in the page at all when is_admin was true at render time (dashboard.html's own
  // {% if is_admin %} gate), so every element here guards with `if (!el) return` exactly like
  // the wallet/karma loaders above -- a non-admin viewer's page simply has none of these ids.
  var testCycleCard = document.getElementById("qm-testcycle-card");

  function loadTestCycle() {
    if (!testCycleCard) return;
    fetch("/api/admin/test-cycle/panel")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var w = data.window;
        var empty = document.getElementById("qm-testcycle-empty");
        var body = document.getElementById("qm-testcycle-body");
        var renewBtn = document.getElementById("qm-testcycle-renew-btn");
        var stopBtn = document.getElementById("qm-testcycle-stop-btn");
        var startBtn = document.getElementById("qm-testcycle-start-btn");
        empty.hidden = !!w;
        body.hidden = !w;
        renewBtn.hidden = !w || w.status !== "active";
        stopBtn.hidden = !w || w.status !== "active";
        startBtn.hidden = !!w && w.status === "active";
        if (!w) return;
        document.getElementById("qm-testcycle-status").textContent = w.status;
        document.getElementById("qm-testcycle-count").textContent = w.demo_user_count;
        document.getElementById("qm-testcycle-posts").textContent = data.posts_this_month;
        document.getElementById("qm-testcycle-votes").textContent = data.votes_this_month;
        try {
          var start = new Date(w.start_date), end = new Date(w.end_date);
          document.getElementById("qm-testcycle-window-start").textContent = start.toLocaleDateString();
          document.getElementById("qm-testcycle-window-end").textContent = end.toLocaleDateString();
        } catch (e) { /* malformed date -- leave blank rather than crash the whole panel */ }
        try {
          var dist = JSON.parse(w.vote_distribution);
          document.getElementById("qm-testcycle-dist").textContent =
            Object.keys(dist).map(function (k) { return Math.round(dist[k] * 100) + "% " + k; }).join(", ");
        } catch (e) { document.getElementById("qm-testcycle-dist").textContent = w.vote_distribution; }
      })
      .catch(function (err) { console.error("Failed to load test cycle panel", err); });
  }
  loadTestCycle();

  function testCycleAction(url, confirmMsg) {
    if (confirmMsg && !window.confirm(confirmMsg)) return;
    var errEl = document.getElementById("qm-testcycle-error");
    fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { return r.json().then(function (body) { return { ok: r.ok, body: body }; }); })
      .then(function (result) {
        if (!result.ok) throw new Error(result.body.error || T("dash.admin.could_not_complete", "Could not complete that action"));
        errEl.hidden = true;
        loadTestCycle();
      })
      .catch(function (err) { errEl.textContent = err.message; errEl.hidden = false; });
  }
  if (testCycleCard) {
    var renewBtnEl = document.getElementById("qm-testcycle-renew-btn");
    var stopBtnEl = document.getElementById("qm-testcycle-stop-btn");
    var startBtnEl = document.getElementById("qm-testcycle-start-btn");
    if (renewBtnEl) renewBtnEl.addEventListener("click", function () { testCycleAction("/api/admin/test-cycle/renew"); });
    if (stopBtnEl) stopBtnEl.addEventListener("click", function () {
      testCycleAction("/api/admin/test-cycle/stop", T("dash.admin.stop_test_window", "Stop the active Post Testing window? Demo users are not retired by this."));
    });
    if (startBtnEl) startBtnEl.addEventListener("click", function () { testCycleAction("/api/admin/test-cycle/start"); });
  }

  // ---- Admin member export (2026-10-18) -- same is_admin gating as the Post Testing panel
  // above: the markup only exists when is_admin was true at render time, so every lookup here
  // guards with the same `if (!el) return` pattern.
  var memberExportCard = document.getElementById("qm-memberexport-card");
  if (memberExportCard) {
    var meLevel = document.getElementById("qm-memberexport-level");
    var meLocField = document.getElementById("qm-memberexport-locid-field");
    var meLocInput = document.getElementById("qm-memberexport-locid");
    var mePeriod = document.getElementById("qm-memberexport-period");
    var meErr = document.getElementById("qm-memberexport-error");
    var meResults = document.getElementById("qm-memberexport-results");
    var meCount = document.getElementById("qm-memberexport-count");
    var meTbody = document.getElementById("qm-memberexport-tbody");

    function meToggleLocField() { meLocField.hidden = meLevel.value === "earth"; }
    meToggleLocField();
    meLevel.addEventListener("change", meToggleLocField);

    function meQueryString() {
      var params = new URLSearchParams();
      params.set("level", meLevel.value);
      if (meLevel.value !== "earth" && meLocInput.value.trim()) params.set("location_id", meLocInput.value.trim());
      params.set("period", mePeriod.value);
      return params.toString();
    }

    document.getElementById("qm-memberexport-preview-btn").addEventListener("click", function () {
      meErr.hidden = true;
      meResults.hidden = true;
      if (meLevel.value !== "earth" && !meLocInput.value.trim()) {
        meErr.textContent = T("dash.admin.enter_location_id", "Enter a Location ID, or choose Earth (everyone).");
        meErr.hidden = false;
        return;
      }
      fetch("/api/admin/users/export?" + meQueryString())
        .then(function (r) { return r.json().then(function (body) { return { ok: r.ok, body: body }; }); })
        .then(function (result) {
          if (!result.ok) throw new Error(result.body.error || T("dash.admin.could_not_load_members", "Could not load members"));
          meTbody.innerHTML = "";
          result.body.members.forEach(function (m) {
            var tr = document.createElement("tr");
            [m.private_id, m.account_id, m.name, m.location, m.created_at].forEach(function (val) {
              var td = document.createElement("td");
              td.textContent = val || "";
              tr.appendChild(td);
            });
            meTbody.appendChild(tr);
          });
          meCount.textContent = result.body.count === 1 ? T("dash.admin.one_member_found", "1 member found.") : T("dash.admin.n_members_found", "{n} members found.", { n: result.body.count });
          meResults.hidden = false;
        })
        .catch(function (err) { meErr.textContent = err.message; meErr.hidden = false; });
    });

    document.getElementById("qm-memberexport-csv-btn").addEventListener("click", function () {
      meErr.hidden = true;
      if (meLevel.value !== "earth" && !meLocInput.value.trim()) {
        meErr.textContent = T("dash.admin.enter_location_id", "Enter a Location ID, or choose Earth (everyone).");
        meErr.hidden = false;
        return;
      }
      window.location.href = "/api/admin/users/export.csv?" + meQueryString();
    });
  }

  // The Admin Panel queue (2026-10-18 .. 2026-12-03) moved to the Back Office: static/js/office.js.
})();
