"""Preserve modular-grade decimal precision.

Revision ID: 20261210_0006
Revises: 20261124_0005
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261210_0006"
down_revision: Union[str, None] = "20261124_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE IF EXISTS sgetecba.calificaciones
        ALTER COLUMN valor TYPE NUMERIC
        USING valor::NUMERIC;

        ALTER TABLE IF EXISTS sgetecba.desglose_notas
        ALTER COLUMN nota_final TYPE NUMERIC
        USING nota_final::NUMERIC;
        """
    )


def downgrade() -> None:
    # Keep stored precision when reverting; converting back to a two-decimal
    # value would irreversibly round existing modular grades.
    pass
