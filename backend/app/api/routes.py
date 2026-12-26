"""Marketplace API routes and Pydantic schemas."""

from datetime import date, datetime, timedelta
import sqlite3
from typing import Literal
from uuid import UUID
from ..services import photos
from ..services.units import SiteDay
from ..services.location_privacy import private_title, public_title

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import visits, discovery, inventory, moderation, reviews
from ..repo import reviews as review_store
from ..repo.moderation import booking_reports, roles, owner_holds, held, revise
from ..core.clock import Clock, read_clock
from ..core.config import (
    AREAS,
    DEMO_HOST_NAME,
    DEMO_POINTS,
    SESSION_TTL_SECONDS,
    cookie_secure,
)
from ..core.security import (
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)
from ..repo.market_repo import MarketRepo
from ..repo import lifecycle
from ..repo.receipts import Receipt
from ..services.booking_rules import overlaps, quote, valid_window, slot_instants


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Account(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{3,24}$")
    password: str = Field(min_length=8, max_length=128)


class StationCreate(Payload):
    photo: str | None = Field(None, max_length=6990508)
    units: list[inventory.UnitSpec] | None = Field(None, min_length=1, max_length=16)
    title: str = Field(min_length=3, max_length=50)
    area: int = Field(ge=0, lt=len(AREAS))
    plug: Literal["Type 2", "CCS2"]
    kw: float = Field(gt=0, le=350)
    price: int = Field(gt=0, le=5000)
    opens: int = Field(ge=0, le=23)
    closes: int = Field(ge=1, le=24)
    buffer_minutes: Literal[0, 15, 30] = 0


class StationUpdate(Payload):
    photo: str | None = Field(None, max_length=6990508)
    title: str | None = Field(None, min_length=3, max_length=50)
    area: int | None = Field(None, ge=0, lt=len(AREAS))
    plug: Literal["Type 2", "CCS2"] | None = None
    kw: float | None = Field(None, gt=0, le=350)
    price: int | None = Field(None, gt=0, le=5000)
    opens: int | None = Field(None, ge=0, le=23)
    closes: int | None = Field(None, ge=1, le=24)
    buffer_minutes: Literal[0, 15, 30] | None = None
    reset_schedule: bool = False


class DaySchedule(Payload):
    weekday: int = Field(ge=0, le=6)
    opens: int = Field(ge=0, le=23)
    closes: int = Field(ge=1, le=24)
    closed: bool = False


class ScheduleUpdate(Payload):
    days: list[DaySchedule] = Field(min_length=7, max_length=7)
    blackouts: list[str] = Field(max_length=60)


class Reservation(Payload):
    station: int = Field(gt=0, lt=2**63)
    unit_id: UUID | None = Field(None, strict=False)
    connector_id: UUID | None = Field(None, strict=False)
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: int = Field(ge=0, le=23)
    hours: int = Field(ge=1, le=4)


def _check_title(title):
    if title and private_title(title):
        raise HTTPException(
            422,
            "Use a fictional listing name without addresses, directions or contact details.",
        )


def _notifications(db, uid):
    rows = db.execute(
        """SELECT n.id, n.booking_id, n.message, n.created_at, n.read_at, b.snap_title
           FROM notifications n LEFT JOIN bookings b ON b.id=n.booking_id
           WHERE n.user_id=? ORDER BY n.id DESC LIMIT 40""",
        (uid,),
    )
    items = []
    for row in rows:
        item = dict(row)
        title = item.pop("snap_title")
        if title and private_title(title):
            item["message"] = item["message"].replace(title, "Demo charger")
        items.append(item)
    return items


def _require_user(
    repo: MarketRepo,
    db: sqlite3.Connection,
    request: Request,
    now: datetime,
    required: bool = True,
):
    raw_token = request.cookies.get(request.app.state.cookie_name)
    uid = repo.get_session_user_id(
        db, hash_token(raw_token) if raw_token else None, now
    )
    if uid is None and required:
        raise HTTPException(401, "Sign in to continue.")
    return uid


def _parse_iso_day(day: str) -> date:
    try:
        parsed = date.fromisoformat(day)
        if parsed.isoformat() != day:
            raise ValueError
        return parsed
    except ValueError:
        raise HTTPException(422, "Invalid date.") from None


def _validate_live_bookings_against_listing(
    live_bookings: list[sqlite3.Row],
    *,
    specs_changed: bool,
    schedule_by_wd: dict[int, tuple[int, int, bool]],
    blackouts: set[str],
    buffer_minutes: int | None,
) -> int:
    """Count live bookings invalidated by a station or schedule update."""
    if specs_changed and live_bookings:
        return len(live_bookings)

    invalid_ids: set[int] = set()
    for row in live_bookings:
        chosen = date.fromisoformat(row["day"])
        opens, closes, closed = schedule_by_wd[chosen.weekday()]
        if (
            closed
            or row["day"] in blackouts
            or not (opens <= row["start"] < row["end"] <= closes)
        ):
            invalid_ids.add(row["id"])

    confirmed = [
        row for row in live_bookings if row["status"] in ("Confirmed", "Active")
    ]
    for idx, a in enumerate(confirmed):
        for b in confirmed[idx + 1 :]:
            if a["unit_id"] != b["unit_id"]:
                continue
            if overlaps(
                a["start"],
                a["end"],
                b["start"],
                b["end"],
                buffer_minutes=a["buffer_minutes"]
                if buffer_minutes is None
                else buffer_minutes,
                a_day=a["day"],
                b_day=b["day"],
            ):
                invalid_ids.add(a["id"])
                invalid_ids.add(b["id"])

    return len(invalid_ids)


def build_router(repo: MarketRepo, clock: Clock) -> APIRouter:
    """Create the marketplace APIRouter wired to the given repository and clock."""
    router = APIRouter()
    router.include_router(reviews.routes(repo, clock, _require_user))
    router.include_router(moderation.routes(repo, clock, _require_user))
    router.include_router(discovery.routes(repo, clock))
    router.include_router(inventory.routes(repo, clock, _require_user))

    @router.post("/api/account/{action}")
    def account(
        action: Literal["register", "login"],
        data: Account,
        request: Request,
        response: Response,
    ):
        with repo.connect_with_expiry(clock) as (db, now):
            row = db.execute(
                "SELECT * FROM users WHERE lower(name)=lower(?)", (data.name,)
            ).fetchone()
            if action == "register":
                if data.name.lower() == DEMO_HOST_NAME or row:
                    raise HTTPException(
                        409, "Username taken. Sign in or pick another name."
                    )
                salt, digest = hash_password(data.password)
                uid = db.execute(
                    "INSERT INTO users(name, salt, digest, is_system) VALUES(?, ?, ?, 0) RETURNING id",
                    (data.name, salt, digest),
                ).fetchone()[0]
            else:
                if (
                    not row
                    or row["is_system"]
                    or not verify_password(data.password, row["salt"], row["digest"])
                ):
                    raise HTTPException(401, "Incorrect username or password.")
                uid = row["id"]

            raw_token = new_session_token()
            now_epoch = now.timestamp()
            db.execute("DELETE FROM sessions WHERE expires<=?", (now_epoch,))
            db.execute(
                "INSERT INTO sessions(token, uid, expires) VALUES(?, ?, ?)",
                (hash_token(raw_token), uid, now_epoch + SESSION_TTL_SECONDS),
            )
            response.set_cookie(
                request.app.state.cookie_name,
                raw_token,
                httponly=True,
                samesite="strict",
                secure=request.app.state.staging or cookie_secure(),
                max_age=SESSION_TTL_SECONDS,
            )
        return {"id": uid}

    @router.post("/api/logout")
    def logout(request: Request, response: Response):
        raw_token = request.cookies.get(request.app.state.cookie_name)
        if raw_token:
            with repo.connect_with_expiry(clock) as (db, now):
                db.execute(
                    "DELETE FROM sessions WHERE token=?", (hash_token(raw_token),)
                )
        response.delete_cookie(
            request.app.state.cookie_name,
            secure=request.app.state.staging or cookie_secure(),
            httponly=True,
            samesite="strict",
        )
        return {}

    @router.get("/api/market")
    def market(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with repo.connect_with_expiry(clock) as (db, now):
            uid = _require_user(repo, db, request, now, required=False)
            user = (
                db.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
                if uid is not None
                else None
            )
            station_rows = db.execute(
                """SELECT id, title, area, plug, kw, price, kind, opens, closes,
                          enabled, instant, buffer_minutes,
                          (SELECT revision FROM station_photos WHERE station=stations.id) AS photo_revision,
                          CASE WHEN owner=? THEN 1 ELSE 0 END AS mine
                   FROM stations
                   WHERE archived=0 AND (owner=? OR (enabled=1 AND NOT EXISTS (
                       SELECT 1 FROM listing_holds h WHERE h.station=stations.id AND h.released_at IS NULL)))""",
                (uid, uid),
            ).fetchall()

            station_ids = [s["id"] for s in station_rows]
            schedules_by_station: dict[int, list[dict]] = {
                sid: [] for sid in station_ids
            }
            blackouts_by_station: dict[int, list[str]] = {
                sid: [] for sid in station_ids
            }
            if station_ids:
                placeholders = ",".join("?" for _ in station_ids)
                for row in db.execute(
                    f"""SELECT station_id, weekday, opens, closes, closed, overridden
                        FROM station_schedules
                        WHERE station_id IN ({placeholders})
                        ORDER BY weekday""",
                    station_ids,
                ).fetchall():
                    schedules_by_station[row["station_id"]].append(
                        {
                            "weekday": row["weekday"],
                            "opens": row["opens"],
                            "closes": row["closes"],
                            "closed": bool(row["closed"]),
                            "overridden": bool(row["overridden"]),
                        }
                    )
                for row in db.execute(
                    f"""SELECT station_id, day
                        FROM station_blackouts
                        WHERE station_id IN ({placeholders})
                        ORDER BY day""",
                    station_ids,
                ).fetchall():
                    blackouts_by_station[row["station_id"]].append(row["day"])

            selection = "b.unit_id,b.connector_id," if hasattr(db, "inventory") else ""
            overdue = {
                r[0]
                for r in db.execute(f"""SELECT b.unit_id FROM {lifecycle.calendar(db)} b JOIN booking_events e ON e.booking_id=b.id
                WHERE b.status='Active' AND e.kind='overdue'""")
            }
            stations = []
            inventories = (
                db.inventories(station_ids) if hasattr(db, "inventory") else None
            )
            reviewed = review_store.badges(db, now)
            holds = owner_holds(db, uid) if uid else {}
            for row in station_rows:
                item = dict(row)
                item["reviewed"] = row["id"] in reviewed
                if row["mine"]:
                    item["holds"] = holds.get(row["id"], [])
                item["title"] = public_title(item["title"])
                lat, lon = DEMO_POINTS[item["area"]]
                item["public_point"] = {"lat": lat, "lon": lon}
                if inventories is not None:
                    item["units"] = inventories.get(item["id"], [])
                    for unit in item["units"]:
                        unit["unavailable"] = unit["unit_id"] in overdue
                    item["unavailable"] = all(
                        unit["unavailable"] for unit in item["units"]
                    )
                else:
                    item["unavailable"] = row["id"] in overdue
                item["schedule"] = schedules_by_station[row["id"]]
                item["blackouts"] = blackouts_by_station[row["id"]]
                stations.append(item)

            bookings = []
            notifications = []
            if uid is not None:
                bookings = list(
                    map(
                        dict,
                        db.execute(
                            f"""SELECT b.id, b.driver, b.station, {selection} b.day, b.start_hour AS start, b.end_hour AS end, b.amount, b.status,
                                      COALESCE(b.snap_title, s.title) AS title,
                                      COALESCE(b.snap_area, s.area) AS area,
                                      b.snap_plug AS plug,
                                      b.snap_kw AS kw,
                                      b.snap_price AS price,
                                      (s.owner=?) AS hosting
                               FROM {lifecycle.calendar(db)} b
                               JOIN stations s ON b.station = s.id
                               WHERE b.driver=? OR s.owner=?
                               ORDER BY b.id DESC""",
                            (uid, uid, uid),
                        ).fetchall(),
                    )
                )
                configured = (
                    {r[0] for r in db.execute("SELECT station FROM arrival_details")}
                    if request.app.state.demo_arrivals and hasattr(db, "inventory")
                    else set()
                )
                reports = booking_reports(db, uid)
                for booking in bookings:
                    booking["reports"] = reports.get(booking["id"], [])
                    booking["title"] = public_title(booking["title"])
                    booking["visit"] = visits.Visit(db, now, booking["id"], uid).view()
                    if (
                        booking["station"] in configured
                        and booking["driver"] == uid
                        and inventory.display_ms(booking, now)
                    ):
                        booking["visit"]["allowed_actions"].append("arrival-details")
                notifications = _notifications(db, uid)

            yesterday_iso = (now.date() - timedelta(days=1)).isoformat()
            busy = list(
                map(
                    dict,
                    db.execute(
                        f"""SELECT b.station, {selection} b.day, b.start_hour AS start, b.end_hour AS end, b.buffer_minutes
                           FROM {lifecycle.calendar(db)} b
                           JOIN stations s ON b.station = s.id
                           WHERE (b.status='Active' OR (b.status IN ('Confirmed','Completed','Interrupted') AND b.day>=?)) AND s.archived=0
                           AND NOT EXISTS (SELECT 1 FROM listing_holds h WHERE h.station=s.id AND h.released_at IS NULL)""",
                        (yesterday_iso,),
                    ).fetchall(),
                )
            )
            return {
                "user": user["name"] if user else None,
                **({"staging": True} if request.app.state.staging else {}),
                "staff_roles": sorted(roles(db, uid)) if uid else [],
                "areas": AREAS,
                "area_points": [{"lat": lat, "lon": lon} for lat, lon in DEMO_POINTS],
                "discovery": True,
                "unit_editor": hasattr(db, "inventory"),
                "demo_arrivals": request.app.state.demo_arrivals
                and hasattr(db, "inventory"),
                "now": now.isoformat(),
                "stations": stations,
                "bookings": bookings,
                "busy": busy,
                "notifications": notifications,
            }

    @router.post("/api/stations", status_code=201)
    def publish(data: StationCreate, request: Request):
        _check_title(data.title)
        if data.closes <= data.opens:
            raise HTTPException(422, "Closing time must follow opening time.")
        with repo.connect_with_expiry(clock) as (db, now):
            uid = _require_user(repo, db, request, now)
            key = db.execute(
                """INSERT INTO stations
                   (owner, title, area, plug, kw, price, opens, closes, kind, instant, buffer_minutes)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'Home', 0, ?) RETURNING id""",
                (
                    uid,
                    data.title,
                    data.area,
                    data.plug,
                    data.kw,
                    data.price,
                    data.opens,
                    data.closes,
                    data.buffer_minutes,
                ),
            ).fetchone()[0]
            if data.photo is not None:
                photos.save(db, key, data.photo)
            if data.units is not None:
                inventory.save_layout(db, key, data.units)
            for wd in range(7):
                db.execute(
                    """INSERT INTO station_schedules
                       (station_id, weekday, opens, closes, closed, overridden)
                       VALUES(?, ?, ?, ?, 0, 0)""",
                    (key, wd, data.opens, data.closes),
                )
            return {"id": key}

    @router.get("/api/stations/{key}/photo")
    def read_photo(key: int, request: Request):
        # Serving gallery thumbnails should not acquire a write lock per image.
        with repo.connect() as db:
            uid = _require_user(repo, db, request, read_clock(clock), required=False)
            row = db.execute(
                """SELECT p.jpeg FROM station_photos p JOIN stations s ON s.id=p.station
                   WHERE p.station=? AND s.archived=0 AND (s.owner=? OR (s.enabled=1
                   AND NOT EXISTS (SELECT 1 FROM listing_holds h WHERE h.station=s.id AND h.released_at IS NULL)))""",
                (key, uid),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Photo unavailable.")
            return Response(
                bytes(row[0]),
                media_type="image/jpeg",
                headers={
                    "Cache-Control": "private, no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )

    @router.patch("/api/stations/{key}")
    def edit_station(key: int, data: StationUpdate, request: Request):
        _check_title(data.title)
        raw_updates = data.model_dump(exclude_none=True, exclude={"photo"})
        reset_schedule = bool(raw_updates.pop("reset_schedule", False))

        with repo.connect_with_expiry(clock, station=key) as (db, now):
            uid = _require_user(repo, db, request, now)
            station = db.execute(
                "SELECT * FROM stations WHERE id=? AND owner=? AND archived=0",
                (key, uid),
            ).fetchone()
            if not station:
                raise HTTPException(404, "Listing unavailable.")

            new_opens = raw_updates.get("opens", station["opens"])
            new_closes = raw_updates.get("closes", station["closes"])
            if new_closes <= new_opens:
                raise HTTPException(422, "Closing time must follow opening time.")

            new_buffer = raw_updates.get("buffer_minutes")
            if (
                hasattr(db, "inventory")
                and {"plug", "kw", "buffer_minutes"} & raw_updates.keys()
            ):
                if sum(len(u["connectors"]) for u in db.inventory(key)) != 1:
                    raise HTTPException(409, "Edit connector settings per unit.")
            specs_changed = any(
                col in raw_updates and raw_updates[col] != station[col]
                for col in ("area", "plug", "kw")
            )

            sched_rows = db.execute(
                "SELECT weekday, opens, closes, closed, overridden FROM station_schedules WHERE station_id=?",
                (key,),
            ).fetchall()
            hours_changed = (
                new_opens != station["opens"] or new_closes != station["closes"]
            )
            resulting_sched: dict[int, tuple[int, int, bool]] = {}
            for row in sched_rows:
                wd = row["weekday"]
                if reset_schedule or (hours_changed and not row["overridden"]):
                    resulting_sched[wd] = (new_opens, new_closes, False)
                else:
                    resulting_sched[wd] = (
                        row["opens"],
                        row["closes"],
                        bool(row["closed"]),
                    )

            blackouts = {
                r["day"]
                for r in db.execute(
                    "SELECT day FROM station_blackouts WHERE station_id=?", (key,)
                ).fetchall()
            }
            live = db.execute(
                f"""SELECT id, unit_id, buffer_minutes, day, start_hour AS start, end_hour AS end, status FROM {lifecycle.calendar(db)} b
                   WHERE station=? AND status IN ('Requested', 'Confirmed', 'Active')""",
                (key,),
            ).fetchall()
            affected = _validate_live_bookings_against_listing(
                live,
                specs_changed=specs_changed,
                schedule_by_wd=resulting_sched,
                blackouts=blackouts,
                buffer_minutes=new_buffer,
            )
            if affected:
                raise HTTPException(
                    409,
                    f"Cannot update listing: {affected} live booking(s) would be affected.",
                )

            changed_photo = "photo" in data.model_fields_set
            if changed_photo:
                photos.save(db, key, data.photo)
            if (
                changed_photo
                or reset_schedule
                or any(station[k] != v for k, v in raw_updates.items())
            ):
                revise(db, key, now)
            if raw_updates:
                if raw_updates.get("area", station["area"]) != station["area"]:
                    inventory.forget_entrance(db, key)
                assignments = ", ".join(f"{col}=?" for col in raw_updates)
                db.execute(
                    f"UPDATE stations SET {assignments} WHERE id=?",
                    (*raw_updates.values(), key),
                )

            if reset_schedule:
                db.execute(
                    """UPDATE station_schedules
                       SET opens=?, closes=?, closed=0, overridden=0
                       WHERE station_id=?""",
                    (new_opens, new_closes, key),
                )
            elif hours_changed:
                db.execute(
                    """UPDATE station_schedules
                       SET opens=?, closes=?
                       WHERE station_id=? AND overridden=0 AND closed=0""",
                    (new_opens, new_closes, key),
                )
        return {}

    @router.put("/api/stations/{key}/schedule")
    def update_schedule(key: int, data: ScheduleUpdate, request: Request):
        seen_days: set[int] = set()
        for entry in data.days:
            if entry.weekday in seen_days:
                raise HTTPException(422, "Duplicate weekday in schedule.")
            seen_days.add(entry.weekday)
            if not entry.closed and entry.closes <= entry.opens:
                raise HTTPException(422, "Closing time must follow opening time.")
        if seen_days != set(range(7)):
            raise HTTPException(422, "Schedule must include all 7 weekdays (0–6).")
        parsed_blackouts = sorted(
            {_parse_iso_day(day).isoformat() for day in data.blackouts}
        )

        with repo.connect_with_expiry(clock, station=key) as (db, now):
            uid = _require_user(repo, db, request, now)
            station = db.execute(
                "SELECT * FROM stations WHERE id=? AND owner=? AND archived=0",
                (key, uid),
            ).fetchone()
            if not station:
                raise HTTPException(404, "Listing unavailable.")

            schedule_by_wd = {
                e.weekday: (e.opens, e.closes, e.closed) for e in data.days
            }
            live = db.execute(
                f"""SELECT id, unit_id, buffer_minutes, day, start_hour AS start, end_hour AS end, status FROM {lifecycle.calendar(db)} b
                   WHERE station=? AND status IN ('Requested', 'Confirmed', 'Active')""",
                (key,),
            ).fetchall()
            affected = _validate_live_bookings_against_listing(
                live,
                specs_changed=False,
                schedule_by_wd=schedule_by_wd,
                blackouts=set(parsed_blackouts),
                buffer_minutes=None,
            )
            if affected:
                raise HTTPException(
                    409,
                    f"Cannot update schedule: {affected} live booking(s) fall outside new availability.",
                )

            revise(db, key, now)
            for entry in data.days:
                is_override = int(
                    entry.closed
                    or entry.opens != station["opens"]
                    or entry.closes != station["closes"]
                )
                db.execute(
                    """INSERT INTO station_schedules
                       (station_id, weekday, opens, closes, closed, overridden)
                       VALUES(?, ?, ?, ?, ?, ?)
                       ON CONFLICT(station_id, weekday) DO UPDATE SET
                         opens=excluded.opens,
                         closes=excluded.closes,
                         closed=excluded.closed,
                         overridden=excluded.overridden""",
                    (
                        key,
                        entry.weekday,
                        entry.opens,
                        entry.closes,
                        int(entry.closed),
                        is_override,
                    ),
                )
            db.execute("DELETE FROM station_blackouts WHERE station_id=?", (key,))
            for day in parsed_blackouts:
                db.execute(
                    "INSERT INTO station_blackouts(station_id, day) VALUES(?, ?)",
                    (key, day),
                )
        return {}

    @router.delete("/api/stations/{key}")
    def archive_station(key: int, request: Request):
        with repo.connect_with_expiry(clock, station=key) as (db, now):
            uid = _require_user(repo, db, request, now)
            station = db.execute(
                "SELECT * FROM stations WHERE id=? AND owner=? AND archived=0",
                (key, uid),
            ).fetchone()
            if not station:
                raise HTTPException(404, "Listing unavailable.")
            live = db.execute(
                """SELECT 1 FROM bookings
                   WHERE station=? AND status IN ('Requested', 'Confirmed', 'Active')
                   LIMIT 1""",
                (key,),
            ).fetchone()
            if live:
                raise HTTPException(
                    409,
                    "Resolve or cancel active and pending bookings before archiving this listing.",
                )
            review_store.invalidate(db, now, key)
            inventory.forget_entrance(db, key)
            db.execute(
                "UPDATE stations SET archived=1, enabled=0 WHERE id=?",
                (key,),
            )
        return {}

    @router.post("/api/stations/{key}/{action}")
    def toggle(key: int, action: Literal["pause", "resume"], request: Request):
        with repo.connect_with_expiry(clock, station=key) as (db, now):
            uid = _require_user(repo, db, request, now)
            updated = db.execute(
                "UPDATE stations SET enabled=? WHERE id=? AND owner=? AND archived=0",
                (int(action == "resume"), key, uid),
            ).rowcount
            if not updated:
                raise HTTPException(404, "Listing unavailable.")
            # G3: Pausing keeps Confirmed bookings and auto-declines pending Requested bookings.
            if action == "pause":
                pending = db.execute(
                    f"""SELECT b.id, b.driver, b.day, b.start_hour AS start, b.end_hour AS end,
                              COALESCE(b.snap_title, s.title) AS title
                       FROM {lifecycle.calendar(db)} b
                       JOIN stations s ON b.station = s.id
                       WHERE b.station=? AND b.status='Requested'""",
                    (key,),
                ).fetchall()
                for req in pending:
                    lifecycle.transition(
                        db, now, req["id"], "decline", uid, kind="paused"
                    )
        return {}

    @router.post("/api/bookings", status_code=201)
    def reserve(data: Reservation, request: Request):
        chosen = _parse_iso_day(data.day)
        with repo.connect_with_expiry(
            clock, station=data.station, unit=data.unit_id
        ) as (db, now):
            uid = _require_user(repo, db, request, now)
            receipt = Receipt(
                db,
                uid,
                "reserve",
                request.headers.get("Idempotency-Key"),
                data.model_dump_json(exclude_none=True),
            )
            if receipt.result:
                return receipt.result
            station = db.execute(
                "SELECT * FROM stations WHERE id=? AND archived=0",
                (data.station,),
            ).fetchone()
            if not station or station["kind"] != "Home" or station["owner"] == uid:
                raise HTTPException(403, "This listing cannot be booked.")

            if held(db, data.station):
                raise HTTPException(409, "Listing unavailable.")
            title = public_title(station["title"])
            opens, closes, closed_for_day, is_blackout = (
                lifecycle.get_station_day_window(db, station, chosen)
            )
            _, end = valid_window(
                now,
                data.day,
                data.start,
                data.hours,
                opens,
                closes,
                enabled=bool(station["enabled"]),
                closed_for_day=closed_for_day,
                is_blackout=is_blackout,
            )

            if hasattr(db, "inventory"):
                inventory = db.inventory(data.station)
                if not inventory:
                    raise HTTPException(409, "No available unit.")
                site = SiteDay(
                    station=data.station,
                    public_point=None,
                    units=inventory,
                    **{
                        k: station[k]
                        for k in ("title", "area", "opens", "closes", "price")
                    },
                )
                unit, connector = site.resolve(data.unit_id, data.connector_id)
                resource, buffer = unit.unit_id, unit.buffer_minutes
                plug, kw = connector.plug, connector.kw
                columns = "unit_id,connector_id,starts_at,ends_at"
                values = (
                    resource,
                    connector.connector_id,
                    *slot_instants(data.day, data.start, end),
                )
            else:
                if data.unit_id is not None or data.connector_id is not None:
                    raise HTTPException(
                        422, "Unit selection requires a unit-enabled store."
                    )
                resource, buffer = station["id"], station["buffer_minutes"]
                plug, kw = station["plug"], station["kw"]
                columns = "day,start_hour,end_hour"
                values = (data.day, data.start, end)
            if lifecycle.conflict(
                db,
                resource,
                buffer,
                now,
                data.day,
                data.start,
                end,
            ):
                raise HTTPException(
                    409, "That slot is already booked. Choose another time."
                )

            status = "Confirmed" if station["instant"] else "Requested"
            amount = quote(station["price"], data.hours)
            try:
                key = db.execute(
                    f"""INSERT INTO bookings
                       (driver, station, {columns}, amount, status,
                        snap_title, snap_area, snap_plug, snap_kw, snap_price)
                       VALUES(?, ?, {",".join("?" for _ in values)}, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                    (
                        uid,
                        data.station,
                        *values,
                        amount,
                        status,
                        title,
                        station["area"],
                        plug,
                        kw,
                        station["price"],
                    ),
                ).fetchone()[0]
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Booking already requested.") from None

            event = lifecycle.record(
                db,
                now,
                key,
                "requested" if status == "Requested" else "instant_confirmed",
                None,
                status,
                "driver",
                uid,
            )
            if status == "Confirmed":
                lifecycle.displace(
                    db, now, resource, buffer, data.day, data.start, end, key
                )
            if status == "Requested" and station["owner"] is not None:
                repo.add_notification(
                    db,
                    station["owner"],
                    f"New booking request #{key} for {title} on {data.day} ({data.start:02d}:00–{end:02d}:00 IST, est. ₹{amount}).",
                    now.isoformat(),
                    booking_id=key,
                    event_id=event,
                )
            elif status == "Confirmed":
                repo.add_notification(
                    db,
                    uid,
                    f"Booking #{key} confirmed at {title} on {data.day} ({data.start:02d}:00–{end:02d}:00 IST, est. ₹{amount}).",
                    now.isoformat(),
                    booking_id=key,
                    event_id=event,
                )
            receipt.save(key, status)
            return {"id": key, "status": status}

    router.include_router(visits.routes(repo, clock, _require_user))

    @router.post("/api/bookings/{key}/{action}")
    def change(
        key: int, action: Literal["accept", "decline", "cancel"], request: Request
    ):
        with repo.connect_with_expiry(clock, booking=key) as (db, now):
            uid = _require_user(repo, db, request, now)
            booking = db.execute(
                "SELECT * FROM bookings WHERE id=?",
                (key,),
            ).fetchone()
            if not booking:
                raise HTTPException(404, "Unknown booking.")
            station = db.execute(
                "SELECT * FROM stations WHERE id=?", (booking["station"],)
            ).fetchone()
            if uid != station["owner"] and not (
                action == "cancel" and uid == booking["driver"]
            ):
                raise HTTPException(403, "Access denied.")

            receipt = Receipt(
                db, uid, action, request.headers.get("Idempotency-Key"), str(key)
            )
            if receipt.result:
                return receipt.result
            target_status = lifecycle.transition(db, now, key, action, uid)
            receipt.save(key, target_status)
            return {"status": target_status}

    @router.get("/api/notifications")
    def list_notifications(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with repo.connect_with_expiry(clock) as (db, now):
            uid = _require_user(repo, db, request, now)
            return {"notifications": _notifications(db, uid)}

    @router.post("/api/notifications/read-all")
    def read_all_notifications(request: Request):
        with repo.connect_with_expiry(clock) as (db, now):
            uid = _require_user(repo, db, request, now)
            now_iso = now.isoformat()
            db.execute(
                "UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL",
                (now_iso, uid),
            )
        return {}

    @router.post("/api/notifications/{note_id}/read")
    def read_notification(note_id: int, request: Request):
        with repo.connect_with_expiry(clock) as (db, now):
            uid = _require_user(repo, db, request, now)
            now_iso = now.isoformat()
            updated = db.execute(
                """UPDATE notifications
                   SET read_at=COALESCE(read_at, ?)
                   WHERE id=? AND user_id=?""",
                (now_iso, note_id, uid),
            ).rowcount
            if not updated:
                raise HTTPException(404, "Notification not found.")
        return {}

    return router
