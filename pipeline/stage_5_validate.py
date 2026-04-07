"""Stage 5 — Validation / Quality Gate.

Checks run in order. ALL must pass for auto-send to proceed.
"""

from __future__ import annotations

import re

import structlog

from pipeline.context import PipelineContext
from services.config_loader import BlocklistConfig
from utils.text import detect_script

logger = structlog.get_logger(__name__)

# Patterns that suggest hallucinated content (only a problem if NOT present in history)
_HALLUCINATION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\+?\d[\d\s\-().]{7,}\d"),   # phone numbers
    re.compile(r"https?://\S+"),               # URLs
    re.compile(r"\$\s?\d+[\d,.]*"),            # prices
    re.compile(r"\b\d{1,3}[A-Za-z\s,]{1,30}\b\d{4,6}\b"),  # addresses with postcodes
]

# Slang / emoji patterns for tone check
_SLANG_PATTERN = re.compile(
    r"(lol|lmao|omg|wtf|idk|tbh|ngl|bruh|gonna|wanna|gotta|ain't|"
    r"[\U0001F300-\U0001FAFF])",  # basic emoji range
    re.IGNORECASE,
)


class Validator:
    def __init__(self, blocklist: BlocklistConfig) -> None:
        self._blocklist = blocklist

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        reply = ctx.generated_reply or ""
        errors: list[str] = []
        log = logger.bind(message_id=ctx.message_id)

        # Build full context text for hallucination check
        history_text = " ".join(
            m["content"] for m in ctx.assembled_messages
        )

        # 1. Not empty
        if not reply.strip():
            errors.append("empty_reply")

        # 2. Length bounds (2–2000 chars)
        if reply and not (2 <= len(reply) <= 2000):
            errors.append(f"length_out_of_bounds:{len(reply)}")

        # 3. Hallucination scan
        for pattern in _HALLUCINATION_PATTERNS:
            for match in pattern.finditer(reply):
                candidate = match.group()
                if candidate not in history_text:
                    errors.append(f"hallucinated_content:{candidate[:40]}")
                    break  # one error per pattern type is enough

        # 4. Language match
        if reply and ctx.raw_message.text:
            inbound_script = detect_script(ctx.raw_message.text)
            reply_script = detect_script(reply)
            if inbound_script != reply_script and inbound_script != "latin":
                errors.append(
                    f"language_mismatch:expected={inbound_script},got={reply_script}"
                )

        # 5. Blocklist
        reply_lower = reply.lower()
        for phrase in self._blocklist.phrases:
            if phrase.lower() in reply_lower:
                errors.append(f"blocklist_hit:{phrase}")

        # 6. Tone check
        if ctx.classification == "professional" and reply:
            if _SLANG_PATTERN.search(reply):
                errors.append("tone_mismatch:slang_in_professional_reply")

        ctx.validation_errors = errors
        ctx.validation_pass = len(errors) == 0

        if ctx.validation_pass:
            log.info("validation_passed")
        else:
            log.warning("validation_failed", errors=errors)

        return ctx
