# ⚡ VoltGuard AI | EV Battery Health & RUL Intelligence

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Streamlit](https://img.shields.io/badge/App-Streamlit-FF4B4B.svg)](https://streamlit.io/)
[![XGBoost](https://img.shields.io/badge/Model-XGBoost-orange.svg)](https://xgboost.readthedocs.io/)
[![Scikit-Learn](https://img.shields.io/badge/Library-Scikit--Learn-F7931E.svg)](https://scikit-learn.org/)
[![SHAP](https://img.shields.io/badge/Explainability-SHAP-brightgreen.svg)](https://shap.readthedocs.io/)

## Run the local battery API

From the project root in PowerShell, use the prepared local environment.

```powershell
.\.venv\Scripts\python.exe -m backend
```

Open [interactive API docs](http://127.0.0.1:8000/docs), select **Authorize**, paste the temporary token printed in your terminal, and execute **POST /api/v1/battery/predict** with the example body. Check [model readiness](http://127.0.0.1:8000/health) if you receive a 503. Stop with Ctrl+C. The launcher uses a local in-memory rebuild and never writes the original pipeline.

For a new checkout, create a Python 3.13 virtual environment and install the API dependencies first.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pytest tests -q
```

The package list targets the saved model versions. See the [ML audit](docs/ML_AUDIT.md) for the offline environment used for testing. Running Uvicorn directly with `backend.main:app` defaults to the pinned saved artifact and requires a private `VOLTGUARD_API_TOKEN` environment variable. The launcher generates a fresh credential on every run. Keep this prototype on loopback.

## Platform development plan

The current code includes the Streamlit prototype and a local battery prediction API. The P2P charging platform is in planning. Start with the [project vision](docs/PROJECT_VISION.md) and [first sprint](docs/DEVELOPMENT_ROADMAP.md).

| Topic | Planning documents |
| --- | --- |
| Product and delivery | [Requirements](docs/SOFTWARE_REQUIREMENTS.md) · [Team responsibilities](docs/TEAM_RESPONSIBILITIES.md) |
| Engineering | [Architecture](docs/SYSTEM_ARCHITECTURE.md) · [Database](docs/DATABASE_DESIGN.md) · [API contracts](docs/API_CONTRACTS.md) |
| Evidence and review | [ML audit](docs/ML_AUDIT.md) · [Testing](docs/TESTING_STRATEGY.md) · [Risk register](docs/RISK_REGISTER.md) |

The dashboard uses XGBoost to estimate battery state of health (SoH) and a linear formula to project remaining useful life (RUL). The saved scores below describe SoH on a random holdout from the project dataset. Independent field validation is pending.

---

## 📌 Executive Summary & Key Results

- **Dataset**: `ev_battery_degradation_v1.csv` (**10,000 records** modeled on real-world vehicle profiles: Tesla Model 3, Ford Mustang Mach-E, Hyundai Ioniq 5, BYD Atto 3, and Wuling Air EV).
- **Best Model**: Tuned Gradient Boosted Trees (`XGBRegressor`) enclosed in a custom Scikit-Learn end-to-end pipeline.
- **Results on the 2,000-row test split**:
  - **$R^2$ Score**: **`0.9888`** (explains 98.88% of battery degradation variance)
  - **Root Mean Squared Error (RMSE)**: **`0.3458%`**
  - **Mean Absolute Error (MAE)**: **`0.2719%`**
- **Leakage precautions**: Target-derived attributes (`Battery_Status`) and vehicle identifiers (`Vehicle_ID`) are strictly excluded prior to fitting; transformers are calibrated exclusively on training splits.

---

## 📂 Project Architecture

```
Jatayu/
├── app.py                             # Interactive Streamlit dashboard (UI, gauges, prescriptive advisory)
├── train_and_evaluate.py              # End-to-end training, 5-fold CV, tuning & evaluation script
├── feature_engineering.py             # Custom Scikit-Learn transformer (BatteryFeatureEngineer)
├── EV_Battery_Health_Prediction.ipynb # Self-contained Jupyter Notebook for Phases 2–5
├── ev_battery_degradation_v1.csv      # Primary dataset (10,000 EV telemetry records)
├── ev_battery_pipeline.pkl            # Serialized end-to-end Scikit-Learn pipeline
├── eval_metrics.json                  # Model evaluation metrics & optimal hyperparameters
├── requirements.txt                   # Environment dependencies
├── README.md                          # Comprehensive project documentation & guide
│
├── Visual Diagnostic Artifacts:
│   ├── eda_distributions.png          # Histograms & KDE of raw telemetry features
│   ├── eda_boxplots.png               # Boxplots for anomaly and outlier inspection
│   ├── eda_correlation.png            # Pearson correlation heatmap of telemetry features
│   ├── eda_bivariate_degradation.png  # SoH and Impedance fade by chemistry (NMC vs. LFP)
│   ├── eval_actual_vs_predicted.png   # 45° parity scatter plot on unseen test set
│   ├── eval_residuals.png             # Residuals vs. Predicted homoscedasticity plot
│   ├── eval_shap_summary.png          # SHAP beeswarm plot of degradation drivers
│   └── eval_feature_importance.png    # Native feature importance ranking
```

---

## 🔬 End-to-End Methodology (Phases 1 to 6)

### Phase 1 & 2: Telemetry Ingestion & Exploratory Data Analysis (EDA)
- **Physical Anomaly Checks**: Validates that all signals conform to electrochemical physical bounds:
  - Resistance $\ge 0$ (0 anomalies found)
  - Operating Temperature between $-40^\circ\text{C}$ and $100^\circ\text{C}$ (0 anomalies found)
  - Cycles $\ge 0$ and $\text{SoH} \in [0, 100]\%$ (0 anomalies found)
  - Missing values: None.
- **Strict Isolation Train/Test Split (80/20)**:
  - 8,000 training vehicles and 2,000 unseen testing vehicles.
  - Guarantees strict data isolation before computing scaling parameters.
- **Transformations**:
  - `RobustScaler`: Applied to numerical telemetry to dampen extreme thermal or resistance spikes.
  - `OneHotEncoder(drop='first')`: Encodes categorical features (`Car_Model`, `Battery_Type`, `Driving_Style`).

### Phase 3: Domain-Specific Electrochemical Feature Engineering
Implemented in `BatteryFeatureEngineer` ([feature_engineering.py](feature_engineering.py)):
1. **Thermal & Fast-Charge Interaction Index**:
   $$\text{Stress}_{\text{thermal}} = \text{Avg\_Temperature\_C} \times \text{Fast\_Charge\_Ratio}$$
   *Electrochemical Rationale*: Fast charging at high ambient heat exponentially accelerates Solid Electrolyte Interphase (SEI) growth and electrolyte dry-out.
2. **Cumulative Energy Throughput**:
   $$\text{Work}_{\text{discharge}} = \text{Total\_Charging\_Cycles} \times \text{Avg\_Discharge\_Rate\_C}$$
   *Electrochemical Rationale*: High-rate discharges induce mechanical stress, cathode micro-cracking, and active material loss.
3. **Internal Resistance Growth Ratio & Delta**:
   $$\text{Resistance\_Ratio} = \frac{R}{R_0}, \quad \text{Resistance\_Delta} = R - R_0 \quad (R_0 = 0.020\,\Omega)$$
   *Electrochemical Rationale*: Cell impedance rises monotonically as active lithium ions become trapped in the SEI layer.
4. **Usage Intensity Ratio**:
   $$\text{Cycles\_Per\_Month} = \frac{\text{Total\_Charging\_Cycles}}{\text{Vehicle\_Age\_Months}}$$

### Phase 4: Model Exploration, 5-Fold Cross-Validation & Tuning
All candidates were cross-validated on the 8,000 training vehicles:

| Model Architecture | 5-Fold CV $R^2$ | 5-Fold CV RMSE | Test $R^2$ | Test RMSE | Test MAE |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Ridge Regression (Baseline)** | $0.9851 \pm 0.0008$ | $0.3960\%$ | $0.9840$ | $0.4119\%$ | $0.3094\%$ |
| **ElasticNet (Baseline)** | $0.9790 \pm 0.0015$ | $0.4709\%$ | $0.9777$ | $0.4864\%$ | $0.3502\%$ |
| **Random Forest Regressor** | $0.9877 \pm 0.0012$ | $0.3595\%$ | $0.9865$ | $0.3782\%$ | $0.2910\%$ |
| **LightGBM Regressor** | $0.9876 \pm 0.0015$ | $0.3604\%$ | $0.9882$ | $0.3549\%$ | $0.2740\%$ |
| **XGBoost Regressor (Tuned)** | **$0.9880 \pm 0.0012$** | **$0.3560\%$** | **$0.9888$** | **$0.3458\%$** | **$0.2719\%$** |

- **Hyperparameter Optimization (`GridSearchCV`)**:
  - `learning_rate`: `0.1`
  - `max_depth`: `3`
  - `n_estimators`: `200`
  - `subsample`: `0.8`

### Phase 5: Diagnostic Verification & Explainability
- **Parity Alignment**: Predicted vs. Actual values tightly hug the ideal $45^\circ$ diagonal ($y = x$).
- **Residual Randomness**: Errors are evenly distributed around zero across the entire SoH span with no heteroscedastic fan-out.
- **SHAP (SHapley Additive exPlanations)**: Tree SHAP reveals that **Internal Resistance Growth** and **Total Cycles** are the strongest primary drivers of capacity fade, followed by thermal/fast-charge compounding stress and chemistry type (NMC degrades faster than LFP under elevated thermal cycles).

### Phase 6: Interactive Dashboard & Prescriptive Advisory (`app.py`)
- **Live Inference**: Real-time evaluation of SoH (%) and Remaining Useful Life (RUL) until 80% End-of-Life threshold.
- **Dynamic Advisory Engine**:
  - **Thermal Alert**: Flags temperatures $>35^\circ\text{C}$ and advises pack precooling.
  - **Lithium Plating Hazard**: Warns if fast charging ratio exceeds $50\%$ and calculates estimated recoverable cycles.
  - **C-Rate / Driving Style Alert**: Detects aggressive driving patterns causing mechanical fatigue.
  - **"What-If" Lifespan Optimizer**: Allows users to simulate charging habit changes and quantify cycle lifespan gains.

---

## 📸 Visual Diagnostics & Interpretability

| 45° Model Parity ($R^2 = 0.9888$) | Residual Homoscedasticity |
| :---: | :---: |
| ![Parity Plot](eval_actual_vs_predicted.png) | ![Residual Plot](eval_residuals.png) |

| SHAP Electrochemical Impact | Feature Importance Ranking |
| :---: | :---: |
| ![SHAP Summary](eval_shap_summary.png) | ![Feature Importance](eval_feature_importance.png) |

---

## 🚀 Quickstart Guide

### 1. Clone & Set Up Virtual Environment
```bash
git clone https://github.com/<your-username>/VoltGuard-AI.git
cd VoltGuard-AI
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

> **Note for macOS Users**: XGBoost and LightGBM require OpenMP runtime. If not already installed, run:
> ```bash
> brew install libomp
> ```

### 2. Run Model Training & Evaluation Pipeline
To execute the end-to-end pipeline, perform cross-validation, hyperparameter tuning, generate all diagnostic plots, and serialize the model:
```bash
python3 train_and_evaluate.py
```

### 3. Launch the Interactive Streamlit Dashboard
```bash
streamlit run app.py
```
Open your browser at `http://localhost:8501` to access the live dashboard.

### 4. Run the Jupyter Notebook
```bash
jupyter notebook EV_Battery_Health_Prediction.ipynb
```

---

## 📊 Telemetry Data Schema (`ev_battery_degradation_v1.csv`)

| Column Name | Type | Unit / Description |
| :--- | :--- | :--- |
| `Vehicle_ID` | `str` | Unique vehicle hex identifier (isolated from training) |
| `Car_Model` | `str` | Vehicle model (Tesla Model 3, Ford Mustang Mach-E, etc.) |
| `Battery_Type` | `str` | Chemistry type (`NMC` or `LFP`) |
| `Battery_Capacity_kWh` | `float` | Installed pack capacity (26.0 kWh to 88.0 kWh) |
| `Vehicle_Age_Months` | `int` | Vehicle operational age (1 to 96 months) |
| `Total_Charging_Cycles` | `int` | Equivalent full charge/discharge cycles (4 to 1436 cycles) |
| `Avg_Temperature_C` | `float` | Mean battery pack operating temperature ($^\circ\text{C}$) |
| `Fast_Charge_Ratio` | `float` | Ratio of DC fast charging sessions ($0.0$ to $1.0$) |
| `Avg_Discharge_Rate_C` | `float` | Average discharge rate ($0.5\text{C}$ to $2.5\text{C}$) |
| `Driving_Style` | `str` | Driving profile (`Conservative`, `Moderate`, `Aggressive`) |
| `Internal_Resistance_Ohm`| `float` | Cell pack electrochemical impedance ($\Omega$) |
| `SoH_Percent` | `float` | **Target**: Measured State of Health ($73.7\%$ to $100.0\%$) |
| `Battery_Status` | `str` | Operational label (`Healthy` vs `Replace Required`) |

---

## 🛡️ Best Practices & Degradation Advisory Rules

1. **Thermal Window (15°C – 30°C)**: Maintain cells within the optimal electrochemical stability range. Exposure above $35^\circ\text{C}$ exponentially increases SEI decomposition rate.
2. **Fast-Charging Frequency (< 25%)**: Prioritize Level 2 AC charging over DC fast charging to prevent lithium plating and micro-dendrite growth.
3. **Shallow Cycling (20% – 80% SoC)**: Avoid prolonged rests at 100% state of charge or deep discharge below 15% to mitigate electrode crystal lattice expansion stress.
4. **Impedance Watchdog ($R/R_0 < 1.35$)**: Monitor internal resistance relative to the nominal baseline ($0.020\,\Omega$). An increase exceeding 35% signals irreversible active material degradation.

---

## 📄 License
This project is licensed under the MIT License.
