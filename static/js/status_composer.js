/* Status composer (owner-approved design, 29 Dec 2026): photos, or a designed card made from text in
   the member's own language + a theme + emoji/sticker, drawn in the browser on a 1080 x 1920 canvas
   (the browser shapes every script correctly) and uploaded like a photo. Plain JS, no framework.

   window.QMStatus.openComposer({ onPosted: fn }) opens it. Pictures go one per request to
   POST /api/status/media (the app-wide limit is 3 MB, so each is resized here to 1600 px first);
   Send posts POST /api/status with the draft ids. The server re-encodes every picture. */
(function () {
  "use strict";

  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  var MAX_TEXT = 700, MAX_IMAGES = 5, SEND_SIDE = 1600, W = 1080, H = 1920;

  // Themes in the site's style: black-and-white base, ocean blue, haldi gold, kumkum.
  var THEMES = [
    { id: "vedic_white", key: "status.theme.vedic_white", en: "Vedic white", bg: ["#FFFFFF", "#F4F1EA"], fg: "#111111", line: "#111111" },
    { id: "vedic_black", key: "status.theme.vedic_black", en: "Vedic black", bg: ["#0B0B0B", "#1E1E1E"], fg: "#FFFFFF", line: "#FFFFFF" },
    { id: "ocean", key: "status.theme.ocean", en: "Ocean", bg: ["#0C2D52", "#164A7E"], fg: "#FFFFFF", line: "#9CC3E6" },
    { id: "haldi", key: "status.theme.haldi", en: "Haldi gold", bg: ["#F2B705", "#F7CF4A"], fg: "#2A1A00", line: "#7B1E1E" },
    { id: "kumkum", key: "status.theme.kumkum", en: "Kumkum", bg: ["#7B1E1E", "#A12B2B"], fg: "#FFFFFF", line: "#F2B705" },
    { id: "leaf", key: "status.theme.leaf", en: "Leaf", bg: ["#1F4D2B", "#2F6B3D"], fg: "#FFFFFF", line: "#CDE8C4" },
    { id: "sunrise", key: "status.theme.sunrise", en: "Sunrise", bg: ["#F28C28", "#F7C873"], fg: "#2A1200", line: "#FFFFFF" },
    { id: "night", key: "status.theme.night", en: "Night sky", bg: ["#060B1F", "#1B2350"], fg: "#FFFFFF", line: "#F2B705" },
    { id: "paper", key: "status.theme.paper", en: "Paper", bg: ["#F3E9D2", "#E9DBBB"], fg: "#3A2A12", line: "#3A2A12" },
    { id: "muted", key: "status.theme.muted", en: "Remembrance", bg: ["#E9E9E9", "#D6D6D6"], fg: "#222222", line: "#555555" }
  ];

  // Templates: a starting point only (theme + sticker + a placeholder line). Not birthday-only.
  var GROUPS = [
    { key: "status.group.wishes", en: "Wishes", items: [
      ["birthday", "Birthday", "haldi", "🎂", "Happy birthday!"],
      ["anniversary", "Wedding anniversary", "kumkum", "💐", "Happy anniversary!"],
      ["wedding", "Wedding", "kumkum", "💍", "Best wishes to the couple"],
      ["new_baby", "New baby", "paper", "👶", "Welcome, little one"],
      ["get_well", "Get well soon", "leaf", "🌿", "Get well soon"]] },
    { key: "status.group.festivals", en: "Festivals", items: [
      ["diwali", "Diwali", "night", "🪔", "Happy Diwali"],
      ["holi", "Holi", "sunrise", "🎨", "Happy Holi"],
      ["eid", "Eid", "leaf", "🌙", "Eid Mubarak"],
      ["christmas", "Christmas", "kumkum", "🎄", "Merry Christmas"],
      ["gurpurab", "Gurpurab", "haldi", "🙏", "Gurpurab di lakh lakh vadhaiyan"],
      ["sankranti", "Pongal and Sankranti", "sunrise", "🌾", "Happy harvest festival"],
      ["rath_yatra", "Rath Yatra", "kumkum", "🛕", "Jai Jagannath"],
      ["durga_puja", "Durga Puja", "kumkum", "🌺", "Shubho Durga Puja"],
      ["bihu", "Bihu", "leaf", "🌾", "Happy Bihu"],
      ["onam", "Onam", "haldi", "🌼", "Happy Onam"],
      ["new_year", "New year", "night", "✨", "Happy new year"]] },
    { key: "status.group.village", en: "Village news", items: [
      ["meeting", "Meeting", "ocean", "📣", "Village meeting today at"],
      ["event", "Event", "ocean", "📅", "Come and join us"],
      ["lost_found", "Lost and found", "vedic_white", "🔎", "Lost / found:"],
      ["work_done", "Work done", "leaf", "🛠️", "Work done in our village:"],
      ["thank_you", "Thank you", "haldi", "🙏", "Thank you"]] },
    { key: "status.group.help", en: "Help", items: [
      ["blood", "Blood needed", "kumkum", "🩸", "Blood needed, group:"],
      ["volunteers", "Volunteers needed", "ocean", "🤝", "Volunteers needed for"],
      ["missing", "Missing person", "vedic_white", "📞", "Please inform the council or the police"]] },
    { key: "status.group.achievement", en: "Achievement", items: [
      ["exam", "Exam result", "haldi", "🎓", "Congratulations!"],
      ["sports", "Sports", "leaf", "🏆", "Well played!"],
      ["new_job", "New job", "ocean", "💼", "Congratulations on the new job"],
      ["award", "Award", "haldi", "🏅", "Proud of you"]] },
    { key: "status.group.remembrance", en: "Remembrance", items: [
      ["remembrance", "In memory", "muted", "🕯️", "Shraddhanjali"]] },
    { key: "status.group.thought", en: "Thought", items: [
      ["quote", "Quote of the day", "paper", "❝", ""],
      ["prayer", "Prayer", "vedic_white", "🙏", ""],
      ["plain", "Plain text", "vedic_white", "", ""]] }
  ];
  var EMOJI = ["🙏", "🎂", "🎉", "🪔", "🌺", "🌾", "🛕", "❤️", "😊", "👏", "🎓", "🏆", "📣", "🩸", "🌙", "✨", "🌿", "🕯️", "💐", "🇮🇳"];

  var state, modal, refs, onPosted;

  function themeById(id) { for (var i = 0; i < THEMES.length; i++) if (THEMES[i].id === id) return THEMES[i]; return THEMES[0]; }

  function reset() {
    state = { mode: "card", template: "plain", kind: "normal", theme: "vedic_white", sticker: "", size: "m", align: "center",
              text: "", photos: [], bgPhoto: null, sending: false };
  }

  function build() {
    modal = el("div", "dq-modal stc-modal");
    modal.id = "status-composer-modal";
    modal.hidden = true;
    modal.setAttribute("data-qm-keep-emoji", "");   // members' own emoji, not chrome (qm_line_icons.js)
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    var box = el("div", "dq-modal-box dq-modal-wide stc-box");
    var close = el("button", "dq-modal-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", T("status.close", "Close"));
    close.addEventListener("click", hide);
    var h = el("h3", "stc-title", T("status.composer.title", "Post a status"));
    var sub = el("p", "stc-sub", T("status.composer.sub", "Open for 24 hours in your village and your family. Score shown after the 6:00 AM round."));

    var tabs = el("div", "stc-tabs");
    var tCard = el("button", "stc-tab", T("status.composer.tab_card", "Write a card"));
    var tPhoto = el("button", "stc-tab", T("status.composer.tab_photos", "Photos"));
    [tCard, tPhoto].forEach(function (b) { b.type = "button"; tabs.appendChild(b); });
    tCard.addEventListener("click", function () { state.mode = "card"; paint(); });
    tPhoto.addEventListener("click", function () { state.mode = "photos"; paint(); });

    var body = el("div", "stc-body");
    var left = el("div", "stc-preview-col");
    var canvas = el("canvas", "stc-canvas");
    canvas.width = W; canvas.height = H;
    canvas.setAttribute("aria-label", T("status.composer.preview", "Preview"));
    var photoStrip = el("div", "stc-photo-strip");
    left.appendChild(canvas);
    left.appendChild(photoStrip);

    var right = el("div", "stc-controls");
    // Templates
    var tplWrap = el("div", "stc-section");
    tplWrap.appendChild(el("h4", null, T("status.composer.templates", "Start from")));
    var tplSel = el("select", "stc-select");
    tplSel.setAttribute("aria-label", T("status.composer.templates", "Start from"));
    GROUPS.forEach(function (g) {
      var og = document.createElement("optgroup");
      og.label = T(g.key, g.en);
      g.items.forEach(function (it) {
        var o = document.createElement("option");
        o.value = it[0];
        o.textContent = (it[3] ? it[3] + " " : "") + T("status.tpl." + it[0], it[1]);
        og.appendChild(o);
      });
      tplSel.appendChild(og);
    });
    tplSel.addEventListener("change", function () { applyTemplate(tplSel.value); });
    tplWrap.appendChild(tplSel);
    right.appendChild(tplWrap);

    // Text
    var txtWrap = el("div", "stc-section");
    var lab = el("label", "stc-label", T("status.composer.text_label", "Your words, in your own language"));
    var ta = el("textarea", "stc-text");
    ta.maxLength = MAX_TEXT;
    ta.rows = 4;
    ta.id = "stc-text";
    lab.htmlFor = "stc-text";
    var count = el("small", "stc-count");
    ta.addEventListener("input", function () { state.text = ta.value; paint(); });
    txtWrap.appendChild(lab); txtWrap.appendChild(ta); txtWrap.appendChild(count);
    right.appendChild(txtWrap);

    // Themes
    var thWrap = el("div", "stc-section");
    thWrap.appendChild(el("h4", null, T("status.composer.theme", "Background")));
    var sw = el("div", "stc-swatches");
    THEMES.forEach(function (t) {
      var b = el("button", "stc-swatch");
      b.type = "button";
      b.style.background = "linear-gradient(160deg," + t.bg[0] + "," + t.bg[1] + ")";
      b.title = T(t.key, t.en);
      b.setAttribute("aria-label", T(t.key, t.en));
      b.dataset.theme = t.id;
      b.addEventListener("click", function () { state.theme = t.id; paint(); });
      sw.appendChild(b);
    });
    thWrap.appendChild(sw);
    right.appendChild(thWrap);

    // Sticker + emoji
    var emWrap = el("div", "stc-section");
    emWrap.appendChild(el("h4", null, T("status.composer.sticker", "Sticker and emoji")));
    var em = el("div", "stc-emoji");
    EMOJI.forEach(function (e) {
      var b = el("button", "stc-emo", e);
      b.type = "button";
      b.title = T("status.composer.tap_sticker", "Tap: sticker · long press: add to text");
      b.addEventListener("click", function () { state.sticker = state.sticker === e ? "" : e; paint(); });
      b.addEventListener("contextmenu", function (ev) { ev.preventDefault(); insertAtCursor(ta, e); });
      em.appendChild(b);
    });
    var addEmo = el("button", "stc-mini", T("status.composer.add_to_text", "Add the sticker to the text"));
    addEmo.type = "button";
    addEmo.addEventListener("click", function () { if (state.sticker) insertAtCursor(ta, state.sticker); });
    emWrap.appendChild(em);
    emWrap.appendChild(addEmo);
    right.appendChild(emWrap);

    // Size + align
    var fmt = el("div", "stc-section stc-row");
    [["s", "status.composer.size_s", "Small"], ["m", "status.composer.size_m", "Medium"], ["l", "status.composer.size_l", "Large"]].forEach(function (x) {
      var b = el("button", "stc-mini", T(x[1], x[2]));
      b.type = "button"; b.dataset.size = x[0];
      b.addEventListener("click", function () { state.size = x[0]; paint(); });
      fmt.appendChild(b);
    });
    [["left", "status.composer.align_left", "Left"], ["center", "status.composer.align_center", "Centre"]].forEach(function (x) {
      var b = el("button", "stc-mini", T(x[1], x[2]));
      b.type = "button"; b.dataset.align = x[0];
      b.addEventListener("click", function () { state.align = x[0]; paint(); });
      fmt.appendChild(b);
    });
    right.appendChild(fmt);

    // Photos
    var phWrap = el("div", "stc-section");
    phWrap.appendChild(el("h4", null, T("status.composer.photos", "Photos (up to 5)")));
    var file = el("input");
    file.type = "file"; file.accept = "image/*"; file.multiple = true;
    file.setAttribute("aria-label", T("status.composer.choose_photos", "Choose photos"));
    file.addEventListener("change", function () { addFiles(file.files); file.value = ""; });
    var bgToggle = el("label", "stc-check");
    var bgBox = el("input"); bgBox.type = "checkbox";
    bgBox.addEventListener("change", function () { state.bgPhoto = bgBox.checked && state.photos[0] ? state.photos[0] : null; paint(); });
    bgToggle.appendChild(bgBox);
    bgToggle.appendChild(document.createTextNode(" " + T("status.composer.photo_as_bg", "Use the first photo behind the words")));
    phWrap.appendChild(file);
    phWrap.appendChild(bgToggle);
    right.appendChild(phWrap);

    var err = el("p", "qm-summary-error stc-error");
    err.hidden = true;
    var foot = el("div", "stc-foot");
    var send = el("button", "qm-btn qm-btn-primary stc-send", T("status.composer.send", "Send"));
    send.type = "button";
    send.addEventListener("click", submit);
    var note = el("small", "stc-note");
    foot.appendChild(note);
    foot.appendChild(send);

    body.appendChild(left); body.appendChild(right);
    box.appendChild(close); box.appendChild(h); box.appendChild(sub); box.appendChild(tabs);
    box.appendChild(body); box.appendChild(err); box.appendChild(foot);
    modal.appendChild(box);
    modal.addEventListener("click", function (e) { if (e.target === modal) hide(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !modal.hidden) hide(); });
    document.body.appendChild(modal);
    refs = { canvas: canvas, ta: ta, count: count, tplSel: tplSel, tCard: tCard, tPhoto: tPhoto, sw: sw, fmt: fmt,
             strip: photoStrip, err: err, send: send, txtWrap: txtWrap, thWrap: thWrap, emWrap: emWrap, bgBox: bgBox,
             tplWrap: tplWrap, h: h, sub: sub, note: note };
  }

  function insertAtCursor(ta, s) {
    var a = ta.selectionStart || ta.value.length, b = ta.selectionEnd || a;
    ta.value = (ta.value.slice(0, a) + s + ta.value.slice(b)).slice(0, MAX_TEXT);
    ta.focus();
    state.text = ta.value;
    paint();
  }

  function applyTemplate(id) {
    GROUPS.forEach(function (g) {
      g.items.forEach(function (it) {
        if (it[0] !== id) return;
        state.template = id;
        state.theme = it[2];
        state.sticker = it[3];
        state.kind = id === "remembrance" ? "remembrance" : "normal";
        if (!state.text || state.textFromTemplate) {
          state.text = it[4] ? T("status.tpl." + id + ".line", it[4]) : "";
          state.textFromTemplate = true;
          refs.ta.value = state.text;
        }
      });
    });
    paint();
  }

  // ---- drawing the card ----
  function fontFamily() {
    return '"Noto Sans", "Noto Sans Devanagari", "Noto Sans Oriya", "Noto Sans Bengali", "Noto Sans Tamil", ' +
      '"Noto Sans Telugu", "Noto Sans Kannada", "Noto Sans Malayalam", "Noto Sans Gujarati", "Noto Sans Gurmukhi", ' +
      '"Noto Nastaliq Urdu", system-ui, sans-serif';
  }
  function wrapLines(ctx, text, maxW) {
    var out = [];
    String(text).split(/\n/).forEach(function (para) {
      var words = para.split(/(\s+)/), line = "";
      words.forEach(function (w) {
        var test = line + w;
        if (ctx.measureText(test).width > maxW && line.trim()) { out.push(line.trim()); line = w.trimStart(); }
        else line = test;
        while (ctx.measureText(line).width > maxW && line.length > 1) {   // one very long word
          var cut = line.length - 1;
          while (cut > 1 && ctx.measureText(line.slice(0, cut)).width > maxW) cut--;
          out.push(line.slice(0, cut)); line = line.slice(cut);
        }
      });
      out.push(line.trim());
    });
    return out;
  }
  function draw() {
    var c = refs.canvas, ctx = c.getContext("2d"), th = themeById(state.theme);
    var g = ctx.createLinearGradient(0, 0, W * 0.4, H);
    g.addColorStop(0, th.bg[0]); g.addColorStop(1, th.bg[1]);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    var fg = th.fg;
    if (state.bgPhoto && state.bgPhoto.img) {
      var im = state.bgPhoto.img, s = Math.max(W / im.width, H / im.height);
      ctx.drawImage(im, (W - im.width * s) / 2, (H - im.height * s) / 2, im.width * s, im.height * s);
      ctx.fillStyle = "rgba(0,0,0,0.45)";
      ctx.fillRect(0, 0, W, H);
      fg = "#FFFFFF";
    }
    // a thin double frame, the site's Vedic line
    ctx.strokeStyle = th.line; ctx.globalAlpha = 0.55; ctx.lineWidth = 4;
    ctx.strokeRect(48, 48, W - 96, H - 96);
    ctx.lineWidth = 2; ctx.strokeRect(64, 64, W - 128, H - 128);
    ctx.globalAlpha = 1;
    var y = H * 0.30;
    if (state.sticker) {
      ctx.font = "220px " + fontFamily();
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(state.sticker, W / 2, H * 0.22);
      y = H * 0.40;
    }
    var size = { s: 60, m: 80, l: 108 }[state.size];
    var text = state.text || "";
    ctx.fillStyle = fg;
    ctx.textBaseline = "top";
    ctx.textAlign = state.align === "left" ? "left" : "center";
    ctx.direction = /[\u0600-\u06FF]/.test(text) ? "rtl" : "ltr";
    var lines;
    for (;;) {   // shrink until it fits
      ctx.font = "600 " + size + "px " + fontFamily();
      lines = wrapLines(ctx, text, W - 220);
      if (y + lines.length * size * 1.35 < H - 160 || size <= 36) break;
      size -= 6;
    }
    var x = state.align === "left" ? 120 : W / 2;
    if (ctx.direction === "rtl" && state.align === "left") { ctx.textAlign = "right"; x = W - 120; }
    lines.forEach(function (ln, i) { ctx.fillText(ln, x, y + i * size * 1.35); });
  }

  // ---- photos ----
  function resize(file) {
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file), im = new Image();
      im.onload = function () {
        var s = Math.min(1, SEND_SIDE / Math.max(im.width, im.height));
        var c = document.createElement("canvas");
        c.width = Math.round(im.width * s); c.height = Math.round(im.height * s);
        c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        c.toBlob(function (b) { b ? resolve({ blob: b, img: c }) : reject(new Error("resize")); }, "image/jpeg", 0.88);
      };
      im.onerror = function () { URL.revokeObjectURL(url); reject(new Error(T("status.err.image_type", "This file is not a picture we can read."))); };
      im.src = url;
    });
  }
  function upload(blob, generated) {
    var fd = new FormData();
    fd.append("image", blob, "status.jpg");
    if (generated) fd.append("generated", "1");
    return fetch("/api/status/media", { method: "POST", body: fd, credentials: "same-origin" }).then(function (r) {
      return r.json().then(function (d) {
        if (!r.ok) throw new Error(errText(d));
        return d;
      });
    });
  }
  function addFiles(files) {
    var list = Array.prototype.slice.call(files || []);
    var room = MAX_IMAGES - state.photos.length - (state.mode === "card" && state.text ? 1 : 0);
    if (list.length > room) {
      showErr(T("status.err.too_many_images", "A status can have at most {n} images.", { n: MAX_IMAGES }));
      list = list.slice(0, Math.max(0, room));
    }
    list.forEach(function (f) {
      var item = { id: null, img: null, busy: true };
      state.photos.push(item);
      paint();
      resize(f).then(function (r) {
        item.img = r.img;
        return upload(r.blob, false);
      }).then(function (d) {
        item.id = d.id; item.busy = false; paint();
      }).catch(function (e) {
        state.photos.splice(state.photos.indexOf(item), 1);
        showErr(e.message); paint();
      });
    });
  }
  function paintStrip() {
    var s = refs.strip;
    s.textContent = "";
    state.photos.forEach(function (p, i) {
      var cell = el("div", "stc-thumb" + (p.busy ? " is-busy" : ""));
      if (p.img) {
        var c = document.createElement("canvas");
        c.width = 96; c.height = 96;
        var k = Math.max(96 / p.img.width, 96 / p.img.height);
        c.getContext("2d").drawImage(p.img, (96 - p.img.width * k) / 2, (96 - p.img.height * k) / 2, p.img.width * k, p.img.height * k);
        cell.appendChild(c);
      }
      var left = el("button", "stc-thumb-btn", "‹");
      left.type = "button"; left.setAttribute("aria-label", T("status.composer.move_left", "Move left"));
      left.disabled = i === 0;
      left.addEventListener("click", function () { var t = state.photos[i - 1]; state.photos[i - 1] = p; state.photos[i] = t; paint(); });
      var rm = el("button", "stc-thumb-btn", "×");
      rm.type = "button"; rm.setAttribute("aria-label", T("status.composer.remove", "Remove"));
      rm.addEventListener("click", function () {
        state.photos.splice(i, 1);
        if (p.id) fetch("/api/status/media/" + p.id, { method: "DELETE", credentials: "same-origin" });
        if (state.bgPhoto === p) { state.bgPhoto = null; refs.bgBox.checked = false; }
        paint();
      });
      cell.appendChild(left); cell.appendChild(rm);
      s.appendChild(cell);
    });
  }

  function paint() {
    refs.tCard.classList.toggle("is-on", state.mode === "card");
    refs.tPhoto.classList.toggle("is-on", state.mode === "photos");
    var card = state.mode === "card";
    // The words box stays in both tabs: on Photos it is the caption shown under the pictures.
    [refs.thWrap, refs.emWrap, refs.fmt, refs.tplWrap].forEach(function (x) { x.hidden = !card; });
    refs.canvas.hidden = !card;
    Array.prototype.forEach.call(refs.sw.children, function (b) { b.classList.toggle("is-on", b.dataset.theme === state.theme); });
    Array.prototype.forEach.call(refs.fmt.children, function (b) {
      b.classList.toggle("is-on", b.dataset.size === state.size || b.dataset.align === state.align);
    });
    refs.count.textContent = T("status.composer.count", "{n} of {max}", { n: (state.text || "").length, max: MAX_TEXT });
    refs.send.disabled = state.sending || state.photos.some(function (p) { return p.busy; });
    if (state.bgPhoto && state.photos.indexOf(state.bgPhoto) < 0) state.bgPhoto = null;
    if (refs.bgBox.checked && !state.bgPhoto && state.photos[0]) state.bgPhoto = state.photos[0];
    if (card) draw();
    paintStrip();
  }

  function errText(d) {
    if (d && d.error_code) return T("status.err." + d.error_code.replace(/^status\./, ""), d.error || "Something went wrong.");
    return (d && d.error) || T("status.err.generic", "Something went wrong. Try again.");
  }
  function showErr(msg) { refs.err.textContent = msg; refs.err.hidden = !msg; }

  function submit() {
    showErr("");
    var text = (state.text || "").trim();
    var photoIds = state.photos.filter(function (p) { return p.id; }).map(function (p) { return p.id; });
    var useCard = state.mode === "card" && (text || state.sticker);
    var keepPictures = editing && !useCard && !photoIds.length && (editing.media_count || 0) > 0;
    if (!useCard && !photoIds.length && !keepPictures && !(editing && text)) {
      showErr(T("status.err.empty", "Write something or add a picture first.")); return;
    }
    state.sending = true; paint();
    var cardPromise = Promise.resolve(null);
    if (useCard) {
      draw();
      cardPromise = new Promise(function (res, rej) {
        refs.canvas.toBlob(function (b) { b ? res(b) : rej(new Error("canvas")); }, "image/jpeg", 0.9);
      }).then(function (b) { return upload(b, true); });
    }
    cardPromise.then(function (card) {
      var ids = card ? [card.id].concat(photoIds.filter(function (id) { return !state.bgPhoto || id !== state.bgPhoto.id; })) : photoIds;
      var theme = useCard ? { template: state.template, theme: state.theme, sticker: state.sticker,
                              size: state.size, align: state.align, photo_bg: !!state.bgPhoto } : null;
      var body = { text: text, kind: state.kind, media_ids: ids.slice(0, MAX_IMAGES), theme: theme };
      if (editing) {
        // Edit: the kind never changes; pictures are replaced only when new ones were made or added.
        delete body.kind;
        if (keepPictures || (!useCard && !ids.length)) { delete body.media_ids; delete body.theme; }
      }
      return fetch(editing ? "/api/status/" + editing.id : "/api/status", {
        method: editing ? "PATCH" : "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      }).then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(errText(d)); return d; }); });
    }).then(function (d) {
      state.sending = false;
      hide();
      if (onPosted) onPosted(d);
    }).catch(function (e) {
      state.sending = false; paint(); showErr(e.message);
    });
  }

  var editing = null;   // the status being edited (owner rule 29 Dec 2026: editable for 1 hour after posting)

  function show(opts) {
    if (!modal) build();
    onPosted = opts && opts.onPosted;
    editing = (opts && opts.edit) || null;
    reset();
    refs.ta.value = "";
    refs.tplSel.value = "plain";
    refs.bgBox.checked = false;
    if (editing) {
      var th = editing.theme || null;
      state.text = editing.text || "";
      state.kind = editing.kind || "normal";
      if (th) {
        state.mode = "card";
        ["template", "theme", "sticker", "size", "align"].forEach(function (k) { if (th[k]) state[k] = th[k]; });
        if (refs.tplSel.querySelector('option[value="' + state.template + '"]')) refs.tplSel.value = state.template;
      } else {
        state.mode = "photos";
      }
      refs.ta.value = state.text;
    }
    refs.h.textContent = editing ? T("status.composer.edit_title", "Edit your status") : T("status.composer.title", "Post a status");
    refs.sub.textContent = editing
      ? T("status.composer.edit_sub", "You can edit for 1 hour after posting. Votes already given stay as they are.")
      : T("status.composer.sub", "Open for 24 hours in your village and your family. Score shown after the 6:00 AM round.");
    refs.note.textContent = editing
      ? (editing.theme ? "" : T("status.composer.edit_photos_note", "Your pictures stay as they are unless you add new ones here."))
      : T("status.composer.rules", "One status every 24 hours. You can edit it for 1 hour, and delete it during its 24 hours in your village.");
    refs.send.textContent = editing ? T("status.composer.save", "Save changes") : T("status.composer.send", "Send");
    showErr("");
    modal.hidden = false;
    paint();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { if (!modal.hidden) paint(); });
    setTimeout(function () { refs.ta.focus(); }, 30);
  }
  function hide() { if (modal) modal.hidden = true; }

  window.QMStatus = window.QMStatus || {};
  window.QMStatus.openComposer = show;
  window.QMStatus._composerThemes = THEMES;
  window.QMStatus._composerGroups = GROUPS;
})();
