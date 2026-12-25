"""Listing decisions inside a station-wide booking transaction."""

from fastapi import HTTPException

from . import lifecycle, moderation
from .deliveries import enqueue
from .migrations import micros
from ..services.moderation import REASONS, Restore, Suspend


def apply(db, now, row, command, uid):
    case, station = row["id"], row["station"]
    version = command.version
    if version != row["version"] or command.revision != row["revision"]:
        raise HTTPException(409, "state_changed")
    if isinstance(command, Suspend):
        if row["status"] != "In review" or row["archived"]:
            raise HTTPException(409, "state_changed")
        if command.reason != REASONS[row["category"]]:
            raise HTTPException(422, "invalid_reason")
        outcome, before, after = "suspended", "In review", "Suspended"
    elif isinstance(command, Restore):
        if row["outcome"] != "suspended":
            raise HTTPException(409, "state_changed")
        if (
            command.reason == "corrected"
            and row["submitted_revision"] != command.revision
        ):
            raise HTTPException(409, "correction_required")
        outcome, before, after = "restored", "Suspended", "Restored"
    else:
        raise ValueError("Unexpected listing decision")

    updated = db.execute(
        """UPDATE report_cases SET version=version+1,status='Closed',outcome=?
        WHERE id=? AND version=? AND reviewer=?""",
        (outcome, case, version, uid),
    )
    if not updated.rowcount:
        raise HTTPException(409, "state_changed")
    if isinstance(command, Suspend):
        db.execute(
            """INSERT INTO listing_holds(case_id,station,reason,revision)
          VALUES(?,?,?,?)""",
            (case, station, command.reason, command.revision),
        )
        pending = db.execute(
            "SELECT id FROM bookings WHERE station=? AND status='Requested' ORDER BY id",
            (station,),
        ).fetchall()
        for booking in pending:
            lifecycle.transition(db, now, booking["id"], "decline", kind="suspended")
        host_message = f"Listing #{station} suspended. Check Host space for the correction request."
        reporter_message = f"Your report for listing #{station} was reviewed. The listing was suspended."
    else:
        if not db.execute(
            "UPDATE listing_holds SET released_at=? WHERE case_id=? AND released_at IS NULL",
            (micros(now), case),
        ).rowcount:
            raise HTTPException(409, "state_changed")
        host_message = f"A hold on listing #{station} was lifted. Check Host space for its current status."
        reporter_message = f"A hold on listing #{station} was lifted after review."

    event = moderation.audit(
        db,
        now,
        command.action,
        command.reason,
        actor=uid,
        case=case,
        version=version + 1,
        revision=command.revision,
        before=before,
        after=after,
    )
    enqueue(db, now, event, row["owner"], host_message)
    if row["reporter"] != row["owner"]:
        enqueue(db, now, event, row["reporter"], reporter_message)
    return dict(row, status="Closed", outcome=outcome, version=version + 1)


def submit(db, now, uid, reference, command):
    row = db.execute(
        """SELECT c.version,h.revision AS original,h.submitted_revision,
       coalesce(r.revision,0) AS revision FROM listing_holds h
       JOIN stations s ON s.id=h.station JOIN report_cases c ON c.id=h.case_id
       LEFT JOIN listing_revisions r ON r.station=s.id
       WHERE s.owner=? AND s.archived=0 AND h.case_id=? AND h.released_at IS NULL""",
        (uid, reference),
    ).fetchone()
    if not row:
        raise HTTPException(404, "hold_missing")
    if (
        row["version"] != command.version
        or row["revision"] != command.revision
        or command.revision <= row["original"]
        or row["submitted_revision"] == command.revision
    ):
        raise HTTPException(409, "edit_required")
    if not db.execute(
        "UPDATE report_cases SET version=version+1 WHERE id=? AND version=?",
        (reference, command.version),
    ).rowcount:
        raise HTTPException(409, "state_changed")
    db.execute(
        "UPDATE listing_holds SET submitted_revision=? WHERE case_id=?",
        (command.revision, reference),
    )
    moderation.audit(
        db,
        now,
        "submit_correction",
        "host_edit",
        actor=uid,
        case=reference,
        version=command.version + 1,
        revision=command.revision,
        before="Suspended",
        after="Correction submitted",
    )
