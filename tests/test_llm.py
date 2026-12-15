from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from yt_learn import llm


class Answer(BaseModel):
    text: str


@pytest.fixture(autouse=True)
def llm_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # no stray .env from the repo
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the Gemini SDK client with a mock."""
    mock = MagicMock()
    mock.models.generate_content.return_value.text = "hello"
    client_cls = MagicMock(return_value=mock)
    monkeypatch.setattr(llm.genai, "Client", client_cls)
    mock.client_cls = client_cls
    return mock


@pytest.fixture
def openai_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Select the OpenAI provider and replace its SDK client with a mock."""
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    mock = MagicMock()
    mock.chat.completions.parse.return_value.choices[0].message.content = "hello"
    client_cls = MagicMock(return_value=mock)
    monkeypatch.setattr(llm.openai, "OpenAI", client_cls)
    mock.client_cls = client_cls
    return mock


def test_generate_plain_text(client: MagicMock) -> None:
    assert llm.generate("Say hello") == "hello"
    client.client_cls.assert_called_once_with(api_key="gemini-key")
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


def test_empty_response_raises(client: MagicMock) -> None:
    client.models.generate_content.return_value.text = None
    with pytest.raises(llm.LLMError, match="empty"):
        llm.generate("hi")


def test_openai_selected_by_provider(openai_client: MagicMock, client: MagicMock) -> None:
    assert llm.generate("Say hello") == "hello"
    openai_client.client_cls.assert_called_once_with(api_key="openai-key", max_retries=0)
    openai_client.chat.completions.parse.assert_called_once_with(
        model=llm.OPENAI_DEFAULT_MODEL, messages=[{"role": "user", "content": "Say hello"}]
    )
    client.client_cls.assert_not_called()


def test_openai_uses_model_override(
    openai_client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_MODEL", "gpt-custom")
    llm.generate("hi")
    assert openai_client.chat.completions.parse.call_args.kwargs["model"] == "gpt-custom"


def test_openai_with_schema_requests_json(openai_client: MagicMock) -> None:
    openai_client.chat.completions.parse.return_value.choices[0].message.content = '{"text": "hi"}'
    out = llm.generate("hi", schema=Answer)
    assert openai_client.chat.completions.parse.call_args.kwargs["response_format"] is Answer
    assert Answer.model_validate_json(out) == Answer(text="hi")


def test_openai_missing_key_raises_config_error(
    openai_client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(llm.LLMConfigError, match="OPENAI_API_KEY"):
        llm.generate("hi")
    openai_client.client_cls.assert_not_called()


def test_openai_empty_response_raises(openai_client: MagicMock) -> None:
    openai_client.chat.completions.parse.return_value.choices[0].message.content = None
    with pytest.raises(llm.LLMError, match="openai returned an empty response"):
        llm.generate("hi")
