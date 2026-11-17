"""Push small change notices to a branch's WebSocket group after the database commit.

Clients refetch details over the REST API; events only say what changed. One request often saves
the same row several times, so events are collected per transaction and each record is sent once.
"""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def branch_group(branch_id):
    return f"branch.{branch_id}"


def _send(events):
    # Runs after the commit: any error here would turn a saved change into a 500 that clients retry.
    try:
        layer = get_channel_layer()
    except Exception:
        logger.exception("Channel layer unavailable; %s event(s) not published", len(events))
        return
    if layer is None:
        return
    for event in events:
        try:
            async_to_sync(layer.group_send)(branch_group(event["branch_id"]), {"type": "broadcast", "event": event})
        except Exception:
            # Real-time updates are best effort; never fail the request that caused them.
            logger.exception("Could not publish %s", event["type"])


def _pending_events(connection):
    """The event buffer for the current transaction, registering its flush on first use."""
    state = getattr(connection, "_realtime_state", None)
    if state and any(entry[1] is state["flush"] for entry in connection.run_on_commit):
        return state["events"]
    events = {}

    def flush():
        _send(list(events.values()))

    connection._realtime_state = {"events": events, "flush": flush}
    transaction.on_commit(flush)
    return events


def publish(event_type, branch_id, record_id, **data):
    """Queue `event_type` for the branch; a later event for the same record replaces an earlier one."""
    if not branch_id:
        return
    event = {
        "type": event_type,
        "branch_id": str(branch_id),
        "id": str(record_id),
        "sent_at": timezone.now().isoformat(),
        **data,
    }
    connection = transaction.get_connection()
    if not connection.in_atomic_block:
        _send([event])
        return
    events = _pending_events(connection)
    key = (event_type.split(".")[0], str(record_id))
    previous = events.pop(key, None)
    # A record created in this transaction stays "created" when it is updated again, and keeps the extra
    # fields only the created event carries (e.g. a kitchen ticket's order_type and table_numbers).
    if previous and previous["type"].endswith(".created") and event_type.endswith(".updated"):
        event = {**previous, **event, "type": previous["type"]}
    events[key] = event
