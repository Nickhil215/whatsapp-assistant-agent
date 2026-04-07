"""Adapter for the whatsapp-web.js Node.js sidecar bridge.

Bridge exposes:
  GET  /events  — SSE stream of inbound messages
  POST /send    — send a message  {"to": "jid", "text": "..."}
  GET  /health  — returns {"status": "ok"}
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime, timezone

import httpx
import structlog

from adapters.base import InboundMessage, WhatsAppAdapter

logger = structlog.get_logger(__name__)


class WebJSBridgeAdapter(WhatsAppAdapter):
    def __init__(self, bridge_url: str, sse_timeout: int = 0) -> None:
        self._url = bridge_url.rstrip("/")
        self._sse_timeout = sse_timeout if sse_timeout > 0 else None

    async def connect(self) -> None:
        """Verify the bridge is reachable."""
        async with httpx.AsyncClient(timeout=10) as client:
            try:
                r = await client.get(f"{self._url}/health")
                r.raise_for_status()
                logger.info("bridge_connected", url=self._url)
            except Exception as exc:
                raise ConnectionError(
                    f"Cannot reach WhatsApp bridge at {self._url}: {exc}"
                ) from exc

    async def listen(self) -> AsyncIterator[InboundMessage]:
        """Stream inbound messages via SSE. Reconnects on disconnect."""
        while True:
            try:
                async with httpx.AsyncClient(timeout=None) as client:
                    async with client.stream(
                        "GET",
                        f"{self._url}/events",
                        timeout=self._sse_timeout,
                    ) as response:
                        response.raise_for_status()
                        logger.info("sse_stream_open")
                        async for line in response.aiter_lines():
                            line = line.strip()
                            if not line or not line.startswith("data:"):
                                continue
                            payload = line[5:].strip()
                            if payload == "[DONE]":
                                break
                            msg = self._parse_event(payload)
                            if msg is not None:
                                yield msg
            except Exception as exc:
                logger.warning("sse_stream_error", error=str(exc))
                import asyncio
                await asyncio.sleep(5)

    def _parse_event(self, payload: str) -> InboundMessage | None:
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            logger.warning("sse_parse_error", payload=payload[:200])
            return None

        try:
            ts_raw = data.get("timestamp")
            if isinstance(ts_raw, (int, float)):
                # whatsapp-web.js returns Unix seconds
                ts = datetime.fromtimestamp(ts_raw, tz=timezone.utc)
            else:
                ts = datetime.now(tz=timezone.utc)

            return InboundMessage(
                wa_message_id=data["id"],
                sender_id=data["from"],
                sender_name=data.get("senderName", data["from"]),
                text=data.get("body") or None,
                timestamp=ts,
                is_group=data.get("isGroup", False),
                has_media=data.get("hasMedia", False),
                chat_id=data.get("chatId", data["from"]),
            )
        except (KeyError, TypeError) as exc:
            logger.warning("sse_event_malformed", error=str(exc), data=data)
            return None

    async def send(self, to: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{self._url}/send",
                json={"to": to, "text": text},
            )
            resp.raise_for_status()
            logger.info("message_sent", to=to, length=len(text))

    async def disconnect(self) -> None:
        logger.info("bridge_disconnected")
