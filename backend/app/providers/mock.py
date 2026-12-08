"""Offline stand-ins used for development and tests. They do NOT translate or
speak Ghanaian languages: the translator tags the text and the synthesizer
produces a short tone, so the whole pipeline can be exercised without an API key."""
import io
import math
import struct
import wave

from ..core.languages import Language, display_name
from ..core.voices import ALL_VOICES, Voice
from .base import AudioResult, UnsupportedLanguage

SAMPLE_RATE = 16000


class MockTranslator:
    name = "mock"

    def translate(self, text: str, source: Language, target: Language) -> str:
        # Mirrors the real constraint: pairs go through English.
        if Language.ENGLISH not in (source, target) or source == target:
            raise UnsupportedLanguage(f"No direct pair {source.value}-{target.value}")
        return f"[mock {display_name(target)}] {text}"


class MockSynthesizer:
    name = "mock"
    voices = ALL_VOICES

    def __init__(self, voices=None):
        if voices is not None:
            self.voices = tuple(voices)

    def synthesize(self, text: str, language: Language, voice: Voice = Voice.FEMALE) -> AudioResult:
        seconds = min(6.0, max(1.2, len(text) * 0.06))
        freq = {Language.TWI: 440.0, Language.EWE: 523.0, Language.GA: 587.0}.get(language, 330.0)
        if voice == Voice.FEMALE:
            freq *= 1.5          # higher tone for the female voice, so the choice is audible in tests
        frames = bytearray()
        for i in range(int(SAMPLE_RATE * seconds)):
            sample = int(8000 * math.sin(2 * math.pi * freq * i / SAMPLE_RATE))
            frames += struct.pack("<h", sample)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLE_RATE)
            w.writeframes(bytes(frames))
        return AudioResult(buf.getvalue(), "audio/wav", self.name)
