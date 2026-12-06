"""Board translation plan, owner decision B2: measure translation engines on real posts before
choosing a model per language.

Takes up to --per-lang recent member posts from a copy of the database (opened read-only), sends
each one's title and body to every engine named in --engines for every language in --langs, and
writes a review sheet for native speakers plus a cost summary. Nothing is written to the database
and nothing goes into the translation cache.

    python3 scripts/compare_translation_engines.py --db qumanity_prototype.db --out /tmp/compare \\
        --engines claude:claude-opus-5-5,claude:claude-haiku-5-5,google --langs kn,hi,or --per-lang 20

Without --yes it only prints how many characters would be sent, so the cost can be judged first.
Keys come from the environment: ANTHROPIC_API_KEY for claude:*, QM_GOOGLE_TRANSLATE_KEY for google.

Output in --out:
  review.csv   one row per (post, language, engine): source, translation, whether the layout
               check passed, and empty "score_1_to_5" / "reviewer_note" columns for the reviewer
  summary.csv  per engine and language: calls, tokens, characters, cost in US dollars, layout
               failures
The sheet holds post text from the database: keep it on your own machine and share it only with
the reviewers.
"""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import i18n_core  # noqa: E402
import ugc_translate_core as U  # noqa: E402


def make_engine(spec: str):
    if spec == "google":
        if not U.GoogleEngine.available():
            sys.exit("google needs QM_GOOGLE_TRANSLATE_KEY")
        return U.GoogleEngine()
    if spec.startswith("claude:"):
        if not U.ClaudeEngine.available():
            sys.exit("claude needs ANTHROPIC_API_KEY")
        return U.ClaudeEngine(model=spec.split(":", 1)[1])
    sys.exit(f"unknown engine {spec!r}: use google or claude:<model id>")


def load_posts(db_path: str, limit: int) -> list[dict]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """SELECT id, title, content FROM board_posts
           WHERE post_kind = 'member' AND is_test = 0 AND status != 'returned_to_author'
             AND length(content) BETWEEN 20 AND 6000
           ORDER BY id DESC LIMIT ?""", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def run_one(engine, text: str, target: str, kind: str):
    """(translation or '', layout_ok, [EngineResult]) using the same chunking and check as the site."""
    results, parts, ok = [], [], True
    for chunk, sep in U.split_chunks(text):
        if not chunk.strip():
            parts.append(chunk + sep)
            continue
        try:
            r = engine.translate_chunk(chunk, "auto", target, kind)
        except U.EngineFailure as e:
            if e.result is not None:
                results.append(e.result)
            return "", False, results
        results.append(r)
        if U.check_markup(chunk, r.text, kind) is not None:
            ok = False
        parts.append(r.text + sep)
    return "".join(parts), ok, results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, help="path to a copy of the site database (opened read-only)")
    ap.add_argument("--out", required=True, help="folder for review.csv and summary.csv")
    ap.add_argument("--engines", default="claude:claude-opus-5-5,claude:claude-haiku-5-5")
    ap.add_argument("--langs", default=",".join(i18n_core.LANGS))
    ap.add_argument("--per-lang", type=int, default=20)
    ap.add_argument("--yes", action="store_true", help="actually call the engines (costs money)")
    a = ap.parse_args()

    langs = [l for l in (x.strip() for x in a.langs.split(",")) if l]
    bad = [l for l in langs if l not in i18n_core.LANGS]
    if bad:
        sys.exit(f"not one of the 12 languages: {bad}")
    specs = [s.strip() for s in a.engines.split(",") if s.strip()]
    posts = load_posts(a.db, a.per_lang)
    if not posts:
        sys.exit("no member posts found")
    chars = sum(len(p["title"] or "") + len(p["content"]) for p in posts)
    print(f"{len(posts)} posts, {chars:,} characters each time; x {len(langs)} languages x {len(specs)} engines "
          f"= {chars * len(langs) * len(specs):,} characters sent")
    if not a.yes:
        print("Dry run. Add --yes to call the engines.")
        return

    engines = {s: make_engine(s) for s in specs}
    os.makedirs(a.out, exist_ok=True)
    totals = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "chars": 0, "cost_usd": 0.0, "layout_fail": 0})
    with open(os.path.join(a.out, "review.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["post_id", "language", "engine", "part", "source", "translation", "layout_ok", "score_1_to_5", "reviewer_note"])
        for lang in langs:
            for p in posts:
                for spec, engine in engines.items():
                    for part, kind, text in (("title", "title", p["title"]), ("body", "body", p["content"])):
                        if not text:
                            continue
                        out, ok, results = run_one(engine, text, lang, kind)
                        t = totals[(spec, lang)]
                        for r in results:
                            t["calls"] += 1
                            t["input_tokens"] += r.input_tokens
                            t["output_tokens"] += r.output_tokens
                            t["chars"] += r.chars or 0
                            t["cost_usd"] += r.cost_usd
                        t["layout_fail"] += 0 if ok else 1
                        w.writerow([p["id"], lang, spec, part, text, out, "yes" if ok else "no", "", ""])
            print(f"  {lang} done")
    with open(os.path.join(a.out, "summary.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["engine", "language", "calls", "input_tokens", "output_tokens", "chars", "cost_usd", "layout_failures"])
        for (spec, lang), t in sorted(totals.items()):
            w.writerow([spec, lang, t["calls"], t["input_tokens"], t["output_tokens"], t["chars"], f"{t['cost_usd']:.4f}", t["layout_fail"]])
    spent = sum(t["cost_usd"] for t in totals.values())
    print(f"Wrote {a.out}/review.csv and summary.csv. Spent about ${spent:.2f}.")


if __name__ == "__main__":
    main()
