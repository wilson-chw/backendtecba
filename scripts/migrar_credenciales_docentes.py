"""Migra las credenciales de acceso de los docentes.

Nueva política:
- usuario de acceso: correo institucional (docentes.correo)
- contraseña inicial: el mismo correo institucional (el docente puede
  cambiarla luego desde Docente → Mi perfil)

El script es idempotente y omite docentes cuyo correo ya esté usado como
usuario por otra cuenta.
"""

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import get_password_hash


def main() -> None:
    db = SessionLocal()
    try:
        rows = db.execute(
            text("""
                SELECT
                    d.id AS docente_id,
                    TRIM(d.correo) AS docente_correo,
                    u.id AS usuario_id
                FROM sgetecba.docentes d
                JOIN sgetecba.usuarios u ON u.id = d.usuario_id
                WHERE d.eliminado_en IS NULL
                  AND d.correo IS NOT NULL
                  AND TRIM(d.correo) <> ''
                ORDER BY d.id
            """)
        ).mappings().all()

        actualizados = 0
        omitidos: list[str] = []

        for row in rows:
            correo = str(row["docente_correo"] or "").strip().lower()
            if not correo or "@" not in correo:
                omitidos.append(f"docente {row['docente_id']}: correo inválido")
                continue

            login_tomado = db.execute(
                text("""
                    SELECT id FROM sgetecba.usuarios
                    WHERE UPPER(nombre_usuario) = UPPER(:login)
                      AND id <> :uid
                      AND eliminado_en IS NULL
                    LIMIT 1
                """),
                {"login": correo, "uid": row["usuario_id"]},
            ).scalar_one_or_none()
            if login_tomado:
                omitidos.append(
                    f"docente {row['docente_id']}: el usuario '{correo}' ya está en uso"
                )
                continue

            db.execute(
                text("""
                    UPDATE sgetecba.usuarios
                    SET nombre_usuario = :login,
                        correo = :correo,
                        hash_contrasena = :hash,
                        actualizado_en = now()
                    WHERE id = :uid
                """),
                {
                    "login": correo,
                    "correo": correo,
                    "hash": get_password_hash(correo, rounds=10),
                    "uid": row["usuario_id"],
                },
            )
            actualizados += 1

        db.commit()
        print(f"Docentes migrados: {actualizados}")
        if omitidos:
            print(f"Omitidos: {len(omitidos)}")
            for item in omitidos[:30]:
                print(" -", item)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
