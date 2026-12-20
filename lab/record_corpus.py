#!/usr/bin/env python3
"""Record labelled dictation samples (audio + what was heard + what was meant).

Each sample costs ~15 seconds and gives the lab three things at once: real
audio, the app's own transcript for it, and the correct text. That triple is
what `suggest_vocab.py` mines for correction rules and what `eval_wer.py`
uses to prove whether a change helped.

Run with the app's interpreter so the same faster-whisper build is used:

    venv/bin/python lab/record_corpus.py --count 10

Press Enter to start recording, Enter again to stop. Type the truth, or just
press Enter if the transcript was already correct.
"""
from __future__ import annotations

import argparse
import datetime as dt
import queue
import sys
import wave

import numpy as np

import _common as C

# Phrases chosen to exercise the words this microphone setup actually gets
# wrong. Keep them short: they are correction samples, not essays.
PHRASES = [
    "Open the HarfDown2List directory and check the vocabulary dot json file",
    "Rebuild llama dot cpp with the Vulkan backend at eighteen thousand",
    "The GGUF file for Qwen three point five is in the models folder",
    "Unsloth Studio fell back to a CPU build because the driver is too old",
    "Run the ONNX model for Kokoro and compare it with the edge tee tee ess",
    "Check nvidia ess em eye for the memory usage of the four gigabyte card",
    "Download the abliterated Qwen three point five four bee from Hugging Face",
    "The whisper small model is the final pass and tiny dot en is the partial",
    "Set the chat template kwargs and turn reasoning off for faster answers",
    "Copy the kokoro vee zero point one nine model somewhere safe",
    "The Vulkan device reports three thousand seven hundred mebibytes free",
    "Use the reverse engineer anything skill on the shipped CUDA libraries",
    "Run venv bin python lab suggest vocab dot py before changing anything",
    "Add the rule to vocabulary dot json and back the file up first",
    "The system dee service is called unsloth studio and it starts on login",
    "Check dee pee kay gee for the ollama package then restart the daemon",
    "Grep the history dot jsonl file for the word ghidra and count the hits",
    "Mount the network volume before starting the training run on RunPod",
    "Run a quick recon pass on the target and write the results to report",
    "The GPU is a GTX nine seventy with four gigabytes of memory total",
    "Export the environment variable and then launch llama server on port eighty eighty",
    "Compare the perplexity of the Q four and Q six quants before deciding",
    "The speech to text pipeline uses faster whisper on the CPU with int eight",
    "Commit the lab directory but never commit the corpus or the wav files",
]



def record(rate: int = 16000, seconds_hint: float = 15.0) -> np.ndarray:
    """Record mono 16 kHz float32 until the user presses Enter."""
    import sounddevice as sd

    frames: queue.Queue = queue.Queue()

    def callback(indata, _frames, _time, _status):
        frames.put(indata.copy())

    chunks = []
    stream = sd.InputStream(
        samplerate=rate,
        channels=1,
        dtype="float32",
        callback=callback,
    )
    with stream:
        input(f"  recording... press Enter to stop (aim for <{seconds_hint:.0f}s) ")
    while not frames.empty():
        chunks.append(frames.get())
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks, axis=0).reshape(-1)


def save_wav(path, audio: np.ndarray, rate: int = 16000) -> None:
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=10, help="how many phrases to record (default 10)")
    ap.add_argument("--phrase", action="append", default=[], help="use this phrase instead of the built-in list (repeatable)")
    ap.add_argument("--corpus", default=str(C.CORPUS_PATH))
    ap.add_argument("--shuffle", action="store_true", help="pick a random subset when --count < available phrases")
    ap.add_argument("--phrases-file", help="read phrases from a text file, one per line")
    ap.add_argument("--dry-run", action="store_true", help="print the phrases and exit without recording")
    args = ap.parse_args()

    corpus = C.Path(args.corpus)
    file_phrases = []
    if args.phrases_file:
        with open(args.phrases_file, encoding="utf-8") as fh:
            file_phrases = [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    pool = args.phrase or file_phrases or PHRASES
    if args.shuffle and args.count < len(pool):
        import random
        pool = random.sample(pool, args.count)
    phrases = pool[: args.count]

    if args.dry_run:
        print(f"lab: {len(phrases)} phrases from "
              f"{'arguments' if args.phrase else (args.phrases_file or 'built-in list')}")
        for i, phrase in enumerate(phrases, 1):
            print(f"{i:3d}. {phrase}")
        return 0

    # import the app's own pieces *after* sys.path setup, and only when needed
    import config
    import engine
    import vocabulary

    prompts = vocabulary.initial_prompt()
    print(f"\nlab: {len(phrases)} phrases, final model = {config.FINAL_MODEL!r}")
    print(f"lab: hotword prompt = {prompts[:120]!r}{'...' if len(prompts) > 120 else ''}\n")

    done = 0
    for i, phrase in enumerate(phrases, 1):
        print(f"[{i}/{len(phrases)}] SAID: {phrase}")
        audio = record(config.SAMPLE_RATE)
        if audio.size < config.SAMPLE_RATE * 0.2:
            print("  too short, skipped\n")
            continue
        heard = engine.transcribe_final(audio, initial_prompt=prompts)
        print(f"  HEARD: {heard}")
        truth = input("  TRUTH (Enter = as heard, 's' = skip): ").strip()
        if truth == "s":
            print("  skipped\n")
            continue
        truth = truth or heard

        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        wav = C.AUDIO_DIR / f"{stamp}.wav"
        save_wav(wav, audio, config.SAMPLE_RATE)

        score, _ = C.wer(truth, heard)
        C.append_jsonl(corpus, {
            "ts": dt.datetime.now().isoformat(timespec="seconds"),
            "source": "record",
            "wav": str(wav.relative_to(C.REPO_DIR)),
            "target": phrase,
            "heard": heard,
            "truth": truth,
            "wer": round(score, 4),
            "model": config.FINAL_MODEL,
        })
        done += 1
        print(f"  saved ({'perfect' if score == 0 else f'WER {score * 100:.0f}%'})\n")

    print(f"lab: {done} samples appended to {corpus}")
    if done:
        print("lab: next -> venv/bin/python lab/suggest_vocab.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
