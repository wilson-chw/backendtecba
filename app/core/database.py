from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_settings

settings = get_settings()

connect_args: dict[str, object] = {
    "connect_timeout": settings.db_connect_timeout,
    "application_name": "sgetecba-backend",
}
if settings.db_schema:
    connect_args["options"] = f"-c search_path={settings.db_schema},public"

engine = create_engine(
    settings.sqlalchemy_database_uri,
    pool_pre_ping=settings.db_pool_pre_ping,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout,
    pool_recycle=settings.db_pool_recycle,
    pool_use_lifo=True,
    connect_args=connect_args,
)


@event.listens_for(engine, "connect")
def _set_client_encoding(dbapi_connection, _connection_record) -> None:
    with dbapi_connection.cursor() as cursor:
        cursor.execute("SET client_encoding TO 'UTF8'")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
