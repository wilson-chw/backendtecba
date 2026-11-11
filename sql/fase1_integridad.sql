-- ============================================================================
-- SGETECBA · Fase 1: integridad, deduplicación y unicidad
-- Fecha: 2026-10-21
--
-- Objetivo:
--   Dejar la base lista para cerrar malla/docentes/horarios y para implementar
--   después matrícula, notas y asistencias, sin rediseñar el núcleo.
--
-- ANTES DE EJECUTAR:
--   pg_dump -h 127.0.0.1 -U postgres -d sgetecba -Fc -f sgetecba_antes_fase1.dump
--
-- Ejecutar:
--   psql -h 127.0.0.1 -U postgres -d sgetecba -f backend/sql/fase1_integridad.sql
--
-- Todo corre en una transacción. Si cualquier paso falla, ROLLBACK y la base
-- queda exactamente como estaba.
-- ============================================================================

\set ON_ERROR_STOP on
BEGIN;

-- ----------------------------------------------------------------------------
-- 0. PRECHECKS: abortar si hay datos que impiden crear las constraints.
-- ----------------------------------------------------------------------------
DO $$
DECLARE
    n bigint;
BEGIN
    SELECT count(*) INTO n
    FROM sgetecba.estudiantes e
    WHERE e.carrera_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM sgetecba.carreras c WHERE c.id = e.carrera_id);
    IF n > 0 THEN RAISE EXCEPTION 'estudiantes.carrera_id tiene % valores sin carrera', n; END IF;

    SELECT count(*) INTO n
    FROM sgetecba.estudiantes e
    WHERE (e.turno_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.turnos t WHERE t.id = e.turno_id))
       OR (e.grupo_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.grupos g WHERE g.id = e.grupo_id))
       OR (e.periodo_ingreso_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.periodos_academicos p WHERE p.id = e.periodo_ingreso_id))
       OR (e.plan_pago_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.modalidades_pago m WHERE m.id = e.plan_pago_id));
    IF n > 0 THEN RAISE EXCEPTION 'estudiantes tiene % valores huérfanos en turno/grupo/periodo/plan', n; END IF;

    SELECT count(*) INTO n
    FROM sgetecba.estudiante_carreras ec
    WHERE NOT EXISTS (SELECT 1 FROM sgetecba.estudiantes e WHERE e.id = ec.estudiante_id)
       OR NOT EXISTS (SELECT 1 FROM sgetecba.carreras c WHERE c.id = ec.carrera_id);
    IF n > 0 THEN RAISE EXCEPTION 'estudiante_carreras tiene % filas huérfanas', n; END IF;

    SELECT count(*) INTO n
    FROM sgetecba.matriculaciones m
    WHERE (m.plan_pago_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.modalidades_pago p WHERE p.id = m.plan_pago_id))
       OR (m.estado_pago_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.estados_pago p WHERE p.id = m.estado_pago_id))
       OR (m.turno_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.turnos t WHERE t.id = m.turno_id))
       OR (m.grupo_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sgetecba.grupos g WHERE g.id = m.grupo_id));
    IF n > 0 THEN RAISE EXCEPTION 'matriculaciones tiene % valores huérfanos', n; END IF;

    SELECT count(*) INTO n
    FROM sgetecba.inscripciones i
    WHERE i.matriculacion_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM sgetecba.matriculaciones m WHERE m.id = i.matriculacion_id);
    IF n > 0 THEN RAISE EXCEPTION 'inscripciones.matriculacion_id tiene % valores huérfanos', n; END IF;
END $$;

-- ----------------------------------------------------------------------------
-- 1. BACKFILL: estudiantes que solo tienen carrera en la tabla vieja.
--    Solo inserta si no existe ya una fila activa para (estudiante, carrera).
-- ----------------------------------------------------------------------------
INSERT INTO sgetecba.estudiante_carreras
    (estudiante_id, carrera_id, turno_id, grupo_id, periodo_ingreso_id, anio_pensum, activo)
SELECT
    e.id,
    e.carrera_id,
    e.turno_id,
    e.grupo_id,
    e.periodo_ingreso_id,
    COALESCE(p.anio_pensum, 2025)::smallint,
    TRUE
FROM sgetecba.estudiantes e
LEFT JOIN sgetecba.periodos_academicos p ON p.id = e.periodo_ingreso_id
WHERE e.carrera_id IS NOT NULL
  AND e.eliminado_en IS NULL
  AND NOT EXISTS (
      SELECT 1
      FROM sgetecba.estudiante_carreras ec
      WHERE ec.estudiante_id = e.id
        AND ec.carrera_id = e.carrera_id
        AND ec.eliminado_en IS NULL
  );

-- ----------------------------------------------------------------------------
-- 2. PENSUM: respaldo y deduplicación.
--    Fisioterapia tiene cada materia dos veces (mismo nivel, años 2025 y 2026).
--    Se conserva la fila de id mayor y se respalda todo antes de borrar.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sgetecba.pensum_backup_20261021 AS
SELECT * FROM sgetecba.pensum;

DELETE FROM sgetecba.pensum p
USING sgetecba.pensum q
WHERE p.id < q.id
  AND p.eliminado_en IS NULL
  AND q.eliminado_en IS NULL
  AND p.malla_id IS NOT DISTINCT FROM q.malla_id
  AND p.carrera_id = q.carrera_id
  AND p.asignatura_id = q.asignatura_id
  AND p.nivel_academico_id IS NOT DISTINCT FROM q.nivel_academico_id;

-- La malla es la versión del pensum: no puede quedar sin malla.
ALTER TABLE sgetecba.pensum ALTER COLUMN malla_id SET NOT NULL;

-- ----------------------------------------------------------------------------
-- 3. FOREIGN KEYS FALTANTES
--    Nota: planes_pago es una VISTA sobre modalidades_pago; por eso la FK va
--    contra modalidades_pago(id), que es el mismo id que expone la vista.
-- ----------------------------------------------------------------------------

-- estudiante_carreras
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiante_carreras_estudiante'
                   AND conrelid = 'sgetecba.estudiante_carreras'::regclass) THEN
        ALTER TABLE sgetecba.estudiante_carreras
            ADD CONSTRAINT fk_estudiante_carreras_estudiante
            FOREIGN KEY (estudiante_id) REFERENCES sgetecba.estudiantes(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiante_carreras_carrera'
                   AND conrelid = 'sgetecba.estudiante_carreras'::regclass) THEN
        ALTER TABLE sgetecba.estudiante_carreras
            ADD CONSTRAINT fk_estudiante_carreras_carrera
            FOREIGN KEY (carrera_id) REFERENCES sgetecba.carreras(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiante_carreras_turno'
                   AND conrelid = 'sgetecba.estudiante_carreras'::regclass) THEN
        ALTER TABLE sgetecba.estudiante_carreras
            ADD CONSTRAINT fk_estudiante_carreras_turno
            FOREIGN KEY (turno_id) REFERENCES sgetecba.turnos(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiante_carreras_grupo'
                   AND conrelid = 'sgetecba.estudiante_carreras'::regclass) THEN
        ALTER TABLE sgetecba.estudiante_carreras
            ADD CONSTRAINT fk_estudiante_carreras_grupo
            FOREIGN KEY (grupo_id) REFERENCES sgetecba.grupos(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiante_carreras_periodo'
                   AND conrelid = 'sgetecba.estudiante_carreras'::regclass) THEN
        ALTER TABLE sgetecba.estudiante_carreras
            ADD CONSTRAINT fk_estudiante_carreras_periodo
            FOREIGN KEY (periodo_ingreso_id) REFERENCES sgetecba.periodos_academicos(id) ON DELETE RESTRICT;
    END IF;
END $$;

-- estudiantes
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiantes_turno'
                   AND conrelid = 'sgetecba.estudiantes'::regclass) THEN
        ALTER TABLE sgetecba.estudiantes
            ADD CONSTRAINT fk_estudiantes_turno
            FOREIGN KEY (turno_id) REFERENCES sgetecba.turnos(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiantes_grupo'
                   AND conrelid = 'sgetecba.estudiantes'::regclass) THEN
        ALTER TABLE sgetecba.estudiantes
            ADD CONSTRAINT fk_estudiantes_grupo
            FOREIGN KEY (grupo_id) REFERENCES sgetecba.grupos(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiantes_periodo_ingreso'
                   AND conrelid = 'sgetecba.estudiantes'::regclass) THEN
        ALTER TABLE sgetecba.estudiantes
            ADD CONSTRAINT fk_estudiantes_periodo_ingreso
            FOREIGN KEY (periodo_ingreso_id) REFERENCES sgetecba.periodos_academicos(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_estudiantes_plan_pago'
                   AND conrelid = 'sgetecba.estudiantes'::regclass) THEN
        ALTER TABLE sgetecba.estudiantes
            ADD CONSTRAINT fk_estudiantes_plan_pago
            FOREIGN KEY (plan_pago_id) REFERENCES sgetecba.modalidades_pago(id) ON DELETE RESTRICT;
    END IF;
END $$;

-- matriculaciones
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_matriculaciones_plan_pago'
                   AND conrelid = 'sgetecba.matriculaciones'::regclass) THEN
        ALTER TABLE sgetecba.matriculaciones
            ADD CONSTRAINT fk_matriculaciones_plan_pago
            FOREIGN KEY (plan_pago_id) REFERENCES sgetecba.modalidades_pago(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_matriculaciones_estado_pago'
                   AND conrelid = 'sgetecba.matriculaciones'::regclass) THEN
        ALTER TABLE sgetecba.matriculaciones
            ADD CONSTRAINT fk_matriculaciones_estado_pago
            FOREIGN KEY (estado_pago_id) REFERENCES sgetecba.estados_pago(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_matriculaciones_turno'
                   AND conrelid = 'sgetecba.matriculaciones'::regclass) THEN
        ALTER TABLE sgetecba.matriculaciones
            ADD CONSTRAINT fk_matriculaciones_turno
            FOREIGN KEY (turno_id) REFERENCES sgetecba.turnos(id) ON DELETE RESTRICT;
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_matriculaciones_grupo'
                   AND conrelid = 'sgetecba.matriculaciones'::regclass) THEN
        ALTER TABLE sgetecba.matriculaciones
            ADD CONSTRAINT fk_matriculaciones_grupo
            FOREIGN KEY (grupo_id) REFERENCES sgetecba.grupos(id) ON DELETE RESTRICT;
    END IF;
END $$;

-- inscripciones.matriculacion_id
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_inscripciones_matriculacion'
                   AND conrelid = 'sgetecba.inscripciones'::regclass) THEN
        ALTER TABLE sgetecba.inscripciones
            ADD CONSTRAINT fk_inscripciones_matriculacion
            FOREIGN KEY (matriculacion_id) REFERENCES sgetecba.matriculaciones(id) ON DELETE SET NULL;
    END IF;
END $$;

-- ----------------------------------------------------------------------------
-- 4. UNICIDAD
-- ----------------------------------------------------------------------------
CREATE UNIQUE INDEX IF NOT EXISTS ux_estudiante_carreras_estudiante_carrera
    ON sgetecba.estudiante_carreras (estudiante_id, carrera_id)
    WHERE eliminado_en IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_pensum_malla_carrera_asignatura_nivel
    ON sgetecba.pensum (malla_id, carrera_id, asignatura_id, COALESCE(nivel_academico_id, 0))
    WHERE eliminado_en IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_calificaciones_inscripcion_tipo
    ON sgetecba.calificaciones (inscripcion_id, tipo_nota)
    WHERE eliminado_en IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_horario_clases_oferta_dia_hora
    ON sgetecba.horario_clases (oferta_asignatura_id, dia_semana, hora_inicio)
    WHERE eliminado_en IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_periodos_clase_turno_codigo
    ON sgetecba.periodos_clase (turno_id, codigo);

-- Varios períodos pueden estar vigentes a la vez (anual, semestral, modular).
CREATE INDEX IF NOT EXISTS ix_periodos_academicos_actual
    ON sgetecba.periodos_academicos (actual)
    WHERE actual;

-- Nombre esperado por el manejador de IntegrityError de /matriculas.
CREATE UNIQUE INDEX IF NOT EXISTS uq_matricula_activa
    ON sgetecba.matriculaciones (estudiante_id, carrera_id, periodo_academico_id)
    WHERE eliminado_en IS NULL;

-- ----------------------------------------------------------------------------
-- 5. CHECKS
-- ----------------------------------------------------------------------------
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_calificaciones_valor_rango'
                   AND conrelid = 'sgetecba.calificaciones'::regclass) THEN
        ALTER TABLE sgetecba.calificaciones
            ADD CONSTRAINT ck_calificaciones_valor_rango
            CHECK (valor >= 0 AND valor <= 100) NOT VALID;
    END IF;
END $$;
ALTER TABLE sgetecba.calificaciones VALIDATE CONSTRAINT ck_calificaciones_valor_rango;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_periodos_clase_horas'
                   AND conrelid = 'sgetecba.periodos_clase'::regclass) THEN
        ALTER TABLE sgetecba.periodos_clase
            ADD CONSTRAINT ck_periodos_clase_horas
            CHECK (hora_fin > hora_inicio);
    END IF;
END $$;

-- ----------------------------------------------------------------------------
-- 6. ÍNDICES DE RENDIMIENTO
--    Las FK no crean índice automáticamente en PostgreSQL.
-- ----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_pensum_carrera_malla
    ON sgetecba.pensum (carrera_id, malla_id)
    WHERE eliminado_en IS NULL;

CREATE INDEX IF NOT EXISTS ix_estudiante_carreras_carrera
    ON sgetecba.estudiante_carreras (carrera_id)
    WHERE eliminado_en IS NULL;

CREATE INDEX IF NOT EXISTS ix_matriculaciones_periodo
    ON sgetecba.matriculaciones (periodo_academico_id)
    WHERE eliminado_en IS NULL;

CREATE INDEX IF NOT EXISTS ix_inscripciones_matriculacion
    ON sgetecba.inscripciones (matriculacion_id)
    WHERE eliminado_en IS NULL;

-- ----------------------------------------------------------------------------
-- 7. VERIFICACIÓN (solo lectura)
-- ----------------------------------------------------------------------------
DO $$
DECLARE
    n_pc bigint;
    n_pensum bigint;
    n_est bigint;
BEGIN
    SELECT count(*) INTO n_est FROM sgetecba.estudiante_carreras WHERE eliminado_en IS NULL;
    SELECT count(*) INTO n_pensum FROM sgetecba.pensum WHERE eliminado_en IS NULL;
    SELECT count(*) INTO n_pc FROM sgetecba.periodos_clase;
    RAISE NOTICE 'estudiante_carreras: % filas | pensum: % filas | periodos_clase: % filas', n_est, n_pensum, n_pc;
END $$;

COMMIT;
