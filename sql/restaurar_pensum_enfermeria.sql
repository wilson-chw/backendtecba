-- Restauración de la malla oficial de ENFERMERÍA (carrera 9)
-- Fuente: HORARIOS/MALLAS RIIT TECBA 18-25.xlsx — hoja MALLAS-EXTERNO RIIT
-- Malla activa: MALLA-RIIT-18-25 (malla_id = 1)
-- Resolución: 0001/2021
--
-- La carrera es anual:
--   1er Año: 6 materias (PSB-101, PAU-102, ECS-103, TPB-104, SSR-105, AIM-106)
--   2do Año: 5 materias (SAB-201, VIG-202, MTR-203, IAP-204, PPP-205)
BEGIN;

-- 1. Quitar de la malla la fila errónea "DDD / DESARROLLO" que ocupaba el 2do Año.
UPDATE sgetecba.pensum
SET eliminado_en = now(),
    actualizado_en = now()
WHERE malla_id = 1
  AND carrera_id = 9
  AND asignatura_id = 627
  AND eliminado_en IS NULL;

-- La asignatura DDD solo estaba usada por esa fila errónea; se desactiva del catálogo.
UPDATE sgetecba.asignaturas
SET activo = FALSE,
    eliminado_en = now(),
    actualizado_en = now()
WHERE id = 627
  AND NOT EXISTS (
      SELECT 1 FROM sgetecba.pensum p
      WHERE p.asignatura_id = 627 AND p.eliminado_en IS NULL
  )
  AND NOT EXISTS (
      SELECT 1 FROM sgetecba.ofertas_asignaturas oa
      WHERE oa.asignatura_id = 627 AND oa.eliminado_en IS NULL
  );

-- 2. Completar metadatos oficiales de las asignaturas de Enfermería.
--    Incluye el código exacto PPP-205 para la práctica preprofesional.
UPDATE sgetecba.asignaturas AS a
SET codigo = v.codigo,
    resolucion = v.resolucion,
    prerrequisito = v.prerrequisito,
    horas_semanales = v.horas,
    actualizado_en = now()
FROM (
    VALUES
        (341::bigint, 'PAU-102', '0001/2021', 'NINGUNO', 170),
        (342::bigint, 'ECS-103', '0001/2021', 'PAU-102', 80),
        (343::bigint, 'TPB-104', '0001/2021', 'ECS-103', 300),
        (344::bigint, 'SSR-105', '0001/2021', 'TPB-104', 280),
        (345::bigint, 'AIM-106', '0001/2021', 'SSR-105', 290),
        (346::bigint, 'SAB-201', '0001/2021', 'AIM-106', 160),
        (347::bigint, 'VIG-202', '0001/2021', 'SAB-201', 160),
        (348::bigint, 'MTR-203', '0001/2021', 'VIG-202', 80),
        (349::bigint, 'IAP-204', '0001/2021', 'MTR-203', 160),
        (350::bigint, 'PPP-205', '0001/2021', 'IAP-204', 640),
        (626::bigint, 'PSB-101', '0001/2021', 'NINGUNO', 80)
) AS v(id, codigo, resolucion, prerrequisito, horas)
WHERE a.id = v.id;

-- 3. Normalizar los prerrequisitos de las tres materias que ya estaban en la malla.
UPDATE sgetecba.pensum
SET resolucion = '0001/2021',
    prerrequisito = CASE asignatura_id
        WHEN 626 THEN 'NINGUNO'
        WHEN 341 THEN 'NINGUNO'
        WHEN 342 THEN 'PAU-102'
        ELSE prerrequisito
    END,
    actualizado_en = now()
WHERE malla_id = 1
  AND carrera_id = 9
  AND asignatura_id IN (626, 341, 342)
  AND eliminado_en IS NULL;

-- 4. Insertar las materias faltantes de 1er y 2do Año.
INSERT INTO sgetecba.pensum (
    asignatura_id, carrera_id, nivel_academico_id, malla_id,
    codigo_en_carrera, resolucion, prerrequisito, horas, orden, anio, es_obligatoria
)
SELECT
    v.asignatura_id,
    9,
    v.nivel_id,
    1,
    v.codigo,
    '0001/2021',
    v.prerrequisito,
    v.horas,
    v.orden,
    2025,
    TRUE
FROM (
    VALUES
        -- 1er Año
        (343::bigint, 9::smallint, 'TPB-104', 'ECS-103', 300, 4),
        (344::bigint, 9::smallint, 'SSR-105', 'TPB-104', 280, 5),
        (345::bigint, 9::smallint, 'AIM-106', 'SSR-105', 290, 6),
        -- 2do Año
        (346::bigint, 10::smallint, 'SAB-201', 'AIM-106', 160, 1),
        (347::bigint, 10::smallint, 'VIG-202', 'SAB-201', 160, 2),
        (348::bigint, 10::smallint, 'MTR-203', 'VIG-202', 80, 3),
        (349::bigint, 10::smallint, 'IAP-204', 'MTR-203', 160, 4),
        (350::bigint, 10::smallint, 'PPP-205', 'IAP-204', 640, 5)
) AS v(asignatura_id, nivel_id, codigo, prerrequisito, horas, orden)
WHERE NOT EXISTS (
    SELECT 1
    FROM sgetecba.pensum p
    WHERE p.malla_id = 1
      AND p.carrera_id = 9
      AND p.asignatura_id = v.asignatura_id
      AND COALESCE(p.nivel_academico_id, 0) = v.nivel_id
      AND p.eliminado_en IS NULL
);

COMMIT;
