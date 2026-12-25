import re
from datetime import date
from math import ceil

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO
from app.core.security import get_password_hash, verify_password
from app.crud.docentes_crud import (
    create_asignacion,
    create_docente,
    delete_asignacion,
    delete_docente,
    get_docente_by_id,
    list_asignaciones,
    list_docentes,
    update_docente,
)
from app.schemas.common import PageMeta, PaginatedResponse
from app.schemas.docentes import (
    AsignacionCreate,
    AsignacionRead,
    DocenteCreate,
    DocenteRead,
    DocenteUpdate,
)

router = APIRouter()


# ── Asignaciones (rutas fijas primero) ───────────────────────────────────────

@router.get("/asignaciones", response_model=list[AsignacionRead])
def listar_todas_asignaciones(
    oferta_asignatura_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[AsignacionRead]:
    return list_asignaciones(db=db, oferta_asignatura_id=oferta_asignatura_id)


@router.post("/asignaciones", response_model=AsignacionRead, status_code=status.HTTP_201_CREATED)
def crear_asignacion(
    data: AsignacionCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)),
) -> AsignacionRead:
    docente = db.execute(
        text("SELECT id FROM sgetecba.docentes WHERE id = :id AND eliminado_en IS NULL LIMIT 1"),
        {"id": data.docente_id},
    ).first()
    if not docente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente no encontrado.")
    oferta = db.execute(
        text("SELECT id FROM sgetecba.ofertas_asignaturas WHERE id = :id AND eliminado_en IS NULL LIMIT 1"),
        {"id": data.oferta_asignatura_id},
    ).first()
    if not oferta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oferta de asignatura no encontrada.")
    try:
        return create_asignacion(db=db, data=data)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Este docente ya está asignado a esa oferta.")


@router.delete("/asignaciones/{asignacion_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_asignacion(
    asignacion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    if not delete_asignacion(db=db, asignacion_id=asignacion_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asignación no encontrada.")


# ── Sincronización ─────────────────────────────────────────────────────────────

@router.post("/sincronizar", status_code=status.HTTP_200_OK)
def sincronizar_docentes(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """
    Crea registros en sgetecba.docentes para cada usuario con rol DOCENTE
    que aún no tenga su ficha académica vinculada.
    """
    rows = db.execute(
        text("""
            SELECT u.id AS usuario_id, u.nombre_completo, u.nombre_usuario,
                   u.correo::text AS correo
            FROM sgetecba.usuarios u
            JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            JOIN sgetecba.roles r          ON r.id = ur.rol_id
            WHERE r.codigo = 'DOCENTE'
              AND u.eliminado_en IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM sgetecba.docentes d
                  WHERE d.usuario_id = u.id AND d.eliminado_en IS NULL
              )
        """)
    ).mappings().all()

    created = 0
    for row in rows:
        partes = (row["nombre_completo"] or "").strip().split()
        if len(partes) >= 2:
            apellidos = partes[-1]
            nombres   = " ".join(partes[:-1])
        else:
            nombres   = row["nombre_completo"] or row["nombre_usuario"] or ""
            apellidos = ""

        # Si ya existe un registro docente para este usuario (incluso si fue eliminado previamente), lo reactivamos
        existing_docente = db.execute(
            text("SELECT id FROM sgetecba.docentes WHERE usuario_id = :uid LIMIT 1"),
            {"uid": row["usuario_id"]}
        ).mappings().first()

        if existing_docente:
            db.execute(
                text("""
                    UPDATE sgetecba.docentes
                    SET nombres = :nombres,
                        apellidos = :apellidos,
                        activo = TRUE,
                        eliminado_en = NULL,
                        actualizado_en = now()
                    WHERE id = :id
                """),
                {"id": existing_docente["id"], "nombres": nombres, "apellidos": apellidos}
            )
            created += 1
            continue

        # Verificar si el correo ya existe en otro docente para no violar la restricción UNIQUE
        correo_val = (row["correo"] or "").strip() or None
        if correo_val:
            email_taken = db.execute(
                text("SELECT 1 FROM sgetecba.docentes WHERE correo = :correo LIMIT 1"),
                {"correo": correo_val}
            ).first()
            if email_taken:
                correo_val = None

        db.execute(
            text("""
                INSERT INTO sgetecba.docentes
                    (nombres, apellidos, correo, usuario_id, activo, creado_en, actualizado_en)
                VALUES
                    (:nombres, :apellidos, :correo, :usuario_id, TRUE, now(), now())
            """),
            {
                "nombres":    nombres,
                "apellidos":  apellidos,
                "correo":     correo_val,
                "usuario_id": row["usuario_id"],
            },
        )
        created += 1

    db.commit()
    return {
        "sincronizados": created,
        "mensaje": (
            f"{created} docente(s) sincronizado(s) correctamente."
            if created
            else "Todos los docentes ya tienen su ficha académica."
        ),
    }


# ── Docentes CRUD ─────────────────────────────────────────────────────────────

@router.get("", response_model=PaginatedResponse[DocenteRead])
def listar_docentes(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    solo_activos: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> PaginatedResponse[DocenteRead]:
    items = list_docentes(db=db, solo_activos=solo_activos, search=search)
    total = len(items)
    offset = (page - 1) * page_size
    page_items = items[offset: offset + page_size]
    total_pages = ceil(total / page_size) if total else 0
    return PaginatedResponse(
        items=page_items,
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.post("", response_model=DocenteRead, status_code=status.HTTP_201_CREATED)
def crear_docente(
    data: DocenteCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> DocenteRead:
    if not (data.cedula_identidad or "").strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="La C.I. del docente es obligatoria.")
    correo = (data.correo or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Se requiere un correo válido para el acceso docente.")

    # El usuario de acceso del docente es su correo institucional.
    nombre_usuario = correo
    usuario_existente = db.execute(
        text("""
            SELECT id FROM sgetecba.usuarios
            WHERE eliminado_en IS NULL
              AND (UPPER(nombre_usuario) = UPPER(:u) OR LOWER(correo) = LOWER(:c))
            LIMIT 1
        """),
        {"u": nombre_usuario, "c": correo},
    ).first()
    if usuario_existente:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El correo '{correo}' ya está registrado como usuario de acceso.",
        )
    try:
        return create_docente(
            db=db,
            data=data,
            nombre_usuario=nombre_usuario,
            # Contraseña inicial: el mismo usuario (correo institucional).
            password_hash=get_password_hash(nombre_usuario),
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un docente con ese código o cédula.",
        )


@router.get("/formato-excel")
def descargar_formato_docentes(
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> Response:
    """Plantilla Excel con los campos de la ficha docente."""
    from app.services.docentes_excel import generar_plantilla_docentes
    contenido = generar_plantilla_docentes()
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="Formato_Docentes_TECBA.xlsx"',
        },
    )


@router.get("/exportar-excel")
def exportar_docentes(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> Response:
    """Exporta las fichas docentes registradas."""
    from app.services.docentes_excel import exportar_docentes_excel
    contenido = exportar_docentes_excel(db)
    fecha = date.today().strftime("%Y%m%d")
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="Docentes_TECBA_{fecha}.xlsx"',
        },
    )


@router.post("/importar-excel")
async def importar_docentes(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """Importa fichas docentes desde el formato Excel completado."""
    from app.services.docentes_excel import importar_docentes_excel
    nombre = file.filename or ""
    if not nombre.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo debe ser .xlsx generado desde el formato de docentes.",
        )

    contenido = await file.read()
    if len(contenido) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El archivo supera el límite de 20 MB.",
        )

    try:
        return importar_docentes_excel(db=db, file_bytes=contenido)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.delete("/eliminar-todos", status_code=status.HTTP_200_OK)
def eliminar_todos_los_docentes(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """
    Elimina a todos los registros de la tabla docentes y a los usuarios con rol DOCENTE,
    así como sus asignaciones asociadas, permitiendo una nueva importación limpia
    y evitando registros duplicados.
    """
    try:
        # 1. Obtener IDs de todos los docentes
        doc_rows = db.execute(text("SELECT id FROM sgetecba.docentes")).fetchall()
        doc_ids = [r[0] for r in doc_rows]

        # 2. Obtener IDs de usuarios con rol DOCENTE exclusivamente (protegiendo usuarios con rol ADMIN)
        user_rows = db.execute(text("""
            SELECT DISTINCT u.id
            FROM sgetecba.usuarios u
            JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE r.codigo = 'DOCENTE'
              AND NOT EXISTS (
                  SELECT 1 FROM sgetecba.usuario_roles ur2
                  JOIN sgetecba.roles r2 ON r2.id = ur2.rol_id
                  WHERE ur2.usuario_id = u.id AND r2.codigo = :admin
              )
        """), {"admin": ROLE_ADMIN}).fetchall()
        user_ids = [r[0] for r in user_rows]

        # 3. Limpiar dependencias en asignaciones si existen
        if doc_ids:
            db.execute(text("""
                DELETE FROM sgetecba.clases_planificadas
                WHERE asignacion_docente_id IN (
                    SELECT id FROM sgetecba.asignaciones_docente WHERE docente_id = ANY(:doc_ids)
                )
            """), {"doc_ids": doc_ids})

            db.execute(text("""
                DELETE FROM sgetecba.horario_clases
                WHERE asignacion_docente_id IN (
                    SELECT id FROM sgetecba.asignaciones_docente WHERE docente_id = ANY(:doc_ids)
                )
            """), {"doc_ids": doc_ids})

            db.execute(text("""
                DELETE FROM sgetecba.sesiones_asistencia
                WHERE asignacion_docente_id IN (
                    SELECT id FROM sgetecba.asignaciones_docente WHERE docente_id = ANY(:doc_ids)
                )
            """), {"doc_ids": doc_ids})

            db.execute(text("""
                DELETE FROM sgetecba.asignaciones_docente
                WHERE docente_id = ANY(:doc_ids)
            """), {"doc_ids": doc_ids})

            # 4. Eliminar todas las fichas de docentes
            db.execute(text("DELETE FROM sgetecba.docentes WHERE id = ANY(:doc_ids)"), {"doc_ids": doc_ids})

        # 5. Eliminar roles y usuarios que tenían rol DOCENTE
        if user_ids:
            db.execute(text("""
                DELETE FROM sgetecba.usuario_roles
                WHERE usuario_id = ANY(:user_ids)
            """), {"user_ids": user_ids})

            db.execute(text("""
                DELETE FROM sgetecba.usuarios
                WHERE id = ANY(:user_ids)
            """), {"user_ids": user_ids})

        db.commit()

        return {
            "ok": True,
            "eliminados_docentes": len(doc_ids),
            "eliminados_usuarios": len(user_ids),
            "mensaje": f"Se eliminaron {len(doc_ids)} docentes y {len(user_ids)} usuarios con rol Docente correctamente.",
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al eliminar docentes: {str(exc)}",
        ) from exc


@router.get("/{docente_id}", response_model=DocenteRead)
def obtener_docente(
    docente_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> DocenteRead:
    docente = get_docente_by_id(db=db, docente_id=docente_id)
    if not docente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente no encontrado.")
    return docente


@router.put("/{docente_id}", response_model=DocenteRead)
def editar_docente(
    docente_id: int,
    data: DocenteUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> DocenteRead:
    docente = update_docente(db=db, docente_id=docente_id, data=data)
    if not docente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente no encontrado.")
    return docente


@router.delete("/{docente_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_docente(
    docente_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    asignaciones_activas = db.execute(
        text("""
            SELECT id FROM sgetecba.asignaciones_docente
            WHERE docente_id = :id AND activo = true AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"id": docente_id},
    ).first()
    if asignaciones_activas:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar: el docente tiene asignaciones activas.",
        )
    if not delete_docente(db=db, docente_id=docente_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente no encontrado.")


@router.get("/{docente_id}/asignaciones", response_model=list[AsignacionRead])
def asignaciones_de_docente(
    docente_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[AsignacionRead]:
    return list_asignaciones(db=db, docente_id=docente_id)


@router.get("/{docente_id}/credenciales")
def obtener_credenciales_docente(
    docente_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """Muestra el usuario y la contraseña visible del docente (solo si sigue siendo la inicial)."""
    row = db.execute(
        text("""
            SELECT
                d.id,
                d.nombres,
                d.apellidos,
                COALESCE(d.correo::text, u.correo::text) AS correo,
                u.id AS usuario_id,
                u.nombre_usuario,
                u.hash_contrasena
            FROM sgetecba.docentes d
            LEFT JOIN sgetecba.usuarios u ON u.id = d.usuario_id
            WHERE d.id = :id AND d.eliminado_en IS NULL
            LIMIT 1
        """),
        {"id": docente_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente no encontrado.")

    correo = str(row.get("correo") or "").strip().lower()
    usuario = str(row.get("nombre_usuario") or correo).strip()
    password_hash = row.get("hash_contrasena")
    password_visible: str | None = None
    password_es_inicial = False
    if password_hash:
        for candidato in (correo, usuario):
            if candidato and verify_password(candidato, password_hash):
                password_es_inicial = True
                password_visible = candidato
                break

    return {
        "docente_id": int(row["id"]),
        "nombre_completo": f"{row.get('nombres') or ''} {row.get('apellidos') or ''}".strip(),
        "usuario": usuario,
        "correo": correo or None,
        "password_es_inicial": password_es_inicial,
        "password_visible": password_visible,
    }


@router.post("/{docente_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def resetear_password(
    docente_id: int,
    nueva_password: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    nueva = (nueva_password or "").strip()
    if len(nueva) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La nueva contraseña debe tener al menos 4 caracteres.",
        )
    docente = db.execute(
        text("SELECT usuario_id FROM sgetecba.docentes WHERE id = :id AND eliminado_en IS NULL LIMIT 1"),
        {"id": docente_id},
    ).mappings().first()
    if not docente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente no encontrado.")
    if not docente["usuario_id"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El docente no tiene una cuenta de usuario vinculada.",
        )
    db.execute(
        text("UPDATE sgetecba.usuarios SET hash_contrasena = :hash, actualizado_en = now() WHERE id = :uid"),
        {"hash": get_password_hash(nueva), "uid": docente["usuario_id"]},
    )
    db.commit()


@router.post("/{docente_id}/cambiar-usuario", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_usuario(
    docente_id: int,
    nuevo_usuario: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    if not nuevo_usuario.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El usuario no puede estar vacío.")
    docente = db.execute(
        text("SELECT usuario_id FROM sgetecba.docentes WHERE id = :id AND eliminado_en IS NULL LIMIT 1"),
        {"id": docente_id},
    ).mappings().first()
    if not docente or not docente["usuario_id"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Docente o usuario no encontrado.")
    existente = db.execute(
        text("""
            SELECT id FROM sgetecba.usuarios
            WHERE UPPER(nombre_usuario) = UPPER(:u)
              AND id <> :uid
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"u": nuevo_usuario.strip(), "uid": docente["usuario_id"]},
    ).first()
    if existente:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"El usuario '{nuevo_usuario}' ya existe.")
    db.execute(
        text("UPDATE sgetecba.usuarios SET nombre_usuario = :u, actualizado_en = now() WHERE id = :uid"),
        {"u": nuevo_usuario.strip(), "uid": docente["usuario_id"]},
    )
    db.commit()