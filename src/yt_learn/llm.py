"""Generate text with the configured LLM provider."""

import openai
from google import genai
from google.genai import types
from pydantic import BaseModel

from yt_learn.config import Settings, get_settings

GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"
OPENAI_DEFAULT_MODEL = "gpt-5.4-mini"


class LLMConfigError(RuntimeError):
    """The LLM provider is misconfigured (missing API key)."""


class LLMError(RuntimeError):
    """The LLM provider returned no usable output."""


def generate(prompt: str, schema: type[BaseModel] | None = None) -> str:
    """Return the model's reply to `prompt` from the provider selected by `LLM_PROVIDER`.

    With `schema`, the reply is a JSON string matching that Pydantic model; parse it with
    `schema.model_validate_json(...)`. `LLM_MODEL` overrides the provider's default model.
    Raises LLMConfigError for a missing API key and LLMError for an empty reply.
    """
    settings = get_settings()  # LLM_PROVIDER is validated to "gemini" or "openai"
    backend = _gemini if settings.llm_provider == "gemini" else _openai
    text = backend(prompt, schema, settings)
    if not text:
        raise LLMError(f"{settings.llm_provider} returned an empty response")
    return text


def _gemini(prompt: str, schema: type[BaseModel] | None, settings: Settings) -> str | None:
    if not settings.gemini_api_key:
        raise LLMConfigError("GEMINI_API_KEY is not set; add it to your environment or .env")
    config = None
    if schema is not None:
        config = types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=schema
        )
    client = genai.Client(api_key=settings.gemini_api_key)
    response = client.models.generate_content(
        model=settings.llm_model or GEMINI_DEFAULT_MODEL, contents=prompt, config=config
    )
    return response.text


def _openai(prompt: str, schema: type[BaseModel] | None, settings: Settings) -> str | None:
    if not settings.openai_api_key:
        raise LLMConfigError("OPENAI_API_KEY is not set; add it to your environment or .env")
    extra = {"response_format": schema} if schema is not None else {}
    client = openai.OpenAI(api_key=settings.openai_api_key)
    completion = client.chat.completions.parse(
        model=settings.llm_model or OPENAI_DEFAULT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        **extra,
    )
    return completion.choices[0].message.content
