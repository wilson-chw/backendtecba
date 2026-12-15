"""Add academic state history for student status changes.

Revision ID: 20261215_0009
Revises: 20261215_0008
Create Date: 2026-12-15
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261215_0009"
down_revision: Union[str, None] = "20261215_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sgetecba.historial_estados_estudiante (
            id BIGSERIAL PRIMARY KEY,
            estudiante_id BIGINT NOT NULL REFERENCES sgetecba.estudiantes(id),
            estado_anterior_id INTEGER REFERENCES sgetecba.estados_estudiante(id),
            estado_nuevo_id INTEGER NOT NULL REFERENCES sgetecba.estados_estudiante(id),
            causa TEXT,
            observacion TEXT,
            documento_url TEXT,
            registrado_por_id BIGINT REFERENCES sgetecba.usuarios(id),
            fecha_cambio TIMESTAMPTZ NOT NULL DEFAULT now(),
            creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        CREATE INDEX IF NOT EXISTS ix_historial_estados_estudiante_fecha
        ON sgetecba.historial_estados_estudiante (estudiante_id, fecha_cambio DESC);

        -- Backfill de abandonos históricos que aún no tienen evento de historial.
        INSERT INTO sgetecba.historial_estados_estudiante
            (estudiante_id, estado_anterior_id, estado_nuevo_id, causa,
             observacion, registrado_por_id, fecha_cambio)
        SELECT
            ae.estudiante_id,
            NULL,
            (SELECT id FROM sgetecba.estados_estudiante WHERE UPPER(codigo) = 'ABANDONO' LIMIT 1),
            COALESCE(m.nombre, 'Abandono institucional'),
            ae.observacion,
            ae.registrado_por,
            COALESCE(ae.fecha_abandono::timestamptz, ae.creado_en, now())
        FROM sgetecba.abandonos_estudiantes ae
        LEFT JOIN sgetecba.motivos_abandono m ON m.id = ae.motivo_abandono_id
        WHERE ae.eliminado_en IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM sgetecba.historial_estados_estudiante h
              WHERE h.estudiante_id = ae.estudiante_id
                AND h.estado_nuevo_id = (
                    SELECT id FROM sgetecba.estados_estudiante WHERE UPPER(codigo) = 'ABANDONO' LIMIT 1
                )
                AND h.fecha_cambio::date = COALESCE(ae.fecha_abandono, ae.creado_en::date)
          );
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS sgetecba.historial_estados_estudiante;
        """
    )
