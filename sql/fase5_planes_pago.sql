-- Plan de pagos oficial generado desde Caja.
CREATE TABLE IF NOT EXISTS sgetecba.planes_pago_estudiante (
    id                      bigserial PRIMARY KEY,
    estudiante_id           bigint NOT NULL REFERENCES sgetecba.estudiantes(id) ON DELETE RESTRICT,
    matriculacion_id        bigint REFERENCES sgetecba.matriculaciones(id) ON DELETE SET NULL,
    periodo_academico_id    bigint REFERENCES sgetecba.periodos_academicos(id) ON DELETE SET NULL,
    carrera_id              bigint REFERENCES sgetecba.carreras(id) ON DELETE SET NULL,
    total_plan              numeric(12,2) NOT NULL,
    total_inicial           numeric(12,2) NOT NULL DEFAULT 0,
    total_colegiatura       numeric(12,2) NOT NULL DEFAULT 0,
    anticipo_aplicado       numeric(12,2) NOT NULL DEFAULT 0,
    total_pagado            numeric(12,2) NOT NULL DEFAULT 0,
    saldo                   numeric(12,2) NOT NULL DEFAULT 0,
    estado                  varchar(20) NOT NULL DEFAULT 'PENDIENTE',
    observacion             text,
    generado_por_id         bigint REFERENCES sgetecba.usuarios(id) ON DELETE SET NULL,
    fecha_generacion        timestamptz NOT NULL DEFAULT now(),
    actualizado_en          timestamptz NOT NULL DEFAULT now(),
    eliminado_en            timestamptz
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_plan_pago_activo
    ON sgetecba.planes_pago_estudiante (estudiante_id, COALESCE(matriculacion_id, 0))
    WHERE eliminado_en IS NULL;

CREATE TABLE IF NOT EXISTS sgetecba.plan_pago_items (
    id                  bigserial PRIMARY KEY,
    plan_id             bigint NOT NULL REFERENCES sgetecba.planes_pago_estudiante(id) ON DELETE CASCADE,
    tipo                varchar(20) NOT NULL,
    nro_cuota           integer,
    descripcion         varchar(200) NOT NULL,
    observacion         varchar(300),
    fecha_vencimiento   date,
    monto               numeric(12,2) NOT NULL CHECK (monto >= 0),
    monto_pagado        numeric(12,2) NOT NULL DEFAULT 0,
    estado              varchar(20) NOT NULL DEFAULT 'PENDIENTE',
    orden               integer NOT NULL DEFAULT 0,
    creado_en           timestamptz NOT NULL DEFAULT now(),
    actualizado_en      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_plan_pago_items_plan
    ON sgetecba.plan_pago_items (plan_id);

ALTER TABLE sgetecba.pagos_estudiante
    ADD COLUMN IF NOT EXISTS plan_item_id bigint REFERENCES sgetecba.plan_pago_items(id) ON DELETE SET NULL;

ALTER TABLE sgetecba.pagos_estudiante
    ADD COLUMN IF NOT EXISTS grupo_comprobante varchar(40);

CREATE INDEX IF NOT EXISTS ix_pagos_plan_item
    ON sgetecba.pagos_estudiante (plan_item_id)
    WHERE eliminado_en IS NULL;
