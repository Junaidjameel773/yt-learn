<div align="center">

# yt-learn

**Turn YouTube videos and whole playlists into summaries, quizzes, flashcards, and study notes.**

[![CI](https://github.com/Junaidjameel773/yt-learn/actions/workflows/ci.yml/badge.svg)](https://github.com/Junaidjameel773/yt-learn/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Status](https://img.shields.io/badge/status-active%20development-orange.svg)](#roadmap)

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
| Transcript fetching | Download and cache transcripts, with language selection | In progress |
| Video summaries | Concise summary and key points per video | In progress |
| Playlist summaries | Combined course-level summary across a whole playlist | In progress |
| Quiz generation | Multiple-choice questions with answers and explanations | In progress |
| Flashcards | Question/answer cards with source video and timestamp, duplicates removed | In progress |
| Markdown export | Notes, summaries, and quizzes as a Markdown file | Planned |
| Anki export | Flashcards as an importable `.apkg` deck | Planned |
| Pluggable LLM providers | Switch between Gemini and OpenAI via configuration | Available |
| Streamlit UI | Browser UI for the full workflow | Planned |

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
| `POST` | `/summaries` | Summarize a video or playlist | Planned |
| `POST` | `/quizzes` | Generate a quiz | Planned |
| `POST` | `/flashcards` | Generate flashcards | Planned |
| `POST` | `/exports/markdown` | Export notes as Markdown | Planned |
| `POST` | `/exports/anki` | Export flashcards as an Anki deck | Planned |

Example:

```bash
curl http://localhost:8000/health
# {"status":"ok","version":"0.0.1"}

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

## Development

```bash
uv sync                      # install dependencies
uv run pytest                # run tests
uv run pytest --cov=yt_learn # run tests with coverage (CI fails below 80%)
uv run ruff check .          # lint
uv run ruff format .         # format
uv run ruff format --check . # verify formatting (as in CI)
uv run uvicorn yt_learn.api:app --reload  # run the API locally
```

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
