import logging
from datetime import date
from unittest.mock import patch

import pytest
from yt_dlp.utils import DownloadError

from yt_learn.playlists import (
    PlaylistVideo,
    VideoInfo,
    VideoUnavailable,
    get_video_info,
    resolve_playlist,
)

PL = "PLx0sYbCqOb8TBPRdmBHs5Iftvv9TPboYG"


@patch("yt_learn.playlists.YoutubeDL")
def test_resolve_playlist(ydl_cls, playlist_info, caplog: pytest.LogCaptureFixture) -> None:
    ydl = ydl_cls.return_value.__enter__.return_value
    ydl.extract_info.return_value = playlist_info

    with caplog.at_level(logging.INFO, logger="yt_learn.playlists"):
        videos = resolve_playlist(PL)

    assert videos == [
        PlaylistVideo("aaaaaaaaaaa", "Intro", 120.0),
        PlaylistVideo("ccccccccccc", "Part 2", None),
        PlaylistVideo("eeeeeeeeeee", "Outro", 60),
    ]
    assert len([r for r in caplog.records if "Skipping" in r.message]) == 3

    opts = ydl_cls.call_args.args[0]
    assert opts["extract_flat"] == "in_playlist"
    ydl.extract_info.assert_called_once_with(
        f"https://www.youtube.com/playlist?list={PL}", download=False
    )


@patch("yt_learn.playlists.YoutubeDL")
def test_empty_playlist(ydl_cls) -> None:
    ydl_cls.return_value.__enter__.return_value.extract_info.return_value = {"entries": []}
    assert resolve_playlist(PL) == []


VID = "dQw4w9WgXcQ"


@patch("yt_learn.playlists.YoutubeDL")
def test_get_video_info(ydl_cls, video_info) -> None:
    ydl = ydl_cls.return_value.__enter__.return_value
    ydl.extract_info.return_value = video_info

    assert get_video_info(VID) == VideoInfo(
        VID, "Never Gonna Give You Up", "Rick Astley", 212, date(2009, 10, 25)
    )
    ydl.extract_info.assert_called_once_with(
        f"https://www.youtube.com/watch?v={VID}", download=False
    )
    assert ydl_cls.call_args.args[0]["skip_download"] is True


@patch("yt_learn.playlists.YoutubeDL")
def test_get_video_info_missing_fields(ydl_cls) -> None:
    ydl_cls.return_value.__enter__.return_value.extract_info.return_value = {
        "id": VID,
        "uploader": "Someone",
    }
    assert get_video_info(VID) == VideoInfo(VID, "", "Someone", None, None)


@patch("yt_learn.playlists.YoutubeDL")
def test_get_video_info_unavailable(ydl_cls) -> None:
    error = DownloadError("ERROR: Private video")
    ydl_cls.return_value.__enter__.return_value.extract_info.side_effect = error
    with pytest.raises(VideoUnavailable, match=VID) as info:
        get_video_info(VID)
    assert info.value.video_id == VID
    assert info.value.__cause__ is error
