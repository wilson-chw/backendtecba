-- Campos adicionales de la ficha docente usados por la importación/exportación Excel.
-- profesion ya existía; emision_ci guarda el "Expedido" del carnet (ej. CB, LP, OR).
ALTER TABLE sgetecba.docentes
    ADD COLUMN IF NOT EXISTS emision_ci varchar(80);
