"""Create turnos_caja table and link with pagos_estudiante.

Revision ID: 20261120_0004
Revises: 20261119_0003
Create Date: 2026-11-20
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261120_0004"
down_revision: Union[str, None] = "20261119_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Crear tabla turnos_caja
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sgetecba.turnos_caja (
            id BIGSERIAL PRIMARY KEY,
            usuario_id BIGINT NOT NULL REFERENCES sgetecba.usuarios(id) ON DELETE RESTRICT,
            fecha DATE NOT NULL DEFAULT CURRENT_DATE,
            hora_apertura TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            hora_cierre TIMESTAMP WITH TIME ZONE NULL,
            fecha_apertura TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            fecha_cierre TIMESTAMP WITH TIME ZONE NULL,
            monto_inicial NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_efectivo_cobrado NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_efectivo_esperado NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_efectivo_real NUMERIC(12, 2) NULL,
            diferencia NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            diferencia_efectivo NUMERIC(12, 2) NULL,
            saldo_esperado_efectivo NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_qr NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_qr_cobrado NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_transferencia NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_transferencia_cobrado NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_otros_cobrado NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            total_recaudado NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            cantidad_transacciones INTEGER NOT NULL DEFAULT 0,
            total_transacciones INTEGER NOT NULL DEFAULT 0,
            estado VARCHAR(20) NOT NULL DEFAULT 'ABIERTO',
            observacion_apertura TEXT NULL,
            observacion_cierre TEXT NULL,
            cerrado_por_id BIGINT NULL REFERENCES sgetecba.usuarios(id) ON DELETE SET NULL,
            creado_en TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            actualizado_en TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        );
        """
    )

    # 2. Agregar columna turno_caja_id a pagos_estudiante si no existe
    op.execute(
        """
        ALTER TABLE sgetecba.pagos_estudiante 
        ADD COLUMN IF NOT EXISTS turno_caja_id BIGINT REFERENCES sgetecba.turnos_caja(id) ON DELETE SET NULL;
        """
    )

    # 3. Índices de optimización
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_turnos_caja_usuario_estado 
            ON sgetecba.turnos_caja(usuario_id, estado);

        CREATE INDEX IF NOT EXISTS idx_turnos_caja_fecha 
            ON sgetecba.turnos_caja(fecha);

        CREATE INDEX IF NOT EXISTS idx_pagos_estudiante_turno 
            ON sgetecba.pagos_estudiante(turno_caja_id);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE sgetecba.pagos_estudiante DROP COLUMN IF EXISTS turno_caja_id;
        DROP TABLE IF EXISTS sgetecba.turnos_caja CASCADE;
        """
    )
