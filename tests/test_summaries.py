import json

import pytest

from conftest import FakeLLM
from yt_learn import summaries
from yt_learn.llm import LLMError
from yt_learn.summaries import Section, VideoSummary, summarize_transcript, summarize_video
from yt_learn.transcripts import Segment


def make_summary(name: str, start: float = 0.0) -> VideoSummary:
    return VideoSummary(
        overview=f"{name} overview",
        key_points=[f"{name} point"],
        sections=[Section(title=name, start=start)],
    )


def test_short_transcript_uses_one_call(
    fake_llm: FakeLLM, transcript_segments: list[Segment]
) -> None:
    fake_llm.replies = [make_summary("all")]

    assert summarize_transcript(transcript_segments) == make_summary("all")
    assert fake_llm.schemas == [VideoSummary]
    assert "[0s] hello [2s] world" in fake_llm.prompts[0]


def test_long_transcript_is_summarized_per_chunk_then_combined(
    fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHUNK_CHARS", "20")
    segments = [Segment("first part", 0, 5), Segment("second part", 60, 5)]
    fake_llm.replies = [make_summary("a"), make_summary("b", 60), make_summary("whole")]

    assert summarize_transcript(segments) == make_summary("whole")
    assert len(fake_llm.prompts) == 3
    assert "[0s] first part" in fake_llm.prompts[0]
    assert "[60s] second part" in fake_llm.prompts[1]
    assert "second part" not in fake_llm.prompts[0]
    combine = fake_llm.prompts[2]
    assert "a overview" in combine and "b overview" in combine
    assert json.dumps("b point") in combine


def test_empty_transcript_raises(fake_llm: FakeLLM) -> None:
    with pytest.raises(ValueError, match="empty"):
        summarize_transcript([])
    assert fake_llm.prompts == []


def test_malformed_reply_raises_llm_error(
    fake_llm: FakeLLM, transcript_segments: list[Segment]
) -> None:
    fake_llm.replies = ['{"overview": "missing fields"}']
    with pytest.raises(LLMError, match="invalid summary"):
        summarize_transcript(transcript_segments)


def test_summarize_video_fetches_transcript(
    fake_llm: FakeLLM, transcript_segments: list[Segment], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def fake_fetch(video_id, languages=None):
        calls.append((video_id, languages))
        return transcript_segments

    monkeypatch.setattr(summaries, "fetch_transcript", fake_fetch)
    fake_llm.replies = [make_summary("video")]

    assert summarize_video("abc123", ["de"]) == make_summary("video")
    assert calls == [("abc123", ["de"])]
