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


def authenticate_user(db: Session, username: str, password: str) -> TokenResponse:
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
    row = db.execute(sql, {"username": username}).mappings().first()

    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

    password_hash = row.get("auth_password_hash")
    if not verify_password(password, password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales invalidas.")

    role_name = str(row.get("auth_role_name")) if row.get("auth_role_name") else None
    role_code = str(row.get("auth_role_code")).upper() if row.get("auth_role_code") else None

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