"""Load the pinned model or explicitly reproduce its training recipe in memory."""
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHA256 = "59bca5013cdd09b04019ed8602240990806c28fe2644f43904823b60a4d7f38f"


def load_saved():
    import joblib
    import sklearn
    import xgboost

    data = (ROOT / "ev_battery_pipeline.pkl").read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Unrecognized model artifact")
    if (sklearn.__version__, xgboost.__version__) != ("1.9.0", "3.4.1"):
        raise RuntimeError("Saved model requires sklearn 1.9.0 and xgboost 3.4.1")
    return joblib.load(io.BytesIO(data))


def rebuild():
    """Development only. Never overwrite the dashboard artifact."""
    import pandas as pd
    from sklearn.compose import ColumnTransformer
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, RobustScaler
    from xgboost import XGBRegressor
    from feature_engineering import BatteryFeatureEngineer

    data = pd.read_csv(ROOT / "ev_battery_degradation_v1.csv")
    train, test = train_test_split(data, test_size=0.2, random_state=42)
    drop = ["SoH_Percent", "Battery_Status", "Vehicle_ID"]
    x = train.drop(columns=drop)
    engineer = BatteryFeatureEngineer()
    features = engineer.fit_transform(x)
    numeric = features.select_dtypes(include="number").columns.tolist()
    categorical = [name for name in features if name not in numeric]
    transform = ColumnTransformer([
        ("num", RobustScaler(), numeric),
        ("cat", OneHotEncoder(drop="first", sparse_output=False,
                              handle_unknown="ignore"), categorical),
    ])
    model = Pipeline([
        ("feat_eng", engineer),
        ("preprocessor", transform),
        ("regressor", XGBRegressor(random_state=42, verbosity=0, n_jobs=2)),
    ])
    reference = json.loads((ROOT / "eval_metrics.json").read_text())
    model.set_params(**reference["best_params"])
    model.fit(x, train["SoH_Percent"])
    if transform.get_feature_names_out().tolist() != [
        ("num__" if col in numeric else "cat__") + col
        for col in reference["feature_names"]
    ]:
        raise ValueError("Unexpected feature schema")
    errors = model.predict(test.drop(columns=drop)) - test["SoH_Percent"].to_numpy()
    mae = abs(errors).mean()
    # Cross-version smoke check in percentage points, not prediction parity.
    if not abs(mae - reference["test_metrics"]["mae"]) < 0.001:
        raise ValueError(f"Rebuilt model MAE differs from reference: {mae}")
    return model
