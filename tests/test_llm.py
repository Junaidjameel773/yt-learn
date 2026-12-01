from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from yt_learn import llm


class Answer(BaseModel):
    text: str


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> MagicMock:
    """Configure Gemini with a fake key and replace the SDK client with a mock."""
    monkeypatch.chdir(tmp_path)  # no stray .env from the repo
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    mock = MagicMock()
    mock.models.generate_content.return_value.text = "hello"
    client_cls = MagicMock(return_value=mock)
    monkeypatch.setattr(llm.genai, "Client", client_cls)
    mock.client_cls = client_cls
    return mock


def test_generate_plain_text(client: MagicMock) -> None:
    assert llm.generate("Say hello") == "hello"
    client.client_cls.assert_called_once_with(api_key="test-key")
    client.models.generate_content.assert_called_once_with(
        model=llm.GEMINI_DEFAULT_MODEL, contents="Say hello", config=None
    )


def test_generate_uses_model_override(client: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "gemini-custom")
    llm.generate("hi")
    assert client.models.generate_content.call_args.kwargs["model"] == "gemini-custom"


def test_generate_with_schema_requests_json(client: MagicMock) -> None:
    client.models.generate_content.return_value.text = '{"text": "hi"}'
    out = llm.generate("hi", schema=Answer)
    config = client.models.generate_content.call_args.kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_schema is Answer
    assert Answer.model_validate_json(out) == Answer(text="hi")


def test_missing_key_raises_config_error(
    client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(llm.LLMConfigError, match="GEMINI_API_KEY"):
        llm.generate("hi")
    client.client_cls.assert_not_called()


def test_unsupported_provider_raises_config_error(
    client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(llm.LLMConfigError, match="openai"):
        llm.generate("hi")


def test_empty_response_raises(client: MagicMock) -> None:
    client.models.generate_content.return_value.text = None
    with pytest.raises(llm.LLMError, match="empty"):
        llm.generate("hi")
