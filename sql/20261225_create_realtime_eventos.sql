-- Tabla de eventos para tiempo real (polling incremental multi-proceso).
-- Compatible con PostgreSQL 10.23 y esquema sgetecba.
-- Ejecutar manualmente y con autorizacion en produccion:
--   psql -h 127.0.0.1 -p 5432 -U USUARIO -d BASE -f 20261225_create_realtime_eventos.sql
-- No elimina ni modifica tablas existentes.

CREATE TABLE IF NOT EXISTS sgetecba.realtime_eventos (
    id BIGSERIAL PRIMARY KEY,
    event VARCHAR(120) NOT NULL,
    entity VARCHAR(120) NOT NULL,
    action VARCHAR(60) NOT NULL,
    record_id VARCHAR(120) NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    user_id VARCHAR(120) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    module VARCHAR(120) NOT NULL,
    related_modules TEXT[] NOT NULL DEFAULT '{}'::text[],
    allowed_role_codes TEXT[] NOT NULL DEFAULT '{}'::text[],
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_realtime_eventos_creado_en
    ON sgetecba.realtime_eventos (creado_en);

CREATE INDEX IF NOT EXISTS ix_realtime_eventos_module_id
    ON sgetecba.realtime_eventos (module, id);

-- Permisos para el usuario de la aplicacion (reemplazar <USUARIO_BD> por el usuario real):
-- GRANT SELECT, INSERT, DELETE ON sgetecba.realtime_eventos TO <USUARIO_BD>;
-- GRANT USAGE, SELECT ON SEQUENCE sgetecba.realtime_eventos_id_seq TO <USUARIO_BD>;
