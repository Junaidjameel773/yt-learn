import re
import tempfile
from http import HTTPStatus
from pathlib import Path as FilePath

from fastapi import FastAPI, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException
from yt_dlp.utils import DownloadError

from yt_learn import __version__
from yt_learn.exports import to_anki, to_markdown
from yt_learn.flashcards import Flashcard, generate_flashcards
from yt_learn.llm import LLMConfigError, LLMError, LLMRateLimitError
from yt_learn.playlists import PlaylistVideo, VideoUnavailable, get_video_info, resolve_playlist
from yt_learn.quizzes import Difficulty, Quiz, generate_quiz
from yt_learn.summaries import PlaylistSummary, VideoSummary, summarize_playlist, summarize_video
from yt_learn.transcripts import Segment, TranscriptUnavailable, fetch_transcript
from yt_learn.urls import parse_youtube_url

app = FastAPI(title="yt-learn", version=__version__)

# Every error reply has the shape {"code": "<machine-readable>", "detail": "<message>"}.
# Domain errors map to a status and code here; the most specific class wins.
ERRORS: dict[type[Exception], tuple[int, str]] = {
    VideoUnavailable: (404, "video_unavailable"),
    DownloadError: (404, "video_unavailable"),
    TranscriptUnavailable: (404, "transcript_unavailable"),
    ValueError: (422, "invalid_request"),  # invalid URL, empty transcript, or empty playlist
    LLMError: (502, "llm_error"),
    LLMConfigError: (503, "llm_not_configured"),
    LLMRateLimitError: (429, "rate_limited"),
}


def _error(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse({"code": code, "detail": detail}, status_code=status)


def _domain_error(request: Request, exc: Exception) -> JSONResponse:
    status, code = next(ERRORS[cls] for cls in type(exc).__mro__ if cls in ERRORS)
    return _error(status, code, str(exc))


for _cls in ERRORS:
    app.add_exception_handler(_cls, _domain_error)


@app.exception_handler(RequestValidationError)
def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    messages = [f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}" for e in exc.errors()]
    return _error(422, "invalid_request", "; ".join(messages))


@app.exception_handler(HTTPException)
def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    """Unknown routes, wrong methods, and the like: code is the status name, e.g. not_found."""
    code = HTTPStatus(exc.status_code).phrase.lower().replace(" ", "_")
    return _error(exc.status_code, code, str(exc.detail))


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
    ref = parse_youtube_url(request.url)
    found = resolve_playlist(ref.playlist_id) if ref.playlist_id else [get_video_info(ref.video_id)]
    return ResolveResponse(videos=[Video(video_id=v.video_id, title=v.title) for v in found])


@app.get("/videos/{video_id}/transcript")
def get_transcript(
    video_id: str = Path(pattern=r"^[A-Za-z0-9_-]{11}$"),
    lang: str | None = Query(default=None, min_length=1),
) -> TranscriptResponse:
    """Return the cached or freshly fetched transcript. `lang` overrides the default languages."""
    segments = fetch_transcript(video_id, [lang] if lang else None)
    return TranscriptResponse(video_id=video_id, segments=segments)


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
    playlist, summaries = _video_summaries(request)
    if playlist is None:
        return summaries[0][1]
    return summarize_playlist(
        [(video, summary) for video, (_, summary) in zip(playlist, summaries, strict=True)]
    )


@app.post("/quizzes")
def create_quiz(request: QuizRequest) -> Quiz:
    """Generate a multiple-choice quiz covering a video or every video in a playlist."""
    _, summaries = _video_summaries(request)
    return generate_quiz([s for _, s in summaries], request.count, request.difficulty)


@app.post("/flashcards")
def create_flashcards(request: FlashcardRequest) -> list[Flashcard]:
    """Generate flashcards for a video or every video in a playlist."""
    _, summaries = _video_summaries(request)
    return generate_flashcards(summaries, request.count)


def _export_source(
    request: ExportRequest,
) -> tuple[str | None, str, list[tuple[PlaylistVideo, VideoSummary]]]:
    """Gather what the exports need from the request URL.

    Returns the playlist ID (None for a single video), the title, and (video, summary) pairs
    in playlist order. Summaries go through the LLM cache, so exporting after calling the
    generation endpoints with the same options does not call the LLM again.
    """
    ref = parse_youtube_url(request.url)
    if ref.playlist_id:
        title = request.title or f"Playlist {ref.playlist_id}"
    else:
        info = get_video_info(ref.video_id)
        title = request.title or info.title or ref.video_id
    playlist, summaries = _video_summaries(request)
    if playlist is None:
        playlist = [PlaylistVideo(info.video_id, info.title, info.duration)]
    return ref.playlist_id, title, [(v, s) for v, (_, s) in zip(playlist, summaries, strict=True)]


def _download(content: bytes | str, media_type: str, title: str, suffix: str) -> Response:
    """A file download response named after `title`, reduced to a safe ASCII slug."""
    stem = re.sub(r"[^A-Za-z0-9]+", "-", title).lower()[:80].strip("-") or "yt-learn"
    disposition = f'attachment; filename="{stem}{suffix}"'
    return Response(content, media_type=media_type, headers={"Content-Disposition": disposition})


@app.post("/exports/markdown", response_class=Response)
def export_markdown(request: ExportRequest) -> Response:
    """Download summaries, flashcards, and a quiz for a video or playlist as one Markdown file."""
    playlist_id, title, videos = _export_source(request)
    course = summarize_playlist(videos) if playlist_id else None
    quiz = generate_quiz([s for _, s in videos], request.quiz_count, request.difficulty)
    cards = generate_flashcards([(v.video_id, s) for v, s in videos], request.card_count)
    return _download(to_markdown(title, videos, quiz, cards, course), "text/markdown", title, ".md")


@app.post("/exports/anki", response_class=Response)
def export_anki(request: ExportRequest) -> Response:
    """Download flashcards for a video or playlist as an Anki `.apkg` deck."""
    playlist_id, title, videos = _export_source(request)
    cards = generate_flashcards([(v.video_id, s) for v, s in videos], request.card_count)
    source_id = playlist_id or videos[0][0].video_id
    with tempfile.TemporaryDirectory() as tmp:
        deck = to_anki(title, source_id, cards, FilePath(tmp) / "deck.apkg").read_bytes()
    return _download(deck, "application/apkg", title, ".apkg")
