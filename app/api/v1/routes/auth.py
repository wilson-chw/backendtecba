from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import (
    ROLE_ADMIN,
    ROLE_ADMIN_CAJERA,
    ROLE_ASISTENTE_ACADEMICO,
    ROLE_CAJAS,
    ROLE_DOCENTE,
)
from app.core.security import get_password_hash, verify_password
from app.schemas.auth import (
    LoginRequest,
    MiPasswordUpdate,
    MiPerfilRead,
    MiPerfilUpdate,
    TokenResponse,
)
from app.services.auth_service import authenticate_user

router = APIRouter()

# Roles habilitados para gestionar su propio perfil y credenciales.
PERFIL_ROLES = (
    ROLE_ADMIN,
    ROLE_ASISTENTE_ACADEMICO,
    ROLE_CAJAS,
    ROLE_ADMIN_CAJERA,
)
# El docente solo puede consultar su perfil y cambiar su contraseña.
PERFIL_PASSWORD_ROLES = (*PERFIL_ROLES, ROLE_DOCENTE)


def _obtener_mi_perfil(db: Session, usuario_id: int) -> MiPerfilRead:
    row = db.execute(
        text("""
            SELECT
                u.id,
                u.nombre_usuario,
                u.nombre_completo,
                u.correo,
                u.activo,
                r.codigo AS rol_codigo,
                r.nombre AS rol_nombre
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE u.id = :uid AND u.eliminado_en IS NULL
            LIMIT 1
        """),
        {"uid": usuario_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    return MiPerfilRead(
        id=int(row["id"]),
        nombre_usuario=row["nombre_usuario"],
        nombre_completo=row["nombre_completo"],
        correo=row.get("correo"),
        activo=bool(row["activo"]),
        rol_codigo=row.get("rol_codigo"),
        rol_nombre=row.get("rol_nombre"),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return authenticate_user(db=db, username=payload.username, password=payload.password)


@router.get("/me", response_model=MiPerfilRead)
def obtener_mi_perfil(
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*PERFIL_PASSWORD_ROLES)),
) -> MiPerfilRead:
    return _obtener_mi_perfil(db, int(current_user["user_id"]))


@router.put("/me", response_model=MiPerfilRead)
def actualizar_mi_perfil(
    data: MiPerfilUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*PERFIL_ROLES)),
) -> MiPerfilRead:
    usuario_id = int(current_user["user_id"])
    payload = data.model_dump(exclude_unset=True)
    updates: dict[str, object] = {}

    if "nombre_usuario" in payload and payload["nombre_usuario"] is not None:
        nombre_usuario = str(payload["nombre_usuario"]).strip()
        if len(nombre_usuario) < 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El nombre de usuario debe tener al menos 3 caracteres.",
            )
        duplicado = db.execute(
            text(
                "SELECT id FROM sgetecba.usuarios "
                "WHERE UPPER(nombre_usuario) = UPPER(:login) "
                "AND id <> :uid AND eliminado_en IS NULL LIMIT 1"
            ),
            {"login": nombre_usuario, "uid": usuario_id},
        ).scalar_one_or_none()
        if duplicado:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El nombre de usuario ya está en uso.",
            )
        updates["nombre_usuario"] = nombre_usuario

    if "nombre_completo" in payload and payload["nombre_completo"] is not None:
        nombre_completo = str(payload["nombre_completo"]).strip()
        if not nombre_completo:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El nombre completo no puede estar vacío.",
            )
        updates["nombre_completo"] = nombre_completo

    if "correo" in payload:
        correo_raw = payload["correo"]
        correo = str(correo_raw).strip() if correo_raw is not None else ""
        if correo and ("@" not in correo or " " in correo or len(correo) > 254):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ingresá un correo electrónico válido.",
            )
        updates["correo"] = correo or None

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No hay cambios para guardar.",
        )

    set_clause = ", ".join(f"{campo} = :{campo}" for campo in updates)
    updates["uid"] = usuario_id
    db.execute(
        text(
            f"UPDATE sgetecba.usuarios SET {set_clause}, actualizado_en = NOW() "
            "WHERE id = :uid AND eliminado_en IS NULL"
        ),
        updates,
    )
    db.commit()
    return _obtener_mi_perfil(db, usuario_id)


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_mi_password(
    data: MiPasswordUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*PERFIL_PASSWORD_ROLES)),
) -> None:
    usuario_id = int(current_user["user_id"])
    row = db.execute(
        text(
            "SELECT hash_contrasena FROM sgetecba.usuarios "
            "WHERE id = :uid AND eliminado_en IS NULL LIMIT 1"
        ),
        {"uid": usuario_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    if not verify_password(data.password_actual, row.get("hash_contrasena")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contraseña actual no es correcta.",
        )
    if verify_password(data.password_nueva, row.get("hash_contrasena")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La nueva contraseña debe ser diferente a la actual.",
        )

    db.execute(
        text(
            "UPDATE sgetecba.usuarios SET hash_contrasena = :hash, actualizado_en = NOW() "
            "WHERE id = :uid AND eliminado_en IS NULL"
        ),
        {"hash": get_password_hash(data.password_nueva), "uid": usuario_id},
    )
    db.commit()
