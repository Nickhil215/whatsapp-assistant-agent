"""Tests for Stage 5 — Validation."""

from __future__ import annotations

import pytest

from pipeline.context import PipelineContext
from pipeline.stage_5_validate import Validator
from tests.conftest import make_message


@pytest.fixture()
def validator(blocklist_config):
    return Validator(blocklist_config)


def _ctx(text: str = "hello", reply: str = "hey there", classification: str = "greeting") -> PipelineContext:
    ctx = PipelineContext(raw_message=make_message(text=text))
    ctx.message_id = 1
    ctx.classification = classification
    ctx.generated_reply = reply
    ctx.assembled_messages = [
        {"role": "system", "content": "You are Alex."},
        {"role": "user", "content": text},
    ]
    return ctx


class TestEmptyReply:
    async def test_empty_reply_fails(self, validator):
        ctx = _ctx(reply="")
        result = await validator.run(ctx)
        assert not result.validation_pass
        assert "empty_reply" in result.validation_errors

    async def test_whitespace_only_fails(self, validator):
        ctx = _ctx(reply="   ")
        result = await validator.run(ctx)
        assert not result.validation_pass


class TestLengthBounds:
    async def test_single_char_fails(self, validator):
        ctx = _ctx(reply="k")
        result = await validator.run(ctx)
        assert not result.validation_pass
        assert any("length" in e for e in result.validation_errors)

    async def test_too_long_fails(self, validator):
        ctx = _ctx(reply="x" * 2001)
        result = await validator.run(ctx)
        assert not result.validation_pass

    async def test_normal_reply_passes(self, validator):
        ctx = _ctx(reply="yeah sounds good, see you then")
        result = await validator.run(ctx)
        assert result.validation_pass


class TestBlocklist:
    async def test_ai_phrase_blocked(self, validator):
        ctx = _ctx(reply="As an AI I don't have feelings but I can help!")
        result = await validator.run(ctx)
        assert not result.validation_pass
        assert any("blocklist" in e for e in result.validation_errors)

    async def test_clean_reply_not_blocked(self, validator):
        ctx = _ctx(reply="sure, I'll check tonight")
        result = await validator.run(ctx)
        assert "blocklist" not in " ".join(result.validation_errors)


class TestHallucination:
    async def test_url_not_in_context_fails(self, validator):
        ctx = _ctx(reply="check out https://example.com for more info")
        result = await validator.run(ctx)
        assert not result.validation_pass
        assert any("hallucinated" in e for e in result.validation_errors)

    async def test_url_present_in_context_passes(self, validator):
        ctx = _ctx(
            text="did you see https://example.com",
            reply="yeah I saw https://example.com",
        )
        ctx.assembled_messages[1]["content"] = "did you see https://example.com"
        result = await validator.run(ctx)
        # URL is in context so should not flag
        hal_errors = [e for e in result.validation_errors if "hallucinated" in e]
        assert len(hal_errors) == 0


class TestToneCheck:
    async def test_slang_in_professional_fails(self, validator):
        ctx = _ctx(
            reply="lol yeah that works lmao",
            classification="professional",
        )
        result = await validator.run(ctx)
        assert not result.validation_pass
        assert any("tone_mismatch" in e for e in result.validation_errors)

    async def test_slang_in_personal_passes(self, validator):
        ctx = _ctx(
            reply="lol yeah that works",
            classification="personal",
        )
        result = await validator.run(ctx)
        assert "tone_mismatch" not in " ".join(result.validation_errors)
