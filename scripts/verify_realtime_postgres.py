"""Verificacion de integracion del almacen PostgreSQL de tiempo real.

Crea una base de datos temporal y roles de prueba en una instancia PostgreSQL
LOCAL, aplica el script SQL dos veces, ejecuta las pruebas del almacen y elimina
la base/roles temporales al finalizar.

Uso:
    SGETECBA_TEST_PG_ADMIN_URL="postgresql://postgres:***@127.0.0.1:5433/postgres" \
        python scripts/verify_realtime_postgres.py

La URL debe apuntar a una instancia local (127.0.0.1/localhost) y tener permisos
para crear bases de datos y roles. No usar en produccion.
"""

from __future__ import annotations

import os
import re
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql as psql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = BACKEND_ROOT / "sql" / "20261225_create_realtime_eventos.sql"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
TEST_SCHEMA = "sgetecba"


def _sql_statements(text_content: str) -> list[str]:
    cleaned_lines = [line for line in text_content.splitlines() if not line.strip().startswith("--")]
    cleaned = "\n".join(cleaned_lines)
    return [statement.strip() for statement in cleaned.split(";") if statement.strip()]


def _connect(host: str, port: int, dbname: str, user: str, password: str, autocommit: bool = False):
    return psycopg.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        password=password,
        connect_timeout=5,
        autocommit=autocommit,
    )


def main() -> int:
    admin_url_raw = os.environ.get("SGETECBA_TEST_PG_ADMIN_URL", "").strip()
    if not admin_url_raw:
        print("ERROR: defina SGETECBA_TEST_PG_ADMIN_URL apuntando a un PostgreSQL local de pruebas.")
        return 2
    admin_url = make_url(admin_url_raw)
    host = admin_url.host or "127.0.0.1"
    port = int(admin_url.port or 5432)
    admin_user = admin_url.username or "postgres"
    admin_password = admin_url.password or ""
    admin_db = admin_url.database or "postgres"
    if host not in ALLOWED_LOCAL_HOSTS:
        print(f"ERROR: solo se permite un servidor local de pruebas; host recibido: {host}")
        return 2

    suffix = f"{os.getpid()}_{int(time.time())}"
    test_db = f"sgetecba_rt_test_{suffix}"
    owner_role = f"sge_rt_owner_{suffix}"
    app_role = f"sge_rt_app_{suffix}"
    ro_role = f"sge_rt_ro_{suffix}"
    # Passwords efimeros generados por ejecucion (solo roles temporales de prueba local).
    owner_pw = f"Own@{secrets.token_hex(6)}:/#%+ &="
    app_pw = f"App@{secrets.token_hex(6)}:/#%+ &="
    ro_pw = f"Ro@{secrets.token_hex(6)}:/#%+ &="

    results: list[str] = []
    created_db = False
    created_roles: list[str] = []

    def record(message: str) -> None:
        results.append(message)
        print(f"OK  {message}")

    admin_conn = psycopg.connect(
        host=host,
        port=port,
        dbname=admin_db,
        user=admin_user,
        password=admin_password,
        connect_timeout=5,
        autocommit=True,
    )
    try:
        with admin_conn.cursor() as cur:
            cur.execute("SELECT version()")
            server_version = cur.fetchone()[0]
        record(f"PostgreSQL de pruebas disponible: {server_version.split(',')[0]}")

        with admin_conn.cursor() as cur:
            cur.execute(psql.SQL("CREATE DATABASE {}").format(psql.Identifier(test_db)))
            created_db = True
            for role_name, role_pw in ((owner_role, owner_pw), (app_role, app_pw), (ro_role, ro_pw)):
                cur.execute(
                    psql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        psql.Identifier(role_name),
                        psql.Literal(role_pw),
                    )
                )
                created_roles.append(role_name)
            cur.execute(
                psql.SQL("GRANT CONNECT, CREATE ON DATABASE {} TO {}").format(
                    psql.Identifier(test_db), psql.Identifier(owner_role)
                )
            )
            cur.execute(
                psql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                    psql.Identifier(test_db), psql.Identifier(app_role), psql.Identifier(ro_role)
                )
            )

        # Propietario: crea esquema y una tabla de control para verificar que el script no toca nada existente.
        with _connect(host, port, test_db, owner_role, owner_pw) as owner_conn:
            owner_conn.autocommit = True
            with owner_conn.cursor() as cur:
                cur.execute(psql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(
                    psql.Identifier(TEST_SCHEMA), psql.Identifier(owner_role)
                ))
                cur.execute(
                    f"CREATE TABLE {TEST_SCHEMA}.carreras_control (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL)"
                )
                cur.execute(f"INSERT INTO {TEST_SCHEMA}.carreras_control (id, nombre) VALUES (1, 'No modificar')")

            with _connect(host, port, test_db, owner_role, owner_pw) as check_conn:
                tables_before = {
                    row[0]
                    for row in check_conn.execute(
                        f"SELECT tablename FROM pg_tables WHERE schemaname = '{TEST_SCHEMA}'"
                    ).fetchall()
                }
                marker_before = check_conn.execute(
                    f"SELECT id, nombre FROM {TEST_SCHEMA}.carreras_control ORDER BY id"
                ).fetchall()

            script_text = SQL_FILE.read_text(encoding="utf-8")
            statements = _sql_statements(script_text)
            forbidden = re.compile(r"\b(DROP|DELETE|UPDATE|ALTER|TRUNCATE|INSERT)\b", re.IGNORECASE)
            for statement in statements:
                if forbidden.search(statement):
                    raise AssertionError(f"El script SQL contiene una operacion no permitida: {statement[:80]}")
                if not re.match(r"^\s*CREATE\s+(TABLE|INDEX)\b", statement, re.IGNORECASE):
                    raise AssertionError(f"El script SQL contiene una sentencia inesperada: {statement[:80]}")

            # Aplicar dos veces: debe ser idempotente.
            for attempt in (1, 2):
                with owner_conn.cursor() as cur:
                    for statement in statements:
                        cur.execute(statement)
            record(f"Script SQL aplicado 2 veces sin errores ({len(statements)} sentencias CREATE)")

            with _connect(host, port, test_db, owner_role, owner_pw) as check_conn:
                tables_after = {
                    row[0]
                    for row in check_conn.execute(
                        f"SELECT tablename FROM pg_tables WHERE schemaname = '{TEST_SCHEMA}'"
                    ).fetchall()
                }
                marker_after = check_conn.execute(
                    f"SELECT id, nombre FROM {TEST_SCHEMA}.carreras_control ORDER BY id"
                ).fetchall()
                indexes = {
                    row[0]
                    for row in check_conn.execute(
                        f"SELECT indexname FROM pg_indexes WHERE schemaname = '{TEST_SCHEMA}' "
                        "AND tablename = 'realtime_eventos'"
                    ).fetchall()
                }
            assert tables_after == tables_before | {"realtime_eventos"}, (tables_before, tables_after)
            assert marker_after == marker_before
            record("El script solo agrego realtime_eventos; tabla y datos de control intactos")
            assert {"ix_realtime_eventos_creado_en", "ix_realtime_eventos_module_id"} <= indexes
            record("Indices de realtime_eventos creados correctamente")

            # Permisos minimos para el rol de aplicacion: solo lo documentado en el script.
            with owner_conn.cursor() as cur:
                cur.execute(psql.SQL("GRANT USAGE ON SCHEMA {} TO {}, {}").format(
                    psql.Identifier(TEST_SCHEMA), psql.Identifier(app_role), psql.Identifier(ro_role)
                ))
                cur.execute(psql.SQL(
                    "GRANT SELECT, INSERT, DELETE ON {}.realtime_eventos TO {}"
                ).format(psql.Identifier(TEST_SCHEMA), psql.Identifier(app_role)))
                cur.execute(psql.SQL(
                    "GRANT USAGE, SELECT ON SEQUENCE {}.realtime_eventos_id_seq TO {}"
                ).format(psql.Identifier(TEST_SCHEMA), psql.Identifier(app_role)))
                cur.execute(psql.SQL(
                    "GRANT SELECT ON {}.realtime_eventos TO {}"
                ).format(psql.Identifier(TEST_SCHEMA), psql.Identifier(ro_role)))
            record("Permisos minimos otorgados al rol de aplicacion (SELECT/INSERT/DELETE + secuencia)")

        # Configurar la app para usar el rol de aplicacion con password de caracteres especiales.
        os.environ["APP_ENV"] = "test"
        os.environ["APP_DEBUG"] = "false"
        os.environ["JWT_SECRET_KEY"] = "tests-only-jwt-secret-2026-with-32-bytes"
        os.environ["DB_HOST"] = host
        os.environ["DB_PORT"] = str(port)
        os.environ["DB_NAME"] = test_db
        os.environ["DB_USER"] = app_role
        os.environ["DB_PASSWORD"] = app_pw
        os.environ["DB_SCHEMA"] = TEST_SCHEMA
        os.environ["DB_POOL_SIZE"] = "4"
        os.environ["DB_MAX_OVERFLOW"] = "4"
        # Vaciar (no eliminar) para impedir que backend/.env imponga su DATABASE_URL.
        os.environ["DATABASE_URL"] = ""
        os.environ["REALTIME_MODE"] = "polling"
        os.environ["REALTIME_EVENT_STORE"] = "db"

        from app.core.config import get_settings
        from app.core.database import engine
        from app.realtime import event_store
        from app.realtime.schemas import build_realtime_event

        settings = get_settings()
        uri = settings.sqlalchemy_database_uri
        assert app_pw not in uri, "La URI no debe contener la contrasena en claro"
        assert make_url(uri).password == app_pw, "La contrasena codificada no se decodifica exactamente"
        with engine.connect() as conn:
            assert conn.execute(text("SELECT current_user")).scalar() == app_role
            assert conn.execute(text("SELECT current_schema()")).scalar() == TEST_SCHEMA
        record("quote_plus: contrasena con @ : / # % + espacio & = conecta exactamente a PostgreSQL")

        def make_event(index: int, *, module: str = "carreras", allowed: list[str] | None = None,
                       related: list[str] | None = None, payload: dict | None = None):
            return build_realtime_event(
                entity="prueba",
                action="updated",
                record_id=index,
                user_id=1,
                module=module,
                payload=payload if payload is not None else {"n": index},
                related_modules=related,
                allowed_role_codes=allowed,
            )

        # 1. Persistencia, filtros de rol/modulo y ultimo cursor.
        event_store.reset_realtime_store_state()
        id1 = event_store.persist_event(make_event(1, allowed=["ADMIN"], related=["dashboard"]))
        id2 = event_store.persist_event(make_event(2, module="estudiantes", allowed=["ADMIN", "ASISTENTE_ACADEMICO"]))
        id3 = event_store.persist_event(make_event(3, module="docentes", allowed=["DOCENTE"]))
        id4 = event_store.persist_event(make_event(4, allowed=[]))
        assert all(isinstance(value, int) and value > 0 for value in (id1, id2, id3, id4))
        assert id1 < id2 < id3 < id4
        assert event_store.get_latest_event_id() == id4

        admin_dashboard, cursor, _ = event_store.fetch_events(
            since_id=0, role_code="ADMIN", modules={"dashboard"}, limit=100, scan_limit=1000
        )
        assert [e["id"] for e in admin_dashboard] == [id1]
        assert "allowed_role_codes" not in admin_dashboard[0]

        docente_events, _, _ = event_store.fetch_events(
            since_id=0, role_code="DOCENTE", modules={"docentes"}, limit=100, scan_limit=1000
        )
        assert [e["id"] for e in docente_events] == [id3]
        docente_carreras, _, _ = event_store.fetch_events(
            since_id=0, role_code="DOCENTE", modules={"carreras"}, limit=100, scan_limit=1000
        )
        assert [e["id"] for e in docente_carreras] == [id4]
        admin_docentes, _, _ = event_store.fetch_events(
            since_id=0, role_code="ADMIN", modules={"docentes"}, limit=100, scan_limit=1000
        )
        assert admin_docentes == []
        record("Persistencia real y filtrado por rol/modulo en PostgreSQL")

        # 2. Recuperacion de cursor y paginacion incremental.
        cursor = id4
        offline_ids = [event_store.persist_event(make_event(10 + i, module="recuperacion")) for i in range(3)]
        recovered, cursor2, has_more = event_store.fetch_events(
            since_id=cursor, role_code="ADMIN", modules={"recuperacion"}, limit=2, scan_limit=100
        )
        assert [e["id"] for e in recovered] == offline_ids[:2]
        assert cursor2 == offline_ids[1]
        recovered_rest, cursor3, _ = event_store.fetch_events(
            since_id=cursor2, role_code="ADMIN", modules={"recuperacion"}, limit=2, scan_limit=100
        )
        assert [e["id"] for e in recovered_rest] == offline_ids[2:]
        assert cursor3 == offline_ids[2]
        again, cursor4, _ = event_store.fetch_events(
            since_id=cursor3, role_code="ADMIN", modules={"recuperacion"}, limit=2, scan_limit=100
        )
        assert again == [] and cursor4 == cursor3
        record("Recuperacion de cursor incremental y paginacion sin duplicados")

        # 3. Concurrencia: escrituras simultaneas y lectura incremental en paralelo.
        base_cursor = event_store.get_latest_event_id()
        total_concurrent = 160
        worker_count = 8
        per_worker = total_concurrent // worker_count

        def writer(worker_id: int) -> list[int]:
            ids = []
            for step in range(per_worker):
                ids.append(
                    event_store.persist_event(
                        make_event(
                            worker_id * 1000 + step,
                            module="concurrentes",
                            payload={"worker": worker_id, "step": step},
                        )
                    )
                )
            return ids

        def reader() -> list[int]:
            collected: list[int] = []
            current = base_cursor
            deadline = time.monotonic() + 30
            while len(collected) < total_concurrent and time.monotonic() < deadline:
                events, current, _ = event_store.fetch_events(
                    since_id=current,
                    role_code="ADMIN",
                    modules={"concurrentes"},
                    limit=17,
                    scan_limit=100,
                )
                collected.extend(event["id"] for event in events)
                if not events:
                    time.sleep(0.002)
            return collected

        with ThreadPoolExecutor(max_workers=worker_count + 1) as pool:
            writer_futures = [pool.submit(writer, worker) for worker in range(worker_count)]
            reader_future = pool.submit(reader)
            written_ids = [item for future in writer_futures for item in future.result()]
            read_ids = reader_future.result()

        assert len(written_ids) == total_concurrent
        assert None not in written_ids
        assert len(set(written_ids)) == total_concurrent
        assert len(read_ids) == total_concurrent, f"leidos={len(read_ids)} esperados={total_concurrent}"
        assert len(set(read_ids)) == total_concurrent, "lector incremental recibio duplicados"
        assert set(read_ids) == set(written_ids), "lector incremental perdio eventos concurrentes"
        record(
            f"Concurrencia real: {total_concurrent} eventos en {worker_count} hilos, "
            "lector incremental recibio todos sin perdidas ni duplicados"
        )

        # 4. Limpieza por retencion (requiere DELETE del rol de aplicacion).
        old_id = event_store.persist_event(make_event(999, module="retencion"))
        with _connect(host, port, test_db, owner_role, owner_pw) as owner_conn:
            owner_conn.autocommit = True
            owner_conn.execute(
                f"UPDATE {TEST_SCHEMA}.realtime_eventos SET creado_en = NOW() - INTERVAL '48 hours' WHERE id = %s",
                (old_id,),
            )
        event_store._last_cleanup_at = 0.0
        new_id = event_store.persist_event(make_event(1000, module="retencion"))
        with _connect(host, port, test_db, owner_role, owner_pw) as owner_conn:
            remaining = owner_conn.execute(
                f"SELECT COUNT(*) FROM {TEST_SCHEMA}.realtime_eventos WHERE id = %s", (old_id,)
            ).fetchone()[0]
            assert remaining == 0
            assert owner_conn.execute(
                f"SELECT COUNT(*) FROM {TEST_SCHEMA}.realtime_eventos WHERE id = %s", (new_id,)
            ).fetchone()[0] == 1
        record("Limpieza por retencion con DELETE del rol de aplicacion")

        # 5. Rol solo lectura: el fallo de INSERT no rompe la aplicacion (circuit breaker) y fetch informa indisponibilidad.
        ro_engine = create_engine(
            URL.create(
                drivername="postgresql+psycopg",
                username=ro_role,
                password=ro_pw,
                host=host,
                port=port,
                database=test_db,
            ),
            connect_args={"options": f"-c search_path={TEST_SCHEMA},public"},
        )
        original_session_local = event_store.SessionLocal
        try:
            event_store.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=ro_engine)
            event_store.reset_realtime_store_state()
            assert event_store.persist_event(make_event(2000)) is None
            try:
                event_store.fetch_events(
                    since_id=0, role_code="ADMIN", modules=set(), limit=10, scan_limit=100
                )
                raise AssertionError("Se esperaba RealtimeStoreUnavailable con el circuit breaker abierto")
            except event_store.RealtimeStoreUnavailable:
                pass
        finally:
            event_store.SessionLocal = original_session_local
            event_store.reset_realtime_store_state()
            ro_engine.dispose()
        record("Permisos insuficientes: INSERT falla sin excepcion, circuit breaker y fetch reportan indisponibilidad")

        # 6. API end-to-end contra PostgreSQL real (auth header + cursor inicial + evento nuevo).
        from fastapi.testclient import TestClient
        from app.core.security import create_access_token
        from app.main import app

        token = create_access_token(
            "tester", extra_claims={"user_id": 1, "role_code": "ADMIN", "role_name": "ADMIN"}
        )
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(app) as client:
            initial = client.get("/api/v1/realtime/events", headers=headers)
            assert initial.status_code == 200
            initial_payload = initial.json()
            assert initial_payload["mode"] == "polling"
            cursor_initial = initial_payload["last_event_id"]
            assert cursor_initial == event_store.get_latest_event_id()

            emitted_id = event_store.persist_event(make_event(3000, module="api_test"))
            polled = client.get(
                "/api/v1/realtime/events",
                params={"since_id": cursor_initial, "modules": "api_test"},
                headers=headers,
            )
            assert polled.status_code == 200
            polled_payload = polled.json()
            assert [event["id"] for event in polled_payload["events"]] == [emitted_id]
            assert polled_payload["last_event_id"] == emitted_id

            stream = client.get("/api/v1/realtime/stream", headers=headers)
            assert stream.status_code == 409
            unauthenticated = client.get("/api/v1/realtime/events")
            assert unauthenticated.status_code == 401
        record("API /realtime/events contra PostgreSQL real: cursor inicial, evento incremental, 401 y 409")

        # Verificar que la tabla de control sigue intacta al final.
        with _connect(host, port, test_db, owner_role, owner_pw) as owner_conn:
            marker_final = owner_conn.execute(
                f"SELECT id, nombre FROM {TEST_SCHEMA}.carreras_control ORDER BY id"
            ).fetchall()
            assert marker_final == marker_before
        record("Tabla de control intacta tras todas las pruebas")

        print(f"\nRESUMEN: {len(results)} verificaciones de integracion PostgreSQL aprobadas.")
        return 0
    finally:
        try:
            if "engine" in locals():
                engine.dispose()
        except Exception:
            pass
        try:
            with admin_conn.cursor() as cur:
                if created_db:
                    cur.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()",
                        (test_db,),
                    )
                    cur.execute(psql.SQL("DROP DATABASE IF EXISTS {}").format(psql.Identifier(test_db)))
            for role_name in reversed(created_roles):
                try:
                    with admin_conn.cursor() as cur:
                        cur.execute(psql.SQL("DROP ROLE IF EXISTS {}").format(psql.Identifier(role_name)))
                except Exception:
                    pass
        except Exception as exc:  # noqa: BLE001
            print(f"AVISO: limpieza incompleta del entorno temporal: {exc}")
        finally:
            admin_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
