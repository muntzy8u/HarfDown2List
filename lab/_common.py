"""Shared helpers for the dictation lab.

The lab is additive: it imports the running app's own modules (config,
engine, vocabulary) so that whatever you measure here is exactly what the
app will do — no duplicated logic to drift out of sync.

Nothing in this package writes to the app's state directory. The only
files it touches are under lab/.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parent
REPO_DIR = LAB_DIR.parent
AUDIO_DIR = LAB_DIR / "audio"
CORPUS_PATH = LAB_DIR / "corpus.jsonl"

# make the app importable without installing anything
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def norm_words(text: str) -> list[str]:
    """Tokenise the way WER should: lowercase words, keep internal dots/hyphens."""
    out, cur = [], []
    for ch in text.lower():
        if ch.isalnum() or ch in "._-+":
            cur.append(ch)
        elif ch == "'":
            continue
        else:
            if cur:
                out.append("".join(cur))
                cur = []
    if cur:
        out.append("".join(cur))
    return out


def _edit_counts(ref: list[str], hyp: list[str]) -> tuple[int, int, int]:
    """Levenshtein over words -> (substitutions, deletions, insertions)."""
    n, m = len(ref), len(hyp)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    move = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = i
        move[i][0] = "del"
    for j in range(1, m + 1):
        dp[0][j] = j
        move[0][j] = "ins"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            same = ref[i - 1] == hyp[j - 1]
            sub = dp[i - 1][j - 1] + (0 if same else 1)
            delete = dp[i - 1][j] + 1
            insert = dp[i][j - 1] + 1
            best = min(sub, delete, insert)
            dp[i][j] = best
            if sub == best:
                move[i][j] = "ok" if same else "sub"
            elif delete == best:
                move[i][j] = "del"
            else:
                move[i][j] = "ins"
    subs = dels = ins = 0
    i, j = n, m
    while i > 0 or j > 0:
        kind = move[i][j]
        if kind in ("ok", "sub"):
            if kind == "sub":
                subs += 1
            i, j = i - 1, j - 1
        elif kind == "del":
            dels += 1
            i -= 1
        else:
            ins += 1
            j -= 1
    return subs, dels, ins


def wer(ref_text: str, hyp_text: str) -> tuple[float, int]:
    """Word error rate and reference length. WER = (S+D+I)/N."""
    ref, hyp = norm_words(ref_text), norm_words(hyp_text)
    if not ref:
        return (0.0 if not hyp else 1.0), 0
    subs, dels, ins = _edit_counts(ref, hyp)
    return (subs + dels + ins) / len(ref), len(ref)


def fmt_wer(value: float) -> str:
    return f"{value * 100:5.1f}%"
