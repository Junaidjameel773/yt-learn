from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from yt_dlp.utils import DownloadError

from conftest import FakeLLM
from test_exports import _read_apkg
from yt_learn import __version__, api, summaries
from yt_learn.api import app
from yt_learn.llm import LLMConfigError, LLMError, LLMRateLimitError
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


QUIZ = Quiz(questions=[Question(question="Q?", options=["x", "y"], answer=1, explanation="e")])


@pytest.fixture
def video_info(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_info(video_id: str) -> VideoInfo:
        return VideoInfo(video_id, "Never Gonna Give You Up", "Rick", 212.0, None)

    monkeypatch.setattr(api, "get_video_info", fake_info)


def test_markdown_export_of_one_video(fake_llm: FakeLLM, transcripts, video_info) -> None:
    fake_llm.replies = [
        make_summary("intro"),
        QUIZ,
        '{"cards": [{"front": "What?", "back": "This.", "video": 1, "start": 30}]}',
    ]

    body = {"url": f"https://youtu.be/{VID}", "quiz_count": 1, "card_count": 1}

    response = client.post("/exports/markdown", json=body)

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="never-gonna-give-you-up.md"'
    )
    assert response.text.startswith("# Never Gonna Give You Up\n")
    assert "intro overview" in response.text
    assert "**Q:** What?" in response.text
    assert "1. Q?" in response.text
    assert "Course summary" not in response.text


def test_markdown_export_of_playlist(fake_llm: FakeLLM, transcripts, playlist) -> None:
    fake_llm.replies = [
        make_summary("one"),
        make_summary("two"),
        _PlaylistReply(
            overview="course", themes=["t"], one_liners=["a", "b"], learning_order=[1, 2]
        ),
        QUIZ,
        '{"cards": [{"front": "Why?", "back": "Because.", "video": 2, "start": 30}]}',
    ]
    body = {
        "url": "https://www.youtube.com/playlist?list=PL1",
        "title": "Python: Basics & More!",
        "quiz_count": 1,
        "card_count": 1,
        "difficulty": "easy",
    }

    response = client.post("/exports/markdown", json=body)

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="python-basics-more.md"'
    assert response.text.startswith("# Python: Basics & More!\n")
    assert "## Course summary" in response.text
    assert "## One" in response.text and "## Two" in response.text
    assert "exactly 1 questions at easy difficulty" in fake_llm.prompts[3]
    assert fake_llm.replies == []


def test_anki_export_of_playlist_skips_course_summary(
    fake_llm: FakeLLM, transcripts, playlist, tmp_path: Path
) -> None:
    fake_llm.replies = [
        make_summary("one"),
        make_summary("two"),
        '{"cards": [{"front": "Why?", "back": "Because.", "video": 2, "start": 30}]}',
    ]
    body = {"url": "https://www.youtube.com/playlist?list=PL1", "card_count": 1}

    response = client.post("/exports/anki", json=body)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/apkg"
    assert response.headers["content-disposition"] == 'attachment; filename="playlist-pl1.apkg"'
    assert len(fake_llm.prompts) == 3  # two summaries and the cards, no course summary
    deck = tmp_path / "deck.apkg"
    deck.write_bytes(response.content)
    decks, notes = _read_apkg(deck, tmp_path)
    assert "Playlist PL1" in {d["name"] for d in decks.values()}
    assert [fields.split("\x1f")[:2] for _, fields in notes] == [["Why?", "Because."]]


def test_export_reuses_cached_generation(fake_llm: FakeLLM, transcripts, video_info) -> None:
    fake_llm.replies = [
        make_summary("intro"),
        '{"cards": [{"front": "What?", "back": "This.", "video": 1, "start": 30}]}',
    ]
    url = f"https://youtu.be/{VID}"
    assert client.post("/flashcards", json={"url": url, "count": 1}).status_code == 200

    response = client.post("/exports/anki", json={"url": url, "card_count": 1})

    assert response.status_code == 200
    assert len(fake_llm.prompts) == 2  # served from the cache


@pytest.mark.parametrize(
    "title, filename",
    [("My notes", "my-notes.md"), ("日本語", "yt-learn.md"), ("a" * 100 + "!", "a" * 80 + ".md")],
)
def test_download_filename_is_ascii_slug(title: str, filename: str) -> None:
    response = api._download("x", "text/markdown", title, ".md")
    assert response.headers["content-disposition"] == f'attachment; filename="{filename}"'


@pytest.mark.parametrize("path", ["/exports/markdown", "/exports/anki"])
def test_export_unavailable_video_is_404(fake_llm: FakeLLM, path: str, monkeypatch) -> None:
    def unavailable(video_id: str) -> VideoInfo:
        raise VideoUnavailable(video_id, "Private video")

    monkeypatch.setattr(api, "get_video_info", unavailable)

    response = client.post(path, json={"url": f"https://youtu.be/{VID}"})

    assert response.status_code == 404
    assert fake_llm.prompts == []


@pytest.mark.parametrize(
    "body",
    [
        {"url": "https://example.com/watch?v=x"},
        {"url": f"https://youtu.be/{VID}", "title": ""},
        {"url": f"https://youtu.be/{VID}", "card_count": 0},
        {"url": f"https://youtu.be/{VID}", "quiz_count": 51},
        {"url": f"https://youtu.be/{VID}", "difficulty": "brutal"},
    ],
)
@pytest.mark.parametrize("path", ["/exports/markdown", "/exports/anki"])
def test_invalid_export_request_is_422(fake_llm: FakeLLM, path: str, body: dict) -> None:
    assert client.post(path, json=body).status_code == 422
    assert fake_llm.prompts == []


@pytest.mark.parametrize(
    "error, status, code",
    [
        (VideoUnavailable(VID, "Private video"), 404, "video_unavailable"),
        (DownloadError("Video unavailable"), 404, "video_unavailable"),
        (TranscriptUnavailable(VID, "NoTranscriptFound"), 404, "transcript_unavailable"),
        (ValueError("Transcript is empty"), 422, "invalid_request"),
        (LLMConfigError("GEMINI_API_KEY is not set"), 503, "llm_not_configured"),
        (LLMRateLimitError("gemini rate limit still hit"), 429, "rate_limited"),
        (LLMError("gemini request failed: 500"), 502, "llm_error"),
    ],
)
@pytest.mark.parametrize("path", ["/summaries", "/quizzes", "/flashcards", "/exports/anki"])
def test_domain_errors_share_one_shape(
    path: str, error: Exception, status: int, code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(api, "summarize_video", fail)
    monkeypatch.setattr(api, "get_video_info", lambda video_id: VideoInfo(VID, "T", "C", 1, None))

    response = client.post(path, json={"url": f"https://youtu.be/{VID}"})

    assert response.status_code == status
    assert response.json() == {"code": code, "detail": str(error)}


def test_transcript_error_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(video_id: str, languages: list[str] | None = None) -> list[Segment]:
        raise TranscriptUnavailable(video_id, "NoTranscriptFound")

    monkeypatch.setattr(api, "fetch_transcript", fail)
    response = client.get(f"/videos/{VID}/transcript")
    assert response.status_code == 404
    assert response.json()["code"] == "transcript_unavailable"


def test_invalid_url_error_shape() -> None:
    response = client.post("/videos/resolve", json={"url": "https://example.com/x"})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert "Not a YouTube URL" in response.json()["detail"]


def test_request_validation_error_shape() -> None:
    response = client.post("/quizzes", json={"count": 0})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_request"
    assert "body.url: Field required" in body["detail"]
    assert "body.count: Input should be greater than or equal to 1" in body["detail"]


def test_unknown_route_and_method_error_shape() -> None:
    assert client.get("/nope").json() == {"code": "not_found", "detail": "Not Found"}
    response = client.get("/summaries")
    assert response.status_code == 405
    assert response.json() == {"code": "method_not_allowed", "detail": "Method Not Allowed"}
