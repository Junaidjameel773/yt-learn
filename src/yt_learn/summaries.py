"""Summarize video transcripts with the configured LLM."""

import json
from collections.abc import Iterable

from pydantic import BaseModel, ValidationError

from yt_learn import prompts
from yt_learn.llm import LLMError, generate
from yt_learn.transcripts import Segment, chunk_transcript, fetch_transcript


class Section(BaseModel):
    title: str
    start: float  # seconds from the start of the video


class VideoSummary(BaseModel):
    overview: str
    key_points: list[str]
    sections: list[Section]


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

    parts = [_ask(prompts.SUMMARIZE_TRANSCRIPT.format(transcript=c.text)) for c in chunks]
    if len(parts) == 1:
        return parts[0]
    # ponytail: single reduce step; add recursive reduce if combined parts outgrow the context.
    summaries = json.dumps([p.model_dump() for p in parts], indent=1)
    return _ask(prompts.COMBINE_SUMMARIES.format(summaries=summaries))


def _ask(prompt: str) -> VideoSummary:
    reply = generate(prompt, schema=VideoSummary)
    try:
        return VideoSummary.model_validate_json(reply)
    except ValidationError as exc:
        raise LLMError(f"LLM returned an invalid summary: {exc}") from exc
