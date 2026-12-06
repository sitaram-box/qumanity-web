/**
 * family_tree.js — the Family Tree tab. Two modes (2026-12-02, Family Tree overhaul Step 3):
 *   - FULL TREE (the default, window.QMFamilyTree.showFullTree()): every unit and person the
 *     viewer's kinship walk reaches, laid out by generation -- see renderFullTree() below.
 *   - FOCUS (window.QMFamilyTree.showTree(groupId)): one unit's own neighborhood, opened by
 *     clicking a unit in the full tree, with "🌳 Full tree" to come back. Everything from here down
 *     to the ---- Full Tree ---- section describes this mode, unchanged except that a unit the
 *     viewer isn't a member of now opens read-only (no chat, Members, Leave or add buttons).
 *
 * Focus mode, as written 2026-10-20: the Nuclear Family Node neighborhood view. A unit IS a couple, so
 * there is no DAG to flatten here the way the old per-person tree needed (Phase 2's composite-
 * couple merge is gone): GET /api/family/node/<group_id>/neighborhood already returns exactly
 * three fixed rows -- up to 2 parent units above, the current unit in the middle, its unmarried
 * children and child units below -- so this just places them directly, no d3.hierarchy()/d3.tree()
 * layout algorithm needed. Clicking a parent OR child unit re-centers the view by fetching ITS
 * neighborhood; the current (middle) unit is never clickable to navigate. Exposes
 * window.QMFamilyTree.showTree(groupId) for family.js's group list to call into (name kept for
 * compatibility with the existing call site).
 *
 * Explicit tree growth (2026-10-20): the top row always shows exactly 2 slots (husband/wife side)
 * -- a real unit card if neighborhood_for_group() found one, else a dashed "+ Add Father's/
 * Mother's Family" button. The bottom row always appends a trailing dashed "+ Add Child" button
 * after any real children. A dashed "+ Add Sibling" button sits beside the SPOUSE's parents' card
 * specifically (only once that card is real) -- an in-law is structurally a child of the spouse's
 * parents' unit, not a peer of the viewer, so it is never placed beside the self card.
 */
(function () {
  "use strict";
  var container = document.getElementById("family-tree-container");
  if (!container || typeof d3 === "undefined") return;

  var summaryEl = document.getElementById("family-activated-summary");
  var svgEl = document.getElementById("ft-svg");
  var backBtn = document.getElementById("ft-back-btn");

  // UNIT_W/SINGLE_W below are the MINIMUM/default widths, not fixed ones any more (Phase 2,
  // 2026-11-01, dynamic node sizing -- see sizeUnitCard()/sizeSingleCard()). UNIT_H/CARD_GAP stay
  // truly fixed: UNIT_H is every card's TOP edge offset from its own center (never moves -- a
  // card only ever grows DOWNWARD to fit extra wrapped lines, see renderUnitCard()/
  // renderPersonCard()'s own notes), and CARD_GAP is the fixed horizontal gap within a row.
  var UNIT_W = 230, UNIT_H = 60, SINGLE_W = 130, CARD_GAP = 50, ROW_GAP = 70, AVATAR_R = 11;
  var MAX_UNIT_HALF_W = 160, MAX_SINGLE_W = 190, PERSON_PAD = 16, LINE_H = 14;
  // 2026-12-03 (Step 3): every person card has one more line under the name -- the Public ID of a
  // linked member, or a "Link member" button / "Not on Qumanity" for a placeholder.
  var ID_H = 16;

  // Localization (plan Step 7): T(key, English, vars) reads the current language at call time;
  // the tree redraws on "qm-lang" (see the end of this file). Area "family". Kinship names
  // ("Paternal Grandmother", "My Parents") come from the server already in the viewer's language.
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function N(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : String(n); }

  function api(url, body) {
    var opt = body !== undefined ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    return fetch(url, opt).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || T("family.tree.error", "Something went wrong")); return j; }); });
  }

  // view (2026-12-03, Step 3): "close" = the compact Close family view (owner decision 5), the
  // default; "everyone" = the whole reachable tree as before. expanded = which +/- handles are
  // open ("up:<group>:<side>" shows that founder's parents, "down:<group>" that unit's children).
  // Both are this viewer's own conveniences, kept in localStorage when it's available.
  function loadPref(key, fallback) {
    try { var v = window.localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
  }
  function savePref(key, value) {
    try { window.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private mode: keep it in memory */ }
  }
  var PREF_VIEW = "qm.familyTree.view", PREF_EXPANDED = "qm.familyTree.expanded";
  var state = {
    mode: "full", currentGroupId: null, isMember: false, lastTree: null,
    view: loadPref(PREF_VIEW, "close") === "everyone" ? "everyone" : "close",
    expanded: loadPref(PREF_EXPANDED, {}) || {},
  };
  var fullBtn = document.getElementById("ft-full-btn");
  var membersBtnEl = document.getElementById("ft-members-btn");
  var leaveBtnEl = document.getElementById("ft-leave-btn");

  function personLabel(person) {
    return person.name + (person.is_deceased ? " 🕊️" : "");
  }

  function unitSubtitle(unit) {
    // A unit the viewer can see but isn't a member of (2026-12-02): its chat roster count would
    // read as "0 members" for a grandparents' unit nobody has joined -- say what it is instead.
    if (unit.is_member === false) return T("family.tree.view_only", "View only");
    var n = unit.members || 0;
    return n === 1 ? T("family.tree.one_member", "{n} member", { n: N(n) }) : T("family.tree.members_count", "{n} members", { n: N(n) });
  }

  // ---- Dynamic node sizing (Phase 2, 2026-11-01): real browser text measurement (Canvas
  // measureText(), the work order's own suggestion) against the SAME font every .ft-card text
  // element actually renders with (read live off <body>, not a hardcoded guess) -- never a fixed
  // pixels-per-character estimate. A name that still doesn't fit at MAX_UNIT_HALF_W/MAX_SINGLE_W
  // wraps onto additional lines (never truncated, never has a middle name/surname silently
  // dropped) and the card grows DOWNWARD to fit them; a short name never forces a wide card. ----
  var _measureCtx = document.createElement("canvas").getContext("2d");
  var _BASE_FONT_FAMILY = (window.getComputedStyle(document.body).fontFamily) || "Inter, system-ui, sans-serif";

  function fontSpec(px, weight) { return (weight || 400) + " " + px + "px " + _BASE_FONT_FAMILY; }
  function textWidth(text, font) { _measureCtx.font = font; return _measureCtx.measureText(text || "").width; }

  function wrapText(text, font, maxWidth) {
    var words = (text || "").split(/\s+/).filter(Boolean);
    if (!words.length) return [""];
    var lines = [], current = words[0];
    for (var i = 1; i < words.length; i++) {
      var attempt = current + " " + words[i];
      if (textWidth(attempt, font) <= maxWidth) { current = attempt; } else { lines.push(current); current = words[i]; }
    }
    lines.push(current);
    return lines;
  }

  // One line if it already fits maxWidth, else wrapped across as many as it needs.
  function personLines(person, maxWidth, font) {
    var label = person ? personLabel(person) : T("family.tree.add_short", "+ Add");
    if (textWidth(label, font) <= maxWidth) return { lines: [label], width: textWidth(label, font) };
    var lines = wrapText(label, font, maxWidth);
    return { lines: lines, width: Math.max.apply(null, lines.map(function (l) { return textWidth(l, font); })) };
  }

  function sizeUnitCard(unit) {
    var font = fontSpec(12, 400);
    var husband = personLines(unit.husband, MAX_UNIT_HALF_W - PERSON_PAD, font);
    var wife = personLines(unit.wife, MAX_UNIT_HALF_W - PERSON_PAD, font);
    var halfW = Math.max(UNIT_W / 2, husband.width + PERSON_PAD, wife.width + PERSON_PAD);
    var extraLines = Math.max(husband.lines.length, wife.lines.length, 1) - 1;
    return { width: halfW * 2, height: UNIT_H + extraLines * LINE_H + ID_H, husbandLines: husband.lines, wifeLines: wife.lines };
  }

  function sizeSingleCard(person) {
    var font = fontSpec(12, 400);
    var res = personLines(person, MAX_SINGLE_W - PERSON_PAD, font);
    var width = Math.max(SINGLE_W, res.width + PERSON_PAD);
    return { width: width, height: UNIT_H * 0.7 + (res.lines.length - 1) * LINE_H + ID_H, lines: res.lines };
  }

  // ---- Avatars: window.QMAvatar.render() (static/js/avatar.js), the SAME function every other
  // surface (chat, Qmail, board, admin) uses -- embedded via <foreignObject>, since SVG has no
  // <img>/<div> of its own to render QMAvatar's real HTMLElement output directly. ----
  function renderAvatar(parent, person, cx, cy, r) {
    if (!person || !window.QMAvatar) return;
    var size = r * 2;
    var fo = parent.append("foreignObject").attr("class", "ft-avatar")
      .attr("x", cx - r).attr("y", cy - r).attr("width", size).attr("height", size);
    var body = fo.append("xhtml:div").style("width", size + "px").style("height", size + "px");
    body.node().appendChild(QMAvatar.render(person, size));
  }

  // ---- Layout: fixed 3 rows, centered on x=0. A single generic row-layout function (mixed
  // widths, centered) now covers all three rows. Every item's height is its own TOP-edge-fixed
  // card growing downward (see sizeUnitCard()/sizeSingleCard()), so only width affects horizontal
  // placement here -- height is carried through for renderNeighborhood()'s own row-to-row and
  // connector math below, never used for x positioning. ----
  function layoutRow(items, y) {
    if (!items.length) return [];
    var totalW = items.reduce(function (sum, it) { return sum + it.width; }, 0) + (items.length - 1) * CARD_GAP;
    var x = -totalW / 2;
    return items.map(function (it) {
      var cx = x + it.width / 2;
      x += it.width + CARD_GAP;
      var out = { x: cx, y: y, width: it.width, height: it.height, kind: it.kind, data: it.data };
      if (it.role) out.role = it.role;
      if (it.side) out.side = it.side;
      if (it.targetGroupId !== undefined) out.targetGroupId = it.targetGroupId;
      if (it.contextGroupId !== undefined) out.contextGroupId = it.contextGroupId;
      if (it.lines) out.lines = it.lines;
      if (it.husbandLines) out.husbandLines = it.husbandLines;
      if (it.wifeLines) out.wifeLines = it.wifeLines;
      return out;
    });
  }

  // 2026-11-01 (Phase 2): the dashed "+ Add Sibling"/"+ Add Child" tree-level buttons are gone --
  // both actions now live on the clicked PERSON's own Profile Card instead (see openProfileCard()
  // below), which is exactly as reachable: click either founder shown here (or anyone in the
  // bottom row) and use the card's own button. "+ Add Father's/Mother's Family" stays -- a
  // structurally different action (filling an EMPTY top-level slot), not tied to any one person.
  function buildTopRowItems(nbh) {
    var bySide = {};
    (nbh.parent_groups || []).forEach(function (g) { bySide[g.side] = g; });
    // A read-only (non-member) unit gets no "+ Add" slots -- only its members can grow it.
    var addSlot = function (side) { return nbh.is_member === false ? null : { kind: "add-parents", side: side, width: UNIT_W, height: UNIT_H }; };
    var husbandItem = bySide.husband
      ? Object.assign({ kind: "unit", data: bySide.husband, role: "husband" }, sizeUnitCard(bySide.husband))
      : addSlot("husband");
    var wifeItem = bySide.wife
      ? Object.assign({ kind: "unit", data: bySide.wife, role: "wife" }, sizeUnitCard(bySide.wife))
      : addSlot("wife");
    return [husbandItem, wifeItem].filter(Boolean);
  }

  function buildBottomRowItems(nbh) {
    return (nbh.child_groups || []).map(function (g) { return Object.assign({ kind: "unit", data: g }, sizeUnitCard(g)); })
      .concat((nbh.unmarried_children || []).map(function (p) {
        return Object.assign({ kind: "person", data: p, contextGroupId: nbh.group_id }, sizeSingleCard(p));
      }));
  }

  // ---- Rendering ----
  // Color encodes the relation this card has to the CURRENT unit (role: 'self' | 'husband' |
  // 'wife' | undefined for a child unit): self = navy, husband's ascending line = saffron, wife's
  // ascending line = gold -- replaces the old text labels ("Father's Family" etc.), which the
  // group-name header (below) now occupies instead.
  function roleClass(role) {
    if (role === "self") return "is-self";
    if (role === "husband") return "is-husband-side";
    if (role === "wife") return "is-wife-side";
    return "";
  }

  // height/husbandLines/wifeLines come from sizeUnitCard() (buildTopRowItems()/buildBottomRowItems()
  // already computed them once; never re-measured here). The rect's TOP edge is always -UNIT_H/2,
  // same pixel position as the original fixed-UNIT_H design -- a card only ever grows DOWNWARD to
  // fit extra wrapped lines, so title/avatar/first line of text sit exactly where they always did
  // and only the subtitle/divider/bottom edge/chat-icon-row move down to match the real height.
  // showChat/readOnly (2026-12-02): 💬 only on units the viewer is a member of (chat stays
  // member-only); readOnly opens this unit's people's Profile Cards without edit/add actions.
  function renderUnitCard(group, unit, width, height, isSelf, role, husbandLines, wifeLines, showChat, readOnly) {
    var topY = -UNIT_H / 2;
    var rectCls = "ft-unit-rect" + (unit.is_dormant ? " is-dormant" : "") + (" " + roleClass(role)).trimEnd();
    group.append("rect").attr("class", rectCls)
      .attr("x", -width / 2).attr("y", topY).attr("width", width).attr("height", height).attr("rx", 12);
    group.append("text").attr("class", "ft-unit-title").attr("y", topY - 10).text(unit.name);
    group.append("text").attr("class", "ft-unit-subtitle").attr("y", topY + height + 16).text(unitSubtitle(unit));

    renderPersonHalf(group, unit.husband, -width / 4, unit.group_id, husbandLines, readOnly);
    renderPersonHalf(group, unit.wife, width / 4, unit.group_id, wifeLines, readOnly);
    group.append("line").attr("class", "ft-unit-divider").attr("x1", 0).attr("x2", 0)
      .attr("y1", topY + 8).attr("y2", topY + height - 8);

    // 2026-10-27: the SELF card's own click opens its chat directly (see the click-wiring below)
    // -- but a neighbor unit card's click still NAVIGATES (re-centers the tree there), since
    // losing that would make a multi-generation tree unusable. This icon is the explicit
    // "open this neighbor's chat without navigating away" escape hatch. 2026-11-25: it no longer
    // opens a chat panel INSIDE this tab -- see goToFamilyChat()'s own comment -- so the <title>
    // tooltip now says where it's actually taking you.
    if (showChat) {
      var chatIcon = group.append("g").attr("class", "ft-chat-icon")
        .attr("transform", "translate(" + (width / 2 - 18) + "," + (topY + 18) + ")")
        .on("click", function (event) {
          event.stopPropagation();
          goToFamilyChat(unit.group_id);
        });
      chatIcon.append("title").text(T("family.tree.join_chat", "Join Chat"));
      chatIcon.append("circle").attr("r", 13);
      chatIcon.append("text").attr("class", "ft-chat-icon-glyph").attr("y", 5).text("💬");
    }
  }

  // 2026-11-01 (Phase 2): every individual person -- claimed or not -- is now clickable, opening
  // the Profile Card (replaces the old unclaimed-only openEditModal()). contextGroupId is whichever
  // unit this person was rendered as part of here -- the Profile Card's own "+ Add Child" passes it
  // straight through as add_child_to_node()'s group_id, so it never has to guess which of a
  // person's own units (if they founded more than one) a new child belongs to. lines (from
  // sizeUnitCard()) is this person's own pre-measured, possibly-wrapped label.
  function renderPersonHalf(group, person, offsetX, contextGroupId, lines, readOnly) {
    var cls = "ft-person" + (!person || !person.claimed ? " is-empty" : "")
      + (person && person.is_deceased ? " is-deceased" : "") + (person && person.is_viewer ? " is-viewer" : "");
    var p = group.append("g").attr("class", cls).attr("transform", "translate(" + offsetX + ",0)");
    renderAvatar(p, person, 0, -12, AVATAR_R);
    var textEl = p.append("text");
    var nameLines = lines && lines.length ? lines : [person ? personLabel(person) : T("family.tree.add_short", "+ Add")];
    nameLines.forEach(function (line, i) {
      textEl.append("tspan").attr("x", 0).attr("y", 18 + i * LINE_H).text(line);
    });
    renderIdLine(p, person, 18 + nameLines.length * LINE_H + 2, contextGroupId, readOnly);
    if (person) {
      p.style("cursor", "pointer").on("click", function (event) {
        event.stopPropagation();
        openProfileCard(person, contextGroupId, readOnly);
      });
    }
  }

  // Same growth rule as renderUnitCard(): the rect's top edge stays fixed at -UNIT_H*0.35, only
  // the bottom grows to fit wrapped lines.
  function renderPersonCard(group, person, width, height, contextGroupId, lines, readOnly) {
    var topY = -UNIT_H * 0.35;
    var cls = "ft-single-rect" + (person.is_deceased ? " is-deceased" : "") + (!person.claimed ? " is-empty" : "") + (person.is_viewer ? " is-viewer" : "");
    group.append("rect").attr("class", cls)
      .attr("x", -width / 2).attr("y", topY).attr("width", width).attr("height", height).attr("rx", 10);
    renderAvatar(group, person, 0, topY + 12, AVATAR_R * 0.8);
    var textEl = group.append("text").attr("class", person.claimed ? null : "ft-empty-label");
    var nameLines = lines && lines.length ? lines : [person ? personLabel(person) : T("family.tree.add_short", "+ Add")];
    nameLines.forEach(function (line, i) {
      textEl.append("tspan").attr("x", 0).attr("y", topY + 34 + i * LINE_H).text(line);
    });
    renderIdLine(group, person, topY + 34 + nameLines.length * LINE_H + 2, contextGroupId, readOnly);
    group.style("cursor", "pointer").on("click", function (event) {
      event.stopPropagation();
      openProfileCard(person, contextGroupId, readOnly);
    });
  }

  // Linked vs placeholder (2026-12-03, Step 3, owner decision 8): a linked member shows their
  // Public ID ("On Qumanity ✓" when hide_identity masks it for this viewer, since _person_summary()
  // then sends no public_id). A placeholder shows a "Link member" button when the viewer can act on
  // that unit, else "Not on Qumanity". The button opens the person's Profile Card at its Public ID
  // box; the server still decides who may link.
  function renderIdLine(parent, person, y, contextGroupId, readOnly) {
    if (!person) return;
    if (person.claimed) {
      parent.append("text").attr("class", "ft-id-line is-linked").attr("y", y)
        .text(person.public_id ? T("family.tree.id_line", "ID {id}", { id: formatPublicId(person.public_id) }) : T("family.tree.on_qumanity", "On Qumanity ✓"));
      return;
    }
    if (readOnly || person.is_deceased) {
      parent.append("text").attr("class", "ft-id-line is-placeholder").attr("y", y)
        .text(person.is_deceased ? T("family.tree.placeholder", "Placeholder") : (person.invite_pending ? T("family.tree.request_sent", "Request sent") : T("family.tree.not_on_qumanity", "Not on Qumanity")));
      return;
    }
    // 2026-12-03 (Link Member = invite and confirm): a waiting request shows "Request sent"
    // instead of the button; either one opens the card, where the request can be sent or cancelled.
    var pending = !!person.invite_pending;
    var btn = parent.append("g").attr("class", "ft-link-btn" + (pending ? " is-pending" : "")).attr("transform", "translate(0," + y + ")")
      .on("click", function (event) {
        event.stopPropagation();
        openProfileCard(person, contextGroupId, false);
        if (!pending && profileLinkInput) {
          profileLinkInput.scrollIntoView({ block: "center" });
          profileLinkInput.focus();
        }
      });
    btn.append("title").text(pending ? T("family.tree.waiting_confirm", "Waiting for them to confirm it's them") : T("family.tree.link_member_hint", "Ask a Qumanity member to confirm they are this person"));
    var btnLabel = pending ? T("family.tree.request_sent", "Request sent") : T("family.tree.link_member", "Link member");
    var w = Math.max(pending ? 84 : 76, textWidth(btnLabel, fontSpec(10, 600)) + 16);
    btn.append("rect").attr("x", -w / 2).attr("y", -8).attr("width", w).attr("height", 16).attr("rx", 8);
    btn.append("text").attr("y", 0).text(btnLabel);
  }

  function renderAddUnitCard(group, width, label) {
    group.append("rect").attr("class", "ft-unit-rect ft-add-rect")
      .attr("x", -width / 2).attr("y", -UNIT_H / 2).attr("width", width).attr("height", UNIT_H).attr("rx", 12);
    group.append("text").text(label);
  }

  function renderNeighborhood(nbh) {
    var selfSize = sizeUnitCard(nbh);
    var selfCard = { x: 0, y: 0, width: selfSize.width, height: selfSize.height, kind: "unit", data: nbh, role: "self",
                      husbandLines: selfSize.husbandLines, wifeLines: selfSize.wifeLines };
    var selfTopOffset = -UNIT_H / 2;
    var selfBottomOffset = -UNIT_H / 2 + selfSize.height;

    // Every card's TOP edge is a fixed constant offset from its own center regardless of height
    // (unit: -UNIT_H/2; person: -UNIT_H*0.35; add-parents: -UNIT_H/2) -- only each card's BOTTOM
    // edge grows with wrapped lines (see sizeUnitCard()/sizeSingleCard() and renderUnitCard()'s own
    // note). So the gap between two rows only ever depends on the EARLIER row's actual (possibly
    // grown) bottom edge and the LATER row's fixed top-edge constant -- never a flat ROW_H guess.
    function bottomOffsetOf(card) { return card.kind === "unit" ? (-UNIT_H / 2 + card.height) : UNIT_H * 0.5; }
    function topOffsetMagnitudeOf(card) { return card.kind === "unit" ? UNIT_H / 2 : UNIT_H * 0.35; }

    var topItems = buildTopRowItems(nbh);
    var topRowMaxBottomOffset = topItems.length ? Math.max.apply(null, topItems.map(bottomOffsetOf)) : 0;
    var topRowY = selfTopOffset - ROW_GAP - topRowMaxBottomOffset;
    var parentCards = layoutRow(topItems, topRowY);

    var bottomItems = buildBottomRowItems(nbh);
    var bottomRowMaxTopOffsetMag = bottomItems.length ? Math.max.apply(null, bottomItems.map(topOffsetMagnitudeOf)) : UNIT_H / 2;
    var bottomRowY = selfBottomOffset + ROW_GAP + bottomRowMaxTopOffsetMag;
    var childCards = layoutRow(bottomItems, bottomRowY);

    var svg = d3.select(svgEl);
    svg.selectAll("*").remove();
    var g = svg.append("g").attr("class", "ft-zoom-layer");
    var zoomBehavior = d3.zoom().scaleExtent([0.4, 2]).on("zoom", function (event) { g.attr("transform", event.transform); });
    svg.call(zoomBehavior);

    // Connecting lines, drawn first so cards sit visually on top of them. Endpoints attach to each
    // card's ACTUAL dimensions (its own bottom/top edge offset), not a shared fixed-height guess.
    var linkGen = d3.linkVertical().x(function (d) { return d.x; }).y(function (d) { return d.y; });
    var linksLayer = g.append("g").attr("class", "ft-links-layer");
    parentCards.forEach(function (p) {
      linksLayer.append("path").attr("class", "ft-link").attr("d", linkGen({
        source: { x: p.x, y: p.y + bottomOffsetOf(p) },
        target: { x: selfCard.x, y: selfCard.y + selfTopOffset },
      }));
    });
    childCards.forEach(function (c) {
      linksLayer.append("path").attr("class", "ft-link").attr("d", linkGen({
        source: { x: selfCard.x, y: selfCard.y + selfBottomOffset },
        target: { x: c.x, y: c.y - topOffsetMagnitudeOf(c) },
      }));
    });

    // Cards.
    var allCards = parentCards.concat([selfCard], childCards);
    var cardGroups = g.append("g").attr("class", "ft-cards")
      .selectAll("g.ft-card")
      .data(allCards)
      .enter().append("g")
      .attr("class", function (d) { return "ft-card " + (d.kind === "unit" ? "ft-card-unit" : "ft-card-person"); })
      .attr("transform", function (d) { return "translate(" + d.x + "," + d.y + ")"; });

    cardGroups.each(function (d) {
      var group = d3.select(this);
      switch (d.kind) {
        case "person":
          renderPersonCard(group, d.data, d.width, d.height, d.contextGroupId, d.lines, nbh.is_member === false);
          break;
        case "add-parents":
          renderAddUnitCard(group, d.width, d.side === "husband" ? T("family.tree.add_fathers_family_btn", "+ Add Father's Family") : T("family.tree.add_mothers_family_btn", "+ Add Mother's Family"));
          break;
        default:
          renderUnitCard(group, d.data, d.width, d.height, d === selfCard, d.role, d.husbandLines, d.wifeLines,
                         d !== selfCard && d.data.is_member !== false, d.data.is_member === false);
      }
    });

    // Click-to-navigate: any real unit card except the current (self) one. A click on an
    // individual person (either founder half, or a plain-card single person) is stopped from
    // bubbling here (see renderPersonHalf()/renderPersonCard()), so it opens the Profile Card
    // instead of navigating. A click on the small 💬 icon (see renderUnitCard()) also stops
    // propagation, so it opens that neighbor's chat instead of navigating.
    cardGroups.filter(function (d) { return d.kind === "unit" && d !== selfCard; })
      .style("cursor", "pointer")
      .on("click", function (event, d) { showTree(d.data.group_id); });

    // Click-to-chat: the SELF (center) card opens its own chat directly -- no separate "Chat"
    // button anywhere in the toolbar (2026-10-27).
    cardGroups.filter(function (d) { return d === selfCard && nbh.is_member !== false; })
      .style("cursor", "pointer")
      .on("click", function () { goToFamilyChat(nbh.group_id); });

    // Click-to-grow: the dashed "+ Add Father's/Mother's Family" button still opens ft-add-modal
    // (parents mode) -- "+ Add Sibling"/"+ Add Child" moved to the Profile Card, see above.
    cardGroups.filter(function (d) { return d.kind === "add-parents"; })
      .style("cursor", "pointer")
      .on("click", function (event, d) { openAddModal({ groupId: nbh.group_id, side: d.side }); });

    // Center the initial view on the current unit.
    var wrapRect = svgEl.getBoundingClientRect();
    svg.call(zoomBehavior.transform, d3.zoomIdentity.translate(wrapRect.width / 2, wrapRect.height / 2));
  }

  // ---- Full Tree (2026-12-02, Family Tree overhaul Step 3): the default view. One call to
  // GET /api/family/tree/full returns every unit and unmarried person the viewer's kinship walk
  // reaches (4 generations up, 3 down), each with a generation and the edges between them; this
  // places them by generation row -- the centre unit at x=0, parents above, the husband's line to
  // the left and the wife's line to the right, siblings beside, children below.
  //
  // Placement is two passes, so it never overlaps and stays readable however wide the family is:
  //   1. ORDER within each row. A spanning tree is grown out from the centre unit along the edges;
  //      every item gets a sort key from its route there. A unit's parent units sit left (husband's
  //      side) or right (wife's side) of it; an ancestor's other children -- siblings, uncles --
  //      sit just outside that ancestor's own column, between it and its own outer parent branch;
  //      a unit's own children sit under it in birth order. Comparing two keys element by element orders a row.
  //   2. POSITION within that order. A few sweeps pull each card toward the cards it connects to
  //      (a parent unit over its child's husband/wife half, children under their parents), then
  //      each row is packed with a fixed gap by isotonic regression (pool-adjacent-violators), the
  //      closest no-overlap fit to those wished-for positions that keeps the order from pass 1.
  // Clicking a unit opens Focus mode: that unit's own neighborhood (renderNeighborhood() above),
  // with "🌳 Full tree" to come back. ----
  var FULL_ROW_GAP = 96;   // 116 in the Close family view, leaving room for the +/- handles

  function laneClass(unit, isCenter) {
    if (isCenter) return "self";
    if (unit.lane === "paternal") return "husband";
    if (unit.lane === "maternal") return "wife";
    return undefined;
  }

  function buildFullItems(tree) {
    var items = {}, byUnit = {};
    tree.units.forEach(function (u) {
      var it = Object.assign({ id: "u" + u.group_id, kind: "unit", data: u, gen: u.generation, links: [] }, sizeUnitCard(u));
      items[it.id] = it; byUnit[u.group_id] = it;
    });
    tree.people.forEach(function (p) {
      var it = Object.assign({ id: "p" + p.id, kind: "person", data: p, gen: p.generation, links: [], contextGroupId: p.parent_group_id }, sizeSingleCard(p));
      items[it.id] = it;
    });
    // "+ Add Father's/Mother's Family" slots: above the centre unit and its own parent units, only
    // where the viewer can actually add (admin there) and no birth unit exists for that founder.
    var center = byUnit[tree.center_group_id];
    var addTargets = center ? [center.data].concat(tree.units.filter(function (u) {
      return Object.values(center.data.parent_group_ids || {}).indexOf(u.group_id) !== -1;
    })) : [];
    addTargets.forEach(function (u) {
      if (!u.is_admin) return;
      ["husband", "wife"].forEach(function (side) {
        if ((u.has_parents || {})[side]) return;
        var it = { id: "a" + u.group_id + side, kind: "add-parents", side: side, targetGroupId: u.group_id,
                   gen: u.generation + 1, width: UNIT_W, height: UNIT_H, links: [] };
        items[it.id] = it;
        tree.edges.push({ from: "add", to: u.group_id, kind: "unit", side: side, _addId: it.id });
      });
    });
    var edges = [];
    tree.edges.forEach(function (e) {
      var parent = e._addId ? items[e._addId] : byUnit[e.from];
      var child = e.kind === "unit" ? byUnit[e.to] : items["p" + e.to];
      if (!parent || !child) return;
      var edge = { parent: parent, child: child, side: e.side || null, order: e.order == null ? 999 : e.order };
      edges.push(edge);
      parent.links.push(edge); child.links.push(edge);
    });
    return { items: items, edges: edges, center: center };
  }

  function compareKeys(a, b) {
    for (var i = 0; i < Math.max(a.length, b.length); i++) {
      var x = i < a.length ? a[i] : 0, y = i < b.length ? b[i] : 0;
      if (x !== y) return x - y;
    }
    return 0;
  }

  // Pass 1: sort keys from a spanning tree grown out of the centre unit. Each item's key is its
  // parent-in-the-spanning-tree's key plus one code; the item itself ends with 0 (it sits between
  // its own left branches, negative codes, and right branches, positive). `side` is where an
  // ancestor sits relative to the line child it was reached from (-1 husband's parents, +1
  // wife's), so its other children go on its OUTER side: between a husband's parents (code 0) and
  // their own husband-side branch (-1), or between a wife's parents and their wife-side branch
  // (+1). That keeps the space between the centre's two parent units free for the centre itself.
  function assignKeys(model) {
    var center = model.center;
    if (!center) return;
    center.key = []; center.isLine = true;
    var queue = [center];
    while (queue.length) {
      var x = queue.shift();
      var reached = [];
      x.links.forEach(function (e) {
        if (e.child === x && !e.parent.key) {            // x's parent unit: left or right of x
          var s = e.side === "wife" ? 1 : -1;
          reached.push([e.parent, s, x.isLine]);
        }
      });
      var kids = x.links.filter(function (e) { return e.parent === x && !e.child.key; })
        .sort(function (a, b) { return a.order - b.order || (a.child.id < b.child.id ? -1 : 1); });
      kids.forEach(function (e, i) {
        if (x.isLine && x !== center) {
          // An ancestor's other children (siblings, uncles): its outer side, in birth order.
          var rank = (i + 1) / (kids.length + 1);
          reached.push([e.child, x.side < 0 ? rank - 1 : rank, false]);
        } else {
          reached.push([e.child, -0.5 + (i + 0.5) / kids.length, false]);   // own children, under it
        }
      });
      reached.forEach(function (r) {
        var it = r[0];
        if (it.key) return;
        it.key = x.key.concat([r[1]]);
        it.side = r[1];
        it.isLine = r[2] && (it.gen > x.gen);              // still on the centre's ancestor line
        queue.push(it);
      });
    }
    var stray = 1000;
    Object.values(model.items).forEach(function (it) { if (!it.key) it.key = [stray++]; });
  }

  // Pool-adjacent-violators: x_i as close as possible to want_i with x_i >= x_{i-1} + minGap_i.
  function packRow(row) {
    var offs = [0];
    for (var i = 1; i < row.length; i++) offs.push(offs[i - 1] + (row[i - 1].width + row[i].width) / 2 + CARD_GAP);
    var blocks = [];
    row.forEach(function (it, i) {
      blocks.push({ sum: it.want - offs[i], n: 1, start: i });
      while (blocks.length > 1) {
        var b = blocks[blocks.length - 1], a = blocks[blocks.length - 2];
        if (a.sum / a.n <= b.sum / b.n) break;
        a.sum += b.sum; a.n += b.n; blocks.pop();
      }
    });
    blocks.forEach(function (b) {
      for (var j = b.start; j < b.start + b.n; j++) row[j].x = b.sum / b.n + offs[j];
    });
  }

  function halfOffset(item, side) {
    if (!side || item.kind !== "unit") return 0;
    return (side === "wife" ? 1 : -1) * item.width / 4;
  }

  function layoutFull(model) {
    assignKeys(model);
    var rows = {};
    Object.values(model.items).forEach(function (it) { (rows[it.gen] = rows[it.gen] || []).push(it); });
    var gens = Object.keys(rows).map(Number).sort(function (a, b) { return b - a; });
    gens.forEach(function (g) { rows[g].sort(function (a, b) { return compareKeys(a.key, b.key); }); });

    // Initial positions: each row packed and centred.
    gens.forEach(function (g) { rows[g].forEach(function (it) { it.want = 0; }); packRow(rows[g]); });

    function wishedX(it) {
      var sum = 0, n = 0;
      it.links.forEach(function (e) {
        if (e.child === it) { sum += e.parent.x - halfOffset(it, e.side); n += 1; }
        else { sum += e.child.x + halfOffset(e.child, e.side); n += 1; }
      });
      return n ? sum / n : it.x;
    }
    // Sweeps: outward from the centre's row, up then down, a few times.
    var centerGen = model.center ? model.center.gen : 0;
    var up = gens.filter(function (g) { return g > centerGen; }).sort(function (a, b) { return a - b; });
    var down = gens.filter(function (g) { return g < centerGen; }).sort(function (a, b) { return b - a; });
    for (var pass = 0; pass < 6; pass++) {
      [[centerGen]].concat([up, down]).forEach(function (seq) {
        seq.forEach(function (g) {
          if (!rows[g]) return;
          rows[g].forEach(function (it) { it.want = wishedX(it); });
          packRow(rows[g]);
        });
      });
    }
    // Centre unit at x = 0.
    var shift = model.center ? model.center.x : 0;
    Object.values(model.items).forEach(function (it) { it.x -= shift; });

    // Row y: top edges fixed per card kind, rows spaced by the tallest card above.
    var y = 0, ys = {};
    var top = gens.length ? gens[0] : 0;
    gens.forEach(function (g, i) {
      if (i > 0) {
        var prev = rows[gens[i - 1]];
        var prevBottom = Math.max.apply(null, prev.map(function (it) { return bottomOffset(it); }));
        var thisTop = Math.max.apply(null, rows[g].map(function (it) { return topOffsetMag(it); }));
        y += prevBottom + FULL_ROW_GAP + thisTop;
      }
      ys[g] = y;
    });
    var centerY = ys[centerGen] || 0;
    Object.values(model.items).forEach(function (it) { it.y = ys[it.gen] - centerY; });
    return rows;
  }

  function bottomOffset(card) { return card.kind === "person" ? -UNIT_H * 0.35 + card.height : -UNIT_H / 2 + card.height; }
  function topOffsetMag(card) { return card.kind === "person" ? UNIT_H * 0.35 : UNIT_H / 2; }

  // ---- Close family view (2026-12-03, Step 3, owner decisions 5-6) ----
  // Filters the SAME /api/family/tree/full payload down to: the centre unit (My Family), its
  // children (My Children), and -- when the viewer founded the centre unit -- both founders' parent
  // units (My Parents, Spouse's Parents). Each "+" handle then opens exactly one hop: "up" a
  // founder's parent unit, or "down" a unit's hidden children (siblings, uncles' families,
  // cousins come from repeating that). "−" closes the hop; anything reached only through it
  // disappears with it, because visibility is recomputed from the centre every time. No new API.
  function firstName(name) { return String(name || "").split(/\s+/)[0] || T("family.tree.parent", "Parent"); }

  function compactTree(tree) {
    var units = {}, kidsOf = {};
    tree.units.forEach(function (u) { units[u.group_id] = u; });
    tree.edges.forEach(function (e) { (kidsOf[e.from] = kidsOf[e.from] || []).push(e); });
    var center = units[tree.center_group_id];
    if (!center) return { tree: tree, handles: [] };
    var viewerSide = center.husband && center.husband.id === tree.viewer_node_id ? "husband"
      : (center.wife && center.wife.id === tree.viewer_node_id ? "wife" : null);
    var birthUnit = viewerSide ? (center.parent_group_ids || {})[viewerSide] : center.group_id;

    var showU = {}, showP = {};
    function shown(e) { return e.kind === "unit" ? !!showU[e.to] : !!showP[e.to]; }
    function show(e) { if (e.kind === "unit") showU[e.to] = true; else showP[e.to] = true; }
    showU[center.group_id] = true;
    (kidsOf[center.group_id] || []).forEach(show);
    if (viewerSide) {
      ["husband", "wife"].forEach(function (side) {
        var pg = (center.parent_group_ids || {})[side];
        if (pg && units[pg]) showU[pg] = true;
      });
    }
    // Open handles, to a fixed point (an opened unit can itself have open handles).
    var changed = true;
    while (changed) {
      changed = false;
      Object.keys(showU).forEach(function (key) {
        var u = units[key];
        ["husband", "wife"].forEach(function (side) {
          var pg = (u.parent_group_ids || {})[side];
          if (pg && units[pg] && !showU[pg] && state.expanded["up:" + u.group_id + ":" + side]) { showU[pg] = true; changed = true; }
        });
        if (state.expanded["down:" + u.group_id]) {
          (kidsOf[u.group_id] || []).forEach(function (e) { if (!shown(e)) { show(e); changed = true; } });
        }
      });
    }

    var handles = [];
    Object.keys(showU).forEach(function (key) {
      var u = units[key], gid = u.group_id;
      var fixedParents = viewerSide && gid === center.group_id;
      ["husband", "wife"].forEach(function (side) {
        var pg = (u.parent_group_ids || {})[side];
        if (!pg || !units[pg] || fixedParents) return;
        var hkey = "up:" + gid + ":" + side, open = !!state.expanded[hkey];
        if (!open && showU[pg]) return;   // already on screen through another branch
        // A hide_identity founder's name is their Account ID here -- never put that in a label.
        var who = u[side] && !u[side].masked ? T("family.tree.name_parents", "{name}'s parents", { name: firstName(u[side].name) })
          : (side === "husband" ? T("family.tree.his_parents", "His parents") : T("family.tree.her_parents", "Her parents"));
        handles.push({ gid: gid, dir: "up", side: side, key: hkey, open: open, label: (open ? "− " : "+ ") + who });
      });
      if (gid === center.group_id) return;   // My Children always show
      var kids = kidsOf[gid] || [], dkey = "down:" + gid, isOpen = !!state.expanded[dkey];
      var hidden = kids.filter(function (e) { return !shown(e); }).length;
      var sib = gid === birthUnit;
      var more = sib ? (hidden === 1 ? T("family.tree.more_sibling", "+ {n} sibling", { n: N(hidden) }) : T("family.tree.more_siblings", "+ {n} siblings", { n: N(hidden) }))
        : (hidden === 1 ? T("family.tree.more_child", "+ {n} child", { n: N(hidden) }) : T("family.tree.more_children", "+ {n} children", { n: N(hidden) }));
      if (isOpen) handles.push({ gid: gid, dir: "down", key: dkey, open: true, label: sib ? T("family.tree.hide_siblings", "− Hide siblings") : T("family.tree.hide_children", "− Hide children") });
      else if (hidden) handles.push({ gid: gid, dir: "down", key: dkey, open: false, label: more });
    });

    return {
      tree: {
        viewer_node_id: tree.viewer_node_id, center_group_id: tree.center_group_id,
        units: tree.units.filter(function (u) { return showU[u.group_id]; }),
        people: tree.people.filter(function (p) { return showP[p.id]; }),
        edges: tree.edges.filter(function (e) { return showU[e.from] && shown(e); }),
      },
      handles: handles,
    };
  }

  function toggleHandle(key) {
    if (state.expanded[key]) delete state.expanded[key]; else state.expanded[key] = true;
    savePref(PREF_EXPANDED, state.expanded);
    if (state.lastTree) renderFullTree(state.lastTree, { keepView: true });
  }

  function renderHandles(layer, model, handles) {
    handles.forEach(function (h) {
      var it = model.items["u" + h.gid];
      if (!it) return;
      var w = Math.max(70, textWidth(h.label, fontSpec(11, 600)) + 22);
      var x = it.x;
      if (h.dir === "up") {
        // Each founder's handle hugs its own edge of the card, and never crosses the middle, so
        // two long labels ("+ Pardeep's parents", "+ Neelam's parents") can't overlap.
        x = h.side === "wife" ? Math.max(it.x + it.width / 2 - w / 2, it.x + 4 + w / 2)
                              : Math.min(it.x - it.width / 2 + w / 2, it.x - 4 - w / 2);
      }
      var y = h.dir === "up" ? it.y - topOffsetMag(it) - 40 : it.y + bottomOffset(it) + 38;
      var g = layer.append("g").attr("class", "ft-handle" + (h.open ? " is-open" : ""))
        .attr("transform", "translate(" + x + "," + y + ")")
        .style("cursor", "pointer")
        .on("click", function (event) { event.stopPropagation(); toggleHandle(h.key); });
      g.append("title").text(h.open ? T("family.tree.fold_back", "Fold this back") : T("family.tree.show_generation", "Show one more generation"));
      g.append("rect").attr("x", -w / 2).attr("y", -11).attr("width", w).attr("height", 22).attr("rx", 11);
      g.append("text").attr("y", 0).text(h.label);
    });
  }

  function renderFullTree(fullTree, opts) {
    state.lastTree = fullTree;
    var compact = state.view === "close" ? compactTree(fullTree) : null;
    // buildFullItems() appends "+ Add parents" edges to tree.edges -- always hand it a fresh copy.
    var tree = compact ? compact.tree : Object.assign({}, fullTree, { edges: fullTree.edges.slice() });
    if (compact) tree.edges = tree.edges.slice();
    FULL_ROW_GAP = compact ? 116 : 96;
    var model = buildFullItems(tree);
    layoutFull(model);
    var all = Object.values(model.items);

    var svg = d3.select(svgEl);
    var keptTransform = opts && opts.keepView ? d3.zoomTransform(svgEl) : null;
    svg.selectAll("*").remove();
    var g = svg.append("g").attr("class", "ft-zoom-layer");
    var zoomBehavior = d3.zoom().scaleExtent([0.25, 2]).on("zoom", function (event) { g.attr("transform", event.transform); });
    svg.call(zoomBehavior);

    var linkGen = d3.linkVertical().x(function (d) { return d.x; }).y(function (d) { return d.y; });
    var linksLayer = g.append("g").attr("class", "ft-links-layer");
    model.edges.forEach(function (e) {
      linksLayer.append("path").attr("class", "ft-link" + (e.parent.kind === "add-parents" ? " is-add" : "")).attr("d", linkGen({
        source: { x: e.parent.x, y: e.parent.y + bottomOffset(e.parent) },
        target: { x: e.child.x + halfOffset(e.child, e.side), y: e.child.y - topOffsetMag(e.child) },
      }));
    });

    var cardGroups = g.append("g").attr("class", "ft-cards").selectAll("g.ft-card").data(all).enter().append("g")
      .attr("class", function (d) {
        return "ft-card " + (d.kind === "unit" ? "ft-card-unit" : "ft-card-person")
          + (d.kind === "unit" && !d.data.is_member ? " is-readonly" : "");
      })
      .attr("transform", function (d) { return "translate(" + d.x + "," + d.y + ")"; });

    cardGroups.each(function (d) {
      var group = d3.select(this);
      if (d.kind === "person") {
        renderPersonCard(group, d.data, d.width, d.height, d.contextGroupId, d.lines, !unitIsMember(tree, d.contextGroupId));
      } else if (d.kind === "add-parents") {
        renderAddUnitCard(group, d.width, d.side === "husband" ? T("family.tree.add_fathers_family_btn", "+ Add Father's Family") : T("family.tree.add_mothers_family_btn", "+ Add Mother's Family"));
      } else {
        renderUnitCard(group, d.data, d.width, d.height, false, laneClass(d.data, d === model.center),
                       d.husbandLines, d.wifeLines, d.data.is_member, !d.data.is_member);
      }
    });

    // A unit card opens Focus mode on it; its people open their Profile Cards (renderPersonHalf()
    // stops that click from bubbling here), and 💬 (members only) opens its chat.
    cardGroups.filter(function (d) { return d.kind === "unit"; })
      .style("cursor", "pointer")
      .on("click", function (event, d) { showTree(d.data.group_id); });
    cardGroups.filter(function (d) { return d.kind === "add-parents"; })
      .style("cursor", "pointer")
      .on("click", function (event, d) { openAddModal({ groupId: d.targetGroupId, side: d.side }); });

    if (compact) renderHandles(g.append("g").attr("class", "ft-handles"), model, compact.handles);

    // Opening or folding a handle keeps the viewer's current pan and zoom.
    if (keptTransform) { svg.call(zoomBehavior.transform, keptTransform); return; }

    // Start centred on the centre unit, zoomed out just enough to show the whole tree if it fits
    // at >= 60% scale -- otherwise 60% around the centre, and the viewer pans.
    var wrapRect = svgEl.getBoundingClientRect();
    if (!wrapRect.width) { fitWhenShown(); return; }
    var minX = Math.min.apply(null, all.map(function (d) { return d.x - d.width / 2; }));
    var maxX = Math.max.apply(null, all.map(function (d) { return d.x + d.width / 2; }));
    var pad = compact ? 54 : 24;   // room for the +/- handles above and below the outer rows
    var minY = Math.min.apply(null, all.map(function (d) { return d.y - topOffsetMag(d) - pad; }));
    var maxY = Math.max.apply(null, all.map(function (d) { return d.y + bottomOffset(d) + pad; }));
    var fit = Math.min(1, (wrapRect.width - 40) / Math.max(1, maxX - minX), (wrapRect.height - 40) / Math.max(1, maxY - minY));
    var scale = Math.max(0.6, fit);
    var cx = fit >= 0.6 ? (minX + maxX) / 2 : 0, cy = fit >= 0.6 ? (minY + maxY) / 2 : 0;
    svg.call(zoomBehavior.transform, d3.zoomIdentity.translate(wrapRect.width / 2 - cx * scale, wrapRect.height / 2 - cy * scale).scale(scale));
  }

  // The tree can load while its tab is still hidden (the dashboard opens on another tab), when
  // the SVG has no size to fit into -- draw it again, fitted, the first time it gets one.
  var fitObserver = null;
  function fitWhenShown() {
    if (fitObserver || typeof ResizeObserver === "undefined") return;
    fitObserver = new ResizeObserver(function () {
      if (!svgEl.getBoundingClientRect().width) return;
      fitObserver.disconnect(); fitObserver = null;
      if (state.mode === "full" && state.lastTree) renderFullTree(state.lastTree);
    });
    fitObserver.observe(svgEl);
  }

  function unitIsMember(tree, groupId) {
    var u = tree.units.filter(function (x) { return x.group_id === groupId; })[0];
    return !!(u && u.is_member);
  }

  // ---- Entry points ----
  // Toolbar per mode: Full tree shows only "← Back to groups"; Focus adds "🌳 Full tree", and
  // Members/Leave only on a unit the viewer is a member of.
  var viewSwitch = document.getElementById("ft-view-switch");
  var viewBtns = viewSwitch ? Array.prototype.slice.call(viewSwitch.querySelectorAll("[data-view]")) : [];
  viewBtns.forEach(function (b) {
    b.addEventListener("click", function () {
      state.view = b.getAttribute("data-view") === "everyone" ? "everyone" : "close";
      savePref(PREF_VIEW, state.view);
      syncToolbar();
      if (state.lastTree) renderFullTree(state.lastTree);
    });
  });

  function syncToolbar() {
    var focus = state.mode === "focus";
    if (viewSwitch) viewSwitch.hidden = focus;
    viewBtns.forEach(function (b) {
      var on = b.getAttribute("data-view") === state.view;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    if (fullBtn) fullBtn.hidden = !focus;
    if (membersBtnEl) membersBtnEl.hidden = !(focus && state.isMember);
    if (leaveBtnEl) leaveBtnEl.hidden = !(focus && state.isMember);
  }

  function showTree(groupId) {
    state.mode = "focus";
    state.currentGroupId = groupId;
    api("/api/family/node/" + groupId + "/neighborhood").then(function (nbh) {
      state.isMember = nbh.is_member !== false;
      summaryEl.hidden = true;
      container.hidden = false;
      syncToolbar();
      renderNeighborhood(nbh);
    }).catch(function (e) { alert(e.message); });
  }

  function showFullTree() {
    state.mode = "full";
    state.currentGroupId = null;
    state.isMember = false;
    return api("/api/family/tree/full").then(function (tree) {
      summaryEl.hidden = true;
      container.hidden = false;
      syncToolbar();
      renderFullTree(tree);
    });
  }

  // Re-render whichever mode is showing (after an edit, an add, or a resize).
  function refresh() {
    if (container.hidden) return;
    if (state.mode === "focus" && state.currentGroupId) showTree(state.currentGroupId);
    else showFullTree().catch(function (e) { alert(e.message); });
  }

  if (fullBtn) fullBtn.addEventListener("click", function () { showFullTree().catch(function (e) { alert(e.message); }); });

  // Dynamic sizing (section 9.4): recalculates after a window resize or a mobile orientation
  // change (both fire the same "resize" event) by simply re-showing the current unit -- the
  // cheapest correct way to redo the whole measure-and-layout pass without a second, parallel
  // code path to keep in sync with renderNeighborhood() above. Debounced so a drag-resize doesn't
  // re-render on every intermediate pixel.
  var resizeTimer = null;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(refresh, 200);
  });
  // Language switch (Step 7): re-fetch, so the server's kinship names come back in the new
  // language too, and redraw every label.
  document.addEventListener("qm-lang", refresh);

  backBtn.addEventListener("click", function () {
    container.hidden = true;
    summaryEl.hidden = false;
  });

  var leaveBtn = document.getElementById("ft-leave-btn");
  var leaveErrorEl = document.getElementById("ft-leave-error");
  if (leaveBtn) {
    leaveBtn.addEventListener("click", function () {
      if (!state.currentGroupId) return;
      leaveErrorEl.hidden = true;
      if (!window.confirm(T("family.tree.leave_confirm", "Leave this Family Group? You can rejoin later by requesting again."))) return;
      api("/api/family-groups/" + state.currentGroupId + "/leave", {}).then(function () {
        container.hidden = true;
        summaryEl.hidden = false;
        if (window.QMFamilyRefresh) window.QMFamilyRefresh();
      }).catch(function (e) {
        leaveErrorEl.textContent = e.message;
        leaveErrorEl.hidden = false;
      });
    });
  }

  // ---- Group chat: the Family Tree's own 💬 icon / self-card click no longer opens a chat
  // surface INSIDE this tab (2026-10-27's slide-in .pt-side panel, retired 2026-11-25) -- it now
  // hands off to the one real Unified Chat feed on the dashboard's Home tab instead, via the
  // global bridge dashboard.js exposes (window.QMOpenHomeChat) for exactly this: switch rail tabs,
  // then open this exact family-unit conversation (kind "family", chat_core.list_my_conversations()'s
  // own identity for a family_groups row) once the Home tab's own list has it. ----
  function goToFamilyChat(groupId) {
    if (window.QMOpenHomeChat) window.QMOpenHomeChat("family", groupId);
  }

  // ---- Shared auto-search (2026-10-27): types a 12-digit Public ID, debounced search fires on
  // its own (no "Find" button anywhere), and the match renders as a profile-card preview with a
  // single action button -- "Link" (the Profile Card's own Connect Existing Member box, see
  // openProfileCard() above) or "Invite" (the Members modal's general "Add Member," no specific
  // node in play). Both call sites share this exact search/preview UI; only what the button DOES
  // differs, via `onAction(person, btn, code)` -- `code` is the raw digits typed, since /link needs
  // the 12-digit Public ID itself, not any field off the resolved profile. ----
  function debounce(fn, ms) {
    var t;
    return function () {
      var args = arguments, ctx = this;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(ctx, args); }, ms);
    };
  }

  function wireAutoSearch(inputEl, resultEl, errorEl, actionLabel, onAction) {
    var run = debounce(function () {
      var code = inputEl.value.replace(/\D/g, "");
      resultEl.innerHTML = "";
      if (errorEl) errorEl.hidden = true;
      if (code.length !== 12) return;
      resultEl.appendChild(el("p", "qm-dash-empty", T("family.tree.searching", "Searching…")));
      api("/api/people/search?q=" + encodeURIComponent(code)).then(function (p) {
        resultEl.innerHTML = "";
        var card = el("div", "fw-suggestion-row");
        var top = el("div", "fw-suggestion-top");
        if (window.QMAvatar) top.appendChild(QMAvatar.render(p, 40));
        var textWrap = el("div", "fw-suggestion-text");
        textWrap.appendChild(el("p", "", p.name + " · " + (genderLabel(p.gender) || p.gender)));
        top.appendChild(textWrap);
        card.appendChild(top);
        var btn = el("button", "qm-btn qm-btn-primary", typeof actionLabel === "function" ? actionLabel() : actionLabel); btn.type = "button";
        btn.addEventListener("click", function () { onAction(p, btn, code); });
        card.appendChild(btn);
        resultEl.appendChild(card);
      }).catch(function (e) {
        resultEl.innerHTML = "";
        if (errorEl) { errorEl.textContent = e.message; errorEl.hidden = false; }
      });
    }, 400);
    inputEl.addEventListener("input", run);
  }

  // ---- Profile Card (Phase 2, 2026-11-01): replaces the old click-an-empty-node modal above --
  // EVERY individual person (claimed or not) now opens this. Two bodies share one card shell,
  // toggled by the clicked person's own claimed status: ft-profile-claimed-body (read-only,
  // authorized registered-member data) or ft-profile-unclaimed-body (the placeholder editor --
  // Public ID link, reusing the exact same wireAutoSearch() the Members modal already uses below,
  // or manual First/Middle/Last/Gender/Approximate Age entry). See templates/dashboard.html's
  // #ft-profile-modal for the markup this drives. ----
  var profileModal = document.getElementById("ft-profile-modal");
  var profileAvatarEl = document.getElementById("ft-profile-avatar");
  var profileNameEl = document.getElementById("ft-profile-name");
  var profileRelationshipEl = document.getElementById("ft-profile-relationship");
  var profileBadgeEl = document.getElementById("ft-profile-badge");
  var profileClaimedBodyEl = document.getElementById("ft-profile-claimed-body");
  var profileUnclaimedBodyEl = document.getElementById("ft-profile-unclaimed-body");
  var profileLinkInput = document.getElementById("ft-profile-link-input");
  var profileLinkResultEl = document.getElementById("ft-profile-link-result");
  var profileFirstNameInput = document.getElementById("ft-profile-first-name");
  var profileMiddleNameInput = document.getElementById("ft-profile-middle-name");
  var profileLastNameInput = document.getElementById("ft-profile-last-name");
  var profileGenderBtns = Array.prototype.slice.call(document.querySelectorAll("#ft-profile-gender-group .qm-gender-btn"));
  var profileApproxAgeInput = document.getElementById("ft-profile-approx-age");
  var profileSaveBtn = document.getElementById("ft-profile-save-btn");
  var profileSaveErrorEl = document.getElementById("ft-profile-save-error");
  var profileSaveSuccessEl = document.getElementById("ft-profile-save-success");
  var profileCascadeEl = document.getElementById("ft-profile-cascade");
  var profileInlineFormEl = document.getElementById("ft-profile-inline-form");
  var profileActionErrorEl = document.getElementById("ft-profile-action-error");

  // nodeId/contextGroupId are the only state a reopen needs -- contextGroupId is whichever unit
  // the clicked card was rendered as part of (see renderPersonHalf()/renderPersonCard() above),
  // passed straight through as add_child_to_node()'s own group_id so Add Child never has to guess
  // which of this person's own units (if they founded more than one) a new child belongs to.
  var profile = { nodeId: null, contextGroupId: null, gender: null };

  profileModal.addEventListener("click", function (e) {
    if (e.target === profileModal || e.target.hasAttribute("data-close")) profileModal.hidden = true;
  });

  function genderDisplay(gender) { return genderLabel(gender) || T("family.tree.unknown", "Unknown"); }
  function ageDisplay(person) {
    if (person.age_years == null) return T("family.tree.unknown", "Unknown");
    return person.age_is_approx ? T("family.tree.age_approx", "{n} (approx.)", { n: N(person.age_years) }) : N(person.age_years);
  }

  function renderClaimedBody(person) {
    profileClaimedBodyEl.innerHTML = "";
    [[T("family.tree.full_name", "Full Name"), person.name], [T("family.tree.age", "Age"), ageDisplay(person)],
     [T("family.tree.gender", "Gender"), genderDisplay(person.gender)],
     [T("family.tree.public_id", "Public ID"), formatPublicId(person.public_id)],
     [T("family.tree.account_id", "Account ID"), person.account_id || "—"]].forEach(function (pair) {
      var row = document.createElement("div");
      row.appendChild(el("dt", "", pair[0]));
      row.appendChild(el("dd", "", pair[1]));
      profileClaimedBodyEl.appendChild(row);
    });
  }

  // First/Middle/Last are never stored as separate columns (family_nodes.display_name is a
  // single field -- see docs/family_tree/PHASE_2_FRONTEND_OVERHAUL_REPORT.md) -- splitting the
  // current name into 3 fields here, and rejoining them on Save, is what satisfies "preserve the
  // separate name components if the existing data model supports them... do not silently discard
  // an existing name when a user edits one field": whichever field the user leaves untouched
  // still carries its own current value through to the rejoined name.
  function splitName(name) {
    var parts = (name || "").trim().split(/\s+/).filter(Boolean);
    if (parts.length <= 1) return { first: parts[0] || "", middle: "", last: "" };
    if (parts.length === 2) return { first: parts[0], middle: "", last: parts[1] };
    return { first: parts[0], middle: parts.slice(1, -1).join(" "), last: parts[parts.length - 1] };
  }

  var profileLinkPendingEl = document.getElementById("ft-profile-link-pending");
  var profileLinkFormEl = document.getElementById("ft-profile-link-form");
  var profileLinkCancelBtn = document.getElementById("ft-profile-link-cancel");
  var profileLinkCancelErrorEl = document.getElementById("ft-profile-link-cancel-error");
  function setLinkInputHidden(hide) {
    profileLinkInput.closest(".qm-field").hidden = hide;
    profileLinkFormEl.querySelector(".ft-link-hint").hidden = hide;
  }
  function showLinkPending(isPending) {
    profileLinkPendingEl.hidden = !isPending;
    profileLinkFormEl.hidden = isPending;
    profileLinkCancelErrorEl.hidden = true;
    profileLinkCancelBtn.disabled = false;
  }

  function renderUnclaimedBody(person) {
    profileLinkInput.value = "";
    setLinkInputHidden(false);
    profileLinkResultEl.innerHTML = "";
    showLinkPending(!!person.invite_pending);
    var parts = splitName(person.name);
    profileFirstNameInput.value = parts.first;
    profileMiddleNameInput.value = parts.middle;
    profileLastNameInput.value = parts.last;
    profile.gender = person.gender || null;
    profileGenderBtns.forEach(function (b) { b.classList.toggle("is-active", b.getAttribute("data-gender") === person.gender); });
    profileApproxAgeInput.value = person.approximate_age != null ? person.approximate_age : "";
    profileSaveErrorEl.hidden = true;
    profileSaveSuccessEl.hidden = true;
  }

  function formatPublicId(pid) {
    return pid ? pid.slice(0, 4) + " " + pid.slice(4, 8) + " " + pid.slice(8) : "—";
  }

  // readOnly (2026-12-02): a person shown in a unit the viewer isn't a member of -- details only,
  // no linking, editing or "+ Add" actions (the server refuses those anyway; this just doesn't
  // offer them). An unclaimed placeholder shows the same read-only details a claimed person does.
  var profileActionsEl = document.getElementById("ft-profile-actions");
  function openProfileCard(person, contextGroupId, readOnly) {
    profile.nodeId = person.id;
    profile.contextGroupId = contextGroupId || null;
    if (profileActionsEl) profileActionsEl.hidden = !!readOnly;

    profileAvatarEl.innerHTML = "";
    if (window.QMAvatar) profileAvatarEl.appendChild(QMAvatar.render(person, 64));
    profileNameEl.textContent = person.name + (person.is_deceased ? " 🕊️" : "");
    profileRelationshipEl.textContent = person.is_viewer ? T("family.tree.you", "You") : (person.relationship_to_viewer || T("family.tree.family_member", "Family Member"));
    profileBadgeEl.textContent = person.claimed ? T("family.tree.registered_member", "✅ Registered Member") : T("family.tree.placeholder", "Placeholder");
    profileBadgeEl.className = "ft-profile-badge" + (person.claimed ? " is-claimed" : " is-unclaimed");

    var showDetails = person.claimed || readOnly;
    profileClaimedBodyEl.hidden = !showDetails;
    profileUnclaimedBodyEl.hidden = !!showDetails;
    profileCascadeEl.hidden = true; profileCascadeEl.innerHTML = "";
    profileInlineFormEl.hidden = true; profileInlineFormEl.innerHTML = "";
    profileActionErrorEl.hidden = true;

    if (showDetails) renderClaimedBody(person); else renderUnclaimedBody(person);
    profileModal.hidden = false;
  }

  // ---- Cascading discovery (section 7): after a successful Public ID link, shows whatever the
  // tree already knows about that person's own family -- each row opens either that relative's
  // own Profile Card (a person) or navigates the D3 view there (a unit), so the user can explore
  // it without the card ever trying to merge a second generation onto one SVG canvas (the
  // existing neighborhood model stays a single centered unit at a time, by design). ----
  function cascadePersonRow(label, person) {
    if (!person) return null;
    var row = el("div", "ft-cascade-row");
    row.appendChild(el("span", "ft-cascade-label", label));
    var link = el("button", "qm-btn qm-btn-ghost ft-cascade-link", person.name);
    link.type = "button";
    link.addEventListener("click", function () { openProfileCard(person, null); });
    row.appendChild(link);
    return row;
  }
  function cascadeGroupRow(label, group) {
    if (!group) return null;
    var who = group.husband ? group.husband.name : (group.wife ? group.wife.name : group.name);
    var row = el("div", "ft-cascade-row");
    row.appendChild(el("span", "ft-cascade-label", label));
    var link = el("button", "qm-btn qm-btn-ghost ft-cascade-link", who + " →");
    link.type = "button";
    link.addEventListener("click", function () { profileModal.hidden = true; showTree(group.group_id); });
    row.appendChild(link);
    return row;
  }
  function renderCascadeDiscovery(cascade) {
    profileCascadeEl.innerHTML = "";
    if (!cascade) { profileCascadeEl.hidden = true; return; }
    var rows = [];
    if (cascade.parents) {
      rows.push(cascadePersonRow(T("family.tree.father", "Father"), cascade.parents.father));
      rows.push(cascadePersonRow(T("family.tree.mother", "Mother"), cascade.parents.mother));
    }
    (cascade.siblings || []).forEach(function (s) { rows.push(cascadePersonRow(T("family.tree.sibling", "Sibling"), s)); });
    (cascade.grandparent_groups || []).forEach(function (g) {
      rows.push(cascadeGroupRow(g.side === "paternal" ? T("family.tree.paternal_grandparents", "Paternal Grandparents") : T("family.tree.maternal_grandparents", "Maternal Grandparents"), g));
    });
    rows.push(cascadePersonRow(T("family.tree.spouse", "Spouse"), cascade.spouse));
    (cascade.children || []).forEach(function (c) { rows.push(cascadePersonRow(T("family.tree.child", "Child"), c)); });
    (cascade.child_groups || []).forEach(function (g) { rows.push(cascadeGroupRow(T("family.tree.their_own_family", "Their own family"), g)); });
    rows = rows.filter(Boolean);
    if (!rows.length) { profileCascadeEl.hidden = true; return; }
    profileCascadeEl.appendChild(el("h4", "qm-form-section-title", T("family.tree.family_found", "🌳 Family Found")));
    rows.forEach(function (r) { profileCascadeEl.appendChild(r); });
    profileCascadeEl.hidden = false;
  }

  // Link Member (2026-12-03): invite and confirm, replacing the instant /link here. The match
  // preview above is the "check"; "Send request" asks that member to confirm in their own
  // requests. The tree changes only when they accept (family_core.accept_relation_invite()).
  wireAutoSearch(profileLinkInput, profileLinkResultEl, null, function () { return T("family.tree.send_request", "Send request"); }, function (p, btn, code) {
    btn.disabled = true; btn.textContent = T("family.tree.sending", "Sending…");
    var nodeId = profile.nodeId;
    api("/api/family/node/" + nodeId + "/link-invite", { public_id: code }).then(function () {
      profileLinkResultEl.innerHTML = "";
      profileLinkResultEl.appendChild(el("p", "qm-timeline-note ft-link-sent",
        T("family.tree.request_sent_to", "Request sent to {name}. They'll see it in their requests and confirm it's them.", { name: p.name })));
      showLinkPending(true);
      profileLinkFormEl.hidden = false;      // keep the confirmation line visible under the notice
      setLinkInputHidden(true);
      refresh();
    }).catch(function (e) {
      btn.disabled = false; btn.textContent = T("family.tree.send_request", "Send request");
      profileLinkResultEl.appendChild(el("p", "qm-summary-error", e.message));
    });
  });
  profileLinkCancelBtn.addEventListener("click", function () {
    profileLinkCancelBtn.disabled = true;
    api("/api/family/node/" + profile.nodeId + "/link-invite/cancel", {}).then(function () {
      setLinkInputHidden(false);
      profileLinkResultEl.innerHTML = "";
      showLinkPending(false);
      refresh();
    }).catch(function (e) {
      profileLinkCancelBtn.disabled = false;
      profileLinkCancelErrorEl.textContent = e.message;
      profileLinkCancelErrorEl.hidden = false;
    });
  });

  profileGenderBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      profile.gender = btn.getAttribute("data-gender");
      profileGenderBtns.forEach(function (b) { b.classList.toggle("is-active", b === btn); });
    });
  });

  profileSaveBtn.addEventListener("click", function () {
    profileSaveErrorEl.hidden = true; profileSaveSuccessEl.hidden = true;
    var first = profileFirstNameInput.value.trim();
    if (!first) { profileSaveErrorEl.textContent = T("family.tree.first_name_required", "First name is required."); profileSaveErrorEl.hidden = false; return; }
    var name = [first, profileMiddleNameInput.value.trim(), profileLastNameInput.value.trim()].filter(Boolean).join(" ");
    var payload = { name: name, gender: profile.gender };
    var approxAge = profileApproxAgeInput.value.trim();
    if (approxAge !== "") payload.approximate_age = parseInt(approxAge, 10);
    profileSaveBtn.disabled = true; profileSaveBtn.textContent = T("family.tree.saving", "Saving…");
    api("/api/family/node/" + profile.nodeId + "/details", payload).then(function () {
      profileSaveBtn.disabled = false; profileSaveBtn.textContent = T("family.tree.save", "Save");
      profileSaveSuccessEl.hidden = false;
      refresh();
    }).catch(function (e) {
      // Validation failure: the fields above keep exactly what the user typed, nothing is reset.
      profileSaveBtn.disabled = false; profileSaveBtn.textContent = T("family.tree.save", "Save");
      profileSaveErrorEl.textContent = e.message; profileSaveErrorEl.hidden = false;
    });
  });

  // ---- Contextual relationship actions (section 6): + Add Sibling/Child/Spouse, each a small
  // inline form inside the card itself rather than a separate modal -- one shared shell, built
  // fresh per action so there's exactly one place that knows how to build it. ----
  var ADD_ACTION = {
    sibling: { route: "sibling", needsGroupContext: false,
      name: function () { return T("family.tree.sibling_name", "Sibling's Name"); },
      add: function () { return T("family.tree.add_sibling", "Add Sibling"); } },
    child: { route: "child", needsGroupContext: true,
      name: function () { return T("family.tree.child_name", "Child's Name"); },
      add: function () { return T("family.tree.add_child", "Add Child"); } },
    spouse: { route: "spouse", needsGroupContext: false,
      name: function () { return T("family.tree.spouse_name", "Spouse's Name"); },
      add: function () { return T("family.tree.add_spouse", "Add Spouse"); } },
  };

  function openInlineAddForm(kind) {
    var cfg = ADD_ACTION[kind];
    profileActionErrorEl.hidden = true;
    profileInlineFormEl.innerHTML = "";
    profileInlineFormEl.hidden = false;

    var nameLabel = el("label", "qm-field");
    nameLabel.appendChild(el("span", "", cfg.name()));
    var nameInputEl = document.createElement("input");
    nameInputEl.type = "text"; nameInputEl.maxLength = 80;
    nameLabel.appendChild(nameInputEl);
    profileInlineFormEl.appendChild(nameLabel);

    var genderGroup = el("div", "qm-gender-group");
    var chosenGender = null;
    [["male", "👦"], ["female", "👧"], ["both", "⚧️"]].forEach(function (g) {
      var genderBtn = document.createElement("button");
      genderBtn.type = "button"; genderBtn.className = "qm-gender-btn";
      genderBtn.appendChild(document.createTextNode(g[1]));
      genderBtn.appendChild(el("span", "", genderLabel(g[0])));
      genderBtn.addEventListener("click", function () {
        chosenGender = g[0];
        Array.prototype.forEach.call(genderGroup.children, function (b) { b.classList.toggle("is-active", b === genderBtn); });
      });
      genderGroup.appendChild(genderBtn);
    });
    profileInlineFormEl.appendChild(genderGroup);

    var actionsRow = el("div", "qm-summary-actions");
    var cancelBtn = el("button", "qm-btn qm-btn-ghost", T("family.tree.cancel", "Cancel"));
    cancelBtn.type = "button";
    cancelBtn.addEventListener("click", function () { profileInlineFormEl.hidden = true; profileInlineFormEl.innerHTML = ""; });
    var saveBtn = el("button", "qm-btn qm-btn-primary", cfg.add());
    saveBtn.type = "button";
    saveBtn.addEventListener("click", function () {
      var name = nameInputEl.value.trim();
      if (!name) { profileActionErrorEl.textContent = T("family.tree.name_required", "A name is required."); profileActionErrorEl.hidden = false; return; }
      var payload = { name: name, gender: chosenGender };
      if (cfg.needsGroupContext && profile.contextGroupId) payload.group_id = profile.contextGroupId;
      var actedNodeId = profile.nodeId;
      saveBtn.disabled = true; saveBtn.textContent = T("family.tree.adding", "Adding…");
      api("/api/family/person/" + actedNodeId + "/" + cfg.route, payload).then(function (result) {
        refresh();
        profileInlineFormEl.hidden = true; profileInlineFormEl.innerHTML = "";
        return api("/api/family/person/" + result.node_id + "/cascade").then(function (cascade) {
          if (cascade) openProfileCard(cascade.node, result.group_id || profile.contextGroupId);
        });
      }).catch(function (e) {
        saveBtn.disabled = false; saveBtn.textContent = cfg.add();
        profileActionErrorEl.textContent = e.message; profileActionErrorEl.hidden = false;
      });
    });
    actionsRow.appendChild(cancelBtn);
    actionsRow.appendChild(saveBtn);
    profileInlineFormEl.appendChild(actionsRow);
    nameInputEl.focus();
  }

  document.getElementById("ft-profile-add-sibling-btn").addEventListener("click", function () { openInlineAddForm("sibling"); });
  document.getElementById("ft-profile-add-child-btn").addEventListener("click", function () { openInlineAddForm("child"); });
  document.getElementById("ft-profile-add-spouse-btn").addEventListener("click", function () { openInlineAddForm("spouse"); });

  // ---- "+Add" modal (2026-10-20): fills a missing husband-/wife-side parents' unit (POST
  // .../add-parents) -- structurally different from Add Sibling/Child/Spouse (which act on a
  // specific PERSON's own units, see the Profile Card above): this fills an EMPTY top-level slot
  // that isn't tied to any one clickable person yet. 'child' mode is gone (2026-11-01) -- Add
  // Sibling/Add Child moved to the Profile Card. ----
  var addModal = document.getElementById("ft-add-modal");
  var addModalTitle = document.getElementById("ft-add-modal-title");
  var addFatherInput = document.getElementById("ft-add-father-name");
  var addMotherInput = document.getElementById("ft-add-mother-name");
  var addErrorEl = document.getElementById("ft-add-error");
  var addState = { groupId: null, side: null };

  addModal.addEventListener("click", function (e) {
    if (e.target === addModal || e.target.hasAttribute("data-close")) addModal.hidden = true;
  });

  function openAddModal(opts) {
    addState.groupId = opts.groupId;
    addState.side = opts.side || null;
    addErrorEl.hidden = true;
    addFatherInput.value = ""; addMotherInput.value = "";
    addModalTitle.textContent = opts.side === "husband" ? T("family.tree.add_fathers_family", "Add Father's Family") : T("family.tree.add_mothers_family", "Add Mother's Family");
    addModal.hidden = false;
  }

  function reloadAfterAdd() {
    addModal.hidden = true;
    refresh();
  }

  document.getElementById("ft-add-save-btn").addEventListener("click", function () {
    addErrorEl.hidden = true;
    var father = addFatherInput.value.trim(), mother = addMotherInput.value.trim();
    if (!father && !mother) { addErrorEl.textContent = T("family.tree.parent_name_required", "Enter at least one parent's name."); addErrorEl.hidden = false; return; }
    api("/api/family/node/" + addState.groupId + "/add-parents", {
      side: addState.side,
      father: father ? { name: father } : null,
      mother: mother ? { name: mother } : null,
    }).then(reloadAfterAdd).catch(function (e) { addErrorEl.textContent = e.message; addErrorEl.hidden = false; });
  });

  // ---- Members modal (2026-10-25): who's actually in this unit, with their role, plus an
  // "Add Member by Public ID" box -- previously the only way to see a unit's membership was the
  // D3 cards themselves, and there was no admin-initiated invite at all for Family Groups (only
  // the self-service "request to join" flow). ----
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function genderLabel(g) {
    return { male: T("family.tree.male", "Male"), female: T("family.tree.female", "Female"), both: T("family.tree.third_gender", "Third Gender") }[g];
  }
  // 'founder' | 'admin' | 'member' (2026-10-27) -- the honest three-way label. A unit's creator
  // is also always granted admin even when they're just a plain child (create_group()'s own
  // additive grant), so is_admin alone can't tell them apart from an actual husband/wife founder.
  function roleLabel(r) {
    return { founder: T("family.tree.role_founder", "Founder"), admin: T("family.tree.role_admin", "Admin"), member: T("family.tree.role_member", "Member") }[r];
  }

  var membersModal = document.getElementById("ft-members-modal");
  var membersList = document.getElementById("ft-members-list");
  var membersSearchInput = document.getElementById("ft-members-search-input");
  var membersSearchResult = document.getElementById("ft-members-search-result");
  var membersErrorEl = document.getElementById("ft-members-error");

  membersModal.addEventListener("click", function (e) {
    if (e.target === membersModal || e.target.hasAttribute("data-close")) membersModal.hidden = true;
  });

  function renderMembersList(members) {
    membersList.innerHTML = "";
    members.forEach(function (m) {
      var li = el("li", "ft-member-row");
      if (window.QMAvatar) li.appendChild(QMAvatar.render(m, 40));
      var textWrap = el("div", "ft-member-text");
      textWrap.appendChild(el("b", "", m.you ? T("family.tree.name_you", "{name} (You)", { name: m.name }) : m.name));
      var meta = [genderLabel(m.gender) || m.gender, m.age_group, m.present_location].filter(Boolean).join(" · ");
      textWrap.appendChild(el("span", "ft-member-meta", meta));
      li.appendChild(textWrap);
      li.appendChild(el("span", "ft-member-role" + (m.role !== "member" ? " is-admin" : ""), roleLabel(m.role) || roleLabel("member")));
      membersList.appendChild(li);
    });
  }

  function openMembersModal() {
    if (!state.currentGroupId) return;
    membersErrorEl.hidden = true;
    membersSearchInput.value = "";
    membersSearchResult.innerHTML = "";
    membersModal.hidden = false;
    api("/api/family-groups/" + state.currentGroupId + "/members").then(function (d) {
      renderMembersList(d.members);
    }).catch(function (e) {
      membersErrorEl.textContent = e.message;
      membersErrorEl.hidden = false;
    });
  }

  var membersBtn = document.getElementById("ft-members-btn");
  if (membersBtn) membersBtn.addEventListener("click", openMembersModal);

  // 2026-10-27: no specific placeholder node is in play here (this is the general "Add Member,"
  // not editing a known Father/Mother/Spouse/Child slot) -- so the shared auto-search's action is
  // always "Invite" (POST .../invite), never "Link". See wireAutoSearch()'s own note for why the
  // two call sites share this search/preview UI but differ in what the button does.
  wireAutoSearch(membersSearchInput, membersSearchResult, membersErrorEl, function () { return T("family.tree.send_invite", "Send Invite"); }, function (p, btn) {
    btn.disabled = true; btn.textContent = T("family.tree.inviting", "Inviting…");
    api("/api/family-groups/" + state.currentGroupId + "/invite", { user_id: p.user_id }).then(function () {
      btn.textContent = T("family.tree.invited", "✓ Invited"); membersSearchInput.value = "";
    }).catch(function (e) {
      btn.disabled = false; btn.textContent = T("family.tree.send_invite", "Send Invite");
      membersErrorEl.textContent = e.message; membersErrorEl.hidden = false;
    });
  });

  // closeChat (2026-10-28) is gone along with the slide-in panel it used to close (2026-11-25) --
  // social.js's showTab() guards every call with `&& window.QMFamilyTree.closeChat`, so leaving
  // the property off entirely (rather than a no-op stub) is enough; that guard just goes false now.
  window.QMFamilyTree = { showTree: showTree, showFullTree: showFullTree };
})();
