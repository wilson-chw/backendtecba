-- ============================================================================
-- SGETECBA · Fase 2: matrícula
-- Fecha: 2026-10-21
--
-- 1. Número oficial de matrícula para el kardex.
-- 2. Estado de estudiante "INSCRITO".
-- ============================================================================

\set ON_ERROR_STOP on
BEGIN;

ALTER TABLE sgetecba.matriculaciones
    ADD COLUMN IF NOT EXISTS numero_matricula varchar(30);

CREATE UNIQUE INDEX IF NOT EXISTS ux_matriculaciones_numero
    ON sgetecba.matriculaciones (numero_matricula)
    WHERE numero_matricula IS NOT NULL;

-- La secuencia de estados quedó atrás porque se cargaron ids manualmente.
SELECT setval(
    pg_get_serial_sequence('sgetecba.estados_estudiante', 'id'),
    COALESCE((SELECT MAX(id) FROM sgetecba.estados_estudiante), 1)
);

INSERT INTO sgetecba.estados_estudiante (codigo, nombre, descripcion, activo)
SELECT 'INSCRITO', 'Inscrito', 'Estudiante con matrícula registrada en el período', true
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.estados_estudiante WHERE codigo = 'INSCRITO'
);

COMMIT;
