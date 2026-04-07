"""Tests for ConversationManager — burst handling, debouncing, and concurrency."""

import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone

import pytest
from services.conversation_manager import ConversationManager
from adapters.base import InboundMessage

def make_msg(wa_id="msg_001", chat_id="user_1"):
    return InboundMessage(
        wa_message_id=wa_id,
        sender_id=chat_id,
        sender_name="Test User",
        text=f"text {wa_id}",
        timestamp=datetime.now(timezone.utc),
        is_group=False,
        has_media=False,
        chat_id=chat_id,
    )

@pytest.mark.asyncio
async def test_burst_aggregation():
    """Verify that multiple messages from the same user are aggregated into one call."""
    callback = AsyncMock()
    # Use a very short quiet period for testing
    manager = ConversationManager(process_callback=callback, quiet_period_s=0.1)
    
    # Send 3 messages quickly
    await manager.add_message(make_msg("m1"))
    await manager.add_message(make_msg("m2"))
    await manager.add_message(make_msg("m3"))
    
    # Wait longer than quiet_period_s
    await asyncio.sleep(0.2)
    
    # Verify callback was called once with 3 messages
    callback.assert_called_once()
    messages = callback.call_args[0][0]
    assert len(messages) == 3
    assert [m.wa_message_id for m in messages] == ["m1", "m2", "m3"]

@pytest.mark.asyncio
async def test_independent_conversations():
    """Verify that bursts from different users don't interfere."""
    callback = AsyncMock()
    manager = ConversationManager(process_callback=callback, quiet_period_s=0.1)
    
    # User 1 sends a burst
    await manager.add_message(make_msg("u1_m1", chat_id="user_1"))
    # User 2 sends a message
    await manager.add_message(make_msg("u2_m1", chat_id="user_2"))
    
    await asyncio.sleep(0.2)
    
    # Verify two separate calls
    assert callback.call_count == 2
    
    # Check calls (order might vary but arguments should be preserved)
    calls = callback.call_args_list
    bursts = [c[0][0] for c in calls]
    
    # Find user_1 burst
    u1_burst = next(b for b in bursts if b[0].sender_id == "user_1")
    assert len(u1_burst) == 1
    assert u1_burst[0].wa_message_id == "u1_m1"
    
    # Find user_2 burst
    u2_burst = next(b for b in bursts if b[0].sender_id == "user_2")
    assert len(u2_burst) == 1
    assert u2_burst[0].wa_message_id == "u2_m1"

@pytest.mark.asyncio
async def test_concurrency_lock():
    """Verify that a second burst waits for the previous one to finish for the same user."""
    
    evt = asyncio.Event()
    callback_count = 0
    
    async def slow_callback(messages):
        nonlocal callback_count
        callback_count += 1
        await evt.wait() # Block here
        
    manager = ConversationManager(process_callback=slow_callback, quiet_period_s=0.05)
    
    # First burst
    await manager.add_message(make_msg("m1"))
    await asyncio.sleep(0.1)
    
    assert callback_count == 1 # First one started
    
    # Second burst starts while first is still running (blocked on evt)
    await manager.add_message(make_msg("m2"))
    await asyncio.sleep(0.1)
    
    # Second one should be waiting for the lock, so call_count is still 1
    assert callback_count == 1
    
    # Unblock the first one
    evt.set()
    await asyncio.sleep(0.1)
    
    # Now second one should have finished
    assert callback_count == 2

@pytest.mark.asyncio
async def test_debounce_reset():
    """Verify that a new message resets the quiet period."""
    callback = AsyncMock()
    manager = ConversationManager(process_callback=callback, quiet_period_s=0.2)
    
    await manager.add_message(make_msg("m1"))
    await asyncio.sleep(0.1) # Halfway through quiet period
    
    # This should reset the timer
    await manager.add_message(make_msg("m2"))
    await asyncio.sleep(0.15) # Total 0.25 since m1, but only 0.15 since m2
    
    # Should not have triggered yet
    callback.assert_not_called()
    
    await asyncio.sleep(0.1) # Total 0.25 since m2
    callback.assert_called_once()
    assert len(callback.call_args[0][0]) == 2
