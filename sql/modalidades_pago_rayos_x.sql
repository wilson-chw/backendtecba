-- Tarifario de RAYOS X (RADIOLOGÍA)
-- 1º Año: 12 módulos de Bs 499 + práctica inicial de Bs 2.500 + 3 prácticas complementarias de Bs 380.
-- 2º Año: 9 módulos de Bs 600 + 9 prácticas de Bs 380 + práctica final de Bs 3.850 + graduación de Bs 3.500.
-- Los pagos únicos de práctica y graduación se registran como conceptos separados en el plan.
BEGIN;

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'RAYOS X 1º AÑO (MODULO)', 'ANUAL', 'MODULOS', 12, NULL, 499,
    '12 módulos mensuales de Bs 499.00. No incluye prácticas.',
    'Cobro mensual del módulo', TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('RAYOS X 1º AÑO (MODULO)'))
);

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'PRACTICA PRE PROFESIONAL INICIAL', NULL, 'PRACTICA', 1, NULL, 2500,
    'Un solo pago en el mes de Octubre.',
    'Rayos X 1º año', TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('PRACTICA PRE PROFESIONAL INICIAL'))
);

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'PRACTICA COMPLEMENTARIA', NULL, 'PRACTICA', 3, NULL, 380,
    'Tres pagos en los meses de Diciembre, Enero y Febrero.',
    'Rayos X 1º año', TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('PRACTICA COMPLEMENTARIA'))
);

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'RAYOS X 2º AÑO (MODULO)', 'ANUAL', 'MODULOS', 9, NULL, 600,
    '9 módulos mensuales de Bs 600.00. Se registra junto con la práctica mensual de Bs 380.00.',
    'Cobro mensual del módulo', TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('RAYOS X 2º AÑO (MODULO)'))
);

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'RAYOS X 2º AÑO (PRACTICA)', 'ANUAL', 'MODULOS', 9, NULL, 380,
    '9 cuotas mensuales de Bs 380.00, junto con el módulo de Bs 600.00.',
    'Cobro mensual de práctica', TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('RAYOS X 2º AÑO (PRACTICA)'))
);

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'PRACTICA PRE PROFESIONAL FINAL', NULL, 'PRACTICA', 1, NULL, 3850,
    'Un solo pago en el mes de Julio.',
    'Rayos X 2º año', TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('PRACTICA PRE PROFESIONAL FINAL'))
);

UPDATE sgetecba.modalidades_pago
SET observacion = 'Un solo pago en el mes de Octubre (Enfermería: 2º año; Rayos X: 2º año).',
    actualizado_en = NOW()
WHERE UPPER(TRIM(carrera)) = 'MODALIDAD DE GRADUACION';

COMMIT;
