# Battery model audit

[Marketplace overview](../README.md) · [Roadmap](DEVELOPMENT_ROADMAP.md) · [API sample](API_CONTRACTS.md#battery-research)

**Paused research, outside Phases 1–5.** No model result affects discovery, booking, pricing or completion. Use the marketplace instructions in the README for normal development.

**Baseline aaf3b6b · Static review and CSV counts · 15 December 2026**

[Training code](../train_and_evaluate.py) · [Transformer](../feature_engineering.py) · [Dashboard](../app.py) · [Saved metrics](../eval_metrics.json)

## Local API verification

The working artifact matched the committed SHA-256. A load attempt using scikit-learn 1.6.1 failed in XGBoost deserialization. The artifact records scikit-learn 1.9.0 and XGBoost 3.4.1. Exact-version loading remains unverified. The API checks the digest and versions before loading the saved artifact.

The explicit development rebuild used Python 3.13.15, scikit-learn 1.6.1, XGBoost 3.4.1, pandas 3.1.2, NumPy 2.5.5, SciPy 1.18.1 and joblib 1.4.2. It reproduced the feature names and reached holdout MAE 0.272249 versus 0.271924 saved. A 0.001 percentage point tolerance checks aggregate regression only. Individual predictions may differ. A live local HTTP request with the documented BYD fixture returned 94.91703% SoH.

## Evidence available at baseline

The primary CSV has 10,000 rows and 10,000 distinct vehicle IDs. Each model is paired with one chemistry and capacity. These combinations describe this file only. Source provenance, label generation and permission for reuse still need documentation.

| Model | Chemistry | kWh | Rows |
| --- | --- | ---: | ---: |
| BYD Atto 3 | LFP | 60 | 2,032 |
| Ford Mustang Mach-E | NMC | 88 | 2,009 |
| Hyundai Ioniq 5 | NMC | 72.6 | 2,003 |
| Tesla Model 3 | NMC | 75 | 2,008 |
| Wuling Air EV | LFP | 26 | 1,948 |

The saved XGBoost run reports test R² 0.9888, RMSE 0.3458 and MAE 0.2719 percentage points for SoH. The code uses a random 80/20 split with seed 42 and five shuffled folds within training. These values were read from the repository. Training and inference have not been rerun for this audit.

Local SHA-256 fingerprints for reproduction, subject to CSV line-ending differences across checkouts.

- Primary CSV `CEE6F2C7FF316CCE00E841E322D3F2775CA21481EA35D37E1AC79BD0C301FDFE`
- Pipeline `59BCA5013CDD09B04019ED8602240990806C28FE2644F43904823B60A4D7F38F`

## Paired comparison on 15 December 2026

Run [benchmark.py](../benchmark.py) from the repository root. The run used the local rebuild versions above. All candidates share the 8,000 training rows, five shuffled folds and 2,000 holdout rows (seed 42). Each fold fits its own preprocessing. XGBoost settings come from the existing tuning run. This is a descriptive comparison on reused data.

| Inputs | Model | Mean CV R² | Fold SD | Holdout R² | MAE in SoH points |
| --- | --- | ---: | ---: | ---: | ---: |
| Full | Ridge | 0.985122 | 0.000849 | 0.984042 | 0.309373 |
| Full | XGBoost | 0.988024 | 0.001033 | 0.988550 | 0.272249 |
| Full | Random Forest | 0.987744 | 0.001220 | 0.986588 | 0.290746 |
| Without resistance | Ridge | 0.892020 | 0.007749 | 0.886951 | 0.772767 |
| Without resistance | XGBoost | 0.971001 | 0.001524 | 0.969053 | 0.440979 |
| Without resistance | Random Forest | 0.959426 | 0.002437 | 0.958654 | 0.479721 |
| Resistance only | Ridge | 0.944496 | 0.003120 | 0.945310 | 0.551232 |
| Resistance only | XGBoost | 0.944925 | 0.003432 | 0.947178 | 0.550103 |
| Profile only | Ridge | 0.620336 | 0.017711 | 0.621774 | 1.477278 |
| Profile only | XGBoost | 0.637117 | 0.019215 | 0.631260 | 1.416369 |

Full-input XGBoost exceeded Random Forest in three of five paired folds. The mean difference was 0.000280 R². Fold SD describes variability and does not test significance. The historical LightGBM CV mean of 0.9876 and test R² of 0.9882 were previously hardcoded in the dashboard. LightGBM was unavailable for this run.

Resistance and SoH have training Pearson correlation −0.9719. Removing resistance before feature engineering also removes its ratio and delta. Profile only uses vehicle model, age and driving style. The no-resistance model still requires cycles, discharge rate, temperature and fast-charge ratio. None of these experiments establishes device availability, label independence or synthetic origin. Verify signal definitions and source records before deploying a reduced-input model.

## Findings and actions

| Finding | Consequence | Next experiment or change |
| --- | --- | --- |
| One row per vehicle | No observed within-vehicle aging trajectory | Collect consented longitudinal measurements with independent labels before validating remaining life. |
| Several benchmark models evaluated on the same test set | Model decisions could be influenced by test performance | Select on training folds, then evaluate once on a fresh locked cohort. |
| Unknown categories ignored with first category dropped | Unseen models can encode like the reference model | Check support before inference. Run leave-one-model-out evaluation offline. |
| Dashboard previously inferred resistance from other inputs | Suggested values could be mistaken for measurements | Blank by default now. Validate reduced-input models independently. |
| Resistance units inferred from batch median, with a shared nominal baseline | Unit mix-ups and vehicle differences can distort features | Require ohms at the boundary, test batch invariance and review baselines per vehicle. |
| Dashboard projects linearly to 80% SoH | Remaining life lacks longitudinal validation | Removed fixed recovery claims. Keep projections out of the API. |
| Alternate CSV has different columns and units | Retraining may silently change the serving schema | Require explicit dataset choice and a schema fingerprint for each release. |

The transformer drops vehicle ID, battery status and target fields. This alone cannot establish how labels were constructed or whether any inputs derive from them.

## Experiments before expanding coverage

1. Verify artifact origin before loading. Pin package versions, record a reproducible environment and compare direct pipeline output with the API on frozen inputs.
2. Compare a per-model median baseline, the full model and a reduced-input model on identical splits. Use only fields available at prediction time. Odometer is absent from the primary CSV.
3. Report sample counts, MAE, signed bias, 95th percentile absolute error and abstention rate by model and chemistry. Examine errors around the dashboard's 80% reference.
4. Agree on acceptable error and coverage before viewing the locked cohort. Record dataset version, split IDs, decision and reviewer. Keep the unavailable response until a fallback passes.
5. For future repeated observations, separate vehicles across evaluation groups and test on later observations. Never use past model outputs as independent health labels.

## Research setup from the repository root

A local prototype for estimating EV battery state of health (SoH). The FastAPI endpoint and Streamlit dashboard use XGBoost. The dashboard also projects remaining cycles by extrapolating linearly to an assumed 80% threshold. Independent field validation is pending.

### Optional ML setup

Use Python 3.13 from the repository root. In Windows PowerShell, run the first two commands only for a fresh checkout. If a working virtual environment exists, start with the tests.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m backend
```

On macOS or Linux, use `python3.13` for environment creation and `.venv/bin/python` for subsequent commands.

Open [Swagger](http://127.0.0.1:8000/docs). Choose **Authorize** and paste just the temporary token printed by the current process. Execute **POST /api/v1/battery/predict** with the example body. Restarting the server changes the token. [Health](http://127.0.0.1:8000/health) reports model readiness without testing authentication. Keep the server on loopback. Stop it with Ctrl+C.

### Optional dashboard and analysis

In the same environment, install the extra packages for Streamlit, plotting and training. The benchmark runs with just the backend dependencies and adds LightGBM if installed.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe benchmark.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The [dashboard](http://localhost:8501) starts with resistance blank. A documented resistance value in ohms is required for an estimate. Preset sliders are examples. The application has no vehicle or BMS connection. Do not guess a reading. For a software demonstration, use the [BYD example](API_CONTRACTS.md#battery-research).

## Model selection and limitations

The primary CSV contains 10,000 distinct vehicle IDs across five model profiles. Its provenance and label-generation method remain unverified. High scores on a random split cannot establish accuracy on a new fleet or prove that the data are synthetic.

| XGBoost inputs | Holdout R² | Mean absolute error in SoH percentage points |
| --- | ---: | ---: |
| All ten inputs | 0.9886 | 0.2722 |
| All except resistance and its derivatives | 0.9691 | 0.4410 |
| Model, age and driving style only | 0.6313 | 1.4164 |

These are local [benchmark](../benchmark.py) results, separate from the [saved run](../eval_metrics.json). Ridge scored 0.9840 and Random Forest scored 0.9866 on the same full-input holdout. XGBoost is the selected prototype model. The [ML audit](ML_AUDIT.md) explains fold variation and why reduced-input models remain experimental.

### Model loading

- **Local rebuild** is the default for the launcher and dashboard. It uses the original split and selected hyperparameters, checks the feature names and compares holdout MAE with the reference within 0.001 percentage points. It leaves the pickle untouched. This check cannot establish identical predictions.
- **Saved artifact** is the default for direct Uvicorn imports of `backend.main:app`. Set a private `VOLTGUARD_API_TOKEN` for that path. The loader checks SHA-256 and requires scikit-learn 1.9.0 and XGBoost 3.4.1 before deserialization. Exact-version loading remains unverified. Never load untrusted pickle files.
- On a 503, check the startup log, package versions and artifact digest. The backend dependency file targets saved mode. The [audit](ML_AUDIT.md) records the versions actually tested offline. A fresh installation has not been verified.

## Research files

| Path | Purpose |
| --- | --- |
| [backend/](../backend/) | API, local launcher, model loader and runtime dependencies |
| [docs/]() | Product plan, contracts, audit and risk register |
| [tests/](../tests/) | API and model checks |
| [app.py](../app.py) | Streamlit dashboard |
| [feature_engineering.py](../feature_engineering.py) | Thermal and discharge interactions, resistance features and cycles per month |
| [benchmark.py](../benchmark.py) | Paired cross-validation and input comparisons without overwriting artifacts |
| [train_and_evaluate.py](../train_and_evaluate.py) | Training, tuning, plots and serialization |
| [Notebook](../EV_Battery_Health_Prediction.ipynb) | Exploratory analysis and training |
| [Primary CSV](../ev_battery_degradation_v1.csv) | Input rows and SoH labels |
| [Saved metrics](../eval_metrics.json) and `ev_battery_pipeline.pkl` | Historical evaluation and pipeline |

Run `train_and_evaluate.py` in a separate checkout for experiments. It overwrites the pipeline, metrics and plots. A new artifact requires review before changing the pinned digest.

### Diagnostic plots

[Prediction parity](../eval_actual_vs_predicted.png) · [Residuals](../eval_residuals.png) · [SHAP summary](../eval_shap_summary.png) · [Feature importance](../eval_feature_importance.png)
