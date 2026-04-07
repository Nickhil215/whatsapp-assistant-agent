"""Tests for Stage 6 — Reply Handler."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
import asyncio

import pytest

from pipeline.context import PipelineContext
from pipeline.stage_6_reply import ReplyHandler
from tests.conftest import make_message


def _make_handler(mock_adapter, queries, agent_config, mode_override=None):
    from cli.approval import ApprovalPrompt
    approval = MagicMock(spec=ApprovalPrompt)
    approval.prompt = AsyncMock(return_value=("send", "yeah sounds good"))

    lock = asyncio.Lock()

    handler = ReplyHandler(mock_adapter, queries, agent_config, approval, lock)
    return handler, approval


def _ctx_ready(mode: str = "auto", reply: str = "yeah sounds good") -> PipelineContext:
    ctx = PipelineContext(raw_message=make_message())
    ctx.message_id = 1
    ctx.run_id = 1
    ctx.contact_mode = mode
    ctx.validation_pass = True
    ctx.generated_reply = reply
    ctx.assembled_messages = [{"role": "user", "content": "hey"}]
    return ctx


class TestAutoMode:
    async def test_auto_sends_immediately(self, mock_adapter, queries, agent_config):
        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, _ = _make_handler(mock_adapter, queries, agent_config)
        ctx = _ctx_ready(mode="auto")

        result = await handler.run(ctx)

        mock_adapter.send.assert_called_once_with(
            "447911000001@s.whatsapp.net", "yeah sounds good"
        )
        assert result.final_action == "sent"

    async def test_auto_skips_on_validation_failure(self, mock_adapter, queries, agent_config):
        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, _ = _make_handler(mock_adapter, queries, agent_config)
        ctx = _ctx_ready(mode="auto")
        ctx.validation_pass = False
        ctx.validation_errors = ["empty_reply"]

        result = await handler.run(ctx)

        mock_adapter.send.assert_not_called()
        assert result.final_action == "held"


class TestSilentMode:
    async def test_silent_never_sends(self, mock_adapter, queries, agent_config):
        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, _ = _make_handler(mock_adapter, queries, agent_config)
        ctx = _ctx_ready(mode="silent")

        result = await handler.run(ctx)

        mock_adapter.send.assert_not_called()
        assert result.final_action == "skipped"


class TestApproveMode:
    async def test_approve_sends_on_enter(self, mock_adapter, queries, agent_config):
        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, approval = _make_handler(mock_adapter, queries, agent_config)
        approval.prompt = AsyncMock(return_value=("send", "yeah sounds good"))
        ctx = _ctx_ready(mode="approve")

        result = await handler.run(ctx)

        mock_adapter.send.assert_called_once()
        assert result.final_action in ("approved", "sent")

    async def test_approve_skip(self, mock_adapter, queries, agent_config):
        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, approval = _make_handler(mock_adapter, queries, agent_config)
        approval.prompt = AsyncMock(return_value=("skip", ""))
        ctx = _ctx_ready(mode="approve")

        result = await handler.run(ctx)

        mock_adapter.send.assert_not_called()
        assert result.final_action == "skipped"

    async def test_approve_regenerate(self, mock_adapter, queries, agent_config):
        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, approval = _make_handler(mock_adapter, queries, agent_config)
        approval.prompt = AsyncMock(return_value=("regenerate", ""))
        ctx = _ctx_ready(mode="approve")

        result = await handler.run(ctx)

        mock_adapter.send.assert_not_called()
        assert result.final_action == "regenerate"


class TestQuietHours:
    async def test_quiet_hours_holds_reply(self, mock_adapter, queries, agent_config):
        from services.config_loader import QuietHours
        from datetime import datetime, time
        import unittest.mock

        # Set quiet hours to cover the whole day (always quiet)
        agent_config.pipeline.quiet_hours = QuietHours(start="00:00", end="23:59")

        queries.upsert_contact("447911000001@s.whatsapp.net")
        handler, _ = _make_handler(mock_adapter, queries, agent_config)
        ctx = _ctx_ready(mode="auto")

        result = await handler.run(ctx)

        mock_adapter.send.assert_not_called()
        assert result.final_action == "held"
