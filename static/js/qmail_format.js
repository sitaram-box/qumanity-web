/**
 * qmail_format.js — the Qmail formatted-text renderer (2026-10-18), extracted out of
 * dashboard.js rather than kept as a second copy. Shared by three consumers: dashboard.js (the
 * Admin Panel's council detail view, apOpenCouncil), dash_extras.js (the dashboard's member
 * mailbox card), and the standalone /qmail page's own script once it exists. One function, one
 * definition -- the same reason social_core.regenerate_account_id() is this codebase's one place
 * account_id changes, not two that could drift apart.
 *
 * There is no HTML string anywhere in this function, on purpose: every piece of user text reaches
 * the page only through textContent or an element property, never innerHTML, so a <script> typed
 * into a message body is inert text in every case, not something that needs sanitising -- see
 * docs/QMAIL.md's note on why no sanitiser library is installed. Only three constructs are
 * recognised (**bold**, _italic_, [text](url)); everything else, including any literal angle
 * bracket, is plain text. A link whose url is not http(s) renders as its label only, never as an
 * <a> -- this is what keeps a javascript: URL from ever becoming clickable.
 *
 * Must load BEFORE dashboard.js and dash_extras.js in templates/dashboard.html (and before the
 * /qmail page's own script, once it exists) -- each calls window.qmRenderFormattedText at
 * render time, and it must already be defined when they run.
 *
 * qmRenderBlockFormattedText (2026-12-01, Collective Board overhaul): a second entry point, for
 * board.js only -- Qmail's own qmRenderFormattedText above is untouched and still line-based,
 * inline-only. Board posts additionally allow block-level constructs ("- item" / "1. item" lists,
 * and a pipe-table block) written by board_editor.js's Quill-to-markup conversion -- still plain
 * text, still built into real DOM nodes via createElement/textContent, never innerHTML or a parsed
 * HTML string. Reuses qmRenderLineInto for the inline bold/italic/link run inside each line/cell.
 */
(function () {
  "use strict";

  function qmRenderFormattedText(text) {
    var frag = document.createDocumentFragment();
    String(text || "").split("\n").forEach(function (line, i) {
      if (i > 0) frag.appendChild(document.createElement("br"));
      qmRenderLineInto(frag, line);
    });
    return frag;
  }

  function qmRenderLineInto(frag, line) {
    var re = /\*\*([^*]+)\*\*|_([^_]+)_|\[([^\]]+)\]\(([^)]+)\)/g;
    var last = 0, m;
    while ((m = re.exec(line)) !== null) {
      if (m.index > last) frag.appendChild(document.createTextNode(line.slice(last, m.index)));
      if (m[1] !== undefined) {
        var b = document.createElement("b");
        b.textContent = m[1];
        frag.appendChild(b);
      } else if (m[2] !== undefined) {
        var it = document.createElement("i");
        it.textContent = m[2];
        frag.appendChild(it);
      } else if (/^https?:\/\//i.test(m[4])) {
        var a = document.createElement("a");
        a.href = m[4];
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = m[3];
        frag.appendChild(a);
      } else {
        frag.appendChild(document.createTextNode(m[3]));
      }
      last = re.lastIndex;
    }
    if (last < line.length) frag.appendChild(document.createTextNode(line.slice(last)));
  }

  function qmRenderBlockFormattedText(text) {
    var frag = document.createDocumentFragment();
    var lines = String(text || "").split("\n");
    var paraBuffer = [];

    function flushPara() {
      if (!paraBuffer.length) return;
      var p = document.createElement("p");
      paraBuffer.forEach(function (ln, idx) {
        if (idx > 0) p.appendChild(document.createElement("br"));
        qmRenderLineInto(p, ln);
      });
      frag.appendChild(p);
      paraBuffer = [];
    }

    var i = 0;
    while (i < lines.length) {
      var line = lines[i];
      var headerMatch = /^\|(.+)\|\s*$/.exec(line);
      if (headerMatch && i + 1 < lines.length && /^\|(\s*:?-+:?\s*\|)+\s*$/.test(lines[i + 1])) {
        flushPara();
        var headerCells = headerMatch[1].split("|").map(function (c) { return c.trim(); });
        var bodyRows = [];
        i += 2;
        while (i < lines.length && /^\|(.+)\|\s*$/.test(lines[i])) {
          bodyRows.push(lines[i].replace(/^\||\|\s*$/g, "").split("|").map(function (c) { return c.trim(); }));
          i++;
        }
        var table = document.createElement("table");
        table.className = "bd-table";
        var thead = document.createElement("thead"), headTr = document.createElement("tr");
        headerCells.forEach(function (c) { var th = document.createElement("th"); qmRenderLineInto(th, c); headTr.appendChild(th); });
        thead.appendChild(headTr);
        table.appendChild(thead);
        var tbody = document.createElement("tbody");
        bodyRows.forEach(function (r) {
          var tr = document.createElement("tr");
          r.forEach(function (c) { var td = document.createElement("td"); qmRenderLineInto(td, c); tr.appendChild(td); });
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        frag.appendChild(table);
        continue;
      }
      var bulletMatch = /^-\s+(.*)$/.exec(line);
      var orderedMatch = /^\d+\.\s+(.*)$/.exec(line);
      if (bulletMatch || orderedMatch) {
        flushPara();
        var ordered = !!orderedMatch;
        var list = document.createElement(ordered ? "ol" : "ul");
        while (i < lines.length) {
          var bm = !ordered && /^-\s+(.*)$/.exec(lines[i]);
          var om = ordered && /^\d+\.\s+(.*)$/.exec(lines[i]);
          var content = ordered ? (om && om[1]) : (bm && bm[1]);
          if (content === undefined || content === false || content === null) break;
          var li = document.createElement("li");
          qmRenderLineInto(li, content);
          list.appendChild(li);
          i++;
        }
        frag.appendChild(list);
        continue;
      }
      if (line === "") { flushPara(); i++; continue; }
      paraBuffer.push(line);
      i++;
    }
    flushPara();
    return frag;
  }

  window.qmRenderFormattedText = qmRenderFormattedText;
  window.qmRenderBlockFormattedText = qmRenderBlockFormattedText;
})();
