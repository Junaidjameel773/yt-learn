import json
from pathlib import Path
from unittest.mock import patch

import pytest
from youtube_transcript_api import (
    FetchedTranscript,
    FetchedTranscriptSnippet,
    NoTranscriptFound,
    TranscriptsDisabled,
)

from yt_learn.config import get_settings
from yt_learn.transcripts import (
    Chunk,
    Segment,
    TranscriptUnavailable,
    chunk_transcript,
    fetch_transcript,
)

VID = "dQw4w9WgXcQ"


@pytest.fixture
def fetched(transcript_segments: list[Segment]) -> FetchedTranscript:
    return FetchedTranscript(
        snippets=[
            FetchedTranscriptSnippet(s.text, s.start, s.duration) for s in transcript_segments
        ],
        video_id=VID,
        language="English",
        language_code="en",
        is_generated=True,
    )


@patch("yt_learn.transcripts.YouTubeTranscriptApi")
def test_fetch_returns_segments(api, fetched, transcript_segments) -> None:
    api.return_value.fetch.return_value = fetched
    assert fetch_transcript(VID, ["de", "en"]) == transcript_segments
    api.return_value.fetch.assert_called_once_with(VID, languages=["de", "en"])


@patch("yt_learn.transcripts.YouTubeTranscriptApi")
def test_default_languages_from_settings(api, fetched, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRANSCRIPT_LANGUAGES", '["fr", "en"]')
    get_settings.cache_clear()
    api.return_value.fetch.return_value = fetched
    fetch_transcript(VID)
    api.return_value.fetch.assert_called_once_with(VID, languages=["fr", "en"])


@patch("yt_learn.transcripts.YouTubeTranscriptApi")
def test_second_fetch_uses_cache(api, fetched, data_dir: Path) -> None:
    api.return_value.fetch.return_value = fetched
    first = fetch_transcript(VID, ["en"])
    assert (data_dir / "transcripts" / f"{VID}.json").is_file()

    second = fetch_transcript(VID, ["en"])
    assert second == first
    api.return_value.fetch.assert_called_once()


@patch("yt_learn.transcripts.YouTubeTranscriptApi")
def test_other_languages_refetch(api, fetched) -> None:
    api.return_value.fetch.return_value = fetched
    fetch_transcript(VID, ["en"])
    fetch_transcript(VID, ["de"])
    assert api.return_value.fetch.call_count == 2


@pytest.mark.parametrize(
    "content",
    ["{not json", "[]", json.dumps({"languages": ["en"], "segments": [{"text": "x"}]})],
)
@patch("yt_learn.transcripts.YouTubeTranscriptApi")
def test_corrupt_cache_is_refetched(
    api, fetched, transcript_segments, data_dir: Path, content: str
) -> None:
    cache_file = data_dir / "transcripts" / f"{VID}.json"
    cache_file.parent.mkdir()
    cache_file.write_text(content)
    api.return_value.fetch.return_value = fetched

    assert fetch_transcript(VID, ["en"]) == transcript_segments
    api.return_value.fetch.assert_called_once()
    assert json.loads(cache_file.read_text())["languages"] == ["en"]


@pytest.mark.parametrize(
    "error",
    [NoTranscriptFound(VID, ["en"], None), TranscriptsDisabled(VID)],
)
@patch("yt_learn.transcripts.YouTubeTranscriptApi")
def test_no_transcript_raises_domain_error(api, error: Exception) -> None:
    api.return_value.fetch.side_effect = error
    with pytest.raises(TranscriptUnavailable, match=VID) as info:
        fetch_transcript(VID, ["en"])
    assert info.value.video_id == VID
    assert info.value.__cause__ is error


def _segs(*texts: str) -> list[Segment]:
    return [Segment(t, float(i), 1.0) for i, t in enumerate(texts)]


def test_chunk_short_transcript_is_one_chunk() -> None:
    assert chunk_transcript(_segs("ab", "cd"), max_chars=100) == [Chunk("ab cd", 0.0)]


def test_chunk_exact_boundary() -> None:
    # "ab cd" is exactly 5 chars: fits; one more segment does not.
    assert chunk_transcript(_segs("ab", "cd", "ef"), max_chars=5) == [
        Chunk("ab cd", 0.0),
        Chunk("ef", 2.0),
    ]


def test_chunk_long_transcript_keeps_segments_whole() -> None:
    segs = _segs("aaaa", "bbbbbbbbbb", "cc", "dd", "ee")
    chunks = chunk_transcript(segs, max_chars=6)
    assert chunks == [
        Chunk("aaaa", 0.0),
        Chunk("bbbbbbbbbb", 1.0),  # oversized segment is not split
        Chunk("cc dd", 2.0),
        Chunk("ee", 4.0),
    ]
    assert " ".join(c.text for c in chunks) == " ".join(s.text for s in segs)


def test_chunk_empty_transcript() -> None:
    assert chunk_transcript([], max_chars=10) == []


def test_chunk_budget_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHUNK_CHARS", "2")
    get_settings.cache_clear()
    assert chunk_transcript(_segs("ab", "cd")) == [Chunk("ab", 0.0), Chunk("cd", 1.0)]
