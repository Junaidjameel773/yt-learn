import json

import pytest

from conftest import FakeLLM
from yt_learn import summaries
from yt_learn.llm import LLMError
from yt_learn.playlists import PlaylistVideo
from yt_learn.summaries import (
    PlaylistSummary,
    Section,
    VideoOneLiner,
    VideoSummary,
    _PlaylistReply,
    summarize_playlist,
    summarize_transcript,
    summarize_video,
)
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


def make_playlist() -> list[tuple[PlaylistVideo, VideoSummary]]:
    return [
        (PlaylistVideo("vid1", "Intro", 60.0), make_summary("intro")),
        (PlaylistVideo("vid2", "Basics", 120.0), make_summary("basics")),
        (PlaylistVideo("vid3", "Advanced", None), make_summary("advanced")),
    ]


def playlist_reply(**overrides) -> _PlaylistReply:
    fields = {
        "overview": "course overview",
        "themes": ["theme"],
        "one_liners": ["covers intro", "covers basics", "covers advanced"],
        "learning_order": [2, 1, 3],
    }
    return _PlaylistReply(**(fields | overrides))


def test_playlist_summary_reuses_video_summaries_in_one_call(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [playlist_reply()]

    result = summarize_playlist(make_playlist())

    assert result == PlaylistSummary(
        overview="course overview",
        themes=["theme"],
        videos=[
            VideoOneLiner(video_id="vid1", title="Intro", one_liner="covers intro"),
            VideoOneLiner(video_id="vid2", title="Basics", one_liner="covers basics"),
            VideoOneLiner(video_id="vid3", title="Advanced", one_liner="covers advanced"),
        ],
        learning_order=["vid2", "vid1", "vid3"],
    )
    assert fake_llm.schemas == [_PlaylistReply]
    prompt = fake_llm.prompts[0]
    assert "exactly 3 strings" in prompt
    # Videos are numbered in playlist order and carry only overview and key points.
    positions = [prompt.index(f"Video {n}: ") for n in (1, 2, 3)]
    assert positions == sorted(positions)
    assert "Video 2: Basics\nbasics overview\nKey points:\n- basics point" in prompt
    assert "[0s]" not in prompt


@pytest.mark.parametrize(
    "overrides",
    [
        {"one_liners": ["only one"]},
        {"learning_order": [1, 2]},
        {"learning_order": [1, 1, 2]},
        {"learning_order": [0, 1, 2]},
    ],
)
def test_playlist_reply_not_matching_videos_raises(fake_llm: FakeLLM, overrides: dict) -> None:
    fake_llm.replies = [playlist_reply(**overrides)]
    with pytest.raises(LLMError, match="invalid playlist summary"):
        summarize_playlist(make_playlist())


def test_playlist_malformed_reply_raises(fake_llm: FakeLLM) -> None:
    fake_llm.replies = ['{"overview": "missing fields"}']
    with pytest.raises(LLMError, match="invalid summary"):
        summarize_playlist(make_playlist())


def test_empty_playlist_raises(fake_llm: FakeLLM) -> None:
    with pytest.raises(ValueError, match="empty playlist"):
        summarize_playlist([])
    assert fake_llm.prompts == []
