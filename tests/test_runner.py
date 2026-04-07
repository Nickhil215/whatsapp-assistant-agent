"""Integration tests — full pipeline with mocked Ollama and adapter."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from pipeline.runner import PipelineRunner
from pipeline.stage_1_message import MessageIngester
from pipeline.stage_2_classify import Classifier
from pipeline.stage_3_context import ContextBuilder
from pipeline.stage_4_llm import LLMCaller
from pipeline.stage_5_validate import Validator
from pipeline.stage_6_reply import ReplyHandler
from tests.conftest import make_message


@pytest.fixture()
def full_runner(queries, agent_config, persona, contacts_config, classifiers_config, blocklist_config, mock_ollama, mock_adapter):
    from cli.approval import ApprovalPrompt

    approval = MagicMock(spec=ApprovalPrompt)
    approval.prompt = AsyncMock(return_value=("send", "sounds good"))
    lock = asyncio.Lock()

    return PipelineRunner(
        ingester=MessageIngester(queries, agent_config, persona, contacts_config),
        classifier=Classifier(classifiers_config, mock_ollama, queries),
        context_builder=ContextBuilder(queries, agent_config, persona),
        llm_caller=LLMCaller(mock_ollama, agent_config),
        validator=Validator(blocklist_config),
        reply_handler=ReplyHandler(mock_adapter, queries, agent_config, approval, lock),
        queries=queries,
    )


class TestFullPipeline:
    async def test_auto_mode_message_sent(self, full_runner, mock_adapter, mock_ollama, queries, agent_config, persona):
        from services.config_loader import PersonaConfig
        # Set sender to auto mode via persona config
        persona.auto_reply_contacts = ["447911000001@s.whatsapp.net"]
        full_runner._ingester._persona = persona

        msg = make_message(text="hey, how are you?")
        ctx = await full_runner.process([msg])

        mock_adapter.send.assert_called_once()
        assert ctx.final_action == "sent"
        assert ctx.classification is not None

    async def test_duplicate_message_skipped(self, full_runner, queries):
        msg = make_message(wa_id="dup_runner_001", text="hello")
        ctx1 = await full_runner.process([msg])
        ctx2 = await full_runner.process([msg])

        assert not ctx1.skipped
        assert ctx2.skipped
        assert ctx2.skip_reason == "duplicate"

    async def test_group_message_skipped(self, full_runner):
        msg = make_message(wa_id="grp_runner_001", is_group=True)
        ctx = await full_runner.process([msg])
        assert ctx.skipped
        assert ctx.skip_reason == "group_message"

    async def test_validation_failure_holds_message(self, full_runner, mock_ollama, mock_adapter, queries, persona):
        # Make Ollama return a blocklisted phrase
        from services.ollama_client import OllamaResponse
        mock_ollama.generate.return_value = OllamaResponse(
            text="As an AI I cannot help with that.",
            model="llama3",
            tokens_used=10,
            latency_ms=100,
        )
        persona.auto_reply_contacts = ["447911000001@s.whatsapp.net"]
        full_runner._ingester._persona = persona

        msg = make_message(wa_id="val_fail_001", text="can you help me?")
        ctx = await full_runner.process([msg])

        mock_adapter.send.assert_not_called()
        assert ctx.final_action in ("held", "skipped", "failed")

    async def test_pipeline_run_saved_to_db(self, full_runner, queries, persona, mock_adapter):
        persona.auto_reply_contacts = ["447911000001@s.whatsapp.net"]
        full_runner._ingester._persona = persona

        msg = make_message(wa_id="db_check_001", text="what's up?")
        ctx = await full_runner.process([msg])

        assert ctx.run_id is not None
        row = queries._conn.execute(
            "SELECT * FROM pipeline_runs WHERE id = ?", (ctx.run_id,)
        ).fetchone()
        assert row is not None
        assert row["status"] == "completed"
