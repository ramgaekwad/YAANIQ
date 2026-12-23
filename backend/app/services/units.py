"""Phase 3 unit selection and availability for a resolved station day."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

from .booking_rules import intervals_overlap, quote, slot_instants, valid_window

Plug = Literal["Type 2", "CCS2"]


class PublicPoint(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Connector(BaseModel):
    connector_id: UUID
    plug: Plug
    kw: float = Field(gt=0)


class Unit(BaseModel):
    unit_id: UUID
    buffer_minutes: Literal[0, 15, 30]
    connectors: list[Connector] = Field(min_length=1)


class SiteDay(BaseModel):
    """Only enabled, open sites with public fields enter discovery."""

    station: int
    title: str
    area: int
    public_point: PublicPoint | None
    opens: int
    closes: int
    price: int = Field(gt=0)
    units: list[Unit] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        connectors = [c.connector_id for u in self.units for c in u.connectors]
        if len(set(connectors)) != len(connectors) or len(
            {u.unit_id for u in self.units}
        ) != len(self.units):
            raise ValueError("Duplicate unit or connector identifier.")
        return self

    def resolve(self, unit_id: UUID | None, connector_id: UUID | None):
        if unit_id is None and connector_id is None and len(self.units) == 1:
            unit = self.units[0]
            if len(unit.connectors) == 1:
                return unit, unit.connectors[0]
        for unit in self.units:
            if unit.unit_id == unit_id:
                for connector in unit.connectors:
                    if connector.connector_id == connector_id:
                        return unit, connector
        raise HTTPException(422, "Select a unit and matching connector.")


class Search(BaseModel):
    area: int = Field(ge=0)
    plug: Plug | None = None
    day: str
    start: int = Field(ge=0, le=23)
    hours: int = Field(ge=1, le=4)


# Occupancy has already been reconciled. An overdue active visit has no end.
Calendar = dict[UUID, list[tuple[datetime, datetime | None]]]


def discover(sites: list[SiteDay], query: Search, busy: Calendar, now: datetime):
    _, end = valid_window(now, query.day, query.start, query.hours, 0, 24)
    start_at, end_at = slot_instants(query.day, query.start, end)
    items = []
    for site in sites:
        if site.area != query.area or query.start < site.opens or end > site.closes:
            continue
        for unit in site.units:
            matches = [
                c.model_dump(mode="json")
                for c in unit.connectors
                if query.plug is None or query.plug == c.plug
            ]
            if not matches or any(
                stop is None
                or intervals_overlap(start_at, end_at, start, stop, unit.buffer_minutes)
                for start, stop in busy.get(unit.unit_id, ())
            ):
                continue
            items.append(
                dict(
                    station=site.station,
                    title=site.title,
                    area=site.area,
                    public_point=site.public_point.model_dump()
                    if site.public_point
                    else None,
                    precision="neighbourhood" if site.public_point else "unknown",
                    unit_id=str(unit.unit_id),
                    connectors=matches,
                    estimated_inr=quote(site.price, query.hours),
                    available=True,
                )
            )
    return {"checked_at": now.isoformat(), "items": items}
