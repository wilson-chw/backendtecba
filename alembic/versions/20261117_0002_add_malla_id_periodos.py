"""Add malla_id to periodos_academicos.

Revision ID: 20261117_0002
Revises: 20260530_0001
Create Date: 2026-11-17
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261117_0002"
down_revision: Union[str, None] = "20260530_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sgetecba.periodos_academicos 
        ADD COLUMN IF NOT EXISTS malla_id integer REFERENCES sgetecba.mallas_curriculares(id) ON DELETE SET NULL;
        
        UPDATE sgetecba.periodos_academicos 
        SET malla_id = (SELECT id FROM sgetecba.mallas_curriculares WHERE activo=true ORDER BY id LIMIT 1) 
        WHERE malla_id IS NULL;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE sgetecba.periodos_academicos 
        DROP COLUMN IF EXISTS malla_id;
        """
    )

