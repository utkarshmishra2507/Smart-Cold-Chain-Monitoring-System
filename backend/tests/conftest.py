"""Test configuration.

Tests run against a real PostgreSQL database (``TEST_DATABASE_URL``). The schema is created
with the Alembic migrations, so migrations, constraints and triggers are exercised too.
Every test starts from truncated tables plus the bootstrap data (roles, permissions,
organisation, initial administrator).
"""

from __future__ import annotations

import os

os.environ.setdefault(
    "TEST_DATABASE_URL", "postgresql+psycopg://coldchain:testpass@127.0.0.1:5433/coldchain_test"
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-0123456789"
os.environ["MQTT_DEVICE_AUTH_MODE"] = "none"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["LOG_FORMAT"] = "text"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "Adm1n!Passw0rd#2026"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"
os.environ.pop("SIMULATOR_CONTROL_URL", None)
os.environ.pop("SMTP_HOST", None)

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.database.session import get_session_factory, reset_engine  # noqa: E402

ADMIN_PASSWORD = os.environ["INITIAL_ADMIN_PASSWORD"]
DEFAULT_PASSWORD = "Str0ng!Passw0rd-42"
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    get_settings.cache_clear()
    url = os.environ["DATABASE_URL"]
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    command.upgrade(cfg, "head")
    reset_engine()
    yield
    reset_engine()


def _truncate_all(db: Session) -> None:
    tables = db.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
    ).scalars().all()
    # session_replication_role=replica skips the append-only TRUNCATE triggers (test cleanup only).
    db.execute(text("SET session_replication_role = replica"))
    db.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    db.execute(text("SET session_replication_role = DEFAULT"))
    db.commit()


@pytest.fixture(autouse=True)
def _clean_database() -> Iterator[None]:
    from app.api.auth import ip_login_limiter, login_limiter
    from app.services import bootstrap, system_settings

    login_limiter.reset()
    ip_login_limiter.reset()
    system_settings.invalidate_cache()
    factory = get_session_factory()
    with factory() as db:
        _truncate_all(db)
        bootstrap.run(db, get_settings())
    yield


@pytest.fixture
def db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin_headers(client: TestClient) -> dict[str, str]:
    return login(client, "admin", ADMIN_PASSWORD)


@pytest.fixture
def make_user(client: TestClient, admin_headers: dict[str, str]):  # type: ignore[no-untyped-def]
    def factory(role: str, username: str | None = None, password: str = DEFAULT_PASSWORD) -> dict[str, str]:
        name = username or f"{role}_user"
        response = client.post(
            "/api/v1/users",
            headers=admin_headers,
            json={
                "username": name,
                "full_name": f"Test {role}",
                "role": role,
                "password": password,
                "must_change_password": False,
            },
        )
        assert response.status_code == 201, response.text
        return login(client, name, password)

    return factory
