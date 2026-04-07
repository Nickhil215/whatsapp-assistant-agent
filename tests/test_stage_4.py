"""Tests for Stage 4 — LLM Generation."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from pipeline.context import PipelineContext
from pipeline.stage_4_llm import LLMCaller
from services.ollama_client import OllamaClient, OllamaError, OllamaResponse
from tests.conftest import make_message


@pytest.fixture()
def ctx_with_messages() -> PipelineContext:
    ctx = PipelineContext(raw_message=make_message())
    ctx.message_id = 1
    ctx.classification = "question"
    ctx.assembled_messages = [
        {"role": "system", "content": "You are Alex."},
        {"role": "user", "content": "what time tomorrow?"},
    ]
    return ctx


class TestLLMCaller:
    async def test_successful_generation(self, mock_ollama, agent_config, ctx_with_messages):
        caller = LLMCaller(mock_ollama, agent_config)
        ctx = await caller.run(ctx_with_messages)

        assert ctx.generated_reply == "sounds good, I'll be there"
        assert ctx.llm_model == "llama3"
        assert ctx.llm_tokens == 42
        assert ctx.llm_latency_ms == 250
        assert not ctx.llm_failed

    async def test_temperature_override_applied(self, mock_ollama, agent_config, ctx_with_messages):
        agent_config.ollama.temperature_overrides = {"question": 0.2}
        caller = LLMCaller(mock_ollama, agent_config)
        await caller.run(ctx_with_messages)

        call_kwargs = mock_ollama.generate.call_args.kwargs
        assert call_kwargs["temperature"] == 0.2

    async def test_ollama_failure_marks_failed(self, agent_config, ctx_with_messages):
        ollama = MagicMock(spec=OllamaClient)
        ollama.generate = AsyncMock(side_effect=OllamaError("connection refused"))

        caller = LLMCaller(ollama, agent_config)
        ctx = await caller.run(ctx_with_messages)

        assert ctx.llm_failed
        assert ctx.generated_reply is None
        assert "connection refused" in (ctx.error or "")

    async def test_uses_default_temperature_for_unknown_label(
        self, mock_ollama, agent_config, ctx_with_messages
    ):
        ctx_with_messages.classification = "unknown"
        agent_config.ollama.temperature = 0.77
        caller = LLMCaller(mock_ollama, agent_config)
        await caller.run(ctx_with_messages)

        call_kwargs = mock_ollama.generate.call_args.kwargs
        assert call_kwargs["temperature"] == 0.77
