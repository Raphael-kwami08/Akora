"""The voices a user can choose. A voice is a role (female or male), not a person:
each provider decides which actual speaker or reference clip stands behind it."""
import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Voice(str, Enum):
    FEMALE = "female"
    MALE = "male"


DEFAULT_VOICE = Voice.FEMALE
ALL_VOICES = (Voice.FEMALE, Voice.MALE)


@dataclass(frozen=True)
class VoiceInfo:
    id: Voice
    label: str
    description: str


VOICE_INFO = {
    Voice.FEMALE: VoiceInfo(Voice.FEMALE, "Female voice", "Speaks in a woman's voice"),
    Voice.MALE: VoiceInfo(Voice.MALE, "Male voice", "Speaks in a man's voice"),
}


# ------------------------------------------------------------------ the voices manifest
# data/voices/voices.json says which reference clip stands behind each voice role. ONLY the roles
# listed under "voices" (female / male) and not switched off are ever offered to users. Everything
# else that sits in the voices folder (old versions, experiments, "fallback_male", backups) is
# never exposed by the API.

@dataclass(frozen=True)
class VoiceEntry:
    audio: str      # reference clip file name
    text: str       # file holding the exact words spoken in that clip
    enabled: bool = True


class VoiceManifestError(ValueError):
    pass


def load_voice_manifest(path: str | Path) -> dict[Voice, VoiceEntry]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    raw = data.get("voices") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        raise VoiceManifestError("the manifest has no 'voices' section")
    entries: dict[Voice, VoiceEntry] = {}
    for key, entry in raw.items():
        try:
            voice = Voice(key)
        except ValueError:
            continue    # unknown roles are never offered
        if not isinstance(entry, dict) or "audio" not in entry or "text" not in entry:
            raise VoiceManifestError(f"voice '{key}' needs both 'audio' and 'text'")
        entries[voice] = VoiceEntry(entry["audio"], entry["text"], bool(entry.get("enabled", True)))
    return entries


def published_voices(entries: dict[Voice, VoiceEntry]) -> tuple[Voice, ...]:
    return tuple(v for v in ALL_VOICES if v in entries and entries[v].enabled)


def missing_files(entries: dict[Voice, VoiceEntry], base_dir: str | Path) -> list[str]:
    """Reference files a published voice needs that are not in base_dir."""
    base = Path(base_dir)
    return [name for v in published_voices(entries) for name in (entries[v].audio, entries[v].text)
            if not (base / name).exists()]
