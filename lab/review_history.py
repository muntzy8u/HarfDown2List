#!/usr/bin/env python3
"""Turn existing dictation history into a labelled corpus.

`~/.local/state/HarfDown2List/history.jsonl` already holds every transcript the
app has produced. Most are correct; the wrong ones are the training signal.
This walks them, one screen per line, and asks a single question:

    correct?  [y]es / [n]o -> type the truth / [s]kip / [q]uit

Answering `y` is one keystroke and still useful: it gives the evaluator
correct lines to balance against the wrong ones.

    venv/bin/python lab/review_history.py --limit 50
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys

import _common as C


def already_reviewed(corpus: list[dict]) -> set[tuple[str, str]]:
    return {(r.get("ts", ""), r.get("heard", "")) for r in corpus}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=40, help="max lines to review this run (default 40)")
    ap.add_argument("--corpus", default=str(C.CORPUS_PATH))
    ap.add_argument("--all", action="store_true", help="review oldest first instead of newest first")
    args = ap.parse_args()

    import config

    history_path = C.Path(config.STATE_DIR) / "history.jsonl"
    corpus_path = C.Path(args.corpus)
    history = C.read_jsonl(history_path)
    if not history:
        print(f"no history found at {history_path}")
        return 1

    corpus = C.read_jsonl(corpus_path)
    seen = already_reviewed(corpus)

    rows = history if args.all else list(reversed(history))
    todo = [r for r in rows if (r.get("ts", ""), r.get("text", "")) not in seen]
    todo = todo[: args.limit]

    print(f"lab: {len(history)} history lines, {len(corpus)} already in corpus, {len(todo)} to review\n")
    print("     y = correct   n = wrong, type the truth   s = skip   q = quit\n")

    added = yes = no = 0
    for i, row in enumerate(todo, 1):
        heard = row.get("text", "")
        if not heard.strip():
            continue
        print(f"[{i}/{len(todo)}] {row.get('ts', '?')}")
        print(f"  HEARD: {heard}")
        try:
            answer = input("  correct? [y/n/s/q]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if answer == "q":
            break
        if answer == "s":
            print()
            continue
        if answer in ("y", ""):
            truth = heard
            yes += 1
        elif answer == "n":
            truth = input("  TRUTH: ").strip()
            if not truth:
                print("  empty, skipped\n")
                continue
            no += 1
        else:
            continue

        score, _ = C.wer(truth, heard)
        C.append_jsonl(corpus_path, {
            "ts": row.get("ts", ""),
            "source": "history",
            "heard": heard,
            "truth": truth,
            "seconds": row.get("seconds"),
            "wer": round(score, 4),
        })
        added += 1
        print(f"  saved ({'perfect' if score == 0 else f'WER {score * 100:.0f}%'})\n")

    print(f"lab: {added} lines added ({yes} correct, {no} corrected) -> {corpus_path}")
    if added:
        print("lab: next -> venv/bin/python lab/suggest_vocab.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
