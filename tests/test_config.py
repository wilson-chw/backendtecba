import pytest

from app.core.config import Settings


def test_settings_reject_placeholder_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "cambiar_esto_por_una_clave_segura")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_settings_accept_explicit_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    settings = Settings(_env_file=None)
    assert settings.jwt_secret_key == "local-test-secret-with-32-bytes-minimum"


def test_settings_default_cors_origins_include_static_spa_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings = Settings(_env_file=None)
    assert "http://127.0.0.1:4173" in settings.cors_origins_list
    assert "http://localhost:4173" in settings.cors_origins_list
