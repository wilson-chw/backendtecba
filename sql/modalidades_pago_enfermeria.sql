-- Tarifario de ENFERMERÍA según HORARIOS/INF. ACTUALIZADO.xlsx
-- Enfermería es anual y se cobra por cuota mensual fija, sin costo por crédito.
-- 1º Año: 10 cuotas de Bs 470
-- 2º Año: 11 cuotas de Bs 470
BEGIN;

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'ENFERMERIA 1º AÑO', 'ANUAL', 'MENSUAL', 10, NULL, 470,
    'Los pagos son mensuales, no importa la cantidad de módulos o materias.',
    NULL, TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('ENFERMERIA 1º AÑO'))
);

INSERT INTO sgetecba.modalidades_pago
    (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo, creado_en, actualizado_en)
SELECT
    'ENFERMERIA 2º AÑO', 'ANUAL', 'MENSUAL', 11, NULL, 470,
    'Pagos mensuales durante 11 cuotas. No se calcula por materias ni créditos.',
    NULL, TRUE, NOW(), NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM sgetecba.modalidades_pago
    WHERE UPPER(TRIM(carrera)) = UPPER(TRIM('ENFERMERIA 2º AÑO'))
);

-- Aclarar que en Enfermería la graduación se cobra en 2º año (el monto no cambia).
UPDATE sgetecba.modalidades_pago
SET observacion = 'Un solo pago al 3º año de la carrera (Enfermería: 2º año)',
    actualizado_en = NOW()
WHERE UPPER(TRIM(carrera)) = 'MODALIDAD DE GRADUACION';

COMMIT;
