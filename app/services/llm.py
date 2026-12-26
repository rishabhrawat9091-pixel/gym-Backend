"""Swappable LLM provider interface and AsyncGroq implementation."""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import AsyncIterator, Dict, List

import groq
from groq import AsyncGroq

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

FALLBACK_CHAT_MESSAGE = (
    "I'm having trouble reaching the AI trainer right now. "
    "Please try again in a moment, or focus on your planned warm-up and hydration."
)


@dataclass
class LLMResult:
    """Result from a non-streaming LLM completion."""

    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    is_fallback: bool = False


class LLMProvider(ABC):
    """Abstract swappable interface for all LLM calls."""

    @abstractmethod
    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
    ) -> AsyncIterator[str]:
        """Yield response text chunks for SSE streaming."""
        raise NotImplementedError

    @abstractmethod
    async def generate_json(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.4,
    ) -> LLMResult:
        """Generate a JSON-formatted completion."""
        raise NotImplementedError

    @abstractmethod
    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.5,
    ) -> LLMResult:
        """Generate a plain-text completion (used by Boss Bot summaries)."""
        raise NotImplementedError


class GroqLLMProvider(LLMProvider):
    """AsyncGroq implementation targeting openai/gpt-oss-120b."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.GROQ_API_KEY
        self.model = model or settings.GROQ_MODEL
        self.client = AsyncGroq(api_key=self.api_key or "missing-key", timeout=30.0)

    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
    ) -> AsyncIterator[str]:
        if not self.api_key:
            yield FALLBACK_CHAT_MESSAGE
            return
        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                max_completion_tokens=2048,
                top_p=1,
                temperature=temperature,
                reasoning_effort="medium",
                include_reasoning=False,
                stream=True,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except (asyncio.TimeoutError, groq.APITimeoutError, groq.RateLimitError, groq.APIError) as exc:
            logger.warning("Groq stream fallback triggered", extra={"extra_data": {"error": type(exc).__name__}})
            yield FALLBACK_CHAT_MESSAGE
        except Exception as exc:
            logger.error("Unexpected LLM stream error", extra={"extra_data": {"error": type(exc).__name__}})
            yield FALLBACK_CHAT_MESSAGE

    async def generate_json(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.4,
    ) -> LLMResult:
        return await self._complete(
            messages=messages,
            temperature=temperature,
            response_format={"type": "json_object"},
        )

    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.5,
    ) -> LLMResult:
        return await self._complete(
            messages=messages,
            temperature=temperature,
            response_format=None,
        )

    async def _complete(
        self,
        messages: List[Dict[str, str]],
        temperature: float,
        response_format: Dict[str, str] | None,
    ) -> LLMResult:
        if not self.api_key:
            return LLMResult(content=FALLBACK_CHAT_MESSAGE, is_fallback=True)
        try:
            kwargs: Dict[str, object] = {
                "model": self.model,
                "messages": messages,
                "max_completion_tokens": 2048,
                "top_p": 1,
                "temperature": temperature,
                "reasoning_effort": "medium",
                "include_reasoning": False,
                "stream": False,
            }
            if response_format is not None:
                kwargs["response_format"] = response_format

            response = await self.client.chat.completions.create(**kwargs)  # type: ignore[arg-type]
            content = response.choices[0].message.content or ""
            usage = getattr(response, "usage", None)
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
            return LLMResult(
                content=content,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                is_fallback=False,
            )
        except (asyncio.TimeoutError, groq.APITimeoutError, groq.RateLimitError, groq.APIError) as exc:
            logger.warning("Groq completion fallback triggered", extra={"extra_data": {"error": type(exc).__name__}})
            return LLMResult(content=FALLBACK_CHAT_MESSAGE, is_fallback=True)
        except Exception as exc:
            logger.error("Unexpected LLM completion error", extra={"extra_data": {"error": type(exc).__name__}})
            return LLMResult(content=FALLBACK_CHAT_MESSAGE, is_fallback=True)


def get_llm_provider() -> LLMProvider:
    """FastAPI dependency returning the configured LLM provider."""
    return GroqLLMProvider()
