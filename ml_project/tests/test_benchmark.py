import pandas as pd
from sklearn.linear_model import Ridge

from backend.model import ROOT
from benchmark import IR, inputs, pipeline


def test_feature_sets_do_not_reintroduce_resistance_or_labels():
    rows = pd.read_csv(ROOT / "ev_battery_degradation_v1.csv", nrows=50)
    for mode, x in inputs(rows).items():
        assert set(x).isdisjoint({"Vehicle_ID", "Battery_Status", "SoH_Percent"})
        model = pipeline(x, Ridge()).fit(x, rows.SoH_Percent)
        columns = model.named_steps["features"].transform(x).columns
        resistance = {IR, "Resistance_Ratio", "Resistance_Delta"}
        if mode in {"no resistance", "profile only"}:
            assert resistance.isdisjoint(columns)
        else:
            assert resistance.issubset(columns)
        if mode == "profile only":
            assert set(columns) == {"Car_Model", "Vehicle_Age_Months", "Driving_Style"}
