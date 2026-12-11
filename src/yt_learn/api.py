import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path as FilePath

from fastapi import FastAPI, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field
from yt_dlp.utils import DownloadError

from yt_learn import __version__
from yt_learn.exports import to_anki, to_markdown
from yt_learn.flashcards import Flashcard, generate_flashcards
from yt_learn.llm import LLMConfigError, LLMError
from yt_learn.playlists import PlaylistVideo, VideoUnavailable, get_video_info, resolve_playlist
from yt_learn.quizzes import Difficulty, Quiz, generate_quiz
from yt_learn.summaries import PlaylistSummary, VideoSummary, summarize_playlist, summarize_video
from yt_learn.transcripts import Segment, TranscriptUnavailable, fetch_transcript
from yt_learn.urls import parse_youtube_url

app = FastAPI(title="yt-learn", version=__version__)


class ResolveRequest(BaseModel):
    url: str


class Video(BaseModel):
    video_id: str
    title: str


class ResolveResponse(BaseModel):
    videos: list[Video]


class TranscriptResponse(BaseModel):
    video_id: str
    segments: list[Segment]


class GenerateRequest(BaseModel):
    url: str  # video or playlist URL
    lang: str | None = Field(default=None, min_length=1)  # overrides TRANSCRIPT_LANGUAGES


class QuizRequest(GenerateRequest):
    count: int = Field(default=5, ge=1, le=50)
    difficulty: Difficulty = "medium"


class FlashcardRequest(GenerateRequest):
    count: int = Field(default=10, ge=1, le=100)


class ExportRequest(GenerateRequest):
    title: str | None = Field(default=None, min_length=1)  # defaults to the video title
    card_count: int = Field(default=10, ge=1, le=100)
    quiz_count: int = Field(default=5, ge=1, le=50)  # Markdown only
    difficulty: Difficulty = "medium"  # Markdown only


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/videos/resolve")
def resolve_videos(request: ResolveRequest) -> ResolveResponse:
    """Resolve a video or playlist URL to its videos. A `list=` parameter wins over a video."""
    try:
        ref = parse_youtube_url(request.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        if ref.playlist_id:
            found = resolve_playlist(ref.playlist_id)
        else:
            found = [get_video_info(ref.video_id)]
    except (VideoUnavailable, DownloadError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ResolveResponse(videos=[Video(video_id=v.video_id, title=v.title) for v in found])


@app.get("/videos/{video_id}/transcript")
def get_transcript(
    video_id: str = Path(pattern=r"^[A-Za-z0-9_-]{11}$"),
    lang: str | None = Query(default=None, min_length=1),
) -> TranscriptResponse:
    """Return the cached or freshly fetched transcript. `lang` overrides the default languages."""
    try:
        segments = fetch_transcript(video_id, [lang] if lang else None)
    except TranscriptUnavailable as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return TranscriptResponse(video_id=video_id, segments=segments)


@contextmanager
def _generation_errors() -> Iterator[None]:
    """Turn URL, YouTube, transcript, and LLM failures into HTTP errors."""
    try:
        yield
    except LLMConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (VideoUnavailable, DownloadError, TranscriptUnavailable) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:  # invalid URL, empty transcript, or empty playlist
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _video_summaries(
    request: GenerateRequest,
) -> tuple[list[PlaylistVideo] | None, list[tuple[str, VideoSummary]]]:
    """Summarize every video behind the request URL.

    Returns the playlist (None for a single-video URL) and (video ID, summary) pairs in
    playlist order.
    """
    ref = parse_youtube_url(request.url)
    playlist = resolve_playlist(ref.playlist_id) if ref.playlist_id else None
    ids = [v.video_id for v in playlist] if playlist is not None else [ref.video_id]
    languages = [request.lang] if request.lang else None
    # ponytail: one missing transcript fails a whole playlist; skip such videos if users hit it.
    return playlist, [(video_id, summarize_video(video_id, languages)) for video_id in ids]


@app.post("/summaries")
def create_summary(request: GenerateRequest) -> VideoSummary | PlaylistSummary:
    """Summarize a video, or combine a playlist's videos into a course-level summary."""
    with _generation_errors():
        playlist, summaries = _video_summaries(request)
        if playlist is None:
            return summaries[0][1]
        return summarize_playlist(
            [(video, summary) for video, (_, summary) in zip(playlist, summaries, strict=True)]
        )


@app.post("/quizzes")
def create_quiz(request: QuizRequest) -> Quiz:
    """Generate a multiple-choice quiz covering a video or every video in a playlist."""
    with _generation_errors():
        _, summaries = _video_summaries(request)
        return generate_quiz([s for _, s in summaries], request.count, request.difficulty)


@app.post("/flashcards")
def create_flashcards(request: FlashcardRequest) -> list[Flashcard]:
    """Generate flashcards for a video or every video in a playlist."""
    with _generation_errors():
        _, summaries = _video_summaries(request)
        return generate_flashcards(summaries, request.count)


def _export_source(
    request: ExportRequest,
) -> tuple[str, str, list[PlaylistVideo], list[tuple[str, VideoSummary]], PlaylistSummary | None]:
    """Gather what the exports need from the request URL.

    Returns the source ID (playlist or video ID), the title, the videos, (video ID, summary)
    pairs, and the course summary (None for a single video). Generation goes through the LLM
    cache, so exporting after calling the generation endpoints with the same options is cheap.
    """
    ref = parse_youtube_url(request.url)
    if ref.playlist_id:
        playlist, summaries = _video_summaries(request)
        course = summarize_playlist(
            [(video, summary) for video, (_, summary) in zip(playlist, summaries, strict=True)]
        )
        title = request.title or f"Playlist {ref.playlist_id}"
        return ref.playlist_id, title, playlist, summaries, course
    info = get_video_info(ref.video_id)
    _, summaries = _video_summaries(request)
    video = PlaylistVideo(info.video_id, info.title, info.duration)
    return ref.video_id, request.title or info.title or ref.video_id, [video], summaries, None


def _download(content: bytes | str, media_type: str, title: str, suffix: str) -> Response:
    """A file download response named after `title`, reduced to a safe ASCII slug."""
    stem = re.sub(r"[^A-Za-z0-9]+", "-", title).lower()[:80].strip("-") or "yt-learn"
    disposition = f'attachment; filename="{stem}{suffix}"'
    return Response(content, media_type=media_type, headers={"Content-Disposition": disposition})


@app.post("/exports/markdown", response_class=Response)
def export_markdown(request: ExportRequest) -> Response:
    """Download summaries, flashcards, and a quiz for a video or playlist as one Markdown file."""
    with _generation_errors():
        _, title, videos, summaries, course = _export_source(request)
        quiz = generate_quiz([s for _, s in summaries], request.quiz_count, request.difficulty)
        cards = generate_flashcards(summaries, request.card_count)
    pairs = [(video, summary) for video, (_, summary) in zip(videos, summaries, strict=True)]
    return _download(to_markdown(title, pairs, quiz, cards, course), "text/markdown", title, ".md")


@app.post("/exports/anki", response_class=Response)
def export_anki(request: ExportRequest) -> Response:
    """Download flashcards for a video or playlist as an Anki `.apkg` deck."""
    with _generation_errors():
        source_id, title, _, summaries, _ = _export_source(request)
        cards = generate_flashcards(summaries, request.card_count)
    with tempfile.TemporaryDirectory() as tmp:
        deck = to_anki(title, source_id, cards, FilePath(tmp) / "deck.apkg").read_bytes()
    return _download(deck, "application/apkg", title, ".apkg")
