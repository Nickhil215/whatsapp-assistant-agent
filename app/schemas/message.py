"""Pydantic schemas for message data structures.

Used for validating data coming from the bridge (JSON payloads)
and for serialising pipeline run summaries to logs.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class InboundMessageSchema(BaseModel):
    """Mirrors the JSON payload emitted by the whatsapp-bridge SSE stream."""

    id: str = Field(..., description="WhatsApp message ID (unique)")
    from_: str = Field(..., alias="from", description="Sender JID")
    sender_name: str = Field("", alias="senderName")
    chat_id: str = Field("", alias="chatId")
    is_group: bool = Field(False, alias="isGroup")
    has_media: bool = Field(False, alias="hasMedia")
    body: str | None = None
    timestamp: float = Field(..., description="Unix timestamp (seconds)")
    type: str = "chat"

    model_config = {"populate_by_name": True}


class OutboundMessageSchema(BaseModel):
    """Payload sent to the bridge POST /send endpoint."""

    to: str = Field(..., description="Recipient JID")
    text: str = Field(..., description="Message text to send")


class ValidationResultSchema(BaseModel):
    """Result of Stage 5 validation."""

    passed: bool
    errors: list[str] = Field(default_factory=list)


class PipelineRunSchema(BaseModel):
    """Summary of a completed pipeline run — written to structured logs."""

    run_id: int | None
    message_id: int | None
    wa_message_id: str
    sender_id: str
    sender_name: str
    inbound_text: str | None
    classification: str | None
    priority: str
    contact_mode: str
    llm_model: str | None
    llm_tokens: int
    llm_latency_ms: int
    generated_reply: str | None
    validation: ValidationResultSchema
    final_action: str | None
    status: Literal["completed", "failed", "held", "skipped"]
    started_at: datetime
    error: str | None = None
