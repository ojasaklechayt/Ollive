"""
In-process SSE cancellation registry.

When the frontend hits `POST /conversations/{id}/cancel`, the cancel
endpoint looks up the asyncio.Event for that conversation and sets it.
The SSE event generator checks the event between every streamed chunk and
stops cleanly when it is set, then saves the partial response to the DB.

The registry is a plain dict keyed by conversation_id (string).
It lives in process memory, which is fine for a single-worker dev setup.
A multi-worker production deployment would need a shared store (e.g. Redis).
"""

import asyncio

# Maps conversation_id → asyncio.Event for in-flight streams.
_cancel_events: dict[str, asyncio.Event] = {}


def register_cancel_event(conversation_id: str) -> asyncio.Event:
    """Create and store a cancellation event for a new stream.

    Called at the start of each SSE stream.  The returned event is polled
    inside the streaming generator; setting it causes the stream to stop
    after the current chunk.
    """
    event = asyncio.Event()
    _cancel_events[conversation_id] = event
    return event


def cancel_stream(conversation_id: str) -> bool:
    """Signal the active stream for a conversation to stop.

    Sets the event so the generator breaks out of its loop on the next
    iteration.  Returns True if an active stream was found, False otherwise.
    """
    event = _cancel_events.get(conversation_id)
    if event:
        event.set()
        return True
    return False


def unregister_cancel_event(conversation_id: str) -> None:
    """Remove the cancel event once the stream has ended (normally or cancelled).

    Called in the `finally` block of the SSE generator to avoid leaking
    entries in the dict for completed conversations.
    """
    _cancel_events.pop(conversation_id, None)
