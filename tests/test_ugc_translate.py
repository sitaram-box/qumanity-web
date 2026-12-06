"""Board translation plan, Step 1 (2026-12-06): ugc_translate_core, the translation engine and cache.

No network and no API key: a fake engine stands in for Claude, and one test drives ClaudeEngine
against a stub client to check the request it would send and how it reads the answer.

  - Cache: one engine call per (text, source, target); an edited text is translated again; the
    same text from another post (an elevated copy) is a cache hit.
  - Same language in and out, empty text, unsupported language, too-long text.
  - Markup: lists, tables, bold, links and line structure must survive; one retry, then
    translate.failed and nothing cached.
  - Chunking: long posts split at paragraph ends and joined back exactly.
  - Spending guard: 30 engine calls per member per hour (cache hits free), monthly cap pauses new
    translations, refused or failed calls still recorded.
  - No key configured: translate.unavailable, cache still served.

Standalone script like the other tests here. Run with: python3 tests/test_ugc_translate.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("QM_GOOGLE_TRANSLATE_KEY", None)

import ugc_translate_core as U  # noqa: E402

FAILS = []
NOW = dt.datetime(2026, 12, 6, 10, 0, tzinfo=dt.timezone.utc)


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def raises(fn, code):
    try:
        fn()
    except U.TranslateError as e:
        return e.error_code == code
    return False


def fresh_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    U.ensure_tables(conn)
    return conn


class FakeEngine:
    """Marks every word so the output differs, keeps every markup symbol in place."""

    name = "fake"

    def __init__(self, break_layout_times=0, fail=False):
        self.calls = 0
        self.break_layout_times = break_layout_times
        self.fail = fail

    def translate_chunk(self, text, source_lang, target_lang, kind):
        self.calls += 1
        if self.fail:
            raise U.EngineFailure("down", U.EngineResult(text="", model="fake-model", input_tokens=10, cost_usd=0.01))
        if self.break_layout_times > 0:
            self.break_layout_times -= 1
            out = text.replace("\n", " ")
        else:
            out = "\n".join(_mark(line, target_lang) for line in text.split("\n"))
        return U.EngineResult(text=out, model="fake-model", input_tokens=len(text), output_tokens=len(out),
                              cost_usd=0.001)


def _mark(line, lang):
    out = []
    for word in line.split(" "):
        if word.isalpha():
            out.append(f"{lang}:{word}")
        else:
            out.append(word)
    return " ".join(out)


HINDI_POST = ("गली नंबर 4 की तीन स्ट्रीट लाइटें बंद हैं।\n\n"
              "- पहली बात\n- दूसरी बात\n\n"
              "| जगह | दिन |\n| गली 4 | 14 |\n\n"
              "**ज़रूरी** है। देखें [नक्शा](https://example.org/map) और Qoins का हिसाब।")


def test_cache_and_basics():
    print("Cache and basic rules")
    conn = fresh_db()
    eng = FakeEngine()
    U.set_engine(eng)
    r1 = U.translate(conn, HINDI_POST, "hi", "kn", user_id=7, now=NOW)
    check("first call goes to the engine", r1["cached"] is False and eng.calls == 1)
    check("engine label recorded", r1["engine"] == "claude:fake-model")
    check("layout kept: same line count", r1["text"].count("\n") == HINDI_POST.count("\n"))
    check("link URL kept", "(https://example.org/map)" in r1["text"])
    r2 = U.translate(conn, HINDI_POST, "hi", "kn", user_id=8, now=NOW)
    check("second reader gets the cache, no new call", r2["cached"] is True and eng.calls == 1 and r2["text"] == r1["text"])
    check("a copy of the same text (elevated post) is a cache hit",
          U.cached(conn, HINDI_POST.replace("\n", "\r\n"), "hi", "kn") == r1["text"])
    U.translate(conn, HINDI_POST + " संपादित", "hi", "kn", user_id=7, now=NOW)
    check("edited text is translated again", eng.calls == 2)
    U.translate(conn, HINDI_POST, "hi", "ta", user_id=7, now=NOW)
    check("another target language is its own entry", eng.calls == 3)
    same = U.translate(conn, "ಕನ್ನಡ ಪಠ್ಯ", "kn", "kn", user_id=7, now=NOW)
    check("same language returns the text, no call", same["text"] == "ಕನ್ನಡ ಪಠ್ಯ" and eng.calls == 3)
    check("empty text, no call", U.translate(conn, "  ", "hi", "kn", now=NOW)["cached"] and eng.calls == 3)
    check("unsupported target language", raises(lambda: U.translate(conn, "x", "hi", "fr", now=NOW), "translate.bad_language"))
    check("unsupported source language", raises(lambda: U.translate(conn, "x", "de", "kn", now=NOW), "translate.bad_language"))
    auto = U.translate(conn, "Fix the street lights", None, "kn", user_id=7, now=NOW)
    check("unknown source goes as 'auto'", auto["source_lang"] == "auto" and eng.calls == 4)
    check("too-long text refused", raises(lambda: U.translate(conn, "a" * (U.MAX_SOURCE_CHARS + 1), "en", "kn", now=NOW), "translate.too_long"))
    rows = conn.execute("SELECT COUNT(*) FROM ugc_translations").fetchone()[0]
    check("four cached translations stored", rows == 4)


def test_markup_check():
    print("Markup check")
    src = "Line one\n\n- item\n| a | b |\n**bold** [map](https://x.org/a)"
    check("identical structure passes", U.check_markup(src, src.replace("Line one", "ಸಾಲು ಒಂದು")) is None)
    check("joined lines fail", U.check_markup(src, src.replace("\n", " ")) is not None)
    check("lost list marker fails", U.check_markup(src, src.replace("- item", "item")) is not None)
    check("lost table pipe fails", U.check_markup(src, src.replace("| b |", " b |")) is not None)
    check("changed URL fails", U.check_markup(src, src.replace("https://x.org/a", "https://evil.example")) is not None)
    check("added URL fails", U.check_markup(src, src + " https://spam.example") is not None)
    check("lost bold fails", U.check_markup(src, src.replace("**bold**", "bold")) is not None)
    check("empty answer fails", U.check_markup(src, "  ") is not None)
    long_src = "word " * 100
    check("a much longer answer fails", U.check_markup(long_src, long_src * 4) is not None)
    check("titles allow a wider length ratio", U.check_markup("Fix it", "ಇದನ್ನು ಸರಿಪಡಿಸಿ ಬೇಗ", kind="title") is None)


def test_retry_then_fail():
    print("Retry once, then translate.failed")
    conn = fresh_db()
    eng = FakeEngine(break_layout_times=1)
    U.set_engine(eng)
    r = U.translate(conn, HINDI_POST, "hi", "kn", user_id=1, now=NOW)
    check("one bad answer is retried and the second is used", eng.calls == 2 and r["cached"] is False)
    conn = fresh_db()
    eng = FakeEngine(break_layout_times=5)
    U.set_engine(eng)
    check("two bad answers give translate.failed", raises(lambda: U.translate(conn, HINDI_POST, "hi", "kn", user_id=1, now=NOW), "translate.failed"))
    check("nothing cached after a failure", conn.execute("SELECT COUNT(*) FROM ugc_translations").fetchone()[0] == 0)
    check("both failed calls still recorded as usage",
          conn.execute("SELECT requests FROM ugc_translation_usage").fetchone()[0] == 2)
    conn = fresh_db()
    U.set_engine(FakeEngine(fail=True))
    check("engine down gives translate.failed", raises(lambda: U.translate(conn, "नमस्ते", "hi", "kn", user_id=1, now=NOW), "translate.failed"))
    check("a billed call that then failed is recorded", conn.execute("SELECT cost_usd FROM ugc_translation_usage").fetchone()[0] > 0)


def test_chunking():
    print("Chunking long posts")
    para = "यह एक लंबा अनुच्छेद है। " * 60          # about 1,400 characters
    table = "\n".join(f"| पंक्ति {i} | {i} |" for i in range(30))
    text = "\n\n".join([para, table, para, para, para])
    chunks = U.split_chunks(text, limit=4000)
    check("long text is split", len(chunks) > 1)
    check("chunks join back to the source exactly", "".join(c + s for c, s in chunks) == text)
    check("no chunk over the limit", all(len(c) <= 4000 for c, _ in chunks))
    check("the table stays in one chunk", sum(1 for c, _ in chunks if "| पंक्ति 0 |" in c and "| पंक्ति 29 |" in c) == 1)
    huge = "शब्द " * 3000
    hc = U.split_chunks(huge, limit=4000)
    check("one huge paragraph is split and joins back", "".join(c + s for c, s in hc) == huge and all(len(c) <= 4000 for c, _ in hc))
    conn = fresh_db()
    eng = FakeEngine()
    U.set_engine(eng)
    r = U.translate(conn, text, "hi", "kn", user_id=1, now=NOW)
    check("each chunk is one engine call", eng.calls == len(chunks))
    check("translated long post keeps its line structure", r["text"].count("\n") == text.count("\n"))


def test_spending_guard():
    print("Spending guard")
    conn = fresh_db()
    eng = FakeEngine()
    U.set_engine(eng)
    for i in range(U.HOURLY_LIMIT_DEFAULT):
        U.translate(conn, f"post number {i}", "en", "kn", user_id=5, now=NOW)
    check("30 engine calls in an hour are allowed", eng.calls == 30)
    check("the 31st in the same hour is refused", raises(lambda: U.translate(conn, "one more", "en", "kn", user_id=5, now=NOW), "translate.limit"))
    U.translate(conn, "post number 3", "en", "kn", user_id=5, now=NOW)
    check("a cache hit is still served after the limit", eng.calls == 30)
    U.translate(conn, "someone else's post", "en", "kn", user_id=6, now=NOW)
    check("another member has their own limit", eng.calls == 31)
    later = NOW + dt.timedelta(hours=1)
    U.translate(conn, "next hour", "en", "kn", user_id=5, now=later)
    check("the limit resets the next hour", eng.calls == 32)

    conn = fresh_db()
    os.environ["QM_TRANSLATE_MONTHLY_CAP_USD"] = "0.002"
    try:
        U.translate(conn, "first", "en", "kn", user_id=1, now=NOW)
        U.translate(conn, "second", "en", "kn", user_id=1, now=NOW)
        check("spend recorded per day and engine", abs(U.month_spend_usd(conn, NOW) - 0.002) < 1e-9)
        check("cap reached: new translations pause", raises(lambda: U.translate(conn, "third", "en", "kn", user_id=1, now=NOW), "translate.paused"))
        check("cap reached: cached ones still served", U.translate(conn, "first", "en", "kn", user_id=1, now=NOW)["cached"])
        next_month = dt.datetime(2027, 1, 1, 0, 5, tzinfo=dt.timezone.utc)
        check("a new month starts from zero", U.translate(conn, "third", "en", "kn", user_id=1, now=next_month)["cached"] is False)
        s = U.usage_summary(conn, NOW)
        check("usage summary for the Back Office", s["month"] == "2026-12" and s["engines"][0]["requests"] == 2)
    finally:
        os.environ.pop("QM_TRANSLATE_MONTHLY_CAP_USD", None)


def test_no_engine():
    print("No key configured")
    conn = fresh_db()
    U.set_engine(None)
    check("no ANTHROPIC_API_KEY: no engine", U.current_engine() is None)
    check("translate.unavailable", raises(lambda: U.translate(conn, "नमस्ते", "hi", "kn", now=NOW), "translate.unavailable"))
    conn.execute("INSERT INTO ugc_translations VALUES (?, 'hi', 'kn', 'ನಮಸ್ಕಾರ', 'claude:x', 'machine', 6, ?)",
                 (U.source_hash("नमस्ते"), NOW.isoformat()))
    check("cache still served without a key", U.translate(conn, "नमस्ते", "hi", "kn", now=NOW)["text"] == "ನಮಸ್ಕಾರ")
    os.environ["QM_TRANSLATE_MODEL"] = "claude-haiku-5-5"
    os.environ["QM_TRANSLATE_MODEL_OR"] = "claude-sonnet-5-5"
    try:
        check("model per language from config", U.model_for("or") == "claude-sonnet-5-5" and U.model_for("kn") == "claude-haiku-5-5")
    finally:
        os.environ.pop("QM_TRANSLATE_MODEL", None)
        os.environ.pop("QM_TRANSLATE_MODEL_OR", None)
    check("default model is Opus 5.5", U.model_for("kn") == "claude-opus-5-5")


def test_claude_engine_request():
    print("ClaudeEngine request and answer (stub client, no network)")
    sent = {}

    class Usage:
        input_tokens, output_tokens = 1000, 800

    def make_response(text, stop="end_turn", model="claude-opus-5-5"):
        block = types.SimpleNamespace(type="text", text=text)
        return types.SimpleNamespace(content=[block], stop_reason=stop, model=model, usage=Usage())

    replies = []

    def create(**kw):
        sent.update(kw)
        return replies.pop(0)

    client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
    eng = U.ClaudeEngine()
    eng._client = client
    replies.append(make_response(json.dumps({"translation": "ಬೀದಿ ದೀಪಗಳನ್ನು ಸರಿಪಡಿಸಿ"})))
    r = eng.translate_chunk("स्ट्रीट लाइटें ठीक करवाएं", "hi", "kn", "title")
    check("answer read from the JSON", r.text == "ಬೀದಿ ದೀಪಗಳನ್ನು ಸರಿಪಡಿಸಿ")
    check("default model and effort", sent["model"] == "claude-opus-5-5" and sent["output_config"]["effort"] == "medium")
    check("structured JSON output requested", sent["output_config"]["format"]["type"] == "json_schema")
    check("server-side fallback on", sent["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in sent["betas"])
    user_msg = sent["messages"][0]["content"]
    check("text sent inside <source_text>", "<source_text>\nस्ट्रीट लाइटें ठीक करवाएं\n</source_text>" in user_msg)
    check("languages named", "Source language: Hindi" in user_msg and "Target language: Kannada" in user_msg)
    check("glossary in the instructions", "Qoin" in sent["system"] and "Q-Mail" in sent["system"])
    check("cost from Opus 5.5 prices", abs(r.cost_usd - (1000 * 4 + 800 * 20) / 1e6) < 1e-12)
    replies.append(make_response("", stop="refusal"))
    try:
        eng.translate_chunk("x", "hi", "kn", "body")
        check("refusal raises", False)
    except U.EngineFailure as e:
        check("refusal raises with its usage kept", e.result is not None and e.result.input_tokens == 1000)
    replies.append(make_response("Here is the translation: ..."))
    try:
        eng.translate_chunk("x", "hi", "kn", "body")
        check("non-JSON answer raises", False)
    except U.EngineFailure:
        check("non-JSON answer raises", True)
    replies.append(make_response(json.dumps({"translation": "y"}), model="claude-opus-4-8"))
    r = eng.translate_chunk("x", "hi", "kn", "body")
    check("a fallback model's answer is costed at its own price", r.model == "claude-opus-4-8" and abs(r.cost_usd - (1000 * 5 + 800 * 25) / 1e6) < 1e-12)


def test_app_boot_creates_tables():
    print("App boot")
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.environ["QM_DB_PATH"] = path
    os.environ["QM_DISABLE_SCHEDULER"] = "1"
    try:
        import app  # noqa: F401  (boot runs init on import)
        conn = sqlite3.connect(path)
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        check("tables created at boot", {"ugc_translations", "ugc_translation_usage", "ugc_translation_member_hour"} <= names)
    except ImportError as e:
        print(f"  [SKIP] app import needs the project's requirements: {e}")
    finally:
        os.unlink(path)


if __name__ == "__main__":
    test_cache_and_basics()
    test_markup_check()
    test_retry_then_fail()
    test_chunking()
    test_spending_guard()
    test_no_engine()
    test_claude_engine_request()
    test_app_boot_creates_tables()
    U.set_engine(None)
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED:")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("All passed.")
