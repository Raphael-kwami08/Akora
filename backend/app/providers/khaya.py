"""Khaya (GhanaNLP) providers.

Speech: the text is split by core.normalize into native-language pieces and English
pieces (English words, numbers, phone numbers, money). Native pieces use the language's
own Khaya voice (twi / ewe / gaa). English pieces use the "pcm" (Pidgin) voice, which
read English well in testing, while the "en" and "eng" codes kept a Twi accent. Every
piece uses the same speaker, then the audio is joined.

NOT verified against the live API from where this was written: it is tested with a
stand-in client. Khaya's per-request character limit is unknown, so max_chars is a
cautious default.
"""
import logging
import re
import time
from pathlib import Path

from ..core.audio import AudioError, join, parse_wav, wav_info, write_wav
from ..core.languages import Language
from ..core.normalize import Lexicon, segment, to_segments
from ..core.voices import ALL_VOICES, Voice
from .base import AudioResult, ProviderError, UnsupportedLanguage

log = logging.getLogger("ghana_speech.khaya")


def split_for_api(text: str, max_chars: int) -> list[str]:
    """Split on sentence ends, then on words, so no piece exceeds max_chars."""
    pieces: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        sentence = sentence.strip()
        while len(sentence) > max_chars:
            cut = sentence.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)
    return pieces


class KhayaSynthesizer:
    name = "khaya"
    voices = ALL_VOICES

    def __init__(self, client, speaker: str = "female", male_speaker: str = "male_low", twi_code: str = "twi",
                 english_code: str = "pcm", max_chars: int = 200, gap_ms: int = 80,
                 lexicon: Lexicon | None = None, debug_dir: str | None = None, voices=None):
        self.client = client
        if voices is not None:
            self.voices = tuple(voices)
        self.debug_dir = debug_dir
        self.speaker = speaker
        self.male_speaker = male_speaker
        self.english_code = english_code
        self.max_chars = max_chars
        self.gap_ms = gap_ms
        self.lexicon = lexicon or Lexicon()
        self.native_codes = {Language.TWI: twi_code, Language.EWE: "ewe", Language.GA: "gaa"}

    def synthesize(self, text: str, language: Language, voice: Voice = Voice.FEMALE) -> AudioResult:
        speaker = self.male_speaker if voice == Voice.MALE else self.speaker
        native_code = self.native_codes.get(language)
        if native_code is None:
            raise UnsupportedLanguage(f"Speech is not available for '{language.value}'")
        spans = segment(text, self.lexicon, language=language.value)
        debug = None
        if self.debug_dir:   # DEBUG ONLY: keeps every piece so a bad one can be found by ear
            debug = Path(self.debug_dir) / time.strftime("%H%M%S")
            debug.mkdir(parents=True, exist_ok=True)
            (debug / "index.txt").write_text(f"text: {text}\n", encoding="utf-8")
        pieces = []
        for kind, seg_text in to_segments(spans):
            code = native_code if kind == "native" else self.english_code
            for chunk in split_for_api(seg_text, self.max_chars):
                if re.search(r"\w", chunk):          # skip punctuation-only pieces
                    pieces.append(self._speak(chunk, code, speaker, debug, len(pieces) + 1))
        if not pieces:
            raise ProviderError("There was nothing speakable in that text.")
        try:
            audio = write_wav(join(pieces, self.gap_ms))
        except AudioError as exc:
            raise ProviderError(str(exc)) from exc
        if debug:
            (debug / "joined.wav").write_bytes(audio)
        return AudioResult(audio, "audio/wav", self.name)

    def _speak(self, chunk: str, code: str, speaker: str, debug: Path | None = None, n: int = 0):
        try:
            result = self.client.synthesize(chunk, code, speaker=speaker)
            if debug:
                (debug / f"{n:02d}_{code}.wav").write_bytes(result.audio)
                with (debug / "index.txt").open("a", encoding="utf-8") as f:
                    f.write(f"{n:02d} code={code} text={chunk!r}\n   {wav_info(result.audio)}\n")
            return parse_wav(result.audio)
        except AudioError as exc:
            raise ProviderError(str(exc)) from exc
        except Exception as exc:
            log.error("Khaya synthesize failed for code %s: %s", code, type(exc).__name__)
            raise ProviderError(f"Khaya speech request failed ({type(exc).__name__})") from exc


class KhayaTranslator:
    name = "khaya"
    CODES = {Language.TWI: "tw", Language.EWE: "ee", Language.GA: "gaa", Language.ENGLISH: "en"}

    def __init__(self, client):
        self.client = client

    def translate(self, text: str, source: Language, target: Language) -> str:
        if Language.ENGLISH not in (source, target) or source == target:
            raise UnsupportedLanguage(f"No direct pair {source.value}-{target.value}")
        pair = f"{self.CODES[source]}-{self.CODES[target]}"
        try:
            result = self.client.translate(text, pair)
        except Exception as exc:
            log.error("Khaya translate failed for %s: %s", pair, type(exc).__name__)
            raise ProviderError(f"Khaya translation failed ({type(exc).__name__})") from exc
        out = getattr(result, "text", None)
        if not out:
            raise ProviderError("Khaya returned no translation.")
        return out
