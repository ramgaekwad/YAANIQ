"""Transactional inbox delivery for moderation outcomes. No external transport."""

import asyncio
import logging
from time import monotonic
from starlette.concurrency import run_in_threadpool

from ..core.clock import read_clock
from .migrations import micros
from .reviews import cleanup

MAX_ATTEMPTS = 5
logger = logging.getLogger(__name__)


def enqueue(db, now, event, recipient, message):
    db.execute(
        """INSERT INTO moderation_deliveries(event_id,recipient,message,next_attempt)
       SELECT ?,id,?,? FROM users WHERE id=? AND is_system=0
       ON CONFLICT(event_id,recipient,channel) DO NOTHING""",
        (event, message, micros(now), recipient),
    )


def publish(db, now, row):
    note = db.execute(
        """INSERT INTO notifications(user_id,message,created_at)
       VALUES(?,?,?) RETURNING id""",
        (row["recipient"], row["message"], now.isoformat()),
    ).fetchone()[0]
    db.execute(
        """UPDATE moderation_deliveries SET notification_id=?
       WHERE event_id=? AND recipient=? AND notification_id IS NULL""",
        (note, row["event_id"], row["recipient"]),
    )


def drain(repo, clock, limit=20):
    """Claim one row per transaction. A crash rolls back both insert and receipt."""
    # An earlier undelivered outcome blocks only the same case and recipient.
    # Otherwise a delayed suspension could appear after its restoration.
    due = """SELECT d.* FROM moderation_deliveries d
          JOIN moderation_events e ON e.id=d.event_id
          WHERE d.notification_id IS NULL AND d.attempts<? AND d.next_attempt<=?
          AND NOT EXISTS (
            SELECT 1 FROM moderation_events prior
            JOIN moderation_deliveries pending ON pending.event_id=prior.id
            WHERE prior.case_id=e.case_id AND prior.case_version<e.case_version
            AND pending.recipient=d.recipient AND pending.notification_id IS NULL)
          ORDER BY d.next_attempt,e.case_version,d.event_id,d.recipient LIMIT 1"""
    with repo.connect() as db:
        if not db.execute(due, (MAX_ATTEMPTS, micros(read_clock(clock)))).fetchone():
            return 0
    delivered = 0
    for _ in range(limit):
        with repo.connect(write=True) as db:
            now = read_clock(clock)
            lock = " FOR UPDATE OF d SKIP LOCKED" if hasattr(db, "inventory") else ""
            row = db.execute(due + lock, (MAX_ATTEMPTS, micros(now))).fetchone()
            if not row:
                break
            db.execute("SAVEPOINT inbox_attempt")
            try:
                publish(db, now, row)
            except Exception:
                db.execute("ROLLBACK TO SAVEPOINT inbox_attempt")
                delay = 2 ** row["attempts"] * 1_000_000
                db.execute(
                    """UPDATE moderation_deliveries SET attempts=attempts+1,next_attempt=?
                   WHERE event_id=? AND recipient=?""",
                    (micros(now) + delay, row["event_id"], row["recipient"]),
                )
                logger.warning(
                    "Inbox delivery failed on attempt %d", row["attempts"] + 1
                )
            else:
                delivered += 1
            db.execute("RELEASE SAVEPOINT inbox_attempt")
    return delivered


def retry_exhausted(db):
    return db.execute(
        """UPDATE moderation_deliveries SET attempts=0,next_attempt=0
       WHERE attempts>=? AND notification_id IS NULL""",
        (MAX_ATTEMPTS,),
    ).rowcount


async def worker(repo, clock, stop, health=None):
    while not stop.is_set():
        try:
            await run_in_threadpool(cleanup, repo, clock)
            count = await run_in_threadpool(drain, repo, clock)
            if health is not None:
                health.last_delivery_check = monotonic()
        except Exception:
            logger.warning("Inbox worker could not reach the delivery queue")
            count = 0
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.1 if count == 20 else 2)
        except asyncio.TimeoutError:
            pass
