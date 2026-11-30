from fastapi import FastAPI, HTTPException, Path, Query
from pydantic import BaseModel
from yt_dlp.utils import DownloadError

from yt_learn import __version__
from yt_learn.playlists import VideoUnavailable, get_video_info, resolve_playlist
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
