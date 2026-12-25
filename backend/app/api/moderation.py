"""Private report receipts and scoped staff actions."""

from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Path, Request

from .visits import PrivateRoute
from ..core.clock import read_clock
from ..repo import moderation as store, holds
from ..repo.deliveries import enqueue
from ..services.arrivals import utc
from ..services.location_privacy import public_title
from ..services.moderation import (
    Assign,
    Dismiss,
    ListingReport,
    queue_item,
    transition,
    Restore,
    Suspend,
    SubmitCorrection,
    REASONS,
)


def replay(db, uid, key, intent):
    row = db.execute(
        "SELECT intent,case_id FROM moderation_receipts WHERE user_id=? AND request_key=?",
        (uid, str(key)),
    ).fetchone()
    if row:
        if row["intent"] != intent:
            raise HTTPException(409, "key_reused")
        return row["case_id"]


def remember(db, uid, key, intent, reference):
    db.execute(
        "INSERT INTO moderation_receipts VALUES(?,?,?,?)",
        (uid, str(key), intent, reference),
    )


def routes(repo, clock, require_user):
    router = APIRouter(prefix="/api", route_class=PrivateRoute)

    def actor(db, request, now):
        uid = require_user(repo, db, request, now)
        # Serialize same-account retries, even for different booking IDs.
        if request.method == "POST" and hasattr(db, "inventory"):
            db.execute("SELECT id FROM users WHERE id=? FOR NO KEY UPDATE", (uid,))
        return uid

    @router.post("/bookings/{key}/listing-reports")
    def report(
        request: Request,
        body: ListingReport,
        key: int = Path(gt=0, lt=2**63),
        idempotency_key: UUID = Header(),
    ):
        with repo.connect(write=True) as db:
            now = read_clock(clock)
            uid = actor(db, request, now)
            if not db.execute(
                "SELECT 1 FROM bookings WHERE id=? AND driver=?", (key, uid)
            ).fetchone():
                raise HTTPException(404, "booking_missing")
            intent = f"listing:{key}:{body.category}"
            reference = replay(db, uid, idempotency_key, intent)
            if not reference:
                row = db.execute(
                    """SELECT id FROM report_cases WHERE reporter=? AND booking_id=?
                  AND category=? AND status<>'Closed'""",
                    (uid, key, body.category),
                ).fetchone()
                reference = (
                    row[0] if row else store.open_case(db, now, uid, key, body.category)
                )
                remember(db, uid, idempotency_key, intent, reference)
            return store.reporter_view(db, uid, reference)

    @router.get("/reports/{reference}")
    def status(request: Request, reference: str):
        with repo.connect() as db:
            return store.reporter_view(
                db, actor(db, request, read_clock(clock)), reference
            )

    @router.get("/operations/cases")
    def queue(request: Request):
        with repo.connect() as db:
            uid = actor(db, request, read_clock(clock))
            grants = store.roles(db, uid)
            return {
                "items": [
                    queue_item(row) for row in store.visible_cases(db, uid, grants)
                ]
            }

    @router.get("/operations/cases/{reference}")
    def detail(request: Request, reference: str):
        with repo.connect() as db:
            uid = actor(db, request, read_clock(clock))
            grants = store.roles(db, uid)
            row = store.visible_cases(db, uid, grants, reference).fetchone()
            if not row:
                raise HTTPException(404, "case_missing")
            action = None
            if row["outcome"] == "suspended":
                if row["reviewer"] is None and "support" in grants:
                    action = "assign"
                elif row["reviewer"] == uid and "reviewer" in grants:
                    action = "restore"
            elif row["status"] == "Open" and "support" in grants:
                action = "assign"
            elif (
                row["status"] == "In review"
                and row["reviewer"] == uid
                and "reviewer" in grants
            ):
                action = "dismiss"
            history = [
                dict(status=r["next_status"], at=utc(r["occurred_at"]))
                for r in db.execute(
                    """SELECT next_status,occurred_at FROM moderation_events WHERE case_id=?
               ORDER BY case_version""",
                    (reference,),
                )
            ]
            result = dict(**queue_item(row), allowed_action=action, history=history)
            if action in ("dismiss", "restore"):
                listing = db.execute(
                    "SELECT title,area,price,plug,kw,opens,closes FROM stations WHERE id=?",
                    (row["station"],),
                ).fetchone()
                connectors = [dict(plug=listing["plug"], kw=listing["kw"])]
                if hasattr(db, "inventory"):
                    connectors = [
                        dict(plug=c["plug"], kw=c["kw"])
                        for u in db.inventory(row["station"])
                        for c in u["connectors"]
                    ]
                result.update(
                    revision=row["revision"],
                    suspend_reason=REASONS[row["category"]],
                    archived=bool(row["archived"]),
                    correction_ready=row["submitted_revision"] == row["revision"],
                    title=public_title(listing["title"]),
                    area=listing["area"],
                    price=listing["price"],
                    schedule=[
                        dict(day)
                        for day in db.execute(
                            """SELECT weekday,opens,closes,closed FROM station_schedules
                           WHERE station_id=? AND overridden=1 ORDER BY weekday""",
                            (row["station"],),
                        )
                    ],
                    blackouts=[
                        day[0]
                        for day in db.execute(
                            "SELECT day FROM station_blackouts WHERE station_id=? ORDER BY day",
                            (row["station"],),
                        )
                    ],
                    connectors=connectors,
                    opens=listing["opens"],
                    closes=listing["closes"],
                )
            return result

    @router.post("/stations/{station}/holds/{reference}/corrections")
    def correction(
        request: Request,
        reference: str,
        body: SubmitCorrection,
        station: int = Path(gt=0, lt=2**63),
        idempotency_key: UUID = Header(),
    ):
        with repo.connect_with_expiry(clock, station=station) as (db, now):
            uid = actor(db, request, now)
            if not db.execute(
                """SELECT 1 FROM listing_holds h JOIN stations s ON s.id=h.station
               WHERE h.case_id=? AND h.station=? AND s.owner=? AND s.archived=0""",
                (reference, station, uid),
            ).fetchone():
                raise HTTPException(404, "hold_missing")
            intent = f"correct:{reference}:{body.model_dump_json()}"
            if not replay(db, uid, idempotency_key, intent):
                holds.submit(db, now, uid, reference, body)
                remember(db, uid, idempotency_key, intent, reference)
            return {"submitted": True}

    def station_for_case(request, reference):
        # Resolve scope without trusting a caller-supplied station. Permissions
        # and version are checked again after all station units are locked.
        with repo.connect() as db:
            uid = require_user(repo, db, request, read_clock(clock))
            row = store.visible_cases(
                db, uid, store.roles(db, uid), reference
            ).fetchone()
            if not row:
                raise HTTPException(404, "case_missing")
            return row["station"]

    @router.post("/operations/cases/{reference}/actions")
    def decide(
        request: Request,
        reference: str,
        body: Assign | Dismiss | Suspend | Restore,
        idempotency_key: UUID = Header(),
    ):
        station = station_for_case(request, reference)
        with repo.connect_with_expiry(clock, station=station) as (db, now):
            uid = actor(db, request, now)
            grants = store.roles(db, uid)
            assigning = isinstance(body, Assign)
            required = "support" if assigning else "reviewer"
            if required not in grants:
                raise HTTPException(403, "forbidden")
            row = store.visible_cases(db, uid, grants, reference).fetchone()
            if not row or (not assigning and row["reviewer"] != uid):
                raise HTTPException(404, "case_missing")
            intent = f"case:{reference}:{body.model_dump_json()}"
            if replay(db, uid, idempotency_key, intent):
                return queue_item(row)
            if isinstance(body, (Suspend, Restore)):
                result = holds.apply(db, now, row, body, uid)
                remember(db, uid, idempotency_key, intent, reference)
                return queue_item(result)
            reassign = (
                assigning and row["outcome"] == "suspended" and row["reviewer"] is None
            )
            target = "Closed" if reassign else transition(row, body)
            reviewer = body.reviewer if assigning else uid
            if assigning and (
                reviewer in (uid, row["driver"], row["owner"], row["reporter"])
                or not store.reviewer_available(db, reviewer)
            ):
                raise HTTPException(409, "reviewer_unavailable")
            outcome = row["outcome"] if assigning else body.reason
            saved = db.execute(
                """UPDATE report_cases SET status=?,reviewer=?,outcome=?,version=version+1
              WHERE id=? AND version=?""",
                (target, reviewer, outcome, reference, body.version),
            )
            if saved.rowcount != 1:
                raise HTTPException(409, "state_changed")
            event = store.audit(
                db,
                now,
                body.action,
                "triage" if assigning else outcome,
                actor=uid,
                subject=reviewer,
                case=reference,
                version=body.version + 1,
                before="Suspended" if reassign else row["status"],
                after="Suspended" if reassign else target,
                revision=row["revision"],
            )
            if not assigning:
                enqueue(
                    db,
                    now,
                    event,
                    row["reporter"],
                    f"Your report for listing #{station} was dismissed. See the booking for details.",
                )
            remember(db, uid, idempotency_key, intent, reference)
            return queue_item(dict(row, status=target, version=body.version + 1))

    return router
