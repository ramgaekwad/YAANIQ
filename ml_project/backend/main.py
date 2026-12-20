import logging
import os
import secrets
from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from .model import load_saved, rebuild

PROFILES = {
    "BYD Atto 3": ("LFP", 60.0),
    "Ford Mustang Mach-E": ("NMC", 88.0),
    "Hyundai Ioniq 5": ("NMC", 72.6),
    "Tesla Model 3": ("NMC", 75.0),
    "Wuling Air EV": ("LFP", 26.0),
}
log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


class Profile(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, str_strip_whitespace=True,
        json_schema_extra={"examples": [{
            "Car_Model": "BYD Atto 3", "Battery_Type": "LFP",
            "Battery_Capacity_kWh": 60.0, "Vehicle_Age_Months": 36,
            "Total_Charging_Cycles": 450, "Avg_Temperature_C": 24.0,
            "Fast_Charge_Ratio": 0.35, "Avg_Discharge_Rate_C": 1.4,
            "Driving_Style": "Moderate", "Internal_Resistance_Ohm": 0.0335,
        }]},
    )
    Car_Model: str = Field(min_length=1, max_length=100)
    Battery_Type: str | None = Field(None, min_length=1, max_length=32)
    Battery_Capacity_kWh: float | None = Field(None, gt=0)
    Vehicle_Age_Months: int | None = Field(None, ge=0)
    Total_Charging_Cycles: int | None = Field(None, ge=0)
    Avg_Temperature_C: float | None = None
    Fast_Charge_Ratio: float | None = Field(None, ge=0, le=1)
    Avg_Discharge_Rate_C: float | None = Field(None, gt=0)
    Driving_Style: Literal["Conservative", "Moderate", "Aggressive"] | None = None
    # The original transformer infers milliohms for values >= 1.
    Internal_Resistance_Ohm: float | None = Field(None, gt=0, lt=1)


class Estimate(BaseModel):
    model_version: str
    status: Literal["estimated", "unavailable"] = "unavailable"
    soh_pct: float | None = None
    reason: Literal["unsupported_profile", "missing_telemetry"] | None = None
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Problem(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def problem_response(request, exc):
    return JSONResponse(status_code=exc.status, content={"error": {
        "code": exc.code, "message": exc.message, "request_id": str(uuid4())
    }})


def create_app(loader=None):
    mode = os.getenv("YAANIQ_MODEL", "saved")
    versions = {"saved": "soh-v1", "rebuild": "soh-v1-rebuilt"}
    version = versions[mode]
    load = loader or {"saved": load_saved, "rebuild": rebuild}[mode]
    lock = Lock()

    @asynccontextmanager
    async def lifespan(app):
        app.state.model = None
        try:
            app.state.model = load()
        except Exception:
            log.exception("Battery model failed to load")
        yield
        app.state.model = None

    api = FastAPI(title="YAANIQ Battery Research", lifespan=lifespan)
    api.add_exception_handler(Problem, problem_response)

    @api.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        fields = sorted({str(e["loc"][1]) for e in exc.errors()
                         if len(e["loc"]) > 1 and e["loc"][1] in Profile.model_fields})
        message = "Check the request body."
        if fields:
            message = "Check fields: " + ", ".join(fields)
        return problem_response(request, Problem(422, "invalid_input", message))

    def authenticate(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
        token = os.getenv("YAANIQ_API_TOKEN")
        if not token or not auth or not secrets.compare_digest(
            auth.credentials.encode(), token.encode()
        ):
            raise Problem(401, "unauthorized", "Valid bearer token required.")

    @api.get("/", include_in_schema=False)
    def home():
        return RedirectResponse(url="docs")

    @api.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            '<rect width="32" height="32" rx="7" fill="#092c33"/>'
            '<path d="M19 3 6 18h9l-2 11 13-16h-9z" fill="#68f5b1"/></svg>',
            media_type="image/svg+xml",
        )

    @api.get("/health")
    def health():
        return {"model_ready": api.state.model is not None, "model_version": version}

    @api.post("/api/v1/battery/predict", dependencies=[Depends(authenticate)])
    def predict(profile: Profile) -> Estimate:
        expected = PROFILES.get(profile.Car_Model)
        if (expected is None or profile.Battery_Type not in (None, expected[0])
                or profile.Battery_Capacity_kWh not in (None, expected[1])):
            return Estimate(model_version=version, reason="unsupported_profile")
        row = profile.model_dump()
        missing = [k for k, v in row.items() if v is None]
        if missing:
            return Estimate(model_version=version, reason="missing_telemetry",
                            missing_fields=missing)
        unavailable = Problem(503, "model_unavailable", "Battery estimate unavailable.")
        if api.state.model is None:
            raise unavailable
        try:
            import pandas as pd
            with lock:
                value = float(api.state.model.predict(pd.DataFrame([row]))[0])
        except Exception as exc:
            log.error("Prediction failed (%s)", type(exc).__name__)
            raise unavailable from None
        if not 0 <= value <= 100:
            raise unavailable
        return Estimate(model_version=version, status="estimated", soh_pct=value,
                        warnings=["prototype_estimate"])

    return api


app = create_app()
