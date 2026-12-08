from fastapi import APIRouter, Depends, HTTPException, Query, status
from math import ceil
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN
from app.core.security import get_password_hash
from app.schemas.common import PageMeta, PaginatedResponse
from app.schemas.usuarios import (
    UsuarioCreate,
    UsuarioRead,
    UsuarioUpdate,
    UsuarioActivoUpdate,
    UsuarioPasswordUpdate,
)

router = APIRouter()


@router.get("/catalogos/roles")
def listar_roles(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> list[dict]:
    rows = db.execute(
        text(
            "SELECT id, codigo, nombre FROM sgetecba.roles"
            " WHERE activo = true AND codigo NOT IN (:admin, 'DOCENTE') ORDER BY nombre"
        ),
        {"admin": ROLE_ADMIN},
    ).mappings().all()
    return [{"id": r["id"], "codigo": r["codigo"], "nombre": r["nombre"]} for r in rows]


_SELECT_USUARIO = """
    SELECT
        u.id,
        u.nombre_usuario,
        u.nombre_completo,
        u.correo,
        u.activo,
        r.codigo  AS rol_codigo,
        r.nombre  AS rol_nombre,
        r.id      AS rol_id,
        u.creado_en,
        u.actualizado_en
    FROM sgetecba.usuarios u
    LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
    LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
    WHERE u.eliminado_en IS NULL
"""


def _serialize(row: dict) -> UsuarioRead:
    return UsuarioRead(
        id=row["id"],
        nombre_usuario=row["nombre_usuario"],
        nombre_completo=row["nombre_completo"],
        correo=row.get("correo"),
        activo=bool(row["activo"]),
        rol_id=row.get("rol_id"),
        rol_codigo=row.get("rol_codigo"),
        rol_nombre=row.get("rol_nombre"),
        creado_en=row["creado_en"],
        actualizado_en=row["actualizado_en"],
    )


@router.get("", response_model=PaginatedResponse[UsuarioRead])
def list_usuarios(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> PaginatedResponse[UsuarioRead]:
    filters = ["u.eliminado_en IS NULL", "r.codigo != 'ADMIN'", "r.codigo != 'DOCENTE'"]
    params: dict = {}

    if search and search.strip():
        filters.append("""
            (UPPER(u.nombre_usuario) LIKE UPPER(:search)
             OR UPPER(u.nombre_completo) LIKE UPPER(:search))
        """)
        params["search"] = f"%{search.strip()}%"

    where = " AND ".join(filters)

    total = db.execute(
        text(f"""
            SELECT COUNT(DISTINCT u.id)
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE {where}
        """),
        params,
    ).scalar() or 0
    total_pages = ceil(total / page_size) if total else 0

    params["offset"] = (page - 1) * page_size
    params["limit"] = page_size

    rows = db.execute(
        text(f"""
            {_SELECT_USUARIO} AND r.codigo != 'ADMIN' AND r.codigo != 'DOCENTE'
            ORDER BY u.nombre_completo ASC
            OFFSET :offset LIMIT :limit
        """),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[_serialize(r) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("/{usuario_id}", response_model=UsuarioRead)
def get_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> UsuarioRead:
    row = db.execute(
        text(f"{_SELECT_USUARIO} AND u.id = :uid AND r.codigo != 'ADMIN' LIMIT 1"),
        {"uid": usuario_id},
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    return _serialize(row)


@router.post("", response_model=UsuarioRead, status_code=status.HTTP_201_CREATED)
def crear_usuario(
    data: UsuarioCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> UsuarioRead:
    existe = db.execute(
        text("SELECT id FROM sgetecba.usuarios WHERE UPPER(nombre_usuario) = UPPER(:login) AND eliminado_en IS NULL"),
        {"login": data.nombre_usuario},
    ).scalar_one_or_none()

    if existe:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El nombre de usuario ya existe.")

    rol = db.execute(
        text("SELECT id, codigo FROM sgetecba.roles WHERE id = :rid AND activo = true LIMIT 1"),
        {"rid": data.rol_id},
    ).mappings().first()

    if not rol:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rol no válido.")

    if rol["codigo"] == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No se puede crear usuarios con rol ADMIN.")

    nuevo_id = db.execute(
        text("""
            INSERT INTO sgetecba.usuarios
                (nombre_usuario, nombre_completo, correo, hash_contrasena, activo)
            VALUES (:login, :nombre, :correo, :hash, true)
            RETURNING id
        """),
        {
            "login": data.nombre_usuario,
            "nombre": data.nombre_completo,
            "correo": data.correo,
            "hash": get_password_hash(data.password),
        },
    ).scalar_one()

    db.execute(
        text("INSERT INTO sgetecba.usuario_roles (usuario_id, rol_id) VALUES (:uid, :rid)"),
        {"uid": nuevo_id, "rid": data.rol_id},
    )

    db.commit()

    row = db.execute(
        text(f"{_SELECT_USUARIO} AND u.id = :uid LIMIT 1"),
        {"uid": nuevo_id},
    ).mappings().first()

    return _serialize(row)


@router.put("/{usuario_id}", response_model=UsuarioRead)
def actualizar_usuario(
    usuario_id: int,
    data: UsuarioUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> UsuarioRead:
    existing = db.execute(
        text("""
            SELECT u.id,
                   r.codigo AS rol_codigo,
                   EXISTS (
                       SELECT 1
                       FROM sgetecba.usuario_roles ur_doc
                       JOIN sgetecba.roles r_doc ON r_doc.id = ur_doc.rol_id
                       WHERE ur_doc.usuario_id = u.id
                         AND UPPER(r_doc.codigo) = 'DOCENTE'
                   ) AS es_docente
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE u.id = :uid AND u.eliminado_en IS NULL
            LIMIT 1
        """),
        {"uid": usuario_id},
    ).mappings().first()

    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    if existing["rol_codigo"] == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No se puede editar usuarios ADMIN.")

    campos = data.model_dump(exclude_unset=True)
    if not campos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    rol_id = campos.pop("rol_id", None)

    if campos:
        set_clause = ", ".join(f"{k} = :{k}" for k in campos)
        campos["uid"] = usuario_id
        db.execute(
            text(f"UPDATE sgetecba.usuarios SET {set_clause}, actualizado_en = NOW() WHERE id = :uid"),
            campos,
        )

    if rol_id is not None:
        rol = db.execute(
            text("SELECT id, codigo FROM sgetecba.roles WHERE id = :rid AND activo = true LIMIT 1"),
            {"rid": rol_id},
        ).mappings().first()
        if not rol:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rol no válido.")
        if rol["codigo"] == ROLE_ADMIN:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No se puede asignar rol ADMIN.")
        db.execute(
            text("DELETE FROM sgetecba.usuario_roles WHERE usuario_id = :uid"),
            {"uid": usuario_id},
        )
        db.execute(
            text("INSERT INTO sgetecba.usuario_roles (usuario_id, rol_id) VALUES (:uid, :rid)"),
            {"uid": usuario_id, "rid": rol_id},
        )

    db.commit()

    row = db.execute(
        text(f"{_SELECT_USUARIO} AND u.id = :uid LIMIT 1"),
        {"uid": usuario_id},
    ).mappings().first()

    return _serialize(row)


@router.patch("/{usuario_id}/activo", response_model=UsuarioRead)
def toggle_activo(
    usuario_id: int,
    data: UsuarioActivoUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> UsuarioRead:
    existing = db.execute(
        text("""
            SELECT u.id, r.codigo AS rol_codigo
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE u.id = :uid AND u.eliminado_en IS NULL
            LIMIT 1
        """),
        {"uid": usuario_id},
    ).mappings().first()

    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    if existing["rol_codigo"] == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No se puede suspender usuarios ADMIN.")

    db.execute(
        text("UPDATE sgetecba.usuarios SET activo = :activo, actualizado_en = NOW() WHERE id = :uid"),
        {"activo": data.activo, "uid": usuario_id},
    )
    db.commit()

    row = db.execute(
        text(f"{_SELECT_USUARIO} AND u.id = :uid LIMIT 1"),
        {"uid": usuario_id},
    ).mappings().first()

    return _serialize(row)


@router.patch("/{usuario_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_password(
    usuario_id: int,
    data: UsuarioPasswordUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    existing = db.execute(
        text("""
            SELECT u.id, r.codigo AS rol_codigo
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE u.id = :uid AND u.eliminado_en IS NULL
            LIMIT 1
        """),
        {"uid": usuario_id},
    ).mappings().first()

    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    if existing["rol_codigo"] == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No se puede cambiar la contraseña de usuarios ADMIN.")
    if existing["es_docente"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El acceso docente usa la C.I. registrada como contraseña. Actualice la C.I. desde la ficha del docente.",
        )

    db.execute(
        text("UPDATE sgetecba.usuarios SET hash_contrasena = :hash, actualizado_en = NOW() WHERE id = :uid"),
        {"hash": get_password_hash(data.password), "uid": usuario_id},
    )
    db.commit()


@router.delete("/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    existing = db.execute(
        text("""
            SELECT u.id, r.codigo AS rol_codigo
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE u.id = :uid AND u.eliminado_en IS NULL
            LIMIT 1
        """),
        {"uid": usuario_id},
    ).mappings().first()

    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    if existing["rol_codigo"] == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No se puede eliminar usuarios ADMIN.")

    db.execute(
        text("UPDATE sgetecba.usuarios SET eliminado_en = NOW(), activo = false WHERE id = :uid"),
        {"uid": usuario_id},
    )
    db.commit()