import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from .config import Settings
from .core.decision import decide
from .core.detection import LanguageDetector
from .core.languages import GHANAIAN, Language, display_name
from .core.limits import RateLimitExceeded, TextValidationError, UsageLimiter, validate_text
from .core.voices import DEFAULT_VOICE, VOICE_INFO, Voice
from .providers.base import ProviderError, UnsupportedLanguage
from .services import Pipeline
from .wiring import build_detector, build_pipeline

log = logging.getLogger("ghana_speech")


class DetectRequest(BaseModel):
    text: str
    selected_language: Language


class OptionOut(BaseModel):
    type: str
    language: Language | None
    label: str


class DetectResponse(BaseModel):
    action: str
    detected_language: Language | None
    confidence: float
    message: str
    options: list[OptionOut]


class TranslateRequest(BaseModel):
    text: str
    source_language: Language
    target_language: Language


class TranslateResponse(BaseModel):
    translated_text: str


class SpeakRequest(BaseModel):
    text: str
    language: Language
    voice: Voice = DEFAULT_VOICE


def create_app(settings: Settings | None = None, pipeline: Pipeline | None = None,
               detector: LanguageDetector | None = None, limiter: UsageLimiter | None = None) -> FastAPI:
    settings = settings or Settings()
    pipeline = pipeline or build_pipeline(settings)
    detector = detector or build_detector(settings)
    limiter = limiter or UsageLimiter(settings.rate_per_minute, 60, settings.daily_limit)

    app = FastAPI(title="Akora API", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(TextValidationError)
    async def _bad_text(_: Request, exc: TextValidationError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(RateLimitExceeded)
    async def _limited(_: Request, exc: RateLimitExceeded):
        return JSONResponse({"detail": str(exc)}, status_code=429,
                            headers={"Retry-After": str(exc.retry_after)})

    @app.exception_handler(UnsupportedLanguage)
    async def _unsupported(_: Request, exc: UnsupportedLanguage):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(ProviderError)
    async def _provider(_: Request, exc: ProviderError):
        log.error("provider failure: %s", exc)
        return JSONResponse({"detail": "The speech service is temporarily unavailable. Please try again."},
                            status_code=502)

    def client_key(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    index_file = Path(settings.frontend_dir) / "index.html"
    if index_file.is_file():
        @app.get("/", include_in_schema=False)
        def index():
            # no-cache so a changed page shows up without a hard refresh
            return FileResponse(index_file, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/features")
    def features():
        return {"provider": settings.provider, "demo": settings.provider == "mock",
                "dialogue": {"enabled": settings.dialogue_enabled, "languages": ["tw", "gaa"]}}

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/languages")
    def languages():
        return {"languages": [{"code": l.value, "name": display_name(l)} for l in GHANAIAN],
                "max_text_length": settings.max_text_length}

    @app.get("/api/voices")
    def voices(language: Language | None = None):
        available = pipeline.voices_for(language) if language else pipeline.all_voices()
        return {"default": DEFAULT_VOICE.value,
                "voices": [{"id": v.value, "label": VOICE_INFO[v].label, "description": VOICE_INFO[v].description}
                           for v in available]}

    @app.post("/api/detect", response_model=DetectResponse)
    def detect(req: DetectRequest):
        if req.selected_language not in GHANAIAN:
            raise UnsupportedLanguage("Choose Twi, Ewe or Ga as the output language.")
        text = validate_text(req.text, settings.max_text_length)
        decision = decide(req.selected_language, detector.detect(text), text)
        return DetectResponse(
            action=decision.action.value, detected_language=decision.detected,
            confidence=round(decision.confidence, 3), message=decision.message,
            options=[OptionOut(type=o.type, language=o.language, label=o.label) for o in decision.options],
        )

    @app.post("/api/translate", response_model=TranslateResponse)
    def translate(req: TranslateRequest, request: Request):
        text = validate_text(req.text, settings.max_text_length)
        limiter.check(client_key(request))
        return TranslateResponse(translated_text=pipeline.translate(text, req.source_language, req.target_language))

    @app.post("/api/speak")
    def speak(req: SpeakRequest, request: Request):
        text = validate_text(req.text, settings.max_text_length)
        limiter.check(client_key(request))
        audio = pipeline.speak(text, req.language, req.voice)
        ext = "mp3" if audio.media_type == "audio/mpeg" else "wav"
        return Response(audio.data, media_type=audio.media_type,
                        headers={"Content-Disposition": f'attachment; filename="speech-{req.language.value}-{req.voice.value}.{ext}"'})

    return app


app = create_app()
