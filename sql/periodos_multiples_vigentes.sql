-- Permite que varios períodos académicos estén vigentes al mismo tiempo.
-- Ejemplo: un período anual y uno semestral pueden solaparse en fechas.
-- El estado "en curso" se calcula por fecha_inicio / fecha_fin en la API.
BEGIN;

-- El índice único impedía tener más de un período con actual = true.
DROP INDEX IF EXISTS sgetecba.ux_periodos_academicos_actual;

-- Índice no único para las consultas que filtran períodos vigentes.
CREATE INDEX IF NOT EXISTS ix_periodos_academicos_actual
    ON sgetecba.periodos_academicos (actual)
    WHERE actual;

COMMIT;
