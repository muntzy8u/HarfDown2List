#!/usr/bin/env python3
"""Mine the corpus for vocabulary correction rules, and score them.

Every wrong transcript is a diff: the words Whisper produced vs the words you
meant. Repeated diffs are exactly what `~/.local/state/HarfDown2List/vocabulary.json`
exists to absorb.

This prints candidate rules ranked by how many words they would fix, refuses
anything already covered by your existing vocabulary, then *simulates* applying
the whole set to the corpus so you see the predicted WER drop before you touch
the live config.

    venv/bin/python lab/suggest_vocab.py            # dry run, prints a report
    venv/bin/python lab/suggest_vocab.py --write    # also writes vocabulary_proposed.json

Nothing is ever applied to the app's real vocabulary file by this script.
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from collections import Counter

import _common as C

MAX_SPAN = 4  # words per side; phrase-level rules are safer than single words


def rules_from_pair(heard: str, truth: str) -> list[tuple[str, str]]:
    """Word-align heard vs truth, return (heard_phrase, truth_phrase) for replaces."""
    a, b = C.norm_words(heard), C.norm_words(truth)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "replace":
            continue
        if not (i1 < i2 and j1 < j2):
            continue
        if (i2 - i1) > MAX_SPAN or (j2 - j1) > MAX_SPAN:
            continue
        out.append((" ".join(a[i1:i2]), " ".join(b[j1:j2])))
    return out


def main() -> int:
    global MAX_SPAN
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=str(C.CORPUS_PATH))
    ap.add_argument("--min-count", type=int, default=1, help="ignore rules seen fewer times (default 1; 1-hit rules need confirming)")
    ap.add_argument("--top", type=int, default=25, help="how many to show (default 25)")
    ap.add_argument("--max-span", type=int, default=MAX_SPAN, help=f"max words per side (default {MAX_SPAN})")
    ap.add_argument("--write", action="store_true", help="write lab/vocabulary_proposed.json")
    args = ap.parse_args()

    MAX_SPAN = args.max_span

    import vocabulary

    corpus = C.read_jsonl(C.Path(args.corpus))
    if not corpus:
        print(f"no corpus at {args.corpus} — run record_corpus.py or review_history.py first")
        return 1

    existing = {wrong.lower() for wrong, _ in vocabulary.load_vocab()}

    counts: Counter = Counter()
    examples: dict[tuple[str, str], list[str]] = {}
    wrong_lines = 0
    for row in corpus:
        heard, truth = row.get("heard", ""), row.get("truth", "")
        if not heard or not truth:
            continue
        if C.norm_words(heard) == C.norm_words(truth):
            continue
        wrong_lines += 1
        for pair in rules_from_pair(heard, truth):
            counts[pair] += 1
            examples.setdefault(pair, []).append(heard)

    candidates = [
        (n, (w, r)) for (w, r), n in counts.items()
        if n >= args.min_count and w.lower() not in existing and w.lower() != r.lower()
    ]
    candidates.sort(key=lambda item: (-(item[0] * len(C.norm_words(item[1][1]))), item[1][0]))

    print(f"lab: {len(corpus)} corpus lines, {wrong_lines} wrong")
    print(f"lab: {len(counts)} distinct diffs, {len(candidates)} candidate rules (>= {args.min_count} hits)\n")

    if candidates:
        print(f"{'hits':>5}  {'heard':32} ->  meant")
        print("-" * 78)
        for n, (wrong, right) in candidates[: args.top]:
            print(f"{n:5d}  {wrong[:32]:32} ->  {right}")
        print()

    # ---- simulate: what would these rules do to the corpus? ----
    import re

    compiled = [
        (re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)", re.IGNORECASE), r)
        for _, (w, r) in candidates
    ]

    def apply_candidates(text: str) -> str:
        for pattern, repl in compiled:
            text = pattern.sub(repl, text)
        return text

    pairs = [(r["truth"], r["heard"]) for r in corpus if r.get("heard") and r.get("truth")]
    if pairs:
        base = sum(C.wer(t, h)[0] for t, h in pairs) / len(pairs)
        after = sum(C.wer(t, apply_candidates(h))[0] for t, h in pairs) / len(pairs)
        print(f"lab: predicted WER  {C.fmt_wer(base)}  ->  {C.fmt_wer(after)}   "
              f"({(base - after) * 100:+.1f} points) if these {len(candidates)} rules are applied")
        print("lab: note — this only simulates rules that fix the *text*. Hotwords")
        print("     (initial_prompt) change the model output itself and cannot be")
        print("     simulated offline; re-run eval_wer.py after applying for the real number.\n")

    if args.write and candidates:
        out = C.LAB_DIR / "vocabulary_proposed.json"
        payload = [{"heard": w, "meant": r, "hits": n} for n, (w, r) in candidates]
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"lab: wrote {out}")

    if candidates:
        print("\nlive vocabulary file (edit by hand, keep a copy first):")
        print("  ~/.local/state/HarfDown2List/vocabulary.json")
        print("  shape: [[\"wrong\", \"right\"], ...] — add the pairs you trust, then re-run eval_wer.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
