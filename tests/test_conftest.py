import socket

import pytest
from pydantic import BaseModel

from conftest import FakeLLM
from yt_learn import llm


class Answer(BaseModel):
    text: str


def test_network_is_blocked() -> None:
    with socket.socket() as sock, pytest.raises(RuntimeError, match="Network access blocked"):
        sock.connect(("127.0.0.1", 9))


@pytest.mark.parametrize("provider", ["gemini", "openai"])
def test_fake_llm_replaces_any_provider_without_keys(
    fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    fake_llm.replies.append("canned")

    assert llm.generate("hi") == "canned"


def test_fake_llm_returns_replies_in_order_and_records_calls(fake_llm: FakeLLM) -> None:
    fake_llm.replies += ["first", Answer(text="second")]

    assert llm.generate("one") == "first"
    reply = llm.generate("two", schema=Answer)

    assert Answer.model_validate_json(reply) == Answer(text="second")
    assert fake_llm.prompts == ["one", "two"]
    assert fake_llm.schemas == [None, Answer]


def test_fake_llm_fails_loudly_when_no_reply_queued(fake_llm: FakeLLM) -> None:
    with pytest.raises(AssertionError, match="no reply queued"):
        llm.generate("unexpected")


def test_fake_llm_empty_reply_still_hits_generate_check(fake_llm: FakeLLM) -> None:
    fake_llm.replies.append("")

    with pytest.raises(llm.LLMError, match="empty response"):
        llm.generate("hi")
