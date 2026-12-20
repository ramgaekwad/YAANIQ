# EV battery research (paused)

This folder contains the dashboard, training scripts, dataset, saved model, metrics, API and tests. The YAANIQ marketplace runs independently.

To resume research, run `cd ml_project` from the repository root. Keep this folder as your working directory for all ML commands so imports and data paths resolve correctly. Use a separate virtual environment and follow the [setup guide](docs/ML_AUDIT.md#optional-ml-setup).

- Run `python -m pytest tests` to check the battery API and benchmark.
- Run `python -m backend` for the local API with a temporary token and rebuilt model. See the [request example](docs/API_CONTRACTS.md).
- Run `python -m streamlit run app.py` after installing the dashboard dependencies.

Direct API startup requires a private `YAANIQ_API_TOKEN`. Set `YAANIQ_MODEL` to `saved` or `rebuild`. Training overwrites the saved pipeline and metrics. Use a separate checkout for experiments.
