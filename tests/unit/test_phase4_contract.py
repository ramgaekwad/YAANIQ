import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.repo.migrations import micros
from backend.app.services.moderation import (
    Assign,
    Dismiss,
    ListingReport,
    queue_item,
    receipt,
    transition,
)

EXAMPLE = json.loads(
    (Path(__file__).parents[2] / "docs/phase4_examples.json").read_text()
)


def test_case_contract():
    report = EXAMPLE["report"]
    ListingReport(**report["body"])
    with pytest.raises(ValidationError):
        ListingReport(**report["body"], comment="extra")
    case = dict(
        EXAMPLE["queue_item"],
        created_at=micros(datetime.fromisoformat("2026-12-24T09:00:00+05:30")),
        reporter=3,
        booking_id=1,
        outcome=None,
        reviewer=None,
    )
    assert queue_item(case) == EXAMPLE["queue_item"]
    assert receipt(case) == report["receipt"]
    assigned = Assign(**EXAMPLE["assign"])
    case.update(
        status=transition(case, assigned), version=2, reviewer=assigned.reviewer
    )
    assert case["status"] == "In review"
    with pytest.raises(HTTPException) as error:
        transition(case, assigned)
    assert error.value.status_code == EXAMPLE["denials"]["stale_assignment"]
    assert transition(case, Dismiss(**EXAMPLE["dismiss"])) == "Closed"
