import json
import os
import joblib
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

from sklearn.model_selection import train_test_split, KFold, cross_validate, GridSearchCV
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import RobustScaler, OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.linear_model import Ridge, ElasticNet
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import r2_score, mean_squared_error, mean_absolute_error
from xgboost import XGBRegressor
from lightgbm import LGBMRegressor
import shap

from feature_engineering import BatteryFeatureEngineer

# Set plotting styles
plt.style.use("seaborn-v0_8-whitegrid" if "seaborn-v0_8-whitegrid" in plt.style.available else "default")
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.size"] = 11

def main():
    print("=" * 70)
    print("VOLTGUARD AI: EV BATTERY TELEMETRY PIPELINE (PHASES 2 - 5)")
    print("Dataset: ev_battery_degradation_v1.csv")
    print("=" * 70)

    # =========================================================================
    # PHASE 2 - TASK 1: Univariate & Bivariate Inspection & Anomaly Detection
    # =========================================================================
    dataset_file = "ev_battery_degradation_v1.csv"
    if not os.path.exists(dataset_file):
        dataset_file = "ev_battery_telemetry.csv"

    print(f"\n[PHASE 2 - TASK 1] Loading and Inspecting Telemetry Data from '{dataset_file}'...")
    df = pd.read_csv(dataset_file)
    print(f"Dataset Shape: {df.shape[0]} rows, {df.shape[1]} columns")

    # Map column names if needed
    ir_col = "Internal_Resistance_Ohm" if "Internal_Resistance_Ohm" in df.columns else "Internal_Resistance"
    temp_col = "Avg_Temperature_C" if "Avg_Temperature_C" in df.columns else "Operating_Temperature"
    cycle_col = "Total_Charging_Cycles" if "Total_Charging_Cycles" in df.columns else "Cycle_Count"
    soh_col = "SoH_Percent" if "SoH_Percent" in df.columns else "SoH_Target"
    fc_col = "Fast_Charge_Ratio" if "Fast_Charge_Ratio" in df.columns else "Fast_Charge_Frequency"
    chem_col = "Battery_Type" if "Battery_Type" in df.columns else "Battery_Chemistry"

    # Physical Anomaly Checks
    anomalies = {
        "Negative Resistance": (df[ir_col] < 0).sum(),
        "Temp > 100°C": (df[temp_col] > 100).sum(),
        "Temp < -40°C": (df[temp_col] < -40).sum(),
        "Cycle Count < 0": (df[cycle_col] < 0).sum(),
        "SoH Out of Bounds (<0 or >100%)": ((df[soh_col] < 0) | (df[soh_col] > 100)).sum(),
        "Missing Values": df.isnull().sum().sum()
    }

    print("\n--- Physical Anomaly Detection Summary ---")
    for check, count in anomalies.items():
        status = "PASSED (0 anomalies)" if count == 0 else f"FAILED ({count} anomalies found)"
        print(f"  • {check:<35}: {status}")

    # Generate EDA Figures
    numeric_cols = [c for c in [cycle_col, temp_col, fc_col, ir_col, soh_col] if c in df.columns]
    if "Battery_Capacity_kWh" in df.columns:
        numeric_cols.insert(0, "Battery_Capacity_kWh")
    if "Vehicle_Age_Months" in df.columns:
        numeric_cols.insert(1, "Vehicle_Age_Months")

    # 1. Distributions (Histograms & KDE)
    n_cols = len(numeric_cols)
    rows = (n_cols + 2) // 3
    fig, axes = plt.subplots(rows, 3, figsize=(15, 4 * rows))
    axes = axes.flatten()
    for i, col in enumerate(numeric_cols):
        sns.histplot(df[col], kde=True, ax=axes[i], color="#1f77b4", bins=25)
        axes[i].set_title(f"Distribution: {col}", fontweight="bold")
    for j in range(i + 1, len(axes)):
        fig.delaxes(axes[j])
    plt.tight_layout()
    plt.savefig("eda_distributions.png", dpi=300)
    plt.close()
    print("Saved 'eda_distributions.png'")

    # 2. Boxplots for Outlier / Range Analysis
    fig, axes = plt.subplots(rows, 3, figsize=(15, 4 * rows))
    axes = axes.flatten()
    for i, col in enumerate(numeric_cols):
        sns.boxplot(y=df[col], ax=axes[i], color="#2ca02c")
        axes[i].set_title(f"Boxplot: {col}", fontweight="bold")
    for j in range(i + 1, len(axes)):
        fig.delaxes(axes[j])
    plt.tight_layout()
    plt.savefig("eda_boxplots.png", dpi=300)
    plt.close()
    print("Saved 'eda_boxplots.png'")

    # 3. Correlation Heatmap
    plt.figure(figsize=(10, 8))
    corr = df[numeric_cols].corr()
    mask = np.triu(np.ones_like(corr, dtype=bool))
    sns.heatmap(corr, annot=True, fmt=".2f", cmap="coolwarm", vmin=-1, vmax=1, mask=mask, cbar_kws={'label': 'Pearson Correlation'})
    plt.title("Correlation Matrix of Battery Telemetry Attributes", fontweight="bold", pad=12)
    plt.tight_layout()
    plt.savefig("eda_correlation.png", dpi=300)
    plt.close()
    print("Saved 'eda_correlation.png'")

    # 4. Bivariate Degradation Visualizations
    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    palette = {"NMC": "#d62728", "LFP": "#2ca02c"}
    sns.scatterplot(data=df, x=cycle_col, y=soh_col, hue=chem_col, alpha=0.5, ax=axes[0], palette=palette)
    axes[0].axhline(80, color='black', linestyle='--', label='80% EOL Threshold')
    axes[0].set_title(f"{soh_col} vs. {cycle_col} by Chemistry", fontweight="bold")
    axes[0].legend()

    sns.scatterplot(data=df, x=cycle_col, y=ir_col, hue=chem_col, alpha=0.5, ax=axes[1], palette=palette)
    axes[1].set_title(f"{ir_col} vs. {cycle_col}", fontweight="bold")
    plt.tight_layout()
    plt.savefig("eda_bivariate_degradation.png", dpi=300)
    plt.close()
    print("Saved 'eda_bivariate_degradation.png'")

    # =========================================================================
    # PHASE 2 - TASK 2: Train-Test Split (Strict Isolation & Leakage Prevention)
    # =========================================================================
    print("\n[PHASE 2 - TASK 2] Performing Strict Train/Test Isolation Split...")
    # Prevent Data Leakage: Battery_Status is derived directly from SoH (Healthy vs Replace), so it must NOT be an input feature!
    drop_from_X = [soh_col]
    for leak_col in ["Battery_Status", "SoH_Target", "SoH_Percent"]:
        if leak_col in df.columns and leak_col not in drop_from_X:
            drop_from_X.append(leak_col)

    X = df.drop(columns=drop_from_X)
    y = df[soh_col]

    print(f"Total Unique Vehicle IDs: {df['Vehicle_ID'].nunique()} across {len(df)} samples.")
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42
    )

    print(f"X_train shape: {X_train.shape}, y_train shape: {y_train.shape}")
    print(f"X_test shape:  {X_test.shape}, y_test shape:  {y_test.shape}")

    # =========================================================================
    # PHASE 2 & 3: Preprocessing Transformations & Domain Feature Engineering
    # =========================================================================
    print("\n[PHASE 3] Building Modular Feature Engineering & Preprocessing Pipeline...")

    # Identify numerical & categorical columns accurately
    sample_feat_df = BatteryFeatureEngineer(nominal_r0=0.020, drop_leakage_cols=True).fit_transform(X_train)
    
    engineered_numeric_cols = sample_feat_df.select_dtypes(include=["number"]).columns.tolist()
    categorical_cols = sample_feat_df.select_dtypes(include=["object", "category", "string"]).columns.tolist()

    print(f"Numerical Attributes to Scale ({len(engineered_numeric_cols)}): {engineered_numeric_cols}")
    print(f"Categorical Attributes to Encode ({len(categorical_cols)}): {categorical_cols}")

    preprocessor = ColumnTransformer(
        transformers=[
            ("num", RobustScaler(), engineered_numeric_cols),
            ("cat", OneHotEncoder(drop="first", sparse_output=False, handle_unknown="ignore"), categorical_cols)
        ]
    )

    feature_pipeline = Pipeline([
        ("feat_eng", BatteryFeatureEngineer(nominal_r0=0.020, drop_leakage_cols=True)),
        ("preprocessor", preprocessor)
    ])

    # Fit transformer ONLY on training set to prevent data leakage
    print("Fitting feature pipeline strictly on X_train...")
    feature_pipeline.fit(X_train)

    X_train_trans = feature_pipeline.transform(X_train)
    X_test_trans = feature_pipeline.transform(X_test)
    print(f"Transformed training matrix shape: {X_train_trans.shape}")
    print(f"Transformed testing matrix shape:  {X_test_trans.shape}")

    # Feature names
    cat_feature_names = []
    if categorical_cols:
        cat_feature_names = list(preprocessor.named_transformers_["cat"].get_feature_names_out(categorical_cols))
    all_feature_names = engineered_numeric_cols + cat_feature_names

    # =========================================================================
    # PHASE 4: Model Exploration, Training & Hyperparameter Tuning
    # =========================================================================
    print("\n[PHASE 4] Training Model Candidates with 5-Fold Cross Validation...")

    models = {
        "Ridge Regression (Baseline)": Ridge(alpha=1.0),
        "ElasticNet (Baseline)": ElasticNet(alpha=0.1, l1_ratio=0.5, random_state=42),
        "Random Forest Regressor": RandomForestRegressor(n_estimators=100, max_depth=10, random_state=42, n_jobs=-1),
        "LightGBM Regressor": LGBMRegressor(n_estimators=150, max_depth=6, learning_rate=0.05, random_state=42, verbose=-1),
        "XGBoost Regressor": XGBRegressor(n_estimators=150, max_depth=5, learning_rate=0.05, random_state=42, verbosity=0)
    }

    cv = KFold(n_splits=5, shuffle=True, random_state=42)
    benchmark_results = []

    for name, model in models.items():
        full_pipe = Pipeline([
            ("feat_eng", BatteryFeatureEngineer(nominal_r0=0.020, drop_leakage_cols=True)),
            ("preprocessor", preprocessor),
            ("regressor", model)
        ])

        cv_scores = cross_validate(
            full_pipe, X_train, y_train, cv=cv,
            scoring={"r2": "r2", "neg_rmse": "neg_root_mean_squared_error", "neg_mae": "neg_mean_absolute_error"}
        )

        full_pipe.fit(X_train, y_train)
        preds_train = full_pipe.predict(X_train)
        preds_test = full_pipe.predict(X_test)

        train_r2 = r2_score(y_train, preds_train)
        test_r2 = r2_score(y_test, preds_test)
        test_rmse = np.sqrt(mean_squared_error(y_test, preds_test))
        test_mae = mean_absolute_error(y_test, preds_test)

        benchmark_results.append({
            "Model": name,
            "CV R² (Mean ± Std)": f"{cv_scores['test_r2'].mean():.4f} ± {cv_scores['test_r2'].std():.4f}",
            "CV RMSE (Mean)": f"{-cv_scores['test_neg_rmse'].mean():.4f}",
            "Train R²": f"{train_r2:.4f}",
            "Test R²": f"{test_r2:.4f}",
            "Test RMSE": f"{test_rmse:.4f}",
            "Test MAE": f"{test_mae:.4f}"
        })

    perf_df = pd.DataFrame(benchmark_results)
    print("\n--- Comparative Model Performance Matrix ---")
    print(perf_df.to_string(index=False))

    # Task 3: Hyperparameter Optimization for XGBoost Regressor
    print("\n[PHASE 4 - TASK 3] Running Hyperparameter Tuning on XGBoost Regressor...")
    param_grid = {
        "regressor__max_depth": [3, 5, 7],
        "regressor__learning_rate": [0.03, 0.05, 0.1],
        "regressor__n_estimators": [100, 200],
        "regressor__subsample": [0.8, 1.0]
    }

    xgb_pipe = Pipeline([
        ("feat_eng", BatteryFeatureEngineer(nominal_r0=0.020, drop_leakage_cols=True)),
        ("preprocessor", preprocessor),
        ("regressor", XGBRegressor(random_state=42, verbosity=0))
    ])

    grid_search = GridSearchCV(
        xgb_pipe,
        param_grid=param_grid,
        cv=cv,
        scoring="neg_root_mean_squared_error",
        n_jobs=-1,
        verbose=1
    )
    grid_search.fit(X_train, y_train)

    best_pipeline = grid_search.best_estimator_
    print(f"Optimal Hyperparameters: {grid_search.best_params_}")
    print(f"Best CV RMSE: {-grid_search.best_score_:.4f}")

    # =========================================================================
    # PHASE 5: Model Evaluation & Explainability
    # =========================================================================
    print("\n[PHASE 5] Comprehensive Model Evaluation & Diagnostic Plots...")

    y_train_pred = best_pipeline.predict(X_train)
    y_test_pred = best_pipeline.predict(X_test)

    train_r2 = r2_score(y_train, y_train_pred)
    train_rmse = np.sqrt(mean_squared_error(y_train, y_train_pred))
    train_mae = mean_absolute_error(y_train, y_train_pred)

    test_r2 = r2_score(y_test, y_test_pred)
    test_rmse = np.sqrt(mean_squared_error(y_test, y_test_pred))
    test_mae = mean_absolute_error(y_test, y_test_pred)

    print("\n--- Final Tuned Pipeline Verification Metrics ---")
    print(f"  • Training: R² = {train_r2:.4f} | RMSE = {train_rmse:.4f}% | MAE = {train_mae:.4f}%")
    print(f"  • Test Set: R² = {test_r2:.4f} | RMSE = {test_rmse:.4f}% | MAE = {test_mae:.4f}%")

    # Diagnostic Plot 1: Actual vs. Predicted (45-degree parity)
    plt.figure(figsize=(7, 7))
    plt.scatter(y_test, y_test_pred, alpha=0.3, color="#1f77b4", edgecolors="none")
    min_val = min(y_test.min(), y_test_pred.min()) - 1
    max_val = max(y_test.max(), y_test_pred.max()) + 1
    plt.plot([min_val, max_val], [min_val, max_val], color="red", linestyle="--", linewidth=2, label="Perfect Parity (y=x)")
    plt.title(f"Actual vs. Predicted SoH (Test Set)\n$R^2 = {test_r2:.4f}$ | $RMSE = {test_rmse:.3f}\\%$", fontweight="bold")
    plt.xlabel("Actual State of Health (SoH %)")
    plt.ylabel("Predicted State of Health (SoH %)")
    plt.xlim(min_val, max_val)
    plt.ylim(min_val, max_val)
    plt.legend()
    plt.tight_layout()
    plt.savefig("eval_actual_vs_predicted.png", dpi=300)
    plt.close()
    print("Saved 'eval_actual_vs_predicted.png'")

    # Diagnostic Plot 2: Residuals vs. Predicted (Homoscedasticity)
    residuals = y_test - y_test_pred
    plt.figure(figsize=(9, 5))
    plt.scatter(y_test_pred, residuals, alpha=0.3, color="#ff7f0e", edgecolors="none")
    plt.axhline(0, color="black", linestyle="--", linewidth=1.5)
    plt.title("Residuals vs. Predicted SoH (Homoscedasticity Check)", fontweight="bold")
    plt.xlabel("Predicted State of Health (SoH %)")
    plt.ylabel("Residuals (Actual - Predicted %)")
    plt.tight_layout()
    plt.savefig("eval_residuals.png", dpi=300)
    plt.close()
    print("Saved 'eval_residuals.png'")

    # Task 2: SHAP Explainability & Feature Importance
    print("\n[PHASE 5 - TASK 2] Computing SHAP Values for Model Explainability...")
    best_xgb_model = best_pipeline.named_steps["regressor"]
    
    transformer_pipe = Pipeline([
        ("feat_eng", best_pipeline.named_steps["feat_eng"]),
        ("preprocessor", best_pipeline.named_steps["preprocessor"])
    ])
    X_test_transformed = transformer_pipe.transform(X_test)
    X_test_df = pd.DataFrame(X_test_transformed, columns=all_feature_names)

    explainer = shap.TreeExplainer(best_xgb_model)
    shap_values = explainer(X_test_df)

    # 1. SHAP Beeswarm Summary Plot
    plt.figure(figsize=(10, 6))
    shap.summary_plot(shap_values, X_test_df, show=False)
    plt.title("SHAP Beeswarm Summary: Feature Impact on Battery Degradation", fontweight="bold", pad=12)
    plt.tight_layout()
    plt.savefig("eval_shap_summary.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("Saved 'eval_shap_summary.png'")

    # 2. Global Feature Importance Bar Plot
    feature_importances = pd.Series(best_xgb_model.feature_importances_, index=all_feature_names).sort_values(ascending=True)
    plt.figure(figsize=(10, 6))
    feature_importances.plot(kind="barh", color="#17becf")
    plt.title("XGBoost Native Feature Importance (Gain / Split Weight)", fontweight="bold")
    plt.xlabel("Relative Importance")
    plt.tight_layout()
    plt.savefig("eval_feature_importance.png", dpi=300)
    plt.close()
    print("Saved 'eval_feature_importance.png'")

    # Task 3: Model Serialization
    print("\n[PHASE 5 - TASK 3] Serializing Full Pipeline Artifact...")
    pipeline_artifact_path = "ev_battery_pipeline.pkl"
    joblib.dump(best_pipeline, pipeline_artifact_path)
    print(f"Pipeline successfully serialized to '{pipeline_artifact_path}'")

    # Save summary evaluation metrics to json
    metrics_summary = {
        "dataset_used": dataset_file,
        "n_samples": len(df),
        "train_metrics": {"r2": float(train_r2), "rmse": float(train_rmse), "mae": float(train_mae)},
        "test_metrics": {"r2": float(test_r2), "rmse": float(test_rmse), "mae": float(test_mae)},
        "best_params": grid_search.best_params_,
        "feature_names": all_feature_names
    }
    with open("eval_metrics.json", "w") as f:
        json.dump(metrics_summary, f, indent=2)
    print("Saved 'eval_metrics.json'")

    # Sanity check: Reload pipeline and test prediction on unseen record from ev_battery_degradation_v1.csv
    print("\n--- Pipeline Verification Smoke Test ---")
    loaded_pipe = joblib.load(pipeline_artifact_path)
    test_sample = X_test.iloc[0:1].copy()
    actual_soh = y_test.iloc[0]
    predicted_soh = loaded_pipe.predict(test_sample)[0]
    print(f"Test Vehicle Telemetry:\n{test_sample.to_dict(orient='records')[0]}")
    print(f"Actual Battery SoH:    {actual_soh:.2f}%")
    print(f"Predicted Battery SoH: {predicted_soh:.2f}% (Error: {abs(actual_soh - predicted_soh):.2f}%)")
    print("=" * 70)
    print("PIPELINE TRAINING & EVALUATION COMPLETED SUCCESSFULLY ON REAL DATASET!")
    print("=" * 70)

if __name__ == "__main__":
    main()
