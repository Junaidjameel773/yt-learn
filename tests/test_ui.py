"""Streamlit UI tests: the app runs headless via AppTest with `urlopen` faked."""

import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parents[1] / "ui" / "app.py")
URL = "https://www.youtube.com/playlist?list=PL123"


def fake_urlopen(monkeypatch: pytest.MonkeyPatch, reply: Any) -> list[urllib.request.Request]:
    """Make `urlopen` return `reply` as JSON, or raise it if it is an exception."""
    calls: list[urllib.request.Request] = []

    def urlopen(request: urllib.request.Request) -> io.BytesIO:
        calls.append(request)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps(reply).encode())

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
