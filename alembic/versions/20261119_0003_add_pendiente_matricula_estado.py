"""Add PENDIENTE_MATRICULA to estados_estudiante.

Revision ID: 20261119_0003
Revises: 20261117_0002
Create Date: 2026-11-19
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261119_0003"
down_revision: Union[str, None] = "20261117_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO sgetecba.estados_estudiante (codigo, nombre, descripcion, activo, creado_en, actualizado_en)
        SELECT 'PENDIENTE_MATRICULA', 'Pendiente de Matrícula', 'Estudiante activo pendiente de inscripción de asignaturas en la gestión actual', true, NOW(), NOW()
        WHERE NOT EXISTS (
            SELECT 1 FROM sgetecba.estados_estudiante WHERE codigo = 'PENDIENTE_MATRICULA'
        );
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM sgetecba.estados_estudiante WHERE codigo = 'PENDIENTE_MATRICULA';
        """
    )
