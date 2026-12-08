from .core.languages import GHANAIAN, Language
from .core.voices import ALL_VOICES, DEFAULT_VOICE, Voice
from .providers.base import (AudioResult, SpeechSynthesizer, Translator, UnsupportedLanguage,
                             UnsupportedVoice)


class Pipeline:
    """Routes work to providers. Synthesizers are registered per language so a
    different model can serve each one."""

    def __init__(self, translator: Translator, synthesizers: dict[Language, SpeechSynthesizer]):
        self.translator = translator
        self.synthesizers = synthesizers

    def translate(self, text: str, source: Language, target: Language) -> str:
        if source == target:
            return text
        # Providers translate only to/from English, so Twi -> Ewe goes Twi -> English -> Ewe.
        if source != Language.ENGLISH and target != Language.ENGLISH:
            text = self.translator.translate(text, source, Language.ENGLISH)
            source = Language.ENGLISH
        return self.translator.translate(text, source, target)

    def voices_for(self, language: Language) -> tuple[Voice, ...]:
        synth = self.synthesizers.get(language)
        return tuple(getattr(synth, "voices", ALL_VOICES)) if synth else ()

    def all_voices(self) -> tuple[Voice, ...]:
        available = {v for lang in self.synthesizers for v in self.voices_for(lang)}
        return tuple(v for v in ALL_VOICES if v in available)

    def speak(self, text: str, language: Language, voice: Voice = DEFAULT_VOICE) -> AudioResult:
        if language not in GHANAIAN or language not in self.synthesizers:
            raise UnsupportedLanguage(f"Speech is not available for '{language.value}'")
        if voice not in self.voices_for(language):
            raise UnsupportedVoice(f"The {voice.value} voice is not available for this language.")
        return self.synthesizers[language].synthesize(text, language, voice)
