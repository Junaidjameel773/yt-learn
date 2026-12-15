"""Generate text with the configured LLM provider, and cache generated results on disk."""

import functools
import hashlib
import inspect
import json
import logging
import time
from collections.abc import Callable
from typing import TypeVar, get_type_hints

import openai
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic_core import to_jsonable_python

from yt_learn.config import Settings, get_settings

log = logging.getLogger(__name__)

GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"
OPENAI_DEFAULT_MODEL = "gpt-5.4-mini"
RETRY_DELAYS = (1, 2, 4, 8)  # seconds to wait before each retry of a rate-limited request

F = TypeVar("F", bound=Callable)


class LLMConfigError(RuntimeError):
    """The LLM provider is misconfigured (missing API key)."""


class LLMError(RuntimeError):
    """The LLM provider failed or returned no usable output."""


class LLMRateLimitError(LLMError):
    """The LLM provider still rate-limited the request after every retry."""


def generate(prompt: str, schema: type[BaseModel] | None = None) -> str:
    """Return the model's reply to `prompt` from the provider selected by `LLM_PROVIDER`.

    With `schema`, the reply is a JSON string matching that Pydantic model; parse it with
    `schema.model_validate_json(...)`. `LLM_MODEL` overrides the provider's default model.
    Rate-limited (HTTP 429) requests are retried after each delay in RETRY_DELAYS.
    Raises LLMConfigError for a missing API key, LLMRateLimitError when the retries run out,
    and LLMError for any other provider failure or an empty reply.
    """
    settings = get_settings()  # LLM_PROVIDER is validated to "gemini" or "openai"
    backend = _gemini if settings.llm_provider == "gemini" else _openai
    provider = settings.llm_provider
    for delay in (*RETRY_DELAYS, None):
        try:
            text = backend(prompt, schema, settings)
            break
        except (openai.APIError, genai_errors.APIError) as exc:
            rate_limited = isinstance(exc, openai.RateLimitError) or (
                isinstance(exc, genai_errors.APIError) and exc.code == 429
            )
            if not rate_limited:
                raise LLMError(f"{provider} request failed: {exc}") from exc
            if delay is None:
                raise LLMRateLimitError(
                    f"{provider} rate limit still hit after {len(RETRY_DELAYS)} retries"
                ) from exc
            log.warning("%s rate limit hit; retrying in %ss", provider, delay)
            time.sleep(delay)
    if not text:
        raise LLMError(f"{settings.llm_provider} returned an empty response")
    return text


def cached(task: str) -> Callable[[F], F]:
    """Cache a generator's result on disk so the same request calls the LLM only once.

    The key covers `task`, the provider, the model, every argument of the call (defaults
    included), and the settings that change generated output (`TRANSCRIPT_LANGUAGES`,
    `CHUNK_CHARS`). Entries live in `DATA_DIR/llm/<task>/<sha256>.json`. Errors are not
    cached; a corrupt entry is logged, regenerated, and overwritten.
    """

    def decorate(fn: F) -> F:
        signature = inspect.signature(fn)
        adapter = TypeAdapter(get_type_hints(fn)["return"])

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            settings = get_settings()
            call = signature.bind(*args, **kwargs)
            call.apply_defaults()
            default_model = (
                GEMINI_DEFAULT_MODEL if settings.llm_provider == "gemini" else OPENAI_DEFAULT_MODEL
            )
            key = {
                "task": task,
                "provider": settings.llm_provider,
                "model": settings.llm_model or default_model,
                "arguments": call.arguments,
                "transcript_languages": settings.transcript_languages,
                "chunk_chars": settings.chunk_chars,
            }
            raw_key = json.dumps(to_jsonable_python(key), sort_keys=True).encode()
            path = settings.data_dir / "llm" / task / f"{hashlib.sha256(raw_key).hexdigest()}.json"

            try:
                return adapter.validate_json(path.read_bytes())
            except FileNotFoundError:
                pass
            except ValidationError as exc:
                log.warning("Ignoring corrupt LLM cache %s: %s", path, exc)

            result = fn(*args, **kwargs)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(adapter.dump_json(result))
            return result

        return wrapper

    return decorate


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
    client = openai.OpenAI(api_key=settings.openai_api_key, max_retries=0)  # generate() retries
    completion = client.chat.completions.parse(
        model=settings.llm_model or OPENAI_DEFAULT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        **extra,
    )
    return completion.choices[0].message.content
