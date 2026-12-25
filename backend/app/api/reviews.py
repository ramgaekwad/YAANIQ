"""Owner requests, restricted fixture reads and versioned review decisions."""

from contextlib import contextmanager
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Path
from pydantic import Field

from .visits import PrivateRoute, Empty
from ..core.clock import read_clock
from ..repo import reviews as store
from ..repo.moderation import roles
from ..repo.migrations import micros


class Submission(Empty):
    revision: int = Field(ge=0, lt=2**63)
    permission_record: Literal["demo_permission", "demo_incomplete"]
    checklist: Literal["type2", "ccs2", "both"]


class Assignment(Empty):
    version: int = Field(gt=0, lt=2**63)
    action: Literal["assign"]
    reviewer: int = Field(gt=0, lt=2**63)


class Approval(Empty):
    version: int = Field(gt=0, lt=2**63)
    action: Literal["approve"]


class Changes(Empty):
    version: int = Field(gt=0, lt=2**63)
    action: Literal["request_changes"]
    reason: Literal["check_permission", "check_connectors", "check_listing"]


def prior(db, uid, key, operation):
    if hasattr(db, "inventory"):
        db.execute("SELECT id FROM users WHERE id=? FOR NO KEY UPDATE", (uid,))
    saved = db.execute(
        "SELECT operation,review_id FROM review_receipts WHERE user_id=? AND request_key=?",
        (uid, str(key)),
    ).fetchone()
    if saved:
        if operation != saved["operation"]:
            raise HTTPException(409, "key_reused")
        return saved["review_id"]


def remember(db, uid, key, operation, reference):
    db.execute(
        "INSERT INTO review_receipts VALUES(?,?,?,?)",
        (uid, str(key), operation, reference),
    )


def routes(repo, clock, require_user):
    router = APIRouter(prefix="/api", route_class=PrivateRoute)

    @contextmanager
    def locked(request, reference):
        with repo.connect() as db:
            require_user(repo, db, request, read_clock(clock))
            site = db.execute(
                "SELECT station FROM listing_reviews WHERE id=?", (reference,)
            ).fetchone()
            if not site:
                raise HTTPException(404, "review_missing")
        with repo.connect_with_expiry(clock, station=site[0]) as (db, now):
            uid = require_user(repo, db, request, now)
            lock = " FOR UPDATE OF l" if hasattr(db, "inventory") else ""
            row = db.execute(
                """SELECT l.* FROM listing_reviews l JOIN stations s
              ON s.id=l.station AND s.owner=l.owner LEFT JOIN listing_revisions r ON r.station=s.id
              WHERE l.id=? AND s.archived=0 AND l.revision=coalesce(r.revision,0)"""
                + lock,
                (reference,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "review_missing")
            yield db, now, uid, row

    @router.get("/stations/{station}/reviews")
    def status(request: Request, station: int = Path(gt=0, lt=2**63)):
        with repo.connect_with_expiry(clock, station=station) as (db, now):
            uid = require_user(repo, db, request, now)
            store.expire(db, now)
            return store.owner_status(db, uid, station)

    @router.post("/stations/{station}/reviews")
    def submit(
        request: Request,
        body: Submission,
        station: int = Path(gt=0, lt=2**63),
        idempotency_key: UUID = Header(),
    ):
        with repo.connect_with_expiry(clock, station=station) as (db, now):
            uid = require_user(repo, db, request, now)
            store.expire(db, now)
            current = store.owner_status(db, uid, station)
            operation = f"submit:{station}:{body.revision}"
            saved = prior(db, uid, idempotency_key, operation)
            if saved:
                if (
                    current.get("id") != saved
                    or not db.execute(
                        """SELECT 1 FROM review_evidence
                    WHERE review_id=? AND permission_record=? AND checklist=?""",
                        (saved, body.permission_record, body.checklist),
                    ).fetchone()
                ):
                    raise HTTPException(409, "review_changed")
                return current
            row = store.submit(
                db, now, uid, station, body, request.app.state.review_lifetime
            )
            remember(db, uid, idempotency_key, operation, row["id"])
            return dict(revision=row["revision"], **store.brief(row))

    @router.delete("/reviews/{reference}/evidence")
    def withdraw(request: Request, reference: UUID, idempotency_key: UUID = Header()):
        with locked(request, str(reference)) as (db, now, uid, row):
            if uid != row["owner"]:
                raise HTTPException(404, "review_missing")
            operation = f"withdraw:{reference}"
            if not prior(db, uid, idempotency_key, operation):
                if row["status"] in ("Submitted", "In review", "Reviewed"):
                    store.change(db, now, row, "withdraw", "Withdrawn", actor=uid)
                remember(db, uid, idempotency_key, operation, str(reference))
            return {"removed": True}

    @router.get("/operations/reviews")
    def queue(request: Request):
        with repo.connect() as db:
            now = read_clock(clock)
            uid = require_user(repo, db, request, now)
            return dict(items=store.queue(db, uid, roles(db, uid), now))

    @router.get("/operations/reviews/{reference}/evidence")
    def inspect(request: Request, reference: UUID):
        with locked(request, str(reference)) as (db, now, uid, row):
            store.may_review(db, uid, row["station"], row["owner"])
            result = store.inspect(db, now, row, uid)
            db.execute(
                "UPDATE listing_reviews SET inspected=1 WHERE id=?", (row["id"],)
            )
            store.event(db, now, row, "inspect", uid, previous=row["status"])
            return dict(
                **result,
                version=row["version"],
                station=row["station"],
                remaining_ms=(row["expires_at"] - micros(now)) // 1000,
            )

    @router.post("/operations/reviews/{reference}/actions")
    def decide(
        request: Request,
        reference: UUID,
        body: Assignment | Approval | Changes,
        idempotency_key: UUID = Header(),
    ):
        with locked(request, str(reference)) as (db, now, uid, row):
            station, owner = row["station"], row["owner"]
            if isinstance(body, Assignment):
                if "support" not in roles(db, uid):
                    raise HTTPException(403, "forbidden")
                if uid == owner or not store.eligible(db, uid, station):
                    raise HTTPException(404, "review_missing")
            else:
                store.may_review(db, uid, station, owner)
                if row["reviewer"] != uid:
                    raise HTTPException(404, "review_missing")
            operation = f"{reference}:{body.model_dump_json()}"
            if prior(db, uid, idempotency_key, operation):
                return store.brief(row)
            if body.version != row["version"] or row["expires_at"] <= micros(now):
                raise HTTPException(409, "review_changed")
            if isinstance(body, Assignment):
                if row["status"] != "Submitted" or body.reviewer == uid:
                    raise HTTPException(409, "assignment_unavailable")
                try:
                    store.may_review(db, body.reviewer, station, owner)
                except HTTPException:
                    raise HTTPException(409, "assignment_unavailable") from None
                result = store.change(
                    db,
                    now,
                    row,
                    "assign",
                    "In review",
                    actor=uid,
                    reviewer=body.reviewer,
                )
            else:
                payload = store.inspect(db, now, row, uid)
                if not row["inspected"]:
                    raise HTTPException(409, "inspect_first")
                if isinstance(body, Approval) and not payload["matches"]:
                    raise HTTPException(409, "fixture_mismatch")
                status = (
                    "Reviewed" if isinstance(body, Approval) else "Changes requested"
                )
                result = store.change(
                    db,
                    now,
                    row,
                    body.action,
                    status,
                    actor=uid,
                    reviewer=uid,
                    reason=getattr(body, "reason", None),
                )
                # The inbox insert is local and atomic with the decision and receipt.
                db.execute(
                    """INSERT INTO notifications(user_id,message,created_at) VALUES(?,?,?)""",
                    (
                        owner,
                        f"Listing #{station} · {status}. See Host space for the demo review.",
                        now.isoformat(),
                    ),
                )
            remember(db, uid, idempotency_key, operation, str(reference))
            return store.brief(result)

    return router
