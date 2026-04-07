"""Stage 3 — Context Assembly.

Builds the full message list to send to Ollama:
  [system prompt] + [contact context] + [history] + [style examples] + [current message]
"""

from __future__ import annotations

import structlog

from db.queries import Queries
from pipeline.context import PipelineContext
from services.config_loader import AgentConfig, PersonaConfig
from utils.text import estimate_tokens, truncate_to_token_budget

logger = structlog.get_logger(__name__)


class ContextBuilder:
    def __init__(
        self,
        queries: Queries,
        agent_config: AgentConfig,
        persona: PersonaConfig,
    ) -> None:
        self._q = queries
        self._cfg = agent_config
        self._persona = persona

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        msg = ctx.raw_message
        pipeline_cfg = self._cfg.pipeline
        log = logger.bind(message_id=ctx.message_id, sender=msg.sender_id)

        # ── a) System prompt ───────────────────────────────────────────────────
        system_content = self._build_system_prompt(ctx)

        # ── b) Conversation history ────────────────────────────────────────────
        history_rows = self._q.get_conversation_history(
            msg.sender_id, limit=pipeline_cfg.history_turns
        )
        history_parts: list[dict[str, str]] = []
        for row in history_rows:
            role = "assistant" if row["direction"] == "outbound" else "user"
            history_parts.append({"role": role, "content": row["body"] or ""})

        # ── c) Style examples ──────────────────────────────────────────────────
        examples = self._q.get_style_examples(
            msg.sender_id, limit=pipeline_cfg.min_style_examples
        )
        if len(examples) < pipeline_cfg.min_style_examples:
            examples = self._persona.style_examples[: pipeline_cfg.min_style_examples]

        style_block = ""
        if examples:
            formatted = "\n".join(f'  - "{e}"' for e in examples)
            style_block = f"Examples of how I write:\n{formatted}"

        # ── d) Current message ─────────────────────────────────────────────────
        current_msg = "\n".join(m.text for m in ctx.messages if m.text)
        classification_hint = f"[Message type: {ctx.classification}]" if ctx.classification else ""

        # ── e) Assemble final system prompt with all context ───────────────────
        full_system = "\n\n".join(
            filter(None, [system_content, style_block, classification_hint])
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": full_system}]
        messages.extend(history_parts)
        messages.append({"role": "user", "content": current_msg})

        # ── f) Token budget enforcement ────────────────────────────────────────
        # Estimate total tokens; if over budget, drop oldest history items
        budget = pipeline_cfg.max_context_tokens
        while True:
            total = sum(estimate_tokens(m["content"]) for m in messages)
            if total <= budget or len(messages) <= 2:
                break
            # Remove the oldest non-system, non-final message (index 1)
            messages.pop(1)

        ctx.assembled_messages = messages
        ctx.context_token_estimate = sum(
            estimate_tokens(m["content"]) for m in messages
        )
        log.info(
            "context_assembled",
            messages_count=len(messages),
            token_estimate=ctx.context_token_estimate,
        )
        return ctx

    def _build_system_prompt(self, ctx: PipelineContext) -> str:
        persona = self._persona
        rules_text = "\n".join(f"- {r}" for r in persona.rules)

        parts = [
            f"You are {persona.name}. Reply as {persona.name} — a real person, not an AI assistant.",
            f"Tone: {persona.tone}",
        ]

        if rules_text:
            parts.append(f"Rules (follow ALL of these):\n{rules_text}")

        if ctx.contact_notes:
            parts.append(f"Notes about this contact:\n{ctx.contact_notes}")

        parts.append(
            "Reply instructions: Reply ONLY with the message text. "
            "No preamble, no 'Reply:', no quotation marks around your response. "
            "Just the raw message text as you would send it."
        )

        return "\n\n".join(parts)
