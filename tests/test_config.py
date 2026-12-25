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


def test_settings_realtime_and_pool_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    for name in (
        "REALTIME_MODE",
        "REALTIME_EVENT_STORE",
        "CORS_ORIGIN_REGEX",
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "DB_POOL_TIMEOUT",
        "DB_POOL_RECYCLE",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.realtime_mode == "polling"
    assert settings.realtime_event_store == "db"
    assert settings.realtime_allow_query_token is False
    assert settings.cors_origin_regex == ""
    assert settings.db_pool_size == 2
    assert settings.db_max_overflow == 2
    assert settings.db_pool_timeout == 10
    assert settings.db_pool_recycle == 1800


def test_settings_reject_invalid_realtime_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    monkeypatch.setenv("REALTIME_MODE", "websocket")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_settings_accept_sse_and_disabled_realtime_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    for mode in ("sse", "disabled"):
        monkeypatch.setenv("REALTIME_MODE", mode.upper())
        settings = Settings(_env_file=None)
        assert settings.realtime_mode == mode


def test_settings_reject_invalid_realtime_event_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    monkeypatch.setenv("REALTIME_EVENT_STORE", "redis")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_settings_encode_special_characters_in_database_password(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.engine import make_url

    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-secret-with-32-bytes-minimum")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    password = "P@ss:w/rd#? %+&=~"
    user = "us@er name"
    monkeypatch.setenv("DB_USER", user)
    monkeypatch.setenv("DB_PASSWORD", password)
    monkeypatch.setenv("DB_HOST", "db.example.test")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "SGE_TECBA")

    settings = Settings(_env_file=None)
    uri = settings.sqlalchemy_database_uri

    assert "%40" in uri and "%2F" in uri and "%23" in uri and "%25" in uri and "%2B" in uri
    assert password not in uri
    parsed = make_url(uri)
    assert parsed.username == user
    assert parsed.password == password
    assert parsed.host == "db.example.test"
    assert parsed.database == "SGE_TECBA"
