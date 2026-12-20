import json
import re

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend import model as model_module
from backend.model import ROOT, rebuild

URL = "/api/v1/battery/predict"
SAMPLE = json.loads(re.findall(r"```json\s+(.*?)```",
    (ROOT / "docs/API_CONTRACTS.md").read_text(encoding="utf8"), re.S)[0])
AUTH = {"Authorization": "Bearer test-only"}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("YAANIQ_API_TOKEN", "test-only")
    monkeypatch.setenv("YAANIQ_MODEL", "rebuild")


def test_prediction_parity():
    model = rebuild()
    direct = float(model.predict(pd.DataFrame([SAMPLE]))[0])
    with TestClient(create_app(lambda: model), headers=AUTH) as client:
        schema = client.get("/openapi.json").json()
        assert schema["info"]["title"] == "YAANIQ Battery Research"
        assert schema["components"]["schemas"]["Profile"]["examples"] == [SAMPLE]
        result = client.post(URL, json=SAMPLE)
        assert result.status_code == 200
        body = result.json()
        assert body["soh_pct"] == pytest.approx(direct, abs=0.0001, rel=0)
        assert body["status"] == "estimated"
        assert body["model_version"] == "soh-v1-rebuilt"
        assert body["warnings"] == ["prototype_estimate"]


def test_changed_artifact_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(model_module, "ROOT", tmp_path)
    (tmp_path / "ev_battery_pipeline.pkl").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Unrecognized model"):
        model_module.load_saved()


@pytest.fixture
def offline():
    def failed_load():
        raise RuntimeError("test outage")

    with TestClient(create_app(failed_load), headers=AUTH) as client:
        yield client


def test_auth(offline, monkeypatch):
    offline.headers.clear()
    assert offline.post(URL, json=SAMPLE).status_code == 401
    assert offline.post(URL, json=SAMPLE, headers={"Authorization": "Bearer bad"}).status_code == 401
    monkeypatch.delenv("YAANIQ_API_TOKEN")
    assert offline.post(URL, json=SAMPLE, headers=AUTH).status_code == 401


def test_browser_entry_points(offline):
    page = offline.get("/", follow_redirects=True)
    assert page.status_code == 200
    assert page.url.path == "/docs"
    assert "Swagger UI" in page.text
    icon = offline.get("/favicon.ico")
    assert icon.status_code == 200
    assert icon.headers["content-type"] == "image/svg+xml"
    paths = offline.get("/openapi.json").json()["paths"]
    assert URL in paths and "/" not in paths and "/favicon.ico" not in paths


def test_outage(offline):
    assert not offline.get("/health").json()["model_ready"]
    response = offline.post(URL, json=SAMPLE)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"


@pytest.mark.parametrize("changes", [
    {"Car_Model": "Tata Nexon EV", "Battery_Type": None},
    {"Battery_Capacity_kWh": 61}, {"Battery_Type": "NMC"},
])
def test_unsupported(offline, changes):
    response = offline.post(URL, json=SAMPLE | changes)
    assert response.status_code == 200
    result = response.json()
    assert result["reason"] == "unsupported_profile"
    assert result["missing_fields"] == [] and result["soh_pct"] is None


def test_missing(offline):
    row = SAMPLE.copy()
    del row["Internal_Resistance_Ohm"]
    response = offline.post(URL, json=row)
    assert response.status_code == 200
    result = response.json()
    assert result["reason"] == "missing_telemetry"
    assert result["missing_fields"] == ["Internal_Resistance_Ohm"]
    assert result["soh_pct"] is None


@pytest.mark.parametrize("changes", [
    {"Fast_Charge_Ratio": 35}, {"Total_Charging_Cycles": -1},
    {"Battery_Status": "Healthy"}, {"SoH_Percent": 99}, {"Vehicle_ID": "private"},
    {"Car_Model": " "}, {"Vehicle_Age_Months": True}, {"Internal_Resistance_Ohm": 20},
    {"Avg_Discharge_Rate_C": 0}, {"Driving_Style": "unknown"},
])
def test_invalid(offline, changes):
    response = offline.post(URL, json=SAMPLE | changes)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"
    assert "private" not in response.text


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 101, None])
def test_invalid_output(value):
    class Broken:
        def predict(self, frame):
            return [value]
    with TestClient(create_app(Broken), headers=AUTH) as client:
        assert client.post(URL, json=SAMPLE).status_code == 503
