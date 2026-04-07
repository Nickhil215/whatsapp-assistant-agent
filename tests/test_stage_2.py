"""Tests for Stage 2 — Classification."""

from __future__ import annotations

import pytest

from pipeline.context import PipelineContext
from pipeline.stage_2_classify import Classifier
from tests.conftest import make_message


@pytest.fixture()
def classifier(classifiers_config, mock_ollama, queries):
    return Classifier(classifiers_config, mock_ollama, queries)


@pytest.fixture()
def ctx_with_message_id(queries, inbound_message) -> PipelineContext:
    """Context where Stage 1 has already run (message stored in DB)."""
    queries.upsert_contact(inbound_message.sender_id, inbound_message.sender_name)
    msg_id = queries.store_message(
        contact_id=inbound_message.sender_id,
        direction="inbound",
        body=inbound_message.text,
        wa_message_id=inbound_message.wa_message_id,
    )
    ctx = PipelineContext(raw_message=inbound_message)
    ctx.message_id = msg_id
    return ctx


class TestRuleBasedClassification:
    async def test_greeting_classified(self, classifier, ctx_with_message_id):
        ctx_with_message_id.raw_message = make_message(text="hey")
        ctx = await classifier.run(ctx_with_message_id)
        assert ctx.classification == "greeting"
        assert ctx.classification_source == "rules"

    async def test_urgent_classified(self, classifier, ctx_with_message_id):
        ctx_with_message_id.raw_message = make_message(text="this is urgent please reply")
        ctx = await classifier.run(ctx_with_message_id)
        assert ctx.classification == "urgent"
        assert ctx.priority == "high"

    async def test_unknown_falls_through_to_llm(self, classifier, ctx_with_message_id, mock_ollama):
        mock_ollama.classify.return_value = "personal"
        ctx_with_message_id.raw_message = make_message(text="just wanted to say thanks for yesterday")
        ctx = await classifier.run(ctx_with_message_id)
        assert ctx.classification == "personal"
        assert ctx.classification_source == "llm"
        mock_ollama.classify.assert_called_once()


class TestLLMFallback:
    async def test_llm_failure_defaults_to_unknown(self, classifiers_config, queries):
        from services.ollama_client import OllamaError
        from unittest.mock import AsyncMock, MagicMock
        from services.ollama_client import OllamaClient

        ollama = MagicMock(spec=OllamaClient)
        ollama.classify = AsyncMock(side_effect=OllamaError("timeout"))

        clf = Classifier(classifiers_config, ollama, queries)
        msg = make_message(wa_id="llm_fail_001", text="just some random text here")
        queries.upsert_contact(msg.sender_id)
        mid = queries.store_message(msg.sender_id, "inbound", msg.text, msg.wa_message_id)
        ctx = PipelineContext(raw_message=msg)
        ctx.message_id = mid

        result = await clf.run(ctx)
        assert result.classification == "unknown"
