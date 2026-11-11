-- Registro de cobros, garantías y anticipos de estudiantes.
-- matriculacion_id queda NULL para pagos previos a la matrícula (ej. garantía de 50 Bs).
CREATE TABLE IF NOT EXISTS sgetecba.pagos_estudiante (
    id                  bigserial PRIMARY KEY,
    estudiante_id       bigint NOT NULL REFERENCES sgetecba.estudiantes(id) ON DELETE RESTRICT,
    matriculacion_id    bigint REFERENCES sgetecba.matriculaciones(id) ON DELETE SET NULL,
    concepto            varchar(40) NOT NULL,
    descripcion         varchar(200),
    monto               numeric(12,2) NOT NULL CHECK (monto > 0),
    metodo_pago         varchar(30) NOT NULL,
    numero_recibo       varchar(40) NOT NULL UNIQUE,
    fecha_pago          date NOT NULL DEFAULT CURRENT_DATE,
    estado              varchar(20) NOT NULL DEFAULT 'REGISTRADO',
    observacion         text,
    total_plan          numeric(12,2),
    registrado_por_id   bigint REFERENCES sgetecba.usuarios(id) ON DELETE SET NULL,
    creado_en           timestamptz NOT NULL DEFAULT now(),
    actualizado_en      timestamptz NOT NULL DEFAULT now(),
    eliminado_en        timestamptz
);

CREATE INDEX IF NOT EXISTS ix_pagos_estudiante_estudiante
    ON sgetecba.pagos_estudiante (estudiante_id)
    WHERE eliminado_en IS NULL;

CREATE INDEX IF NOT EXISTS ix_pagos_estudiante_matriculacion
    ON sgetecba.pagos_estudiante (matriculacion_id)
    WHERE eliminado_en IS NULL;

CREATE INDEX IF NOT EXISTS ix_pagos_estudiante_fecha
    ON sgetecba.pagos_estudiante (fecha_pago)
    WHERE eliminado_en IS NULL;
