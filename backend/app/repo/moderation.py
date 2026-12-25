"""Report storage shared by the SQLite demo and Postgres trial."""

from uuid import uuid4

from fastapi import HTTPException

from ..services.moderation import receipt
from .migrations import micros
from . import reviews

ROLES = ("support", "reviewer", "evidence_reviewer")


def audit(
    db,
    now,
    action,
    reason,
    *,
    actor=None,
    subject=None,
    case=None,
    version=None,
    revision=None,
    before=None,
    after=None,
):
    event = str(uuid4())
    db.execute(
        """INSERT INTO moderation_events
    (id,case_id,actor,subject,action,reason,case_version,previous_status,next_status,occurred_at,listing_revision)
    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            event,
            case,
            actor,
            subject,
            action,
            reason,
            version,
            before,
            after,
            micros(now),
            revision,
        ),
    )
    return event


def reviewer_available(db, uid):
    # Keep the grant until assignment commits so a concurrent revocation can requeue it.
    sql = "SELECT 1 FROM staff_grants WHERE user_id=? AND role='reviewer'"
    if hasattr(db, "inventory"):
        sql += " FOR SHARE"
    return db.execute(sql, (uid,)).fetchone() is not None


def roles(db, uid):
    return {
        r[0]
        for r in db.execute(
            """SELECT role FROM staff_grants WHERE user_id=?
            UNION ALL SELECT 'evidence_reviewer' FROM evidence_grants WHERE user_id=?""",
            (uid, uid),
        )
    }


def provision(db, now, name, role, grant):
    account = db.execute(
        "SELECT id FROM users WHERE lower(name)=lower(?) AND is_system=0", (name,)
    ).fetchone()
    if not account or role not in ROLES:
        raise ValueError("Expected an existing non-system account and a supported role")
    uid = account[0]
    if role == "evidence_reviewer":
        if grant:
            result = db.execute(
                "INSERT INTO evidence_grants VALUES(?) ON CONFLICT DO NOTHING", (uid,)
            )
        else:
            result = db.execute("DELETE FROM evidence_grants WHERE user_id=?", (uid,))
            if result.rowcount:
                reviews.revoke(db, now, uid)
    elif grant:
        result = db.execute(
            "INSERT INTO staff_grants VALUES(?,?) ON CONFLICT DO NOTHING", (uid, role)
        )
    else:
        result = db.execute(
            "DELETE FROM staff_grants WHERE user_id=? AND role=?", (uid, role)
        )
    if result.rowcount:
        audit(db, now, "grant" if grant else "revoke", role, subject=uid)
        if not grant and role == "reviewer":
            released = db.execute(
                """UPDATE report_cases SET status='Open',version=version+1,reviewer=NULL
              WHERE status='In review' AND reviewer=? RETURNING id,version""",
                (uid,),
            ).fetchall()
            held = db.execute(
                """UPDATE report_cases SET reviewer=NULL,version=version+1
              WHERE outcome='suspended' AND reviewer=? RETURNING id,version""",
                (uid,),
            ).fetchall()
            for row in held:
                audit(
                    db,
                    now,
                    "unassign",
                    "grant_revoked",
                    subject=uid,
                    case=row["id"],
                    version=row["version"],
                    before="Suspended",
                    after="Suspended",
                )
            for row in released:
                audit(
                    db,
                    now,
                    "unassign",
                    "grant_revoked",
                    subject=uid,
                    case=row["id"],
                    version=row["version"],
                    before="In review",
                    after="Open",
                )
    return uid


def open_case(db, now, uid, booking, category, event=None):
    reference = str(uuid4())
    db.execute(
        """INSERT INTO report_cases(id,reporter,booking_id,category,source_event,created_at)
      VALUES(?,?,?,?,?,?)""",
        (reference, uid, booking, category, event, micros(now)),
    )
    audit(
        db, now, "report", category, actor=uid, case=reference, version=1, after="Open"
    )
    return reference


def reporter_view(db, uid, reference):
    row = db.execute(
        "SELECT * FROM report_cases WHERE reporter=? AND id=?", (uid, reference)
    ).fetchone()
    if not row:
        raise HTTPException(404, "report_missing")
    return receipt(row)


def booking_reports(db, uid):
    reports = {}
    for row in db.execute(
        "SELECT * FROM report_cases WHERE reporter=? ORDER BY created_at,id", (uid,)
    ):
        reports.setdefault(row["booking_id"], []).append(receipt(row))
    return reports


def visible_cases(db, uid, grants, reference=None):
    if not grants.intersection({"reviewer", "support"}):
        raise HTTPException(403, "forbidden")
    sql = """SELECT c.*,b.station,b.driver,s.owner,s.archived,
      coalesce(r.revision,0) AS revision,h.submitted_revision,h.reason AS hold_reason
      FROM report_cases c
      JOIN bookings b ON b.id=c.booking_id JOIN stations s ON s.id=b.station
      LEFT JOIN listing_revisions r ON r.station=b.station
      LEFT JOIN listing_holds h ON h.case_id=c.id AND h.released_at IS NULL
      WHERE b.driver<>? AND s.owner<>? AND c.reporter<>?"""
    args = [uid, uid, uid]
    if "support" not in grants:
        sql += " AND c.reviewer=?"
        args.append(uid)
    if reference is None:
        sql += " AND (c.status<>'Closed' OR h.case_id IS NOT NULL) ORDER BY c.created_at,c.id"
    else:
        sql += " AND c.id=?"
        args.append(reference)
    return db.execute(sql, args)


def revise(db, station, now):
    reviews.invalidate(db, now, station)
    db.execute(
        """INSERT INTO listing_revisions(station,revision) VALUES(?,1)
      ON CONFLICT(station) DO UPDATE SET revision=listing_revisions.revision+1""",
        (station,),
    )


def held(db, station):
    return (
        db.execute(
            "SELECT 1 FROM listing_holds WHERE station=? AND released_at IS NULL",
            (station,),
        ).fetchone()
        is not None
    )


def owner_holds(db, uid):
    result = {}
    for row in db.execute(
        """SELECT h.station,h.case_id,h.reason,c.version,coalesce(r.revision,0) AS revision,
        h.revision AS original,h.submitted_revision FROM listing_holds h
        JOIN report_cases c ON c.id=h.case_id JOIN stations s ON s.id=h.station
        LEFT JOIN listing_revisions r ON r.station=h.station
        WHERE s.owner=? AND h.released_at IS NULL ORDER BY h.case_id""",
        (uid,),
    ):
        result.setdefault(row["station"], []).append(
            dict(
                id=row["case_id"],
                reason=row["reason"],
                version=row["version"],
                revision=row["revision"],
                edited=row["revision"] > row["original"],
                submitted=row["submitted_revision"] == row["revision"],
            )
        )
    return result
