from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ADMIN_ONLY, PARAMETROS_READ_ROLES
from app.realtime.service import ACADEMIC_ROLE_CODES, emit_entity_event
from app.schemas.parametros_institucionales import (
    ParametroInstitucionalRead,
    ParametroInstitucionalUpdate,
)

router = APIRouter()

_SELECT_PARAMETRO = """
    SELECT id, clave, valor, tipo, descripcion, modificable
    FROM sgetecba.parametros_institucionales
"""


# ── GET /parametros-institucionales ───────────────────────────────────────────
@router.get("", response_model=list[ParametroInstitucionalRead])
def listar_parametros(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*PARAMETROS_READ_ROLES)),
) -> list[ParametroInstitucionalRead]:
    rows = db.execute(
        text(f"{_SELECT_PARAMETRO} ORDER BY clave")
    ).mappings().all()
    return [ParametroInstitucionalRead(**dict(r)) for r in rows]


# ── GET /parametros-institucionales/{clave} ───────────────────────────────────
@router.get("/{clave}", response_model=ParametroInstitucionalRead)
def obtener_parametro(
    clave: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*PARAMETROS_READ_ROLES)),
) -> ParametroInstitucionalRead:
    row = db.execute(
        text(f"{_SELECT_PARAMETRO} WHERE clave = :clave"),
        {"clave": clave},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Parámetro '{clave}' no encontrado.")
    return ParametroInstitucionalRead(**dict(row))


# ── PATCH /parametros-institucionales/{clave} — solo ADMIN ────────────────────
@router.patch("/{clave}", response_model=ParametroInstitucionalRead)
def actualizar_parametro(
    clave: str,
    data: ParametroInstitucionalUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> ParametroInstitucionalRead:
    row = db.execute(
        text(f"{_SELECT_PARAMETRO} WHERE clave = :clave"),
        {"clave": clave},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Parámetro '{clave}' no encontrado.")
    if not row["modificable"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"El parámetro '{clave}' está marcado como no modificable.",
        )

    updated = db.execute(
        text("""
            UPDATE sgetecba.parametros_institucionales
            SET valor = :valor, actualizado_en = NOW()
            WHERE clave = :clave
            RETURNING id, clave, valor, tipo, descripcion, modificable
        """),
        {"valor": data.valor, "clave": clave},
    ).mappings().first()

    db.commit()
    emit_entity_event(
        entity="parametro_institucional", action="updated", record_id=updated["id"],
        user_id=current_user["user_id"], module="parametros-institucionales",
        payload={"clave": clave, "valor": data.valor},
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return ParametroInstitucionalRead(**dict(updated))
