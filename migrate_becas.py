import os
from sqlalchemy import text
from app.core.database import engine

def migrate():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS sgetecba.tipos_beca (
                id SERIAL PRIMARY KEY,
                codigo VARCHAR(50) UNIQUE NOT NULL,
                nombre VARCHAR(150) NOT NULL,
                porcentaje_descuento NUMERIC(5, 2) NOT NULL DEFAULT 0,
                descripcion TEXT,
                activo BOOLEAN NOT NULL DEFAULT true,
                creado_en TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW(),
                actualizado_en TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW()
            );

            CREATE TABLE IF NOT EXISTS sgetecba.becas_estudiante (
                id SERIAL PRIMARY KEY,
                estudiante_id BIGINT NOT NULL REFERENCES sgetecba.estudiantes(id),
                tipo_beca_id INT NOT NULL REFERENCES sgetecba.tipos_beca(id),
                porcentaje_real NUMERIC(5, 2),
                activo BOOLEAN NOT NULL DEFAULT true,
                eliminado_en TIMESTAMP WITHOUT TIME ZONE,
                creado_en TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW(),
                actualizado_en TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW()
            );

            INSERT INTO sgetecba.tipos_beca (codigo, nombre, porcentaje_descuento, descripcion)
            VALUES
                ('COMPLETA', 'Beca Completa (100%)', 100, 'Exoneración total de aranceles'),
                ('EXCELENCIA', 'Beca Excelencia Académica', 50, 'Descuento por promedio destacado'),
                ('TRABAJO', 'Beca Trabajo / Pasantía', 40, 'Descuento por horas de apoyo institucional'),
                ('CONVENIO', 'Beca Convenio Interinstitucional', 30, 'Descuento por convenios firmados'),
                ('SOCIAL', 'Beca Apoyo Social', 25, 'Descuento por situación socioeconómica'),
                ('DEPORTIVA', 'Beca Deportiva / Cultural', 20, 'Descuento para deportistas o artistas destacados')
            ON CONFLICT (codigo) DO NOTHING;
        """))
    print("Migración de tipos_beca y becas_estudiante ejecutada con éxito.")

if __name__ == "__main__":
    migrate()
