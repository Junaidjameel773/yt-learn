"""Generate text with the configured LLM provider."""

from google import genai
from google.genai import types
from pydantic import BaseModel

from yt_learn.config import get_settings

GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"


class LLMConfigError(RuntimeError):
    """The LLM provider is misconfigured (unknown provider or missing API key)."""


class LLMError(RuntimeError):
    """The LLM provider returned no usable output."""


def generate(prompt: str, schema: type[BaseModel] | None = None) -> str:
    """Return the model's reply to `prompt` from the provider selected by `LLM_PROVIDER`.

    With `schema`, the reply is a JSON string matching that Pydantic model; parse it with
    `schema.model_validate_json(...)`. `LLM_MODEL` overrides the provider's default model.
    Raises LLMConfigError for a missing API key and LLMError for an empty reply.
    """
    settings = get_settings()
    if settings.llm_provider != "gemini":
        raise LLMConfigError(f"LLM_PROVIDER {settings.llm_provider!r} is not supported yet")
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
    if not response.text:
        raise LLMError("Gemini returned an empty response")
    return response.text
