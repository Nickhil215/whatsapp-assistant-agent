"""Stage 1 — Message Ingest.

Responsibilities:
- Deduplicate by wa_message_id
- Skip group messages (unless whitelisted)
- Handle media-only messages
- Ensure contact row exists in DB
- Store raw inbound message
- Determine contact mode (auto / approve / silent) from config + DB
"""

from __future__ import annotations

import structlog

from db.queries import Queries
from pipeline.context import PipelineContext
from services.config_loader import AgentConfig, ContactsConfig, PersonaConfig

logger = structlog.get_logger(__name__)


class MessageIngester:
    def __init__(
        self,
        queries: Queries,
        agent_config: AgentConfig,
        persona: PersonaConfig,
        contacts_config: ContactsConfig,
    ) -> None:
        self._q = queries
        self._cfg = agent_config
        self._persona = persona
        self._contacts = {c.id.lower(): c for c in contacts_config.contacts}

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        log = logger.bind(sender=ctx.messages[0].sender_id)
        
        # 1. Deduplicate and filter messages in the burst
        valid_messages = []
        first_skip_reason = None
        for msg in ctx.messages:
            # -- Ignore-list check --
            sender_lower = msg.sender_id.lower()
            sender_name_lower = msg.sender_name.lower()
            ignore = [c.lower() for c in self._persona.ignore_contacts]
            if sender_lower in ignore or sender_name_lower in ignore:
                log.info("message_ignored", wa_id=msg.wa_message_id, reason="contact_on_ignore_list")
                first_skip_reason = first_skip_reason or "contact_ignored"
                continue

            # -- Group filter --
            if msg.is_group and self._cfg.pipeline.ignore_groups:
                log.info("message_skipped", wa_id=msg.wa_message_id, reason="group")
                first_skip_reason = first_skip_reason or "group_message"
                continue

            # -- Deduplication --
            if self._q.message_exists(msg.wa_message_id):
                log.info("message_skipped", wa_id=msg.wa_message_id, reason="duplicate")
                first_skip_reason = first_skip_reason or "duplicate"
                continue
            
            valid_messages.append(msg)

        if not valid_messages:
            ctx.skipped = True
            ctx.skip_reason = first_skip_reason or "no_valid_messages_in_burst"
            return ctx

        # Update context to only include valid messages
        ctx.messages = valid_messages
        msg = ctx.messages[0] # Use first valid message for contact settings

        # ── Ensure contact exists in DB ────────────────────────────────────────
        sender_lower = msg.sender_id.lower()
        sender_name_lower = msg.sender_name.lower()
        override = self._contacts.get(sender_lower) or self._contacts.get(sender_name_lower)

        mode = self._cfg.pipeline.default_mode
        priority = "normal"
        notes = None

        auto_ids = [c.lower() for c in self._persona.auto_reply_contacts]
        if sender_lower in auto_ids or sender_name_lower in auto_ids:
            mode = "auto"

        if override:
            mode = override.mode
            priority = override.priority
            notes = override.notes

        db_contact = self._q.get_contact(msg.sender_id)
        if db_contact:
            if not override and sender_lower not in auto_ids:
                mode = db_contact["mode"]
            priority = db_contact["priority"] if not override else priority
            notes = notes or db_contact["notes"]

        self._q.upsert_contact(
            contact_id=msg.sender_id,
            name=msg.sender_name,
            mode=mode,
            priority=priority,
            notes=notes,
        )

        ctx.contact_mode = mode
        ctx.contact_priority = priority
        ctx.contact_notes = notes

        # ── Store and process all messages in burst ───────────────────────────
        for m in ctx.messages:
            body = m.text
            if m.has_media and not m.text:
                body = "[media]"
                if not ctx.skipped: # Only trigger media canned reply once for the burst
                    ctx.skipped = True
                    ctx.skip_reason = "media_only"
                    canned = self._cfg.pipeline.media_canned_reply
                    ctx.final_action = "canned_reply" if canned else "skipped"

            msg_id = self._q.store_message(
                contact_id=m.sender_id,
                direction="inbound",
                body=body,
                wa_message_id=m.wa_message_id,
            )
            ctx.message_ids.append(msg_id)
            
            log.info(
                "message_ingested",
                message_id=msg_id,
                wa_id=m.wa_message_id,
                text_len=len(m.text or ""),
            )

        return ctx
