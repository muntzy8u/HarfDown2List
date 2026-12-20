#!/usr/bin/env python3
"""Show what the recogniser actually did: tokens, confidences, and the polish pass.

Two stages happen between your voice and the pasted text, and this tool exposes
both:

  1. faster-whisper decodes audio into **tokens** (subword pieces), then joins
     them into text. `--tokens` prints them with IDs and per-token probability,
     which is the closest thing to "how sure was it about that word".
  2. `engine.polish()` sends the text to the local LLM for fillers, punctuation
     and self-correction repair. `--polish` shows the before/after diff and how
     long it took (there is a hard timeout in config, after which the raw text
     ships silently).

    venv/bin/python lab/inspect_tokens.py --latest
    venv/bin/python lab/inspect_tokens.py --latest --polish
    venv/bin/python lab/inspect_tokens.py --wav lab/audio/20261220-142239.wav --tokens
"""
from __future__ import annotations

import argparse
import sys
import time
import wave

import numpy as np

import _common as C


def load_wav(path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
        width = wf.getsampwidth()
    if width != 2:
        raise SystemExit(f"expected 16-bit PCM, got {width * 8}-bit")
    audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    return audio, rate


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wav", help="audio file to analyse")
    ap.add_argument("--latest", action="store_true", help="use the newest file in lab/audio")
    ap.add_argument("--tokens", action="store_true", help="print every token with id and probability")
    ap.add_argument("--polish", action="store_true", help="also run the LLM polish pass and diff it")
    ap.add_argument("--model", help="override the whisper model (default: config.FINAL_MODEL)")
    args = ap.parse_args()

    import config
    import engine
    import vocabulary

    if args.latest:
        wavs = sorted(C.AUDIO_DIR.glob("*.wav"))
        if not wavs:
            print(f"no wav files in {C.AUDIO_DIR}")
            return 1
        wav = wavs[-1]
    elif args.wav:
        wav = C.Path(args.wav)
    else:
        print("give me --latest or --wav PATH")
        return 1

    audio, rate = load_wav(wav)
    if rate != config.SAMPLE_RATE:
        print(f"warning: file is {rate} Hz, the app uses {config.SAMPLE_RATE} Hz")
    model_name = args.model or config.FINAL_MODEL

    print(f"\nfile      : {wav.relative_to(C.REPO_DIR) if str(wav).startswith(str(C.REPO_DIR)) else wav}")
    print(f"audio     : {audio.size / rate:.2f} s @ {rate} Hz")
    print(f"model     : {model_name!r} (device=cpu, compute_type=int8)\n")

    # ---- stage 1: tokens straight from faster-whisper ----
    from faster_whisper import WhisperModel

    t0 = time.perf_counter()
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=6)
    load_ms = (time.perf_counter() - t0) * 1000
    t1 = time.perf_counter()
    segments, info = model.transcribe(
        audio,
        language="en",
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        word_timestamps=True,
        initial_prompt=vocabulary.initial_prompt(),
    )
    segments = list(segments)
    decode_ms = (time.perf_counter() - t1) * 1000

    print(f"model load: {load_ms:,.0f} ms   decode: {decode_ms:,.0f} ms "
          f"({audio.size / rate / (decode_ms / 1000):.1f}x realtime)")
    print(f"duration  : {info.duration:.2f} s   language: {info.language} "
          f"(p={info.language_probability:.2f})\n")

    text_parts, tok_count, probs = [], 0, []
    tok_decoder = getattr(model, "hf_tokenizer", None)
    for seg in segments:
        text_parts.append(seg.text)
        ids = getattr(seg, "tokens", None) or []
        tok_count += len(ids)
        words = getattr(seg, "words", None) or []
        if args.tokens:
            print(f"  segment {seg.start:5.2f}-{seg.end:5.2f}s  {len(ids)} tokens, {len(words)} words")
            if tok_decoder is not None:
                for tid in ids:
                    try:
                        piece = tok_decoder.decode([tid])
                    except Exception:
                        piece = "?"
                    print(f"     id {tid:>6}  {piece!r}")
            print()
        for w in words:
            p = getattr(w, "probability", None)
            if isinstance(p, float):
                probs.append(p)
                if args.tokens:
                    print(f"     word {getattr(w, 'word', '?')!r:20} {p:5.1%}")

    text = "".join(text_parts).strip()
    print(f"tokens    : {tok_count} across {len(segments)} segment(s)")
    if probs:
        low = sorted(probs)[:5]
        print(f"confidence: mean {sum(probs) / len(probs):.1%} per word, lowest {low[0]:.1%}")
        weakest = sorted(((w.probability, w.word) for seg in segments
                          for w in (getattr(seg, "words", None) or [])), key=lambda t: t[0])[:5]
        if weakest:
            print("            least certain words: "
                  + ", ".join(f"{word.strip()!r} {prob:.0%}" for prob, word in weakest))
    print(f"\nraw text  : {text}")

    fixed = vocabulary.apply(text)
    if fixed != text:
        print(f"vocabulary: {fixed}")
    else:
        print("vocabulary: no rule matched")

    # ---- stage 2: the optional LLM polish ----
    if args.polish:
        print(f"\npolish    : model {config.LLM_POLISH_MODEL!r}, "
              f"timeout {config.LLM_POLISH_TIMEOUT}s, enabled={config.LLM_POLISH}")
        if not config.LLM_POLISH:
            print("            disabled in config.py — nothing would change")
        else:
            t2 = time.perf_counter()
            polished = engine.polish(fixed)
            took = time.perf_counter() - t2
            if not polished or polished == fixed:
                print(f"            no change after {took:.2f}s "
                      f"(either nothing to fix, or the call timed out/failed silently)")
            else:
                print(f"            changed in {took:.2f}s:")
                print(f"            before: {fixed}")
                print(f"            after : {polished}")
    else:
        print("\npass --polish to also run the LLM clean-up stage")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
