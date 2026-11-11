-- ============================================================================
-- SGETECBA · Fase 1: limpieza de datos
-- Fecha: 2026-10-21
--
-- 1. Alinea estudiante_carreras.anio_pensum con el año real del pensum de la
--    carrera (Fisioterapia quedó en 2026; las demás en 2025).
-- 2. Genera codigo_estudiante para estudiantes activos que no lo tienen,
--    usando el patrón existente: PREFIJO-YYNNN.
--
-- Ejecutar después de fase1_integridad.sql.
-- ============================================================================

\set ON_ERROR_STOP on
BEGIN;

-- 1. Alinear año de pensum por carrera.
UPDATE sgetecba.estudiante_carreras ec
SET anio_pensum = sub.anio,
    actualizado_en = now()
FROM (
    SELECT p.carrera_id, MAX(p.anio)::smallint AS anio
    FROM sgetecba.pensum p
    WHERE p.eliminado_en IS NULL
      AND p.anio IS NOT NULL
    GROUP BY p.carrera_id
) sub
WHERE sub.carrera_id = ec.carrera_id
  AND ec.eliminado_en IS NULL
  AND ec.anio_pensum IS DISTINCT FROM sub.anio;

-- 2. Códigos faltantes. Toma la secuencia más alta existente por carrera
--    (últimos 3 dígitos del código) y continúa desde ahí.
WITH pendientes AS (
    SELECT
        e.id,
        e.carrera_id,
        c.codigo AS prefijo,
        row_number() OVER (PARTITION BY e.carrera_id ORDER BY e.id) AS rn
    FROM sgetecba.estudiantes e
    JOIN sgetecba.carreras c ON c.id = e.carrera_id
    WHERE e.codigo_estudiante IS NULL
      AND e.eliminado_en IS NULL
),
maximos AS (
    SELECT
        carrera_id,
        COALESCE(MAX(substring(codigo_estudiante from '[0-9]{3}$')::int), 0) AS maxseq
    FROM sgetecba.estudiantes
    WHERE codigo_estudiante ~ '^[A-Z]+-[0-9]{5}$'
      AND eliminado_en IS NULL
    GROUP BY carrera_id
),
calc AS (
    SELECT p.id, p.prefijo, p.rn, COALESCE(m.maxseq, 0) AS maxseq
    FROM pendientes p
    LEFT JOIN maximos m ON m.carrera_id = p.carrera_id
)
UPDATE sgetecba.estudiantes e
SET codigo_estudiante = calc.prefijo || '-' || to_char(CURRENT_DATE, 'YY')
                        || lpad((calc.maxseq + calc.rn)::text, 3, '0'),
    actualizado_en = now()
FROM calc
WHERE e.id = calc.id;

-- 3. Verificación: no debe quedar estudiante activo sin código.
DO $$
DECLARE n bigint;
BEGIN
    SELECT count(*) INTO n
    FROM sgetecba.estudiantes
    WHERE eliminado_en IS NULL AND codigo_estudiante IS NULL;
    IF n > 0 THEN
        RAISE EXCEPTION 'Quedaron % estudiantes activos sin código', n;
    END IF;
END $$;

COMMIT;
