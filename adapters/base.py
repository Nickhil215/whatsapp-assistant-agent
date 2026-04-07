"""Abstract base for WhatsApp adapters.

Swap the implementation without touching pipeline code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime


@dataclass
class InboundMessage:
    """Normalised inbound message from any WhatsApp adapter."""
    wa_message_id: str
    sender_id: str        # WhatsApp JID
    sender_name: str      # Display name from WhatsApp
    text: str | None      # None for media-only messages
    timestamp: datetime
    is_group: bool
    has_media: bool
    chat_id: str          # Same as sender_id for 1:1, group JID for groups


class WhatsAppAdapter(ABC):
    """Interface that every WhatsApp transport must implement."""

    @abstractmethod
    async def connect(self) -> None:
        """Establish connection / start the bridge."""

    @abstractmethod
    async def listen(self) -> AsyncIterator[InboundMessage]:
        """Yield inbound messages as they arrive. Must run forever."""

    @abstractmethod
    async def send(self, to: str, text: str) -> None:
        """Send *text* to WhatsApp JID *to*."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Graceful shutdown."""
