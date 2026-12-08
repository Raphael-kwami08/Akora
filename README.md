# Akora

Text to speech in Twi, Ewe and Ga, with English translation, language checking, and a male and a female voice.

## Layout

```
backend/    Python (FastAPI): the API, the language logic, voice providers, tests
frontend/   index.html (the whole website in one file) and test/ (checks of its behaviour)
```

## Run

```
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
uvicorn app.main:app --reload
```

Then open **http://localhost:8000**. The backend serves the website at that address. Opening `frontend/index.html`
directly from disk shows the design, but the tool cannot reach the server. API docs: http://localhost:8000/docs

Check the website's behaviour (needs Node 18 or newer, nothing to install):

```
node --test frontend/test/flow.test.mjs
```

Settings are environment variables: `MAX_TEXT_LENGTH` (500), `RATE_PER_MINUTE` (10), `DAILY_LIMIT` (50),
`PROVIDER` (`mock` or `khaya`), `AKORA_FRONTEND_DIR`, `AKORA_VOICES_MANIFEST`, `AKORA_NATIVE_WORDS`,
`AKORA_ENGLISH_WORDS`, `DIALOGUE_ENABLED` (off), `CORS_ORIGINS`.

## Which voice engine is used

`PROVIDER=mock` is the default: it returns a short test tone (higher for the female voice) and the page shows a
"Demo mode" notice. No real Twi, Ewe or Ga speech is produced. `PROVIDER=khaya` sends text to GhanaNLP's Khaya
service (see below). A self-hosted model is planned but not built into the app yet.

## The website (`frontend/index.html`)

One self-contained page: design, tool and behaviour. It asks `/api/features` (demo mode, Dialogue switch),
`/api/languages` (text limit) and `/api/voices` (only published voices are shown). On Generate it calls
`/api/detect`, then `/api/translate` (shown in an editable review box) and `/api/speak`; audio plays and downloads in
the page, and the last six clips are kept in the browser tab only. Rate limits, too-long text, a busy service and an
unreachable server each show a clear message. Dialogue Studio shows "coming soon"; `/api/features` reports it as
off (`DIALOGUE_ENABLED=true` flips the flag for development; nothing else is built yet).

## Voices

A voice is a role, `female` (default) or `male`, chosen with the `voice` field of `POST /api/speak`;
`GET /api/voices[?language=tw]` lists what is available. **Which voices are offered** is decided by
`backend/data/voices/voices.json`: only roles listed under `"voices"` and not switched off with `"enabled": false`
are ever offered. Other clips (old versions, candidates, `fallback_male`, backups) are never exposed. A missing
manifest offers both roles; a manifest that publishes none stops the server with a clear message. The reference clips
themselves are not in this project: they live in the Google Drive folder `akora_voices` and in the downloaded zip.

## Text front-end (`backend/app/core/normalize.py`)

Splits text into Twi/Ewe/Ga words, English words, names, numbers, phone numbers and money, and says how each is
spoken. A word's language never depends on capital letters: it is decided by known word lists, letters outside the
language's spelling (Twi has no c, j, q, v, x, z), spelling patterns such as ph/th/sh, an optional big English
dictionary and a Twi word list built from verified text (`python -m app.core.build_lexicon --help`). English first names
(Raphael, Mercy) are read as English; Ghanaian day names (Kofi, Kwami) as Twi. The word lists are seed lists a fluent
speaker must review.

## Run with the Khaya service (optional)

```
pip install -r requirements-khaya.txt
export KHAYA_API_KEY=your_key_here          # never commit or share it
export PROVIDER=khaya
uvicorn app.main:app --reload
```

Twi parts use Khaya's `twi` voice; English words, numbers and phone numbers use its `pcm` voice. Khaya's service
currently ignores the speaker option, so the male and female choices sound the same, and it is a paid, quota-limited
service whose terms for a public free app are unconfirmed. Set `KHAYA_DEBUG_DIR=/tmp/akora_debug` to save every audio
piece of each request with its WAV header details when diagnosing garbled audio.

## Status and limitations

- The backend is tested (116 tests; the 15 that need FastAPI run where FastAPI is installed). The website's logic is
  tested with a stand-in browser, not in a real browser: open it and try each flow.
- Language detection is still a placeholder (small word lists plus `backend/data/twi_words.txt`). Replace it with a
  real language-identification model before relying on it; until then unfamiliar Twi text may trigger the
  "confirm the language" question.
- Rate limits are in memory (one process).
- No model licence, price or quality claim in this project has been confirmed for production use. The model being
  evaluated for the real voice shows a non-commercial licence.
- Privacy wording on the website must be confirmed against the real hosting and logging before launch.
