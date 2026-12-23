"""Loopback demo for the disposable Phase 3 Compose service."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ...factory import create_market_app
from ..market_repo import MarketRepo
from .runtime import prepare_trial


def new_trial(directory: Path):
    port = int(os.environ["YAANIQ_TEST_PORT"])
    dsn = f"host=127.0.0.1 port={port} user=postgres dbname=yaaniq_test password=disposable-test-only"
    source = directory / "trial.db"
    if source.exists():
        raise FileExistsError("Use an empty test directory for generated data.")
    MarketRepo(source).init_schema()
    return prepare_trial(dsn, "trial_" + uuid4().hex, source)


def create_demo():
    with TemporaryDirectory() as directory:
        repo = new_trial(Path(directory))
    return create_market_app(
        repo=repo, demo_arrivals=os.getenv("YAANIQ_DEMO_GATES") == "1"
    )
