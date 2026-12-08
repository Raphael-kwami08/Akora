"""Provider interfaces. Translation and speech are separate capabilities so each
can be replaced per language (Khaya API, self-hosted MMS, a fine-tuned model...)."""
from dataclasses import dataclass
from typing import Protocol

from ..core.languages import Language
from ..core.voices import Voice


class ProviderError(Exception):
    """A translation or speech provider failed; surfaced to the API as 502."""


class UnsupportedLanguage(ValueError):
    pass


class UnsupportedVoice(UnsupportedLanguage):
    """The chosen voice is not available for that language."""


@dataclass(frozen=True)
class AudioResult:
    data: bytes
    media_type: str      # e.g. audio/wav or audio/mpeg
    provider: str


class Translator(Protocol):
    name: str

    def translate(self, text: str, source: Language, target: Language) -> str:
        """Translate between English and one Ghanaian language (one side must be English)."""
        ...


class SpeechSynthesizer(Protocol):
    name: str
    voices: tuple[Voice, ...]   # voices this provider can speak

    def synthesize(self, text: str, language: Language, voice: Voice = Voice.FEMALE) -> AudioResult: ...
