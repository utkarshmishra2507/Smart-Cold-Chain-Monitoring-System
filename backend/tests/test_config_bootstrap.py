"""Configuration safety: placeholder secrets are refused, errors never echo secret values, and the
bootstrap administrator must change its password at first sign-in in production."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core import config
from app.core.config import ConfigurationError, get_settings
from app.models.user import User
from app.services import bootstrap

BASE_ENV = {
    "DATABASE_URL": "postgresql+psycopg://coldchain:Db-Secret-Value-77@db:5432/coldchain",
    "JWT_SECRET": "a-perfectly-random-signing-key-0123456789abcdef",
    "MQTT_INGESTOR_PASSWORD": "Ingestor-Secret-Value-55",
}


@pytest.fixture
def isolated_settings(monkeypatch):  # type: ignore[no-untyped-def]
    """Build settings from a controlled environment; restore the cached test settings afterwards."""

    def build(**overrides: str):  # type: ignore[no-untyped-def]
        for key, value in {**BASE_ENV, **overrides}.items():
            monkeypatch.setenv(key, value)
        monkeypatch.setitem(config.Settings.model_config, "env_file", None)
        get_settings.cache_clear()
        return get_settings()

    yield build
    monkeypatch.undo()
    get_settings.cache_clear()
    get_settings()


def test_placeholder_secrets_from_env_example_are_refused(isolated_settings) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigurationError) as exc:
        isolated_settings(JWT_SECRET="change-me-at-least-32-random-characters-long",
                          INITIAL_ADMIN_PASSWORD="change-me-Admin-Password-1!")
    message = str(exc.value)
    assert "JWT_SECRET" in message and "INITIAL_ADMIN_PASSWORD" in message and "init-env.sh" in message
    # No secret value (placeholder or real) is echoed, and the pydantic error is not chained.
    for secret in ("change-me-at-least", "Admin-Password", "Db-Secret-Value-77", "Ingestor-Secret-Value-55"):
        assert secret not in message
    assert exc.value.__suppress_context__


def test_invalid_secret_error_does_not_echo_the_value(isolated_settings) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigurationError) as exc:
        isolated_settings(JWT_SECRET="tooShortSecretXYZ")
    assert "JWT_SECRET" in str(exc.value) and "tooShortSecretXYZ" not in str(exc.value)


def test_real_secrets_are_accepted(isolated_settings) -> None:  # type: ignore[no-untyped-def]
    settings = isolated_settings()
    assert settings.jwt_secret == BASE_ENV["JWT_SECRET"]


def test_bootstrap_admin_keeps_password_outside_production(client) -> None:  # type: ignore[no-untyped-def]
    import os

    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": os.environ["INITIAL_ADMIN_PASSWORD"]})
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is False


def test_bootstrap_admin_must_change_password_in_production(db) -> None:  # type: ignore[no-untyped-def]
    for user in db.execute(select(User)).scalars():
        user.is_active = False
    db.commit()
    settings = get_settings().model_copy(update={"environment": "production", "initial_admin_username": "prod_admin"})
    admin = bootstrap.ensure_initial_admin(db, settings)
    assert admin is not None and admin.username == "prod_admin" and admin.must_change_password is True
    # Idempotent: with an active administrator present nothing else is created.
    assert bootstrap.ensure_initial_admin(db, settings) is None
