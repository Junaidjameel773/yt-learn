<div align="center">

# yt-learn

**Turn YouTube videos and whole playlists into summaries, quizzes, flashcards, and study notes.**

[![CI](https://github.com/Junaidjameel773/yt-learn/actions/workflows/ci.yml/badge.svg)](https://github.com/Junaidjameel773/yt-learn/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/Junaidjameel773/yt-learn)](https://github.com/Junaidjameel773/yt-learn/releases)

<img src="docs/images/playlist-summary.png" alt="yt-learn UI showing a course summary of a three-video playlist" width="480">

</div>

## Overview

yt-learn is a learning assistant for YouTube. Point it at a video or a full playlist and it
fetches the transcripts, summarizes them with an LLM (Google Gemini or OpenAI), and generates
study material: quizzes, flashcards, and structured notes you can export to Markdown or import
into Anki.

It ships as a FastAPI backend with a Streamlit UI on top, so you can use it from the browser
or call the API directly from your own scripts.

## Features

| Feature | Description | Status |
| --- | --- | --- |
| Video and playlist input | Accept a video or playlist URL and resolve all video IDs | Available |
| Transcript fetching | Download and cache transcripts, with language selection | Available |
| Video summaries | Concise summary and key points per video | Available |
| Playlist summaries | Combined course-level summary across a whole playlist | Available |
| Quiz generation | Multiple-choice questions with answers and explanations | Available |
| Flashcards | Question/answer cards with source video and timestamp, duplicates removed | Available |
| Markdown export | Notes, summaries, flashcards, and quizzes as one Markdown file with timestamp links | Available |
| Anki export | Flashcards as an importable `.apkg` deck; re-imports update instead of duplicating | Available |
| Pluggable LLM providers | Switch between Gemini and OpenAI via configuration | Available |
| Streamlit UI | Browser UI: URL input, video list, summary, interactive quiz, flashcards, and Markdown/Anki downloads | Available |

## Architecture

```mermaid
flowchart LR
    UI[Streamlit UI] -->|HTTP| API[FastAPI backend]
    CLI[Scripts / curl] -->|HTTP| API
    API --> YT[YouTube resolver<br/>videos and playlists]
    API --> TR[Transcript fetcher]
    TR --> Cache[(Local cache<br/>DATA_DIR)]
    API --> LLM{LLM provider}
    LLM --> Gemini[Google Gemini]
    LLM --> OpenAI[OpenAI]
    API --> GEN[Generators<br/>summary, quiz, flashcards]
    GEN --> EXP[Exporters]
    EXP --> MD[Markdown]
    EXP --> ANKI[Anki .apkg]
```

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Junaidjameel773/yt-learn.git
cd yt-learn
uv sync
cp .env.example .env   # add your API key
uv run uvicorn yt_learn.api:app --reload
```

Then open http://localhost:8000/health or the interactive docs at http://localhost:8000/docs.

To use the browser UI, keep the API running and start Streamlit in a second terminal:

```bash
uv run streamlit run ui/app.py
```

Paste a video or playlist URL and click **Load videos** to list its videos. Then use the
**Summary**, **Quiz**, and **Flashcards** tabs to generate study material: answer the quiz and
click **Check answers** to see your score, and click a flashcard to flip it. The **Export**
tab generates the Markdown notes and Anki deck and offers each as a download. Results stay
until you load another URL. The UI talks to the API at `API_URL` (default
`http://localhost:8000`).

See the [usage guide](docs/usage.md) for a walkthrough of the UI and API with screenshots.

### Docker

With Docker installed, one command runs the API and the UI together:

```bash
cp .env.example .env   # add your API key
docker compose up --build
```

The API is on http://localhost:8000 and the UI on http://localhost:8501. Both containers
read `.env`; cached transcripts, LLM results, and exports persist in the `data` volume
(`docker compose down -v` removes it). Compose sets `DATA_DIR` to that volume and points the
UI's `API_URL` at the `api` container, so those two values in `.env` are ignored in Docker.

## Configuration

All settings are read from environment variables (or a `.env` file).

| Variable | Description | Default |
| --- | --- | --- |
| `LLM_PROVIDER` | LLM backend to use: `gemini` or `openai` | `gemini` |
| `GEMINI_API_KEY` | Google Gemini API key | (empty) |
| `OPENAI_API_KEY` | OpenAI API key | (empty) |
| `LLM_MODEL` | Optional model override for the selected provider | provider default |
| `DATA_DIR` | Directory for cached transcripts, cached LLM results, and exports | `./data` |
| `TRANSCRIPT_LANGUAGES` | Preferred transcript languages as a JSON list, tried in order | `["en"]` |
| `CHUNK_CHARS` | Max characters per transcript chunk sent to the LLM | `12000` |
| `API_URL` | Base URL the Streamlit UI uses to reach the API | `http://localhost:8000` |

Generated summaries, quizzes, and flashcards are cached under `DATA_DIR/llm/`, keyed by the
input, provider, model, and options, so repeating a request does not call the LLM again.
Delete that folder to force regeneration.

## API

| Method | Path | Description | Status |
| --- | --- | --- | --- |
| `GET` | `/health` | Service health and version | Available |
| `POST` | `/videos/resolve` | Resolve a video or playlist URL to video IDs | Available |
| `GET` | `/videos/{video_id}/transcript` | Fetch the transcript for a video (optional `?lang=`) | Available |
| `POST` | `/summaries` | Summarize a video or playlist | Available |
| `POST` | `/quizzes` | Generate a quiz for a video or playlist | Available |
| `POST` | `/flashcards` | Generate flashcards for a video or playlist | Available |
| `POST` | `/exports/markdown` | Download notes as a Markdown file | Available |
| `POST` | `/exports/anki` | Download flashcards as an Anki `.apkg` deck | Available |

Example:

```bash
curl http://localhost:8000/health
# {"status":"ok","version":"0.4.0"}

curl -X POST http://localhost:8000/videos/resolve \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/playlist?list=PL..."}'
# {"videos":[{"video_id":"...","title":"..."}, ...]}
```

```bash
curl 'http://localhost:8000/videos/dQw4w9WgXcQ/transcript?lang=en'
# {"video_id":"dQw4w9WgXcQ","segments":[{"text":"...","start":0.0,"duration":1.5}, ...]}
```

Videos without a transcript in the requested language return `404`.

A URL with both a video and a `list=` parameter resolves the whole playlist. Invalid URLs
return `422`; private, deleted, or missing videos and playlists return `404`.

The generation endpoints take a video or playlist URL and an optional transcript `lang`:

```bash
curl -X POST http://localhost:8000/summaries \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ"}'
# {"overview":"...","key_points":["..."],"sections":[{"title":"...","start":0.0}]}

curl -X POST http://localhost:8000/quizzes \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/playlist?list=PL...", "count": 5, "difficulty": "hard"}'
# {"questions":[{"question":"...","options":["..."],"answer":0,"explanation":"..."}]}

curl -X POST http://localhost:8000/flashcards \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ", "count": 10}'
# [{"front":"...","back":"...","video_id":"dQw4w9WgXcQ","start":42.0}]
```

A playlist URL to `/summaries` returns a course-level summary (`overview`, `themes`, one
`videos` entry per video, and a suggested `learning_order` of video IDs). Quizzes accept
`count` 1-50 (default 5) and `difficulty` `easy`, `medium` (default), or `hard`; flashcards
accept `count` 1-100 (default 10).

Every error reply has the same JSON shape, a machine-readable `code` and a readable `detail`:

```json
{"code": "transcript_unavailable", "detail": "No transcript available for video dQw4w9WgXcQ: NoTranscriptFound"}
```

| Status | `code` | When |
| --- | --- | --- |
| `404` | `video_unavailable` | Video or playlist is private, deleted, or missing |
| `404` | `transcript_unavailable` | No transcript in the requested language |
| `422` | `invalid_request` | Invalid URL, empty transcript or playlist, or invalid request body |
| `429` | `rate_limited` | The LLM provider is still rate-limiting after 4 retries (1, 2, 4, 8 s backoff) |
| `502` | `llm_error` | The LLM provider failed or returned an unusable reply |
| `503` | `llm_not_configured` | No API key for the selected LLM provider |

The export endpoints take the same `url` and `lang`, plus an optional `title`, `card_count`
(default 10), and for Markdown `quiz_count` (default 5) and `difficulty`. They return a file
download (`text/markdown` or `application/apkg`) named after the title, which defaults to the
video title or `Playlist <id>`. Generated material comes from the LLM cache, so exporting with
the same options as earlier generation calls does not call the LLM again.

```bash
curl -OJ -X POST http://localhost:8000/exports/markdown \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ", "title": "My notes"}'
# saves my-notes.md

curl -OJ -X POST http://localhost:8000/exports/anki \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/playlist?list=PL..."}'
# saves playlist-<id>.apkg
```

## Development

```bash
uv sync                      # install dependencies
uv run pytest                # run tests
uv run pytest --cov=yt_learn # run tests with coverage (CI fails below 80%)
uv run ruff check .          # lint
uv run ruff format .         # format
uv run ruff format --check . # verify formatting (as in CI)
uvx pre-commit install       # run ruff on every commit (see .pre-commit-config.yaml)
uv run uvicorn yt_learn.api:app --reload  # run the API locally
uv run streamlit run ui/app.py            # run the UI locally
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the pull request rules.

### Releasing

The version lives only in `pyproject.toml` (`/health` reads it from the installed package).
To release, bump it (`uv version 0.4.0`), merge that change, then push a matching tag:

```bash
git tag v0.4.0 && git push origin v0.4.0
```

The release workflow checks that the tag matches the `pyproject.toml` version, builds the
wheel and sdist, and publishes a GitHub release with notes generated from merged PRs.

## Roadmap

### v0.1 - Core

URL parsing, playlist resolution, transcript fetching and caching, settings, and API endpoints for the raw data.

### v0.2 - AI generation

LLM provider abstraction (Gemini and OpenAI), video and playlist summaries, quizzes, and flashcards.

### v0.3 - Export and UI

Markdown and Anki export, and a Streamlit UI covering the full workflow.

### v0.4 - Ship-ready

Error handling, Docker image, release workflow, and complete documentation.

See the [milestones](https://github.com/Junaidjameel773/yt-learn/milestones) for the detailed issue list.

## License

Released under the [MIT License](LICENSE).
