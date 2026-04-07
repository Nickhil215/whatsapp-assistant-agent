"""Pipeline runner — orchestrates all 6 stages for a single message."""

from __future__ import annotations

from datetime import datetime

import structlog

from adapters.base import InboundMessage
from db.queries import Queries
from pipeline.context import PipelineContext
from pipeline.stage_1_message import MessageIngester
from pipeline.stage_2_classify import Classifier
from pipeline.stage_3_context import ContextBuilder
from pipeline.stage_4_llm import LLMCaller
from pipeline.stage_5_validate import Validator
from pipeline.stage_6_reply import ReplyHandler

logger = structlog.get_logger(__name__)

_MAX_REGENERATIONS = 1  # how many times we'll auto-retry with a refined prompt


class PipelineRunner:
    def __init__(
        self,
        ingester: MessageIngester,
        classifier: Classifier,
        context_builder: ContextBuilder,
        llm_caller: LLMCaller,
        validator: Validator,
        reply_handler: ReplyHandler,
        queries: Queries,
    ) -> None:
        self._ingester = ingester
        self._classifier = classifier
        self._context_builder = context_builder
        self._llm_caller = llm_caller
        self._validator = validator
        self._reply_handler = reply_handler
        self._q = queries

    async def process(self, messages: list[InboundMessage]) -> PipelineContext:
        ctx = PipelineContext(messages=messages)
        log = logger.bind(
            count=len(messages),
            first_wa_id=messages[0].wa_message_id,
            sender=messages[0].sender_id
        )

        # ── Stage 1 ────────────────────────────────────────────────────────────
        ctx = await self._ingester.run(ctx)
        if ctx.skipped:
            log.debug("pipeline_skipped", reason=ctx.skip_reason)
            self._handle_media_canned(ctx)
            return ctx

        # Create a pipeline_run record (link to the first message in burst)
        ctx.run_id = self._q.create_pipeline_run(ctx.message_ids[0])

        try:
            # ── Stage 2 ────────────────────────────────────────────────────────
            ctx = await self._classifier.run(ctx)

            # ── Stages 3–6, with one optional regeneration ─────────────────────
            for attempt in range(_MAX_REGENERATIONS + 1):
                ctx = await self._context_builder.run(ctx)
                ctx = await self._llm_caller.run(ctx)

                if ctx.llm_failed:
                    self._finish(ctx, "failed", "failed")
                    return ctx

                ctx = await self._validator.run(ctx)

                if not ctx.validation_pass and attempt < _MAX_REGENERATIONS:
                    # Inject validation failure reason into context for retry
                    log.info("validation_retry", attempt=attempt + 1)
                    error_hint = "; ".join(ctx.validation_errors)
                    ctx.assembled_messages.append(
                        {
                            "role": "system",
                            "content": (
                                f"Your previous reply had problems: {error_hint}. "
                                "Please try again, fixing these issues."
                            ),
                        }
                    )
                    ctx.validation_errors = []
                    ctx.validation_pass = False
                    continue

                ctx = await self._reply_handler.run(ctx)

                if ctx.final_action == "regenerate":
                    log.info("user_requested_regeneration")
                    ctx.generated_reply = None
                    ctx.validation_pass = False
                    ctx.validation_errors = []
                    continue

                break

            self._finish(ctx, "completed", ctx.final_action)

        except Exception as exc:
            ctx.error = str(exc)
            log.exception("pipeline_error", error=str(exc))
            self._finish(ctx, "failed", "failed")

        return ctx

    def _finish(
        self,
        ctx: PipelineContext,
        status: str,
        final_action: str | None,
    ) -> None:
        if ctx.run_id is None:
            return
        self._q.finish_pipeline_run(
            run_id=ctx.run_id,
            status=status,
            final_action=final_action,
            classification=ctx.classification,
            llm_model=ctx.llm_model,
            llm_tokens=ctx.llm_tokens,
            llm_latency_ms=ctx.llm_latency_ms,
            generated_reply=ctx.generated_reply,
            validation_pass=int(ctx.validation_pass),
            validation_errors=ctx.validation_errors,
        )

    def _handle_media_canned(self, ctx: PipelineContext) -> None:
        """No-op placeholder. Canned reply for media is sent by agent.py."""
        pass
