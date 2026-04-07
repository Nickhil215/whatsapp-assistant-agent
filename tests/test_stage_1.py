"""Tests for Stage 1 — Message Ingest."""

from __future__ import annotations

import pytest

from pipeline.stage_1_message import MessageIngester
from tests.conftest import make_message


@pytest.fixture()
def ingester(queries, agent_config, persona, contacts_config):
    return MessageIngester(queries, agent_config, persona, contacts_config)


class TestDeduplication:
    async def test_first_message_ingested(self, ingester, inbound_message, pipeline_ctx):
        ctx = await ingester.run(pipeline_ctx)
        assert not ctx.skipped
        assert ctx.message_id is not None

    async def test_duplicate_skipped(self, ingester, inbound_message, pipeline_ctx, queries):
        ctx1 = await ingester.run(pipeline_ctx)
        assert not ctx1.skipped

        from pipeline.context import PipelineContext
        ctx2 = await ingester.run(PipelineContext(raw_message=inbound_message))
        assert ctx2.skipped
        assert ctx2.skip_reason == "duplicate"


class TestGroupFilter:
    async def test_group_message_skipped_by_default(self, ingester):
        from pipeline.context import PipelineContext
        msg = make_message(wa_id="grp_001", is_group=True)
        ctx = await ingester.run(PipelineContext(raw_message=msg))
        assert ctx.skipped
        assert ctx.skip_reason == "group_message"


class TestMediaOnly:
    async def test_media_only_skipped_with_canned(self, ingester):
        from pipeline.context import PipelineContext
        msg = make_message(wa_id="media_001", text=None, has_media=True)
        ctx = await ingester.run(PipelineContext(raw_message=msg))
        assert ctx.skipped
        assert ctx.skip_reason == "media_only"
        assert ctx.final_action == "canned_reply"


class TestIgnoreList:
    async def test_ignored_contact_skipped(self, queries, agent_config, contacts_config):
        from pipeline.context import PipelineContext
        from services.config_loader import PersonaConfig

        persona_with_ignore = PersonaConfig(
            name="Alex",
            tone="casual",
            rules=[],
            style_examples=[],
            vip_contacts=[],
            auto_reply_contacts=[],
            ignore_contacts=["447911000001@s.whatsapp.net"],
        )
        ing = MessageIngester(queries, agent_config, persona_with_ignore, contacts_config)
        msg = make_message(sender_id="447911000001@s.whatsapp.net")
        ctx = await ing.run(PipelineContext(raw_message=msg))
        assert ctx.skipped
        assert ctx.skip_reason == "contact_ignored"


class TestContactMode:
    async def test_default_mode_is_approve(self, ingester, pipeline_ctx):
        ctx = await ingester.run(pipeline_ctx)
        assert ctx.contact_mode == "approve"

    async def test_auto_mode_from_persona(self, queries, agent_config, contacts_config):
        from pipeline.context import PipelineContext
        from services.config_loader import PersonaConfig

        persona_auto = PersonaConfig(
            name="Alex",
            tone="casual",
            rules=[],
            style_examples=[],
            vip_contacts=[],
            auto_reply_contacts=["447911000001@s.whatsapp.net"],
            ignore_contacts=[],
        )
        ing = MessageIngester(queries, agent_config, persona_auto, contacts_config)
        msg = make_message()
        ctx = await ing.run(PipelineContext(raw_message=msg))
        assert ctx.contact_mode == "auto"
