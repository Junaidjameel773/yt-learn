"""Streamlit UI tests: the app runs headless via AppTest with `urlopen` faked."""

import io
import json
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.response import addinfourl

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parents[1] / "ui" / "app.py")
URL = "https://www.youtube.com/playlist?list=PL123"


def respond(reply: Any) -> addinfourl:
    """A fake `urlopen` reply: raise exceptions, pass `download()` replies, encode the rest."""
    if isinstance(reply, Exception):
        raise reply
    if isinstance(reply, addinfourl):
        return reply
    return addinfourl(io.BytesIO(json.dumps(reply).encode()), Message(), URL)


def download(body: bytes, filename: str) -> addinfourl:
    headers = Message()
    headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return addinfourl(io.BytesIO(body), headers, URL)


def fake_urlopen(monkeypatch: pytest.MonkeyPatch, reply: Any) -> list[urllib.request.Request]:
    """Make `urlopen` reply with `reply` (see `respond`) to every request."""
    calls: list[urllib.request.Request] = []

    def urlopen(request: urllib.request.Request) -> addinfourl:
        calls.append(request)
        return respond(reply)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return calls


def http_error(code: int, body: bytes, reason: str = "Error") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(URL, code, reason, {}, io.BytesIO(body))  # type: ignore[arg-type]


def load(url: str = URL) -> AppTest:
    app = AppTest.from_file(APP).run()
    app.text_input[0].input(url).run()
    app.button[0].click().run()
    return app


def test_button_disabled_without_url() -> None:
    app = AppTest.from_file(APP).run()
    assert app.button[0].disabled


def test_lists_resolved_videos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_URL", "http://api.test:9000/")
    videos = [{"video_id": "abc", "title": "Intro"}, {"video_id": "def", "title": "Part 2"}]
    calls = fake_urlopen(monkeypatch, {"videos": videos})

    app = load(f"  {URL}  ")

    assert not app.exception and not app.error
    assert calls[0].full_url == "http://api.test:9000/videos/resolve"
    assert json.loads(calls[0].data) == {"url": URL}
    assert app.subheader[0].value == "2 videos"
    lines = [m.value for m in app.markdown]
    assert "1. [Intro](https://www.youtube.com/watch?v=abc)" in lines
    assert "2. [Part 2](https://www.youtube.com/watch?v=def)" in lines


def test_single_video_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_urlopen(monkeypatch, {"videos": [{"video_id": "abc", "title": "Intro"}]})
    assert load().subheader[0].value == "1 video"


def test_api_error_detail_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_urlopen(monkeypatch, http_error(404, b'{"detail": "Video is private"}'))
    app = load()
    assert app.error[0].value == "API error 404: Video is private"
    assert not app.subheader


def test_validation_error_messages_joined(monkeypatch: pytest.MonkeyPatch) -> None:
    body = json.dumps({"detail": [{"msg": "Field required"}, {"msg": "Too short"}]}).encode()
    fake_urlopen(monkeypatch, http_error(422, body))
    assert load().error[0].value == "API error 422: Field required; Too short"


def test_non_json_error_falls_back_to_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_urlopen(monkeypatch, http_error(502, b"<html>Bad gateway</html>", "Bad Gateway"))
    assert load().error[0].value == "API error 502: Bad Gateway"


def test_unreachable_api(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_urlopen(monkeypatch, urllib.error.URLError("Connection refused"))
    app = load()
    assert app.error[0].value == (
        "Cannot reach the API at http://localhost:8000/videos/resolve: Connection refused"
    )


def test_error_clears_previous_videos(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_urlopen(monkeypatch, {"videos": [{"video_id": "abc", "title": "Intro"}]})
    app = load()
    assert app.subheader

    fake_urlopen(monkeypatch, http_error(404, b'{"detail": "gone"}'))
    app.button[0].click().run()
    assert app.error and not app.subheader


VIDEO_URL = "https://youtu.be/abc"
SUMMARY = {
    "overview": "All about intros.",
    "key_points": ["Point one", "Point two"],
    "sections": [{"title": "Start", "start": 0.0}, {"title": "Deep dive", "start": 75.5}],
}
PLAYLIST_SUMMARY = {
    "overview": "A short course.",
    "themes": ["Basics"],
    "videos": [
        {"video_id": "abc", "title": "Intro", "one_liner": "Starts here."},
        {"video_id": "def", "title": "Part 2", "one_liner": "Goes on."},
    ],
    "learning_order": ["def", "abc"],
}
QUIZ = {
    "questions": [
        {"question": "Q1?", "options": ["A", "B"], "answer": 1, "explanation": "B is right."},
        {"question": "Q2?", "options": ["C", "D"], "answer": 0, "explanation": "C is right."},
    ]
}
CARDS = [{"front": "What is X?", "back": "X is Y.", "video_id": "abc", "start": 42.0}]
ONE_VIDEO = {"videos": [{"video_id": "abc", "title": "Intro"}]}
TWO_VIDEOS = {
    "videos": [{"video_id": "abc", "title": "Intro"}, {"video_id": "def", "title": "Part 2"}]
}


def fake_api(
    monkeypatch: pytest.MonkeyPatch, replies: dict[str, Any]
) -> list[urllib.request.Request]:
    """Like `fake_urlopen`, but the reply is picked by request path."""
    calls: list[urllib.request.Request] = []

    def urlopen(request: urllib.request.Request) -> addinfourl:
        calls.append(request)
        return respond(replies[urllib.parse.urlparse(request.full_url).path])

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return calls


def click(app: AppTest, label: str) -> AppTest:
    return next(b for b in app.button if b.label == label).click().run()


def markdown(app: AppTest) -> str:
    return "\n".join(m.value for m in app.markdown)


def scores(app: AppTest) -> list[str]:
    return [s.value for s in app.subheader if s.value.startswith("Score")]


def test_no_tabs_before_videos_load() -> None:
    assert not AppTest.from_file(APP).run().tabs


def test_video_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/summaries": SUMMARY})
    app = click(load(VIDEO_URL), "Generate summary")

    assert not app.exception and not app.error
    assert [t.label for t in app.tabs] == ["Summary", "Quiz", "Flashcards", "Export"]
    assert json.loads(calls[-1].data) == {"url": VIDEO_URL}
    text = markdown(app)
    assert "All about intros." in text
    assert "- Point one\n- Point two" in text
    assert "- [1:15](https://youtu.be/abc?t=75) Deep dive" in text


def test_playlist_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_api(monkeypatch, {"/videos/resolve": TWO_VIDEOS, "/summaries": PLAYLIST_SUMMARY})
    text = markdown(click(load(), "Generate summary"))
    assert "- Basics" in text
    assert "- **Part 2**: Goes on." in text
    assert "1. Part 2\n1. Intro" in text


def test_quiz_score_and_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/quizzes": QUIZ})
    app = click(load(VIDEO_URL), "Generate quiz")
    assert calls[-1].full_url.endswith("/quizzes")
    assert not scores(app) and not app.caption

    app.radio(key="answer_1").set_value(1)
    app.radio(key="answer_2").set_value(1)
    app = click(app.run(), "Check answers")

    assert scores(app) == ["Score: 1/2"]
    captions = [c.value for c in app.caption]
    assert "Correct. B is right." in captions
    assert "Wrong. Answer: C. C is right." in captions
    assert app.radio(key="answer_1").disabled

    app = click(app, "Try again")
    assert app.radio(key="answer_1").value is None
    assert not scores(app)


def test_unanswered_question_counts_as_wrong(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/quizzes": QUIZ})
    app = click(click(load(VIDEO_URL), "Generate quiz"), "Check answers")
    assert scores(app) == ["Score: 0/2"]


def test_flashcards(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/flashcards": CARDS})
    app = click(load(VIDEO_URL), "Generate flashcards")
    assert [e.label for e in app.expander] == ["What is X?"]
    assert "X is Y.\n\n[0:42](https://youtu.be/abc?t=42)" in markdown(app)


def test_results_kept_until_new_load(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = {"/videos/resolve": ONE_VIDEO, "/summaries": SUMMARY, "/flashcards": CARDS}
    fake_api(monkeypatch, replies)
    app = click(click(load(VIDEO_URL), "Generate summary"), "Generate flashcards")
    assert "All about intros." in markdown(app) and app.expander

    app = click(app, "Load videos")
    assert "All about intros." not in markdown(app) and not app.expander


def test_generation_error_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    error = http_error(503, b'{"detail": "GEMINI_API_KEY is not set"}')
    fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/summaries": error})
    app = click(load(VIDEO_URL), "Generate summary")
    assert app.error[0].value == "API error 503: GEMINI_API_KEY is not set"


def record_downloads(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record the arguments of every `st.download_button` call (the AppTest proto hides data)."""
    calls: list[dict[str, Any]] = []
    original = st.download_button

    def download_button(label: str, data: Any, **kwargs: Any) -> bool:
        calls.append({"label": label, "data": data, **kwargs})
        return original(label, data, **kwargs)

    monkeypatch.setattr(st, "download_button", download_button)
    return calls


@pytest.mark.parametrize(
    ("label", "path", "filename", "mime"),
    [
        ("Markdown notes", "/exports/markdown", "my-notes.md", "text/markdown"),
        ("Anki deck", "/exports/anki", "intro.apkg", "application/apkg"),
    ],
)
def test_export_download(
    monkeypatch: pytest.MonkeyPatch, label: str, path: str, filename: str, mime: str
) -> None:
    body = b"PK\x03\x04 binary \xff\x00 file"
    calls = fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, path: download(body, filename)})
    downloads = record_downloads(monkeypatch)

    app = load(VIDEO_URL)
    assert not app.get("download_button")
    app = click(app, f"Generate {label}")

    assert not app.exception and not app.error
    assert calls[-1].full_url == f"http://localhost:8000{path}"
    assert json.loads(calls[-1].data) == {"url": VIDEO_URL}
    assert [b.label for b in app.get("download_button")] == [f"Download {filename}"]
    assert downloads[-1]["data"] == body
    assert downloads[-1]["file_name"] == filename
    assert downloads[-1]["mime"] == mime


def test_export_without_filename_uses_label(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = addinfourl(io.BytesIO(b"# Notes"), Message(), URL)
    fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/exports/markdown": reply})
    app = click(load(VIDEO_URL), "Generate Markdown notes")
    assert [b.label for b in app.get("download_button")] == ["Download Markdown notes"]


def test_export_error_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    error = http_error(404, b'{"detail": "No transcript"}')
    fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/exports/anki": error})
    app = click(load(VIDEO_URL), "Generate Anki deck")
    assert app.error[0].value == "API error 404: No transcript"
    assert not app.get("download_button")


def test_exports_cleared_on_new_load(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = download(b"# Notes", "intro.md")
    fake_api(monkeypatch, {"/videos/resolve": ONE_VIDEO, "/exports/markdown": reply})
    app = click(load(VIDEO_URL), "Generate Markdown notes")
    assert app.get("download_button")
    assert not click(app, "Load videos").get("download_button")
