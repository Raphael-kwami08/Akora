"""Find out whether Khaya has a TTS voice that can read English.

    export KHAYA_API_KEY=your_key_here
    python try_khaya_english.py
    python try_khaya_english.py --codes eng en pcm fra      # choose the codes to try

For each language code it asks Khaya to say an English sentence, saves the audio to
out/english-test/<code>.<ext>, and prints whether the code was accepted. Listen to the
files: a code can be accepted and still read English with the wrong accent.
"""
import argparse
import os
import time
from pathlib import Path

from run_eval import audio_extension

SENTENCE = "Good morning. My phone number is zero five five, one two seven, eight one one two."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", nargs="*", default=["eng", "en", "pcm", "fra", "twi"],
                    help="TTS language codes to try (twi is included as a baseline: it should sound wrong)")
    ap.add_argument("--text", default=SENTENCE)
    ap.add_argument("--out", default="out/english-test")
    ap.add_argument("--delay", type=float, default=1.0)
    args = ap.parse_args()

    key = os.environ.get("KHAYA_API_KEY")
    if not key:
        raise SystemExit("Set KHAYA_API_KEY first: export KHAYA_API_KEY=your_key_here")
    from khaya import KhayaClient

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f'Text: "{args.text}"\n')
    with KhayaClient(key) as client:
        for code in args.codes:
            try:
                data = client.synthesize(args.text, code).audio
                path = out / f"{code}{audio_extension(data)}"
                path.write_bytes(data)
                print(f"{code:5} accepted -> {path}")
            except Exception as exc:
                print(f"{code:5} rejected: {type(exc).__name__}: {exc}")
            time.sleep(args.delay)
    print("\nListen to the saved files. Which ones, if any, read the English sentence like English?")


if __name__ == "__main__":
    main()
