"""Shared fixtures. Tests never touch the network: any socket connect fails loudly."""

import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from yt_learn.config import get_settings
from yt_learn.transcripts import Segment

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(self: socket.socket, address: Any) -> None:
        raise RuntimeError(f"Network access blocked in tests: connect({address!r})")

    monkeypatch.setattr(socket.socket, "connect", blocked)


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point DATA_DIR at a temp dir and reset cached settings around each test."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def transcript_segments() -> list[Segment]:
    return [Segment(**s) for s in load_fixture("transcript")]


@pytest.fixture
def playlist_info() -> dict[str, Any]:
    return load_fixture("playlist")


@pytest.fixture
def video_info() -> dict[str, Any]:
    return load_fixture("video_info")
