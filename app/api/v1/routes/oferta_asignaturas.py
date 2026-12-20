from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from pydantic import BaseModel
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, CATALOG_READ_ROLES, ROLE_ADMIN
from app.schemas.common import (
    CatalogoItemRead,
    OfertaAsignaturaCreate,
    OfertaAsignaturaRead,
    OfertaAsignaturaUpdate,
    PageMeta,
    PaginatedResponse,
)

router = APIRouter()

_ROLES         = ACADEMIC_READ_ROLES
_ROLES_CATALOG = CATALOG_READ_ROLES
_ROLES_ADMIN   = (ROLE_ADMIN,)

_SELECT_OFERTA = """
    SELECT
        oa.id,
        oa.asignatura_id,
        a.nombre                        AS asignatura_nombre,
        oa.carrera_id,
        c.nombre                        AS carrera_nombre,
        oa.modalidad_academica_id,
        ma.nombre                       AS modalidad_nombre,
        oa.periodo_academico_id,
        pa.nombre                       AS periodo_nombre,
        oa.nivel_academico_id,
        na.nombre                       AS nivel_nombre,
        oa.turno_id,
        t.nombre                        AS turno_nombre,
        oa.grupo_id,
        g.nombre                        AS grupo_nombre,
        oa.activo,
        pen.codigo_en_carrera
    FROM sgetecba.ofertas_asignaturas oa
    JOIN sgetecba.asignaturas a             ON a.id  = oa.asignatura_id
    LEFT JOIN sgetecba.carreras c           ON c.id  = oa.carrera_id
    LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = oa.modalidad_academica_id
    JOIN sgetecba.periodos_academicos pa    ON pa.id = oa.periodo_academico_id
    LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
    LEFT JOIN sgetecba.turnos t             ON t.id  = oa.turno_id
    LEFT JOIN sgetecba.grupos g             ON g.id  = oa.grupo_id
    LEFT JOIN (
        SELECT DISTINCT ON (asignatura_id, carrera_id)
               asignatura_id, carrera_id, codigo_en_carrera
        FROM sgetecba.pensum
        WHERE eliminado_en IS NULL
        ORDER BY asignatura_id, carrera_id
    ) pen ON pen.asignatura_id = oa.asignatura_id AND pen.carrera_id = oa.carrera_id
    WHERE oa.eliminado_en IS NULL
"""


@router.get("/catalogos/niveles", response_model=list[CatalogoItemRead])
def get_niveles(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CATALOG)),
) -> list[CatalogoItemRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.niveles_academicos ORDER BY id")
    ).mappings().all()
    return [CatalogoItemRead.model_validate(dict(r)) for r in rows]


@router.get("/catalogos/turnos", response_model=list[CatalogoItemRead])
def get_turnos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CATALOG)),
) -> list[CatalogoItemRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.turnos ORDER BY id")
    ).mappings().all()
    return [CatalogoItemRead.model_validate(dict(r)) for r in rows]


@router.get("/catalogos/grupos", response_model=list[CatalogoItemRead])
def get_grupos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CATALOG)),
) -> list[CatalogoItemRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.grupos ORDER BY id")
    ).mappings().all()
    return [CatalogoItemRead.model_validate(dict(r)) for r in rows]


@router.get("/catalogos/motivos-abandono", response_model=list[CatalogoItemRead])
def get_motivos_abandono(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CATALOG)),
) -> list[CatalogoItemRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.motivos_abandono WHERE activo = true ORDER BY id")
    ).mappings().all()
    return [CatalogoItemRead.model_validate(dict(r)) for r in rows]

@router.get("/catalogos/modalidades", response_model=list[CatalogoItemRead])
def get_modalidades(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CATALOG)),
) -> list[CatalogoItemRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.modalidades_academicas ORDER BY id")
    ).mappings().all()
    return [CatalogoItemRead.model_validate(dict(r)) for r in rows]

@router.get("", response_model=PaginatedResponse[OfertaAsignaturaRead])
def listar_ofertas(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=300),
    carrera_id: int | None = Query(default=None),
    cursos_libres: bool = Query(default=False),
    periodo_academico_id: int | None = Query(default=None),
    solo_periodo_actual: bool = Query(default=False),
    activo: bool | None = Query(default=None),
    turno_id: int | None = Query(default=None),
    nivel_academico_id: int | None = Query(default=None),
    asignatura_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> PaginatedResponse[OfertaAsignaturaRead]:
    extra_filters = ""
    params: dict = {}

    if cursos_libres:
        extra_filters += " AND oa.carrera_id IS NULL"
    elif carrera_id is not None:
        extra_filters += " AND oa.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id

    if periodo_academico_id is not None:
        extra_filters += " AND oa.periodo_academico_id = :periodo_academico_id"
        params["periodo_academico_id"] = periodo_academico_id

    if solo_periodo_actual:
        extra_filters += " AND pa.actual = true"

    if activo is not None:
        extra_filters += " AND oa.activo = :activo"
        params["activo"] = activo

    if turno_id is not None:
        extra_filters += " AND oa.turno_id = :turno_id"
        params["turno_id"] = turno_id

    if nivel_academico_id is not None:
        extra_filters += " AND oa.nivel_academico_id = :nivel_academico_id"
        params["nivel_academico_id"] = nivel_academico_id

    if asignatura_id is not None:
        extra_filters += " AND oa.asignatura_id = :asignatura_id"
        params["asignatura_id"] = asignatura_id

    total = db.execute(
        text(f"SELECT COUNT(*) FROM sgetecba.ofertas_asignaturas oa JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id WHERE oa.eliminado_en IS NULL{extra_filters}"),
        params,
    ).scalar() or 0

    total_pages = ceil(total / page_size) if total else 0

    params["offset"] = (page - 1) * page_size
    params["limit"]  = page_size

    rows = db.execute(
        text(f"{_SELECT_OFERTA}{extra_filters} ORDER BY pa.nombre, na.nombre NULLS LAST, a.nombre OFFSET :offset LIMIT :limit"),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[OfertaAsignaturaRead.model_validate(dict(r)) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


class CargarMallaPayload(BaseModel):
    carrera_id: int
    periodo_academico_id: int


@router.post("/cargar-malla", status_code=status.HTTP_200_OK)
def cargar_malla(
    payload: CargarMallaPayload,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
) -> dict:
    """
    Carga todas las materias de la malla de una carrera como ofertas base:
    sin turno, sin grupo, sin docente y sin horario. Después se agregan
    los grupos y se distribuyen docentes/horarios.
    """
    carrera = db.execute(
        text("""
            SELECT id, modalidad_academica_id
            FROM sgetecba.carreras
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": payload.carrera_id},
    ).mappings().first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada.")

    periodo = db.execute(
        text("""
            SELECT id, malla_id FROM sgetecba.periodos_academicos
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": payload.periodo_academico_id},
    ).mappings().first()
    if not periodo:
        raise HTTPException(status_code=404, detail="Período no encontrado.")

    malla_id = periodo["malla_id"]
    if not malla_id:
        malla_id = db.execute(
            text("""
                SELECT id FROM sgetecba.mallas_curriculares
                WHERE activo = TRUE ORDER BY id DESC LIMIT 1
            """)
        ).scalar()
    if not malla_id:
        raise HTTPException(status_code=400, detail="No hay una malla curricular activa.")

    materias = db.execute(
        text("""
            SELECT p.asignatura_id, p.nivel_academico_id
            FROM sgetecba.pensum p
            WHERE p.carrera_id = :carrera_id
              AND p.malla_id = :malla_id
              AND p.eliminado_en IS NULL
            ORDER BY p.nivel_academico_id NULLS LAST, p.orden NULLS LAST, p.id
        """),
        {"carrera_id": payload.carrera_id, "malla_id": malla_id},
    ).mappings().all()

    creadas = 0
    existentes = 0
    for materia in materias:
        base_id = db.execute(
            text("""
                SELECT id FROM sgetecba.ofertas_asignaturas
                WHERE asignatura_id = :asignatura_id
                  AND carrera_id = :carrera_id
                  AND periodo_academico_id = :periodo_id
                  AND nivel_academico_id IS NOT DISTINCT FROM :nivel_id
                  AND turno_id IS NULL
                  AND grupo_id IS NULL
                  AND eliminado_en IS NULL
                LIMIT 1
            """),
            {
                "asignatura_id": materia["asignatura_id"],
                "carrera_id": payload.carrera_id,
                "periodo_id": payload.periodo_academico_id,
                "nivel_id": materia["nivel_academico_id"],
            },
        ).scalar()
        if base_id:
            existentes += 1
            continue

        db.execute(
            text("""
                INSERT INTO sgetecba.ofertas_asignaturas
                    (asignatura_id, carrera_id, modalidad_academica_id,
                     periodo_academico_id, nivel_academico_id, turno_id, grupo_id,
                     activo, tipo_oferta, cupo_maximo)
                VALUES
                    (:asignatura_id, :carrera_id, :modalidad_id,
                     :periodo_id, :nivel_id, NULL, NULL,
                     TRUE, 'BASE', 999)
            """),
            {
                "asignatura_id": materia["asignatura_id"],
                "carrera_id": payload.carrera_id,
                "modalidad_id": carrera.get("modalidad_academica_id"),
                "periodo_id": payload.periodo_academico_id,
                "nivel_id": materia["nivel_academico_id"],
            },
        )
        creadas += 1

    db.commit()
    return {
        "ok": True,
        "total": len(materias),
        "creadas": creadas,
        "existentes": existentes,
        "mensaje": (
            f"Se cargaron {creadas} materias de la malla."
            if creadas
            else "Las materias de la malla ya estaban cargadas."
        ),
    }


@router.get("/planificacion", response_model=list[dict])
def planificacion(
    periodo_academico_id: int = Query(...),
    carrera_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> list[dict]:
    """
    Devuelve la planificación jerárquica:
    materia -> grupos (turno/grupo) -> docentes -> horarios.
    """
    rows = db.execute(
        text("""
            SELECT
                a.id                    AS asignatura_id,
                a.codigo                AS codigo,
                a.nombre                AS asignatura_nombre,
                na.id                   AS nivel_id,
                na.nombre               AS nivel_nombre,
                oa.id                   AS oferta_id,
                oa.turno_id,
                t.nombre                AS turno_nombre,
                oa.grupo_id,
                g.nombre                AS grupo_nombre,
                oa.cupo_maximo,
                COALESCE(insc.total, 0) AS total_inscritos,
                ad.id                   AS asignacion_id,
                d.id                    AS docente_id,
                d.nombres || ' ' || d.apellidos AS docente_nombre,
                hc.id                   AS horario_id,
                hc.dia_semana,
                CAST(hc.hora_inicio AS TEXT) AS hora_inicio,
                CAST(hc.hora_fin AS TEXT)    AS hora_fin
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
            LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
            LEFT JOIN (
                SELECT i.oferta_asignatura_id, COUNT(DISTINCT i.estudiante_id) AS total
                FROM sgetecba.inscripciones i
                LEFT JOIN sgetecba.matriculaciones m ON m.id = i.matriculacion_id
                WHERE i.eliminado_en IS NULL
                  AND i.activo = TRUE
                  AND i.fecha_baja IS NULL
                  AND (i.matriculacion_id IS NULL OR (m.eliminado_en IS NULL AND m.activo = TRUE))
                GROUP BY i.oferta_asignatura_id
            ) insc ON insc.oferta_asignatura_id = oa.id
            LEFT JOIN sgetecba.asignaciones_docente ad
                ON ad.oferta_asignatura_id = oa.id
               AND ad.activo = TRUE AND ad.eliminado_en IS NULL
            LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
            LEFT JOIN sgetecba.horario_clases hc
                ON hc.oferta_asignatura_id = oa.id
               AND hc.asignacion_docente_id = ad.id
               AND hc.activo = TRUE AND hc.eliminado_en IS NULL
            WHERE oa.periodo_academico_id = :periodo_id
              AND oa.carrera_id = :carrera_id
              AND oa.eliminado_en IS NULL
            ORDER BY na.id NULLS LAST, a.nombre,
                     oa.turno_id NULLS LAST, oa.grupo_id NULLS LAST,
                     d.apellidos NULLS LAST, hc.dia_semana NULLS LAST, hc.hora_inicio NULLS LAST
        """),
        {"periodo_id": periodo_academico_id, "carrera_id": carrera_id},
    ).mappings().all()

    materias: dict[int, dict] = {}
    grupos_por_oferta: dict[int, dict] = {}
    for row in rows:
        asignatura_id = int(row["asignatura_id"])
        if asignatura_id not in materias:
            materias[asignatura_id] = {
                "asignatura_id": asignatura_id,
                "codigo": row["codigo"],
                "asignatura_nombre": row["asignatura_nombre"],
                "nivel_id": row["nivel_id"],
                "nivel_nombre": row["nivel_nombre"],
                "base_oferta_id": None,
                "grupos": {},
            }

        materia = materias[asignatura_id]
        oferta_id = int(row["oferta_id"])
        if row["turno_id"] is None and row["grupo_id"] is None:
            materia["base_oferta_id"] = oferta_id
            continue

        grupo = materia["grupos"].setdefault(oferta_id, {
            "oferta_id": oferta_id,
            "turno_id": row["turno_id"],
            "turno_nombre": row["turno_nombre"],
            "grupo_id": row["grupo_id"],
            "grupo_nombre": row["grupo_nombre"],
            "cupo_maximo": row["cupo_maximo"],
            "total_inscritos": int(row["total_inscritos"] or 0),
            "docentes": {},
            "horarios_sin_docente": [],
        })
        grupos_por_oferta[oferta_id] = grupo

        if row["asignacion_id"] is not None:
            docente = grupo["docentes"].setdefault(int(row["asignacion_id"]), {
                "asignacion_id": int(row["asignacion_id"]),
                "docente_id": int(row["docente_id"]),
                "docente_nombre": row["docente_nombre"],
                "horarios": [],
            })
            if row["horario_id"] is not None:
                docente["horarios"].append({
                    "id": int(row["horario_id"]),
                    "dia_semana": int(row["dia_semana"]),
                    "hora_inicio": str(row["hora_inicio"])[:5],
                    "hora_fin": str(row["hora_fin"])[:5],
                })

    # Horarios definidos antes de confirmar docente (asignacion_docente_id NULL).
    # Se agrupan por oferta para que aparezcan en su turno/grupo correspondiente.
    horarios_sin_docente_rows = db.execute(
        text("""
            SELECT
                hc.oferta_asignatura_id,
                hc.id,
                hc.dia_semana,
                CAST(hc.hora_inicio AS TEXT) AS hora_inicio,
                CAST(hc.hora_fin AS TEXT)    AS hora_fin
            FROM sgetecba.horario_clases hc
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = hc.oferta_asignatura_id
            WHERE oa.periodo_academico_id = :periodo_id
              AND oa.carrera_id = :carrera_id
              AND oa.eliminado_en IS NULL
              AND hc.asignacion_docente_id IS NULL
              AND hc.activo = TRUE AND hc.eliminado_en IS NULL
            ORDER BY hc.oferta_asignatura_id, hc.dia_semana, hc.hora_inicio
        """),
        {"periodo_id": periodo_academico_id, "carrera_id": carrera_id},
    ).mappings().all()

    for row in horarios_sin_docente_rows:
        grupo = grupos_por_oferta.get(int(row["oferta_asignatura_id"]))
        if grupo is not None:
            grupo["horarios_sin_docente"].append({
                "id": int(row["id"]),
                "dia_semana": int(row["dia_semana"]),
                "hora_inicio": str(row["hora_inicio"])[:5],
                "hora_fin": str(row["hora_fin"])[:5],
            })

    result: list[dict] = []
    for materia in materias.values():
        grupos = []
        for grupo in materia["grupos"].values():
            docentes = []
            for docente in grupo["docentes"].values():
                docente["horarios"].sort(key=lambda h: (h["dia_semana"], h["hora_inicio"]))
                docentes.append(docente)
            docentes.sort(key=lambda d: d["docente_nombre"])
            grupo["docentes"] = docentes
            grupo["horarios_sin_docente"].sort(key=lambda h: (h["dia_semana"], h["hora_inicio"]))
            grupos.append(grupo)
        grupos.sort(key=lambda g: (g["turno_id"] or 0, g["grupo_id"] or 0))
        materia["grupos"] = grupos
        result.append(materia)

    result.sort(key=lambda m: (m["nivel_id"] or 999, m["asignatura_nombre"]))
    return result


@router.get("/{oferta_id}", response_model=OfertaAsignaturaRead)
def get_oferta(
    oferta_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> OfertaAsignaturaRead:
    row = db.execute(
        text(f"{_SELECT_OFERTA} AND oa.id = :id"),
        {"id": oferta_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oferta no encontrada.")
    return OfertaAsignaturaRead.model_validate(dict(row))


@router.post("", response_model=OfertaAsignaturaRead, status_code=201)
def crear_oferta(
    data: OfertaAsignaturaCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
) -> OfertaAsignaturaRead:
    existe = db.execute(
        text("""
            SELECT id FROM sgetecba.ofertas_asignaturas
            WHERE asignatura_id = :asignatura_id
              AND carrera_id IS NOT DISTINCT FROM :carrera_id
              AND modalidad_academica_id IS NOT DISTINCT FROM :modalidad_academica_id
              AND periodo_academico_id = :periodo_academico_id
              AND COALESCE(nivel_academico_id, 0) = COALESCE(:nivel_academico_id, 0)
              AND COALESCE(turno_id, 0) = COALESCE(:turno_id, 0)
              AND COALESCE(grupo_id, 0) = COALESCE(:grupo_id, 0)
              AND eliminado_en IS NULL
        """),
        data.model_dump(),
    ).first()
    if existe:
        raise HTTPException(status_code=409, detail="Ya existe una oferta idéntica para ese período.")

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.ofertas_asignaturas
                (asignatura_id, carrera_id, modalidad_academica_id, periodo_academico_id,
                 nivel_academico_id, turno_id, grupo_id, cupo_maximo, tipo_oferta,
                 creado_en, actualizado_en)
            VALUES
                (:asignatura_id, :carrera_id, :modalidad_academica_id, :periodo_academico_id,
                 :nivel_academico_id, :turno_id, :grupo_id, COALESCE(:cupo_maximo, 30),
                 CASE WHEN :turno_id IS NULL AND :grupo_id IS NULL THEN 'BASE' ELSE 'GRUPO' END,
                 NOW(), NOW())
            RETURNING id
        """),
        data.model_dump(),
    ).scalar_one()
    db.commit()

    nuevo = db.execute(
        text(f"{_SELECT_OFERTA} AND oa.id = :id"),
        {"id": new_id},
    ).mappings().first()
    return OfertaAsignaturaRead.model_validate(dict(nuevo))


@router.post("/grupo", response_model=OfertaAsignaturaRead, status_code=status.HTTP_200_OK)
def obtener_o_crear_grupo(
    data: OfertaAsignaturaCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
) -> OfertaAsignaturaRead:
    """
    Devuelve el grupo existente para materia/período/turno/grupo o lo crea.
    Se usa al guardar el primer horario de un docente.
    """
    if data.turno_id is None or data.grupo_id is None:
        raise HTTPException(status_code=422, detail="Seleccioná el turno y el grupo.")

    existente = db.execute(
        text("""
            SELECT id FROM sgetecba.ofertas_asignaturas
            WHERE asignatura_id = :asignatura_id
              AND carrera_id IS NOT DISTINCT FROM :carrera_id
              AND modalidad_academica_id IS NOT DISTINCT FROM :modalidad_academica_id
              AND periodo_academico_id = :periodo_academico_id
              AND COALESCE(nivel_academico_id, 0) = COALESCE(:nivel_academico_id, 0)
              AND turno_id = :turno_id
              AND grupo_id = :grupo_id
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        data.model_dump(),
    ).scalar()

    if existente:
        row = db.execute(
            text(f"{_SELECT_OFERTA} AND oa.id = :id"),
            {"id": existente},
        ).mappings().first()
        return OfertaAsignaturaRead.model_validate(dict(row))

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.ofertas_asignaturas
                (asignatura_id, carrera_id, modalidad_academica_id, periodo_academico_id,
                 nivel_academico_id, turno_id, grupo_id, cupo_maximo, tipo_oferta,
                 creado_en, actualizado_en)
            VALUES
                (:asignatura_id, :carrera_id, :modalidad_academica_id, :periodo_academico_id,
                 :nivel_academico_id, :turno_id, :grupo_id, COALESCE(:cupo_maximo, 30), 'GRUPO',
                 NOW(), NOW())
            RETURNING id
        """),
        data.model_dump(),
    ).scalar_one()
    db.commit()

    row = db.execute(
        text(f"{_SELECT_OFERTA} AND oa.id = :id"),
        {"id": new_id},
    ).mappings().first()
    return OfertaAsignaturaRead.model_validate(dict(row))


@router.put("/{oferta_id}", response_model=OfertaAsignaturaRead)
def actualizar_oferta(
    oferta_id: int,
    data: OfertaAsignaturaUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
) -> OfertaAsignaturaRead:
    existente = db.execute(
        text("SELECT id FROM sgetecba.ofertas_asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": oferta_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=404, detail="Oferta no encontrada.")

    campos = data.model_dump(exclude_unset=True)
    if not campos:
        raise HTTPException(status_code=400, detail="Sin campos para actualizar.")

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = oferta_id

    db.execute(
        text(f"UPDATE sgetecba.ofertas_asignaturas SET {set_clause}, actualizado_en = NOW() WHERE id = :id"),
        campos,
    )
    db.commit()

    actualizado = db.execute(
        text(f"{_SELECT_OFERTA} AND oa.id = :id"),
        {"id": oferta_id},
    ).mappings().first()
    return OfertaAsignaturaRead.model_validate(dict(actualizado))


@router.delete("/{oferta_id}", status_code=204)
def eliminar_oferta(
    oferta_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
) -> None:
    existente = db.execute(
        text("SELECT id FROM sgetecba.ofertas_asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": oferta_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=404, detail="Oferta no encontrada.")

    en_uso = db.execute(
        text("""
            SELECT id FROM sgetecba.inscripciones
            WHERE oferta_asignatura_id = :id
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"id": oferta_id},
    ).first()
    if en_uso:
        raise HTTPException(status_code=409, detail="No se puede eliminar: tiene estudiantes matriculados.")

    db.execute(
        text("UPDATE sgetecba.ofertas_asignaturas SET eliminado_en = NOW(), activo = false WHERE id = :id"),
        {"id": oferta_id},
    )
    db.commit()


@router.get("/{oferta_id}/inscritos", summary="Estudiantes inscritos en una oferta")
def listar_inscritos(
    oferta_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
) -> list[dict]:
    oferta = db.execute(
        text("SELECT id FROM sgetecba.ofertas_asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": oferta_id},
    ).first()
    if not oferta:
        raise HTTPException(status_code=404, detail="Oferta no encontrada.")

    rows = db.execute(
        text("""
            SELECT
                i.id                AS inscripcion_id,
                e.id                AS estudiante_id,
                e.nombre_completo,
                e.cedula_identidad,
                e.codigo_estudiante,
                ei.nombre           AS estado_inscripcion
            FROM sgetecba.inscripciones i
            JOIN sgetecba.estudiantes e         ON e.id = i.estudiante_id
            LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
            LEFT JOIN sgetecba.matriculaciones m ON m.id = i.matriculacion_id
            WHERE i.oferta_asignatura_id = :oferta_id
              AND i.eliminado_en IS NULL
              AND i.activo = TRUE
              AND i.fecha_baja IS NULL
              AND (i.matriculacion_id IS NULL OR (m.eliminado_en IS NULL AND m.activo = TRUE))
            ORDER BY e.nombre_completo ASC
        """),
        {"oferta_id": oferta_id},
    ).mappings().all()

    return [dict(r) for r in rows]


class GenerarOfertasPensumPayload(BaseModel):
    carrera_id: int
    periodo_academico_id: int
    turno_id: int | None = None
    grupo_id: int | None = None


@router.post("/generar-desde-pensum", status_code=status.HTTP_200_OK)
def generar_ofertas_desde_pensum(
    payload: GenerarOfertasPensumPayload,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
) -> dict:
    """
    Carga automáticamente todas las materias del pensum de una carrera
    para el período académico indicado.
    """
    turno_id = payload.turno_id or 1
    grupo_id = payload.grupo_id or 1

    carrera = db.execute(
        text("SELECT id, modalidad_academica_id FROM sgetecba.carreras WHERE id = :id"),
        {"id": payload.carrera_id},
    ).mappings().first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada.")

    # Obtener la malla activa vigente
    malla_activa_id = db.execute(
        text("SELECT id FROM sgetecba.mallas_curriculares WHERE activo = TRUE ORDER BY id DESC LIMIT 1")
    ).scalar() or 1

    materias_pensum = db.execute(
        text("""
            SELECT DISTINCT ON (p.asignatura_id)
                p.asignatura_id, p.nivel_academico_id
            FROM sgetecba.pensum p
            JOIN sgetecba.asignaturas a ON a.id = p.asignatura_id
            WHERE p.carrera_id = :cid
              AND p.malla_id = :mid
              AND p.eliminado_en IS NULL
              AND a.eliminado_en IS NULL
            ORDER BY p.asignatura_id, p.id DESC
        """),
        {"cid": payload.carrera_id, "mid": malla_activa_id},
    ).mappings().all()

    creadas = 0
    for m in materias_pensum:
        existe = db.execute(
            text("""
                SELECT 1 FROM sgetecba.ofertas_asignaturas
                WHERE asignatura_id = :asig_id
                  AND carrera_id = :cid
                  AND periodo_academico_id = :pid
                  AND COALESCE(turno_id, 0) = COALESCE(:tid, 0)
                  AND COALESCE(grupo_id, 0) = COALESCE(:gid, 0)
                  AND eliminado_en IS NULL
            """),
            {
                "asig_id": m["asignatura_id"],
                "cid": payload.carrera_id,
                "pid": payload.periodo_academico_id,
                "tid": turno_id,
                "gid": grupo_id,
            },
        ).first()

        if not existe:
            db.execute(
                text("""
                    INSERT INTO sgetecba.ofertas_asignaturas
                        (asignatura_id, carrera_id, modalidad_academica_id, periodo_academico_id,
                         nivel_academico_id, turno_id, grupo_id, activo, creado_en, actualizado_en)
                    VALUES
                        (:asig_id, :cid, :mod_id, :pid,
                         :nid, :tid, :gid, TRUE, NOW(), NOW())
                """),
                {
                    "asig_id": m["asignatura_id"],
                    "cid": payload.carrera_id,
                    "mod_id": carrera["modalidad_academica_id"],
                    "pid": payload.periodo_academico_id,
                    "nid": m["nivel_academico_id"],
                    "tid": turno_id,
                    "gid": grupo_id,
                },
            )
            creadas += 1

    db.commit()
    return {
        "creadas": creadas,
        "mensaje": (
            f"Se cargaron {creadas} materias de la carrera para este período."
            if creadas > 0
            else "Todas las materias de la carrera ya estaban registradas en este período."
        ),
    }