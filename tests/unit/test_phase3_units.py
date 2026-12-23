from datetime import datetime
import json
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
import pytest

from backend.app.services.booking_rules import quote, slot_instants
from backend.app.services.units import Search, SiteDay, discover

EXAMPLE = json.loads(
    (Path(__file__).parents[2] / "docs/phase3_examples.json").read_text()
)
NOW = datetime.fromisoformat(EXAMPLE["response"]["checked_at"])
QUERY = Search(**EXAMPLE["query"])


def test_shared_calendar_and_contract():
    site = SiteDay(**EXAMPLE["site"])
    booking = EXAMPLE["booking"]
    unit, _ = site.resolve(UUID(booking["unit_id"]), UUID(booking["connector_id"]))
    amount = quote(site.price, booking["hours"])
    start = booking["start"]
    busy = {
        unit.unit_id: [slot_instants(booking["day"], start, start + booking["hours"])]
    }
    site.price = EXAMPLE["new_price"]
    assert discover([site], QUERY, busy, NOW) == EXAMPLE["response"]
    assert amount == 120
    ccs = QUERY.model_copy(update={"plug": "CCS2"})
    assert discover([site], ccs, busy, NOW)["items"] == []
    noon = ccs.model_copy(update={"start": 12})
    assert len(discover([site], noon, busy, NOW)["items"]) == 1
    unit.buffer_minutes = 15
    assert not discover([site], noon, busy, NOW)["items"]


def test_selection_requires_unique_pair():
    site = SiteDay(**EXAMPLE["site"])
    a, b = site.units
    for pair in [
        (None, None),
        (a.unit_id, None),
        (a.unit_id, b.connectors[0].connector_id),
    ]:
        with pytest.raises(HTTPException) as error:
            site.resolve(*pair)
        assert error.value.status_code == 422
    site.units = [a]
    with pytest.raises(HTTPException):
        site.resolve(None, None)
    site.units = [b]
    assert site.resolve(None, None) == (b, b.connectors[0])


def test_list_survives_missing_coordinates_and_overdue_visit():
    site = SiteDay(**EXAMPLE["site"], private_address="never public")
    site.public_point = None
    query = QUERY.model_copy(update={"plug": None})
    items = discover([site], query, {}, NOW)["items"]
    assert len(items) == 2 and len(items[0]["connectors"]) == 2
    assert all(i["public_point"] is None and "private_address" not in i for i in items)
    busy = {site.units[0].unit_id: [(NOW, None)]}
    assert [i["unit_id"] for i in discover([site], query, busy, NOW)["items"]] == [
        str(site.units[1].unit_id)
    ]
