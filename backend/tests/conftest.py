import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="credexis-test-")
# Set CREDEXIS_TEST_DATABASE_URL to an EMPTY PostgreSQL database to run the suite on pgvector.
os.environ.update({
    "CREDEXIS_DATABASE_URL": os.environ.get("CREDEXIS_TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db",
    "CREDEXIS_STORAGE_DIR": f"{_tmp}/storage",
    "CREDEXIS_TASK_MODE": "sync",
    "CREDEXIS_SEED_DEMO_DATA": "true",
    "CREDEXIS_ANTHROPIC_API_KEY": "",
    "CREDEXIS_LOG_LEVEL": "WARNING",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PASSWORD = "Demo@2026"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def tokens(client):
    out = {}
    for key, email, pw in [("admin", "admin@credexis.local", "ChangeMe!2026"), ("hoc", "hoc@credexis.local", PASSWORD),
                           ("analyst", "analyst@credexis.local", PASSWORD), ("cco", "cco@credexis.local", PASSWORD),
                           ("rm", "rm@credexis.local", PASSWORD), ("qc", "qc@credexis.local", PASSWORD),
                           ("ops", "ops@credexis.local", PASSWORD), ("sales", "sales@credexis.local", PASSWORD)]:
        r = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 200, r.text
        out[key] = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return out
