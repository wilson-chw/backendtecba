"""Add license state tracking and license counters for close reports.

Revision ID: 20261215_0008
Revises: 20261213_0007
Create Date: 2026-12-15
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261215_0008"
down_revision: Union[str, None] = "20261213_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE IF EXISTS sgetecba.licencias_estudiantes
        ADD COLUMN IF NOT EXISTS estado_anterior_id INTEGER
        REFERENCES sgetecba.estados_estudiante(id);

        ALTER TABLE IF EXISTS sgetecba.cierres_gestion_caja
        ADD COLUMN IF NOT EXISTS total_estudiantes_licencia INTEGER NOT NULL DEFAULT 0;

        UPDATE sgetecba.licencias_estudiantes l
        SET estado_anterior_id = CASE
            WHEN EXISTS (
                SELECT 1
                FROM sgetecba.matriculaciones m
                WHERE m.estudiante_id = l.estudiante_id
                  AND m.activo = TRUE
                  AND m.eliminado_en IS NULL
            ) THEN (
                SELECT id FROM sgetecba.estados_estudiante
                WHERE codigo = 'INSCRITO' LIMIT 1
            )
            ELSE (
                SELECT id FROM sgetecba.estados_estudiante
                WHERE codigo = 'ACTIVO' LIMIT 1
            )
        END
        WHERE l.estado_anterior_id IS NULL
          AND l.eliminado_en IS NULL;

        CREATE INDEX IF NOT EXISTS ix_licencias_estudiantes_vigencia
        ON sgetecba.licencias_estudiantes (estudiante_id, activo, fecha_inicio, fecha_fin);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP INDEX IF EXISTS sgetecba.ix_licencias_estudiantes_vigencia;

        ALTER TABLE IF EXISTS sgetecba.cierres_gestion_caja
        DROP COLUMN IF EXISTS total_estudiantes_licencia;

        ALTER TABLE IF EXISTS sgetecba.licencias_estudiantes
        DROP COLUMN IF EXISTS estado_anterior_id;
        """
    )
