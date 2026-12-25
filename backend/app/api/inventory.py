"""Owner-controlled units and optional, fictional arrival instructions."""

from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..repo.moderation import revise
from ..services.booking_rules import slot_instants
from .visits import PrivateRoute


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PlugSpec(Spec):
    connector_id: UUID | None = None
    plug: Literal["Type 2", "CCS2"]
    kw: float = Field(gt=0, le=350, strict=True)


class UnitSpec(Spec):
    unit_id: UUID | None = None
    buffer_minutes: Literal[0, 15, 30] = 0
    connectors: list[PlugSpec] = Field(min_length=1, max_length=8)


class Layout(Spec):
    units: list[UnitSpec] = Field(min_length=1, max_length=16)


class Entrance(Spec):
    entrance: Literal["Demo gate A", "Demo gate B", "Demo gate C"]


def save_layout(db, station, units):
    if not hasattr(db, "inventory"):
        raise HTTPException(409, "Multi-unit editing requires PostgreSQL.")
    existing = {u["unit_id"]: u for u in db.inventory(station)}
    current = {u.unit_id for u in units if u.unit_id}
    if len(current) != sum(bool(u.unit_id) for u in units) or current - existing.keys():
        raise HTTPException(422, "Unknown or repeated unit.")
    booked = {
        row[0]
        for row in db.execute(
            "SELECT DISTINCT unit_id FROM bookings WHERE station=?", (station,)
        )
    }
    for uid in existing.keys() - current:
        if uid in booked:
            raise HTTPException(409, "Keep units with booking history.")
        db.execute("DELETE FROM connectors WHERE unit_id=?", (uid,))
        db.execute("DELETE FROM units WHERE unit_id=?", (uid,))
    for unit in units:
        uid = unit.unit_id or uuid4()
        old = existing.get(uid)
        before = (
            {c["connector_id"]: (c["plug"], c["kw"]) for c in old["connectors"]}
            if old
            else {}
        )
        after = {
            c.connector_id: (c.plug, c.kw) for c in unit.connectors if c.connector_id
        }
        if after.keys() - before.keys() or len(after) != sum(
            bool(c.connector_id) for c in unit.connectors
        ):
            raise HTTPException(422, "Unknown or repeated connector.")
        if (
            old
            and before == after
            and old["buffer_minutes"] == unit.buffer_minutes
            and len(unit.connectors) == len(before)
        ):
            continue
        if (
            old
            and db.execute(
                """SELECT 1 FROM bookings WHERE unit_id=? AND status IN ('Requested','Confirmed','Active')""",
                (uid,),
            ).fetchone()
        ):
            raise HTTPException(409, "Resolve live bookings before changing this unit.")
        if old:
            db.execute(
                "UPDATE units SET buffer_minutes=? WHERE unit_id=?",
                (unit.buffer_minutes, uid),
            )
        else:
            db.execute(
                "INSERT INTO units(unit_id,station,buffer_minutes) VALUES(?,?,?)",
                (uid, station, unit.buffer_minutes),
            )
        for cid in before.keys() - after.keys():
            if db.execute(
                "SELECT 1 FROM bookings WHERE connector_id=?", (cid,)
            ).fetchone():
                raise HTTPException(409, "Keep connectors with booking history.")
            db.execute("DELETE FROM connectors WHERE connector_id=?", (cid,))
        for c in unit.connectors:
            if c.connector_id:
                db.execute(
                    "UPDATE connectors SET plug=?,kw=? WHERE connector_id=?",
                    (c.plug, c.kw, c.connector_id),
                )
            else:
                db.execute(
                    "INSERT INTO connectors VALUES(?,?,?,?)",
                    (uuid4(), uid, c.plug, c.kw),
                )
    if len(units) == 1 and len(units[0].connectors) == 1:
        first = units[0].connectors[0]
        db.execute(
            "UPDATE stations SET plug=?,kw=?,buffer_minutes=? WHERE id=?",
            (first.plug, first.kw, units[0].buffer_minutes, station),
        )


def display_ms(booking, now):
    """Server budget for one reveal, including time spent in transit."""
    if booking["status"] == "Active":
        return 10_000
    start, end = slot_instants(booking["day"], booking["start"], booking["end"])
    if booking["status"] == "Confirmed" and start - timedelta(minutes=15) <= now < end:
        return min(10_000, (end - now) // timedelta(milliseconds=1))
    return 0


def forget_entrance(db, station):
    if hasattr(db, "inventory"):
        db.execute("DELETE FROM arrival_details WHERE station=?", (station,))


def routes(repo, clock, authenticate):
    router = APIRouter(route_class=PrivateRoute)

    def owner(db, now, request, key):
        uid = authenticate(repo, db, request, now)
        if (
            not hasattr(db, "inventory")
            or not db.execute(
                "SELECT 1 FROM stations WHERE id=? AND owner=? AND archived=0",
                (key, uid),
            ).fetchone()
        ):
            raise HTTPException(404, "listing_missing")

    @router.put("/api/stations/{key}/units")
    def edit(key: int, data: Layout, request: Request):
        with repo.connect_with_expiry(clock, station=key) as (db, now):
            owner(db, now, request, key)
            save_layout(db, key, data.units)
            revise(db, key, now)
            return {"units": db.inventory(key)}

    @router.put("/api/stations/{key}/arrival-details")
    def set_entrance(key: int, data: Entrance, request: Request):
        if not request.app.state.demo_arrivals:
            raise HTTPException(404, "disabled")
        with repo.connect_with_expiry(clock, station=key) as (db, now):
            owner(db, now, request, key)
            db.execute(
                """INSERT INTO arrival_details(station,entrance) VALUES(?,?)
                ON CONFLICT(station) DO UPDATE SET entrance=excluded.entrance""",
                (key, data.entrance),
            )
            return {}

    @router.delete("/api/stations/{key}/arrival-details")
    def remove_entrance(key: int, request: Request):
        if not request.app.state.demo_arrivals:
            raise HTTPException(404, "disabled")
        with repo.connect_with_expiry(clock, station=key) as (db, now):
            owner(db, now, request, key)
            forget_entrance(db, key)
            return {}

    @router.get("/api/bookings/{key}/arrival-details")
    def details(key: int, request: Request):
        if not request.app.state.demo_arrivals:
            raise HTTPException(404, "disabled")
        with repo.connect_with_expiry(clock, booking=key) as (db, now):
            uid = authenticate(repo, db, request, now)
            if not hasattr(db, "inventory"):
                raise HTTPException(404, "disabled")
            b = db.execute(
                """SELECT b.status,b.day,b.start_hour AS start,b.end_hour AS end,a.entrance
                FROM calendar b JOIN arrival_details a ON a.station=b.station WHERE b.id=? AND b.driver=?""",
                (key, uid),
            ).fetchone()
            budget = display_ms(b, now) if b else 0
            if not budget:
                raise HTTPException(403, "forbidden")
            return {"entrance": b["entrance"], "fictional": True, "display_ms": budget}

    return router
