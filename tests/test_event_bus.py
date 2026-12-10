"""Tests for the event bus and transactional outbox."""

from sqlalchemy import select

from app.core.events.base import DomainEvent
from app.core.events.bus import EventBus
from app.core.events.models import OutboxEvent
from app.db.enums import OutboxStatus


async def test_immediate_dispatch_and_dedup():
    bus = EventBus()
    calls: list[str] = []

    async def handler(event: DomainEvent) -> None:
        calls.append(event.event_id)

    bus.subscribe("test.created", handler)
    event = DomainEvent(type="test.created", payload={"x": 1})

    await bus.publish(event)
    await bus.publish(event)  # same event id -> deduplicated

    assert len(calls) == 1
    assert calls[0] == event.event_id


async def test_outbox_publish_and_dispatch(session):
    bus = EventBus()
    received: list[DomainEvent] = []

    async def handler(event: DomainEvent) -> None:
        received.append(event)

    bus.subscribe("duty.created", handler)

    event = DomainEvent(type="duty.created", payload={"duty_id": 7})
    await bus.publish(event, session=session)
    await session.commit()

    count = await bus.dispatch_pending(session)
    assert count == 1
    assert len(received) == 1
    assert received[0].payload["duty_id"] == 7

    row = (await session.execute(select(OutboxEvent))).scalar_one()
    assert row.status == OutboxStatus.DISPATCHED.value


async def test_failed_event_becomes_dead(session):
    bus = EventBus()

    async def failing(event: DomainEvent) -> None:
        raise RuntimeError("boom")

    bus.subscribe("bad.event", failing)
    await bus.publish(DomainEvent(type="bad.event"), session=session)
    await session.commit()

    # max_attempts=1 -> fails immediately and becomes dead.
    await bus.dispatch_pending(session, max_attempts=1)
    row = (await session.execute(select(OutboxEvent))).scalar_one()
    assert row.status == OutboxStatus.DEAD.value
    assert row.attempts == 1
    assert "boom" in row.last_error


async def test_event_version_and_payload_roundtrip(session):
    bus = EventBus()
    bus.subscribe("schedule.published", lambda e: None)

    event = DomainEvent(
        type="schedule.published", version=2, payload={"day": "monday"},
        aggregate_type="schedule", aggregate_id="42",
    )
    await bus.publish(event, session=session)
    await session.commit()

    row = (await session.execute(select(OutboxEvent))).scalar_one()
    assert row.event_id == event.event_id
    assert row.version == 2
    assert row.aggregate_type == "schedule"
    assert row.aggregate_id == "42"
