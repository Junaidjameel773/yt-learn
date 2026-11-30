from unittest.mock import patch

from fastapi.testclient import TestClient
from yt_dlp.utils import DownloadError

from yt_learn import __version__
from yt_learn.api import app
from yt_learn.playlists import PlaylistVideo, VideoInfo, VideoUnavailable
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
