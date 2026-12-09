"""Test configuration: every test session uses its own temporary database.

Environment variables are set here, before any test module imports the app.
All data used in tests is fictional.
"""
import os
import pathlib
import tempfile

_TMP = pathlib.Path(tempfile.mkdtemp(prefix="trikal-test-"))
os.environ["APP_ENV"] = "test"
os.environ["TRIKAL_DB"] = str(_TMP / "session.sqlite3")
os.environ.pop("TRIKAL_API_TOKEN", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from apps.api.main import create_app  # noqa: E402
from core.config import Settings  # noqa: E402


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(app_env="test", db_path=tmp_path / "trikal.sqlite3")


@pytest.fixture()
def client(settings) -> TestClient:
    """A client bound to a fresh, empty database."""
    return TestClient(create_app(settings))
