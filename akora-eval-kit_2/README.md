# Akora model evaluation kit

Purpose: hear what the candidate speech models actually produce for Twi, Ewe and Ga before choosing one.

## Steps

1. **Fill in `sentences.csv`.** The `english` column is the source. A fluent speaker should write the matching sentence in the `tw`, `ee` and `gaa` columns (use `m1` for a mixed-language sentence). Leave a cell empty to skip that language. Do not rely on machine translation for this step: the test needs trustworthy reference text.
2. **Install and run** (internet needed the first time to download models, a few hundred MB in total):
   ```
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   python run_eval.py --provider mms          # Meta MMS-TTS, local, no key
   ```
   **Khaya API** (needs a key from https://translation.ghananlp.org):
   ```
   pip install -r requirements-khaya.txt
   export KHAYA_API_KEY=your_key_here
   python run_eval.py --provider khaya --langs tw
   python run_eval.py --provider khaya --langs tw --khaya-twi atw   # Akuapem Twi
   ```
3. **Read the summary** it prints: which models loaded, how many sentences worked, and the real-time factor (speed on your machine).
4. **Have fluent speakers listen** to the clips in `out/audio/` and fill in the `out/ratings-*.csv` sheet (one per provider): intelligibility and naturalness from 1 (bad) to 5 (excellent), plus notes on mispronounced words. Use at least two raters per language, working separately.
5. **Send me** the printed summary and the completed rating sheets.

## Caveats

- Meta MMS-TTS is licensed CC-BY-NC 4.0 (non-commercial). This is for evaluation, not a production decision.
- I could not confirm that Twi and Ga checkpoints exist; the script tries likely names and reports failures.
- Rerun with `--seed` to get repeatable output; the model is slightly random between runs.
- The Khaya mode was tested only against a stand-in SDK, not the real API, and is pinned to khaya 0.2.0 (a newer 0.3.0 exists and was not checked).
- Re-running never overwrites a rating sheet: the old one is kept as a timestamped backup.
- Use your own key only; never paste it into chat or commit it to Git.

## Does Khaya have an English voice?

```
export KHAYA_API_KEY=your_key_here
python try_khaya_english.py
```

It tries English text against several language codes and saves the audio to `out/english-test/`. Tested only against a stand-in SDK.
