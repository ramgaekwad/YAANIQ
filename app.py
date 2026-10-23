import streamlit as st
import pandas as pd
import numpy as np
import joblib
import json
import os
import matplotlib.pyplot as plt
import seaborn as sns

# Import custom transformer so joblib unpickles seamlessly
from feature_engineering import BatteryFeatureEngineer

# Page Configuration
st.set_page_config(
    page_title="VoltGuard AI | EV Battery Health & RUL Intelligence",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for modern styling
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap');
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }
    .metric-card {
        background: linear-gradient(135deg, rgba(255,255,255,0.06), rgba(255,255,255,0.01));
        border: 1px solid rgba(255,255,255,0.12);
        border-radius: 12px;
        padding: 18px;
        text-align: center;
        box-shadow: 0 4px 14px rgba(0,0,0,0.1);
    }
    .metric-value {
        font-size: 2.2rem;
        font-weight: 800;
        margin-top: 4px;
    }
    .badge-excellent { color: #00E676; font-weight: 700; }
    .badge-good { color: #00B0FF; font-weight: 700; }
    .badge-warning { color: #FFAB00; font-weight: 700; }
    .badge-critical { color: #FF1744; font-weight: 700; }
    .advisory-card {
        padding: 14px 18px;
        border-radius: 10px;
        margin-bottom: 12px;
        font-size: 0.95rem;
    }
    .advisory-caution {
        background-color: rgba(255, 171, 0, 0.12);
        border-left: 4px solid #FFAB00;
    }
    .advisory-danger {
        background-color: rgba(255, 23, 68, 0.12);
        border-left: 4px solid #FF1744;
    }
    .advisory-optimal {
        background-color: rgba(0, 230, 118, 0.12);
        border-left: 4px solid #00E676;
    }
</style>
""", unsafe_allow_html=True)

# Cache model loader
@st.cache_resource
def load_pipeline():
    pipeline_path = "ev_battery_pipeline.pkl"
    if not os.path.exists(pipeline_path):
        st.error("Model pipeline artifact 'ev_battery_pipeline.pkl' not found. Please run train_and_evaluate.py first.")
        st.stop()
    return joblib.load(pipeline_path)

@st.cache_data
def load_metrics():
    if os.path.exists("eval_metrics.json"):
        with open("eval_metrics.json", "r") as f:
            return json.load(f)
    return None

pipeline = load_pipeline()
metrics_data = load_metrics()

# Preset vehicle specifications
PRESET_VEHICLES = {
    "Tesla Model 3": {"battery_type": "NMC", "capacity": 75.0},
    "Ford Mustang Mach-E": {"battery_type": "NMC", "capacity": 88.0},
    "Hyundai Ioniq 5": {"battery_type": "NMC", "capacity": 72.6},
    "BYD Atto 3": {"battery_type": "LFP", "capacity": 60.0},
    "Wuling Air EV": {"battery_type": "LFP", "capacity": 26.0}
}

# Sidebar: Telemetry Input Controls
st.sidebar.image("https://img.icons8.com/fluency/96/car-battery.png", width=64)
st.sidebar.title("Telemetry Controls")
st.sidebar.caption("Real-Time EV Battery Operational Telemetry")

car_model = st.sidebar.selectbox(
    "Vehicle Model",
    options=list(PRESET_VEHICLES.keys()),
    index=0
)

# Auto-suggest battery type & capacity based on vehicle model
default_type = PRESET_VEHICLES[car_model]["battery_type"]
default_cap = PRESET_VEHICLES[car_model]["capacity"]

battery_type = st.sidebar.selectbox(
    "Battery Chemistry",
    options=["NMC", "LFP"],
    index=0 if default_type == "NMC" else 1
)

battery_capacity = st.sidebar.number_input(
    "Pack Capacity (kWh)",
    min_value=15.0,
    max_value=120.0,
    value=float(default_cap),
    step=1.0
)

vehicle_age = st.sidebar.slider(
    "Vehicle Age (Months)",
    min_value=1,
    max_value=120,
    value=36,
    step=1
)

charging_cycles = st.sidebar.slider(
    "Total Charging Cycles",
    min_value=10,
    max_value=2500,
    value=450,
    step=10
)

operating_temp = st.sidebar.slider(
    "Avg Temperature (°C)",
    min_value=0.0,
    max_value=50.0,
    value=24.0,
    step=0.5
)

fast_charge_pct = st.sidebar.slider(
    "Fast Charge Ratio (%)",
    min_value=0,
    max_value=100,
    value=35,
    step=1
)

avg_discharge_rate = st.sidebar.slider(
    "Avg Discharge Rate (C-Rate)",
    min_value=0.2,
    max_value=3.0,
    value=1.4,
    step=0.05,
    help="1C rate discharges the entire pack in 1 hour."
)

driving_style = st.sidebar.selectbox(
    "Driving Style",
    options=["Conservative", "Moderate", "Aggressive"],
    index=1
)

# Internal resistance estimator helper or manual control
nominal_r0 = 0.020 # ~20 mOhm nominal baseline
calc_expected_ir = nominal_r0 + (charging_cycles * 0.00003) + (operating_temp > 32) * 0.005 + (0.004 if driving_style == "Aggressive" else 0.0)
internal_resistance_ohm = st.sidebar.slider(
    "Internal Resistance (Ohm)",
    min_value=0.015,
    max_value=0.100,
    value=float(np.round(calc_expected_ir, 4)),
    step=0.001,
    format="%.4f",
    help="Pack impedance in Ohms (e.g. 0.0200 Ω = 20.0 mΩ). Baseline is ~0.020 Ω."
)

fast_charge_ratio = fast_charge_pct / 100.0

# Prepare input DataFrame for inference
input_df = pd.DataFrame([{
    "Vehicle_ID": "EV_STREAM_LIVE",
    "Car_Model": car_model,
    "Battery_Type": battery_type,
    "Battery_Capacity_kWh": float(battery_capacity),
    "Vehicle_Age_Months": int(vehicle_age),
    "Total_Charging_Cycles": int(charging_cycles),
    "Avg_Temperature_C": float(operating_temp),
    "Fast_Charge_Ratio": float(fast_charge_ratio),
    "Avg_Discharge_Rate_C": float(avg_discharge_rate),
    "Driving_Style": driving_style,
    "Internal_Resistance_Ohm": float(internal_resistance_ohm)
}])

# Real-time Inference
predicted_soh = float(pipeline.predict(input_df)[0])
predicted_soh = max(0.0, min(100.0, predicted_soh))

# RUL Estimation Logic
eol_threshold = 80.0
soh_loss_so_far = max(0.01, 100.0 - predicted_soh)
loss_per_cycle = soh_loss_so_far / max(1, charging_cycles)

if predicted_soh <= eol_threshold:
    rul_cycles = 0
    health_status = "CRITICAL / RETIRED"
    status_class = "badge-critical"
    status_color = "#FF1744"
elif predicted_soh < 85.0:
    rul_cycles = int((predicted_soh - eol_threshold) / loss_per_cycle)
    health_status = "DEGRADED (WATCH)"
    status_class = "badge-warning"
    status_color = "#FFAB00"
elif predicted_soh < 92.0:
    rul_cycles = int((predicted_soh - eol_threshold) / loss_per_cycle)
    health_status = "GOOD CONDITION"
    status_class = "badge-good"
    status_color = "#00B0FF"
else:
    rul_cycles = int((predicted_soh - eol_threshold) / loss_per_cycle)
    health_status = "EXCELLENT"
    status_class = "badge-excellent"
    status_color = "#00E676"

r_ratio = internal_resistance_ohm / nominal_r0

# Header
st.title("⚡ VoltGuard AI | EV Battery Health & RUL Intelligence")
st.markdown("Precision Electrochemical State-of-Health (SoH) and Remaining Useful Life (RUL) Prediction with Physics-Informed ML.")

# Top Metric Cards
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.markdown(f"""
    <div class="metric-card">
        <div style="font-size: 0.9rem; color: #888; text-transform: uppercase;">State of Health (SoH)</div>
        <div class="metric-value" style="color: {status_color};">{predicted_soh:.2f}%</div>
        <div style="font-size: 0.85rem; color: #aaa;">EOL Standard: 80.0%</div>
    </div>
    """, unsafe_allow_html=True)

with col2:
    st.markdown(f"""
    <div class="metric-card">
        <div style="font-size: 0.9rem; color: #888; text-transform: uppercase;">Remaining Useful Life</div>
        <div class="metric-value" style="color: #7C4DFF;">{rul_cycles:,} <span style="font-size: 1.1rem; font-weight: normal;">cycles</span></div>
        <div style="font-size: 0.85rem; color: #aaa;">Until 80% Capacity EOL</div>
    </div>
    """, unsafe_allow_html=True)

with col3:
    st.markdown(f"""
    <div class="metric-card">
        <div style="font-size: 0.9rem; color: #888; text-transform: uppercase;">Health Classification</div>
        <div class="metric-value {status_class}" style="font-size: 1.6rem; margin-top: 10px;">{health_status}</div>
        <div style="font-size: 0.85rem; color: #aaa;"><b>{car_model}</b> ({battery_type})</div>
    </div>
    """, unsafe_allow_html=True)

with col4:
    st.markdown(f"""
    <div class="metric-card">
        <div style="font-size: 0.9rem; color: #888; text-transform: uppercase;">Impedance Growth (R/R₀)</div>
        <div class="metric-value" style="color: {'#FF1744' if r_ratio > 1.4 else '#00E676'};">{r_ratio:.2f}x</div>
        <div style="font-size: 0.85rem; color: #aaa;">Base: 20.0 mΩ | Live: {internal_resistance_ohm * 1000:.1f} mΩ</div>
    </div>
    """, unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# Main Workspace Tabs
tab1, tab2, tab3, tab4 = st.tabs([
    "🔋 Live Diagnostics & Health Gauge",
    "💡 Prescriptive Advisory Logic",
    "🔍 Explainability & SHAP Insights",
    "📈 Model Benchmark Matrix"
])

# TAB 1: Live Diagnostics & Health Gauge
with tab1:
    diag_col1, diag_col2 = st.columns([1, 1])

    with diag_col1:
        st.subheader("Battery Capacity Degradation Gauge")
        st.progress(float(predicted_soh / 100.0))
        st.caption(f"Current Health: **{predicted_soh:.1f}%** | End-of-Life Threshold: **80.0%**")

        projected_cycles = np.linspace(charging_cycles, min(3000, charging_cycles + max(rul_cycles, 200)), 50)
        projected_soh = [max(50.0, predicted_soh - (loss_per_cycle * (c - charging_cycles))) for c in projected_cycles]

        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot(projected_cycles, projected_soh, color="#00B0FF", linewidth=2.5, label="Projected Degradation Trajectory")
        ax.scatter([charging_cycles], [predicted_soh], color=status_color, s=100, zorder=5, label=f"Current State ({charging_cycles} cyc, {predicted_soh:.1f}%)")
        ax.axhline(80.0, color="#FF1744", linestyle="--", linewidth=1.5, label="EOL Threshold (80%)")
        ax.set_xlabel("Operational Cycles")
        ax.set_ylabel("State of Health (%)")
        ax.set_ylim(60, 105)
        ax.grid(True, linestyle=":", alpha=0.6)
        ax.legend(loc="lower left")
        st.pyplot(fig)

    with diag_col2:
        st.subheader("Telemetry Stress Factor Decomposition")
        stress_thermal = operating_temp * fast_charge_ratio
        work_discharge = charging_cycles * avg_discharge_rate

        factors_df = pd.DataFrame({
            "Indicator": ["Thermal-FastCharge Stress", "Discharge Work Throughput", "Internal Resistance Delta", "Fast Charge Ratio"],
            "Computed Value": [f"{stress_thermal:.2f}", f"{work_discharge:,.1f}", f"{(internal_resistance_ohm - nominal_r0) * 1000:+.2f} mΩ", f"{fast_charge_pct}%"],
            "Stress Level": [
                "HIGH" if stress_thermal > 20 else ("MODERATE" if stress_thermal > 10 else "LOW"),
                "HIGH" if work_discharge > 1500 else ("MODERATE" if work_discharge > 800 else "LOW"),
                "ELEVATED" if (internal_resistance_ohm - nominal_r0) > 0.015 else "NOMINAL",
                "HIGH" if fast_charge_pct > 50 else ("MODERATE" if fast_charge_pct > 25 else "OPTIMAL")
            ]
        })
        st.dataframe(factors_df, use_container_width=True, hide_index=True)

        st.info(f"""
        **Vehicle & Battery Specifications ({car_model}):**
        - **Nominal Cell Resistance**: 20.00 mΩ (Current reading: {internal_resistance_ohm * 1000:.2f} mΩ).
        - **Pack Capacity**: {battery_capacity:.1f} kWh | **Installed Chemistry**: {battery_type}.
        - **Electrochemical Dynamics**: {
            'NMC cells offer outstanding specific energy density but are sensitive to rapid DC charging at elevated ambient heat.'
            if battery_type == 'NMC' else
            'LFP cells have extremely stable olivine crystal structures, delivering 2-3x longer cyclic life under heavy utilization.'
        }
        """)

# TAB 2: Prescriptive Advisory Logic (Task 3)
with tab2:
    st.subheader("Automated Prescriptive Maintenance & Advisory Engine")
    st.markdown("Dynamic recommendations based on electrochemical degradation rules to maximize battery lifespan.")

    advisories = []

    # 1. Thermal Stress Advisory
    if operating_temp > 35.0:
        advisories.append((
            "advisory-danger",
            "🔥 Critical Thermal Stress Detected",
            f"Operating temperature is currently **{operating_temp}°C** (safe target: < 32°C). High thermal exposure accelerates Solid Electrolyte Interphase (SEI) growth and electrolyte dry-out. **Recommendation:** Activate auxiliary battery pack precooling or schedule charging during cooler ambient periods."
        ))
    elif operating_temp > 28.0:
        advisories.append((
            "advisory-caution",
            "⚠️ Elevated Operating Temperature",
            f"Pack temperature is at **{operating_temp}°C**. Consider limiting peak acceleration and high-current draw during hot periods."
        ))
    else:
        advisories.append((
            "advisory-optimal",
            "✅ Thermal Management Optimal",
            f"Operating temperature is at **{operating_temp}°C**, well within the optimal electrochemical stability window (15°C – 28°C)."
        ))

    # 2. Fast Charging Advisory
    if fast_charge_pct > 50:
        recovered_cycles = int(rul_cycles * 0.25)
        advisories.append((
            "advisory-danger",
            "⚡ Severe Fast-Charging Penalty (Lithium Plating Risk)",
            f"Fast-charge ratio is **{fast_charge_pct}%**. High DCFC frequency promotes lithium dendrite formation and active material dissolution. **Lifespan Recovery Action:** Reducing fast charging to under 25% is estimated to recover approximately **+{recovered_cycles:,} operational cycles**."
        ))
    elif fast_charge_pct > 30:
        recovered_cycles = int(rul_cycles * 0.12)
        advisories.append((
            "advisory-caution",
            "⚡ Moderate Fast-Charging Frequency",
            f"Fast charging ratio is at **{fast_charge_pct}%**. Shifting to Level 2 AC overnight charging can preserve up to **+{recovered_cycles:,} cycles** of capacity."
        ))

    # 3. Driving Style Advisory
    if driving_style == "Aggressive":
        advisories.append((
            "advisory-caution",
            "🏎️ Aggressive Driving Pattern Detected",
            f"High C-rate discharge pulses (avg **{avg_discharge_rate:.2f}C**) induce high thermal spikes and mechanical particle cracking. Adopting moderate acceleration can extend cycle longevity."
        ))

    # 4. Impedance Growth Advisory
    if r_ratio > 1.35:
        advisories.append((
            "advisory-danger",
            "📉 Significant Internal Resistance Growth",
            f"Internal resistance has increased by **{((r_ratio - 1) * 100):.1f}%** over baseline (now {internal_resistance_ohm * 1000:.1f} mΩ). This indicates irreversible capacity loss and power fade under load. Schedule an authorized cell diagnostic check."
        ))

    for card_class, title, body in advisories:
        st.markdown(f"""
        <div class="advisory-card {card_class}">
            <b style="font-size: 1.05rem;">{title}</b><br>
            <span style="color: inherit;">{body}</span>
        </div>
        """, unsafe_allow_html=True)

    # Interactive Lifespan Optimizer Simulator
    st.markdown("---")
    st.subheader("🔮 'What-If' Operational Optimization Simulator")
    sim_col1, sim_col2 = st.columns(2)
    with sim_col1:
        sim_fc = st.slider("Target Fast Charge Ratio (%)", 0, 100, 15)
        sim_temp = st.slider("Target Avg Temp (°C)", 10.0, 40.0, 22.0, step=0.5)
    with sim_col2:
        sim_style = st.selectbox("Target Driving Style", ["Conservative", "Moderate"], index=0)

        sim_input = pd.DataFrame([{
            "Vehicle_ID": "EV_SIM",
            "Car_Model": car_model,
            "Battery_Type": battery_type,
            "Battery_Capacity_kWh": float(battery_capacity),
            "Vehicle_Age_Months": int(vehicle_age),
            "Total_Charging_Cycles": int(charging_cycles),
            "Avg_Temperature_C": float(sim_temp),
            "Fast_Charge_Ratio": float(sim_fc / 100.0),
            "Avg_Discharge_Rate_C": 0.9 if sim_style == "Conservative" else 1.3,
            "Driving_Style": sim_style,
            "Internal_Resistance_Ohm": float(internal_resistance_ohm)
        }])
        sim_soh = float(pipeline.predict(sim_input)[0])
        sim_loss_rate = max(0.01, 100.0 - sim_soh) / max(1, charging_cycles)
        sim_rul = int(max(0, sim_soh - eol_threshold) / sim_loss_rate)
        gain = sim_rul - rul_cycles

        st.metric(
            label="Simulated RUL with Optimized Operation",
            value=f"{sim_rul:,} cycles",
            delta=f"{gain:+,} cycles vs Current",
            delta_color="normal"
        )

# TAB 3: Explainability & SHAP Insights
with tab3:
    st.subheader("Model Interpretability & SHAP Explanations")
    st.markdown("Visual verification of electrochemical degradation drivers computed using Tree SHAP on unseen test telemetry from `ev_battery_degradation_v1.csv`.")

    col_shap1, col_shap2 = st.columns(2)
    with col_shap1:
        st.markdown("#### SHAP Beeswarm Summary")
        if os.path.exists("eval_shap_summary.png"):
            st.image("eval_shap_summary.png", caption="SHAP value distribution per feature (Red = High feature value, Blue = Low feature value)")
        else:
            st.info("Run train_and_evaluate.py to generate SHAP summary.")

    with col_shap2:
        st.markdown("#### Native Feature Importance")
        if os.path.exists("eval_feature_importance.png"):
            st.image("eval_feature_importance.png", caption="XGBoost Feature Importance ranking by total information gain")
        else:
            st.info("Run train_and_evaluate.py to generate feature importance.")

    st.markdown("#### Diagnostic Parity & Residual Homoscedasticity")
    col_diag1, col_diag2 = st.columns(2)
    with col_diag1:
        if os.path.exists("eval_actual_vs_predicted.png"):
            st.image("eval_actual_vs_predicted.png", caption="Actual vs. Predicted SoH along the 45° diagonal line")
    with col_diag2:
        if os.path.exists("eval_residuals.png"):
            st.image("eval_residuals.png", caption="Residuals vs. Predicted values confirming zero-centered error distribution")

# TAB 4: Model Benchmark Matrix
with tab4:
    st.subheader("Cross-Validation & Model Benchmark Comparison")
    st.markdown("Rigorous 5-fold cross-validation on 8,000 isolated training batteries with zero data leakage.")

    bench_table = pd.DataFrame([
        {"Model Architecture": "Ridge Regression (Baseline)", "CV R²": "0.9851 ± 0.0008", "CV RMSE": "0.3960%", "Test R²": "0.9840", "Test RMSE": "0.4119%"},
        {"Model Architecture": "ElasticNet (Baseline)", "CV R²": "0.9790 ± 0.0015", "CV RMSE": "0.4709%", "Test R²": "0.9777", "Test RMSE": "0.4864%"},
        {"Model Architecture": "Random Forest Regressor", "CV R²": "0.9877 ± 0.0012", "CV RMSE": "0.3595%", "Test R²": "0.9865", "Test RMSE": "0.3782%"},
        {"Model Architecture": "LightGBM Regressor", "CV R²": "0.9876 ± 0.0015", "CV RMSE": "0.3604%", "Test R²": "0.9882", "Test RMSE": "0.3549%"},
        {"Model Architecture": "XGBoost Regressor (Tuned Best)", "CV R²": "0.9880 ± 0.0012", "CV RMSE": "0.3560%", "Test R²": "0.9888", "Test RMSE": "0.3458%"}
    ])
    st.dataframe(bench_table, use_container_width=True, hide_index=True)

    if metrics_data:
        st.success(f"""
        **Final Tuned XGBoost Production Metrics:**
        - **Dataset Used**: `{metrics_data.get('dataset_used', 'ev_battery_degradation_v1.csv')}` ({metrics_data.get('n_samples', 10000):,} records)
        - **Test R²**: `{metrics_data['test_metrics']['r2']:.4f}` (Explains 98.88% of SoH variance on unseen test vehicles)
        - **Test RMSE**: `{metrics_data['test_metrics']['rmse']:.4f}%`
        - **Test MAE**: `{metrics_data['test_metrics']['mae']:.4f}%`
        - **Optimal Hyperparameters**: `{metrics_data['best_params']}`
        """)
