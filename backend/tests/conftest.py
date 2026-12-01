import os
import tempfile
from pathlib import Path

# Configure before any app import. Tests drop and recreate every table, so they never read
# DATABASE_URL (which may point at real data); CI sets TEST_DATABASE_URL to a throwaway
# Postgres. Otherwise a temp SQLite file is used.
_tmp = tempfile.mkdtemp(prefix="ledgerline-test-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["QUEUE_BACKEND"] = "inline"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_DIR"] = f"{_tmp}/storage"
os.environ["EXTRACTOR"] = "heuristic"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

SAMPLES = Path(__file__).parent.parent / "eval" / "data" / "synthetic"


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def samples() -> Path:
    if not (SAMPLES / "docs").exists():
        from eval.generate_samples import generate

        generate(SAMPLES)
    return SAMPLES
