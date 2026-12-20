import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

class BatteryFeatureEngineer(BaseEstimator, TransformerMixin):
    """
    Electrochemical Domain Feature Engineer for EV Battery Telemetry.
    Works natively on 'ev_battery_degradation_v1.csv'.
    Computes:
      1. Stress_thermal: avg_temp_c * fast_charge_ratio
      2. Work_discharge: cycle_count * discharge factor (depth of discharge or C-rate throughput)
      3. Resistance_Ratio: Internal_Resistance / Nominal_R0 (nominal baseline ~ 0.020 Ohm / 20 mOhm)
      4. Resistance_Delta: Internal_Resistance - Nominal_R0
    """
    def __init__(self, nominal_r0=0.020, drop_leakage_cols=True):
        self.nominal_r0 = float(nominal_r0)
        self.drop_leakage_cols = drop_leakage_cols

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        if isinstance(X, pd.DataFrame):
            df = X.copy()
        else:
            raise TypeError("BatteryFeatureEngineer expects a pandas DataFrame input.")

        # Drop identifiers and target-derived status to prevent leakage
        cols_to_drop = []
        if self.drop_leakage_cols:
            for col in ["Vehicle_ID", "Battery_Status", "SoH_Percent", "SoH_Target"]:
                if col in df.columns:
                    cols_to_drop.append(col)
        if cols_to_drop:
            df = df.drop(columns=cols_to_drop)

        # 1. Stress_thermal = avg_temp_c * fast_charge_ratio
        temp_col = "Avg_Temperature_C" if "Avg_Temperature_C" in df.columns else "Operating_Temperature"
        fc_col = "Fast_Charge_Ratio" if "Fast_Charge_Ratio" in df.columns else "Fast_Charge_Frequency"
        if temp_col in df.columns and fc_col in df.columns:
            df["Stress_thermal"] = df[temp_col] * df[fc_col]

        # 2. Cumulative Energy Throughput / Work Discharge
        # Work_discharge = cycle_count * depth_of_discharge (or discharge_rate / capacity throughput)
        cycles_col = "Total_Charging_Cycles" if "Total_Charging_Cycles" in df.columns else "Cycle_Count"
        if "Depth_of_Discharge" in df.columns and cycles_col in df.columns:
            df["Work_discharge"] = df[cycles_col] * df["Depth_of_Discharge"]
        elif "Avg_Discharge_Rate_C" in df.columns and cycles_col in df.columns:
            df["Work_discharge"] = df[cycles_col] * df["Avg_Discharge_Rate_C"]
        elif cycles_col in df.columns and "Battery_Capacity_kWh" in df.columns:
            df["Work_discharge"] = df[cycles_col] * df["Battery_Capacity_kWh"]

        # 3. Resistance Growth Ratio & Delta relative to baseline R0
        ir_col = "Internal_Resistance_Ohm" if "Internal_Resistance_Ohm" in df.columns else "Internal_Resistance"
        if ir_col in df.columns:
            # Dynamically handle units: if IR in Ohms (~0.020) vs mOhms (~20.0)
            baseline = self.nominal_r0 if df[ir_col].median() < 1.0 else (self.nominal_r0 * 1000.0)
            df["Resistance_Ratio"] = df[ir_col] / baseline
            df["Resistance_Delta"] = df[ir_col] - baseline

        # 4. Energy age factor if Vehicle_Age_Months is available
        if "Vehicle_Age_Months" in df.columns and cycles_col in df.columns:
            df["Cycles_Per_Month"] = df[cycles_col] / np.maximum(df["Vehicle_Age_Months"], 1)

        return df
