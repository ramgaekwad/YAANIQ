"""Arrival code policy. Only issuance returns digits, never a receipt or read."""

from datetime import datetime, timezone, timedelta
import hmac
import json
import os
import secrets

from fastapi import HTTPException
from ..repo.migrations import micros

SECOND = 1_000_000
WINDOW = 900 * SECOND


def utc(value):
    if value is None:
        return None
    instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=value)
    return instant.isoformat().replace("+00:00", "Z")


def keys():
    try:
        config = json.loads(os.environ.get("YAANIQ_VISIT_KEYS", "{}"))
        if not isinstance(config, dict):
            return {}
        result = {name: bytes.fromhex(value) for name, value in config.items()}
        if all(name and len(value) >= 32 for name, value in result.items()):
            return result
    except (ValueError, TypeError):
        pass
    return {}


def mac(ring, name, purpose, booking, version, digits):
    if name not in ring:
        raise HTTPException(503, "temporarily_unavailable")
    message = f"{purpose}:{booking}:{version}:{digits}".encode("ascii")
    return hmac.digest(ring[name], message, "sha256")


def throttle(db, uid, operation, now):
    limit = 10 if operation == "code" else 20
    row = db.execute(
        """SELECT created_at FROM visit_receipts
        WHERE user_id=? AND operation=? AND created_at>?
        AND (operation='code' OR status>=400)
        ORDER BY created_at DESC LIMIT 1 OFFSET ?""",
        (uid, operation, now - WINDOW, limit - 1),
    ).fetchone()
    return row[0] + WINDOW if row else None


class Arrivals:
    def __init__(self, db, booking, now, end, driver):
        self.db = db
        self.booking = booking
        self.now = micros(now)
        self.end = micros(end)
        self.ring = keys()
        self.rows = db.execute(
            "SELECT * FROM arrival_codes WHERE booking_id=? ORDER BY version",
            (booking,),
        ).fetchall()
        self.last = self.rows[-1] if self.rows else None
        self.remaining = 3 - len(self.rows)
        self.next_at = throttle(db, driver, "code", self.now)
        if self.last:
            self.next_at = max(self.next_at or 0, self.last["issued_at"] + 60 * SECOND)

    @property
    def state(self):
        if not self.last:
            return "none"
        if self.last["consumed_at"] is not None:
            return "consumed"
        if self.last["invalidated_at"] is not None:
            return self.last["invalidation_reason"]
        return "expired" if self.now >= self.last["expires_at"] else "live"

    def check_issue(self):
        if not self.remaining:
            raise HTTPException(429, "limit_reached")
        if self.next_at and self.now < self.next_at:
            wait = (self.next_at - self.now + SECOND - 1) // SECOND
            raise HTTPException(429, "cooldown", headers={"Retry-After": str(wait)})
        if not self.ring or any(row["key_id"] not in self.ring for row in self.rows):
            raise HTTPException(503, "temporarily_unavailable")

    def issue(self):
        self.check_issue()
        version = len(self.rows) + 1
        key_id = next(iter(self.ring))
        for _ in range(32):
            digits = f"{secrets.randbelow(1000000):06d}"
            if not any(
                hmac.compare_digest(
                    row["digest"],
                    mac(
                        self.ring,
                        row["key_id"],
                        "arrival",
                        self.booking,
                        row["version"],
                        digits,
                    ),
                )
                for row in self.rows
            ):
                break
        else:
            raise HTTPException(503, "temporarily_unavailable")
        expiry = min(self.now + 300 * SECOND, self.end)
        self.db.execute(
            """UPDATE arrival_codes SET invalidated_at=?,invalidation_reason='revoked'
            WHERE booking_id=? AND consumed_at IS NULL AND invalidated_at IS NULL""",
            (self.now, self.booking),
        )
        digest = mac(self.ring, key_id, "arrival", self.booking, version, digits)
        self.db.execute(
            """INSERT INTO arrival_codes(booking_id,version,digest,key_id,issued_at,expires_at)
            VALUES(?,?,?,?,?,?)""",
            (self.booking, version, digest, key_id, self.now, expiry),
        )
        return dict(
            version=version,
            code=digits,
            expires_at=utc(expiry),
            remaining_issues=self.remaining - 1,
        )

    def check_start(self, host):
        until = throttle(self.db, host, "start", self.now)
        if until:
            raise HTTPException(
                429,
                "limit_reached",
                headers={"Retry-After": str((until - self.now + SECOND - 1) // SECOND)},
            )
        if self.state == "expired":
            raise HTTPException(410, "code_expired")
        if self.state == "locked":
            raise HTTPException(429, "code_locked")
        if self.state != "live":
            raise HTTPException(409, "state_changed")
        if self.last["key_id"] not in self.ring:
            raise HTTPException(503, "temporarily_unavailable")

    def redeem(self, version, digits):
        """Return counted failures normally so the caller can commit them."""
        row = self.last
        if row["version"] != version:
            return 409, "state_changed"
        digest = mac(self.ring, row["key_id"], "arrival", self.booking, version, digits)
        if not hmac.compare_digest(digest, row["digest"]):
            locked = row["failed_count"] == 4
            self.db.execute(
                """UPDATE arrival_codes SET failed_count=failed_count+1,
                invalidated_at=?,invalidation_reason=? WHERE id=?""",
                (self.now if locked else None, "locked" if locked else None, row["id"]),
            )
            return (429, "code_locked") if locked else (422, "invalid_code")
        changed = self.db.execute(
            """UPDATE arrival_codes SET consumed_at=? WHERE id=?
            AND invalidated_at IS NULL AND consumed_at IS NULL AND expires_at>?""",
            (self.now, row["id"], self.now),
        ).rowcount
        if changed != 1:
            raise HTTPException(409, "state_changed")
        return None
