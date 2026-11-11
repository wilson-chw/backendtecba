from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text

from app.core.database import SessionLocal


@dataclass(frozen=True)
class StudentFixture:
    cedula_identidad: str
    nombres: str
    apellido_paterno: str
    apellido_materno: str
    genero_codigo: str
    telefono: str
    correo: str
    estado_codigo: str
    observacion: str | None = None


STUDENT_FIXTURES = [
    StudentFixture("9100001", "Ana Lucia", "Rojas", "Mendoza", "F", "70100001", "ana.rojas@sgetecba.local", "ACTIVO"),
    StudentFixture("9100002", "Carlos Andres", "Quispe", "Lopez", "M", "70100002", "carlos.quispe@sgetecba.local", "ACTIVO"),
    StudentFixture("9100003", "Maria Fernanda", "Choque", "Flores", "F", "70100003", "maria.choque@sgetecba.local", "INSCRITO"),
    StudentFixture("9100004", "Luis Alberto", "Mamani", "Sosa", "M", "70100004", "luis.mamani@sgetecba.local", "ACTIVO"),
    StudentFixture("9100005", "Daniela", "Perez", "Vargas", "F", "70100005", "daniela.perez@sgetecba.local", "PROGRAMADO"),
    StudentFixture("9100006", "Jose Miguel", "Gutierrez", "Torrez", "M", "70100006", "jose.gutierrez@sgetecba.local", "ACTIVO"),
    StudentFixture("9100007", "Paola Andrea", "Serrano", "Rios", "F", "70100007", "paola.serrano@sgetecba.local", "INSCRITO"),
    StudentFixture("9100008", "Diego Fernando", "Arias", "Calle", "M", "70100008", "diego.arias@sgetecba.local", "ACTIVO"),
    StudentFixture("9100009", "Valeria", "Nina", "Mora", "F", "70100009", "valeria.nina@sgetecba.local", "ACTIVO"),
    StudentFixture("9100010", "Marco Antonio", "Salazar", "Pinto", "M", "70100010", "marco.salazar@sgetecba.local", "INACTIVO"),
]


def _get_catalog_map(session, table_name: str) -> dict[str, int]:
    rows = session.execute(text(f"SELECT id, codigo FROM {table_name} WHERE activo = TRUE")).fetchall()
    return {str(codigo): int(row_id) for row_id, codigo in rows}


def _student_full_name(fixture: StudentFixture) -> str:
    return " ".join(part for part in [fixture.apellido_paterno, fixture.apellido_materno, fixture.nombres] if part).strip()


def _ensure_student(session, genero_ids: dict[str, int], estado_ids: dict[str, int], fixture: StudentFixture) -> None:
    genero_id = genero_ids.get(fixture.genero_codigo)
    estado_id = estado_ids.get(fixture.estado_codigo)
    if genero_id is None:
        raise RuntimeError(f"No existe genero activo con codigo `{fixture.genero_codigo}`.")
    if estado_id is None:
        raise RuntimeError(f"No existe estado_estudiante activo con codigo `{fixture.estado_codigo}`.")

    student_id = session.execute(
        text("SELECT id FROM estudiantes WHERE cedula_identidad = :cedula_identidad AND eliminado_en IS NULL LIMIT 1"),
        {"cedula_identidad": fixture.cedula_identidad},
    ).scalar_one_or_none()

    values = {
        "cedula_identidad": fixture.cedula_identidad,
        "nombres": fixture.nombres,
        "apellido_paterno": fixture.apellido_paterno,
        "apellido_materno": fixture.apellido_materno,
        "genero_id": genero_id,
        "telefono": fixture.telefono,
        "correo": fixture.correo,
        "estado_estudiante_id": estado_id,
        "observacion": fixture.observacion,
        "activo": True,
    }

    if student_id is None:
        session.execute(
            text(
                """
                INSERT INTO estudiantes (
                    cedula_identidad,
                    nombres,
                    apellido_paterno,
                    apellido_materno,
                    genero_id,
                    telefono,
                    correo,
                    estado_estudiante_id,
                    observacion,
                    activo
                ) VALUES (
                    :cedula_identidad,
                    :nombres,
                    :apellido_paterno,
                    :apellido_materno,
                    :genero_id,
                    :telefono,
                    :correo,
                    :estado_estudiante_id,
                    :observacion,
                    :activo
                )
                """
            ),
            values,
        )
        print(f"- Creado estudiante: {_student_full_name(fixture)} ({fixture.cedula_identidad})")
    else:
        session.execute(
            text(
                """
                UPDATE estudiantes
                SET
                    nombres = :nombres,
                    apellido_paterno = :apellido_paterno,
                    apellido_materno = :apellido_materno,
                    genero_id = :genero_id,
                    telefono = :telefono,
                    correo = :correo,
                    estado_estudiante_id = :estado_estudiante_id,
                    observacion = :observacion,
                    activo = :activo
                WHERE id = :student_id
                """
            ),
            {**values, "student_id": student_id},
        )
        print(f"- Actualizado estudiante: {_student_full_name(fixture)} ({fixture.cedula_identidad})")


def main() -> None:
    with SessionLocal() as session:
        genero_ids = _get_catalog_map(session, "generos")
        estado_ids = _get_catalog_map(session, "estados_estudiante")

        for fixture in STUDENT_FIXTURES:
            _ensure_student(session, genero_ids, estado_ids, fixture)

        session.commit()

    print("Estudiantes de prueba creados o actualizados correctamente.")


if __name__ == "__main__":
    main()
