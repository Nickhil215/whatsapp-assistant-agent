"""PipelineContext — the mutable bag of state passed through all 6 stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from adapters.base import InboundMessage


@dataclass
class PipelineContext:
    # ── Input ──────────────────────────────────────────────────────────────────
    raw_message: InboundMessage

    # ── Stage 1: Ingest ────────────────────────────────────────────────────────
    message_id: int | None = None        # DB row id of stored message
    contact_mode: str = "approve"        # auto | approve | silent
    contact_priority: str = "normal"
    contact_notes: str | None = None
    skipped: bool = False                # True if message is ignored at Stage 1
    skip_reason: str | None = None

    # ── Stage 2: Classification ────────────────────────────────────────────────
    classification: str | None = None
    priority: str = "normal"
    classification_source: str = "unknown"  # "rules" | "llm" | "default"

    # ── Stage 3: Context assembly ──────────────────────────────────────────────
    assembled_messages: list[dict[str, str]] = field(default_factory=list)
    context_token_estimate: int = 0

    # ── Stage 4: LLM ──────────────────────────────────────────────────────────
    generated_reply: str | None = None
    llm_model: str | None = None
    llm_tokens: int = 0
    llm_latency_ms: int = 0
    llm_failed: bool = False

    # ── Stage 5: Validation ────────────────────────────────────────────────────
    validation_pass: bool = False
    validation_errors: list[str] = field(default_factory=list)

    # ── Stage 6: Reply ─────────────────────────────────────────────────────────
    final_reply: str | None = None       # may differ from generated_reply if edited
    final_action: str | None = None      # sent | approved | edited | skipped | failed | held

    # ── Pipeline metadata ──────────────────────────────────────────────────────
    run_id: int | None = None
    started_at: datetime = field(default_factory=datetime.utcnow)
    error: str | None = None
