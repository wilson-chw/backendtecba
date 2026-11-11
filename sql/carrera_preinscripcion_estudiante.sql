-- Conserva la carrera de interés/preinscripción aunque el estudiante luego
-- sea matriculado en otra carrera (matriculaciones actualiza estudiantes.carrera_id).
BEGIN;

ALTER TABLE sgetecba.estudiantes
    ADD COLUMN IF NOT EXISTS carrera_preinscripcion_id bigint;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_estudiantes_carrera_preinscripcion'
    ) THEN
        ALTER TABLE sgetecba.estudiantes
            ADD CONSTRAINT fk_estudiantes_carrera_preinscripcion
            FOREIGN KEY (carrera_preinscripcion_id)
            REFERENCES sgetecba.carreras(id)
            ON DELETE SET NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_estudiantes_carrera_preinscripcion
    ON sgetecba.estudiantes (carrera_preinscripcion_id)
    WHERE eliminado_en IS NULL;

UPDATE sgetecba.estudiantes
SET carrera_preinscripcion_id = carrera_id
WHERE carrera_preinscripcion_id IS NULL
  AND carrera_id IS NOT NULL
  AND eliminado_en IS NULL;

COMMIT;
