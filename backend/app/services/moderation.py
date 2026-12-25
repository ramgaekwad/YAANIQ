"""Phase 4 report policy. The reporter and staff see different fields."""

from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .arrivals import utc


class ListingReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    category: Literal["wrong_connector", "inaccurate_hours", "misleading_listing"]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(gt=0, lt=2**63)


class Assign(Action):
    action: Literal["assign"]
    reviewer: int = Field(gt=0, lt=2**63)


class Dismiss(Action):
    action: Literal["dismiss"]
    reason: Literal["insufficient_information", "duplicate"]


def transition(case, command):
    expected, target = (
        ("Open", "In review")
        if isinstance(command, Assign)
        else ("In review", "Closed")
    )
    if case["version"] != command.version or case["status"] != expected:
        raise HTTPException(409, "state_changed")
    return target


def receipt(case):
    return {k: case[k] for k in ("id", "category", "status", "outcome")}


def queue_item(case):
    fields = {k: case[k] for k in ("id", "station", "category", "status", "version")}
    if case["outcome"] == "suspended":
        fields["status"] = "Suspended"
    return dict(**fields, created_at=utc(case["created_at"]))


class RevisionAction(Action):
    revision: int = Field(ge=0, lt=2**63)


class Suspend(RevisionAction):
    action: Literal["suspend"]
    reason: Literal[
        "connector_mismatch", "incorrect_hours", "misleading_listing", "visit_issue"
    ]


class Restore(RevisionAction):
    action: Literal["restore"]
    reason: Literal["corrected", "mistaken_hold"]


class SubmitCorrection(RevisionAction):
    action: Literal["submit_correction"]


REASONS = {
    "wrong_connector": "connector_mismatch",
    "inaccurate_hours": "incorrect_hours",
    "misleading_listing": "misleading_listing",
    "host_absent": "visit_issue",
    "interruption": "visit_issue",
}
