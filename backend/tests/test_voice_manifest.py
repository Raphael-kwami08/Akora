import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from app.config import Settings
from app.core.languages import Language
from app.core.voices import (Voice, VoiceManifestError, load_voice_manifest, missing_files,
                             published_voices)
from app.wiring import build_pipeline, offered_voices

TW = Language.TWI


def write(directory, data):
    path = Path(directory) / "voices.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


COLAB_STYLE = {   # the shape of the manifest the Colab packaging cell writes
    "voices": {"female": {"audio": "female.wav", "text": "female.txt"},
               "male": {"audio": "male_twi.wav", "text": "male_twi.txt"}},
    "fallback_male": {"audio": "male_old.wav", "text": "male_old.txt"},
    "generation": {"seed": 1},
}


class ManifestTests(unittest.TestCase):
    def test_colab_manifest_publishes_female_and_male_only(self):
        with tempfile.TemporaryDirectory() as d:
            entries = load_voice_manifest(write(d, COLAB_STYLE))
        self.assertEqual(published_voices(entries), (Voice.FEMALE, Voice.MALE))
        self.assertEqual(entries[Voice.MALE].audio, "male_twi.wav")

    def test_fallback_and_unknown_roles_are_never_offered(self):
        data = {"voices": {**COLAB_STYLE["voices"], "male_old": {"audio": "male_old.wav", "text": "x.txt"},
                           "robot": {"audio": "r.wav", "text": "r.txt"}}}
        with tempfile.TemporaryDirectory() as d:
            entries = load_voice_manifest(write(d, data))
        self.assertEqual(set(entries), {Voice.FEMALE, Voice.MALE})
        self.assertEqual(published_voices(entries), (Voice.FEMALE, Voice.MALE))

    def test_a_voice_can_be_switched_off(self):
        data = {"voices": {"female": {"audio": "f.wav", "text": "f.txt"},
                           "male": {"audio": "m.wav", "text": "m.txt", "enabled": False}}}
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(published_voices(load_voice_manifest(write(d, data))), (Voice.FEMALE,))

    def test_bad_manifests_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(VoiceManifestError):
                load_voice_manifest(write(d, {"nothing": 1}))
            with self.assertRaises(VoiceManifestError):
                load_voice_manifest(write(d, {"voices": {"female": {"audio": "f.wav"}}}))
            (Path(d) / "voices.json").write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_voice_manifest(Path(d) / "voices.json")

    def test_missing_files_lists_what_a_published_voice_needs(self):
        with tempfile.TemporaryDirectory() as d:
            entries = load_voice_manifest(write(d, COLAB_STYLE))
            (Path(d) / "female.wav").write_bytes(b"x")
            self.assertEqual(sorted(missing_files(entries, d)), ["female.txt", "male_twi.txt", "male_twi.wav"])

    def test_the_shipped_manifest_is_valid(self):
        path = Path(__file__).resolve().parent.parent / "data" / "voices" / "voices.json"
        self.assertEqual(published_voices(load_voice_manifest(path)), (Voice.FEMALE, Voice.MALE))


class WiringTests(unittest.TestCase):
    def test_only_published_voices_reach_the_pipeline(self):
        data = {"voices": {"female": {"audio": "f.wav", "text": "f.txt"},
                           "male": {"audio": "m.wav", "text": "m.txt", "enabled": False}}}
        with tempfile.TemporaryDirectory() as d:
            settings = Settings(provider="mock", voices_manifest_path=str(write(d, data)))
            pipeline = build_pipeline(settings)
        self.assertEqual(pipeline.all_voices(), (Voice.FEMALE,))
        self.assertEqual(pipeline.voices_for(TW), (Voice.FEMALE,))
        pipeline.speak("Me ho yɛ", TW, Voice.FEMALE)
        from app.providers.base import UnsupportedVoice
        with self.assertRaises(UnsupportedVoice):
            pipeline.speak("Me ho yɛ", TW, Voice.MALE)

    def test_missing_manifest_falls_back_to_both_voices(self):
        settings = Settings(provider="mock", voices_manifest_path="/nonexistent/voices.json")
        self.assertEqual(offered_voices(settings), (Voice.FEMALE, Voice.MALE))

    def test_a_manifest_that_publishes_nothing_is_an_error(self):
        data = {"voices": {"female": {"audio": "f.wav", "text": "f.txt", "enabled": False}}}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                offered_voices(Settings(provider="mock", voices_manifest_path=str(write(d, data))))

    def test_khaya_provider_also_gets_the_published_list(self):
        data = {"voices": {"female": {"audio": "f.wav", "text": "f.txt"}}}
        with tempfile.TemporaryDirectory() as d:
            with unittest.mock.patch.dict(os.environ, {"KHAYA_API_KEY": "k"}):
                p = build_pipeline(Settings(provider="khaya", voices_manifest_path=str(write(d, data))),
                                   client_factory=lambda key: object())
        self.assertEqual(p.all_voices(), (Voice.FEMALE,))


if __name__ == "__main__":
    unittest.main()
