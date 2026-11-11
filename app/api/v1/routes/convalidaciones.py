from math import ceil
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ROLE_ADMIN
from app.schemas.common import PageMeta, PaginatedResponse

router = APIRouter()

_ROLES = ACADEMIC_READ_ROLES
_ROLES_ADMIN = (ROLE_ADMIN,)

_SELECT_CONV = """
    SELECT
        cv.id,
        cv.estudiante_id,
        e.nombre_completo       AS estudiante_nombre,
        e.codigo_estudiante,
        cv.institucion_origen,
        cv.carrera_origen,
        cv.ciudad_origen,
        cv.pais_origen,
        cv.estado,
        cv.observacion,
        cv.aprobado_por,
        u.nombre_completo       AS aprobado_por_nombre,
        cv.aprobado_en,
        cv.activo,
        cv.creado_en,
        cv.actualizado_en
    FROM sgetecba.convalidaciones cv
    JOIN sgetecba.estudiantes e ON e.id = cv.estudiante_id
    LEFT JOIN sgetecba.usuarios u ON u.id = cv.aprobado_por
    WHERE cv.eliminado_en IS NULL
"""

_SELECT_DETALLE = """
    SELECT
        dc.id,
        dc.convalidacion_id,
        dc.nombre_asignatura_origen,
        dc.asignatura_id,
        a.nombre                AS asignatura_nombre,
        dc.nota_origen,
        dc.estado,
        dc.observacion,
        dc.creado_en
    FROM sgetecba.detalle_convalidaciones dc
    LEFT JOIN sgetecba.asignaturas a ON a.id = dc.asignatura_id
"""


@router.get("", response_model=PaginatedResponse[dict])
def listar_convalidaciones(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    estudiante_id: int | None = Query(default=None),
    estado: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> PaginatedResponse[dict]:
    filters = ""
    params: dict = {}

    if estudiante_id is not None:
        filters += " AND cv.estudiante_id = :estudiante_id"
        params["estudiante_id"] = estudiante_id
    if estado is not None:
        filters += " AND cv.estado = :estado"
        params["estado"] = estado.upper()

    total = db.execute(
        text(f"SELECT COUNT(*) FROM sgetecba.convalidaciones cv WHERE cv.eliminado_en IS NULL{filters}"),
        params,
    ).scalar() or 0

    params["offset"] = (page - 1) * page_size
    params["limit"] = page_size
    rows = db.execute(
        text(f"{_SELECT_CONV}{filters} ORDER BY cv.creado_en DESC OFFSET :offset LIMIT :limit"),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[dict(r) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=ceil(total / page_size) if total else 0),
    )


@router.get("/{conv_id}")
def obtener_convalidacion(
    conv_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> dict:
    row = db.execute(
        text(f"{_SELECT_CONV} AND cv.id = :id"),
        {"id": conv_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Convalidación no encontrada.")

    detalles = db.execute(
        text(f"{_SELECT_DETALLE} WHERE dc.convalidacion_id = :id ORDER BY dc.id"),
        {"id": conv_id},
    ).mappings().all()

    result = dict(row)
    result["detalles"] = [dict(d) for d in detalles]
    return result


@router.post("", status_code=status.HTTP_201_CREATED)
def crear_convalidacion(
    estudiante_id: int,
    institucion_origen: str,
    carrera_origen: str | None = None,
    ciudad_origen: str | None = None,
    pais_origen: str = "Bolivia",
    observacion: str | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    est = db.execute(
        text("SELECT id FROM sgetecba.estudiantes WHERE id = :id AND eliminado_en IS NULL"),
        {"id": estudiante_id},
    ).first()
    if not est:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.convalidaciones
                (estudiante_id, institucion_origen, carrera_origen, ciudad_origen,
                 pais_origen, estado, observacion, activo, creado_en, actualizado_en)
            VALUES
                (:eid, :inst, :carr, :ciudad, :pais, 'PENDIENTE', :obs, true, NOW(), NOW())
            RETURNING id
        """),
        {
            "eid": estudiante_id,
            "inst": institucion_origen,
            "carr": carrera_origen,
            "ciudad": ciudad_origen,
            "pais": pais_origen,
            "obs": observacion,
        },
    ).scalar_one()
    db.commit()

    row = db.execute(
        text(f"{_SELECT_CONV} AND cv.id = :id"),
        {"id": new_id},
    ).mappings().first()
    result = dict(row)
    result["detalles"] = []
    return result


@router.patch("/{conv_id}/estado")
def cambiar_estado_convalidacion(
    conv_id: int,
    estado: str,
    observacion: str | None = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    estado = estado.upper()
    if estado not in ("APROBADA", "RECHAZADA", "PENDIENTE"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Estado inválido. Use APROBADA, RECHAZADA o PENDIENTE.")

    conv = db.execute(
        text("SELECT id, estado FROM sgetecba.convalidaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": conv_id},
    ).mappings().first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Convalidación no encontrada.")

    aprobado_por = current_user["user_id"] if estado == "APROBADA" else None
    aprobado_en = "NOW()" if estado == "APROBADA" else "NULL"

    db.execute(
        text(f"""
            UPDATE sgetecba.convalidaciones
            SET estado = :estado,
                observacion = COALESCE(:obs, observacion),
                aprobado_por = :aprobado_por,
                aprobado_en = {aprobado_en},
                actualizado_en = NOW()
            WHERE id = :id
        """),
        {"estado": estado, "obs": observacion, "aprobado_por": aprobado_por, "id": conv_id},
    )

    if estado == "APROBADA":
        _crear_inscripciones_convalidadas(db, conv_id, current_user["user_id"])

    db.commit()

    row = db.execute(
        text(f"{_SELECT_CONV} AND cv.id = :id"),
        {"id": conv_id},
    ).mappings().first()
    result = dict(row)
    detalles = db.execute(
        text(f"{_SELECT_DETALLE} WHERE dc.convalidacion_id = :id ORDER BY dc.id"),
        {"id": conv_id},
    ).mappings().all()
    result["detalles"] = [dict(d) for d in detalles]
    return result


def _crear_inscripciones_convalidadas(db: Session, conv_id: int, usuario_id: int) -> None:
    """Al aprobar la convalidación, crea inscripciones CONVALIDADA para cada detalle aprobado."""
    estado_conv = db.execute(
        text("SELECT id FROM sgetecba.estados_inscripcion WHERE codigo = 'CONVALIDADA' LIMIT 1")
    ).scalar_one_or_none()
    if not estado_conv:
        return

    conv = db.execute(
        text("SELECT estudiante_id FROM sgetecba.convalidaciones WHERE id = :id"),
        {"id": conv_id},
    ).mappings().first()

    detalles = db.execute(
        text("""
            SELECT dc.id, dc.asignatura_id
            FROM sgetecba.detalle_convalidaciones dc
            WHERE dc.convalidacion_id = :id
              AND dc.estado = 'APROBADA'
              AND dc.asignatura_id IS NOT NULL
        """),
        {"id": conv_id},
    ).mappings().all()

    for det in detalles:
        oferta = db.execute(
            text("""
                SELECT oa.id FROM sgetecba.ofertas_asignaturas oa
                JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
                WHERE oa.asignatura_id = :asig_id
                  AND oa.eliminado_en IS NULL
                ORDER BY pa.fecha_inicio DESC NULLS LAST
                LIMIT 1
            """),
            {"asig_id": det["asignatura_id"]},
        ).first()
        if not oferta:
            continue

        ya_existe = db.execute(
            text("""
                SELECT id FROM sgetecba.inscripciones
                WHERE estudiante_id = :eid
                  AND oferta_asignatura_id = :oid
                  AND eliminado_en IS NULL
                LIMIT 1
            """),
            {"eid": conv["estudiante_id"], "oid": oferta[0]},
        ).first()
        if ya_existe:
            continue

        db.execute(
            text("""
                INSERT INTO sgetecba.inscripciones
                    (estudiante_id, oferta_asignatura_id, estado_inscripcion_id,
                     convalidacion_id, fecha_inscripcion, activo, creado_en, actualizado_en)
                VALUES
                    (:eid, :oid, :estado, :conv_id, CURRENT_DATE, true, NOW(), NOW())
            """),
            {
                "eid": conv["estudiante_id"],
                "oid": oferta[0],
                "estado": estado_conv,
                "conv_id": conv_id,
            },
        )

        db.execute(
            text("""
                UPDATE sgetecba.detalle_convalidaciones
                SET estado = 'APROBADA', actualizado_en = NOW()
                WHERE id = :id
            """),
            {"id": det["id"]},
        )


@router.delete("/{conv_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_convalidacion(
    conv_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    conv = db.execute(
        text("SELECT id, estado FROM sgetecba.convalidaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": conv_id},
    ).mappings().first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Convalidación no encontrada.")
    if conv["estado"] == "APROBADA":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No se puede eliminar una convalidación ya aprobada.")

    db.execute(
        text("UPDATE sgetecba.convalidaciones SET eliminado_en = NOW(), activo = false WHERE id = :id"),
        {"id": conv_id},
    )
    db.commit()


# ── Sub-resource: detalles ────────────────────────────────────────────────────

@router.get("/{conv_id}/detalles")
def listar_detalles(
    conv_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> list[dict]:
    _verificar_conv(db, conv_id)
    rows = db.execute(
        text(f"{_SELECT_DETALLE} WHERE dc.convalidacion_id = :id ORDER BY dc.id"),
        {"id": conv_id},
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post("/{conv_id}/detalles", status_code=status.HTTP_201_CREATED)
def agregar_detalle(
    conv_id: int,
    nombre_asignatura_origen: str,
    asignatura_id: int | None = None,
    nota_origen: float | None = None,
    observacion: str | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    conv = _verificar_conv(db, conv_id)
    if conv["estado"] != "PENDIENTE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Solo se pueden agregar detalles a convalidaciones PENDIENTE.")

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.detalle_convalidaciones
                (convalidacion_id, nombre_asignatura_origen, asignatura_id,
                 nota_origen, estado, observacion, creado_en, actualizado_en)
            VALUES
                (:conv_id, :nombre, :asig_id, :nota, 'PENDIENTE', :obs, NOW(), NOW())
            RETURNING id
        """),
        {
            "conv_id": conv_id,
            "nombre": nombre_asignatura_origen,
            "asig_id": asignatura_id,
            "nota": nota_origen,
            "obs": observacion,
        },
    ).scalar_one()
    db.commit()

    row = db.execute(
        text(f"{_SELECT_DETALLE} WHERE dc.id = :id"),
        {"id": new_id},
    ).mappings().first()
    return dict(row)


@router.patch("/{conv_id}/detalles/{detalle_id}/estado")
def cambiar_estado_detalle(
    conv_id: int,
    detalle_id: int,
    estado: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    estado = estado.upper()
    if estado not in ("APROBADA", "RECHAZADA", "PENDIENTE"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Estado inválido.")

    det = db.execute(
        text("""
            SELECT dc.id FROM sgetecba.detalle_convalidaciones dc
            WHERE dc.id = :did AND dc.convalidacion_id = :cid
        """),
        {"did": detalle_id, "cid": conv_id},
    ).first()
    if not det:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detalle no encontrado.")

    db.execute(
        text("UPDATE sgetecba.detalle_convalidaciones SET estado = :estado, actualizado_en = NOW() WHERE id = :id"),
        {"estado": estado, "id": detalle_id},
    )
    db.commit()

    row = db.execute(
        text(f"{_SELECT_DETALLE} WHERE dc.id = :id"),
        {"id": detalle_id},
    ).mappings().first()
    return dict(row)


@router.delete("/{conv_id}/detalles/{detalle_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_detalle(
    conv_id: int,
    detalle_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    det = db.execute(
        text("""
            SELECT dc.id FROM sgetecba.detalle_convalidaciones dc
            JOIN sgetecba.convalidaciones cv ON cv.id = dc.convalidacion_id
            WHERE dc.id = :did AND dc.convalidacion_id = :cid
              AND cv.estado = 'PENDIENTE'
        """),
        {"did": detalle_id, "cid": conv_id},
    ).first()
    if not det:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Detalle no encontrado o la convalidación ya no está en PENDIENTE.",
        )
    db.execute(text("DELETE FROM sgetecba.detalle_convalidaciones WHERE id = :id"), {"id": detalle_id})
    db.commit()


def _verificar_conv(db: Session, conv_id: int) -> dict:
    row = db.execute(
        text("SELECT id, estado FROM sgetecba.convalidaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": conv_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Convalidación no encontrada.")
    return dict(row)
