/* qm_line_icons.js -- dashboard v2 (owner approved the v2 mockups, 26 Dec 2026): thin line icons
 * in place of the colour emoji on the Dashboard's own chrome (headings, buttons, labels, tabs,
 * empty states). Loaded by templates/dashboard.html and, since 27 Dec 2026, the other themed pages
 * (templates/partials/_vedic_pages.html), only with the Vedic theme on.
 *
 * Many of those emoji live inside translated strings ("💰 Wallet" in all 13 languages), so they
 * can't be taken out of the templates without re-translating the catalogue. Instead this swaps
 * them in the page: an emoji at the start of a text gets a matching line icon, any other emoji in
 * chrome text is dropped. It runs again whenever the page redraws text (a language switch, a
 * board loading), and it never touches what members write: posts, comments, chat, names, inputs.
 */
(function () {
  "use strict";
  if (!document.body || !document.body.classList.contains("qm-vedic")) return;

  var P = {
    people: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.8-3.4 3.2-5 6-5s5.2 1.6 6 5"/><circle cx="17" cy="9" r="2.4"/><path d="M16 14c2.4.2 4.2 1.7 5 4.6"/>',
    person: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
    ballot: '<path d="M4 13h16v7H4zM8 13V5h8v8M10 8.5l1.5 1.5 3-3"/>',
    snow: '<path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5"/>',
    flag: '<path d="M6 21V4M6 4h11l-2 4 2 4H6"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/>',
    pencil: '<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>',
    play: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l6-3.5z"/>',
    compass: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    camera: '<path d="M4 8h3l2-2.5h6L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
    wallet: '<path d="M4 7h14a2 2 0 012 2v9H4zM4 7l11-3v3M16 12.5h4"/>',
    id: '<rect x="3" y="5" width="18" height="14" rx="1"/><circle cx="9" cy="11" r="2.2"/><path d="M5.5 16.5c.6-1.7 1.9-2.6 3.5-2.6s2.9.9 3.5 2.6M15 10h3.5M15 13.5h3.5"/>',
    mail: '<rect x="3" y="5.5" width="18" height="13" rx="1"/><path d="M3.5 6.5 12 13l8.5-6.5"/>',
    pin: '<path d="M12 21s-6.5-6.2-6.5-11a6.5 6.5 0 0113 0c0 4.8-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.4"/>',
    lotus: '<path d="M12 18c-4 0-7-2-8-5 3 0 5.5 1 8 5 2.5-4 5-5 8-5-1 3-4 5-8 5zM12 18c-2-3-2-7 0-11 2 4 2 8 0 11z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    sprout: '<path d="M12 21v-9M12 12c0-4 3-6 7-6 0 4-3 6-7 6zM12 14c0-3-2.5-5-6-5 0 3 2.5 5 6 5z"/>',
    coin: '<circle cx="12" cy="12" r="8"/><path d="M12 7.5v9M9.5 9.5h3.8a1.7 1.7 0 010 3.4h-2.6a1.7 1.7 0 000 3.4h3.8"/>',
    chart: '<path d="M5 20V11M10 20V5M15 20v-7M20 20V9M3 20h18"/>',
    megaphone: '<path d="M4 10v4h3l8 4V6l-8 4zM18 9.5a3.5 3.5 0 010 5M7 14l1.5 5"/>',
    medal: '<circle cx="12" cy="15" r="5"/><path d="M8.5 3h7L13.5 10M10.5 10 8.5 3"/>',
    calendar: '<rect x="3.5" y="5" width="17" height="15" rx="1"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    flame: '<path d="M12 21c-3.5 0-6-2.4-6-5.6 0-3.6 3-5.4 3.5-9.4C12 7.4 13 10 13 11.5c1-1 1.4-2.2 1.4-3.5 2.4 1.8 3.6 4.4 3.6 7.4 0 3.2-2.5 5.6-6 5.6z"/>',
    scale: '<path d="M12 4v16M5 20h14M4 8h16M7 8l-3 6h6zM17 8l-3 6h6z"/>',
    shield: '<path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z"/>',
    door: '<path d="M14 4h4a2 2 0 012 2v12a2 2 0 01-2 2h-4M10 16l-4-4 4-4M6 12h10"/>',
    tree: '<path d="M12 21v-6M12 15l-5 0 5-11 5 11z"/>',
    home: '<path d="M4 11l8-6 8 6M6 9.5V20h12V9.5M10 20v-5h4v5"/>',
    lock: '<rect x="5" y="10" width="14" height="10" rx="1"/><path d="M8 10V7a4 4 0 018 0v3"/>',
    case: '<rect x="3.5" y="7.5" width="17" height="12" rx="1"/><path d="M9 7.5V5h6v2.5M3.5 12.5h17"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8-8M16 7l2 2M14 9l2 2"/>',
    folder: '<path d="M3.5 6.5h6l2 2h9v10h-17z"/>',
    flask: '<path d="M9.5 3h5M10.5 3v6L5 19h14L13.5 9V3"/>',
    contacts: '<rect x="4" y="3.5" width="15" height="17" rx="1"/><circle cx="11.5" cy="10" r="2.5"/><path d="M8 16c.7-1.8 2-2.8 3.5-2.8S14.3 14.2 15 16M2.5 7.5H5M2.5 12H5M2.5 16.5H5"/>',
    globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18"/>',
    handshake: '<path d="M3 11l4-4 5 3 5-3 4 4-5 5-4-2-4 2zM8.5 14.5 11 17M12 13.5l2.5 2.5"/>',
    om: '<circle cx="12" cy="12" r="9"/><path d="M8 10.5c1.5-1.5 4-1 4 1s-2.5 2.5-4 1.5M12 11.5c2 0 3.5 1 3.5 3s-2 3-4 2"/>',
    trophy: '<path d="M8 4h8v5a4 4 0 01-8 0zM8 6H5c0 3 1.5 4.5 3 4.5M16 6h3c0 3-1.5 4.5-3 4.5M12 13v4M8.5 20h7"/>',
    planet: '<circle cx="12" cy="12" r="5"/><path d="M3.5 15.5c-1-1.7 2.4-4.5 7.8-6.5s10.2-2 11.2-.3c.7 1.3-1.3 3.4-4.8 5.3"/>',
    gender: '<circle cx="10" cy="14" r="5"/><path d="M14 10l6-6M15.5 4H20v4.5"/>',
    sign: '<circle cx="12" cy="12" r="9"/><path d="M8 9c0-2 3-2 4 1 1-3 4-3 4-1M12 10v8"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    bell: '<path d="M12 3a6 6 0 00-6 6v3.5L4 16h16l-2-3.5V9a6 6 0 00-6-6z"/><path d="M9.5 19a2.5 2.5 0 005 0"/>',
    alert: '<path d="M12 3l9.5 17h-19zM12 10v4.5M12 17.5v.5"/>',
    book: '<path d="M4 5.5c3-1 5.5-1 8 .5 2.5-1.5 5-1.5 8-.5V19c-3-1-5.5-1-8 .5-2.5-1.5-5-1.5-8-.5zM12 6v13.5"/>',
    map: '<path d="M3.5 6.5 9 4.5l6 2 5.5-2v13l-5.5 2-6-2-5.5 2zM9 4.5v13M15 6.5v13"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M11 18.5h2"/>',
    building: '<path d="M5 20V5h9v15M14 10h5v10M3 20h18M8 8h3M8 11.5h3M8 15h3"/>',
  };
  var MAP = {
    "👥": "people", "👤": "person", "🧑": "person", "👨‍⚖️": "person", "👩‍⚖️": "person", "🧑‍💻": "person",
    "🗳": "ballot", "❄": "snow", "🚨": "alert", "🪐": "planet", "✏": "pencil", "🎓": "play", "🧭": "compass",
    "📷": "camera", "💰": "wallet", "🆔": "id", "✉": "mail", "📧": "mail", "📍": "pin", "🪷": "lotus", "🕘": "clock",
    "🔎": "search", "🔍": "search", "🌱": "sprout", "🔷": "coin", "🪙": "coin", "📊": "chart", "📢": "megaphone",
    "🏅": "medal", "📅": "calendar", "🔥": "flame", "⚖": "scale", "🛡": "shield", "🚪": "door", "🌳": "tree",
    "🏠": "home", "🏡": "home", "🔒": "lock", "🔐": "lock", "💼": "case", "➕": "plus", "🔑": "key", "🗂": "folder",
    "🧪": "flask", "📇": "contacts", "🌍": "globe", "🌎": "globe", "🌏": "globe", "🤝": "handshake", "🕉": "om",
    "🏆": "trophy", "⚧": "gender", "♈": "sign", "✅": "check", "✔": "check", "🔔": "bell", "⚠": "alert",
    "📜": "book", "📖": "book", "🗺": "map", "🏘": "building", "🏙": "building", "🏛": "building", "🌐": "globe",
    "📋": "flag", "📌": "pin", "🗣": "people", "✨": "sign", "👍": "check", "💬": "mail", "📝": "pencil",
    "📱": "phone", "📞": "phone", "🔢": "id", "👪": "people", "👨‍👩‍👧": "people", "📨": "mail", "📥": "mail", "📤": "mail", "🚀": "sprout",
  };
  var EMOJI = /(?:\p{Extended_Pictographic}|\p{Regional_Indicator})(?:\uFE0F|\u20E3|[\u{1F3FB}-\u{1F3FF}]|\u200D(?:\p{Extended_Pictographic})\uFE0F?)*/gu;
  var LEAD = new RegExp("^\\s*(" + EMOJI.source + ")\\s*", "u");
  // What members write, and form fields: never changed.
  var SKIP = ".bd-preview-title, .bd-text, .bd-comment, .bd-comments, .qm-chat-messages, .ql-editor, .bd-msg, " +
    "textarea, input, select, option, script, style, svg, [contenteditable], .pv-name, .qm-dash-brand-name, " +
    ".bd-preview-who, .bd-read-body, .bd-read-title, .qm-legend-label, .qm-ft-name, .ft-name, code, [data-qm-keep-emoji]";
  var NS = "http://www.w3.org/2000/svg";

  function icon(name) {
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "qm-ico qm-ico-auto");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.innerHTML = P[name];
    return svg;
  }
  function keyOf(emoji) { return emoji.replace(/[\uFE0F\u20E3]/g, "").replace(/[\u{1F3FB}-\u{1F3FF}]/gu, ""); }

  function fixText(node) {
    var text = node.nodeValue;
    EMOJI.lastIndex = 0;
    if (!text || !EMOJI.test(text)) return;
    var parent = node.parentNode;
    if (!parent || parent.closest(SKIP)) return;
    var lead = LEAD.exec(text), name = null;
    if (lead) name = MAP[keyOf(lead[1])] || MAP[keyOf(lead[1]).split("\u200D")[0]] || null;
    var rest = (lead ? text.slice(lead[0].length) : text).replace(EMOJI, "").replace(/\s{2,}/g, " ");
    node.nodeValue = rest;
    // An icon only where the emoji led the text, and only once per element.
    if (name && !(node.previousSibling && node.previousSibling.nodeType === 1 && node.previousSibling.classList && node.previousSibling.classList.contains("qm-ico-auto"))) {
      parent.insertBefore(icon(name), node);
      if (rest && !/^\s/.test(rest)) node.nodeValue = " " + rest;
    }
  }
  function sweep(root) {
    if (!root) return;
    if (root.nodeType === 3) { fixText(root); return; }
    if (root.nodeType !== 1 || root.closest(SKIP)) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), n, list = [];
    while ((n = walker.nextNode())) list.push(n);
    list.forEach(fixText);
    // Placeholders and titles shown as text by the browser.
    root.querySelectorAll("[placeholder]").forEach(function (el) {
      var v = el.getAttribute("placeholder"); EMOJI.lastIndex = 0;
      if (v && EMOJI.test(v)) el.setAttribute("placeholder", v.replace(EMOJI, "").trim());
    });
  }

  var pending = [], queued = false;
  function flush() {
    queued = false;
    var roots = pending; pending = [];
    roots.forEach(sweep);
  }
  new MutationObserver(function (records) {
    records.forEach(function (r) {
      if (r.type === "characterData") pending.push(r.target);
      else r.addedNodes.forEach(function (n) { pending.push(n); });
    });
    if (!queued && pending.length) { queued = true; requestAnimationFrame(flush); }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  sweep(document.body);
})();
