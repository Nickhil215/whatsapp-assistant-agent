"""Shared fixtures for all tests."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest
import respx

from adapters.base import InboundMessage, WhatsAppAdapter
from db.database import Database
from db.queries import Queries
from pipeline.context import PipelineContext
from services.config_loader import (
    AgentConfig,
    BlocklistConfig,
    BridgeConfig,
    ClassifierRule,
    ClassifiersConfig,
    ContactsConfig,
    DatabaseConfig,
    LoggingConfig,
    OllamaConfig,
    PersonaConfig,
    PipelineConfig,
)
from services.ollama_client import OllamaClient, OllamaResponse


# ── Database fixtures ──────────────────────────────────────────────────────────

@pytest.fixture()
def db() -> Database:
    """In-memory SQLite DB with schema applied."""
    return Database.connect(":memory:")


@pytest.fixture()
def queries(db: Database) -> Queries:
    return Queries(db.conn)


# ── Message fixtures ───────────────────────────────────────────────────────────

def make_message(
    wa_id: str = "msg_001",
    sender_id: str = "447911000001@s.whatsapp.net",
    sender_name: str = "Test User",
    text: str | None = "hello there",
    is_group: bool = False,
    has_media: bool = False,
) -> InboundMessage:
    return InboundMessage(
        wa_message_id=wa_id,
        sender_id=sender_id,
        sender_name=sender_name,
        text=text,
        timestamp=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
        is_group=is_group,
        has_media=has_media,
        chat_id=sender_id,
    )


@pytest.fixture()
def inbound_message() -> InboundMessage:
    return make_message()


@pytest.fixture()
def pipeline_ctx(inbound_message: InboundMessage) -> PipelineContext:
    return PipelineContext(raw_message=inbound_message)


# ── Config fixtures ────────────────────────────────────────────────────────────

@pytest.fixture()
def agent_config() -> AgentConfig:
    return AgentConfig(
        bridge=BridgeConfig(),
        ollama=OllamaConfig(model="llama3", temperature=0.5, max_tokens=200),
        pipeline=PipelineConfig(
            default_mode="approve",
            ignore_groups=True,
            media_canned_reply="got it",
            history_turns=10,
            max_context_tokens=2048,
            min_style_examples=2,
            quiet_hours=None,
        ),
        logging=LoggingConfig(),
        database=DatabaseConfig(path=":memory:"),
    )


@pytest.fixture()
def persona() -> PersonaConfig:
    return PersonaConfig(
        name="Alex",
        tone="casual and direct",
        rules=["Never say you're an AI", "Keep it short"],
        style_examples=["sounds good", "on it", "let me check"],
        vip_contacts=[],
        auto_reply_contacts=[],
        ignore_contacts=[],
    )


@pytest.fixture()
def contacts_config() -> ContactsConfig:
    return ContactsConfig(contacts=[])


@pytest.fixture()
def classifiers_config() -> ClassifiersConfig:
    return ClassifiersConfig(
        rules=[
            ClassifierRule(
                label="greeting",
                patterns=[re.compile(r"^(hey|hi|hello)[\s!]*$", re.IGNORECASE)],
                priority="normal",
            ),
            ClassifierRule(
                label="urgent",
                patterns=[re.compile(r"\burgent\b", re.IGNORECASE)],
                priority="high",
            ),
        ],
        llm_classification_prompt='Classify: "{message}". Reply with one word.',
    )


@pytest.fixture()
def blocklist_config() -> BlocklistConfig:
    return BlocklistConfig(
        phrases=["as an ai", "i'm an ai", "i am an ai", "as a language model"]
    )


# ── Ollama mock ────────────────────────────────────────────────────────────────

@pytest.fixture()
def mock_ollama() -> OllamaClient:
    ollama = MagicMock(spec=OllamaClient)
    ollama.generate = AsyncMock(
        return_value=OllamaResponse(
            text="sounds good, I'll be there",
            model="llama3",
            tokens_used=42,
            latency_ms=250,
        )
    )
    ollama.classify = AsyncMock(return_value="greeting")
    ollama.health_check = AsyncMock(return_value=True)
    return ollama


# ── respx mock (for httpx-based tests) ────────────────────────────────────────

@pytest.fixture()
def respx_mock():
    with respx.mock(assert_all_called=False) as mock:
        yield mock


# ── Adapter mock ───────────────────────────────────────────────────────────────

@pytest.fixture()
def mock_adapter() -> WhatsAppAdapter:
    adapter = MagicMock(spec=WhatsAppAdapter)
    adapter.send = AsyncMock()
    adapter.connect = AsyncMock()
    adapter.disconnect = AsyncMock()
    return adapter
