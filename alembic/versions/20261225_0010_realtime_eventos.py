"""Add persistent realtime event log for incremental polling.

Revision ID: 20261225_0010
Revises: 20261215_0009
Create Date: 2026-12-25

NOTA: esta migracion no se ejecuta automaticamente en produccion.
Aplicar de forma controlada con el script SQL equivalente:
backend/sql/20261225_create_realtime_eventos.sql
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261225_0010"
down_revision: Union[str, None] = "20261215_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sgetecba.realtime_eventos (
            id BIGSERIAL PRIMARY KEY,
            event VARCHAR(120) NOT NULL,
            entity VARCHAR(120) NOT NULL,
            action VARCHAR(60) NOT NULL,
            record_id VARCHAR(120) NOT NULL,
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            user_id VARCHAR(120) NOT NULL,
            occurred_at TIMESTAMPTZ NOT NULL,
            module VARCHAR(120) NOT NULL,
            related_modules TEXT[] NOT NULL DEFAULT '{}'::text[],
            allowed_role_codes TEXT[] NOT NULL DEFAULT '{}'::text[],
            creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE INDEX IF NOT EXISTS ix_realtime_eventos_creado_en
            ON sgetecba.realtime_eventos (creado_en);

        CREATE INDEX IF NOT EXISTS ix_realtime_eventos_module_id
            ON sgetecba.realtime_eventos (module, id);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS sgetecba.realtime_eventos;
        """
    )
