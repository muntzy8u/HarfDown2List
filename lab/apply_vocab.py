#!/usr/bin/env python3
"""Merge a patch file into the live vocabulary, with a backup.

Review the merged list first (the default is a dry run):

    venv/bin/python lab/apply_vocab.py                    # show what would change
    venv/bin/python lab/apply_vocab.py --apply            # write it, keeping a backup

The live file is `~/.local/state/HarfDown2List/vocabulary.json`. Every write
saves a timestamped copy next to it (`vocabulary.json.bak-YYYYmmdd-HHMMSS`),
so a bad rule is one `cp` away from being undone.

Why the review step matters: a single-word rule fires inside innocent
sentences. `domain -> daemon` would rewrite "scan the target domain";
`quarks -> kwargs` would rewrite a physics question. Phrase-level rules
(`restart the domain`) are almost always the right shape.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys

import _common as C

VOCAB_PATH = os.path.expanduser("~/.local/state/HarfDown2List/vocabulary.json")


def load_json(path: str) -> list:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("patch", nargs="?", default=str(C.LAB_DIR / "vocabulary_curated.json"),
                    help="JSON file of [[wrong, right], ...] pairs")
    ap.add_argument("--apply", action="store_true", help="actually write the merged file")
    args = ap.parse_args()

    try:
        live = load_json(VOCAB_PATH)
    except FileNotFoundError:
        live = []
    try:
        patch = load_json(args.patch)
    except FileNotFoundError:
        print(f"no patch file at {args.patch}")
        return 1

    existing = {pair[0].lower() for pair in live if isinstance(pair, list) and pair}
    merged = list(live)
    added = []
    for pair in patch:
        if not (isinstance(pair, list) and len(pair) == 2):
            continue
        wrong, right = str(pair[0]), str(pair[1])
        if wrong.lower() in existing:
            continue
        merged.append([wrong, right])
        added.append([wrong, right])

    print(f"live vocabulary : {len(live)} rules  ({VOCAB_PATH})")
    print(f"patch           : {len(patch)} rules  ({args.patch})")
    print(f"new this run    : {len(added)}\n")

    if added:
        print("adding:")
        for wrong, right in added:
            print(f"  {wrong:28} ->  {right}")
    else:
        print("nothing new to add")
        return 0

    # hotwords that Whisper will be biased toward
    terms = []
    for _, right in merged:
        if right not in terms:
            terms.append(right)
    print(f"\nhotwords fed to Whisper ({len(terms)} terms): {', '.join(terms)}")

    if not args.apply:
        print(f"\ndry run — nothing written. re-run with --apply to merge into {VOCAB_PATH}")
        return 0

    os.makedirs(os.path.dirname(VOCAB_PATH), exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = f"{VOCAB_PATH}.bak-{stamp}"
    if os.path.exists(VOCAB_PATH):
        shutil.copy2(VOCAB_PATH, backup)
        print(f"\nbackup: {backup}")

    tmp = VOCAB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, VOCAB_PATH)
    print(f"wrote   : {VOCAB_PATH} ({len(merged)} rules)")
    print("\nnext: venv/bin/python lab/eval_wer.py   (and dictate a sentence or two)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
