import io
import os
import struct
import unittest
import wave
from types import SimpleNamespace
from unittest import mock

from app.config import Settings
from app.core.audio import AudioError, Pcm, join, parse_wav, wav_info, write_wav
from app.core.languages import Language
from app.core.voices import Voice
from app.wiring import build_pipeline
from app.providers.base import ProviderError, UnsupportedLanguage
from app.providers.khaya import KhayaSynthesizer, KhayaTranslator, split_for_api

TW, EN, EE, GA = Language.TWI, Language.ENGLISH, Language.EWE, Language.GA


def pcm16_wav(frames: int, rate: int = 16000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x10\x00" * frames * channels)
    return buf.getvalue()


def float32_wav(samples: list[float], rate: int = 24000) -> bytes:
    data = struct.pack(f"<{len(samples)}f", *samples)
    fmt = struct.pack("<HHIIHH", 3, 1, rate, rate * 4, 4, 32)
    body = b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


class FakeClient:
    """Stands in for khaya.KhayaClient. Records every call."""

    def __init__(self, wav_for=None, fail_on=None):
        self.calls = []
        self.translations = []
        self.wav_for = wav_for or (lambda text, code: pcm16_wav(100))
        self.fail_on = fail_on

    def synthesize(self, text, code, speaker=None):
        self.calls.append((text, code, speaker))
        if self.fail_on and self.fail_on(text, code):
            raise RuntimeError("boom")
        return SimpleNamespace(audio=self.wav_for(text, code))

    def translate(self, text, pair):
        self.translations.append((text, pair))
        return SimpleNamespace(text=f"<{pair}> {text}")


class AudioTests(unittest.TestCase):
    def test_pcm16_roundtrip(self):
        pcm = parse_wav(pcm16_wav(160))
        self.assertEqual((pcm.rate, pcm.channels, len(pcm.data)), (16000, 1, 320))
        again = parse_wav(write_wav(pcm))
        self.assertEqual(again.data, pcm.data)

    def test_float32_is_converted(self):
        pcm = parse_wav(float32_wav([0.0, 0.5, -0.5, 1.5]))   # 1.5 must clip, not wrap
        values = struct.unpack("<4h", pcm.data)
        self.assertEqual(values[0], 0)
        self.assertAlmostEqual(values[1], 16383, delta=2)
        self.assertAlmostEqual(values[2], -16383, delta=2)
        self.assertEqual(values[3], 32767)
        self.assertEqual(pcm.rate, 24000)

    def test_streamed_header_with_unknown_size_is_read(self):
        wav = bytearray(pcm16_wav(100))
        i = wav.index(b"data")
        wav[i + 4:i + 8] = struct.pack("<I", 0xFFFFFFFF)
        self.assertEqual(len(parse_wav(bytes(wav)).data), 200)

    def test_wav_info_describes_and_never_raises(self):
        self.assertIn("rate", wav_info(pcm16_wav(10)))
        self.assertIn("not RIFF", wav_info(b"ID3 junk"))
        self.assertIn("unreadable", wav_info(None))

    def test_rejects_non_wav(self):
        with self.assertRaises(AudioError):
            parse_wav(b"ID3\x04not a wav file at all")

    def test_join_adds_gaps_and_checks_rate(self):
        a, b = parse_wav(pcm16_wav(100)), parse_wav(pcm16_wav(50))
        joined = join([a, b], gap_ms=100)           # 100 ms at 16 kHz = 1600 frames
        self.assertEqual(len(joined.data), (100 + 1600 + 50) * 2)
        with self.assertRaises(AudioError):
            join([a, Pcm(8000, 1, b"\x00\x00")])


class SplitTests(unittest.TestCase):
    def test_sentences_and_long_text(self):
        self.assertEqual(split_for_api("One. Two! Three?", 50), ["One.", "Two!", "Three?"])
        parts = split_for_api("word " * 30, 40)
        self.assertTrue(all(len(p) <= 40 for p in parts))
        self.assertEqual(" ".join(parts).split(), ["word"] * 30)


class SynthesizerTests(unittest.TestCase):
    def make(self, **kw):
        client = FakeClient(**kw)
        return client, KhayaSynthesizer(client, speaker="female")

    def test_mixed_sentence_routes_each_part_to_the_right_voice(self):
        client, synth = self.make()
        audio = synth.synthesize("Me de wu phone frɛ me wɔ 0551278112", TW)
        self.assertEqual(client.calls, [
            ("Me de wu", "twi", "female"),
            ("phone", "pcm", "female"),
            ("frɛ me wɔ", "twi", "female"),
            ("zero five five, one two seven, eight one one two", "pcm", "female"),
        ])
        self.assertEqual(audio.media_type, "audio/wav")
        with wave.open(io.BytesIO(audio.data)) as w:   # 4 pieces of 100 frames + 3 gaps of 1280
            self.assertEqual(w.getnframes(), 4 * 100 + 3 * 1280)

    def test_plain_twi_uses_only_the_twi_voice(self):
        client, synth = self.make()
        synth.synthesize("Me ma wo akye", TW)
        self.assertEqual(client.calls, [("Me ma wo akye", "twi", "female")])

    def test_other_languages_use_their_own_codes(self):
        client, synth = self.make()
        synth.synthesize("akpe ŋdi", EE)
        synth.synthesize("mi ni bo", GA)
        self.assertEqual([c[1] for c in client.calls], ["ewe", "gaa"])

    def test_debug_mode_saves_each_piece(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            client = FakeClient()
            KhayaSynthesizer(client, debug_dir=d).synthesize("Me de wu phone frɛ me wɔ 0551278112", TW)
            run = next(Path(d).iterdir())
            names = sorted(p.name for p in run.iterdir())
            self.assertEqual(names, ["01_twi.wav", "02_pcm.wav", "03_twi.wav", "04_pcm.wav", "index.txt", "joined.wav"])
            index = (run / "index.txt").read_text(encoding="utf-8")
            self.assertIn("code=pcm text='phone'", index)
            self.assertIn("rate", index)

    def test_voice_chooses_the_khaya_speaker(self):
        client = FakeClient()
        synth = KhayaSynthesizer(client)
        synth.synthesize("Me ma wo akye", TW)                    # default voice
        synth.synthesize("Me ma wo akye", TW, Voice.FEMALE)
        synth.synthesize("Me ma wo akye", TW, Voice.MALE)
        self.assertEqual([c[2] for c in client.calls], ["female", "female", "male_low"])

    def test_speaker_names_are_configurable(self):
        client = FakeClient()
        KhayaSynthesizer(client, speaker="f1", male_speaker="m1").synthesize("Me ma wo akye", TW, Voice.MALE)
        self.assertEqual(client.calls[0][2], "m1")

    def test_akuapem_code_is_configurable(self):
        client = FakeClient()
        KhayaSynthesizer(client, twi_code="atw").synthesize("Me ma wo akye", TW)
        self.assertEqual(client.calls[0][1], "atw")

    def test_long_text_is_chunked(self):
        client = FakeClient()
        KhayaSynthesizer(client, max_chars=30).synthesize("Me ma wo akye. " * 6, TW)
        self.assertTrue(len(client.calls) >= 6)
        self.assertTrue(all(len(c[0]) <= 30 for c in client.calls))

    def test_punctuation_only_is_skipped_and_empty_raises(self):
        client, synth = self.make()
        with self.assertRaises(ProviderError):
            synth.synthesize("... ?!", TW)
        self.assertEqual(client.calls, [])

    def test_api_failure_becomes_provider_error_without_leaking_details(self):
        _, synth = self.make(fail_on=lambda text, code: code == "pcm")
        with self.assertRaises(ProviderError) as cm:
            synth.synthesize("Me de wu phone", TW)
        self.assertIn("RuntimeError", str(cm.exception))

    def test_non_wav_reply_becomes_provider_error(self):
        _, synth = self.make(wav_for=lambda t, c: b"ID3 not wav")
        with self.assertRaises(ProviderError):
            synth.synthesize("Me ma wo akye", TW)

    def test_mismatched_sample_rates_become_provider_error(self):
        wav = lambda text, code: pcm16_wav(100, rate=8000 if code == "pcm" else 16000)
        _, synth = self.make(wav_for=wav)
        with self.assertRaises(ProviderError):
            synth.synthesize("Me de wu phone", TW)

    def test_english_is_not_a_speech_language(self):
        _, synth = self.make()
        with self.assertRaises(UnsupportedLanguage):
            synth.synthesize("hello", EN)


class TranslatorTests(unittest.TestCase):
    def test_pair_codes(self):
        client = FakeClient()
        t = KhayaTranslator(client)
        self.assertEqual(t.translate("Good morning", EN, TW), "<en-tw> Good morning")
        self.assertEqual(client.translations, [("Good morning", "en-tw")])
        t.translate("x", GA, EN)
        self.assertEqual(client.translations[-1][1], "gaa-en")

    def test_direct_non_english_pair_rejected(self):
        with self.assertRaises(UnsupportedLanguage):
            KhayaTranslator(FakeClient()).translate("x", TW, EE)

    def test_empty_translation_is_an_error(self):
        client = FakeClient()
        client.translate = lambda text, pair: SimpleNamespace(text="")
        with self.assertRaises(ProviderError):
            KhayaTranslator(client).translate("hello", EN, TW)


class BuildPipelineTests(unittest.TestCase):
    def test_khaya_needs_a_key(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                build_pipeline(Settings(provider="khaya"), client_factory=lambda k: FakeClient())

    def test_khaya_pipeline_end_to_end_with_fake_client(self):
        with mock.patch.dict(os.environ, {"KHAYA_API_KEY": "k"}, clear=True):
            client = FakeClient()
            p = build_pipeline(Settings(provider="khaya"), client_factory=lambda k: client)
        self.assertEqual(p.translate("Hello", EN, TW), "<en-tw> Hello")
        self.assertEqual(p.translate("Me ma wo akye", TW, EE), "<en-ee> <tw-en> Me ma wo akye")  # via English
        p.speak("Me de wu phone", TW)
        self.assertEqual([c[1] for c in client.calls], ["twi", "pcm"])

    def test_unknown_provider_rejected(self):
        with self.assertRaises(RuntimeError):
            build_pipeline(Settings(provider="nope"))


if __name__ == "__main__":
    unittest.main()
