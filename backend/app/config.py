import os
from dataclasses import dataclass, field
from pathlib import Path


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


@dataclass(frozen=True)
class Settings:
    max_text_length: int = field(default_factory=lambda: _int("MAX_TEXT_LENGTH", 500))
    rate_per_minute: int = field(default_factory=lambda: _int("RATE_PER_MINUTE", 10))
    daily_limit: int = field(default_factory=lambda: _int("DAILY_LIMIT", 50))
    provider: str = field(default_factory=lambda: os.environ.get("PROVIDER", "mock"))
    khaya_speaker: str = field(default_factory=lambda: os.environ.get("KHAYA_SPEAKER", "female"))
    khaya_twi_code: str = field(default_factory=lambda: os.environ.get("KHAYA_TWI_CODE", "twi"))  # twi=Asante, atw=Akuapem
    khaya_max_chars: int = field(default_factory=lambda: _int("KHAYA_MAX_CHARS", 200))
    # Words always read as the target language (built from verified text) and an optional big English dictionary.
    native_words_path: str | None = field(default_factory=lambda: os.environ.get(
        "AKORA_NATIVE_WORDS", str(Path(__file__).resolve().parent.parent / "data" / "twi_words.txt")))
    english_words_path: str | None = field(default_factory=lambda: os.environ.get("AKORA_ENGLISH_WORDS"))
    voices_manifest_path: str | None = field(default_factory=lambda: os.environ.get(
        "AKORA_VOICES_MANIFEST", str(Path(__file__).resolve().parent.parent / "data" / "voices" / "voices.json")))
    # The web page Akora serves at "/" (a single index.html). Override with AKORA_FRONTEND_DIR.
    frontend_dir: str = field(default_factory=lambda: os.environ.get(
        "AKORA_FRONTEND_DIR", str(Path(__file__).resolve().parent.parent.parent / "frontend")))
    # Dialogue Studio is switched OFF. These are stored for the later build; nothing uses the caps yet.
    dialogue_enabled: bool = field(default_factory=lambda: os.environ.get("DIALOGUE_ENABLED", "").lower() in ("1", "true", "yes"))
    dialogue_max_chars_per_speaker: int = field(default_factory=lambda: _int("DIALOGUE_MAX_CHARS_PER_SPEAKER", 200))
    dialogue_max_verses: int = field(default_factory=lambda: _int("DIALOGUE_MAX_VERSES", 5))
    khaya_debug_dir: str | None = field(default_factory=lambda: os.environ.get("KHAYA_DEBUG_DIR"))
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")))
