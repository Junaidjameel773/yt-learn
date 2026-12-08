from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from yt_dlp.utils import DownloadError

from conftest import FakeLLM
from yt_learn import __version__, api, summaries
from yt_learn.api import app
from yt_learn.playlists import PlaylistVideo, VideoInfo, VideoUnavailable
from yt_learn.quizzes import Question, Quiz
from yt_learn.summaries import (
    PlaylistSummary,
    Section,
    VideoOneLiner,
    VideoSummary,
    _PlaylistReply,
)
from yt_learn.transcripts import Segment, TranscriptUnavailable

client = TestClient(app)

VID = "dQw4w9WgXcQ"


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


@patch("yt_learn.api.get_video_info")
def test_resolve_single_video(info) -> None:
    info.return_value = VideoInfo(VID, "Song", "Channel", 212.0, None)
    response = client.post("/videos/resolve", json={"url": f"https://youtu.be/{VID}"})
    assert response.status_code == 200
    assert response.json() == {"videos": [{"video_id": VID, "title": "Song"}]}
    info.assert_called_once_with(VID)


@patch("yt_learn.api.resolve_playlist")
def test_resolve_playlist(playlist) -> None:
    playlist.return_value = [
        PlaylistVideo("a" * 11, "One", 60.0),
        PlaylistVideo("b" * 11, "Two", None),
    ]
    url = f"https://www.youtube.com/watch?v={VID}&list=PL123"
    response = client.post("/videos/resolve", json={"url": url})
    assert response.status_code == 200
    assert response.json() == {
        "videos": [{"video_id": "a" * 11, "title": "One"}, {"video_id": "b" * 11, "title": "Two"}]
    }
    playlist.assert_called_once_with("PL123")


def test_resolve_invalid_url_is_422() -> None:
    response = client.post("/videos/resolve", json={"url": "https://example.com/watch?v=x"})
    assert response.status_code == 422
    assert "Not a YouTube URL" in response.json()["detail"]


def test_resolve_missing_url_is_422() -> None:
    assert client.post("/videos/resolve", json={}).status_code == 422


@patch("yt_learn.api.get_video_info")
def test_resolve_unavailable_video_is_404(info) -> None:
    info.side_effect = VideoUnavailable(VID, "Private video")
    response = client.post("/videos/resolve", json={"url": f"https://youtu.be/{VID}"})
    assert response.status_code == 404
    assert VID in response.json()["detail"]


@patch("yt_learn.api.resolve_playlist")
def test_resolve_missing_playlist_is_404(playlist) -> None:
    playlist.side_effect = DownloadError("The playlist does not exist")
    url = "https://www.youtube.com/playlist?list=PLnope"
    assert client.post("/videos/resolve", json={"url": url}).status_code == 404


@patch("yt_learn.api.fetch_transcript")
def test_transcript_default_languages(fetch) -> None:
    fetch.return_value = [Segment("Hello", 0.0, 1.5), Segment("world", 1.5, 2.0)]
    response = client.get(f"/videos/{VID}/transcript")
    assert response.status_code == 200
    assert response.json() == {
        "video_id": VID,
        "segments": [
            {"text": "Hello", "start": 0.0, "duration": 1.5},
            {"text": "world", "start": 1.5, "duration": 2.0},
        ],
    }
    fetch.assert_called_once_with(VID, None)


@patch("yt_learn.api.fetch_transcript")
def test_transcript_lang_param(fetch) -> None:
    fetch.return_value = []
    assert client.get(f"/videos/{VID}/transcript?lang=de").status_code == 200
    fetch.assert_called_once_with(VID, ["de"])


@patch("yt_learn.api.fetch_transcript")
def test_transcript_unavailable_is_404(fetch) -> None:
    fetch.side_effect = TranscriptUnavailable(VID, "NoTranscriptFound")
    response = client.get(f"/videos/{VID}/transcript")
    assert response.status_code == 404
    assert "NoTranscriptFound" in response.json()["detail"]


@patch("yt_learn.api.fetch_transcript")
def test_transcript_invalid_input_is_422(fetch) -> None:
    assert client.get("/videos/short/transcript").status_code == 422
    assert client.get(f"/videos/{VID}/transcript?lang=").status_code == 422
    fetch.assert_not_called()


# --- Generation endpoints (summaries, quizzes, flashcards) with the fake LLM ---

A, B = "a" * 11, "b" * 11


def make_summary(name: str) -> VideoSummary:
    return VideoSummary(
        overview=f"{name} overview",
        key_points=[f"{name} point"],
        sections=[Section(title=name, start=30.0)],
    )


@pytest.fixture
def transcripts(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[str] | None]]:
    """Serve a one-line transcript for any video and record (video ID, languages) calls."""
    calls = []

    def fake_fetch(video_id: str, languages: list[str] | None = None) -> list[Segment]:
        calls.append((video_id, languages))
        return [Segment(f"talk about {video_id}", 0.0, 2.0)]

    monkeypatch.setattr(summaries, "fetch_transcript", fake_fetch)
    return calls


@pytest.fixture
def playlist(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Resolve any playlist to videos A and B, recording the playlist IDs asked for."""
    calls = []

    def fake_resolve(playlist_id: str) -> list[PlaylistVideo]:
        calls.append(playlist_id)
        return [PlaylistVideo(A, "One", 60.0), PlaylistVideo(B, "Two", None)]

    monkeypatch.setattr(api, "resolve_playlist", fake_resolve)
    return calls


def test_summary_of_one_video(fake_llm: FakeLLM, transcripts) -> None:
    fake_llm.replies = [make_summary("intro")]

    response = client.post("/summaries", json={"url": f"https://youtu.be/{VID}", "lang": "de"})

    assert response.status_code == 200
    assert VideoSummary.model_validate(response.json()) == make_summary("intro")
    assert transcripts == [(VID, ["de"])]


def test_summary_of_playlist(fake_llm: FakeLLM, transcripts, playlist) -> None:
    fake_llm.replies = [
        make_summary("one"),
        make_summary("two"),
        _PlaylistReply(
            overview="course", themes=["t"], one_liners=["first", "second"], learning_order=[2, 1]
        ),
    ]

    response = client.post("/summaries", json={"url": "https://www.youtube.com/playlist?list=PL1"})

    assert response.status_code == 200
    assert PlaylistSummary.model_validate(response.json()) == PlaylistSummary(
        overview="course",
        themes=["t"],
        videos=[
            VideoOneLiner(video_id=A, title="One", one_liner="first"),
            VideoOneLiner(video_id=B, title="Two", one_liner="second"),
        ],
        learning_order=[B, A],
    )
    assert playlist == ["PL1"]
    assert transcripts == [(A, None), (B, None)]


def test_quiz_for_playlist_uses_every_video(fake_llm: FakeLLM, transcripts, playlist) -> None:
    quiz = Quiz(questions=[Question(question="Q?", options=["x", "y"], answer=1, explanation="e")])
    fake_llm.replies = [make_summary("one"), make_summary("two"), quiz]

    response = client.post(
        "/quizzes",
        json={"url": "https://www.youtube.com/playlist?list=PL1", "count": 1, "difficulty": "hard"},
    )

    assert response.status_code == 200
    assert Quiz.model_validate(response.json()) == quiz
    assert "exactly 1 questions at hard difficulty" in fake_llm.prompts[-1]
    assert "one overview" in fake_llm.prompts[-1]
    assert "two overview" in fake_llm.prompts[-1]


def test_flashcards_for_one_video(fake_llm: FakeLLM, transcripts) -> None:
    fake_llm.replies = [
        make_summary("intro"),
        '{"cards": [{"front": "What?", "back": "This.", "video": 1, "start": 30}]}',
    ]

    response = client.post("/flashcards", json={"url": f"https://youtu.be/{VID}", "count": 1})

    assert response.status_code == 200
    assert response.json() == [{"front": "What?", "back": "This.", "video_id": VID, "start": 30.0}]


@pytest.mark.parametrize("path", ["/summaries", "/quizzes", "/flashcards"])
def test_missing_api_key_is_503(
    path: str, transcripts, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env with a real key
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    response = client.post(path, json={"url": f"https://youtu.be/{VID}"})

    assert response.status_code == 503
    assert "GEMINI_API_KEY is not set" in response.json()["detail"]


def test_invalid_llm_reply_is_502(fake_llm: FakeLLM, transcripts) -> None:
    fake_llm.replies = ["not json"]

    response = client.post("/summaries", json={"url": f"https://youtu.be/{VID}"})

    assert response.status_code == 502
    assert "invalid summary" in response.json()["detail"]


def test_missing_transcript_is_404(fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_transcript(video_id: str, languages: list[str] | None = None) -> list[Segment]:
        raise TranscriptUnavailable(video_id, "NoTranscriptFound")

    monkeypatch.setattr(summaries, "fetch_transcript", no_transcript)

    response = client.post("/quizzes", json={"url": f"https://youtu.be/{VID}"})

    assert response.status_code == 404
    assert "NoTranscriptFound" in response.json()["detail"]


@pytest.mark.parametrize(
    "path, body",
    [
        ("/summaries", {"url": "https://example.com/watch?v=x"}),
        ("/summaries", {"url": f"https://youtu.be/{VID}", "lang": ""}),
        ("/quizzes", {"url": f"https://youtu.be/{VID}", "count": 0}),
        ("/quizzes", {"url": f"https://youtu.be/{VID}", "difficulty": "brutal"}),
        ("/flashcards", {"url": f"https://youtu.be/{VID}", "count": 101}),
    ],
)
def test_invalid_generation_request_is_422(fake_llm: FakeLLM, path: str, body: dict) -> None:
    assert client.post(path, json=body).status_code == 422
    assert fake_llm.prompts == []
