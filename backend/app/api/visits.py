"""Private visit reads and commands under the existing lifecycle transaction."""

from datetime import timedelta
import hmac
import json
import sqlite3
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from ..repo import lifecycle
from ..repo.moderation import open_case
from ..repo.migrations import micros
from ..services.arrivals import Arrivals, mac, utc
from ..services.booking_rules import slot_instants


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Start(Empty):
    version: int = Field(gt=0, le=2147483647)
    code: str = Field(pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


class Report(Empty):
    kind: Literal["host_absent", "interruption"]


def error(status, code, headers=None):
    return JSONResponse(
        {"detail": code.replace("_", " ").capitalize() + ".", "code": code},
        status_code=status,
        headers={"Cache-Control": "no-store", **(headers or {})},
    )


class PrivateRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request):
            try:
                if request.method in ("POST", "PUT", "DELETE"):
                    origin = request.headers.get("origin")
                    if origin is not None and origin != str(request.base_url).rstrip(
                        "/"
                    ):
                        return error(403, "forbidden")
                if request.method in ("POST", "PUT"):
                    if (
                        request.headers.get("content-type", "")
                        .split(";")[0]
                        .strip()
                        .lower()
                        != "application/json"
                    ):
                        return error(422, "invalid_request")
                response = await handler(request)
                response.headers["Cache-Control"] = "no-store"
                return response
            except RequestValidationError:
                return error(422, "invalid_request")
            except HTTPException as exc:
                defaults = {
                    401: "sign_in_required",
                    403: "forbidden",
                    404: "booking_missing",
                    409: "state_changed",
                    422: "invalid_request",
                }
                code = (
                    exc.detail
                    if isinstance(exc.detail, str) and exc.detail.isidentifier()
                    else defaults.get(exc.status_code, "internal_error")
                )
                return error(exc.status_code, code, exc.headers)
            except sqlite3.OperationalError:
                return error(503, "temporarily_unavailable")
            except sqlite3.DatabaseError:
                return error(500, "internal_error")

        return guarded


class Visit:
    def __init__(self, db, now, key, uid):
        self.db, self.now, self.key, self.uid = db, now, key, uid
        b = db.execute(
            f"""SELECT b.*,s.owner,u.is_system FROM {lifecycle.calendar(db)} b
            JOIN stations s ON s.id=b.station LEFT JOIN users u ON u.id=s.owner WHERE b.id=?""",
            (key,),
        ).fetchone()
        if not b:
            raise HTTPException(404, "booking_missing")
        if uid not in (b["driver"], b["owner"]):
            raise HTTPException(403, "forbidden")
        self.b = b
        self.driver = uid == b["driver"]
        self.status = b["status"]
        self.eligible = b["is_system"] == 0
        self.start, self.end = slot_instants(b["day"], b["start_hour"], b["end_hour"])
        self.blocked = (
            self.status == "Confirmed"
            and self.start <= now < self.end
            and lifecycle.blocked(db, b["unit_id"], b["buffer_minutes"], now, key)
        )
        self.codes = Arrivals(db, key, now, self.end, b["driver"])

    def session(self):
        return self.db.execute(
            "SELECT * FROM charging_sessions WHERE booking_id=?", (self.key,)
        ).fetchone()

    def guard(self, op):
        if not self.eligible:
            raise HTTPException(409, "visit_unavailable")
        if op in ("complete", "interruption"):
            if self.status != "Active":
                raise HTTPException(409, "state_changed")
            return
        if self.status != "Confirmed":
            raise HTTPException(
                409, "window_closed" if self.status == "Expired" else "state_changed"
            )
        if self.now < self.start - timedelta(minutes=15 if op == "code" else 0):
            raise HTTPException(409, "too_early")
        if self.now >= self.end:
            raise HTTPException(409, "window_closed")
        if op == "code":
            self.codes.check_issue()
        if op == "start":
            if self.blocked:
                raise HTTPException(409, "station_blocked")
            self.codes.check_start(self.uid)

    def view(self):
        c = self.codes
        session = self.session()
        actions = []
        if self.status == "Requested" and not self.driver:
            if not lifecycle.conflict(
                self.db,
                self.b["unit_id"],
                self.b["buffer_minutes"],
                self.now,
                self.b["day"],
                self.b["start_hour"],
                self.b["end_hour"],
                self.key,
            ):
                actions.append("accept")
            actions.append("decline")
        if self.status in ("Requested", "Confirmed") and (
            self.now < self.start or (self.driver and self.blocked)
        ):
            actions.append("cancel")
        if self.status == "Confirmed":
            candidates = ["code", "host_absent"] if self.driver else ["start"]
        elif self.status == "Active":
            candidates = (
                ["interruption"] if self.driver else ["complete", "interruption"]
            )
        else:
            candidates = []
        for op in candidates:
            try:
                self.guard(op)
            except HTTPException:
                continue
            if op in ("interruption", "host_absent"):
                if not self.prior_report(op):
                    actions.append("report")
            else:
                actions.append(op)
        if self.status in ("Completed", "Interrupted"):
            actions.append("summary")
        actions.append("history")
        result = dict(
            eligible=self.eligible,
            blocked=bool(self.blocked),
            overdue=self.status == "Active" and self.now >= self.end,
            session_id=session["id"] if session else None,
            started_at=utc(session["started_at"]) if session else None,
            code_version=c.last["version"]
            if c.last and (self.driver or c.state == "live")
            else None,
            code_state=c.state if self.driver or c.state == "live" else "none",
            allowed_actions=actions,
        )
        if self.driver:
            result.update(
                code_expires_at=utc(c.last["expires_at"]) if c.last else None,
                next_issue_at=utc(c.next_at) if c.remaining else None,
                remaining_issues=c.remaining,
            )
        return result

    def summary(self):
        if self.status not in ("Completed", "Interrupted"):
            raise HTTPException(409, "summary_pending")
        s = self.session()
        return dict(
            booking_id=self.key,
            session_id=s["id"],
            status=self.status,
            scheduled_start=utc(micros(self.start)),
            scheduled_end=utc(micros(self.end)),
            started_at=utc(s["started_at"]),
            ended_at=utc(s["ended_at"]),
            estimated_inr=self.b["amount"],
            measured_kwh=None,
            simulated=True,
            reason=s["reason"]
            if s["reason"] in ("participant_report", "abandoned", "simulation_fault")
            else None,
        )

    def history(self):
        rows = self.db.execute(
            """SELECT e.id,e.kind,e.occurred_at FROM session_history h
            JOIN booking_events e ON h.event_id=e.id WHERE h.booking_id=? ORDER BY e.id""",
            (self.key,),
        )
        return dict(
            booking_id=self.key,
            items=[dict(event_id=r[0], kind=r[1], occurred_at=utc(r[2])) for r in rows],
        )

    def prior_report(self, kind):
        return self.db.execute(
            "SELECT id,occurred_at FROM booking_events WHERE booking_id=? AND user_id=? AND kind=?",
            (self.key, self.uid, kind),
        ).fetchone()

    def report(self, kind):
        prior = self.prior_report(kind)
        if prior:
            return dict(event_id=prior[0], kind=kind, recorded_at=utc(prior[1]))
        self.guard(kind)
        event = self.event(kind, f"{kind}:{self.uid}")
        open_case(self.db, self.now, self.uid, self.key, kind, event)
        if kind == "interruption":
            self.db.execute(
                "INSERT INTO session_history(session_id,booking_id,event_id) VALUES(?,?,?)",
                (self.session()["id"], self.key, event),
            )
        recipient = self.b["owner"] if self.driver else self.b["driver"]
        self.db.execute(
            """INSERT INTO notifications(user_id,booking_id,event_id,message,created_at)
            VALUES(?,?,?,?,?)""",
            (
                recipient,
                self.key,
                event,
                f"Booking #{self.key}: {kind.replace('_', ' ')} reported.",
                self.now.isoformat(),
            ),
        )
        return dict(event_id=event, kind=kind, recorded_at=utc(micros(self.now)))

    def event(self, kind, suffix):
        return self.db.execute(
            """INSERT INTO booking_events(booking_id,kind,actor_type,user_id,occurred_at,dedupe_key)
            VALUES(?,?,?,?,?,?) RETURNING id""",
            (
                self.key,
                kind,
                "driver" if self.driver else "host",
                self.uid,
                micros(self.now),
                f"{self.key}:{suffix}",
            ),
        ).fetchone()[0]

    def run(self, op, body, request_key):
        if (
            op == "code" or (op == "report" and body.kind == "host_absent")
        ) and not self.driver:
            raise HTTPException(403, "forbidden")
        if op in ("start", "complete") and self.driver:
            raise HTTPException(403, "forbidden")
        if not self.eligible:
            raise HTTPException(409, "visit_unavailable")
        identity = (self.uid, op, request_key)
        old = self.db.execute(
            "SELECT * FROM visit_receipts WHERE user_id=? AND operation=? AND request_key=?",
            identity,
        ).fetchone()
        key_id = None
        if op == "start":
            ring = self.codes.ring
            key_id = old["key_id"] if old else next(iter(ring), None)
            fingerprint = mac(
                ring,
                key_id,
                "receipt:" + request_key,
                self.key,
                body.version,
                body.code,
            )
        else:
            fingerprint = body.model_dump_json().encode()
        if old:
            if old["booking_id"] != self.key or not hmac.compare_digest(
                fingerprint, old["fingerprint"]
            ):
                raise HTTPException(409, "key_reused")
            if op == "code":
                raise HTTPException(409, "code_already_issued")
            status = old["status"]
            result = json.loads(old["result"])
            return error(status, result) if status >= 400 else result

        status = 201 if op in ("code", "start") else 200
        if op == "report":
            result = self.report(body.kind)
        elif op == "complete":
            lifecycle.transition(self.db, self.now, self.key, "complete", self.uid)
            self.status = "Completed"
            result = self.summary()
        elif op == "code":
            self.guard(op)
            result = self.codes.issue()
            self.event("code_issued", f"issued:{result['version']}")
        else:
            self.guard(op)
            failure = self.codes.redeem(body.version, body.code)
            if failure:
                status, result = failure
                self.event("arrival_rejected", "failure:" + request_key)
            else:
                lifecycle.transition(
                    self.db, self.now, self.key, "start", self.uid, verified=True
                )
                s = self.session()
                result = dict(
                    booking_id=self.key,
                    session_id=s["id"],
                    status="Active",
                    started_at=utc(s["started_at"]),
                )
        self.db.execute(
            """INSERT INTO visit_receipts(user_id,operation,request_key,booking_id,fingerprint,key_id,status,result,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                *identity,
                self.key,
                fingerprint,
                key_id,
                status,
                json.dumps(None if op == "code" else result),
                micros(self.now),
            ),
        )
        return error(status, result) if status >= 400 else result


def routes(repo, clock, authenticate):
    router = APIRouter(prefix="/api/bookings/{key}", route_class=PrivateRoute)

    def handle(request, key, op, body=None):
        if not 0 < key < 2**63:
            raise HTTPException(422, "invalid_request")
        with repo.connect_with_expiry(clock, booking=key) as (db, now):
            visit = Visit(db, now, key, authenticate(repo, db, request, now))
            if body is None:
                return visit.history() if op == "history" else visit.summary()
            try:
                token = str(UUID(request.headers.get("Idempotency-Key", "")))
            except ValueError:
                raise HTTPException(422, "invalid_request") from None
            return visit.run(op, body, token)

    @router.post("/code", status_code=201)
    def code(request: Request, key: int, body: Empty):
        return handle(request, key, "code", body)

    @router.post("/start", status_code=201)
    def start(request: Request, key: int, body: Start):
        return handle(request, key, "start", body)

    @router.post("/complete")
    def complete(request: Request, key: int, body: Empty):
        return handle(request, key, "complete", body)

    @router.post("/report")
    def report(request: Request, key: int, body: Report):
        return handle(request, key, "report", body)

    @router.get("/history")
    def history(request: Request, key: int):
        return handle(request, key, "history")

    @router.get("/summary")
    def summary(request: Request, key: int):
        return handle(request, key, "summary")

    return router
