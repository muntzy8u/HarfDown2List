#!/usr/bin/env python3
"""Measure dictation accuracy against the corpus — before and after changes.

Two numbers, same corpus:

  raw       the transcript exactly as Whisper produced it
  vocab     the transcript after vocabulary.apply() — what the app actually pastes

Run it, change one thing (a vocabulary rule, a model name in config.py, the
mic gain), run it again. That is the whole point of the lab: a number, not a
feeling.

    venv/bin/python lab/eval_wer.py
    venv/bin/python lab/eval_wer.py --worst 12
"""
from __future__ import annotations

import argparse
import sys

import _common as C


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=str(C.CORPUS_PATH))
    ap.add_argument("--worst", type=int, default=8, help="show this many worst lines (default 8)")
    args = ap.parse_args()

    import vocabulary

    rows = [r for r in C.read_jsonl(C.Path(args.corpus)) if r.get("heard") and r.get("truth")]
    if not rows:
        print(f"no labelled rows in {args.corpus}")
        print("run: venv/bin/python lab/review_history.py   (label old transcripts)")
        print("or:  venv/bin/python lab/record_corpus.py    (record new ones)")
        return 1

    per_line = []
    raw_total = 0.0
    vocab_total = 0.0
    for row in rows:
        truth, heard = row["truth"], row["heard"]
        raw, n = C.wer(truth, heard)
        fixed = vocabulary.apply(heard)
        post, _ = C.wer(truth, fixed)
        raw_total += raw
        vocab_total += post
        per_line.append((raw, post, n, heard, fixed, truth))

    count = len(rows)
    print(f"\ncorpus: {count} labelled lines  ({C.Path(args.corpus)})\n")
    print(f"  raw WER   (nothing applied) : {C.fmt_wer(raw_total / count)}")
    print(f"  vocab WER (vocabulary.apply): {C.fmt_wer(vocab_total / count)}")
    delta = (raw_total - vocab_total) / count
    arrow = "improved" if delta > 0 else ("unchanged" if delta == 0 else "WORSE")
    print(f"  vocabulary effect           : {delta * 100:+.1f} points ({arrow})\n")

    exact = sum(1 for raw, post, _, _, _, _ in per_line if post == 0)
    print(f"  lines still perfect after vocabulary : {exact}/{count} ({exact / count * 100:.0f}%)")

    worst = sorted(per_line, key=lambda t: -t[1])[: args.worst]
    if worst:
        print(f"\n  worst {len(worst)} lines (post-vocabulary WER):")
        for raw, post, n, heard, fixed, truth in worst:
            if post == 0:
                continue
            print(f"\n   WER {post * 100:5.1f}%  ({n} words)")
            print(f"     heard : {heard}")
            if fixed != heard:
                print(f"     vocab : {fixed}")
            print(f"     truth : {truth}")

    print("\nnote: hotword biasing (initial_prompt) changes the model output and is")
    print("      baked into 'heard' at record time — to test it, record new samples.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
