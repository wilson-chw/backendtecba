from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import inspect, text

from app.core.database import SessionLocal, engine
from app.core.security import get_password_hash


@dataclass(frozen=True)
class RoleFixture:
    key: str
    code: str
    name: str
    description: str


@dataclass(frozen=True)
class UserFixture:
    username: str
    password: str
    full_name: str
    role_key: str | None = None
    email: str | None = None


ROLE_FIXTURES = [
    RoleFixture(
        key="admin",
        code="ADMIN",
        name="Administrador",
        description="Acceso administrativo completo al sistema.",
    ),
    RoleFixture(
        key="user",
        code="USUARIO",
        name="Usuario",
        description="Acceso operativo basico para pruebas iniciales.",
    ),
]

USER_FIXTURES = [
    UserFixture(
        username="admin",
        password="Admin123*",
        full_name="Administrador del Sistema",
        role_key="admin",
        email="admin@sgetecba.local",
    ),
    UserFixture(
        username="admin.academico",
        password="AdminAcad123*",
        full_name="Administrador Academico",
        role_key="admin",
        email="admin.academico@sgetecba.local",
    ),
    UserFixture(
        username="admin.operaciones",
        password="AdminOps123*",
        full_name="Administrador de Operaciones",
        role_key="admin",
        email="admin.operaciones@sgetecba.local",
    ),
    UserFixture(
        username="admin.soporte",
        password="AdminSoporte123*",
        full_name="Administrador de Soporte",
        role_key="admin",
        email="admin.soporte@sgetecba.local",
    ),
    UserFixture(
        username="usuario",
        password="Usuario123*",
        full_name="Usuario de Prueba",
        role_key="user",
        email="usuario@sgetecba.local",
    ),
]


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _pick_first(options: list[str], available: set[str]) -> str | None:
    for option in options:
        if option in available:
            return option
    return None


def _build_layout() -> dict[str, str | None]:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if "usuarios" not in tables:
        raise RuntimeError("No se encontro la tabla `usuarios` en la base de datos configurada.")

    user_columns = {column["name"] for column in inspector.get_columns("usuarios")}
    role_columns = {column["name"] for column in inspector.get_columns("roles")} if "roles" in tables else set()
    user_role_columns = (
        {column["name"] for column in inspector.get_columns("usuario_roles")} if "usuario_roles" in tables else set()
    )

    layout = {
        "username": _pick_first(["usuario_login", "username", "nombre_usuario"], user_columns),
        "full_name": _pick_first(["nombre_completo", "nombre"], user_columns),
        "password_hash": _pick_first(["password_hash", "hash_contrasena"], user_columns),
        "email": _pick_first(["correo", "email"], user_columns),
        "role_id": _pick_first(["role_id", "rol_id"], user_columns),
        "user_active": _pick_first(["activo", "is_active"], user_columns),
        "role_code": _pick_first(["codigo"], role_columns),
        "role_name": _pick_first(["nombre"], role_columns),
        "role_description": _pick_first(["descripcion"], role_columns),
        "role_active": _pick_first(["activo"], role_columns),
        "user_role_user_id": _pick_first(["usuario_id", "user_id"], user_role_columns),
        "user_role_role_id": _pick_first(["rol_id", "role_id"], user_role_columns),
    }

    if not layout["username"] or not layout["password_hash"]:
        raise RuntimeError("La tabla `usuarios` no tiene columnas compatibles para login con hash seguro.")

    return layout


def _ensure_role(session, layout: dict[str, str | None], fixture: RoleFixture) -> int | None:
    if not layout["role_name"]:
        return None

    lookup_column = layout["role_code"] or layout["role_name"]
    lookup_value = fixture.code if layout["role_code"] else fixture.name
    role_id = session.execute(
        text(
            "SELECT id FROM roles WHERE UPPER(CAST("
            + _quote_identifier(str(lookup_column))
            + " AS TEXT)) = UPPER(:lookup_value) LIMIT 1"
        ),
        {"lookup_value": lookup_value},
    ).scalar_one_or_none()

    values: dict[str, object] = {
        str(layout["role_name"]): fixture.name,
    }
    if layout["role_code"]:
        values[str(layout["role_code"])] = fixture.code
    if layout["role_description"]:
        values[str(layout["role_description"])] = fixture.description
    if layout["role_active"]:
        values[str(layout["role_active"])] = True

    if role_id is None:
        columns_sql = ", ".join(_quote_identifier(column) for column in values)
        params_sql = ", ".join(f":{column}" for column in values)
        role_id = session.execute(
            text(f"INSERT INTO roles ({columns_sql}) VALUES ({params_sql}) RETURNING id"),
            values,
        ).scalar_one()
    elif values:
        set_sql = ", ".join(f"{_quote_identifier(column)} = :{column}" for column in values)
        params = {**values, "role_id_value": role_id}
        session.execute(
            text(f"UPDATE roles SET {set_sql} WHERE id = :role_id_value"),
            params,
        )

    return int(role_id)


def _ensure_user(session, layout: dict[str, str | None], fixture: UserFixture, role_id: int | None) -> None:
    username_column = str(layout["username"])
    user_id = session.execute(
        text(
            "SELECT id FROM usuarios WHERE UPPER(CAST("
            + _quote_identifier(username_column)
            + " AS TEXT)) = UPPER(:username) LIMIT 1"
        ),
        {"username": fixture.username},
    ).scalar_one_or_none()

    values: dict[str, object] = {
        username_column: fixture.username,
        str(layout["password_hash"]): get_password_hash(fixture.password),
    }
    if layout["full_name"]:
        values[str(layout["full_name"])] = fixture.full_name
    if layout["email"] and fixture.email:
        values[str(layout["email"])] = fixture.email
    if layout["user_active"]:
        values[str(layout["user_active"])] = True
    if layout["role_id"] and role_id is not None:
        values[str(layout["role_id"])] = role_id

    if user_id is None:
        columns_sql = ", ".join(_quote_identifier(column) for column in values)
        params_sql = ", ".join(f":{column}" for column in values)
        user_id = session.execute(
            text(f"INSERT INTO usuarios ({columns_sql}) VALUES ({params_sql}) RETURNING id"),
            values,
        ).scalar_one()
    elif values:
        set_sql = ", ".join(f"{_quote_identifier(column)} = :{column}" for column in values)
        params = {**values, "user_id_value": user_id}
        session.execute(
            text(f"UPDATE usuarios SET {set_sql} WHERE id = :user_id_value"),
            params,
        )

    if (
        role_id is not None
        and layout["user_role_user_id"]
        and layout["user_role_role_id"]
        and layout["role_id"] is None
    ):
        existing_link = session.execute(
            text(
                "SELECT id FROM usuario_roles WHERE "
                + _quote_identifier(str(layout["user_role_user_id"]))
                + " = :user_id_value AND "
                + _quote_identifier(str(layout["user_role_role_id"]))
                + " = :role_id_value LIMIT 1"
            ),
            {"user_id_value": user_id, "role_id_value": role_id},
        ).scalar_one_or_none()
        if existing_link is None:
            session.execute(
                text(
                    "INSERT INTO usuario_roles ("
                    + _quote_identifier(str(layout["user_role_user_id"]))
                    + ", "
                    + _quote_identifier(str(layout["user_role_role_id"]))
                    + ") VALUES (:user_id_value, :role_id_value)"
                ),
                {"user_id_value": user_id, "role_id_value": role_id},
            )


def main() -> None:
    layout = _build_layout()
    role_ids: dict[str, int | None] = {}

    with SessionLocal() as session:
        for role_fixture in ROLE_FIXTURES:
            role_ids[role_fixture.key] = _ensure_role(session, layout, role_fixture)

        for user_fixture in USER_FIXTURES:
            _ensure_user(session, layout, user_fixture, role_ids.get(user_fixture.role_key or ""))

        session.commit()

    print("Usuarios iniciales creados o actualizados correctamente.")
    for user_fixture in USER_FIXTURES:
        print(f"- {user_fixture.username} / {user_fixture.password}")


if __name__ == "__main__":
    main()
