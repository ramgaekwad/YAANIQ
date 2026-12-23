"""Temporary opt-in PostgreSQL storage for HTTP and browser checks."""

import os

import pytest


@pytest.fixture
def trial_repo(tmp_path):
    if not os.getenv("YAANIQ_TEST_PORT"):
        return None

    from backend.app.repo.postgres.demo import new_trial

    return new_trial(tmp_path)
