"""Chooses the translation and speech providers from the settings."""
import os
from pathlib import Path

from .config import Settings
from .core.detection import HeuristicDetector
from .core.languages import GHANAIAN
from .core.normalize import Lexicon
from .core.voices import ALL_VOICES, load_voice_manifest, published_voices
from .providers.khaya import KhayaSynthesizer, KhayaTranslator
from .providers.mock import MockSynthesizer, MockTranslator
from .services import Pipeline


def build_detector(settings: Settings) -> HeuristicDetector:
    """The placeholder detector, helped by the Twi word list when it exists. Replace with a real
    language-identification model (GlotLID / AfroLID) before relying on it."""
    path = settings.native_words_path
    if path and Path(path).exists():
        return HeuristicDetector(Lexicon.from_files(native_path=path).native_override)
    return HeuristicDetector()


def offered_voices(settings: Settings):
    """The voices users may choose: only those published in the voices manifest."""
    path = settings.voices_manifest_path
    if not path or not Path(path).exists():
        return ALL_VOICES
    try:
        voices = published_voices(load_voice_manifest(path))
    except (ValueError, OSError) as exc:
        raise RuntimeError(f"Cannot read the voices manifest {path}: {exc}") from exc
    if not voices:
        raise RuntimeError("The voices manifest publishes no voices.")
    return voices


def build_pipeline(settings: Settings, client_factory=None) -> Pipeline:
    voices = offered_voices(settings)
    if settings.provider == "mock":
        return Pipeline(MockTranslator(), {lang: MockSynthesizer(voices) for lang in GHANAIAN})
    if settings.provider == "khaya":
        key = os.environ.get("KHAYA_API_KEY")
        if not key:
            raise RuntimeError("PROVIDER=khaya needs the KHAYA_API_KEY environment variable.")
        if client_factory is None:
            from khaya import KhayaClient  # pip install -r requirements-khaya.txt
            client_factory = KhayaClient
        client = client_factory(key)
        native = settings.native_words_path if settings.native_words_path and Path(settings.native_words_path).exists() else None
        english = settings.english_words_path if settings.english_words_path and Path(settings.english_words_path).exists() else None
        synth = KhayaSynthesizer(client, speaker=settings.khaya_speaker, twi_code=settings.khaya_twi_code,
                                 max_chars=settings.khaya_max_chars, debug_dir=settings.khaya_debug_dir, voices=voices,
                                 lexicon=Lexicon.from_files(english_path=english, native_path=native))
        return Pipeline(KhayaTranslator(client), {lang: synth for lang in GHANAIAN})
    raise RuntimeError(f"Unknown PROVIDER '{settings.provider}'. Use 'mock' or 'khaya'.")
