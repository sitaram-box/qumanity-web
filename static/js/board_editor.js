/**
 * board_editor.js — Collective Board overhaul (2026-12-01): wraps Quill as the Collective Board's
 * post editor, but Quill is the EDITING SURFACE only. What gets sent to the server, and what's
 * ever stored in board_posts.content, is the same safe whitelist markup Qmail already uses
 * (**bold**, _italic_, [text](url) -- see qmail_format.js), extended here with "- item"/"1. item"
 * lists and a pipe-table block. Converting Quill's in-memory Delta to/from that markup happens
 * entirely through Quill's own structured Delta API (insert/attributes), never through Quill's
 * dangerouslyPasteHTML or any other HTML-string path -- this file never builds or parses an HTML
 * string anywhere, matching docs/QMAIL.md's "no sanitiser, no innerHTML" rule for the same reason
 * qmail_format.js's renderer does.
 *
 * A table has no native Quill format -- there is no bundled table module here, and adding one
 * (e.g. quill-better-table) is a real third dependency with its own HTML-rendering internals,
 * out of scope for this pass. Instead "Insert Table" drops a pipe-markup template straight into a
 * Quill code-block (a built-in format): the user fills it in as plain text, and a code-block line
 * round-trips to markup completely unchanged, so there is no conversion to get wrong.
 *
 * Must load AFTER the Quill <script> tag and BEFORE board.js in templates/dashboard.html.
 */
(function () {
  "use strict";

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }

  // ---- markup -> Quill Delta (loading existing content into the editor, e.g. for Edit) ----
  function markupToDelta(text) {
    var ops = [];
    var lines = String(text || "").split("\n");
    var i = 0;
    function pushInline(line) {
      var re = /\*\*([^*]+)\*\*|_([^_]+)_|\[([^\]]+)\]\(([^)]+)\)/g;
      var last = 0, m;
      while ((m = re.exec(line)) !== null) {
        if (m.index > last) ops.push({ insert: line.slice(last, m.index) });
        if (m[1] !== undefined) ops.push({ insert: m[1], attributes: { bold: true } });
        else if (m[2] !== undefined) ops.push({ insert: m[2], attributes: { italic: true } });
        else if (/^https?:\/\//i.test(m[4])) ops.push({ insert: m[3], attributes: { link: m[4] } });
        else ops.push({ insert: m[3] });
        last = re.lastIndex;
      }
      if (last < line.length) ops.push({ insert: line.slice(last) });
    }
    while (i < lines.length) {
      var line = lines[i];
      var headerMatch = /^\|(.+)\|\s*$/.exec(line);
      if (headerMatch && i + 1 < lines.length && /^\|(\s*:?-+:?\s*\|)+\s*$/.test(lines[i + 1])) {
        var block = [line, lines[i + 1]];
        i += 2;
        while (i < lines.length && /^\|(.+)\|\s*$/.test(lines[i])) { block.push(lines[i]); i++; }
        ops.push({ insert: block.join("\n") + "\n", attributes: { "code-block": true } });
        continue;
      }
      var bulletMatch = /^-\s+(.*)$/.exec(line);
      var orderedMatch = /^\d+\.\s+(.*)$/.exec(line);
      if (bulletMatch) { pushInline(bulletMatch[1]); ops.push({ insert: "\n", attributes: { list: "bullet" } }); i++; continue; }
      if (orderedMatch) { pushInline(orderedMatch[1]); ops.push({ insert: "\n", attributes: { list: "ordered" } }); i++; continue; }
      pushInline(line);
      ops.push({ insert: "\n" });
      i++;
    }
    return { ops: ops };
  }

  // ---- Quill Delta -> markup (what's actually sent to the server and stored) ----
  function inlineRunToMarkup(op) {
    var text = typeof op.insert === "string" ? op.insert : "";
    var attrs = op.attributes || {};
    if (attrs.link) return "[" + text + "](" + attrs.link + ")";
    if (attrs.bold) return "**" + text + "**";
    if (attrs.italic) return "_" + text + "_";
    return text;
  }

  function deltaToMarkup(delta) {
    var lines = [""];
    var listType = null; // tracks the current line's block attribute so we know the prefix to add
    (delta.ops || []).forEach(function (op) {
      if (typeof op.insert !== "string") return; // embeds (images etc.) are never produced by this editor
      var attrs = op.attributes || {};
      if (attrs["code-block"]) {
        // A code-block's content is our own pipe-table markup verbatim -- split its embedded
        // newlines into separate output lines unchanged, no inline-markup wrapping at all.
        op.insert.split("\n").forEach(function (codeLine, idx) {
          if (idx === 0) lines[lines.length - 1] += codeLine;
          else lines.push(codeLine);
        });
        return;
      }
      var parts = op.insert.split("\n");
      parts.forEach(function (part, idx) {
        if (idx > 0) {
          var prefix = attrs.list === "bullet" ? "- " : attrs.list === "ordered" ? "1. " : "";
          lines[lines.length - 1] = prefix + lines[lines.length - 1];
          lines.push("");
        }
        if (part) lines[lines.length - 1] += inlineRunToMarkup({ insert: part, attributes: idx === 0 ? attrs : {} });
      });
    });
    // Drop one trailing empty line -- Quill's Delta always ends with a closing "\n".
    if (lines.length && lines[lines.length - 1] === "") lines.pop();
    return lines.join("\n");
  }

  // ---- Table grid picker (2026-12-01): replaces the old window.prompt()-based row/column entry
  // with a standard visual grid, same interaction as Word/Google Docs/Notion's "Insert table" --
  // hover to preview a size up to 10x10, click to insert. Still builds the exact same pipe-markup
  // code-block template as before; only the way rows/columns are CHOSEN changed. The grid's first
  // row becomes the template's header row (so picking 3x2 makes a 1-header + 2-data-row table).
  var GRID_SIZE = 10;
  function buildTableTemplate(rows, cols) {
    var headerCells = [], sepCells = [], dataRow = [];
    for (var c = 0; c < cols; c++) { headerCells.push("Column " + (c + 1)); sepCells.push("---"); dataRow.push(""); }
    var tpl = "| " + headerCells.join(" | ") + " |\n| " + sepCells.join(" | ") + " |\n";
    for (var r = 0; r < rows - 1; r++) tpl += "| " + dataRow.join(" | ") + " |\n";
    return tpl;
  }

  function createGridPicker(onPick) {
    var wrap = el("div", "ql-table-picker");
    var label = el("div", "ql-table-picker-label", "Insert table");
    var grid = el("div", "ql-table-picker-grid");
    var cells = [];
    for (var r = 0; r < GRID_SIZE; r++) {
      for (var c = 0; c < GRID_SIZE; c++) {
        var cell = el("div", "ql-table-picker-cell");
        cell.dataset.row = r;
        cell.dataset.col = c;
        (function (rr, cc) {
          cell.addEventListener("mouseenter", function () {
            cells.forEach(function (x) {
              x.classList.toggle("is-active", +x.dataset.row <= rr && +x.dataset.col <= cc);
            });
            label.textContent = (rr + 1) + " × " + (cc + 1);
          });
          cell.addEventListener("click", function (e) {
            e.stopPropagation();
            onPick(rr + 1, cc + 1);
          });
        })(r, c);
        cells.push(cell);
        grid.appendChild(cell);
      }
    }
    wrap.appendChild(label);
    wrap.appendChild(grid);
    return wrap;
  }

  function create(container, opts) {
    var quill = new Quill(container, {
      theme: "snow",
      placeholder: (opts && opts.placeholder) || (window.QM && QM.i18n ? QM.i18n.t("board.compose.placeholder", "Write your post…") : "Write your post…"),
      modules: { toolbar: [["bold", "italic"], [{ list: "ordered" }, { list: "bullet" }], ["clean"]] },
    });
    var toolbar = container.previousElementSibling && container.previousElementSibling.classList.contains("ql-toolbar")
      ? container.previousElementSibling : container.parentNode.querySelector(".ql-toolbar");
    if (toolbar) {
      var tableBtn = el("button", "ql-table-insert", "📊 Table");
      tableBtn.type = "button";
      tableBtn.title = "Insert a table";
      var picker = null;
      function closePicker() { if (picker && picker.parentNode) picker.parentNode.removeChild(picker); picker = null; }
      tableBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        if (picker) { closePicker(); return; }
        picker = createGridPicker(function (rows, cols) {
          var tpl = buildTableTemplate(rows, cols);
          var range = quill.getSelection(true) || { index: quill.getLength(), length: 0 };
          quill.insertText(range.index, tpl, "code-block", true);
          quill.setSelection(range.index + tpl.length, 0);
          closePicker();
        });
        toolbar.appendChild(picker);
      });
      document.addEventListener("click", function (e) {
        if (picker && !picker.contains(e.target) && e.target !== tableBtn) closePicker();
      });
      toolbar.appendChild(tableBtn);
    }
    return {
      quill: quill,
      getMarkup: function () { return deltaToMarkup(quill.getContents()); },
      setMarkup: function (text) { quill.setContents(markupToDelta(text || "")); },
      clear: function () { quill.setText(""); },
      isEmpty: function () { return quill.getText().trim().length === 0; },
    };
  }

  window.QMBoardEditor = { create: create, deltaToMarkup: deltaToMarkup, markupToDelta: markupToDelta };
})();
