"""Add payment-plan discounts and authorization records.

Revision ID: 20261213_0007
Revises: 20261210_0006
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261213_0007"
down_revision: Union[str, None] = "20261210_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE IF EXISTS sgetecba.planes_pago_estudiante
        ADD COLUMN IF NOT EXISTS total_descuento NUMERIC(12,2) NOT NULL DEFAULT 0;

        ALTER TABLE IF EXISTS sgetecba.plan_pago_items
        ADD COLUMN IF NOT EXISTS monto_descuento NUMERIC(12,2) NOT NULL DEFAULT 0;

        ALTER TABLE IF EXISTS sgetecba.pagos_estudiante
        ADD COLUMN IF NOT EXISTS descuento_aplicado NUMERIC(12,2) NOT NULL DEFAULT 0;

        CREATE TABLE IF NOT EXISTS sgetecba.descuentos_plan (
            id BIGSERIAL PRIMARY KEY,
            plan_id BIGINT NOT NULL REFERENCES sgetecba.planes_pago_estudiante(id),
            grupo_comprobante VARCHAR(80),
            tipo VARCHAR(10) NOT NULL DEFAULT 'PCT',
            porcentaje NUMERIC(5,2) NOT NULL,
            subtotal NUMERIC(12,2) NOT NULL DEFAULT 0,
            monto_descuento NUMERIC(12,2) NOT NULL DEFAULT 0,
            total_pagado NUMERIC(12,2) NOT NULL DEFAULT 0,
            motivo TEXT,
            documento_url TEXT,
            detalle JSONB NOT NULL DEFAULT '[]'::jsonb,
            aplicado_por_id BIGINT REFERENCES sgetecba.usuarios(id),
            creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        CREATE INDEX IF NOT EXISTS ix_descuentos_plan_plan
        ON sgetecba.descuentos_plan (plan_id, creado_en DESC);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS sgetecba.descuentos_plan;

        ALTER TABLE IF EXISTS sgetecba.pagos_estudiante
        DROP COLUMN IF EXISTS descuento_aplicado;

        ALTER TABLE IF EXISTS sgetecba.plan_pago_items
        DROP COLUMN IF EXISTS monto_descuento;

        ALTER TABLE IF EXISTS sgetecba.planes_pago_estudiante
        DROP COLUMN IF EXISTS total_descuento;
        """
    )
