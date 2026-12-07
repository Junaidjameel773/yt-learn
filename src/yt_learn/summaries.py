"""Summarize video transcripts and whole playlists with the configured LLM."""

import json
from collections.abc import Iterable, Sequence
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from yt_learn import prompts
from yt_learn.llm import LLMError, cached, generate
from yt_learn.playlists import PlaylistVideo
from yt_learn.transcripts import Segment, chunk_transcript, fetch_transcript

Model = TypeVar("Model", bound=BaseModel)


class Section(BaseModel):
    title: str
    start: float  # seconds from the start of the video


class VideoSummary(BaseModel):
    overview: str
    key_points: list[str]
    sections: list[Section]


class VideoOneLiner(BaseModel):
    video_id: str
    title: str
    one_liner: str


class PlaylistSummary(BaseModel):
    overview: str
    themes: list[str]
    videos: list[VideoOneLiner]  # in playlist order
    learning_order: list[str]  # video IDs in the suggested study order


class _PlaylistReply(BaseModel):
    """What the LLM returns; videos are referred to by their 1-based playlist number."""

    overview: str
    themes: list[str]
    one_liners: list[str]
    learning_order: list[int]


@cached("summary")
def summarize_video(video_id: str, languages: Iterable[str] | None = None) -> VideoSummary:
    """Fetch a video's transcript and summarize it (see `summarize_transcript`).

    Raises TranscriptUnavailable when the video has no transcript.
    """
    return summarize_transcript(fetch_transcript(video_id, languages))


def summarize_transcript(segments: Iterable[Segment]) -> VideoSummary:
    """Summarize a transcript into an overview, key points, and timestamped sections.

    A transcript longer than `CHUNK_CHARS` is summarized chunk by chunk, then the partial
    summaries are combined in one more LLM call (map-reduce).
    Raises ValueError for an empty transcript and LLMError for a malformed LLM reply.
    """
    # Prefix each line with its timestamp so the model can place sections.
    stamped = [Segment(f"[{s.start:.0f}s] {s.text}", s.start, s.duration) for s in segments]
    chunks = chunk_transcript(stamped)
    if not chunks:
        raise ValueError("Cannot summarize an empty transcript")

    parts = [
        _ask(prompts.SUMMARIZE_TRANSCRIPT.format(transcript=c.text), VideoSummary) for c in chunks
    ]
    if len(parts) == 1:
        return parts[0]
    # ponytail: single reduce step; add recursive reduce if combined parts outgrow the context.
    summaries = json.dumps([p.model_dump() for p in parts], indent=1)
    return _ask(prompts.COMBINE_SUMMARIES.format(summaries=summaries), VideoSummary)


@cached("playlist_summary")
def summarize_playlist(videos: Sequence[tuple[PlaylistVideo, VideoSummary]]) -> PlaylistSummary:
    """Combine per-video summaries into a course-level summary in one LLM call.

    `videos` are (video, summary) pairs in playlist order. Transcripts are not re-read: only
    each video's title, overview, and key points go into the prompt. The result has one
    one-liner per video in playlist order and a suggested learning order as video IDs.
    Raises ValueError for an empty playlist and LLMError for a malformed LLM reply.
    """
    if not videos:
        raise ValueError("Cannot summarize an empty playlist")

    # ponytail: one call for the whole playlist; batch it if huge playlists outgrow the context.
    blocks = []
    for number, (video, summary) in enumerate(videos, start=1):
        points = "\n".join(f"- {p}" for p in summary.key_points)
        blocks.append(f"Video {number}: {video.title}\n{summary.overview}\nKey points:\n{points}")
    prompt = prompts.SUMMARIZE_PLAYLIST.format(count=len(videos), videos="\n\n".join(blocks))
    reply = _ask(prompt, _PlaylistReply)

    count = len(videos)
    if len(reply.one_liners) != count or sorted(reply.learning_order) != list(range(1, count + 1)):
        raise LLMError(
            f"LLM returned an invalid playlist summary: expected {count} one-liners and a "
            f"learning order using each video number 1-{count} once, got "
            f"{len(reply.one_liners)} one-liners and order {reply.learning_order}"
        )
    return PlaylistSummary(
        overview=reply.overview,
        themes=reply.themes,
        videos=[
            VideoOneLiner(video_id=video.video_id, title=video.title, one_liner=line)
            for (video, _), line in zip(videos, reply.one_liners, strict=True)
        ],
        learning_order=[videos[n - 1][0].video_id for n in reply.learning_order],
    )


def _ask(prompt: str, schema: type[Model]) -> Model:
    reply = generate(prompt, schema=schema)
    try:
        return schema.model_validate_json(reply)
    except ValidationError as exc:
        raise LLMError(f"LLM returned an invalid summary: {exc}") from exc
