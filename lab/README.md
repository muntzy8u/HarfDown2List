# Dictation lab

Tools for making HarfDown2List hear **your** voice better — without touching
the running app.

The app already has the whole personalisation pipeline:

| Piece | File | Role |
|---|---|---|
| `vocabulary.json` | `~/.local/state/HarfDown2List/vocabulary.json` | `wrong → right` text fixes, applied after transcription |
| `vocabulary.initial_prompt()` | `vocabulary.py` | Your terms fed to Whisper as a decoding **bias** (fixes errors at the source) |
| `vocabulary.apply_bracket_corrections()` | `vocabulary.py` | Speaking convention: `word(correction)` |
| `engine.polish()` | `engine.py` | Optional LLM clean-up via Ollama |

So the work here is not writing a new engine. It is **collecting labelled
samples and turning them into rules**, then proving the rules helped.

---

## The loop

```
        ┌─────────────────────────┐
        │ 1. get labelled samples │  record_corpus.py   (new audio)
        │                         │  review_history.py  (existing transcripts)
        └───────────┬─────────────┘
                    ↓  lab/corpus.jsonl  { heard, truth, wav? }
        ┌───────────┴─────────────┐
        │ 2. mine the diffs       │  suggest_vocab.py
        └───────────┬─────────────┘
                    ↓  ranked rules + predicted WER drop
        ┌───────────┴─────────────┐
        │ 3. apply the ones you   │  edit vocabulary.json by hand
        │    trust (keep a copy)  │
        └───────────┬─────────────┘
                    ↓
        ┌───────────┴─────────────┐
        │ 4. measure it           │  eval_wer.py
        └─────────────────────────┘
```

Use the app's interpreter for everything — it is the only one with
`faster-whisper` and `sounddevice` installed:

```bash
cd ~/.random_queries/HarfDown2List
venv/bin/python lab/record_corpus.py --count 10
venv/bin/python lab/review_history.py --limit 40
venv/bin/python lab/suggest_vocab.py --write
venv/bin/python lab/eval_wer.py
```

## What each script does

| Script | Input | Output |
|---|---|---|
| `record_corpus.py` | You, talking. Shows a target sentence, records until Enter, transcribes with the app's own `engine.transcribe_final()`, asks what you meant. | `corpus.jsonl` row + `audio/*.wav` |
| `review_history.py` | `~/.local/state/HarfDown2List/history.jsonl` — every transcript the app has ever produced (2 233 lines when this was written). | `corpus.jsonl` rows |
| `suggest_vocab.py` | `corpus.jsonl` | Ranked `heard → meant` rules, predicted WER drop, optional `vocabulary_proposed.json` |
| `eval_wer.py` | `corpus.jsonl` | WER raw vs with `vocabulary.apply()`, plus worst lines |

`_common.py` holds the shared bits: corpus paths, JSONL helpers, and a word
level Levenshtein WER (no extra dependency).

## Reading the numbers

WER = (substitutions + deletions + insertions) / words in the truth.
A perfect line is 0%. "half down to list" for "HarfDown2List" is one word
wrong out of a few — small percentages do still sound bad in use, so read the
*worst lines* list too, not just the average.

Two distinct levers, and only one is measurable offline:

- **Vocabulary** rewrites the transcript after the fact → `eval_wer.py`
  measures it exactly.
- **Hotwords** (`initial_prompt`) change what Whisper produces → it is baked
  into `heard` at record time. To test it: apply the change, record fresh
  samples, compare. Do not trust the simulated number for this one.

## Reality check

| Lever | Realistic gain | Cost |
|---|---|---|
| Vocabulary rules + hotwords | Big for names/jargon, zero latency | Minutes of review |
| `FINAL_MODEL` `small` → `medium.en` or `distil-large-v3` | Better punctuation and rare words | 2–4× slower on CPU (int8, 6 threads) |
| Microphone gain, noise, distance, 16 kHz path | Often the largest single win | Free |
| Fine-tuning Whisper on your voice | Real, but needs hours of audio **and a GPU** | Not on a 4 GB GTX 970 |

The corpus is what makes the last row possible later. It is not required for
the first three.

## Rules of the house

1. **Never edit `corpus.jsonl` by hand** — regenerate it instead, or the
   evaluation stops meaning anything.
2. **Back up `vocabulary.json` before editing it.** A broad rule ("get" →
   "GitHub") will corrupt normal sentences; prefer phrase-level rules.
3. **Only add a rule you have seen yourself**, ideally twice.
4. **Re-run `eval_wer.py` after every change.** If the number does not move,
   the change was noise.

## Privacy

`corpus.jsonl` and `audio/` contain your actual speech and the text of what you
dictated. They are git-ignored on purpose. Do not commit them, and do not push
them to a public repository.
