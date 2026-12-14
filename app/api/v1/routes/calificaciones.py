from math import ceil
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import (
    ADMIN_ONLY,
    CALIFICACION_READ_ROLES,
    CALIFICACION_WRITE_ROLES,
)
from app.realtime.service import ATTENDANCE_ROLE_CODES, emit_entity_event
from app.schemas.calificaciones import (
    CalificacionCreate,
    CalificacionRead,
    CalificacionUpdate,
    EstadoAcademicoResponse,
    MateriaAcademica,
    NotaResumen,
    ResumenOfertaItem,
)
from app.schemas.common import PageMeta, PaginatedResponse

router = APIRouter()

_SELECT_CALIFICACION = """
    SELECT
        c.id,
        c.inscripcion_id,
        c.tipo_nota,
        c.valor,
        c.aprobado,
        c.registrado_por,
        c.fecha_registro,
        c.observacion,
        c.activo,
        i.estudiante_id,
        e.nombre_completo   AS estudiante_nombre,
        e.codigo_estudiante,
        a.nombre            AS asignatura_nombre,
        pa.nombre           AS periodo_nombre,
        oa.id               AS oferta_asignatura_id
    FROM sgetecba.calificaciones c
    JOIN sgetecba.inscripciones        i   ON i.id   = c.inscripcion_id
    JOIN sgetecba.estudiantes          e   ON e.id   = i.estudiante_id
    JOIN sgetecba.ofertas_asignaturas  oa  ON oa.id  = i.oferta_asignatura_id
    JOIN sgetecba.asignaturas          a   ON a.id   = oa.asignatura_id
    JOIN sgetecba.periodos_academicos  pa  ON pa.id  = oa.periodo_academico_id
"""


def _to_calificacion(row: dict) -> CalificacionRead:
    return CalificacionRead(
        id=int(row["id"]),
        inscripcion_id=int(row["inscripcion_id"]),
        tipo_nota=row["tipo_nota"],
        valor=float(row["valor"]),
        aprobado=row.get("aprobado"),
        registrado_por=row.get("registrado_por"),
        fecha_registro=row["fecha_registro"],
        observacion=row.get("observacion"),
        activo=bool(row["activo"]),
        estudiante_id=row.get("estudiante_id"),
        estudiante_nombre=row.get("estudiante_nombre"),
        codigo_estudiante=row.get("codigo_estudiante"),
        asignatura_nombre=row.get("asignatura_nombre"),
        periodo_nombre=row.get("periodo_nombre"),
        oferta_asignatura_id=row.get("oferta_asignatura_id"),
    )


# ── GET /calificaciones ────────────────────────────────────────────────────────
@router.get("", response_model=PaginatedResponse[CalificacionRead])
def listar_calificaciones(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    inscripcion_id: int | None = Query(default=None),
    estudiante_id: int | None = Query(default=None),
    oferta_asignatura_id: int | None = Query(default=None),
    periodo_academico_id: int | None = Query(default=None),
    tipo_nota: str | None = Query(default=None),
    aprobado: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> PaginatedResponse[CalificacionRead]:
    params: dict = {"offset": (page - 1) * page_size, "limit": page_size}
    filters = ["c.eliminado_en IS NULL"]

    if inscripcion_id is not None:
        filters.append("c.inscripcion_id = :inscripcion_id")
        params["inscripcion_id"] = inscripcion_id
    if estudiante_id is not None:
        filters.append("i.estudiante_id = :estudiante_id")
        params["estudiante_id"] = estudiante_id
    if oferta_asignatura_id is not None:
        filters.append("i.oferta_asignatura_id = :oferta_asignatura_id")
        params["oferta_asignatura_id"] = oferta_asignatura_id
    if periodo_academico_id is not None:
        filters.append("oa.periodo_academico_id = :periodo_academico_id")
        params["periodo_academico_id"] = periodo_academico_id
    if tipo_nota is not None:
        filters.append("c.tipo_nota = :tipo_nota")
        params["tipo_nota"] = tipo_nota.upper()
    if aprobado is not None:
        filters.append("c.aprobado = :aprobado")
        params["aprobado"] = aprobado

    where = " AND ".join(filters)

    total = db.execute(
        text(f"""
            SELECT COUNT(*) FROM sgetecba.calificaciones c
            JOIN sgetecba.inscripciones i ON i.id = c.inscripcion_id
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            WHERE {where}
        """),
        params,
    ).scalar() or 0

    rows = db.execute(
        text(f"{_SELECT_CALIFICACION} WHERE {where} ORDER BY c.fecha_registro DESC, c.id DESC OFFSET :offset LIMIT :limit"),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[_to_calificacion(r) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=ceil(total / page_size) if total else 0),
    )


# ── GET /calificaciones/{id} ───────────────────────────────────────────────────
@router.get("/{calificacion_id}", response_model=CalificacionRead)
def obtener_calificacion(
    calificacion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> CalificacionRead:
    row = db.execute(
        text(f"{_SELECT_CALIFICACION} WHERE c.id = :id AND c.eliminado_en IS NULL"),
        {"id": calificacion_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calificación no encontrada.")
    return _to_calificacion(row)


# ── GET /calificaciones/estado-academico/{estudiante_id} ──────────────────────
@router.get("/estado-academico/{estudiante_id}", response_model=EstadoAcademicoResponse)
def estado_academico_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> EstadoAcademicoResponse:
    est = db.execute(
        text("SELECT id, nombre_completo, codigo_estudiante FROM sgetecba.estudiantes WHERE id = :id AND eliminado_en IS NULL"),
        {"id": estudiante_id},
    ).mappings().first()
    if not est:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    rows = db.execute(
        text("""
            SELECT
                i.id                AS inscripcion_id,
                oa.id               AS oferta_asignatura_id,
                a.nombre            AS asignatura_nombre,
                pa.nombre           AS periodo_nombre,
                ei.nombre           AS estado_inscripcion,
                c.tipo_nota,
                c.valor,
                c.aprobado
            FROM sgetecba.inscripciones       i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id  = i.oferta_asignatura_id
            JOIN sgetecba.asignaturas          a  ON a.id   = oa.asignatura_id
            JOIN sgetecba.periodos_academicos  pa ON pa.id  = oa.periodo_academico_id
            LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
            LEFT JOIN sgetecba.calificaciones  c  ON c.inscripcion_id = i.id
                                                  AND c.eliminado_en IS NULL
                                                  AND c.activo = true
            WHERE i.estudiante_id = :eid
              AND i.eliminado_en IS NULL
            ORDER BY pa.fecha_inicio DESC, a.nombre, c.tipo_nota
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    # Agrupar por inscripcion
    materias: dict[int, MateriaAcademica] = {}
    for r in rows:
        iid = int(r["inscripcion_id"])
        if iid not in materias:
            materias[iid] = MateriaAcademica(
                inscripcion_id=iid,
                oferta_asignatura_id=int(r["oferta_asignatura_id"]),
                asignatura_nombre=r["asignatura_nombre"],
                periodo_nombre=r["periodo_nombre"],
                estado_inscripcion=r.get("estado_inscripcion"),
                notas=[],
                aprobado_final=None,
            )
        if r["tipo_nota"] is not None:
            materias[iid].notas.append(
                NotaResumen(tipo_nota=r["tipo_nota"], valor=float(r["valor"]), aprobado=r.get("aprobado"))
            )

    lista = list(materias.values())

    # Calcular aprobado_final: cualquier nota FINAL/RECUPERATORIO/HABILITACION aprobada
    for m in lista:
        notas_decisivas = [n for n in m.notas if n.tipo_nota in ("FINAL", "RECUPERATORIO", "HABILITACION")]
        if notas_decisivas:
            m.aprobado_final = any(n.aprobado for n in notas_decisivas)
        elif m.notas:
            m.aprobado_final = None  # solo parciales, aún sin decisión final

    total_aprobadas  = sum(1 for m in lista if m.aprobado_final is True)
    total_reprobadas = sum(1 for m in lista if m.aprobado_final is False)
    total_sin_nota   = sum(1 for m in lista if m.aprobado_final is None)

    return EstadoAcademicoResponse(
        estudiante_id=estudiante_id,
        nombre_completo=est["nombre_completo"],
        codigo_estudiante=est.get("codigo_estudiante"),
        materias=lista,
        total_aprobadas=total_aprobadas,
        total_reprobadas=total_reprobadas,
        total_sin_nota=total_sin_nota,
    )


def _verificar_docente_oferta(db: Session, user_id: int, inscripcion_id: int | None = None, oferta_id: int | None = None) -> None:
    """Verifica que el usuario-docente está asignado a la oferta. Lanza 403 si no."""
    if inscripcion_id is not None:
        row = db.execute(text("""
            SELECT ad.id
            FROM sgetecba.inscripciones i
            JOIN sgetecba.asignaciones_docente ad
                ON ad.oferta_asignatura_id = i.oferta_asignatura_id
                AND ad.activo = true AND ad.eliminado_en IS NULL
            JOIN sgetecba.docentes d ON d.id = ad.docente_id AND d.usuario_id = :uid
            WHERE i.id = :iid AND i.eliminado_en IS NULL
            LIMIT 1
        """), {"uid": user_id, "iid": inscripcion_id}).first()
    else:
        row = db.execute(text("""
            SELECT ad.id
            FROM sgetecba.asignaciones_docente ad
            JOIN sgetecba.docentes d ON d.id = ad.docente_id AND d.usuario_id = :uid
            WHERE ad.oferta_asignatura_id = :oid
              AND ad.activo = true AND ad.eliminado_en IS NULL
            LIMIT 1
        """), {"uid": user_id, "oid": oferta_id}).first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo podés registrar Notas Finales en tus materias asignadas.",
        )


# ── POST /calificaciones ───────────────────────────────────────────────────────
@router.post("", response_model=CalificacionRead, status_code=status.HTTP_201_CREATED)
def registrar_calificacion(
    data: CalificacionCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CALIFICACION_WRITE_ROLES)),
) -> CalificacionRead:
    # Notas FINAL: exclusivo para el docente asignado a esa oferta
    if data.tipo_nota == "FINAL":
        if current_user.get("role_code") != "DOCENTE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Las Notas Finales solo pueden ser registradas por el docente asignado a la materia.",
            )
        _verificar_docente_oferta(db, current_user["user_id"], inscripcion_id=data.inscripcion_id)

    # Verificar que la inscripción existe
    insc = db.execute(
        text("SELECT id, estudiante_id FROM sgetecba.inscripciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": data.inscripcion_id},
    ).mappings().first()
    if not insc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inscripción no encontrada.")

    # Unicidad por (inscripcion, tipo_nota)
    existe = db.execute(
        text("SELECT id FROM sgetecba.calificaciones WHERE inscripcion_id = :iid AND tipo_nota = :tipo AND eliminado_en IS NULL"),
        {"iid": data.inscripcion_id, "tipo": data.tipo_nota},
    ).first()
    if existe:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una nota {data.tipo_nota} para esta inscripción. Use PUT para actualizar.",
        )

    aprobado = data.valor >= 51.0

    row = db.execute(
        text("""
            INSERT INTO sgetecba.calificaciones
                (inscripcion_id, tipo_nota, valor, aprobado, registrado_por, fecha_registro, observacion, activo, creado_en, actualizado_en)
            VALUES
                (:inscripcion_id, :tipo_nota, :valor, :aprobado, :registrado_por, CURRENT_DATE, :observacion, true, NOW(), NOW())
            RETURNING id
        """),
        {
            "inscripcion_id": data.inscripcion_id,
            "tipo_nota": data.tipo_nota,
            "valor": data.valor,
            "aprobado": aprobado,
            "registrado_por": current_user["user_id"],
            "observacion": data.observacion,
        },
    ).scalar_one()

    db.commit()

    cal = db.execute(
        text(f"{_SELECT_CALIFICACION} WHERE c.id = :id"),
        {"id": row},
    ).mappings().first()

    emit_entity_event(
        entity="calificacion", action="created", record_id=row,
        user_id=current_user["user_id"], module="calificaciones",
        payload={"tipo_nota": data.tipo_nota, "valor": data.valor},
        allowed_role_codes=ATTENDANCE_ROLE_CODES,
    )
    return _to_calificacion(cal)


# ── PUT /calificaciones/{id} ───────────────────────────────────────────────────
@router.put("/{calificacion_id}", response_model=CalificacionRead)
def actualizar_calificacion(
    calificacion_id: int,
    data: CalificacionUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CALIFICACION_WRITE_ROLES)),
) -> CalificacionRead:
    existente = db.execute(
        text("""
            SELECT c.id, c.tipo_nota, i.oferta_asignatura_id
            FROM sgetecba.calificaciones c
            JOIN sgetecba.inscripciones i ON i.id = c.inscripcion_id
            WHERE c.id = :id AND c.eliminado_en IS NULL
        """),
        {"id": calificacion_id},
    ).mappings().first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calificación no encontrada.")

    # Notas FINAL: solo el docente asignado puede modificarlas, y el motivo es obligatorio
    if existente["tipo_nota"] == "FINAL":
        if current_user.get("role_code") != "DOCENTE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Las Notas Finales solo pueden ser modificadas por el docente asignado a la materia.",
            )
        _verificar_docente_oferta(db, current_user["user_id"], oferta_id=existente["oferta_asignatura_id"])
        if not data.observacion or not data.observacion.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Al modificar una Nota Final es obligatorio indicar el motivo en el campo 'observacion'.",
            )

    campos = data.model_dump(exclude_unset=True)
    if not campos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    if "valor" in campos:
        campos["aprobado"] = campos["valor"] >= 51.0

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = calificacion_id

    db.execute(
        text(f"UPDATE sgetecba.calificaciones SET {set_clause}, actualizado_en = NOW() WHERE id = :id"),
        campos,
    )
    db.commit()

    row = db.execute(
        text(f"{_SELECT_CALIFICACION} WHERE c.id = :id"),
        {"id": calificacion_id},
    ).mappings().first()

    emit_entity_event(
        entity="calificacion", action="updated", record_id=calificacion_id,
        user_id=current_user["user_id"], module="calificaciones",
        allowed_role_codes=ATTENDANCE_ROLE_CODES,
    )
    return _to_calificacion(row)


# ── DELETE /calificaciones/{id} ────────────────────────────────────────────────
@router.delete("/{calificacion_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_calificacion(
    calificacion_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> None:
    existente = db.execute(
        text("SELECT id FROM sgetecba.calificaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": calificacion_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calificación no encontrada.")

    db.execute(
        text("UPDATE sgetecba.calificaciones SET eliminado_en = NOW(), activo = false WHERE id = :id"),
        {"id": calificacion_id},
    )
    db.commit()
    emit_entity_event(
        entity="calificacion", action="deleted", record_id=calificacion_id,
        user_id=current_user["user_id"], module="calificaciones",
        allowed_role_codes=ATTENDANCE_ROLE_CODES,
    )


# ── GET /calificaciones/resumen-oferta/{oferta_id} ─────────────────────────────
@router.get("/resumen-oferta/{oferta_id}", response_model=list[ResumenOfertaItem])
def resumen_oferta(
    oferta_id: int,
    tipo_nota: str = Query(default="FINAL"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> list[ResumenOfertaItem]:
    rows = db.execute(text("""
        SELECT
            i.id                                    AS inscripcion_id,
            e.id                                    AS estudiante_id,
            COALESCE(e.nombre_completo, '')         AS nombre_completo,
            e.codigo_estudiante,
            c.id                                    AS calificacion_id,
            c.tipo_nota,
            c.valor,
            c.aprobado,
            c.observacion
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.calificaciones c
            ON c.inscripcion_id = i.id
            AND c.tipo_nota = :tipo_nota
            AND c.eliminado_en IS NULL
            AND c.activo = true
        WHERE i.oferta_asignatura_id = :oferta_id
          AND i.eliminado_en IS NULL
          AND i.activo = true
        ORDER BY e.nombre_completo
    """), {"oferta_id": oferta_id, "tipo_nota": tipo_nota.upper()}).mappings().all()

    return [ResumenOfertaItem(**dict(r)) for r in rows]


# ── GET /calificaciones/admin/buscar-estudiantes ───────────────────────────────
@router.get("/admin/buscar-estudiantes")
def admin_buscar_estudiantes(
    q: str = Query(default="", min_length=2),
    limit: int = Query(default=15, le=30),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(text("""
        SELECT DISTINCT e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante
        FROM sgetecba.estudiantes e
        JOIN sgetecba.inscripciones i ON i.estudiante_id = e.id AND i.eliminado_en IS NULL
        LEFT JOIN sgetecba.calificaciones c ON c.inscripcion_id = i.id AND c.eliminado_en IS NULL
        WHERE e.eliminado_en IS NULL
          AND (
              LOWER(e.nombre_completo) LIKE LOWER(:q)
              OR e.cedula_identidad LIKE :q2
              OR e.codigo_estudiante ILIKE :q
          )
        ORDER BY e.nombre_completo
        LIMIT :limit
    """), {"q": f"%{q}%", "q2": f"%{q}%", "limit": limit}).mappings().all()
    return [dict(r) for r in rows]


# ── GET /calificaciones/admin/historial-estudiante ─────────────────────────────
@router.get("/admin/historial-estudiante")
def admin_historial_estudiante(
    estudiante_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> dict:
    est = db.execute(text("""
        SELECT id, nombre_completo, cedula_identidad, codigo_estudiante
        FROM sgetecba.estudiantes
        WHERE id = :id AND eliminado_en IS NULL
    """), {"id": estudiante_id}).mappings().first()
    if not est:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado.")

    rows = db.execute(text("""
        SELECT
            i.id                AS inscripcion_id,
            oa.id               AS oferta_asignatura_id,
            a.nombre            AS asignatura_nombre,
            car.nombre          AS carrera_nombre,
            fac.nombre          AS facultad_nombre,
            pa.nombre           AS periodo_nombre,
            pa.fecha_inicio     AS periodo_fecha_inicio,
            t.nombre            AS turno_nombre,
            g.nombre            AS grupo_nombre,
            c.id                AS calificacion_id,
            c.tipo_nota,
            c.valor,
            c.aprobado,
            c.fecha_registro,
            c.observacion,
            u.nombre_completo   AS registrado_por_nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a          ON a.id  = oa.asignatura_id
        LEFT JOIN sgetecba.carreras car      ON car.id = oa.carrera_id
        LEFT JOIN sgetecba.facultades fac    ON fac.id = car.facultad_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t          ON t.id  = oa.turno_id
        LEFT JOIN sgetecba.grupos g          ON g.id  = oa.grupo_id
        LEFT JOIN sgetecba.calificaciones c  ON c.inscripcion_id = i.id AND c.eliminado_en IS NULL
        LEFT JOIN sgetecba.usuarios u        ON u.id = c.registrado_por
        WHERE i.estudiante_id = :eid AND i.eliminado_en IS NULL
        ORDER BY pa.fecha_inicio DESC NULLS LAST, a.nombre, c.tipo_nota
    """), {"eid": estudiante_id}).mappings().all()

    # Group by inscripcion
    inscripciones: dict[int, dict] = {}
    for r in rows:
        iid = int(r["inscripcion_id"])
        if iid not in inscripciones:
            inscripciones[iid] = {
                "inscripcion_id": iid,
                "oferta_asignatura_id": int(r["oferta_asignatura_id"]),
                "asignatura_nombre": r["asignatura_nombre"],
                "carrera_nombre": r["carrera_nombre"],
                "facultad_nombre": r["facultad_nombre"],
                "periodo_nombre": r["periodo_nombre"],
                "periodo_fecha_inicio": str(r["periodo_fecha_inicio"]) if r["periodo_fecha_inicio"] else None,
                "turno_nombre": r["turno_nombre"],
                "grupo_nombre": r["grupo_nombre"],
                "calificaciones": [],
            }
        if r["calificacion_id"] is not None:
            inscripciones[iid]["calificaciones"].append({
                "id": int(r["calificacion_id"]),
                "tipo_nota": r["tipo_nota"],
                "valor": float(r["valor"]),
                "aprobado": r["aprobado"],
                "fecha_registro": str(r["fecha_registro"]) if r["fecha_registro"] else None,
                "observacion": r["observacion"],
                "registrado_por_nombre": r["registrado_por_nombre"],
            })

    return {
        "estudiante_id": estudiante_id,
        "nombre_completo": est["nombre_completo"],
        "cedula_identidad": est["cedula_identidad"],
        "codigo_estudiante": est["codigo_estudiante"],
        "historial": list(inscripciones.values()),
    }


# ── GET /calificaciones/admin/por-oferta/{oferta_id} ──────────────────────────
@router.get("/admin/por-oferta/{oferta_id}")
def admin_por_oferta(
    oferta_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> dict:
    oferta = db.execute(text("""
        SELECT
            oa.id,
            a.nombre    AS asignatura_nombre,
            car.nombre  AS carrera_nombre,
            pa.nombre   AS periodo_nombre,
            t.nombre    AS turno_nombre,
            g.nombre    AS grupo_nombre,
            d.nombres || ' ' || d.apellidos AS docente_nombre
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a          ON a.id  = oa.asignatura_id
        LEFT JOIN sgetecba.carreras car      ON car.id = oa.carrera_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t          ON t.id  = oa.turno_id
        LEFT JOIN sgetecba.grupos g          ON g.id  = oa.grupo_id
        LEFT JOIN sgetecba.asignaciones_docente ad
            ON ad.oferta_asignatura_id = oa.id AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE oa.id = :id AND oa.eliminado_en IS NULL
        LIMIT 1
    """), {"id": oferta_id}).mappings().first()
    if not oferta:
        raise HTTPException(status_code=404, detail="Oferta no encontrada.")

    rows = db.execute(text("""
        SELECT
            i.id                AS inscripcion_id,
            e.id                AS estudiante_id,
            e.nombre_completo,
            e.codigo_estudiante,
            e.cedula_identidad,
            c.id                AS calificacion_id,
            c.tipo_nota,
            c.valor,
            c.aprobado,
            c.fecha_registro,
            c.observacion,
            u.nombre_completo   AS registrado_por_nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.calificaciones c
            ON c.inscripcion_id = i.id AND c.eliminado_en IS NULL
        LEFT JOIN sgetecba.usuarios u ON u.id = c.registrado_por
        WHERE i.oferta_asignatura_id = :oferta_id
          AND i.eliminado_en IS NULL
          AND i.activo = true
        ORDER BY e.nombre_completo, c.tipo_nota
    """), {"oferta_id": oferta_id}).mappings().all()

    estudiantes: dict[int, dict] = {}
    for r in rows:
        eid = int(r["estudiante_id"])
        if eid not in estudiantes:
            estudiantes[eid] = {
                "inscripcion_id": int(r["inscripcion_id"]),
                "estudiante_id": eid,
                "nombre_completo": r["nombre_completo"],
                "codigo_estudiante": r["codigo_estudiante"],
                "cedula_identidad": r["cedula_identidad"],
                "calificaciones": [],
            }
        if r["calificacion_id"] is not None:
            estudiantes[eid]["calificaciones"].append({
                "id": int(r["calificacion_id"]),
                "tipo_nota": r["tipo_nota"],
                "valor": float(r["valor"]),
                "aprobado": r["aprobado"],
                "fecha_registro": str(r["fecha_registro"]) if r["fecha_registro"] else None,
                "observacion": r["observacion"],
                "registrado_por_nombre": r["registrado_por_nombre"],
            })

    return {
        "oferta_id": oferta_id,
        "asignatura_nombre": oferta["asignatura_nombre"],
        "carrera_nombre": oferta["carrera_nombre"],
        "periodo_nombre": oferta["periodo_nombre"],
        "turno_nombre": oferta["turno_nombre"],
        "grupo_nombre": oferta["grupo_nombre"],
        "docente_nombre": oferta["docente_nombre"],
        "estudiantes": list(estudiantes.values()),
    }


def _normalizar_texto(value: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", (value or "").upper())
        if unicodedata.category(ch) != "Mn"
    )


def _ensure_desglose_table(db: Session) -> None:
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS sgetecba.desglose_notas (
            id SERIAL PRIMARY KEY,
            oferta_asignatura_id INTEGER NOT NULL,
            estudiante_id INTEGER NOT NULL,
            p1_json TEXT NOT NULL DEFAULT '{}',
            p2_json TEXT NOT NULL DEFAULT '{}',
            p3_json TEXT NOT NULL DEFAULT '{}',
            ef_json TEXT NOT NULL DEFAULT '{}',
            instancia TEXT NOT NULL DEFAULT '',
            p1_locked BOOLEAN NOT NULL DEFAULT FALSE,
            p2_locked BOOLEAN NOT NULL DEFAULT FALSE,
            p3_locked BOOLEAN NOT NULL DEFAULT FALSE,
            ef_locked BOOLEAN NOT NULL DEFAULT FALSE,
            ec_locked_json TEXT NOT NULL DEFAULT '{}',
            nota_final NUMERIC NOT NULL DEFAULT 0,
            actualizado_en TIMESTAMP NOT NULL DEFAULT NOW(),
            UNIQUE (oferta_asignatura_id, estudiante_id)
        )
    """))
    db.execute(text("""
        ALTER TABLE sgetecba.desglose_notas
        ADD COLUMN IF NOT EXISTS ec_locked_json TEXT NOT NULL DEFAULT '{}'
    """))
    db.commit()


@router.get("/desglose/{oferta_id}", summary="Obtener desglose de notas guardado de una oferta")
def get_desglose_notas(
    oferta_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIFICACION_READ_ROLES)),
) -> list[dict]:
    import json
    _ensure_desglose_table(db)
    rows = db.execute(
        text("""
            SELECT estudiante_id, p1_json, p2_json, p3_json, ef_json,
                   instancia, p1_locked, p2_locked, p3_locked, ef_locked,
                   ec_locked_json, nota_final
            FROM sgetecba.desglose_notas
            WHERE oferta_asignatura_id = :oid
        """),
        {"oid": oferta_id},
    ).mappings().all()

    def _parse(raw: str | None) -> dict:
        try:
            return json.loads(raw or "{}")
        except Exception:
            return {}

    return [
        {
            "estudiante_id": int(r["estudiante_id"]),
            "p1": _parse(r["p1_json"]),
            "p2": _parse(r["p2_json"]),
            "p3": _parse(r["p3_json"]),
            "ef": _parse(r["ef_json"]),
            "instancia": r["instancia"] or "",
            "p1_locked": bool(r["p1_locked"]),
            "p2_locked": bool(r["p2_locked"]),
            "p3_locked": bool(r["p3_locked"]),
            "ef_locked": bool(r["ef_locked"]),
            "ec_locked": _parse(r["ec_locked_json"]),
            "nota_final": float(r["nota_final"] or 0),
        }
        for r in rows
    ]


@router.post("/desglose/{oferta_id}", summary="Guardar desglose de notas y sincronizar nota final")
def save_desglose_notas(
    oferta_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user: dict = Depends(require_roles(*CALIFICACION_WRITE_ROLES)),
) -> dict:
    import json
    _ensure_desglose_table(db)
    items = payload.get("items") or []
    uid = user.get("user_id")

    carrera_nombre = db.execute(
        text("""
            SELECT c.nombre
            FROM sgetecba.ofertas_asignaturas oa
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            WHERE oa.id = :oid
        """),
        {"oid": oferta_id},
    ).scalar() or ""
    carrera_norm = _normalizar_texto(carrera_nombre)
    es_carrera_modular = (
        "ENFERMERIA" in carrera_norm
        or "RAYOS X" in carrera_norm
        or "RADIOLOGIA" in carrera_norm
    )
    minimo_aprobacion = 61.0 if es_carrera_modular else 51.0

    for it in items:
        eid = int(it["estudiante_id"])
        nota_final = float(it.get("nota_final") or 0)
        db.execute(
            text("""
                INSERT INTO sgetecba.desglose_notas (
                    oferta_asignatura_id, estudiante_id,
                    p1_json, p2_json, p3_json, ef_json, ec_locked_json, instancia,
                    p1_locked, p2_locked, p3_locked, ef_locked,
                    nota_final, actualizado_en
                )
                VALUES (
                    :oid, :eid,
                    :p1, :p2, :p3, :ef, :ecl, :inst,
                    :p1l, :p2l, :p3l, :efl,
                    :nf, NOW()
                )
                ON CONFLICT (oferta_asignatura_id, estudiante_id)
                DO UPDATE SET
                    p1_json = EXCLUDED.p1_json,
                    p2_json = EXCLUDED.p2_json,
                    p3_json = EXCLUDED.p3_json,
                    ef_json = EXCLUDED.ef_json,
                    ec_locked_json = EXCLUDED.ec_locked_json,
                    instancia = EXCLUDED.instancia,
                    p1_locked = EXCLUDED.p1_locked,
                    p2_locked = EXCLUDED.p2_locked,
                    p3_locked = EXCLUDED.p3_locked,
                    ef_locked = EXCLUDED.ef_locked,
                    nota_final = EXCLUDED.nota_final,
                    actualizado_en = NOW()
            """),
            {
                "oid": oferta_id,
                "eid": eid,
                "p1": json.dumps(it.get("p1") or {}),
                "p2": json.dumps(it.get("p2") or {}),
                "p3": json.dumps(it.get("p3") or {}),
                "ef": json.dumps(it.get("ef") or {}),
                "ecl": json.dumps(it.get("ec_locked") or {}),
                "inst": str(it.get("instancia") or ""),
                "p1l": bool(it.get("p1_locked", False)),
                "p2l": bool(it.get("p2_locked", False)),
                "p3l": bool(it.get("p3_locked", False)),
                "efl": bool(it.get("ef_locked", False)),
                "nf": nota_final,
            },
        )

        # Sincronizar con sgetecba.calificaciones (tipo_nota = 'FINAL') para Estudiante y Administrador
        if it.get("sync_final", True):
            insc_id = db.execute(
                text("""
                    SELECT id FROM sgetecba.inscripciones
                    WHERE oferta_asignatura_id = :oid AND estudiante_id = :eid
                      AND eliminado_en IS NULL AND activo = true
                    ORDER BY id DESC LIMIT 1
                """),
                {"oid": oferta_id, "eid": eid},
            ).scalar()
            if insc_id:
                aprobado = nota_final >= minimo_aprobacion
                existing_cal = db.execute(
                    text("""
                        SELECT id FROM sgetecba.calificaciones
                        WHERE inscripcion_id = :iid AND UPPER(tipo_nota) = 'FINAL'
                          AND eliminado_en IS NULL
                        ORDER BY id DESC LIMIT 1
                    """),
                    {"iid": insc_id},
                ).scalar()
                if existing_cal:
                    db.execute(
                        text("""
                            UPDATE sgetecba.calificaciones
                            SET valor = :val, aprobado = :apr, registrado_por = :uid, fecha_registro = NOW()
                            WHERE id = :cid
                        """),
                        {"val": nota_final, "apr": aprobado, "uid": uid, "cid": existing_cal},
                    )
                else:
                    db.execute(
                        text("""
                            INSERT INTO sgetecba.calificaciones (
                                inscripcion_id, tipo_nota, valor, aprobado, registrado_por, fecha_registro, activo
                            )
                            VALUES (:iid, 'FINAL', :val, :apr, :uid, NOW(), true)
                        """),
                        {"iid": insc_id, "val": nota_final, "apr": aprobado, "uid": uid},
                    )

    db.commit()
    return {"ok": True, "actualizados": len(items)}
