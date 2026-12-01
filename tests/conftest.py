"""Shared fixtures. Tests never touch the network: any socket connect fails loudly."""

import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from yt_learn import llm
from yt_learn.config import Settings, get_settings
from yt_learn.transcripts import Segment

FIXTURES = Path(__file__).parent / "fixtures"


class FakeLLM:
    """Stands in for the real LLM backends: returns queued replies and records each call.

    Queue replies in `replies` (a str, or a Pydantic model sent back as JSON). Every call
    appends its prompt to `prompts` and its schema (or None) to `schemas`.
    """

    def __init__(self) -> None:
        self.replies: list[str | BaseModel] = []
        self.prompts: list[str] = []
        self.schemas: list[type[BaseModel] | None] = []

    def __call__(self, prompt: str, schema: type[BaseModel] | None, settings: Settings) -> str:
        self.prompts.append(prompt)
        self.schemas.append(schema)
        if not self.replies:
            raise AssertionError(f"FakeLLM has no reply queued for prompt: {prompt[:80]!r}")
        reply = self.replies.pop(0)
        return reply.model_dump_json() if isinstance(reply, BaseModel) else reply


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
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    """Route `llm.generate()` to a FakeLLM, whichever provider is configured.

    Only the backends are swapped, so generate()'s own checks (empty reply) still run.
    """
    fake = FakeLLM()
    monkeypatch.setattr(llm, "_gemini", fake)
    monkeypatch.setattr(llm, "_openai", fake)
    return fake


@pytest.fixture
def transcript_segments() -> list[Segment]:
    return [Segment(**s) for s in load_fixture("transcript")]


@pytest.fixture
def playlist_info() -> dict[str, Any]:
    return load_fixture("playlist")


@pytest.fixture
def video_info() -> dict[str, Any]:
    return load_fixture("video_info")
