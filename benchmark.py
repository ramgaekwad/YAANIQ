"""Compare fixed models on paired folds without replacing any serving artifacts."""
import json
from importlib.metadata import version

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler
from xgboost import XGBRegressor

from backend.model import ROOT
from feature_engineering import BatteryFeatureEngineer

IR = "Internal_Resistance_Ohm"
TARGET = "SoH_Percent"


def inputs(data):
    full = data.drop(columns=[TARGET, "Vehicle_ID", "Battery_Status"])
    return {
        "full": full,
        "no resistance": full.drop(columns=IR),
        "resistance only": full[[IR]],
        "profile only": full[["Car_Model", "Vehicle_Age_Months", "Driving_Style"]],
    }


def pipeline(x, estimator):
    features = BatteryFeatureEngineer().fit_transform(x)
    numeric = list(features.select_dtypes(include="number"))
    categories = [key for key in features if key not in numeric]
    return Pipeline([
        ("features", BatteryFeatureEngineer()),
        ("transform", ColumnTransformer([
            ("num", RobustScaler(), numeric),
            ("cat", OneHotEncoder(drop="first", handle_unknown="ignore",
                                  sparse_output=False), categories),
        ])),
        ("regressor", estimator),
    ])


def main():
    data = pd.read_csv(ROOT / "ev_battery_degradation_v1.csv")
    if not data.Vehicle_ID.is_unique:
        raise ValueError("Repeated vehicles require grouped splits")
    train, test = train_test_split(data, test_size=0.2, random_state=42)
    splits = list(KFold(5, shuffle=True, random_state=42).split(train))
    settings = json.loads((ROOT / "eval_metrics.json").read_text())["best_params"]
    models = {
        "Ridge": Ridge(alpha=1.0),
        "XGBoost": XGBRegressor(random_state=42, n_jobs=2, **{
            k.removeprefix("regressor__"): v for k, v in settings.items()
        }),
        "Random forest": RandomForestRegressor(n_estimators=100, max_depth=10,
                                                random_state=42, n_jobs=2),
    }
    packages = ["scikit-learn", "xgboost", "pandas", "numpy"]
    try:
        from lightgbm import LGBMRegressor
    except ModuleNotFoundError as error:
        if error.name != "lightgbm":
            raise
        print("LightGBM unavailable, skipping")
    else:
        packages.append("lightgbm")
        models["LightGBM"] = LGBMRegressor(n_estimators=150, max_depth=6,
                                           learning_rate=0.05, random_state=42,
                                           n_jobs=2, verbosity=-1)

    print({name: version(name) for name in packages})
    print("Training Pearson r for resistance and SoH:", train[IR].corr(train[TARGET]))
    rows = []
    holdout = inputs(test)
    y = train[TARGET]
    for mode, x in inputs(train).items():
        for name, estimator in models.items():
            if mode.endswith("only") and name not in ("Ridge", "XGBoost"):
                continue
            model = pipeline(x, estimator)
            scores = []
            for fit, val in splits:
                model.fit(x.iloc[fit], y.iloc[fit])
                scores.append(r2_score(y.iloc[val], model.predict(x.iloc[val])))
            model.fit(x, y)
            pred = model.predict(holdout[mode])
            rows.append({
                "inputs": mode, "model": name, "cv_r2": np.mean(scores),
                "fold_sd": np.std(scores), "test_r2": r2_score(test[TARGET], pred),
                "mae_pp": mean_absolute_error(test[TARGET], pred),
                **{f"fold_{i}": score for i, score in enumerate(scores, 1)},
            })
    print(pd.DataFrame(rows).round(6).to_string(index=False))


if __name__ == "__main__":
    main()
