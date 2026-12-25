from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_WRITE_ROLES, CATALOG_READ_ROLES

router = APIRouter()

class MallaCreate(BaseModel):
    codigo: str
    nombre: str
    resolucion: str = "0210/2023"
    gestion_inicio: str = "2018"
    gestion_fin: str = "2025"
    descripcion: str | None = None
    activo: bool = True
    clonar_de_malla_id: int | None = None

class MallaUpdate(BaseModel):
    codigo: str | None = None
    nombre: str | None = None
    resolucion: str | None = None
    gestion_inicio: str | None = None
    gestion_fin: str | None = None
    descripcion: str | None = None
    activo: bool | None = None

class MallaRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    resolucion: str | None
    gestion_inicio: str | None
    gestion_fin: str | None
    descripcion: str | None
    activo: bool
    total_facultades: int = 0
    total_carreras: int = 0
    total_asignaturas: int = 0

@router.get("", response_model=list[MallaRead])
def listar_mallas(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
):
    """Retorna todas las mallas curriculares registradas con estadísticas precisas por malla."""
    rows = db.execute(
        text("""
            SELECT
                m.id, m.codigo, m.nombre, m.resolucion, m.gestion_inicio,
                m.gestion_fin, m.descripcion, m.activo,
                (SELECT COUNT(*) FROM sgetecba.facultades WHERE eliminado_en IS NULL) AS total_facultades,
                (SELECT COUNT(*) FROM sgetecba.carreras WHERE eliminado_en IS NULL) AS total_carreras_global,
                COALESCE(p.total_asignaturas, 0) AS total_asignaturas,
                COALESCE(p.total_carreras, 0) AS total_carreras_pensum
            FROM sgetecba.mallas_curriculares m
            LEFT JOIN (
                SELECT malla_id,
                       COUNT(*) AS total_asignaturas,
                       COUNT(DISTINCT carrera_id) AS total_carreras
                FROM sgetecba.pensum
                WHERE eliminado_en IS NULL
                GROUP BY malla_id
            ) p ON p.malla_id = m.id
            ORDER BY m.id ASC
        """)
    ).mappings().all()

    results = []
    for row in rows:
        d = dict(row)
        total_car_global = int(d.pop("total_carreras_global") or 0)
        car_con_pensum = int(d.pop("total_carreras_pensum") or 0)
        d["total_facultades"] = int(d.get("total_facultades") or 0)
        d["total_carreras"] = car_con_pensum if car_con_pensum > 0 else total_car_global
        d["total_asignaturas"] = int(d.get("total_asignaturas") or 0)
        results.append(MallaRead.model_validate(d))
    return results

@router.post("", response_model=MallaRead, status_code=status.HTTP_201_CREATED)
def crear_malla(
    payload: MallaCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Crea una nueva malla curricular. Si se especifica clonar_de_malla_id, clona todas sus asignaturas."""
    codigo_clean = payload.codigo.strip().upper()
    existing = db.execute(
        text("SELECT id FROM sgetecba.mallas_curriculares WHERE UPPER(codigo) = :codigo"),
        {"codigo": codigo_clean},
    ).scalar()
    if existing:
        raise HTTPException(status_code=400, detail="Ya existe una malla con este código.")

    inserted_id = db.execute(
        text("""
            INSERT INTO sgetecba.mallas_curriculares (codigo, nombre, resolucion, gestion_inicio, gestion_fin, descripcion, activo)
            VALUES (:codigo, :nombre, :resolucion, :gestion_inicio, :gestion_fin, :descripcion, :activo)
            RETURNING id
        """),
        {
            "codigo": codigo_clean,
            "nombre": payload.nombre.strip(),
            "resolucion": payload.resolucion.strip() if payload.resolucion else "0210/2023",
            "gestion_inicio": payload.gestion_inicio.strip() if payload.gestion_inicio else "2018",
            "gestion_fin": payload.gestion_fin.strip() if payload.gestion_fin else "2025",
            "descripcion": payload.descripcion.strip() if payload.descripcion else None,
            "activo": payload.activo,
        },
    ).scalar()

    clonadas = 0
    if payload.clonar_de_malla_id:
        # Clonar todas las asignaturas desde la malla base
        db.execute(
            text("""
                INSERT INTO sgetecba.pensum (malla_id, carrera_id, asignatura_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden)
                SELECT :nueva_malla_id, carrera_id, asignatura_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden
                FROM sgetecba.pensum
                WHERE malla_id = :origen_id AND eliminado_en IS NULL
            """),
            {"nueva_malla_id": inserted_id, "origen_id": payload.clonar_de_malla_id},
        )
        clonadas = db.execute(
            text("SELECT COUNT(*) FROM sgetecba.pensum WHERE malla_id = :mid"),
            {"mid": inserted_id},
        ).scalar() or 0

    db.commit()

    total_fac = db.execute(text("SELECT COUNT(*) FROM sgetecba.facultades WHERE eliminado_en IS NULL")).scalar() or 0
    total_car = db.execute(text("SELECT COUNT(*) FROM sgetecba.carreras WHERE eliminado_en IS NULL")).scalar() or 0

    return MallaRead(
        id=inserted_id,
        codigo=codigo_clean,
        nombre=payload.nombre.strip(),
        resolucion=payload.resolucion,
        gestion_inicio=payload.gestion_inicio,
        gestion_fin=payload.gestion_fin,
        descripcion=payload.descripcion,
        activo=payload.activo,
        total_facultades=total_fac,
        total_carreras=total_car,
        total_asignaturas=clonadas,
    )

@router.post("/{destino_id}/clonar-desde/{origen_id}")
def clonar_toda_la_malla(
    destino_id: int,
    origen_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Copia todas las materias de una malla existente a la malla de destino."""
    if destino_id == origen_id:
        raise HTTPException(status_code=400, detail="La malla de origen y destino no pueden ser la misma.")

    # Eliminar materias existentes en el destino para evitar duplicados
    db.execute(text("DELETE FROM sgetecba.pensum WHERE malla_id = :did"), {"did": destino_id})

    # Copiar
    db.execute(
        text("""
            INSERT INTO sgetecba.pensum (malla_id, carrera_id, asignatura_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden)
            SELECT :nueva_malla_id, carrera_id, asignatura_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden
            FROM sgetecba.pensum
            WHERE malla_id = :origen_id AND eliminado_en IS NULL
        """),
        {"nueva_malla_id": destino_id, "origen_id": origen_id},
    )
    db.commit()

    total_clonadas = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.pensum WHERE malla_id = :mid"),
        {"mid": destino_id},
    ).scalar() or 0

    return {
        "ok": True,
        "total_asignaturas_clonadas": total_clonadas,
        "message": f"Se clonaron con éxito {total_clonadas} asignaturas oficiales desde la malla anterior.",
    }

@router.post("/{malla_id}/activar")
def establecer_malla_vigente(
    malla_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Establece una malla curricular como la Vigente Oficial (activa), desactivando las demás."""
    row = db.execute(
        text("SELECT id, nombre FROM sgetecba.mallas_curriculares WHERE id = :id"),
        {"id": malla_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Malla curricular no encontrada.")

    # Desactivar todas y activar la elegida
    db.execute(text("UPDATE sgetecba.mallas_curriculares SET activo = FALSE"))
    db.execute(
        text("UPDATE sgetecba.mallas_curriculares SET activo = TRUE WHERE id = :id"),
        {"id": malla_id},
    )
    db.commit()

    return {
        "ok": True,
        "malla_id": malla_id,
        "nombre": row["nombre"],
        "message": f"La malla '{row['nombre']}' ahora está establecida como la Vigente Oficial del Instituto.",
    }


@router.patch("/{malla_id}/toggle")
def toggle_malla_activo(
    malla_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Alterna el estado activo/inactivo de una malla curricular."""
    row = db.execute(
        text("SELECT id, nombre, activo FROM sgetecba.mallas_curriculares WHERE id = :id"),
        {"id": malla_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Malla curricular no encontrada.")

    nuevo_estado = not row["activo"]
    db.execute(
        text("UPDATE sgetecba.mallas_curriculares SET activo = :activo WHERE id = :id"),
        {"id": malla_id, "activo": nuevo_estado},
    )
    db.commit()

    return {
        "ok": True,
        "malla_id": malla_id,
        "activo": nuevo_estado,
        "message": f"Malla '{row['nombre']}' {'activada' if nuevo_estado else 'desactivada'}.",
    }


@router.patch("/{malla_id}", response_model=MallaRead)
def actualizar_malla(
    malla_id: int,
    payload: MallaUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Actualiza los metadatos de una malla curricular."""
    row = db.execute(
        text("SELECT id, codigo, nombre, resolucion, gestion_inicio, gestion_fin, descripcion, activo FROM sgetecba.mallas_curriculares WHERE id = :id"),
        {"id": malla_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Malla curricular no encontrada.")

    updates = []
    params: dict = {"id": malla_id}

    if payload.codigo is not None:
        updates.append("codigo = :codigo")
        params["codigo"] = payload.codigo.strip().upper()
    if payload.nombre is not None:
        updates.append("nombre = :nombre")
        params["nombre"] = payload.nombre.strip()
    if payload.resolucion is not None:
        updates.append("resolucion = :resolucion")
        params["resolucion"] = payload.resolucion.strip()
    if payload.gestion_inicio is not None:
        updates.append("gestion_inicio = :gestion_inicio")
        params["gestion_inicio"] = payload.gestion_inicio.strip()
    if payload.gestion_fin is not None:
        updates.append("gestion_fin = :gestion_fin")
        params["gestion_fin"] = payload.gestion_fin.strip()
    if payload.descripcion is not None:
        updates.append("descripcion = :descripcion")
        params["descripcion"] = payload.descripcion.strip()
    if payload.activo is not None:
        updates.append("activo = :activo")
        params["activo"] = payload.activo

    if updates:
        db.execute(text(f"UPDATE sgetecba.mallas_curriculares SET {', '.join(updates)} WHERE id = :id"), params)
        db.commit()

    updated = db.execute(
        text("SELECT id, codigo, nombre, resolucion, gestion_inicio, gestion_fin, descripcion, activo FROM sgetecba.mallas_curriculares WHERE id = :id"),
        {"id": malla_id},
    ).mappings().first()

    total_fac = db.execute(text("SELECT COUNT(*) FROM sgetecba.facultades WHERE eliminado_en IS NULL")).scalar() or 0
    total_car = db.execute(text("SELECT COUNT(DISTINCT carrera_id) FROM sgetecba.pensum WHERE malla_id = :mid"), {"mid": malla_id}).scalar() or 0
    total_asig = db.execute(text("SELECT COUNT(*) FROM sgetecba.pensum WHERE malla_id = :mid"), {"mid": malla_id}).scalar() or 0

    d = dict(updated)
    d["total_facultades"] = total_fac
    d["total_carreras"] = total_car
    d["total_asignaturas"] = total_asig
    return MallaRead.model_validate(d)


@router.delete("/{malla_id}")
def eliminar_malla(
    malla_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Elimina una malla curricular y sus asignaturas vinculadas."""
    row = db.execute(
        text("SELECT id, codigo FROM sgetecba.mallas_curriculares WHERE id = :id"),
        {"id": malla_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Malla curricular no encontrada.")

    # Proteger la malla oficial principal (ID 1) si es la única
    total_mallas = db.execute(text("SELECT COUNT(*) FROM sgetecba.mallas_curriculares")).scalar() or 0
    if total_mallas <= 1:
        raise HTTPException(status_code=400, detail="No se puede eliminar la única Malla Curricular del Instituto.")

    db.execute(text("DELETE FROM sgetecba.pensum WHERE malla_id = :id"), {"id": malla_id})
    db.execute(text("DELETE FROM sgetecba.mallas_curriculares WHERE id = :id"), {"id": malla_id})
    db.commit()
    return {"ok": True, "message": "Malla eliminada correctamente."}
