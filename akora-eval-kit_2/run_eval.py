"""Akora model evaluation: generate speech for each filled-in sentence with each
candidate, save the audio, and write one rating sheet for fluent speakers.

Usage:
    python run_eval.py --provider mms                 # Meta MMS-TTS (local, no key)
    python run_eval.py --provider khaya               # Khaya API (needs KHAYA_API_KEY)
    python run_eval.py --provider both                # both, same sentences
    python run_eval.py --provider khaya --langs tw --khaya-twi atw   # Akuapem Twi

Fill in the tw / ee / gaa columns of sentences.csv first. Rows with an empty cell
for a language are skipped for that language.
"""
import argparse
import csv
import os
import platform
import time
from pathlib import Path

# language -> candidate Hugging Face repos, tried in order. mms-tts-twi does not exist.
MMS_CANDIDATES = {
    "tw": ["facebook/mms-tts-twi", "facebook/mms-tts-aka"],
    "ee": ["facebook/mms-tts-ewe"],
    "gaa": ["facebook/mms-tts-gaa"],
}

# language -> Khaya TTS code (khaya SDK 0.2.x). Twi can be "twi" (Asante) or "atw" (Akuapem).
KHAYA_TTS_CODES = {"tw": "twi", "ee": "ewe", "gaa": "gaa"}

RATING_COLUMNS = ["sentence_id", "language", "model", "text", "audio_file",
                  "rater", "intelligibility_1to5", "naturalness_1to5", "notes"]


def load_sentences(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def rating_row(r, lang, model_tag, text, audio_path, out):
    return {"sentence_id": r["id"], "language": lang, "model": model_tag, "text": text,
            "audio_file": str(audio_path.relative_to(out)), "rater": "",
            "intelligibility_1to5": "", "naturalness_1to5": "", "notes": ""}


def audio_extension(data: bytes) -> str:
    if data[:4] == b"RIFF":
        return ".wav"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return ".mp3"
    return ".bin"  # unknown format; the file is still saved so it can be inspected


# ---------------------------------------------------------------- MMS (local)
def run_mms(langs, rows, out, seed):
    import numpy as np
    import torch
    from scipy.io import wavfile
    from transformers import AutoTokenizer, VitsModel

    print(f"torch {torch.__version__} | CUDA available: {torch.cuda.is_available()}")
    ratings, report = [], []
    for lang in langs:
        todo = [r for r in rows if r.get(lang, "").strip()]
        if not todo:
            report.append((lang, "mms", "skipped: no sentences filled in", ""))
            continue
        loaded = None
        for repo in MMS_CANDIDATES.get(lang, []):
            try:
                t0 = time.time()
                model = VitsModel.from_pretrained(repo)
                tokenizer = AutoTokenizer.from_pretrained(repo)
                model.eval()
                loaded = (repo, model, tokenizer)
                print(f"[{lang}] loaded {repo} in {time.time() - t0:.1f}s")
                break
            except Exception as exc:
                print(f"[{lang}] could not load {repo}: {type(exc).__name__}: {exc}")
                report.append((lang, repo, f"not available: {type(exc).__name__}", ""))
        if not loaded:
            continue
        repo, model, tokenizer = loaded
        tag = repo.split("/")[-1]
        folder = out / "audio" / lang / tag
        folder.mkdir(parents=True, exist_ok=True)
        ok, audio_s, spent = 0, 0.0, 0.0
        for r in todo:
            text = r[lang].strip()
            try:
                torch.manual_seed(seed)  # VITS duration predictor is stochastic
                inputs = tokenizer(text, return_tensors="pt")
                t0 = time.time()
                with torch.no_grad():
                    wave = model(**inputs).waveform[0].numpy()
                spent += time.time() - t0
                path = folder / f"{r['id']}.wav"
                wavfile.write(path, model.config.sampling_rate, wave.astype(np.float32))
                audio_s += len(wave) / model.config.sampling_rate
                ok += 1
                ratings.append(rating_row(r, lang, tag, text, path, out))
            except Exception as exc:
                print(f"[{lang}] sentence {r['id']} failed: {type(exc).__name__}: {exc}")
        rtf = f"{spent / audio_s:.2f}" if audio_s else "n/a"
        report.append((lang, repo, f"{ok}/{len(todo)} sentences generated", f"real-time factor {rtf}"))
    return ratings, report


# ---------------------------------------------------------------- Khaya (API)
def run_khaya(langs, rows, out, twi_code, delay):
    api_key = os.environ.get("KHAYA_API_KEY")
    if not api_key:
        print("KHAYA_API_KEY is not set. Get a key at https://translation.ghananlp.org, then run:\n"
              "  export KHAYA_API_KEY=your_key_here")
        return [], [("-", "khaya", "skipped: no API key", "")]
    try:
        from khaya import KhayaClient
    except ImportError:
        print("The khaya package is not installed. Run: pip install -r requirements-khaya.txt")
        return [], [("-", "khaya", "skipped: package not installed", "")]

    codes = dict(KHAYA_TTS_CODES, tw=twi_code)
    ratings, report = [], []
    with KhayaClient(api_key) as client:
        for lang in langs:
            todo = [r for r in rows if r.get(lang, "").strip()]
            if not todo:
                report.append((lang, "khaya", "skipped: no sentences filled in", ""))
                continue
            code = codes[lang]
            tag = f"khaya-{code}"
            folder = out / "audio" / lang / tag
            folder.mkdir(parents=True, exist_ok=True)
            ok, spent = 0, 0.0
            for r in todo:
                text = r[lang].strip()
                try:
                    t0 = time.time()
                    result = client.synthesize(text, code)
                    spent += time.time() - t0
                    data = result.audio
                    path = folder / f"{r['id']}{audio_extension(data)}"
                    path.write_bytes(data)
                    ok += 1
                    ratings.append(rating_row(r, lang, tag, text, path, out))
                except Exception as exc:
                    print(f"[{lang}] sentence {r['id']} failed: {type(exc).__name__}: {exc}")
                time.sleep(delay)  # be gentle with the free API quota
            avg = f"{spent / ok:.1f}s" if ok else "n/a"
            report.append((lang, tag, f"{ok}/{len(todo)} sentences generated", f"avg request {avg}"))
    return ratings, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["mms", "khaya", "both"], default="mms")
    ap.add_argument("--sentences", default="sentences.csv")
    ap.add_argument("--out", default="out")
    ap.add_argument("--langs", nargs="*", default=["tw", "ee", "gaa"])
    ap.add_argument("--seed", type=int, default=555)
    ap.add_argument("--khaya-twi", choices=["twi", "atw"], default="twi",
                    help="twi = Asante Twi, atw = Akuapem Twi")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between Khaya requests")
    args = ap.parse_args()

    out = Path(args.out)
    rows = load_sentences(Path(args.sentences))
    print(f"Python {platform.python_version()}")
    ratings, report = [], []
    if args.provider in ("mms", "both"):
        r, rep = run_mms(args.langs, rows, out, args.seed)
        ratings += r
        report += rep
    if args.provider in ("khaya", "both"):
        r, rep = run_khaya(args.langs, rows, out, args.khaya_twi, args.delay)
        ratings += r
        report += rep

    out.mkdir(exist_ok=True)
    sheet = out / f"ratings-{args.provider}.csv"
    if ratings:
        if sheet.exists():  # the old sheet may already contain someone's scores
            backup = out / f"{sheet.stem}-backup-{int(time.time())}.csv"
            sheet.rename(backup)
            print(f"Existing sheet kept as {backup}")
        with sheet.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=RATING_COLUMNS)
            w.writeheader()
            w.writerows(ratings)

    print("\n=== Summary ===")
    for lang, model, status, speed in report:
        print(f"{lang:4} {model:28} {status} {speed}")
    print(f"\nRating sheet: {sheet}  ({len(ratings)} clips)" if ratings else "\nNo clips generated, so no rating sheet was written.")


if __name__ == "__main__":
    main()
