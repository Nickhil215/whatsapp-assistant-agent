"""Stage 2 — Classify.

First pass: keyword/regex rules from classifiers.yaml.
Fallback: cheap single-turn Ollama prompt.
"""

from __future__ import annotations

import structlog

from db.queries import Queries
from pipeline.context import PipelineContext
from services.config_loader import ClassifiersConfig
from services.ollama_client import OllamaClient, OllamaError

logger = structlog.get_logger(__name__)

VALID_LABELS = frozenset(
    {
        "greeting",
        "question",
        "request",
        "followup",
        "urgent",
        "spam",
        "personal",
        "professional",
        "unknown",
    }
)


class Classifier:
    def __init__(
        self,
        classifiers: ClassifiersConfig,
        ollama: OllamaClient,
        queries: Queries,
    ) -> None:
        self._classifiers = classifiers
        self._ollama = ollama
        self._q = queries

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        # Concatenate all messages in the burst for better classification context
        text = "\n".join(m.text for m in ctx.messages if m.text)
        log = logger.bind(first_message_id=ctx.message_id)

        # ── Pass 1: regex rules ────────────────────────────────────────────────
        label, priority, source = self._run_rules(text)

        # ── Pass 2: LLM fallback ───────────────────────────────────────────────
        if label == "unknown":
            try:
                llm_label = await self._ollama.classify(
                    text, self._classifiers.llm_classification_prompt
                )
                if llm_label in VALID_LABELS:
                    label = llm_label
                    source = "llm"
                else:
                    source = "default"
            except OllamaError:
                log.warning("classifier_llm_failed", fallback="unknown")
                source = "default"

        ctx.classification = label
        ctx.priority = priority
        ctx.classification_source = source

        # Persist classification on all messages in the burst
        for mid in ctx.message_ids:
            self._q.update_message_classification(mid, label, priority)

        log.info(
            "burst_classified",
            count=len(ctx.messages),
            label=label,
            priority=priority,
            source=source,
        )
        return ctx

    def _run_rules(self, text: str) -> tuple[str, str, str]:
        """Return (label, priority, source). 'unknown' if no rule matches."""
        for rule in self._classifiers.rules:
            for pattern in rule.patterns:
                if pattern.search(text):
                    return rule.label, rule.priority, "rules"
        return "unknown", "normal", "default"
