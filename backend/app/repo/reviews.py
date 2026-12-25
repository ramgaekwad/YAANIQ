"""Listing review metadata and disposable, fictional evidence."""

from uuid import uuid4

from fastapi import HTTPException

from .migrations import micros
from ..services.arrivals import utc

LIVE = "status IN ('Submitted','In review','Reviewed')"


def event(db, now, row, action, actor=None, subject=None, previous=None):
    db.execute(
        """INSERT INTO review_events
      (id,review_id,actor,subject,action,previous_status,next_status,occurred_at,version,reason)
      VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            str(uuid4()),
            row["id"],
            actor,
            subject,
            action,
            previous,
            row["status"],
            micros(now),
            row["version"],
            row["reason"],
        ),
    )


def change(db, now, row, action, status, *, actor=None, reviewer=None, reason=None):
    updated = db.execute(
        """UPDATE listing_reviews SET status=?,reason=?,reviewer=?,inspected=0,version=version+1
        WHERE id=? AND version=? RETURNING *""",
        (status, reason, reviewer, row["id"], row["version"]),
    ).fetchone()
    if not updated:
        raise HTTPException(409, "review_changed")
    if status not in ("Submitted", "In review", "Reviewed"):
        db.execute("DELETE FROM review_evidence WHERE review_id=?", (row["id"],))
    event(db, now, updated, action, actor, reviewer, row["status"])
    return updated


def active_rows(db, where, params):
    lock = " FOR UPDATE" if hasattr(db, "inventory") else ""
    return db.execute(
        f"SELECT * FROM listing_reviews WHERE {LIVE} AND {where} ORDER BY id{lock}",
        params,
    ).fetchall()


def expire(db, now):
    for row in active_rows(db, "expires_at<=?", (micros(now),)):
        change(db, now, row, "expire", "Expired")


def cleanup(repo, clock):
    from ..core.clock import read_clock

    with repo.connect() as db:
        if not db.execute(
            f"SELECT 1 FROM listing_reviews WHERE {LIVE} AND expires_at<=? LIMIT 1",
            (micros(read_clock(clock)),),
        ).fetchone():
            return
    with repo.connect(write=True) as db:
        expire(db, read_clock(clock))


def invalidate(db, now, station):
    for row in active_rows(db, "station=?", (station,)):
        change(db, now, row, "invalidate", "Invalidated")


def revoke(db, now, uid):
    for row in active_rows(db, "reviewer=? AND status='In review'", (uid,)):
        change(db, now, row, "unassign", "Submitted")


def sanitize_restore(db, now):
    # An older backup cannot establish which records were withdrawn later.
    # Discard all live evidence before returning a restored copy.
    for row in active_rows(db, "1=1", ()):
        change(db, now, row, "restore_cleanup", "Invalidated")
    db.execute("DELETE FROM review_evidence")


def badges(db, now, stations=None):
    restriction = ""
    args = (micros(now),)
    if stations is not None and hasattr(db, "inventory"):
        restriction = " AND l.station=ANY(?::bigint[])"
        args += (stations,)
    return {
        r[0]
        for r in db.execute(
            """SELECT l.station FROM listing_reviews l
        JOIN stations s ON s.id=l.station AND s.owner=l.owner
        JOIN review_evidence e ON e.review_id=l.id
        LEFT JOIN listing_revisions r ON r.station=s.id
        WHERE l.status='Reviewed' AND s.archived=0 AND l.expires_at>?
        AND l.revision=coalesce(r.revision,0)"""
            + restriction,
            args,
        )
    }


def brief(row):
    return dict(
        id=row["id"],
        version=row["version"],
        status=row["status"],
        reason=row["reason"],
        expires_at=utc(row["expires_at"]),
    )


def owner_status(db, uid, station):
    site = db.execute(
        """SELECT coalesce(r.revision,0) FROM stations s
        LEFT JOIN listing_revisions r ON r.station=s.id
        WHERE s.id=? AND s.owner=? AND s.archived=0""",
        (station, uid),
    ).fetchone()
    if not site:
        raise HTTPException(404, "listing_missing")
    row = db.execute(
        """SELECT * FROM listing_reviews WHERE station=? AND owner=? AND revision=?
        ORDER BY created_at DESC LIMIT 1""",
        (station, uid, site[0]),
    ).fetchone()
    return dict(revision=site[0], **(brief(row) if row else {"status": "Unreviewed"}))


def submit(db, now, uid, station, body, lifetime):
    current = owner_status(db, uid, station)
    if body.revision != current["revision"] or current["status"] in (
        "Submitted",
        "In review",
        "Reviewed",
    ):
        raise HTTPException(409, "review_changed")
    stamp = micros(now)
    last = db.execute(
        "SELECT max(created_at) FROM listing_reviews WHERE station=?", (station,)
    ).fetchone()[0]
    created = max(stamp, last + 1) if last is not None else stamp
    row = db.execute(
        """INSERT INTO listing_reviews(id,station,owner,revision,status,created_at,expires_at)
      VALUES(?,?,?,?,'Submitted',?,?) RETURNING *""",
        (
            str(uuid4()),
            station,
            uid,
            body.revision,
            created,
            stamp + lifetime * 1_000_000,
        ),
    ).fetchone()
    db.execute(
        "INSERT INTO review_evidence VALUES(?,?,?)",
        (row["id"], body.permission_record, body.checklist),
    )
    event(db, now, row, "submit", uid)
    return row


def eligible(db, uid, station):
    return not db.execute(
        "SELECT 1 FROM bookings WHERE station=? AND driver=? LIMIT 1", (station, uid)
    ).fetchone()


def may_review(db, uid, station, owner):
    lock = " FOR SHARE" if hasattr(db, "inventory") else ""
    if not db.execute(
        "SELECT 1 FROM evidence_grants WHERE user_id=?" + lock, (uid,)
    ).fetchone():
        raise HTTPException(403, "evidence_permission_required")
    if owner == uid or not eligible(db, uid, station):
        raise HTTPException(404, "review_missing")


def queue(db, uid, roles, now):
    support = "support" in roles
    if not support and "evidence_reviewer" not in roles:
        raise HTTPException(403, "forbidden")
    rows = db.execute(
        """SELECT l.* FROM listing_reviews l JOIN stations s ON s.id=l.station AND s.owner=l.owner
        LEFT JOIN listing_revisions r ON r.station=l.station
        WHERE s.archived=0 AND l.revision=coalesce(r.revision,0) AND l.owner<>?
        AND NOT EXISTS(SELECT 1 FROM bookings b WHERE b.station=l.station AND b.driver=?)
        AND ((l.status='Submitted' AND ?=1) OR (l.status='In review' AND l.reviewer=?))
        AND l.expires_at>? ORDER BY l.created_at,l.id""",
        (uid, uid, int(support), uid, micros(now)),
    )
    return [
        dict(
            id=r["id"],
            version=r["version"],
            station=r["station"],
            status=r["status"],
            created_at=utc(r["created_at"]),
        )
        for r in rows
    ]


def inspect(db, now, row, uid):
    if (
        row["status"] != "In review"
        or row["reviewer"] != uid
        or row["expires_at"] <= micros(now)
    ):
        raise HTTPException(404, "review_missing")
    payload = db.execute(
        "SELECT permission_record,checklist FROM review_evidence WHERE review_id=?",
        (row["id"],),
    ).fetchone()
    if not payload:
        raise HTTPException(404, "review_missing")
    if hasattr(db, "inventory"):
        plugs = {
            c["plug"]
            for unit in db.inventory(row["station"])
            for c in unit["connectors"]
        }
    else:
        plugs = {
            db.execute(
                "SELECT plug FROM stations WHERE id=?", (row["station"],)
            ).fetchone()[0]
        }
    expected = {"type2": {"Type 2"}, "ccs2": {"CCS2"}, "both": {"Type 2", "CCS2"}}[
        payload["checklist"]
    ]
    return dict(
        **dict(payload),
        plugs=sorted(plugs),
        matches=expected == plugs and payload["permission_record"] == "demo_permission",
    )
