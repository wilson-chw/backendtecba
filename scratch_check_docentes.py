from app.core.database import SessionLocal
from sqlalchemy import text

def main():
    db = SessionLocal()
    try:
        # Check docentes count and columns
        res = db.execute(text("""
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_schema='sgetecba' AND table_name='docentes'
            ORDER BY ordinal_position
        """))
        print("DOCENTES COLUMNS:")
        for r in res.fetchall():
            print(f"  {r[0]}: {r[1]}")

        res = db.execute(text("SELECT count(*) FROM sgetecba.docentes"))
        print(f"Total docentes in sgetecba.docentes: {res.scalar()}")

        # Check usuarios columns
        res = db.execute(text("""
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_schema='sgetecba' AND table_name='usuarios'
            ORDER BY ordinal_position
        """))
        print("\nUSUARIOS COLUMNS:")
        for r in res.fetchall():
            print(f"  {r[0]}: {r[1]}")

        # Check usuarios with rol DOCENTE
        res = db.execute(text("""
            SELECT count(*) 
            FROM sgetecba.usuarios u
            JOIN sgetecba.roles r ON u.rol_id = r.id
            WHERE r.codigo = 'DOCENTE'
        """))
        print(f"\nTotal usuarios with rol='DOCENTE': {res.scalar()}")

        # Sample usuarios docentes
        res = db.execute(text("""
            SELECT u.id, u.usuario_login, u.nombres, u.apellidos, u.email, u.ci
            FROM sgetecba.usuarios u
            JOIN sgetecba.roles r ON u.rol_id = r.id
            WHERE r.codigo = 'DOCENTE'
            LIMIT 5
        """))
        print("\nSAMPLE DOCENTES FROM USUARIOS:")
        for r in res.fetchall():
            print(r)
    finally:
        db.close()

if __name__ == "__main__":
    main()
