from fastapi import HTTPException, status
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.database import engine
from app.core.security import create_access_token, verify_password
from app.schemas.auth import TokenResponse, UserSummary

_AUTH_MAPPING: dict[str, str | None] | None = None


def reset_auth_mapping() -> None:
    global _AUTH_MAPPING
    _AUTH_MAPPING = None


def _resolve_auth_mapping() -> dict[str, str | None]:
    global _AUTH_MAPPING
    if _AUTH_MAPPING is not None:
        return _AUTH_MAPPING

    inspector = inspect(engine)
    user_columns = {col["name"] for col in inspector.get_columns("usuarios", schema="sgetecba")}
    tables = set(inspector.get_table_names(schema="sgetecba"))
    role_columns = {col["name"] for col in inspector.get_columns("roles", schema="sgetecba")} if "roles" in tables else set()
    user_role_columns = (
        {col["name"] for col in inspector.get_columns("usuario_roles", schema="sgetecba")}
        if "usuario_roles" in tables
        else set()
    )

    mapping: dict[str, str | None] = {
        "id": "id" if "id" in user_columns else "usuario_id" if "usuario_id" in user_columns else None,
        "username": (
            "usuario_login"
            if "usuario_login" in user_columns
            else "username"
            if "username" in user_columns
            else "nombre_usuario"
            if "nombre_usuario" in user_columns
            else None
        ),
        "full_name": (
            "nombre_completo"
            if "nombre_completo" in user_columns
            else "nombre"
            if "nombre" in user_columns
            else None
        ),
        "role_id": "role_id" if "role_id" in user_columns else "rol_id" if "rol_id" in user_columns else None,
        "password_hash": (
            "password_hash"
            if "password_hash" in user_columns
            else "hash_contrasena"
            if "hash_contrasena" in user_columns
            else None
        ),
        "is_active": (
            "activo"
            if "activo" in user_columns
            else "is_active"
            if "is_active" in user_columns
            else None
        ),
        "deleted_at": "eliminado_en" if "eliminado_en" in user_columns else None,
        "role_name": (
            "nombre"
            if "nombre" in role_columns
            else "descripcion"
            if "descripcion" in role_columns
            else None
        ),
        "role_code": (
            "codigo"
            if "codigo" in role_columns
            else "code"
            if "code" in role_columns
            else None
        ),
        "user_role_table": "usuario_roles" if "usuario_roles" in tables else None,
        "user_role_user_id": (
            "usuario_id"
            if "usuario_id" in user_role_columns
            else "user_id"
            if "user_id" in user_role_columns
            else None
        ),
        "user_role_role_id": (
            "rol_id"
            if "rol_id" in user_role_columns
            else "role_id"
            if "role_id" in user_role_columns
            else None
        ),
    }

    if not mapping["id"] or not mapping["username"]:
        raise RuntimeError("La tabla usuarios no tiene una estructura compatible para autenticacion.")

    _AUTH_MAPPING = mapping
    return _AUTH_MAPPING


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _authenticate_docente_by_email(db: Session, email: str, password: str) -> TokenResponse | None:
    rows = db.execute(
        text("""
            SELECT u.id AS auth_id,
                   u.nombre_usuario AS auth_username,
                   u.nombre_completo AS auth_full_name,
                   u.hash_contrasena AS auth_password_hash,
                   r.id AS auth_role_id,
                   r.nombre AS auth_role_name,
                   r.codigo AS auth_role_code
            FROM sgetecba.docentes d
            JOIN sgetecba.usuarios u ON u.id = d.usuario_id
            JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            JOIN sgetecba.roles r ON r.id = ur.rol_id AND UPPER(r.codigo) = 'DOCENTE'
            WHERE d.eliminado_en IS NULL
              AND COALESCE(d.activo, TRUE) = TRUE
              AND u.eliminado_en IS NULL
              AND COALESCE(u.activo, TRUE) = TRUE
              AND (
                  LOWER(TRIM(COALESCE(d.correo, ''))) = LOWER(:email)
                  OR LOWER(TRIM(COALESCE(u.correo, ''))) = LOWER(:email)
                  OR LOWER(TRIM(COALESCE(u.nombre_usuario, ''))) = LOWER(:email)
              )
            LIMIT 2
        """),
        {"email": email.strip()},
    ).mappings().all()

    if not rows:
        return None

    if len(rows) != 1:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

    row = rows[0]
    password_hash = row.get("auth_password_hash")
    password_valida = bool(password_hash) and (
        verify_password(password, password_hash)
        or verify_password(password.strip(), password_hash)
        or verify_password(password.strip().lower(), password_hash)
    )
    if not password_valida:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

    role_code = str(row.get("auth_role_code") or "DOCENTE").upper()
    role_name = str(row.get("auth_role_name") or "Docente")
    token = create_access_token(
        subject=email,
        extra_claims={
            "user_id": row.get("auth_id"),
            "role": row.get("auth_role_id"),
            "role_code": role_code,
            "role_name": role_name,
        },
    )
    return TokenResponse(
        access_token=token,
        user=UserSummary(
            id=row.get("auth_id"),
            usuario_login=email,
            nombre_completo=str(row.get("auth_full_name") or row.get("auth_username") or email),
            role_id=row.get("auth_role_id"),
            rol_codigo=role_code,
            rol_nombre=role_name,
            permisos=[],
        ),
    )


def authenticate_user(db: Session, username: str, password: str) -> TokenResponse:
    clean_username = username.strip()
    if "@" in clean_username:
        docente_response = _authenticate_docente_by_email(db, clean_username, password)
        if docente_response:
            return docente_response

    mapping = _resolve_auth_mapping()
    id_column = _quote_identifier(str(mapping["id"]))
    username_column = _quote_identifier(str(mapping["username"]))

    selected_columns = [
        f"u.{id_column} AS auth_id",
        f"u.{username_column} AS auth_username",
        (
            f"u.{_quote_identifier(str(mapping['full_name']))} AS auth_full_name"
            if mapping["full_name"]
            else "NULL AS auth_full_name"
        ),
        (
            f"u.{_quote_identifier(str(mapping['password_hash']))} AS auth_password_hash"
            if mapping["password_hash"]
            else "NULL AS auth_password_hash"
        ),
    ]

    if mapping["role_id"]:
        direct_role_column = _quote_identifier(str(mapping["role_id"]))
        selected_columns.append(f"u.{direct_role_column} AS auth_role_id")
        if mapping["role_name"]:
            role_name_column = _quote_identifier(str(mapping["role_name"]))
            selected_columns.append(
                "(SELECT r."
                + role_name_column
                + " FROM sgetecba.roles r WHERE r.id = u."
                + direct_role_column
                + " LIMIT 1) AS auth_role_name"
            )
        else:
            selected_columns.append("NULL AS auth_role_name")
        if mapping["role_code"]:
            role_code_column = _quote_identifier(str(mapping["role_code"]))
            selected_columns.append(
                "(SELECT r."
                + role_code_column
                + " FROM sgetecba.roles r WHERE r.id = u."
                + direct_role_column
                + " LIMIT 1) AS auth_role_code"
            )
        else:
            selected_columns.append("NULL AS auth_role_code")
    elif mapping["user_role_table"] and mapping["user_role_user_id"] and mapping["user_role_role_id"]:
        user_role_table = _quote_identifier(str(mapping["user_role_table"]))
        user_role_user_id = _quote_identifier(str(mapping["user_role_user_id"]))
        user_role_role_id = _quote_identifier(str(mapping["user_role_role_id"]))
        selected_columns.append(
            "(SELECT ur."
            + user_role_role_id
            + " FROM sgetecba."
            + user_role_table
            + " ur WHERE ur."
            + user_role_user_id
            + " = u."
            + id_column
            + " ORDER BY ur."
            + user_role_role_id
            + " LIMIT 1) AS auth_role_id"
        )
        if mapping["role_name"]:
            role_name_column = _quote_identifier(str(mapping["role_name"]))
            selected_columns.append(
                "(SELECT r."
                + role_name_column
                + " FROM sgetecba."
                + user_role_table
                + " ur JOIN sgetecba.roles r ON r.id = ur."
                + user_role_role_id
                + " WHERE ur."
                + user_role_user_id
                + " = u."
                + id_column
                + " ORDER BY ur."
                + user_role_role_id
                + " LIMIT 1) AS auth_role_name"
            )
        else:
            selected_columns.append("NULL AS auth_role_name")
        if mapping["role_code"]:
            role_code_column = _quote_identifier(str(mapping["role_code"]))
            selected_columns.append(
                "(SELECT r."
                + role_code_column
                + " FROM sgetecba."
                + user_role_table
                + " ur JOIN sgetecba.roles r ON r.id = ur."
                + user_role_role_id
                + " WHERE ur."
                + user_role_user_id
                + " = u."
                + id_column
                + " ORDER BY ur."
                + user_role_role_id
                + " LIMIT 1) AS auth_role_code"
            )
        else:
            selected_columns.append("NULL AS auth_role_code")
    else:
        selected_columns.extend(["NULL AS auth_role_id", "NULL AS auth_role_name", "NULL AS auth_role_code"])

    where_clauses = [f"UPPER(CAST(u.{username_column} AS TEXT)) = UPPER(:username)"]
    if mapping["is_active"]:
        where_clauses.append(f"COALESCE(u.{_quote_identifier(str(mapping['is_active']))}, TRUE) = TRUE")
    if mapping["deleted_at"]:
        where_clauses.append(f"u.{_quote_identifier(str(mapping['deleted_at']))} IS NULL")

    sql = text(
        "SELECT "
        + ", ".join(selected_columns)
        + " FROM sgetecba.usuarios u WHERE "
        + " AND ".join(where_clauses)
        + " LIMIT 1"
    )
    row = db.execute(sql, {"username": clean_username}).mappings().first()

    if not row:
        clean_user = username.strip()
        est_sql = text("""
            SELECT id, cedula_identidad, emision_ci, correo_institucional, correo,
                   codigo_estudiante, nombre_completo, activo
            FROM sgetecba.estudiantes
            WHERE eliminado_en IS NULL
              AND activo = TRUE
              AND (
                LOWER(TRIM(COALESCE(correo_institucional, ''))) = LOWER(:clean_user)
                OR LOWER(TRIM(COALESCE(correo, ''))) = LOWER(:clean_user)
                OR LOWER(TRIM(COALESCE(codigo_estudiante, ''))) = LOWER(:clean_user)
                OR TRIM(COALESCE(cedula_identidad, '')) = :clean_user
              )
            LIMIT 1
        """)
        est_row = db.execute(est_sql, {"clean_user": clean_user}).mappings().first()
        if not est_row:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

        ci_str = str(est_row.get("cedula_identidad") or "").strip()
        pwd_str = str(password or "").strip()
        emision = str(est_row.get("emision_ci") or "").strip().upper()

        is_valid_pwd = False
        if ci_str and pwd_str:
            if pwd_str == ci_str:
                is_valid_pwd = True
            elif emision and (
                pwd_str.upper() == f"{ci_str}-{emision}"
                or pwd_str.upper() == f"{ci_str} {emision}"
                or pwd_str.upper() == f"{ci_str}{emision}"
            ):
                is_valid_pwd = True

        if not is_valid_pwd:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

        # Validar que el estudiante esté registrado, activo y matriculado
        mat_sql = text("""
            SELECT m.id, m.numero_matricula, m.periodo_academico_id, m.carrera_id
            FROM sgetecba.matriculaciones m
            WHERE m.estudiante_id = :estudiante_id
              AND m.activo = TRUE
              AND m.eliminado_en IS NULL
            ORDER BY m.id DESC
            LIMIT 1
        """)
        mat_row = db.execute(mat_sql, {"estudiante_id": est_row["id"]}).mappings().first()
        if not mat_row:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acceso restringido: Solo los estudiantes inscritos y matriculados pueden acceder al portal. Comuníquese con Secretaría o Admisiones.",
            )

        user_login = str(est_row.get("correo_institucional") or est_row.get("correo") or est_row.get("codigo_estudiante") or ci_str)
        token = create_access_token(
            subject=user_login,
            extra_claims={
                "user_id": est_row.get("id"),
                "estudiante_id": est_row.get("id"),
                "role": 8,
                "role_code": "ESTUDIANTE",
                "role_name": "Estudiante",
            },
        )
        return TokenResponse(
            access_token=token,
            user=UserSummary(
                id=est_row.get("id"),
                usuario_login=user_login,
                nombre_completo=str(est_row.get("nombre_completo") or user_login),
                role_id=8,
                rol_codigo="ESTUDIANTE",
                rol_nombre="Estudiante",
                permisos=[],
            ),
        )

    password_hash = row.get("auth_password_hash")
    if not verify_password(password, password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

    role_name = str(row.get("auth_role_name")) if row.get("auth_role_name") else None
    role_code = str(row.get("auth_role_code")).upper() if row.get("auth_role_code") else None

    is_docente = db.execute(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM sgetecba.usuario_roles ur
                JOIN sgetecba.roles r ON r.id = ur.rol_id
                WHERE ur.usuario_id = :user_id
                  AND UPPER(r.codigo) = 'DOCENTE'
            )
        """),
        {"user_id": row.get("auth_id")},
    ).scalar()
    if is_docente or role_code == "DOCENTE":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

    token = create_access_token(
        subject=str(row.get("auth_username")),
        extra_claims={
            "user_id": row.get("auth_id"),
            "role": row.get("auth_role_id"),
            "role_code": role_code,
            "role_name": role_name,
        },
    )

    return TokenResponse(
        access_token=token,
        user=UserSummary(
            id=row.get("auth_id"),
            usuario_login=str(row.get("auth_username")),
            nombre_completo=str(row.get("auth_full_name") or row.get("auth_username")),
            role_id=row.get("auth_role_id"),
            rol_codigo=role_code,
            rol_nombre=role_name,
            permisos=[],
        ),
    )