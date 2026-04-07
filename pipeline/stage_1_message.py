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
        msg = ctx.raw_message
        log = logger.bind(wa_id=msg.wa_message_id, sender=msg.sender_id)

        # ── Ignore-list check ──────────────────────────────────────────────────
        sender_lower = msg.sender_id.lower()
        sender_name_lower = msg.sender_name.lower()
        ignore = [c.lower() for c in self._persona.ignore_contacts]
        if sender_lower in ignore or sender_name_lower in ignore:
            ctx.skipped = True
            ctx.skip_reason = "contact_ignored"
            log.info("message_ignored", reason="contact_on_ignore_list")
            return ctx

        # ── Group filter ───────────────────────────────────────────────────────
        if msg.is_group and self._cfg.pipeline.ignore_groups:
            ctx.skipped = True
            ctx.skip_reason = "group_message"
            log.info("message_skipped", reason="group")
            return ctx

        # ── Deduplication ──────────────────────────────────────────────────────
        if self._q.message_exists(msg.wa_message_id):
            ctx.skipped = True
            ctx.skip_reason = "duplicate"
            log.info("message_skipped", reason="duplicate")
            return ctx

        # ── Ensure contact exists in DB ────────────────────────────────────────
        override = self._contacts.get(sender_lower) or self._contacts.get(
            sender_name_lower
        )

        # Determine mode: persona auto-list > contacts.yaml > DB > default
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

        # Check DB for existing contact settings
        db_contact = self._q.get_contact(msg.sender_id)
        if db_contact:
            # DB mode can be overridden by config; config always wins at runtime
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

        # ── Media-only handling ────────────────────────────────────────────────
        if msg.has_media and not msg.text:
            canned = self._cfg.pipeline.media_canned_reply
            # Store the inbound message
            msg_id = self._q.store_message(
                contact_id=msg.sender_id,
                direction="inbound",
                body="[media]",
                wa_message_id=msg.wa_message_id,
            )
            ctx.message_id = msg_id
            ctx.skipped = True
            ctx.skip_reason = "media_only"
            ctx.final_action = "canned_reply" if canned else "skipped"
            log.info("message_media_only", canned_reply=bool(canned))
            return ctx

        # ── Store inbound message ──────────────────────────────────────────────
        msg_id = self._q.store_message(
            contact_id=msg.sender_id,
            direction="inbound",
            body=msg.text,
            wa_message_id=msg.wa_message_id,
        )
        ctx.message_id = msg_id
        log.info(
            "message_ingested",
            message_id=msg_id,
            mode=mode,
            priority=priority,
            text_len=len(msg.text or ""),
        )
        return ctx
