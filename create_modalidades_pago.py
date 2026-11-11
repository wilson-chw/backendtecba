import os
import sys
from decimal import Decimal
from sqlalchemy import text
from app.core.database import SessionLocal, engine

DDL = """
CREATE TABLE IF NOT EXISTS sgetecba.modalidades_pago (
    id BIGSERIAL PRIMARY KEY,
    carrera VARCHAR(150) NOT NULL,
    regimen VARCHAR(50),
    modalidad_pago VARCHAR(50),
    nro_cuotas INTEGER,
    costo_credito NUMERIC(10, 2),
    pago NUMERIC(10, 2) NOT NULL,
    observacion TEXT,
    tomar_en_cuenta TEXT,
    activo BOOLEAN DEFAULT TRUE,
    creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

DATA = [
    {
        "carrera": "COSTO DE ADMISIÓN",
        "regimen": None,
        "modalidad_pago": None,
        "nro_cuotas": None,
        "costo_credito": None,
        "pago": Decimal("250.00"),
        "observacion": "Para toda las carreras",
        "tomar_en_cuenta": "Este año no se cobrara",
    },
    {
        "carrera": "MATRICULA",
        "regimen": None,
        "modalidad_pago": None,
        "nro_cuotas": None,
        "costo_credito": None,
        "pago": Decimal("250.00"),
        "observacion": "Para toda las carreras",
        "tomar_en_cuenta": "Este año no se cobrara",
    },
    {
        "carrera": "COMERCIO INTERNACIONAL Y ADMINISTRACION ADUANERA",
        "regimen": "ANUAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 10,
        "costo_credito": Decimal("562.50"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera anual lleva 8 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "DISEÑO GRAFICO",
        "regimen": "ANUAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 10,
        "costo_credito": Decimal("562.50"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera anual lleva 8 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "SISTEMAS INFORMATICOS",
        "regimen": "ANUAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 10,
        "costo_credito": Decimal("562.50"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera anual lleva 8 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "FISIOTERAPIA",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("375.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 6 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "MERCADOTECNIA",
        "regimen": "ANUAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 10,
        "costo_credito": Decimal("562.50"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera anual lleva 8 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "ADMINISTRACION DE EMPRESAS",
        "regimen": "ANUAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 10,
        "costo_credito": Decimal("562.50"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera anual lleva 8 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "AUTOMATICA INDUSTRIAL",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("375.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 6 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "CONSTRUCCION CIVIL",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("375.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 6 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "CONTADURIA GENERAL",
        "regimen": "ANUAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 10,
        "costo_credito": Decimal("562.50"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera anual lleva 8 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "ELECTRONICA",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("375.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 6 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "GESTIÓN DE PETRÓLEO Y GAS",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("375.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 6 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "TELECOMUNICACIONES",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("375.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 6 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "INGLES",
        "regimen": "SEMESTRAL",
        "modalidad_pago": "MENSUAL",
        "nro_cuotas": 5,
        "costo_credito": Decimal("750.00"),
        "pago": Decimal("450.00"),
        "observacion": "Carrera semestral lleva 3 materias",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "PRACTICA EMPRESARIAL",
        "regimen": None,
        "modalidad_pago": "PRACTICA",
        "nro_cuotas": 1,
        "costo_credito": None,
        "pago": Decimal("2800.00"),
        "observacion": "Un solo pago al 2º año de la carrera",
        "tomar_en_cuenta": None,
    },
    {
        "carrera": "MODALIDAD DE GRADUACION",
        "regimen": None,
        "modalidad_pago": "PROCESO DE GRADUACION",
        "nro_cuotas": 1,
        "costo_credito": None,
        "pago": Decimal("3500.00"),
        "observacion": "Un solo pago al 3º año de la carrera",
        "tomar_en_cuenta": None,
    },
]

def main():
    with engine.begin() as conn:
        print("Creating table sgetecba.modalidades_pago if not exists...")
        conn.execute(text(DDL))
        
        # Check existing count
        cnt = conn.execute(text("SELECT COUNT(*) FROM sgetecba.modalidades_pago")).scalar()
        print(f"Current count: {cnt}")
        
        if cnt == 0:
            print("Inserting initial records for OTRAS CARRERAS...")
            insert_sql = text("""
                INSERT INTO sgetecba.modalidades_pago 
                (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta)
                VALUES (:carrera, :regimen, :modalidad_pago, :nro_cuotas, :costo_credito, :pago, :observacion, :tomar_en_cuenta)
            """)
            for row in DATA:
                conn.execute(insert_sql, row)
            print(f"Successfully inserted {len(DATA)} rows!")
        else:
            print(f"Table already has {cnt} rows. No new insert needed.")

if __name__ == "__main__":
    main()
