"""Async Ollama HTTP client."""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx
import structlog

from utils.retry import retry_async

logger = structlog.get_logger(__name__)


@dataclass
class OllamaResponse:
    text: str
    model: str
    tokens_used: int
    latency_ms: int


class OllamaError(Exception):
    pass


class OllamaClient:
    def __init__(self, url: str, model: str, timeout_s: int = 60, retries: int = 2) -> None:
        self._url = url.rstrip("/")
        self._model = model
        self._timeout = timeout_s
        self._retries = retries

    async def generate(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.5,
        max_tokens: int = 500,
        model: str | None = None,
    ) -> OllamaResponse:
        """Send a chat completion request to Ollama and return the response."""
        target_model = model or self._model

        async def _call() -> OllamaResponse:
            start = time.monotonic()
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._url}/api/chat",
                    json={
                        "model": target_model,
                        "messages": messages,
                        "stream": False,
                        "options": {
                            "temperature": temperature,
                            "num_predict": max_tokens,
                        },
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            elapsed_ms = int((time.monotonic() - start) * 1000)
            content = data.get("message", {}).get("content", "")
            tokens = (
                data.get("prompt_eval_count", 0) + data.get("eval_count", 0)
            )
            return OllamaResponse(
                text=content.strip(),
                model=target_model,
                tokens_used=tokens,
                latency_ms=elapsed_ms,
            )

        try:
            return await retry_async(_call, retries=self._retries, base_delay=1.0)
        except Exception as exc:
            logger.error("ollama_request_failed", error=str(exc), model=target_model)
            raise OllamaError(f"Ollama unavailable: {exc}") from exc

    async def classify(self, message: str, prompt_template: str) -> str:
        """Run a cheap single-turn classification prompt. Returns the label string."""
        prompt = prompt_template.replace("{message}", message)
        resp = await self.generate(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=20,
        )
        # Take the first word, lowercase, strip punctuation
        return resp.text.split()[0].strip(".,!?:;").lower() if resp.text else "unknown"

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(f"{self._url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False
