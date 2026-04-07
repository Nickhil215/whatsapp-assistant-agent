"""Stage 6 — Reply / Act.

Modes:
  auto    — send immediately (default)
  approve — show in terminal, wait for user input
  silent  — log only, never send

Approval triggers: configurable topic patterns (e.g. money, medical) that
force APPROVE mode even when the contact is set to AUTO.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, time

import structlog

from adapters.base import WhatsAppAdapter
from cli.approval import ApprovalPrompt
from db.queries import Queries
from pipeline.context import PipelineContext
from services.config_loader import AgentConfig, ApprovalTrigger

logger = structlog.get_logger(__name__)


class ReplyHandler:
    def __init__(
        self,
        adapter: WhatsAppAdapter,
        queries: Queries,
        agent_config: AgentConfig,
        approval_prompt: ApprovalPrompt,
        approval_lock: asyncio.Lock,
    ) -> None:
        self._adapter = adapter
        self._q = queries
        self._cfg = agent_config
        self._approval = approval_prompt
        self._lock = approval_lock

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        reply = ctx.generated_reply or ""

        # ── Resolve effective mode ─────────────────────────────────────────────
        # Start from the contact's configured mode, then check if any approval
        # trigger overrides it to "approve".
        mode = ctx.contact_mode
        triggered_by: str | None = None

        if mode != "silent":
            trigger = self._check_approval_triggers(
                inbound=ctx.raw_message.text or "",
                reply=reply,
            )
            if trigger:
                mode = "approve"
                triggered_by = trigger.label

        log = logger.bind(
            message_id=ctx.message_id,
            mode=mode,
            triggered_by=triggered_by,
            validation_pass=ctx.validation_pass,
        )
        if triggered_by:
            log.info("approval_trigger_fired", trigger=triggered_by)

        # ── Validation gate ────────────────────────────────────────────────────
        if not ctx.validation_pass:
            ctx.final_action = "held"
            log.warning("reply_held_validation", errors=ctx.validation_errors)
            self._store_outbound(ctx, reply, "held")
            return ctx

        # ── Quiet hours check ──────────────────────────────────────────────────
        if self._is_quiet_hours():
            ctx.final_action = "held"
            log.info("reply_held_quiet_hours")
            self._store_outbound(ctx, reply, "held")
            return ctx

        if mode == "silent":
            ctx.final_action = "skipped"
            log.info("reply_silent_mode")
            return ctx

        if mode == "auto":
            await self._do_send(ctx, reply, log)

        else:  # approve — either contact setting or trigger forced it
            async with self._lock:
                action, final_text = await self._approval.prompt(
                    ctx, reply, triggered_by=triggered_by
                )

            if action == "send":
                ctx.final_reply = final_text
                await self._do_send(ctx, final_text, log)
                ctx.final_action = "approved" if final_text == reply else "edited"

            elif action == "regenerate":
                ctx.final_action = "regenerate"
                # Signal runner to re-run from stage 4
                log.info("reply_regenerate_requested")

            else:  # skip
                ctx.final_action = "skipped"
                log.info("reply_skipped_by_user")

        return ctx

    async def _do_send(
        self, ctx: PipelineContext, text: str, log: structlog.BoundLogger
    ) -> None:
        try:
            await self._adapter.send(ctx.raw_message.sender_id, text)
            ctx.final_reply = text
            ctx.final_action = "sent"
            self._store_outbound(ctx, text, "sent")
            log.info("reply_sent", length=len(text))
        except Exception as exc:
            ctx.final_action = "failed"
            ctx.error = str(exc)
            log.error("reply_send_failed", error=str(exc))

    def _store_outbound(self, ctx: PipelineContext, text: str, action: str) -> None:
        if action in ("sent", "approved", "edited"):
            self._q.store_message(
                contact_id=ctx.raw_message.sender_id,
                direction="outbound",
                body=text,
            )

    def _check_approval_triggers(
        self, inbound: str, reply: str
    ) -> ApprovalTrigger | None:
        """Return the first trigger that matches, or None if none fire."""
        for trigger in self._cfg.pipeline.approval_triggers:
            targets: list[str] = []
            if trigger.match_in in ("message", "both"):
                targets.append(inbound)
            if trigger.match_in in ("reply", "both"):
                targets.append(reply)
            for text in targets:
                for pattern in trigger.patterns:
                    if pattern.search(text):
                        return trigger
        return None

    def _is_quiet_hours(self) -> bool:
        qh = self._cfg.pipeline.quiet_hours
        if not qh:
            return False
        now = datetime.now().time()
        start = time.fromisoformat(qh.start)
        end = time.fromisoformat(qh.end)
        if start <= end:
            return start <= now < end
        # Overnight: e.g. 23:00 – 07:00
        return now >= start or now < end
