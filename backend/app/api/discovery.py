"""Neighbourhood-only availability search for the fictional Pune inventory."""

from datetime import date
from math import asin, cos, radians, sin, sqrt
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..core.config import AREAS, DEMO_POINTS
from ..repo import lifecycle, reviews
from ..services.location_privacy import public_title
from ..services.booking_rules import quote, valid_window


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    area: int | None = Field(None, ge=0, lt=len(AREAS))
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    radius_km: float | None = Field(None, gt=0, le=50)
    plug: Literal["Type 2", "CCS2"] | None = None
    min_kw: float = Field(0, ge=0, le=350)
    max_price: int = Field(5000, ge=0, le=5000)
    day: date | None = None
    start: int | None = Field(None, ge=0, le=23)
    hours: int = Field(1, ge=1, le=4)

    @model_validator(mode="after")
    def consistent(self):
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Supply both public coordinates.")
        if self.lat is not None and (self.radius_km is None or self.area is not None):
            raise ValueError("Use a public point with radius or a neighbourhood.")
        if self.radius_km is not None and self.area is None and self.lat is None:
            raise ValueError("Choose a search centre.")
        if self.start is not None and self.day is None:
            raise ValueError("Choose a date for this start time.")
        return self


def distance_km(origin, point):
    lat, lon = map(radians, origin)
    y, x = map(radians, point)
    a = sin((lat - y) / 2) ** 2 + cos(lat) * cos(y) * sin((lon - x) / 2) ** 2
    return 12742 * asin(sqrt(min(1, a)))


def candidates(db, f):
    centre = None
    if f.radius_km is not None:
        centre = DEMO_POINTS[f.area] if f.area is not None else (f.lat, f.lon)
    conditions = ["enabled=1", "archived=0", "price<=?"]
    conditions.append(
        "NOT EXISTS (SELECT 1 FROM listing_holds h WHERE h.station=s.id AND h.released_at IS NULL)"
    )
    args = [f.max_price]
    measure, measure_args = "NULL", []
    if centre and hasattr(db, "inventory"):
        point = "ST_SetSRID(ST_MakePoint(?,?),4326)::geography"
        measure_args = list(reversed(centre))
        measure = f"ST_Distance(public_point,{point},false)/1000"
        conditions.append(f"ST_DWithin(public_point,{point},?,false)")
        args.extend([*reversed(centre), f.radius_km * 1000])
    elif f.area is not None and not centre:
        conditions.append("area=?")
        args.append(f.area)
    # Match weekday overrides and blackouts in the candidate query, including
    # generated listings that use the station's default opening hours.
    hours, schedule, weekday = "s.opens,s.closes", "", []
    if f.day:
        hours = (
            "coalesce(w.opens,s.opens) AS opens,coalesce(w.closes,s.closes) AS closes"
        )
        schedule = "LEFT JOIN station_schedules w ON w.station_id=s.id AND w.weekday=?"
        weekday = [f.day.weekday()]
        conditions += [
            "coalesce(w.closed,0)=0",
            "NOT EXISTS (SELECT 1 FROM station_blackouts x WHERE x.station_id=s.id AND x.day=?)",
        ]
        args.append(f.day.isoformat())
    for site in db.execute(
        f"""SELECT s.id,title,area,{hours},price,kind,plug,kw,buffer_minutes,
        {measure} AS distance FROM stations s {schedule}
        WHERE {" AND ".join(conditions)} ORDER BY s.id""",
        [*measure_args, *weekday, *args],
    ):
        point = DEMO_POINTS[site["area"]]
        distance = site["distance"]
        if centre and distance is None:
            distance = distance_km(centre, point)
            if distance > f.radius_km:
                continue
        yield site, point, distance


def search(db, now, f):
    items = []
    day = f.day.isoformat() if f.day else None
    if day:
        earliest = now.hour + 1 if f.day == now.date() else 0
        start = f.start if f.start is not None else earliest
        if f.day == now.date() and (start < earliest or start + f.hours > 24):
            return dict(
                items=[],
                checked_at=now.isoformat(),
                now=now.isoformat(),
                fictional=True,
            )
        valid_window(now, day, start, f.hours, 0, 24)
    sites = list(candidates(db, f))
    ids = [site["id"] for site, _, _ in sites]
    reviewed = reviews.badges(db, now, ids) if sites else set()
    inventories = None
    if sites and hasattr(db, "inventory"):
        inventories = db.inventories(ids)
        if day:
            occupied = db.discovery_occupancy(ids, now)
    for s, point, distance in sites:
        if day:
            opens, closes = s["opens"], s["closes"]
            starts = range(
                max(opens, earliest),
                closes - f.hours + 1,
            )
            if f.start is not None:
                starts = [f.start] if f.start in starts else []
        units = (
            inventories.get(s["id"], [])
            if inventories is not None
            else [
                dict(
                    unit_id=None,
                    buffer_minutes=s["buffer_minutes"],
                    connectors=[dict(connector_id=None, plug=s["plug"], kw=s["kw"])],
                )
            ]
        )
        for u in units:
            plugs = [
                c
                for c in u["connectors"]
                if (not f.plug or c["plug"] == f.plug) and c["kw"] >= f.min_kw
            ]
            if not plugs:
                continue
            slots = None
            if day:
                buffer = u["buffer_minutes"]
                busy = (
                    occupied.get(u["unit_id"], ())
                    if inventories is not None
                    else tuple(lifecycle.occupancy(db, s["id"], buffer, now))
                )
                slots = [
                    h
                    for h in starts
                    if not lifecycle.overlaps_busy(busy, buffer, day, h, h + f.hours)
                ]
                if not slots:
                    continue
            items.append(
                dict(
                    station=s["id"],
                    reviewed=s["id"] in reviewed,
                    unit_id=u["unit_id"],
                    title=public_title(s["title"]),
                    area=s["area"],
                    public_point=dict(lat=point[0], lon=point[1]),
                    precision="neighbourhood",
                    distance_km=round(distance, 2) if distance is not None else None,
                    connectors=plugs,
                    estimated_inr=quote(s["price"], f.hours),
                    bookable=s["kind"] == "Home",
                    available=True if day else None,
                    starts=slots,
                )
            )
    if f.radius_km:
        items.sort(key=lambda r: r["distance_km"])
    return dict(
        items=items, checked_at=now.isoformat(), now=now.isoformat(), fictional=True
    )


def routes(repo, clock):
    router = APIRouter()

    @router.get("/api/discovery")
    # Use FastAPI's typed response serializer for large availability snapshots.
    def discover(
        filters: Annotated[Filters, Query()], response: Response
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        with repo.discovery_snapshot(clock) as (db, now):
            return search(db, now, filters)

    return router
