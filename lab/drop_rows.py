#!/usr/bin/env python3
"""List, retract and clean rows in the dictation corpus.

The corpus is the measuring stick, so a bad row is worse than a missing one:
a row whose `truth` is really the wrong transcript teaches the lab that the
error is correct. Retract those, then record the phrase again.

    venv/bin/python lab/drop_rows.py --list
    venv/bin/python lab/drop_rows.py --ts 2026-12-20T14:02:23 --ts 2026-12-20T14:04:44
    venv/bin/python lab/drop_rows.py --ts ... --prune-audio
    venv/bin/python lab/drop_rows.py --match "no, no, that's not"

Nothing is written unless at least one row actually matches, and the rewrite is
atomic (temp file + rename), so an interrupted run cannot truncate the corpus.
"""
from __future__ import annotations

import argparse
import os
import sys

import _common as C


def show(rows: list[dict]) -> None:
    print(f"{'#':>3}  {'ts':19}  {'wer':>6}  {'heard → truth':<60}")
    print("-" * 96)
    for i, row in enumerate(rows, 1):
        heard = (row.get("heard") or "").replace("\n", " ")
        truth = (row.get("truth") or "").replace("\n", " ")
        flag = ""
        if not heard.strip():
            flag = "  [EMPTY HEARD]"
        elif C.norm_words(heard) == C.norm_words(truth) and row.get("wer") not in (0, 0.0):
            flag = "  [WER MISMATCH]"
        print(f"{i:3d}  {row.get('ts', '?'):19}  {row.get('wer', 0):6.3f}  "
              f"{heard[:34]:34} → {truth[:34]}{flag}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=str(C.CORPUS_PATH))
    ap.add_argument("--list", action="store_true", help="just show the rows")
    ap.add_argument("--ts", action="append", default=[], help="retract rows with this exact ts (repeatable)")
    ap.add_argument("--match", action="append", default=[], help="retract rows whose heard/truth contains TEXT (case-insensitive, repeatable)")
    ap.add_argument("--prune-audio", action="store_true", help="also delete the wav files of retracted rows")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    args = ap.parse_args()

    path = C.Path(args.corpus)
    rows = C.read_jsonl(path)
    if not rows:
        print(f"no rows in {path}")
        return 1

    if args.list or not (args.ts or args.match):
        show(rows)
        print(f"\n{len(rows)} rows in {path}")
        if not (args.ts or args.match):
            print("retract with: --ts <timestamp>   or   --match \"some text\"")
        return 0

    keep, drop = [], []
    for row in rows:
        haystack = f"{row.get('heard', '')} {row.get('truth', '')}".lower()
        if row.get("ts") in args.ts or any(m.lower() in haystack for m in args.match):
            drop.append(row)
        else:
            keep.append(row)

    if not drop:
        print("nothing matched — corpus untouched")
        return 1

    print(f"about to retract {len(drop)} of {len(rows)} rows:")
    for row in drop:
        print(f"  {row.get('ts')}  heard={(row.get('heard') or '')[:50]!r}")
    if args.prune_audio:
        print("  (their wav files will also be deleted)")
    if not args.yes:
        if input("\ntype 'yes' to continue: ").strip().lower() != "yes":
            print("aborted, corpus untouched")
            return 1

    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in keep:
            fh.write(C.json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp, path)

    if args.prune_audio:
        for row in drop:
            wav = row.get("wav")
            if not wav:
                continue
            target = C.REPO_DIR / wav
            try:
                target.unlink()
                print(f"  removed {wav}")
            except FileNotFoundError:
                pass
            except OSError as exc:
                print(f"  could not remove {wav}: {exc}")

    print(f"\nkept {len(keep)} rows, retracted {len(drop)} -> {path}")
    print("next: record the phrases again with --phrase, then run eval_wer.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
