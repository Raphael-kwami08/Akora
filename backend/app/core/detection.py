"""Language detection.

`LanguageDetector` is the seam: swap HeuristicDetector for a GlotLID/AfroLID
backed detector without touching the decision logic or the API.

HeuristicDetector is a PLACEHOLDER so the full flow can be built and tested
offline. Its word lists are tiny and NOT linguistically validated; it must be
replaced and calibrated on a test set reviewed by fluent speakers.
"""
import re
from dataclasses import dataclass
from typing import Protocol

from .languages import Language


@dataclass(frozen=True)
class Candidate:
    language: Language
    score: float  # 0..1, scaled down when there is little evidence


@dataclass(frozen=True)
class DetectionResult:
    candidates: tuple[Candidate, ...]  # sorted, best first

    @property
    def top(self) -> Candidate:
        return self.candidates[0]

    @property
    def confidence(self) -> float:
        return self.top.score

    @property
    def margin(self) -> float:
        if len(self.candidates) < 2:
            return self.top.score
        return self.top.score - self.candidates[1].score


class LanguageDetector(Protocol):
    def detect(self, text: str) -> DetectionResult: ...


_EN = {"the", "and", "is", "are", "you", "how", "what", "hello", "good", "morning",
       "thank", "thanks", "please", "my", "name", "i", "to", "of", "in", "it",
       "this", "that", "for", "with", "where", "we", "have", "a"}
_TW = {"medaase", "akwaaba", "mepaakyew", "sɛn", "ɛte", "nti", "anaa", "sɛ"}
_EE = {"akpe", "woezɔ", "ŋdi", "nyuie", "nye", "kple", "ɖe", "alo", "esi", "mele"}
_GA = {"oyiwaladonn", "ojekoo", "mi", "bo", "kɛ", "lɛ", "ji"}

_WORDS = {Language.ENGLISH: _EN, Language.TWI: _TW, Language.EWE: _EE, Language.GA: _GA}
_EVIDENCE_FULL = 3.0  # score mass at which the evidence is fully trusted


class HeuristicDetector:
    """twi_words: extra words known to be Twi (for example built from verified sentences). They count as
    evidence for Twi, except words that are also English, so "to" or "so" cannot tip English text."""

    def __init__(self, twi_words: set[str] | None = None):
        self.twi_words = {w for w in (twi_words or ()) if w not in _EN}

    def detect(self, text: str) -> DetectionResult:
        lowered = text.lower()
        scores = {lang: 0.0 for lang in Language}
        for tok in re.findall(r"[^\W_]+", lowered):
            for lang, words in _WORDS.items():
                if tok in words:
                    scores[lang] += 1.0
            if tok in self.twi_words and tok not in _TW:
                scores[Language.TWI] += 1.0
        for ch in lowered:
            if ch in "ɖƒɣʋ":
                scores[Language.EWE] += 2.0
            elif ch == "ŋ":
                scores[Language.EWE] += 1.0
                scores[Language.GA] += 1.0
            elif ch in "ɔɛ":
                for lang in (Language.TWI, Language.EWE, Language.GA):
                    scores[lang] += 0.5
        total = sum(scores.values())
        factor = min(1.0, total / _EVIDENCE_FULL)  # 0 when there is no evidence at all
        shares = {lang: (s / total if total else 0.0) for lang, s in scores.items()}
        ordered = sorted(shares.items(), key=lambda kv: kv[1], reverse=True)
        return DetectionResult(tuple(Candidate(lang, share * factor) for lang, share in ordered))
