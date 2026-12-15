# Usage guide

This guide walks through yt-learn end to end, first in the browser UI and then with the API.
It assumes you have followed the [Quick start](../README.md#quick-start): dependencies
installed with `uv sync` and an LLM API key in `.env`.

The screenshots use a short example playlist ("Python Basics"); your own videos will look the
same with their own content.

## Start the app

Run the API in one terminal and the UI in another:

```bash
uv run uvicorn yt_learn.api:app --reload   # API on http://localhost:8000
uv run streamlit run ui/app.py             # UI on http://localhost:8501
```

The UI calls the API at `API_URL` (default `http://localhost:8000`). If the API is not
running, the UI shows `Cannot reach the API at ...` when you click a button.

## Single video in the UI

1. Paste a video URL, for example `https://youtu.be/<video id>` or
   `https://www.youtube.com/watch?v=<video id>`, and click **Load videos**. The video's title
   appears under **1 video**.
2. On the **Summary** tab, click **Generate summary**. You get an overview, key points, and
   sections. Each section starts with a timestamp link that opens the video at that moment.

![Single-video summary](images/video-summary.png)

The **Quiz**, **Flashcards**, and **Export** tabs work the same way as for a playlist,
described next.

## Playlist in the UI

### Load the playlist

Paste a playlist URL (`https://www.youtube.com/playlist?list=<playlist id>`) and click
**Load videos**. The UI lists every available video in playlist order; private and deleted
videos are skipped. A watch URL that also has a `list=` parameter loads the whole playlist.

### Summary

**Generate summary** on a playlist produces a course-level summary: an overview, the main
themes, a one-line description of each video, and a suggested order to watch them in.

![Playlist summary](images/playlist-summary.png)

### Quiz

**Generate quiz** creates five multiple-choice questions covering every video. Pick an answer
for each question and click **Check answers**: each question shows whether you were right,
the correct answer, and a short explanation, followed by your score. **Try again** clears your
answers so you can retake the same quiz.

![Quiz after checking answers](images/quiz.png)

### Flashcards

**Generate flashcards** creates question and answer cards. Click a card to flip it; the back
shows the answer and a timestamp link to the part of the video it comes from.

![Flashcards with one card flipped](images/flashcards.png)

### Export

On the **Export** tab, **Generate Markdown notes** and **Generate Anki deck** build the files,
then a **Download** button appears for each:

- The Markdown file holds the summaries, flashcards, and quiz (with answers and
  explanations) plus timestamp links, ready for a notes app.
- The `.apkg` deck imports into Anki with **File > Import**. Importing an updated deck for the
  same video or playlist updates the existing cards instead of adding duplicates.

![Export tab with both downloads ready](images/export.png)

Results stay on screen until you load another URL. Generated material is cached under
`DATA_DIR/llm/`, so generating the same thing again, or exporting after generating, does not
call the LLM a second time.

## Using the API

Everything the UI does goes through the API, so you can script the same flows with `curl`.
Interactive docs for every endpoint are at http://localhost:8000/docs.

### Single video

Check the service, resolve the video, and read its transcript:

```bash
curl http://localhost:8000/health
# {"status":"ok","version":"0.0.1"}

curl -X POST http://localhost:8000/videos/resolve \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ"}'
# {"videos":[{"video_id":"dQw4w9WgXcQ","title":"..."}]}

curl 'http://localhost:8000/videos/dQw4w9WgXcQ/transcript?lang=en'
# {"video_id":"dQw4w9WgXcQ","segments":[{"text":"...","start":0.0,"duration":1.5}, ...]}
```

Generate a summary, a quiz, and flashcards:

```bash
curl -X POST http://localhost:8000/summaries \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ"}'
# {"overview":"...","key_points":["..."],"sections":[{"title":"...","start":0.0}]}

curl -X POST http://localhost:8000/quizzes \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ", "count": 3, "difficulty": "easy"}'
# {"questions":[{"question":"...","options":["..."],"answer":0,"explanation":"..."}]}

curl -X POST http://localhost:8000/flashcards \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ", "count": 10}'
# [{"front":"...","back":"...","video_id":"dQw4w9WgXcQ","start":42.0}]
```

Download the exports (`-OJ` saves the file under the name the API gives it):

```bash
curl -OJ -X POST http://localhost:8000/exports/markdown \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ", "title": "My notes"}'
# saves my-notes.md

curl -OJ -X POST http://localhost:8000/exports/anki \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ", "title": "My notes"}'
# saves my-notes.apkg
```

### Playlist

The same endpoints take a playlist URL. Resolving lists every available video:

```bash
curl -X POST http://localhost:8000/videos/resolve \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/playlist?list=PL..."}'
# {"videos":[{"video_id":"...","title":"..."}, ...]}
```

`/summaries` returns a course-level summary instead of a single-video one:

```bash
curl -X POST http://localhost:8000/summaries \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/playlist?list=PL..."}'
# {"overview":"...","themes":["..."],
#  "videos":[{"video_id":"...","title":"...","one_liner":"..."}],
#  "learning_order":["..."]}
```

Quizzes and flashcards cover every video in the playlist, and each flashcard's `video_id`
says which video it comes from. Exports default to the title `Playlist <id>`:

```bash
curl -OJ -X POST http://localhost:8000/exports/markdown \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/playlist?list=PL...", "card_count": 20, "quiz_count": 10}'
# saves playlist-<id>.md
```

### Options and errors

| Field | Endpoints | Values |
| --- | --- | --- |
| `lang` | all generation and export endpoints | transcript language code, e.g. `de`; defaults to `TRANSCRIPT_LANGUAGES` |
| `count` | `/quizzes` | 1-50, default 5 |
| `count` | `/flashcards` | 1-100, default 10 |
| `difficulty` | `/quizzes`, `/exports/markdown` | `easy`, `medium` (default), `hard` |
| `title` | exports | file and deck title; defaults to the video title or `Playlist <id>` |
| `card_count` | exports | 1-100, default 10 |
| `quiz_count` | `/exports/markdown` | 1-50, default 5 |

| Status | Meaning |
| --- | --- |
| `404` | Video or playlist is private, deleted, or missing, or has no transcript in the requested language |
| `422` | Invalid URL or request body |
| `502` | The LLM returned an unusable reply |
| `503` | No API key configured for the selected LLM provider |
