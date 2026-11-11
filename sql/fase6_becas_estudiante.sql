-- Módulo de becados: condición en Marketing, documento de respaldo,
-- cobertura aplicada por Contabilidad sobre el plan de pagos.
BEGIN;

-- 1. Condición y documento de la beca
ALTER TABLE sgetecba.becas_estudiante
    ADD COLUMN IF NOT EXISTS condicion varchar(30),
    ADD COLUMN IF NOT EXISTS carrera_id bigint,
    ADD COLUMN IF NOT EXISTS periodo_academico_id bigint,
    ADD COLUMN IF NOT EXISTS documento_url text,
    ADD COLUMN IF NOT EXISTS documento_pendiente boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS observacion text,
    ADD COLUMN IF NOT EXISTS registrado_por_id bigint,
    ADD COLUMN IF NOT EXISTS version integer NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS reemplaza_a_id integer;

CREATE INDEX IF NOT EXISTS ix_becas_estudiante_estudiante
    ON sgetecba.becas_estudiante (estudiante_id)
    WHERE eliminado_en IS NULL;

-- 2. Tipos de beca para la condición de Marketing (cobertura variable)
INSERT INTO sgetecba.tipos_beca (codigo, nombre, porcentaje_descuento, descripcion, activo)
SELECT 'SOCIAL_GOBIERNO', 'Beca Social / Gobierno', 0,
       'Beca social o gubernamental; la cobertura se define en el plan de pagos.', TRUE
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.tipos_beca WHERE codigo = 'SOCIAL_GOBIERNO'
);

INSERT INTO sgetecba.tipos_beca (codigo, nombre, porcentaje_descuento, descripcion, activo)
SELECT 'INSTITUCIONAL', 'Beca por la Institución', 0,
       'Beca autorizada por la Dirección de TECBA; la cobertura se define en el plan de pagos.', TRUE
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.tipos_beca WHERE codigo = 'INSTITUCIONAL'
);

-- 3. Cobertura de beca en los ítems del plan
ALTER TABLE sgetecba.plan_pago_items
    ADD COLUMN IF NOT EXISTS monto_beca numeric(12,2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS beca_id integer;

ALTER TABLE sgetecba.planes_pago_estudiante
    ADD COLUMN IF NOT EXISTS total_beca numeric(12,2) NOT NULL DEFAULT 0;

-- 4. Historial de coberturas aplicadas (incluye nuevas cartas / adendas)
CREATE TABLE IF NOT EXISTS sgetecba.beca_aplicaciones (
    id bigserial PRIMARY KEY,
    plan_id bigint NOT NULL REFERENCES sgetecba.planes_pago_estudiante(id),
    beca_id integer NOT NULL REFERENCES sgetecba.becas_estudiante(id),
    documento_url text,
    observacion text,
    detalle jsonb NOT NULL DEFAULT '[]'::jsonb,
    creado_por_id bigint,
    creado_en timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_beca_aplicaciones_plan
    ON sgetecba.beca_aplicaciones (plan_id, creado_en DESC);

COMMIT;
