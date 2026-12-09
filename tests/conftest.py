import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="vowtest")
# The tests make their own SQLite file. Production runs on Postgres, which is stricter (GROUP BY, LIKE, types), so before a
# release run them once more against an EMPTY Postgres database: TEST_DATABASE_URL=postgresql://... python -m pytest -q
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db", UPLOAD_DIR=f"{_tmp}/uploads", SECRET_KEY="test-secret",
                  WEBHOOK_TOKEN="hook-token", SETUP_TOKEN="", SEED_DEMO="", WHATSAPP_PROVIDER="", VOW_ENV="test", JOBS_DISABLED="1")
for key in ("RAILWAY_ENVIRONMENT", "RAILWAY_ENVIRONMENT_NAME", "ANTHROPIC_API_KEY"):
    os.environ.pop(key, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    from app.db import SessionLocal
    with SessionLocal() as s:
        yield s
