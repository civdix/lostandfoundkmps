import os
import re
from pathlib import Path
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure test isolation before importing app
_tmp_dir = tempfile.mkdtemp(prefix="kmgs_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp_dir) / 'bootstrap.db'}"
os.environ["UPLOAD_DIR"] = str(Path(_tmp_dir) / "uploads")
os.environ["COOKIE_SECURE"] = "false"

from app.core.database import Base, get_db  # noqa: E402
from app.core.rate_limit import auth_rate_limiter  # noqa: E402
from app.main import create_app  # noqa: E402
from app.seed import seed_database  # noqa: E402


@pytest.fixture()
def db_session(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'test_kmgs.db'}"
    engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    db = TestingSessionLocal()
    seed_database(db)
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(db_session):
    auth_rate_limiter.reset()
    app = create_app()

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c


def extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token input not found in HTML response"
    return match.group(1)


def login_client(client: TestClient, identifier: str, password: str = "DemoPassword123!") -> None:
    page = client.get("/login")
    assert page.status_code == 200
    csrf = extract_csrf(page.text)
    resp = client.post(
        "/login",
        data={"identifier": identifier, "password": password, "csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code == 303
