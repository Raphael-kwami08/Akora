import io
import unittest
import wave

from app.core.decision import Action, decide
from app.core.detection import Candidate, DetectionResult, HeuristicDetector
from app.core.languages import Language
from app.core.limits import RateLimitExceeded, TextValidationError, UsageLimiter, validate_text
from app.core.voices import ALL_VOICES, DEFAULT_VOICE, Voice
from app.providers.base import UnsupportedLanguage, UnsupportedVoice
from app.providers.mock import MockSynthesizer, MockTranslator
from app.services import Pipeline

TW, EE, GA, EN = Language.TWI, Language.EWE, Language.GA, Language.ENGLISH


def result(*pairs):
    return DetectionResult(tuple(Candidate(lang, score) for lang, score in pairs))


class DecisionTests(unittest.TestCase):
    def test_match_speaks_directly(self):
        d = decide(EE, result((EE, 0.9), (TW, 0.05)), "nye ŋkɔe nye Kofi")
        self.assertEqual(d.action, Action.SPEAK)

    def test_match_with_weak_evidence_still_speaks(self):
        d = decide(EE, result((EE, 0.4), (TW, 0.1)), "ŋdi nyuie o")
        self.assertEqual(d.action, Action.SPEAK)

    def test_match_with_no_evidence_asks(self):
        d = decide(EE, result((EE, 0.1), (TW, 0.05)), "some words here")
        self.assertEqual(d.action, Action.CONFIRM_LANGUAGE)

    def test_twi_typed_ewe_selected_prompts_mismatch(self):
        d = decide(EE, result((TW, 0.9), (EE, 0.05)), "ɛte sɛn na wo ho te sɛn")
        self.assertEqual(d.action, Action.MISMATCH_PROMPT)
        self.assertEqual(d.detected, TW)
        self.assertEqual([o.type for o in d.options], ["switch_language", "translate_to_selected"])
        self.assertEqual(d.options[0].language, TW)
        self.assertEqual(d.options[1].language, EE)
        self.assertIn("Twi", d.message)
        self.assertIn("Ewe", d.message)

    def test_english_translates_first(self):
        d = decide(GA, result((EN, 0.95), (GA, 0.01)), "how are you my friend")
        self.assertEqual(d.action, Action.TRANSLATE_THEN_SPEAK)

    def test_mixed_language_asks(self):
        d = decide(EE, result((TW, 0.55), (EN, 0.5)), "good morning akwaaba everyone")
        self.assertEqual(d.action, Action.CONFIRM_LANGUAGE)
        self.assertIn("mix", d.message)

    def test_low_confidence_asks(self):
        d = decide(EE, result((TW, 0.5), (GA, 0.1)), "wo ho te sɛn ne ne")
        self.assertEqual(d.action, Action.CONFIRM_LANGUAGE)

    def test_short_text_uncertain_asks_but_certain_acts(self):
        self.assertEqual(decide(EE, result((EN, 0.8), (TW, 0.0)), "hello").action, Action.CONFIRM_LANGUAGE)
        self.assertEqual(decide(EE, result((EN, 0.95), (TW, 0.0)), "hello").action, Action.TRANSLATE_THEN_SPEAK)

    def test_selected_must_be_ghanaian(self):
        with self.assertRaises(ValueError):
            decide(EN, result((EN, 0.9), (TW, 0.0)), "hello")


class HeuristicDetectorTests(unittest.TestCase):
    det = HeuristicDetector()

    def test_english(self):
        self.assertEqual(self.det.detect("Hello how are you my friend").top.language, EN)

    def test_ewe_characters_and_words(self):
        self.assertEqual(self.det.detect("ŋdi nyuie, akpe ɖe wò ŋu").top.language, EE)

    def test_no_evidence_has_zero_confidence(self):
        r = self.det.detect("zzz qqq")
        self.assertEqual(r.confidence, 0.0)
        self.assertEqual(decide(TW, r, "zzz qqq xxx yyy").action, Action.CONFIRM_LANGUAGE)

    def test_scores_sorted(self):
        r = self.det.detect("medaase akwaaba")
        scores = [c.score for c in r.candidates]
        self.assertEqual(scores, sorted(scores, reverse=True))


class DetectorWordListTests(unittest.TestCase):
    def test_known_twi_words_count_as_twi_evidence(self):
        det = HeuristicDetector(twi_words={"ase", "ara", "meda", "wo"})
        r = det.detect("Meda wo ase pa ara")
        self.assertEqual(r.top.language, TW)
        self.assertEqual(decide(TW, r, "Meda wo ase pa ara").action, Action.SPEAK)

    def test_words_that_are_also_english_are_not_twi_evidence(self):
        det = HeuristicDetector(twi_words={"to", "so", "no", "the"})
        r = det.detect("Hello my friend please come to the shop")
        self.assertEqual(r.top.language, EN)

    def test_without_a_word_list_plain_twi_still_asks(self):
        r = HeuristicDetector().detect("Meda wo ase pa ara")
        self.assertEqual(decide(TW, r, "Meda wo ase pa ara").action, Action.CONFIRM_LANGUAGE)

    def test_shipped_word_list_recognises_the_test_sentences(self):
        from pathlib import Path
        from app.config import Settings
        from app.wiring import build_detector
        det = build_detector(Settings(native_words_path=str(Path(__file__).resolve().parent.parent / "data" / "twi_words.txt")))
        for text in ("Me ma wo akye", "Meda wo ase pa ara", "Me din de Kofi", "Ɛhe na gua no wɔ?"):
            self.assertEqual(decide(TW, det.detect(text), text).action, Action.SPEAK, text)
        self.assertEqual(decide(TW, det.detect("Good morning, how are you?"), "x").action, Action.TRANSLATE_THEN_SPEAK)


class LimitTests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(validate_text("  hi  ", 10), "hi")
        with self.assertRaises(TextValidationError):
            validate_text("   ", 10)
        with self.assertRaises(TextValidationError):
            validate_text("x" * 11, 10)

    def test_per_window_limit_and_recovery(self):
        now = [1000.0]
        lim = UsageLimiter(2, 60, 100, clock=lambda: now[0])
        lim.check("a"); lim.check("a")
        with self.assertRaises(RateLimitExceeded) as cm:
            lim.check("a")
        self.assertGreaterEqual(cm.exception.retry_after, 1)
        lim.check("b")                      # other clients unaffected
        now[0] += 61
        lim.check("a")                      # window has passed

    def test_daily_limit_resets_next_day(self):
        now = [0.0]
        lim = UsageLimiter(100, 60, 3, clock=lambda: now[0])
        for _ in range(3):
            lim.check("a")
        with self.assertRaises(RateLimitExceeded):
            lim.check("a")
        now[0] += 86400
        lim.check("a")


class RecordingTranslator(MockTranslator):
    def __init__(self):
        self.calls = []

    def translate(self, text, source, target):
        self.calls.append((source, target))
        return super().translate(text, source, target)


class ProviderTests(unittest.TestCase):
    def test_mock_audio_is_valid_wav(self):
        audio = MockSynthesizer().synthesize("Me ho yɛ", TW)
        self.assertEqual(audio.media_type, "audio/wav")
        with wave.open(io.BytesIO(audio.data)) as w:
            self.assertEqual(w.getnchannels(), 1)
            self.assertGreater(w.getnframes(), 0)

    def test_direct_pair_without_english_rejected_by_provider(self):
        with self.assertRaises(UnsupportedLanguage):
            MockTranslator().translate("x", TW, EE)

    def test_pipeline_pivots_through_english(self):
        t = RecordingTranslator()
        p = Pipeline(t, {TW: MockSynthesizer(), EE: MockSynthesizer()})
        p.translate("ɛte sɛn", TW, EE)
        self.assertEqual(t.calls, [(TW, EN), (EN, EE)])

    def test_pipeline_english_is_single_hop_and_same_language_is_noop(self):
        t = RecordingTranslator()
        p = Pipeline(t, {})
        p.translate("hello", EN, GA)
        self.assertEqual(t.calls, [(EN, GA)])
        self.assertEqual(p.translate("hello", GA, GA), "hello")

    def test_speak_rejects_english_and_unregistered(self):
        p = Pipeline(MockTranslator(), {TW: MockSynthesizer()})
        with self.assertRaises(UnsupportedLanguage):
            p.speak("hi", EN)
        with self.assertRaises(UnsupportedLanguage):
            p.speak("hi", GA)


class VoiceTests(unittest.TestCase):
    def test_default_voice_is_female_and_both_exist(self):
        self.assertEqual(DEFAULT_VOICE, Voice.FEMALE)
        self.assertEqual(ALL_VOICES, (Voice.FEMALE, Voice.MALE))

    def test_mock_voices_sound_different(self):
        synth = MockSynthesizer()
        female = synth.synthesize("Me ho yɛ", TW, Voice.FEMALE).data
        male = synth.synthesize("Me ho yɛ", TW, Voice.MALE).data
        self.assertNotEqual(female, male)
        self.assertEqual(synth.synthesize("Me ho yɛ", TW).data, female)   # default = female

    def test_pipeline_passes_the_voice_to_the_provider(self):
        seen = []

        class Spy(MockSynthesizer):
            def synthesize(self, text, language, voice=Voice.FEMALE):
                seen.append(voice)
                return super().synthesize(text, language, voice)

        p = Pipeline(MockTranslator(), {TW: Spy()})
        p.speak("Me ho yɛ", TW)
        p.speak("Me ho yɛ", TW, Voice.MALE)
        self.assertEqual(seen, [Voice.FEMALE, Voice.MALE])

    def test_voice_lists(self):
        p = Pipeline(MockTranslator(), {TW: MockSynthesizer(), GA: MockSynthesizer()})
        self.assertEqual(p.voices_for(TW), ALL_VOICES)
        self.assertEqual(p.voices_for(EE), ())               # no provider registered
        self.assertEqual(p.all_voices(), ALL_VOICES)

    def test_a_provider_with_one_voice_rejects_the_other(self):
        class FemaleOnly(MockSynthesizer):
            voices = (Voice.FEMALE,)

        p = Pipeline(MockTranslator(), {TW: FemaleOnly()})
        self.assertEqual(p.all_voices(), (Voice.FEMALE,))
        p.speak("Me ho yɛ", TW, Voice.FEMALE)
        with self.assertRaises(UnsupportedVoice):
            p.speak("Me ho yɛ", TW, Voice.MALE)
        self.assertTrue(issubclass(UnsupportedVoice, UnsupportedLanguage))   # same 400 handling in the API


if __name__ == "__main__":
    unittest.main()
