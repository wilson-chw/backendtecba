import os

env_file = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(env_file):
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())

from app.core.database import engine
from sqlalchemy import text

with engine.connect() as conn:
    # 1) Agregar columna registrado_por_id si no existe
    exists = conn.execute(text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema='sgetecba' AND table_name='estudiantes' AND column_name='registrado_por_id'"
    )).scalar()
    
    if not exists:
        conn.execute(text(
            "ALTER TABLE sgetecba.estudiantes "
            "ADD COLUMN registrado_por_id bigint REFERENCES sgetecba.usuarios(id) ON DELETE SET NULL"
        ))
        print("Columna registrado_por_id CREADA exitosamente")
    else:
        print("Columna registrado_por_id ya existe")
    
    conn.commit()

print("Migracion completada.")
