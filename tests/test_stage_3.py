"""Tests for Stage 3 — Context Assembly."""

from __future__ import annotations

import pytest

from pipeline.context import PipelineContext
from pipeline.stage_3_context import ContextBuilder
from tests.conftest import make_message


@pytest.fixture()
def builder(queries, agent_config, persona):
    return ContextBuilder(queries, agent_config, persona)


@pytest.fixture()
def ctx_classified(queries) -> PipelineContext:
    msg = make_message(text="what time are we meeting tomorrow?")
    queries.upsert_contact(msg.sender_id, msg.sender_name)
    mid = queries.store_message(msg.sender_id, "inbound", msg.text, msg.wa_message_id)
    ctx = PipelineContext(raw_message=msg)
    ctx.message_id = mid
    ctx.classification = "question"
    ctx.priority = "normal"
    return ctx


class TestContextAssembly:
    async def test_produces_message_list(self, builder, ctx_classified):
        ctx = await builder.run(ctx_classified)
        assert len(ctx.assembled_messages) >= 2  # system + user
        assert ctx.assembled_messages[0]["role"] == "system"
        assert ctx.assembled_messages[-1]["role"] == "user"
        assert ctx.assembled_messages[-1]["content"] == ctx_classified.raw_message.text

    async def test_system_prompt_contains_persona_name(self, builder, ctx_classified, persona):
        ctx = await builder.run(ctx_classified)
        system = ctx.assembled_messages[0]["content"]
        assert persona.name in system

    async def test_system_prompt_contains_rules(self, builder, ctx_classified, persona):
        ctx = await builder.run(ctx_classified)
        system = ctx.assembled_messages[0]["content"]
        assert persona.rules[0] in system

    async def test_contact_notes_in_system_prompt(self, builder, queries):
        msg = make_message(wa_id="notes_001")
        queries.upsert_contact(
            msg.sender_id, msg.sender_name, notes="This is my manager. Be formal."
        )
        mid = queries.store_message(msg.sender_id, "inbound", msg.text, msg.wa_message_id)
        ctx = PipelineContext(raw_message=msg)
        ctx.message_id = mid
        ctx.contact_notes = "This is my manager. Be formal."

        result = await builder.run(ctx)
        system = result.assembled_messages[0]["content"]
        assert "manager" in system

    async def test_history_included(self, builder, queries):
        msg = make_message(wa_id="hist_002", text="how about now?")
        queries.upsert_contact(msg.sender_id)
        queries.store_message(msg.sender_id, "inbound", "can we meet tomorrow?", "hist_001")
        queries.store_message(msg.sender_id, "outbound", "sure, what time works?")
        mid = queries.store_message(msg.sender_id, "inbound", msg.text, msg.wa_message_id)

        ctx = PipelineContext(raw_message=msg)
        ctx.message_id = mid
        result = await builder.run(ctx)
        # Should have system + 2 history + current user msg
        assert len(result.assembled_messages) >= 4

    async def test_token_budget_truncates_history(self, queries, agent_config, persona):
        agent_config.pipeline.max_context_tokens = 50  # very tight
        builder = ContextBuilder(queries, agent_config, persona)

        msg = make_message(wa_id="budget_test")
        queries.upsert_contact(msg.sender_id)
        # Add many history messages
        for i in range(20):
            queries.store_message(
                msg.sender_id, "inbound", "a" * 100, f"hist_{i:03d}"
            )
        mid = queries.store_message(msg.sender_id, "inbound", msg.text, msg.wa_message_id)
        ctx = PipelineContext(raw_message=msg)
        ctx.message_id = mid

        result = await builder.run(ctx)
        assert result.context_token_estimate <= 100  # some slack for rounding
