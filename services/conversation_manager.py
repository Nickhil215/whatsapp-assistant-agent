"""Conversation Manager — handles message buffering, debouncing, and per-conversation locks."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Callable

import structlog

if TYPE_CHECKING:
    from adapters.base import InboundMessage
    from pipeline.context import PipelineContext

logger = structlog.get_logger(__name__)


@dataclass
class ConversationState:
    conversation_id: str
    messages: list[InboundMessage] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    timer_task: asyncio.Task | None = None
    last_message_at: datetime = field(default_factory=datetime.utcnow)


class ConversationManager:
    def __init__(
        self,
        process_callback: Callable[[list[InboundMessage]], asyncio.Awaitable[PipelineContext]],
        quiet_period_s: float = 5.0,
    ) -> None:
        self._callback = process_callback
        self._quiet_period_s = quiet_period_s
        self._states: dict[str, ConversationState] = {}
        self._states_lock = asyncio.Lock()

    async def _get_state(self, conversation_id: str) -> ConversationState:
        async with self._states_lock:
            if conversation_id not in self._states:
                self._states[conversation_id] = ConversationState(conversation_id)
            return self._states[conversation_id]

    async def add_message(self, message: InboundMessage) -> None:
        """Add a message to the conversation's buffer and (re)start the debounce timer."""
        state = await self._get_state(message.chat_id)
        
        log = logger.bind(conversation_id=message.chat_id, wa_id=message.wa_message_id)
        log.info("message_received_in_manager")

        state.messages.append(message)
        state.last_message_at = datetime.utcnow()

        if state.timer_task and not state.timer_task.done():
            state.timer_task.cancel()
            log.debug("debounce_timer_reset")

        state.timer_task = asyncio.create_task(self._debounce_trigger(state))

    async def _debounce_trigger(self, state: ConversationState) -> None:
        """The task that actually waits for the quiet period."""
        try:
            await asyncio.sleep(self._quiet_period_s)
        except asyncio.CancelledError:
            return  # Normal reset when a new message arrives
        except Exception:
            logger.exception("debounce_timer_error", conversation_id=state.conversation_id)
            return

        # Quiet period reached. Trigger processing in a separate task so this timer task can exit.
        asyncio.create_task(self._process_burst(state))

    async def _process_burst(self, state: ConversationState) -> None:
        """The task that actually runs the pipeline, protected by a per-conversation lock."""
        async with state.lock:
            if not state.messages:
                return

            # Take a snapshot of current messages and clear the buffer
            batch = state.messages[:]
            state.messages = []
            
            logger.info(
                "triggering_pipeline_burst",
                conversation_id=state.conversation_id,
                count=len(batch),
            )
            
            try:
                await self._callback(batch)
            except Exception:
                logger.exception(
                    "pipeline_callback_failed",
                    conversation_id=state.conversation_id
                )

    async def shutdown(self) -> None:
        """Cancel all pending timers."""
        async with self._states_lock:
            for state in self._states.values():
                if state.timer_task:
                    state.timer_task.cancel()
            
            # Wait for all timer tasks to finish cancellation
            tasks = [s.timer_task for s in self._states.values() if s.timer_task]
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
