# Battery model audit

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

## Findings and actions

| Finding | Consequence | Next experiment or change |
| --- | --- | --- |
| One row per vehicle | No observed within-vehicle aging trajectory | Collect consented longitudinal measurements with independent labels before validating remaining life. |
| Several benchmark models evaluated on the same test set | Model decisions could be influenced by test performance | Select on training folds, then evaluate once on a fresh locked cohort. |
| Unknown categories ignored with first category dropped | Unseen models can encode like the reference model | Check support before inference. Run leave-one-model-out evaluation offline. |
| Dashboard suggests resistance from cycles, temperature and style | Suggested values may be mistaken for measurements | Record source and test a separate reduced-input model. |
| Resistance units inferred from batch median, with a shared nominal baseline | Unit mix-ups and vehicle differences can distort features | Require ohms at the boundary, test batch invariance and review baselines per vehicle. |
| Dashboard projects linearly to 80% SoH and includes a fixed 25% recovered-cycle scenario | Remaining-life and improvement figures lack independent validation | Keep both out of the initial public contract. |
| Alternate CSV has different columns and units | Retraining may silently change the serving schema | Require explicit dataset choice and a schema fingerprint for each release. |

The transformer drops vehicle ID, battery status and target fields. This alone cannot establish how labels were constructed or whether any inputs derive from them.

## Experiments before expanding coverage

1. Verify artifact origin before loading. Pin package versions, record a reproducible environment and compare direct pipeline output with the API on frozen inputs.
2. Compare a per-model median baseline, the full model and a reduced-input model on identical splits. Use only fields available at prediction time. Odometer is absent from the primary CSV.
3. Report sample counts, MAE, signed bias, 95th percentile absolute error and abstention rate by model and chemistry. Examine errors around the dashboard's 80% reference.
4. Agree on acceptable error and coverage before viewing the locked cohort. Record dataset version, split IDs, decision and reviewer. Keep the unavailable response until a fallback passes.
5. For future repeated observations, separate vehicles across evaluation groups and test on later observations. Never use past model outputs as independent health labels.
