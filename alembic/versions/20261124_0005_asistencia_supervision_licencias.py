"""Add supervision and licencias to asistencia.

Revision ID: 20261124_0005
Revises: 20261120_0004
Create Date: 2026-11-24
"""

from typing import Sequence, Union
from alembic import op

revision: str = "20261124_0005"
down_revision: Union[str, None] = "20261120_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sgetecba.sesiones_asistencia 
        ADD COLUMN IF NOT EXISTS docente_asistio BOOLEAN DEFAULT TRUE NOT NULL,
        ADD COLUMN IF NOT EXISTS verificado_por BIGINT REFERENCES sgetecba.usuarios(id),
        ADD COLUMN IF NOT EXISTS verificado_en TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS conteo_presentes INT DEFAULT 0,
        ADD COLUMN IF NOT EXISTS conteo_faltas INT DEFAULT 0,
        ADD COLUMN IF NOT EXISTS conteo_retrasos INT DEFAULT 0,
        ADD COLUMN IF NOT EXISTS conteo_licencias INT DEFAULT 0;

        ALTER TABLE sgetecba.sesiones_asistencia
        DROP CONSTRAINT IF EXISTS sesiones_asistencia_estado_sesion_check;

        ALTER TABLE sgetecba.sesiones_asistencia
        ADD CONSTRAINT sesiones_asistencia_estado_sesion_check
        CHECK (estado_sesion IN (
            'ABIERTA',
            'PROGRAMADA',
            'PENDIENTE_CONFIRMACION',
            'CONFIRMADA',
            'CONFIRMADA_SIN_DOCENTE',
            'CERRADA',
            'CANCELADA'
        ));

        ALTER TABLE sgetecba.detalle_asistencia 
        ADD COLUMN IF NOT EXISTS modificado_por_asistente BOOLEAN DEFAULT FALSE,
        ADD COLUMN IF NOT EXISTS estado_original_docente_id SMALLINT REFERENCES sgetecba.estados_asistencia(id);

        CREATE TABLE IF NOT EXISTS sgetecba.licencias_estudiantes (
            id BIGSERIAL PRIMARY KEY,
            estudiante_id BIGINT NOT NULL REFERENCES sgetecba.estudiantes(id),
            fecha_inicio DATE NOT NULL,
            fecha_fin DATE NOT NULL,
            motivo TEXT NOT NULL,
            documento_adjunto TEXT,
            registrado_por BIGINT REFERENCES sgetecba.usuarios(id),
            activo BOOLEAN DEFAULT TRUE NOT NULL,
            creado_en TIMESTAMPTZ DEFAULT NOW(),
            actualizado_en TIMESTAMPTZ DEFAULT NOW(),
            eliminado_en TIMESTAMPTZ
        );
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS sgetecba.licencias_estudiantes;
        ALTER TABLE sgetecba.detalle_asistencia 
        DROP COLUMN IF EXISTS modificado_por_asistente,
        DROP COLUMN IF EXISTS estado_original_docente_id;

        ALTER TABLE sgetecba.sesiones_asistencia 
        DROP COLUMN IF EXISTS docente_asistio,
        DROP COLUMN IF EXISTS verificado_por,
        DROP COLUMN IF EXISTS verificado_en,
        DROP COLUMN IF EXISTS conteo_presentes,
        DROP COLUMN IF EXISTS conteo_faltas,
        DROP COLUMN IF EXISTS conteo_retrasos,
        DROP COLUMN IF EXISTS conteo_licencias;
        """
    )
