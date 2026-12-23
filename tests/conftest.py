"""Temporary opt-in PostgreSQL storage for HTTP and browser checks."""

import os
from uuid import uuid4

import pytest


@pytest.fixture
def trial_repo(tmp_path):
    if not os.getenv("YAANIQ_TEST_PORT"):
        return None

    from backend.app.repo.market_repo import MarketRepo
    from backend.app.repo.postgres.runtime import prepare_trial

    port = int(os.environ["YAANIQ_TEST_PORT"])
    dsn = f"host=127.0.0.1 port={port} user=postgres dbname=yaaniq_test password=disposable-test-only"
    source = tmp_path / "trial.db"
    MarketRepo(source).init_schema()
    return prepare_trial(dsn, "trial_" + uuid4().hex, source)
