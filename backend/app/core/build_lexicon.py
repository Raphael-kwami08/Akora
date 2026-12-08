"""Build a native-word list from text a speaker has verified.

    python -m app.core.build_lexicon --csv ../../akora-eval/sentences.csv --column tw --out twi_words.txt

Words in the list always count as native, so they are never mistaken for English.
Feed it real Twi text (verified sentences, later a licensed corpus), not machine output.
"""
import argparse
import csv
import re

from .normalize import Lexicon


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--column", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    words = set()
    with open(args.csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            words |= {m.group().lower() for m in re.finditer(r"[^\W\d_]+", row.get(args.column, ""))}
    # Verified Twi text still contains code-switched English (phone, bus...). Those must not
    # become "native", so the known English words are removed from the list.
    english = Lexicon().english
    dropped = sorted(words & english)
    words -= english
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(words)) + "\n")
    print(f"{len(words)} words written to {args.out}")
    if dropped:
        print("left out as English:", ", ".join(dropped))


if __name__ == "__main__":
    main()
