"""Stage 4 — LLM Generation.

Sends the assembled context to Ollama and captures the response.
"""

from __future__ import annotations

import structlog

from pipeline.context import PipelineContext
from services.config_loader import AgentConfig
from services.ollama_client import OllamaClient, OllamaError

logger = structlog.get_logger(__name__)


class LLMCaller:
    def __init__(self, ollama: OllamaClient, agent_config: AgentConfig) -> None:
        self._ollama = ollama
        self._cfg = agent_config

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        log = logger.bind(message_id=ctx.message_id, classification=ctx.classification)

        # Pick temperature for this classification
        temp_overrides = self._cfg.ollama.temperature_overrides
        temperature = temp_overrides.get(
            ctx.classification or "unknown",
            self._cfg.ollama.temperature,
        )

        try:
            result = await self._ollama.generate(
                messages=ctx.assembled_messages,
                temperature=temperature,
                max_tokens=self._cfg.ollama.max_tokens,
            )
            ctx.generated_reply = result.text
            ctx.llm_model = result.model
            ctx.llm_tokens = result.tokens_used
            ctx.llm_latency_ms = result.latency_ms
            ctx.llm_failed = False

            log.info(
                "llm_response_received",
                model=result.model,
                tokens=result.tokens_used,
                latency_ms=result.latency_ms,
                reply_len=len(result.text),
            )

        except OllamaError as exc:
            ctx.llm_failed = True
            ctx.error = str(exc)
            log.error("llm_failed", error=str(exc))

        return ctx
