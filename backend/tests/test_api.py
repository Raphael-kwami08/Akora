import importlib.util
import unittest

HAVE_FASTAPI = importlib.util.find_spec("fastapi") is not None and importlib.util.find_spec("httpx") is not None


@unittest.skipUnless(HAVE_FASTAPI, "fastapi/httpx not installed")
class ApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from app.config import Settings
        from app.core.limits import UsageLimiter
        from app.main import create_app

        settings = Settings(max_text_length=50)
        self.client = TestClient(create_app(settings, limiter=UsageLimiter(3, 60, 100)))

    def test_the_page_is_served_at_the_root(self):
        import tempfile
        from pathlib import Path
        from fastapi.testclient import TestClient
        from app.config import Settings
        from app.main import create_app
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "index.html").write_text("<!doctype html><title>Akora</title>", encoding="utf-8")
            client = TestClient(create_app(Settings(frontend_dir=d)))
            r = client.get("/")
            self.assertEqual(r.status_code, 200)
            self.assertIn("text/html", r.headers["content-type"])
            self.assertIn("Akora", r.text)
            self.assertEqual(r.headers["cache-control"], "no-cache")
        with tempfile.TemporaryDirectory() as empty:          # no page: the API still works, "/" simply is not served
            client = TestClient(create_app(Settings(frontend_dir=empty)))
            self.assertEqual(client.get("/").status_code, 404)
            self.assertEqual(client.get("/api/health").status_code, 200)

    def test_features_report_demo_mode_and_dialogue_off(self):
        data = self.client.get("/api/features").json()
        self.assertEqual(data["provider"], "mock")
        self.assertTrue(data["demo"])
        self.assertEqual(data["dialogue"], {"enabled": False, "languages": ["tw", "gaa"]})

    def test_dialogue_can_be_switched_on_for_development(self):
        from fastapi.testclient import TestClient
        from app.config import Settings
        from app.main import create_app
        data = TestClient(create_app(Settings(dialogue_enabled=True))).get("/api/features").json()
        self.assertTrue(data["dialogue"]["enabled"])

    def test_health_and_languages(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        codes = [l["code"] for l in self.client.get("/api/languages").json()["languages"]]
        self.assertEqual(codes, ["tw", "ee", "gaa"])

    def test_detect_english_suggests_translation(self):
        r = self.client.post("/api/detect", json={"text": "Hello how are you my friend", "selected_language": "ee"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["action"], "translate_then_speak")

    def test_detect_empty_and_too_long(self):
        for text in ("   ", "x" * 51):
            r = self.client.post("/api/detect", json={"text": text, "selected_language": "tw"})
            self.assertEqual(r.status_code, 422)

    def test_detect_rejects_english_as_output(self):
        r = self.client.post("/api/detect", json={"text": "hello", "selected_language": "en"})
        self.assertEqual(r.status_code, 400)

    def test_translate_pivots_between_ghanaian_languages(self):
        r = self.client.post("/api/translate", json={
            "text": "ɛte sɛn", "source_language": "tw", "target_language": "ee"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Ewe", r.json()["translated_text"])

    def test_speak_returns_audio(self):
        r = self.client.post("/api/speak", json={"text": "Me ho yɛ", "language": "tw"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "audio/wav")
        self.assertTrue(r.content.startswith(b"RIFF"))

    def test_voices_listing(self):
        data = self.client.get("/api/voices").json()
        self.assertEqual(data["default"], "female")
        self.assertEqual([v["id"] for v in data["voices"]], ["female", "male"])
        self.assertEqual(self.client.get("/api/voices", params={"language": "tw"}).json()["voices"], data["voices"])

    def test_speak_voice_choice(self):
        base = {"text": "Me ho yɛ", "language": "tw"}
        default = self.client.post("/api/speak", json=base)
        female = self.client.post("/api/speak", json={**base, "voice": "female"})
        male = self.client.post("/api/speak", json={**base, "voice": "male"})
        self.assertEqual(default.content, female.content)           # female is the default
        self.assertNotEqual(female.content, male.content)           # the mock gives each voice its own tone
        self.assertIn("speech-tw-male.wav", male.headers["content-disposition"])

    def test_only_published_voices_are_listed_and_usable(self):
        import json
        import tempfile
        from fastapi.testclient import TestClient
        from app.config import Settings
        from app.main import create_app
        data = {"voices": {"female": {"audio": "f.wav", "text": "f.txt"},
                           "male": {"audio": "m.wav", "text": "m.txt", "enabled": False}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(data, f)
        client = TestClient(create_app(Settings(voices_manifest_path=f.name)))
        self.assertEqual([v["id"] for v in client.get("/api/voices").json()["voices"]], ["female"])
        r = client.post("/api/speak", json={"text": "Me ho yɛ", "language": "tw", "voice": "male"})
        self.assertEqual(r.status_code, 400)

    def test_speak_unknown_voice_rejected(self):
        r = self.client.post("/api/speak", json={"text": "Me ho yɛ", "language": "tw", "voice": "robot"})
        self.assertEqual(r.status_code, 422)

    def test_speak_english_rejected(self):
        r = self.client.post("/api/speak", json={"text": "hello", "language": "en"})
        self.assertEqual(r.status_code, 400)

    def test_rate_limit(self):
        body = {"text": "Me ho yɛ", "language": "tw"}
        codes = [self.client.post("/api/speak", json=body).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])


if __name__ == "__main__":
    unittest.main()
