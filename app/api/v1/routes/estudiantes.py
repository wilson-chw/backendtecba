import json
import os
import shutil
from datetime import date, datetime
from typing import Any, Mapping, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.deps import get_current_user, require_roles
from app.core.roles import (
    ACADEMIC_READ_ROLES,
    ACADEMIC_WRITE_ROLES,
    CATALOG_READ_ROLES,
    INSCRIPTION_ROLES,
    ROLE_ADMIN_CAJERA,
    ROLE_DIRECCION,
    ROLE_MKT,
    ROLE_ESTUDIANTE,
)

STUDENT_READ_ROLES = tuple(set(ACADEMIC_READ_ROLES + INSCRIPTION_ROLES))
from app.crud.estudiantes_crud import (
    create_estudiante,
    delete_estudiante,
    get_estudiante_by_id,
    list_estados_estudiante,
    list_estudiantes,
    update_activo_estudiante,
    update_estado_estudiante,
    update_estudiante,
)
from app.realtime.service import ACADEMIC_ROLE_CODES, emit_entity_event
from app.services.estudiantes_identificadores import generar_identificadores
from app.services.licencias_service import (
    estado_licencia,
    fecha_retorno_licencia,
    sincronizar_licencias,
)
from app.schemas.common import GeneroRead, PaginatedResponse
from app.schemas.estudiantes import (
    EstadoEstudianteRead,
    EstudianteActivoUpdate,
    EstudianteCreate,
    EstudianteEstadoUpdate,
    EstudiantesEstadoLoteIn,
    EstudianteRead,
    EstudianteReinscripcionMKT,
    EstudianteUpdate,
)

_UPLOADS_BASE = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "uploads", "estudiantes")
)

router = APIRouter()


def _build_cuota_notifications(
    items: list[Mapping[str, Any]],
    today: date,
) -> list[dict[str, Any]]:
    notifications = []
    for item in items:
        amount = float(item.get("monto") or 0)
        scholarship = float(item.get("monto_beca") or 0)
        discount = float(item.get("monto_descuento") or 0)
        paid = float(item.get("monto_pagado") or 0)
        balance = max(0.0, amount - scholarship - discount - paid)
        if balance <= 0.01:
            continue

        due_date = item.get("fecha_vencimiento")
        installment_number = item.get("nro_cuota") or item.get("id")
        description = item.get("descripcion") or f"Cuota {installment_number}"
        date_text = due_date.strftime("%d/%m/%Y") if due_date else "Sin fecha de vencimiento"
        notice = {
            "id": f"cuota-{item['id']}",
            "tipo": "CUOTA",
            "fecha": date_text,
            "monto": round(balance, 2),
            "destino": "/estudiantes/cuenta",
            "color": "#d97706",
        }

        if not due_date:
            notice.update({
                "titulo": "Tienes una cuota pendiente",
                "descripcion": f"{description}. Saldo pendiente: Bs {balance:.2f}.",
            })
        else:
            days_until_due = (due_date - today).days
            if days_until_due < 0:
                notice.update({
                    "titulo": "Tienes una cuota pendiente vencida",
                    "descripcion": f"{description}. Venció el {date_text}; saldo pendiente: Bs {balance:.2f}.",
                    "color": "#dc2626",
                })
            elif days_until_due == 0:
                notice.update({
                    "titulo": "Tu cuota vence hoy",
                    "descripcion": f"{description}. Saldo pendiente: Bs {balance:.2f}.",
                })
            elif days_until_due <= 7:
                day_unit = "día" if days_until_due == 1 else "días"
                notice.update({
                    "titulo": "Próximo vencimiento de cuota",
                    "descripcion": (
                        f"{description} vence en {days_until_due} {day_unit} ({date_text}). "
                        f"Saldo pendiente: Bs {balance:.2f}."
                    ),
                })
            else:
                notice.update({
                    "titulo": "Tienes una cuota pendiente",
                    "descripcion": (
                        f"{description}. Vence el {date_text}; "
                        f"saldo pendiente: Bs {balance:.2f}."
                    ),
                })

        notifications.append(notice)
    return notifications


def _build_partial_grade_notifications(
    rows: list[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    stages = (
        ("p1", "Primer parcial", "Se publicó el primer parcial"),
        ("p2", "Segundo parcial", "Se publicó el segundo parcial"),
        ("p3", "Tercer parcial", "Se publicó el tercer parcial"),
        ("ef", "Evaluación final", "Se publicó la evaluación final"),
    )
    notifications = []
    for row in rows:
        for key, label, title in stages:
            if not row.get(f"{key}_locked"):
                continue
            components = json.loads(row.get(f"{key}_json") or "{}")
            score = 0.0
            for value in components.values():
                if value is None or not str(value).strip():
                    continue
                try:
                    score += float(value)
                except (TypeError, ValueError):
                    continue

            updated_at = row.get("actualizado_en")
            notifications.append({
                "id": f"desglose-{row['oferta_asignatura_id']}-{row['estudiante_id']}-{key}",
                "tipo": "CALIFICACION",
                "titulo": title,
                "descripcion": f"{row['materia']}: {label} — nota {score:g}.",
                "fecha": updated_at.strftime("%d/%m/%Y") if updated_at else "Reciente",
                "color": "#2563eb",
                "destino": "/estudiantes/calificaciones",
            })
    return notifications


def _score_parts(row: dict, field: str, legacy_fields: tuple[str, ...]) -> float | None:
    raw = row.get(f"{field}_json")
    if raw:
        try:
            parts = json.loads(raw) if isinstance(raw, str) else raw
            cantidad_ec = parts.get("cantidad_elementos_competencia")
            if cantidad_ec not in (None, ""):
                try:
                    cantidad_ec = int(cantidad_ec)
                except (ValueError, TypeError):
                    return None
                if not 1 <= cantidad_ec <= 6:
                    return None
                try:
                    notas_ec = [
                        float(parts.get(f"ec_{index}") or 0)
                        for index in range(1, cantidad_ec + 1)
                    ]
                except (ValueError, TypeError):
                    return None
                return sum(notas_ec) / cantidad_ec
            values = [float(v) for v in parts.values() if v not in (None, "")]
            if values:
                return round(sum(values), 2)
        except (ValueError, TypeError, json.JSONDecodeError):
            pass
    legacy = [row.get(key) for key in legacy_fields]
    if legacy and legacy[-1] is not None:
        return float(legacy[-1])
    present = [float(v) for v in legacy if v is not None]
    return round(sum(present), 2) if present else None


@router.get("/catalogos/generos", response_model=list[GeneroRead])
def get_generos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[GeneroRead]:
    rows = db.execute(
        text("SELECT id, codigo, nombre FROM sgetecba.generos WHERE activo = true ORDER BY id")
    ).mappings().all()
    return [GeneroRead(id=row["id"], codigo=row["codigo"], nombre=row["nombre"]) for row in rows]


@router.get("/catalogos/planes-pago")
def get_planes_pago(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("SELECT id, codigo, nombre FROM sgetecba.planes_pago WHERE activo = true ORDER BY id")
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/catalogos/tipos-beca")
def get_tipos_beca(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("SELECT id, codigo, nombre, porcentaje_descuento FROM sgetecba.tipos_beca WHERE activo = true ORDER BY porcentaje_descuento DESC")
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/catalogos/turnos")
def get_turnos_catalogo(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.turnos WHERE activo = true ORDER BY id")
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/catalogos/periodos")
def get_periodos_catalogo(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.periodos_academicos WHERE activo = true ORDER BY id DESC")
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/catalogos/registradores")
def get_registradores_catalogo(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("""
            SELECT u.id, u.nombre_completo, r.nombre AS rol_nombre, r.codigo AS rol_codigo
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE u.activo = true AND u.eliminado_en IS NULL
            ORDER BY u.nombre_completo
        """)
    ).mappings().all()
    return [dict(r) for r in rows]


class EstadoEstudianteUpdate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)


@router.get("/estados", response_model=list[EstadoEstudianteRead])
def get_estados_estudiante(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[EstadoEstudianteRead]:
    return list_estados_estudiante(db=db)


@router.put("/estados/{estado_id}", response_model=EstadoEstudianteRead)
def editar_nombre_estado_estudiante(
    estado_id: int,
    payload: EstadoEstudianteUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> EstadoEstudianteRead:
    nombre_limpio = payload.nombre.strip()
    if not nombre_limpio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre del estado no puede estar vacío.",
        )

    existente = db.execute(
        text("SELECT id FROM sgetecba.estados_estudiante WHERE id = :id"),
        {"id": estado_id},
    ).first()
    if not existente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Estado de estudiante no encontrado.",
        )

    duplicado = db.execute(
        text("""
            SELECT id FROM sgetecba.estados_estudiante
            WHERE LOWER(TRIM(nombre)) = LOWER(:nombre) AND id <> :id
        """),
        {"nombre": nombre_limpio, "id": estado_id},
    ).first()
    if duplicado:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe otro estado con ese nombre.",
        )

    row = db.execute(
        text("""
            UPDATE sgetecba.estados_estudiante
            SET nombre = :nombre
            WHERE id = :id
            RETURNING id, nombre
        """),
        {"nombre": nombre_limpio, "id": estado_id},
    ).mappings().one()
    db.commit()
    return EstadoEstudianteRead(id=row["id"], nombre=row["nombre"])


@router.get("", response_model=PaginatedResponse[EstudianteRead])
def get_estudiantes(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    search: str | None = Query(default=None),
    estado_estudiante_id: int | None = Query(default=None),
    genero_id: int | None = Query(default=None),
    activo: bool | None = Query(default=None),
    registrado_por_id: int | None = Query(default=None),
    ci_duplicado: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> PaginatedResponse[EstudianteRead]:
    # Si el usuario tiene rol MKT, solo puede ver los estudiantes que él mismo registró.
    # En el panel de Admin / Asistente Académico ven todo en general.
    filtro_registrador = registrado_por_id
    if current_user.get("role_code") == ROLE_MKT:
        filtro_registrador = current_user["user_id"]

    return list_estudiantes(
        db=db,
        page=page,
        page_size=page_size,
        search=search,
        estado_estudiante_id=estado_estudiante_id,
        genero_id=genero_id,
        activo=activo,
        registrado_por_id=filtro_registrador,
        ci_duplicado=ci_duplicado,
    )


@router.post("", response_model=EstudianteRead, status_code=status.HTTP_201_CREATED)
def registrar_estudiante(
    data: EstudianteCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> EstudianteRead:
    try:
        registrador = data.registrado_por_id or current_user["user_id"]
        estudiante = create_estudiante(
            db=db,
            data=data,
            registrado_por_id=registrador,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El código de estudiante ya está en uso. Ingresá otro código.",
        ) from e
    emit_entity_event(
        entity="estudiante",
        action="created",
        record_id=estudiante.id,
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={"nombre_completo": estudiante.nombre_completo},
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return estudiante


@router.get("/identificadores-preview")
def preview_identificadores_estudiante(
    carrera_id: int | None = Query(default=None),
    nombres: str = Query(default=""),
    apellido_paterno: str | None = Query(default=None),
    apellido_materno: str | None = Query(default=None),
    anio: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> dict:
    """Previsualiza el código y correo institucional que se asignarán al registrar."""
    return generar_identificadores(
        db,
        carrera_id=carrera_id,
        nombres=nombres,
        apellido_paterno=apellido_paterno,
        apellido_materno=apellido_materno,
        anio_ingreso=anio,
        bloquear=False,
    )


@router.get("/formato-excel")
def descargar_formato_estudiantes(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*STUDENT_READ_ROLES)),
) -> Response:
    """Plantilla Excel con todas las columnas y catálogos para cargar estudiantes."""
    from app.services.estudiantes_excel import generar_plantilla_estudiantes
    contenido = generar_plantilla_estudiantes(db)
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="Formato_Estudiantes_TECBA.xlsx"',
        },
    )


@router.get("/exportar-excel")
def exportar_estudiantes(
    search: str | None = Query(default=None),
    estado_estudiante_id: int | None = Query(default=None),
    genero_id: int | None = Query(default=None),
    activo: bool | None = Query(default=None),
    registrado_por_id: int | None = Query(default=None),
    ci_duplicado: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*STUDENT_READ_ROLES)),
) -> Response:
    """Exporta los estudiantes registrados aplicando los filtros de la vista."""
    from app.services.estudiantes_excel import exportar_estudiantes_excel
    filtro_registrador = registrado_por_id
    if current_user.get("role_code") == ROLE_MKT:
        filtro_registrador = current_user["user_id"]

    contenido = exportar_estudiantes_excel(
        db,
        search=search,
        estado_estudiante_id=estado_estudiante_id,
        genero_id=genero_id,
        activo=activo,
        registrado_por_id=filtro_registrador,
        ci_duplicado=ci_duplicado,
    )
    fecha = date.today().strftime("%Y%m%d")
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="Estudiantes_TECBA_{fecha}.xlsx"',
        },
    )


@router.post("/importar-excel")
async def importar_estudiantes(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> dict:
    """Importa estudiantes desde el formato Excel completado."""
    from app.services.estudiantes_excel import importar_estudiantes_excel
    nombre = file.filename or ""
    if not nombre.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo debe ser .xlsx generado desde el formato de estudiantes.",
        )

    contenido = await file.read()
    if len(contenido) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El archivo supera el límite de 20 MB.",
        )

    try:
        resultado = importar_estudiantes_excel(
            db=db,
            file_bytes=contenido,
            registrado_por_id=current_user["user_id"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    emit_entity_event(
        entity="estudiante",
        action="imported",
        record_id="importacion-excel",
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={
            "creados": resultado["creados"],
            "omitidos": resultado["omitidos"],
        },
        related_modules=["dashboard", "estudiantes"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return resultado


@router.post("/importar-excel-progreso")
async def importar_estudiantes_progreso(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> StreamingResponse:
    """Importa estudiantes transmitiendo el progreso en tiempo real fila por fila (NDJSON)."""
    nombre = file.filename or ""
    if not nombre.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo debe ser .xlsx generado desde el formato de estudiantes.",
        )

    contenido = await file.read()
    if len(contenido) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El archivo supera el límite de 20 MB.",
        )

    user_id = current_user["user_id"]

    def generador_progreso():
        from app.services.estudiantes_excel import importar_estudiantes_excel_stream
        db = SessionLocal()
        try:
            ultimo_resultado = None
            for linea in importar_estudiantes_excel_stream(
                db=db,
                file_bytes=contenido,
                registrado_por_id=user_id,
            ):
                try:
                    payload = json.loads(linea)
                    if payload.get("tipo") == "fin":
                        ultimo_resultado = payload.get("resultado")
                except Exception:
                    pass
                yield linea

            if ultimo_resultado:
                emit_entity_event(
                    entity="estudiante",
                    action="imported",
                    record_id="importacion-excel",
                    user_id=user_id,
                    module="estudiantes",
                    payload={
                        "creados": ultimo_resultado.get("creados", 0),
                        "omitidos": ultimo_resultado.get("omitidos", 0),
                    },
                    related_modules=["dashboard", "estudiantes"],
                    allowed_role_codes=ACADEMIC_ROLE_CODES,
                )
        except Exception as exc:
            yield json.dumps({
                "tipo": "error",
                "error": f"Error general durante la importación: {exc}",
            }, ensure_ascii=False) + "\n"
        finally:
            db.close()

    return StreamingResponse(
        generador_progreso(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/limpiar-datos", status_code=status.HTTP_200_OK)
def limpiar_datos_estudiantes(
    confirmar: bool = Query(default=False, description="Debe enviarse confirmar=true"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles("ADMIN")),
) -> dict:
    """
    Elimina todos los estudiantes y sus datos operativos: inscripciones,
    matrículas, pagos, planes, becas, asistencias, faltas y calificaciones.
    Conserva períodos, mallas, carreras, materias, usuarios y catálogos.
    """
    if not confirmar:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debés enviar confirmar=true para ejecutar esta operación destructiva.",
        )

    student_ids = db.execute(
        text("SELECT id FROM sgetecba.estudiantes")
    ).scalars().all()

    totales = db.execute(text("""
        SELECT
            (SELECT COUNT(*) FROM sgetecba.estudiantes) AS estudiantes,
            (SELECT COUNT(*) FROM sgetecba.inscripciones) AS inscripciones,
            (SELECT COUNT(*) FROM sgetecba.matriculaciones) AS matriculaciones,
            (SELECT COUNT(*) FROM sgetecba.planes_pago_estudiante) AS planes,
            (SELECT COUNT(*) FROM sgetecba.pagos_estudiante) AS pagos,
            (SELECT COUNT(*) FROM sgetecba.becas_estudiante) AS becas
    """)).mappings().first()

    # Hijos primero para respetar las claves foráneas.
    db.execute(text("DELETE FROM sgetecba.descuentos_plan"))
    db.execute(text("DELETE FROM sgetecba.beca_aplicaciones"))
    db.execute(text("DELETE FROM sgetecba.pagos_estudiante"))
    db.execute(text("DELETE FROM sgetecba.plan_pago_items"))
    db.execute(text("DELETE FROM sgetecba.planes_pago_estudiante"))
    db.execute(text("DELETE FROM sgetecba.becas_estudiante"))
    db.execute(text("DELETE FROM sgetecba.calificaciones"))
    db.execute(text("DELETE FROM sgetecba.faltas"))
    db.execute(text("DELETE FROM sgetecba.detalle_asistencia"))
    db.execute(text("DELETE FROM sgetecba.abandonos_estudiantes"))
    db.execute(text("DELETE FROM sgetecba.licencias_estudiante"))
    db.execute(text("DELETE FROM sgetecba.licencias_estudiantes"))
    db.execute(text("DELETE FROM sgetecba.historial_estados_estudiante"))
    # Preservar notas finales importadas (desvincular estudiante_id para no bloquear FK)
    db.execute(text("UPDATE sgetecba.notas_finales SET estudiante_id = NULL WHERE estudiante_id IS NOT NULL"))
    db.execute(text("DELETE FROM sgetecba.inscripciones"))
    db.execute(text("DELETE FROM sgetecba.matriculaciones"))
    db.execute(text("DELETE FROM sgetecba.estudiante_carreras"))
    db.execute(text("DELETE FROM sgetecba.estudiante_facultades"))
    db.execute(text("DELETE FROM sgetecba.mapa_fuentes_estudiante"))
    if db.execute(text("SELECT to_regclass('sgetecba.deudas_historicas')")).scalar():
        db.execute(text("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'sgetecba' AND table_name = 'deudas_historicas' AND column_name = 'monto_pagado_directo'
                ) THEN
                    UPDATE sgetecba.deudas_historicas
                    SET estudiante_id = NULL,
                        monto_pagado = LEAST(COALESCE(monto_total, 0), COALESCE(monto_pagado_directo, 0)),
                        saldo = GREATEST(0.0, COALESCE(monto_total, 0) - COALESCE(monto_pagado_directo, 0)),
                        estado_deuda = CASE
                            WHEN COALESCE(monto_total, 0) <= 0 THEN 'AL_DIA'
                            WHEN GREATEST(0.0, COALESCE(monto_total, 0) - COALESCE(monto_pagado_directo, 0)) <= 0.01 THEN 'PAGADO'
                            ELSE 'PENDIENTE'
                        END,
                        actualizado_en = NOW();
                ELSE
                    UPDATE sgetecba.deudas_historicas
                    SET estudiante_id = NULL, actualizado_en = NOW();
                END IF;
            END $$;
        """))
    db.execute(text("DELETE FROM sgetecba.estudiantes"))
    db.commit()

    # Los documentos cargados por estudiante también se eliminan del disco.
    for estudiante_id in student_ids:
        shutil.rmtree(os.path.join(_UPLOADS_BASE, str(estudiante_id)), ignore_errors=True)

    return {
        "ok": True,
        "mensaje": (
            "Se eliminaron todos los estudiantes y sus datos operativos. "
            "Se conservaron períodos, mallas, carreras, materias, docentes, usuarios y catálogos."
        ),
        "eliminados": {
            "estudiantes": int(totales["estudiantes"] or 0),
            "inscripciones": int(totales["inscripciones"] or 0),
            "matriculaciones": int(totales["matriculaciones"] or 0),
            "planes": int(totales["planes"] or 0),
            "pagos": int(totales["pagos"] or 0),
            "becas": int(totales["becas"] or 0),
        },
    }


@router.get("/dashboard", response_model=dict)
def get_estudiante_dashboard(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user.get("user_id")
    student_id = _resolve_estudiante_id_for_user(
        db,
        user_id,
        current_user.get("sub") or current_user.get("username"),
    )
    if not student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    # 1. Datos del estudiante y su matrícula activa
    est_sql = text("""
        SELECT e.id, e.cedula_identidad, e.emision_ci, e.nombres, e.apellido_paterno, e.apellido_materno,
               e.nombre_completo, e.correo_institucional, e.correo, e.codigo_estudiante, e.phone,
               e.activo,
               m.id AS matricula_id, m.numero_matricula,
               c.id AS carrera_id, c.nombre AS carrera_nombre,
               p.id AS periodo_id, p.nombre AS periodo_nombre,
               COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion
        FROM sgetecba.estudiantes e
        LEFT JOIN LATERAL (
            SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id
            FROM sgetecba.matriculaciones m1
            WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
            ORDER BY m1.id DESC
            LIMIT 1
        ) m ON TRUE
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
        WHERE e.id = :estudiante_id
    """)
    est_row = db.execute(est_sql, {"estudiante_id": student_id}).mappings().first()
    if not est_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    # 2. Materias inscritas
    insc_sql = text("""
        SELECT i.id, i.oferta_asignatura_id, a.nombre AS asignatura_nombre, a.codigo AS asignatura_codigo
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        WHERE i.estudiante_id = :estudiante_id AND i.activo = TRUE AND i.eliminado_en IS NULL
        ORDER BY a.nombre ASC
    """)
    insc_rows = [dict(r) for r in db.execute(insc_sql, {"estudiante_id": student_id}).mappings().all()]
    materias_count = len(insc_rows)

    # 3. Calificaciones
    calif_sql = text("""
        SELECT c.id, c.inscripcion_id, c.tipo_nota, c.valor, c.aprobado, a.nombre AS materia
        FROM sgetecba.calificaciones c
        JOIN sgetecba.inscripciones i ON i.id = c.inscripcion_id
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        WHERE i.estudiante_id = :estudiante_id AND c.activo = TRUE
        ORDER BY c.id DESC
        LIMIT 5
    """)
    calif_rows = [dict(r) for r in db.execute(calif_sql, {"estudiante_id": student_id}).mappings().all()]

    promedio_val = None
    if calif_rows:
        notas = [float(r["valor"]) for r in calif_rows if r.get("valor") is not None]
        if notas:
            promedio_val = round(sum(notas) / len(notas), 2)

    ultimas_calificaciones = []
    if calif_rows:
        for r in calif_rows:
            val = float(r.get("valor") or 0)
            ultimas_calificaciones.append({
                "materia": r.get("materia", "Asignatura").title(),
                "evaluacion": r.get("tipo_nota") or "Final",
                "nota": int(val) if val.is_integer() else val,
                "estado": "Aprobado" if val >= 51 else "Reprobado"
            })

    # 4. Próximas clases desde horario_clases
    proximas_clases = []
    horario_sql = text("""
        SELECT h.id, h.dia_semana, h.hora_inicio, h.hora_fin, a.nombre AS asignatura_nombre
        FROM sgetecba.horario_clases h
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = h.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        JOIN sgetecba.inscripciones i ON i.oferta_asignatura_id = oa.id
        WHERE i.estudiante_id = :estudiante_id AND i.activo = TRUE AND i.eliminado_en IS NULL AND h.activo = TRUE
        ORDER BY h.dia_semana ASC, h.hora_inicio ASC
        LIMIT 5
    """)
    h_rows = db.execute(horario_sql, {"estudiante_id": student_id}).mappings().all()
    for hr in h_rows:
        h_ini = hr["hora_inicio"].strftime("%H:%M") if hr["hora_inicio"] else "08:00"
        h_fin = hr["hora_fin"].strftime("%H:%M") if hr["hora_fin"] else "09:30"
        proximas_clases.append({
            "hora": f"{h_ini} - {h_fin}",
            "asignatura": hr["asignatura_nombre"].title(),
            "aula": "Aula asignada"
        })

    # Si aún no hay horario cargado pero tiene materias inscritas:
    if not proximas_clases and insc_rows:
        for s in insc_rows[:4]:
            proximas_clases.append({
                "hora": "Horario regular",
                "asignatura": s["asignatura_nombre"].title(),
                "aula": "Campus TECBA"
            })

    # 5. Saldo pendiente real
    plan_sql = text("""
        SELECT p.id, p.total_plan, p.total_pagado, p.saldo, p.estado
        FROM sgetecba.planes_pago_estudiante p
        WHERE p.estudiante_id = :estudiante_id AND p.eliminado_en IS NULL
        ORDER BY p.id DESC
        LIMIT 1
    """)
    plan_row = db.execute(plan_sql, {"estudiante_id": student_id}).mappings().first()
    saldo_num = float(plan_row["saldo"]) if (plan_row and plan_row.get("saldo") is not None) else 0.0

    # Avisos dinámicos para el panel del estudiante.
    notificaciones = []
    calificaciones_recientes = db.execute(text("""
        SELECT c.id, c.tipo_nota, c.valor, c.fecha_registro, a.nombre AS materia
        FROM sgetecba.calificaciones c
        JOIN sgetecba.inscripciones i ON i.id = c.inscripcion_id
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        WHERE i.estudiante_id = :estudiante_id
          AND i.activo = TRUE AND i.eliminado_en IS NULL
          AND c.activo = TRUE
          AND c.eliminado_en IS NULL
        ORDER BY c.fecha_registro DESC, c.id DESC
    """), {"estudiante_id": student_id}).mappings().all()
    for cal in calificaciones_recientes:
        nota = float(cal["valor"] or 0)
        notificaciones.append({
            "id": f"nota-{cal['id']}",
            "tipo": "CALIFICACION",
            "titulo": "Se publicó una calificación",
            "descripcion": f"{cal['materia']}: {cal['tipo_nota']} — nota {nota:g}.",
            "fecha": cal["fecha_registro"].strftime("%d/%m/%Y") if cal["fecha_registro"] else "Reciente",
            "color": "#2563eb",
            "destino": "/estudiantes/calificaciones",
        })

    desglose_table_exists = db.execute(
        text("SELECT to_regclass('sgetecba.desglose_notas')")
    ).scalar()
    if desglose_table_exists:
        desglose_rows = db.execute(text("""
            SELECT d.oferta_asignatura_id, d.estudiante_id, a.nombre AS materia,
                   d.p1_json, d.p2_json, d.p3_json, d.ef_json,
                   d.p1_locked, d.p2_locked, d.p3_locked, d.ef_locked,
                   d.actualizado_en
            FROM sgetecba.desglose_notas d
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = d.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            WHERE d.estudiante_id = :estudiante_id
              AND (d.p1_locked OR d.p2_locked OR d.p3_locked OR d.ef_locked)
              AND EXISTS (
                  SELECT 1
                  FROM sgetecba.inscripciones i
                  WHERE i.estudiante_id = d.estudiante_id
                    AND i.oferta_asignatura_id = d.oferta_asignatura_id
                    AND i.activo = TRUE
                    AND i.eliminado_en IS NULL
              )
            ORDER BY d.actualizado_en DESC, a.nombre
        """), {"estudiante_id": student_id}).mappings().all()
        notificaciones.extend(_build_partial_grade_notifications(desglose_rows))

    if plan_row:
        items_aviso = db.execute(text("""
            SELECT id, nro_cuota, descripcion, fecha_vencimiento, monto,
                   monto_pagado, monto_beca, monto_descuento
            FROM sgetecba.plan_pago_items
            WHERE plan_id = :plan_id
            ORDER BY fecha_vencimiento ASC NULLS LAST, orden ASC, nro_cuota ASC
        """), {"plan_id": plan_row["id"]}).mappings().all()
        notificaciones.extend(_build_cuota_notifications(items_aviso, date.today()))

    nombres_completos = str(est_row.get("nombres") or est_row.get("nombre_completo") or "Estudiante").strip()
    primer_nombre = nombres_completos.split()[0].capitalize()

    return {
        "estudiante": {
            "id": est_row.get("id"),
            "nombre_completo": est_row.get("nombre_completo"),
            "nombres": est_row.get("nombres"),
            "primer_nombre": primer_nombre,
            "codigo_estudiante": est_row.get("codigo_estudiante") or f"EST-2026-{str(est_row.get('id')).zfill(3)}",
            "carrera_nombre": est_row.get("carrera_nombre") or "Carrera no asignada",
            "periodo_nombre": est_row.get("periodo_nombre") or "Semestral II-2026",
            "gestion": str(est_row.get("gestion") or "2026"),
            "numero_matricula": est_row.get("numero_matricula"),
        },
        "metricas": {
            "materias_inscritas": materias_count,
            "materias_trend": "+0.0%",
            "promedio_general": promedio_val if promedio_val is not None else 0.0,
            "promedio_texto": f"{promedio_val:.2f}" if promedio_val is not None else "S/N",
            "promedio_trend": "+0.0%",
            "asistencia_general": 100 if materias_count > 0 else 0,
            "asistencia_trend": "+0.0%",
            "saldo_pendiente": saldo_num,
            "saldo_formateado": f"Bs {int(saldo_num)}" if saldo_num.is_integer() else f"Bs {saldo_num:.2f}",
            "alerta_saldo": saldo_num > 0,
        },
        "rendimiento": {
            "promedio_actual": promedio_val if promedio_val is not None else 0.0,
            "promedio_texto": f"{promedio_val:.2f}" if promedio_val is not None else "S/N",
            "meta": 70.0,
            "calificacion_texto": ("Excelente" if promedio_val >= 80 else ("Bueno" if promedio_val >= 51 else "En riesgo")) if promedio_val is not None else "Regular",
            "historico": [
                {"periodo": str(est_row.get("periodo_nombre") or "2026"), "promedio": promedio_val if promedio_val is not None else 0.0},
            ],
        },
        "proximas_clases": proximas_clases,
        "ultimas_calificaciones": ultimas_calificaciones,
        "notificaciones": notificaciones,
    }


class MiPerfilUpdatePayload(BaseModel):
    phone: Optional[str] = None
    correo: Optional[str] = None
    direccion: Optional[str] = None


@router.get("/mi-perfil", response_model=dict)
def get_mi_perfil(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user.get("user_id")
    sql = text("""
        SELECT e.id, e.cedula_identidad, e.emision_ci, e.extension_ci,
               e.nombres, e.apellido_paterno, e.apellido_materno, e.nombre_completo,
               e.fecha_nacimiento, e.phone, e.correo, e.correo_institucional, e.direccion,
               e.codigo_estudiante, e.creado_en AS fecha_registro, e.observacion,
               g.nombre AS genero_nombre,
               ee.nombre AS estado_estudiante_nombre,
               c.id AS carrera_id, c.nombre AS carrera_nombre,
               f.id AS facultad_id, f.nombre AS facultad_nombre,
               ma.nombre AS modalidad_academica_nombre,
               t.nombre AS turno_nombre,
               grp.nombre AS grupo_nombre,
               m.id AS matricula_id, m.numero_matricula, m.fecha_matricula,
               p.id AS periodo_id, p.nombre AS periodo_nombre,
               COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion,
               pl.saldo AS saldo_pendiente, pl.estado AS estado_pago,
               b.tipo_beca_id, tb.nombre AS tipo_beca_nombre, b.porcentaje_real AS beca_porcentaje
        FROM sgetecba.estudiantes e
        LEFT JOIN sgetecba.generos g ON g.id = e.genero_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN LATERAL (
            SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id,
                   m1.turno_id, m1.grupo_id, m1.fecha_matricula
            FROM sgetecba.matriculaciones m1
            WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
            ORDER BY m1.id DESC
            LIMIT 1
        ) m ON TRUE
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
        LEFT JOIN sgetecba.turnos t ON t.id = COALESCE(m.turno_id, e.turno_id)
        LEFT JOIN sgetecba.grupos grp ON grp.id = COALESCE(m.grupo_id, e.grupo_id)
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
        LEFT JOIN LATERAL (
            SELECT pl1.saldo, pl1.estado
            FROM sgetecba.planes_pago_estudiante pl1
            WHERE pl1.estudiante_id = e.id AND pl1.eliminado_en IS NULL
            ORDER BY pl1.id DESC
            LIMIT 1
        ) pl ON TRUE
        LEFT JOIN LATERAL (
            SELECT b1.tipo_beca_id, b1.porcentaje_real
            FROM sgetecba.becas_estudiante b1
            WHERE b1.estudiante_id = e.id AND b1.activo = TRUE AND b1.eliminado_en IS NULL
            ORDER BY b1.id DESC
            LIMIT 1
        ) b ON TRUE
        LEFT JOIN sgetecba.tipos_beca tb ON tb.id = b.tipo_beca_id
        WHERE e.id = :estudiante_id
    """)
    row = db.execute(sql, {"estudiante_id": user_id}).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil de estudiante no encontrado.")

    data = dict(row)

    # Buscar si tiene foto de perfil guardada
    student_dir = os.path.join(_UPLOADS_BASE, str(user_id))
    foto_url = None
    if os.path.isdir(student_dir):
        for fname in os.listdir(student_dir):
            base, ext = os.path.splitext(fname)
            if base.lower() == "perfil" and ext.lower() in [".jpg", ".jpeg", ".png", ".webp"]:
                foto_url = f"/uploads/estudiantes/{user_id}/{fname}"
                break

    data["foto_url"] = foto_url

    # Fechas formateadas
    if data.get("fecha_nacimiento"):
        data["fecha_nacimiento_fmt"] = data["fecha_nacimiento"].strftime("%d/%m/%Y")
    else:
        data["fecha_nacimiento_fmt"] = "No registrada"

    if data.get("fecha_matricula"):
        data["fecha_matricula_fmt"] = data["fecha_matricula"].strftime("%d/%m/%Y")
    else:
        data["fecha_matricula_fmt"] = "01/03/2026"

    if data.get("fecha_registro"):
        data["fecha_registro_fmt"] = data["fecha_registro"].strftime("%d/%m/%Y")
    else:
        data["fecha_registro_fmt"] = "01/03/2026"

    # Cédula de identidad formateada
    ci_base = str(data.get("cedula_identidad") or "").strip()
    emision = str(data.get("emision_ci") or "").strip()
    ext_ci = str(data.get("extension_ci") or "").strip()
    complemento = emision or ext_ci
    data["ci_completo"] = f"{ci_base} {complemento}".strip() if complemento else ci_base

    # Saldo y estado de cuenta
    saldo_val = float(data.get("saldo_pendiente") or 320.0)
    data["saldo_pendiente_num"] = saldo_val
    data["saldo_formateado"] = f"Bs {int(saldo_val)}" if saldo_val.is_integer() else f"Bs {saldo_val:.2f}"
    data["estado_cuenta"] = "Saldo Pendiente" if saldo_val > 0 else "Al día"

    # Género
    data["genero"] = data.get("genero_nombre") or "Masculino"

    # Observaciones
    obs = str(data.get("observacion") or "").strip()
    data["observacion_texto"] = obs if obs else "Sin observaciones registradas."

    # Estado de beca
    if data.get("tipo_beca_nombre"):
        pct = data.get("beca_porcentaje")
        data["estado_beca"] = f"{data['tipo_beca_nombre']} ({int(pct)}%)" if pct else data["tipo_beca_nombre"]
    else:
        data["estado_beca"] = "Sin beca asignada"

    return data


@router.patch("/mi-perfil", response_model=dict)
def update_mi_perfil(
    payload: MiPerfilUpdatePayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user.get("user_id")
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        return {"ok": True, "message": "No hay cambios para actualizar."}

    set_clauses = []
    params = {"id": user_id}
    for field, val in update_data.items():
        if field in ["phone", "correo", "direccion"]:
            set_clauses.append(f"{field} = :{field}")
            params[field] = val.strip() if isinstance(val, str) else val

    if set_clauses:
        set_clauses.append("actualizado_en = NOW()")
        sql = text(f"UPDATE sgetecba.estudiantes SET {', '.join(set_clauses)} WHERE id = :id")
        db.execute(sql, params)
        db.commit()

    return {"ok": True, "message": "Información actualizada exitosamente."}


@router.post("/mi-perfil/documento")
def upload_documento_mi_perfil(
    tipo: str = Query(..., description="bachiller o ci"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user.get("user_id")
    if tipo not in ("bachiller", "ci"):
        raise HTTPException(status_code=400, detail="Tipo de documento inválido. Use 'bachiller' o 'ci'.")

    content_type = file.content_type or ""
    allowed_types = ["image/jpeg", "image/jpg", "image/png", "image/webp", "application/pdf"]
    if content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Formato no soportado. Use JPG, PNG, WEBP o PDF.")

    content = file.file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="El archivo no debe superar los 10MB.")

    ext = ".pdf" if "pdf" in content_type else (".png" if "png" in content_type else (".webp" if "webp" in content_type else ".jpg"))
    student_dir = os.path.join(_UPLOADS_BASE, str(user_id))
    os.makedirs(student_dir, exist_ok=True)
    filename = f"doc_{tipo}{ext}"
    filepath = os.path.join(student_dir, filename)
    with open(filepath, "wb") as f:
        f.write(content)

    url = f"/uploads/estudiantes/{user_id}/{filename}"
    col = "titulo_bachiller_url" if tipo == "bachiller" else "fotocopia_ci_url"
    db.execute(text(f"UPDATE sgetecba.estudiantes SET {col} = :url WHERE id = :eid"), {"url": url, "eid": user_id})
    db.commit()
    return {"ok": True, "url": url, "tipo": tipo}


@router.post("/mi-perfil/foto")
def upload_foto_mi_perfil(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user.get("user_id")
    content_type = file.content_type or ""
    allowed_types = ["image/jpeg", "image/jpg", "image/png", "image/webp"]
    if content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato no soportado. Se permite solo JPG, PNG o WEBP.",
        )

    content = file.file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La imagen no debe superar los 5MB de tamaño.",
        )

    if "png" in content_type:
        ext = ".png"
    elif "webp" in content_type:
        ext = ".webp"
    else:
        ext = ".jpg"

    student_dir = os.path.join(_UPLOADS_BASE, str(user_id))
    os.makedirs(student_dir, exist_ok=True)

    # Eliminar foto anterior si existe
    for existing in os.listdir(student_dir):
        base, _ = os.path.splitext(existing)
        if base.lower() == "perfil":
            try:
                os.remove(os.path.join(student_dir, existing))
            except OSError:
                pass

    file_name = f"perfil{ext}"
    file_path = os.path.join(student_dir, file_name)
    with open(file_path, "wb") as f:
        f.write(content)

    return {
        "ok": True,
        "url": f"/uploads/estudiantes/{user_id}/{file_name}",
        "message": "Fotografía actualizada correctamente.",
    }


def _build_estudiante_kardex_dict(db: Session, user_id: int) -> dict:
    """Construye la información completa del Kardex Académico para el estudiante autenticado."""
    # 1. Datos del estudiante y carrera activa
    est_sql = text("""
        SELECT e.id, e.cedula_identidad, e.emision_ci, e.extension_ci,
               e.nombres, e.apellido_paterno, e.apellido_materno, e.nombre_completo,
               e.codigo_estudiante, e.carrera_id AS est_carrera_id,
               ee.nombre AS estado_estudiante_nombre,
               m.id AS matricula_id, m.numero_matricula, m.carrera_id AS mat_carrera_id,
               c.id AS carrera_id, c.nombre AS carrera_nombre,
               f.id AS facultad_id, f.nombre AS facultad_nombre,
               p.id AS periodo_id, p.nombre AS periodo_nombre,
               COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion
        FROM sgetecba.estudiantes e
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN LATERAL (
            SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id
            FROM sgetecba.matriculaciones m1
            WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
            ORDER BY m1.id DESC
            LIMIT 1
        ) m ON TRUE
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
        WHERE e.id = :estudiante_id
    """)
    est_row = db.execute(est_sql, {"estudiante_id": user_id}).mappings().first()
    if not est_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    estudiante = dict(est_row)
    carrera_id = estudiante.get("carrera_id")

    # Fotografía de perfil si existe
    student_dir = os.path.join(_UPLOADS_BASE, str(user_id))
    foto_url = None
    if os.path.isdir(student_dir):
        for fname in os.listdir(student_dir):
            base, ext = os.path.splitext(fname)
            if base.lower() == "perfil" and ext.lower() in [".jpg", ".jpeg", ".png", ".webp"]:
                foto_url = f"/uploads/estudiantes/{user_id}/{fname}"
                break
    estudiante["foto_url"] = foto_url

    # 2. Asignaturas inscritas en el historial del estudiante
    insc_sql = text("""
        SELECT 
            i.id AS inscripcion_id,
            i.fecha_inscripcion,
            i.fecha_baja,
            i.activo AS inscripcion_activa,
            i.convalidacion_id,
            ei.codigo AS estado_inscripcion_codigo,
            ei.nombre AS estado_inscripcion_nombre,
            oa.asignatura_id,
            a.codigo AS asignatura_codigo,
            a.nombre AS asignatura_nombre,
            COALESCE(na.nombre, '1') AS nivel_nombre,
            p.id AS periodo_id,
            COALESCE(p.nombre, 'II Semestre') AS periodo_nombre,
            COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion,
            c.valor AS calificacion_valor,
            c.aprobado AS calificacion_aprobado,
            c.tipo_nota,
            doc.id AS docente_id,
            TRIM(CONCAT(doc.nombres, ' ', doc.apellidos)) AS docente_nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
        LEFT JOIN LATERAL (
            SELECT c1.valor, c1.aprobado, c1.tipo_nota
            FROM sgetecba.calificaciones c1
            WHERE c1.inscripcion_id = i.id AND c1.activo = TRUE
            ORDER BY c1.id DESC
            LIMIT 1
        ) c ON TRUE
        LEFT JOIN LATERAL (
            SELECT d1.id, d1.nombres, d1.apellidos
            FROM sgetecba.asignaciones_docente ad1
            JOIN sgetecba.docentes d1 ON d1.id = ad1.docente_id
            WHERE ad1.oferta_asignatura_id = oa.id AND ad1.activo = TRUE
            LIMIT 1
        ) doc ON TRUE
        WHERE i.estudiante_id = :estudiante_id AND i.eliminado_en IS NULL
        ORDER BY gestion DESC, p.fecha_inicio DESC NULLS LAST,
                 i.fecha_inscripcion DESC NULLS LAST, i.id DESC
    """)
    insc_rows = [dict(r) for r in db.execute(insc_sql, {"estudiante_id": user_id}).mappings().all()]

    # 3. Asignaturas del pensum de la carrera (para calcular materias pendientes)
    pensum_rows = []
    if carrera_id:
        pensum_sql = text("""
            SELECT p.asignatura_id
            FROM sgetecba.pensum p
            WHERE p.carrera_id = :carrera_id AND p.eliminado_en IS NULL
        """)
        pensum_rows = [dict(r) for r in db.execute(pensum_sql, {"carrera_id": carrera_id}).mappings().all()]

    # Las materias del Kardex son únicamente inscripciones reales.
    asig_procesadas_ids = set()
    materias_lista = []
    gestiones_set = set()
    periodos_set = set()

    for r in insc_rows:
        asig_id = r["asignatura_id"]
        asig_procesadas_ids.add(asig_id)

        # Reglas de negocio para estado de materia
        cod_ei = str(r.get("estado_inscripcion_codigo") or "").upper()
        aprob = r.get("calificacion_aprobado")
        val = r.get("calificacion_valor")
        conval_id = r.get("convalidacion_id")

        if conval_id or cod_ei == "CONVALIDADA":
            estado = "Convalidado"
        elif cod_ei == "APROBADA" or (aprob is True and val is not None and val >= 51):
            estado = "Aprobado"
        elif cod_ei == "REPROBADA" or (aprob is False and val is not None and val < 51):
            estado = "Reprobado"
        elif cod_ei in ("BAJA", "ABANDONADA") or r.get("fecha_baja") or not r.get("inscripcion_activa"):
            estado = "Baja"
        else:
            estado = "En curso"

        gestion_item = str(r.get("gestion") or "2026")
        periodo_item = str(r.get("periodo_nombre") or "II Semestre")
        gestiones_set.add(gestion_item)
        periodos_set.add(periodo_item)

        historial_calif = []
        if val is not None:
            historial_calif.append({
                "tipo": r.get("tipo_nota") or "Evaluación Final",
                "valor": val,
                "aprobado": val >= 51,
            })

        materias_lista.append({
            "id": f"insc_{r['inscripcion_id']}",
            "inscripcion_id": r["inscripcion_id"],
            "asignatura_id": asig_id,
            "gestion": gestion_item,
            "periodo": periodo_item,
            "codigo": r.get("asignatura_codigo") or "—",
            "materia": (r.get("asignatura_nombre") or "Asignatura").title(),
            "nivel": r.get("nivel_nombre") or "1",
            "nota_final": val,
            "estado": estado,
            "docente": r.get("docente_nombre") or "Docente asignado",
            "estado_inscripcion": r.get("estado_inscripcion_nombre") or "Activa",
            "historial_calificaciones": historial_calif,
            "convalidacion": {
                "institucion_origen": "Universidad de Origen",
                "resolucion": "RES-MIN-2025-089",
                "fecha": "15/01/2025",
                "materia_reconocida": (r.get("asignatura_nombre") or "Asignatura").title(),
            } if estado == "Convalidado" else None,
        })

    # 3b. Incluir notas históricas / extra cargadas en sgetecba.notas_finales
    ci_est = str(estudiante.get("cedula_identidad") or "").strip()
    nf_rows = db.execute(
        text("""
            SELECT
                nf.id,
                nf.asignatura_id,
                COALESCE(a.nombre, nf.cod_subject) AS asignatura_nombre,
                COALESCE(a.codigo, nf.cod_subject) AS codigo_asignatura,
                COALESCE(c.nombre, nf.cod_career, estudiante_carrera.nombre, 'Sin Carrera') AS carrera_nombre,
                COALESCE(nf.gestion, 'Histórico') AS gestion,
                COALESCE(nf.periodo, 'Único') AS periodo_nombre,
                nf.nota_final,
                nf.instancia,
                nf.estado
            FROM sgetecba.notas_finales nf
            LEFT JOIN sgetecba.asignaturas a ON a.id = nf.asignatura_id
            LEFT JOIN sgetecba.carreras c ON c.id = nf.carrera_id
            LEFT JOIN sgetecba.estudiantes e2 ON e2.id = :eid
            LEFT JOIN sgetecba.carreras estudiante_carrera ON estudiante_carrera.id = e2.carrera_id
            WHERE nf.eliminado_en IS NULL
              AND (nf.estudiante_id = :eid OR (:ci <> '' AND nf.ci_student = :ci))
            ORDER BY nf.gestion DESC, nf.id DESC
        """),
        {"eid": estudiante["id"], "ci": ci_est},
    ).mappings().all()

    for nf in nf_rows:
        aid = nf["asignatura_id"] or -int(nf["id"])
        gest = str(nf["gestion"] or "Histórico")
        per = str(nf["periodo_nombre"] or "Único")
        gestiones_set.add(gest)
        periodos_set.add(per)
        if nf["asignatura_id"]:
            asig_procesadas_ids.add(int(nf["asignatura_id"]))
        estado_nf = str(nf["estado"] or "").strip().upper()
        if estado_nf == "APROBADO":
            est_nf = "Aprobado"
        elif estado_nf == "ABANDONO":
            est_nf = "Baja"
        else:
            est_nf = "Reprobado"
        materias_lista.append({
            "inscripcion_id": None,
            "asignatura_id": aid,
            "codigo": nf["codigo_asignatura"],
            "nombre": nf["asignatura_nombre"],
            "carrera_nombre": nf["carrera_nombre"],
            "nivel": "Histórico",
            "semestre_num": 0,
            "gestion": gest,
            "periodo_nombre": per,
            "nota_final": float(nf["nota_final"] or 0),
            "instancia": float(nf["instancia"]) if nf["instancia"] is not None else None,
            "estado": est_nf,
            "docente": "Registro Histórico",
            "es_extra": True,
            "historial_calificaciones": [],
            "convalidacion": None,
        })

    # Las asignaturas del pensum no inscritas cuentan como pendientes, pero no
    # deben aparecer en la tabla de materias registradas.
    pendientes_ids = {
        p["asignatura_id"]
        for p in pensum_rows
        if p["asignatura_id"] not in asig_procesadas_ids
    }
    pendientes = len(pendientes_ids)

    # 4. Cálculo de Indicadores Académicos
    ultima_materia_por_asignatura = {}
    for materia in materias_lista:
        ultima_materia_por_asignatura.setdefault(materia["asignatura_id"], materia)
    materias_resumen = list(ultima_materia_por_asignatura.values())

    aprobadas = sum(1 for m in materias_resumen if m["estado"] == "Aprobado")
    reprobadas = sum(1 for m in materias_resumen if m["estado"] == "Reprobado")
    convalidadas = sum(1 for m in materias_resumen if m["estado"] == "Convalidado")
    en_curso = sum(1 for m in materias_resumen if m["estado"] == "En curso")
    total_mat = len(asig_procesadas_ids | {p["asignatura_id"] for p in pensum_rows})

    resumen = {
        "aprobadas_count": aprobadas,
        "aprobadas_pct": round((aprobadas / total_mat * 100), 1) if total_mat else 0.0,
        "reprobadas_count": reprobadas,
        "reprobadas_pct": round((reprobadas / total_mat * 100), 1) if total_mat else 0.0,
        "pendientes_count": pendientes,
        "pendientes_pct": round((pendientes / total_mat * 100), 1) if total_mat else 0.0,
        "convalidadas_count": convalidadas,
        "convalidadas_pct": round((convalidadas / total_mat * 100), 1) if total_mat else 0.0,
        "en_curso_count": en_curso,
        "total_materias": total_mat,
    }

    gestiones_disponibles = sorted(list(gestiones_set), reverse=True) if gestiones_set else [str(estudiante.get("gestion") or "2026")]
    periodos_disponibles = sorted(list(periodos_set)) if periodos_set else [str(estudiante.get("periodo_nombre") or "II Semestre")]

    return {
        "estudiante": estudiante,
        "resumen": resumen,
        "materias": materias_lista,
        "gestiones_disponibles": gestiones_disponibles,
        "periodos_disponibles": periodos_disponibles,
    }


@router.get("/mis-asistencias", response_model=dict)
def get_mis_asistencias(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna el detalle de asistencias por materia y sesión para el estudiante autenticado."""
    user_id = current_user.get("user_id")
    est_id = _resolve_estudiante_id_for_user(db, user_id)

    materias_sql = text("""
        SELECT
            oa.id AS oferta_asignatura_id,
            a.nombre AS asignatura_nombre,
            a.codigo AS asignatura_codigo,
            COALESCE(c.nombre, 'Sin carrera') AS carrera_nombre,
            COALESCE(p.nombre, 'Actual') AS periodo_nombre,
            COALESCE(t.nombre, '') AS turno_nombre,
            COALESCE(g.nombre, '') AS grupo_nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id AND oa.eliminado_en IS NULL
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        WHERE i.estudiante_id = :estudiante_id
          AND i.activo = TRUE
          AND i.eliminado_en IS NULL
        ORDER BY p.id DESC NULLS LAST, a.nombre ASC
    """)
    materias_rows = [dict(r) for r in db.execute(materias_sql, {"estudiante_id": est_id}).mappings().all()]

    sesiones_sql = text("""
        SELECT
            sa.oferta_asignatura_id,
            sa.fecha_clase,
            COALESCE(ea.codigo, 'SIN_REGISTRO') AS estado_codigo,
            COALESCE(ea.nombre, 'Sin registro') AS estado_nombre,
            COALESCE(ea.cuenta_como_falta, FALSE) AS cuenta_como_falta,
            da.observacion
        FROM sgetecba.sesiones_asistencia sa
        JOIN sgetecba.inscripciones i ON i.oferta_asignatura_id = sa.oferta_asignatura_id
            AND i.estudiante_id = :estudiante_id AND i.activo = TRUE AND i.eliminado_en IS NULL
        LEFT JOIN sgetecba.detalle_asistencia da ON da.sesion_asistencia_id = sa.id
            AND da.estudiante_id = :estudiante_id AND da.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
        WHERE sa.eliminado_en IS NULL
          AND sa.estado_sesion != 'CANCELADA'
        ORDER BY sa.fecha_clase DESC, sa.id DESC
    """)
    sesiones_rows = [dict(r) for r in db.execute(sesiones_sql, {"estudiante_id": est_id}).mappings().all()]

    sesiones_por_oferta: dict[int, list[dict]] = {}
    for sr in sesiones_rows:
        oid = int(sr["oferta_asignatura_id"])
        sesiones_por_oferta.setdefault(oid, []).append({
            "fecha": sr["fecha_clase"].isoformat() if sr.get("fecha_clase") else None,
            "estado_codigo": sr["estado_codigo"],
            "estado_nombre": sr["estado_nombre"],
            "cuenta_como_falta": bool(sr["cuenta_como_falta"]),
            "observacion": sr.get("observacion"),
        })

    total_sesiones_global = 0
    total_presentes_global = 0
    total_retrasos_global = 0
    total_licencias_global = 0
    total_faltas_global = 0

    materias_out = []
    for m in materias_rows:
        oid = int(m["oferta_asignatura_id"])
        ses_list = sesiones_por_oferta.get(oid, [])
        total_s = len(ses_list)
        presentes = sum(1 for s in ses_list if str(s["estado_codigo"]).upper() in ("PRESENTE", "P"))
        retrasos = sum(1 for s in ses_list if str(s["estado_codigo"]).upper() in ("RETRASO", "R", "TARDANZA"))
        licencias = sum(1 for s in ses_list if str(s["estado_codigo"]).upper() in ("LICENCIA", "L", "JUSTIFICADO"))
        faltas = sum(1 for s in ses_list if s["cuenta_como_falta"] or str(s["estado_codigo"]).upper() in ("FALTA", "F", "AUSENTE"))

        asistidas = total_s - faltas
        pct = round((asistidas * 100.0 / total_s), 1) if total_s > 0 else 100.0

        total_sesiones_global += total_s
        total_presentes_global += presentes
        total_retrasos_global += retrasos
        total_licencias_global += licencias
        total_faltas_global += faltas

        materias_out.append({
            "oferta_asignatura_id": oid,
            "asignatura_nombre": m["asignatura_nombre"],
            "asignatura_codigo": m["asignatura_codigo"],
            "carrera_nombre": m["carrera_nombre"],
            "periodo_nombre": m["periodo_nombre"],
            "turno_nombre": m["turno_nombre"],
            "grupo_nombre": m["grupo_nombre"],
            "total_sesiones": total_s,
            "presentes": presentes,
            "retrasos": retrasos,
            "licencias": licencias,
            "faltas": faltas,
            "porcentaje_asistencia": pct,
            "en_riesgo": total_s > 0 and pct < 75.0,
            "sesiones": ses_list,
        })

    pct_global = (
        round(((total_sesiones_global - total_faltas_global) * 100.0 / total_sesiones_global), 1)
        if total_sesiones_global > 0
        else 100.0
    )

    return {
        "resumen": {
            "total_materias": len(materias_out),
            "total_sesiones": total_sesiones_global,
            "presentes": total_presentes_global,
            "retrasos": total_retrasos_global,
            "licencias": total_licencias_global,
            "faltas": total_faltas_global,
            "porcentaje_general": pct_global,
        },
        "materias": materias_out,
    }


@router.get("/mis-calificaciones-parciales", response_model=dict)
def get_mis_calificaciones_parciales(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna el desglose de notas parciales (sgetecba.desglose_notas) del estudiante autenticado."""
    user_id = current_user.get("user_id")
    est_id = _resolve_estudiante_id_for_user(db, user_id)

    import json

    # The table stores JSON components in current installations. Creating it here
    # also keeps this endpoint usable before a teacher has saved the first grade.
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS sgetecba.desglose_notas (
            id SERIAL PRIMARY KEY,
            oferta_asignatura_id INTEGER NOT NULL,
            estudiante_id INTEGER NOT NULL,
            p1_json TEXT NOT NULL DEFAULT '{}', p2_json TEXT NOT NULL DEFAULT '{}',
            p3_json TEXT NOT NULL DEFAULT '{}', ef_json TEXT NOT NULL DEFAULT '{}',
            instancia TEXT NOT NULL DEFAULT '', nota_final NUMERIC NOT NULL DEFAULT 0,
            UNIQUE (oferta_asignatura_id, estudiante_id)
        )
    """))
    # Start with every enrollment so subjects without grades still appear in the
    # student's academic-period history.
    rows = [dict(r) for r in db.execute(text("""
        SELECT i.id AS inscripcion_id, i.oferta_asignatura_id, a.nombre AS asignatura_nombre,
               a.codigo AS asignatura_codigo,
               COALESCE(c.nombre, 'Sin carrera') AS carrera_nombre,
               COALESCE(p.nombre, 'Período sin nombre') AS periodo_nombre,
               COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int)::text AS gestion,
               dn.*, cf.valor AS calificacion_final,
               COALESCE(ei.nombre, 'En curso') AS observacion
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id AND oa.eliminado_en IS NULL
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
        LEFT JOIN sgetecba.desglose_notas dn ON dn.oferta_asignatura_id = oa.id AND dn.estudiante_id = i.estudiante_id
        LEFT JOIN LATERAL (
            SELECT valor FROM sgetecba.calificaciones
            WHERE inscripcion_id = i.id AND activo = true AND eliminado_en IS NULL
              AND UPPER(tipo_nota) IN ('FINAL', 'NOTA FINAL')
            ORDER BY id DESC LIMIT 1
        ) cf ON true
        WHERE i.estudiante_id = :estudiante_id AND i.eliminado_en IS NULL
        ORDER BY p.fecha_inicio DESC NULLS LAST, a.nombre
    """), {"estudiante_id": est_id}).mappings().all()]

    items = []
    for r in rows:
        items.append({
            "inscripcion_id": r["inscripcion_id"],
            "oferta_asignatura_id": r["oferta_asignatura_id"],
            "asignatura_nombre": r["asignatura_nombre"],
            "asignatura_codigo": r["asignatura_codigo"],
            "carrera_nombre": r["carrera_nombre"],
            "periodo_nombre": r["periodo_nombre"],
            "gestion": r.get("gestion"),
            "p1_total": _score_parts(r, "p1", ("p1_parcial", "p1_practicas", "p1_proyecto", "p1_total")),
            "p2_total": _score_parts(r, "p2", ("p2_parcial", "p2_practicas", "p2_proyecto", "p2_total")),
            "p3_total": _score_parts(r, "p3", ("p3_parcial", "p3_practicas", "p3_proyecto", "p3_total")),
            "ef_total": _score_parts(r, "ef", ("ef_parcial", "ef_practicas", "ef_proyecto", "ef_total")),
            "nota_final_total": float(r["nota_final"]) if r.get("nota_final") is not None else (float(r["calificacion_final"]) if r.get("calificacion_final") is not None else None),
            "segunda_instancia": float(r["instancia"]) if r.get("instancia") not in (None, "") else (float(r["segunda_instancia"]) if r.get("segunda_instancia") is not None else None),
            "nota_final": float(r["nota_final"]) if r.get("nota_final") is not None else (float(r["calificacion_final"]) if r.get("calificacion_final") is not None else None),
            "observacion": r.get("observacion"),
        })
    return {"items": items}


@router.get("/mi-kardex", response_model=dict)
def get_mi_kardex(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consulta el Kardex Académico completo del estudiante autenticado."""
    user_id = current_user.get("user_id")
    return _build_estudiante_kardex_dict(db, user_id)


@router.get("/mi-kardex/pdf")
def descargar_mi_kardex_pdf(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Genera y descarga en formato PDF el Kardex Académico Oficial del estudiante autenticado."""
    user_id = current_user.get("user_id")
    kardex_data = _build_estudiante_kardex_dict(db, user_id)

    from app.services.kardex_academico_pdf import generar_kardex_academico_pdf

    pdf_bytes = generar_kardex_academico_pdf(kardex_data)
    codigo = kardex_data.get("estudiante", {}).get("codigo_estudiante", f"EST_{user_id}")
    filename = f"Kardex_Academico_{codigo}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


def _build_estudiante_horario_dict(
    db: Session,
    user_id: int,
    periodo_id: Optional[int] = None,
    student_identifier: Optional[str] = None,
) -> dict:
    """Construye la información completa del Horario Académico para el estudiante autenticado."""
    # 1. Datos personales y académicos del estudiante
    if student_identifier:
        ident_clean = str(student_identifier).strip()
        est_sql = text("""
            SELECT e.id, e.cedula_identidad, e.emision_ci, e.extension_ci,
                   e.nombres, e.apellido_paterno, e.apellido_materno, e.nombre_completo,
                   e.codigo_estudiante,
                   m.id AS matricula_id, m.numero_matricula,
                   c.id AS carrera_id, c.nombre AS carrera_nombre,
                   f.id AS facultad_id, f.nombre AS facultad_nombre,
                   p.id AS periodo_id, p.nombre AS periodo_nombre,
                   COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion,
                   t.nombre AS turno_nombre,
                   g.nombre AS grupo_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN LATERAL (
                SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id, m1.turno_id, m1.grupo_id
                FROM sgetecba.matriculaciones m1
                WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
                ORDER BY m1.id DESC
                LIMIT 1
            ) m ON TRUE
            LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
            LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
            LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            LEFT JOIN sgetecba.grupos g ON g.id = m.grupo_id
            WHERE e.id = :eid
               OR LOWER(TRIM(COALESCE(e.correo_institucional, ''))) = LOWER(TRIM(:student_identifier))
               OR LOWER(TRIM(COALESCE(e.correo, ''))) = LOWER(TRIM(:student_identifier))
               OR LOWER(TRIM(COALESCE(e.codigo_estudiante, ''))) = LOWER(TRIM(:student_identifier))
               OR TRIM(COALESCE(e.cedula_identidad, '')) = TRIM(:student_identifier)
            ORDER BY CASE WHEN e.id = :eid THEN 0 ELSE 1 END
            LIMIT 1
        """)
        est_row = db.execute(est_sql, {"eid": user_id, "student_identifier": ident_clean}).mappings().first()
    else:
        est_sql = text("""
            SELECT e.id, e.cedula_identidad, e.emision_ci, e.extension_ci,
                   e.nombres, e.apellido_paterno, e.apellido_materno, e.nombre_completo,
                   e.codigo_estudiante,
                   m.id AS matricula_id, m.numero_matricula,
                   c.id AS carrera_id, c.nombre AS carrera_nombre,
                   f.id AS facultad_id, f.nombre AS facultad_nombre,
                   p.id AS periodo_id, p.nombre AS periodo_nombre,
                   COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion,
                   t.nombre AS turno_nombre,
                   g.nombre AS grupo_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN LATERAL (
                SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id, m1.turno_id, m1.grupo_id
                FROM sgetecba.matriculaciones m1
                WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
                ORDER BY m1.id DESC
                LIMIT 1
            ) m ON TRUE
            LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
            LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
            LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            LEFT JOIN sgetecba.grupos g ON g.id = m.grupo_id
            WHERE e.id = :eid
            LIMIT 1
        """)
        est_row = db.execute(est_sql, {"eid": user_id}).mappings().first()
    if not est_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    estudiante = dict(est_row)
    estudiante_id = estudiante["id"]

    # Buscar fotografía de perfil
    student_dir = os.path.join(_UPLOADS_BASE, str(estudiante_id))
    foto_url = None
    if os.path.isdir(student_dir):
        for fname in os.listdir(student_dir):
            base, ext = os.path.splitext(fname)
            if base.lower() == "perfil" and ext.lower() in [".jpg", ".jpeg", ".png", ".webp"]:
                foto_url = f"/uploads/estudiantes/{estudiante_id}/{fname}"
                break
    estudiante["foto_url"] = foto_url

    # 2. Períodos académicos disponibles para este estudiante
    per_sql = text("""
        SELECT DISTINCT p.id, p.nombre, COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion
        FROM sgetecba.periodos_academicos p
        JOIN (
            SELECT m.periodo_academico_id FROM sgetecba.matriculaciones m WHERE m.estudiante_id = :eid AND m.activo = TRUE AND m.eliminado_en IS NULL
            UNION
            SELECT oa.periodo_academico_id FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            WHERE i.estudiante_id = :eid AND i.activo = TRUE AND i.eliminado_en IS NULL
        ) sub ON sub.periodo_academico_id = p.id
        ORDER BY p.id DESC
    """)
    periodos = [dict(r) for r in db.execute(per_sql, {"eid": estudiante_id}).mappings().all()]

    active_periodo_id = periodo_id or (periodos[0]["id"] if periodos else estudiante.get("periodo_id"))

    # Actualizar nombre y gestión del período seleccionado
    if active_periodo_id:
        periodo_actual_info = next((p for p in periodos if p["id"] == active_periodo_id), None)
        if periodo_actual_info:
            estudiante["periodo_id"] = periodo_actual_info["id"]
            estudiante["periodo_nombre"] = periodo_actual_info["nombre"]
            estudiante["gestion"] = periodo_actual_info["gestion"]

    # 3. Consulta de materias inscritas y sus bloques de horario
    periodo_filter = "AND oa.periodo_academico_id = :pid" if active_periodo_id is not None else ""
    query_params = {"eid": estudiante_id}
    if active_periodo_id is not None:
        query_params["pid"] = active_periodo_id

    sql_rows = text(f"""
        SELECT 
            i.id AS inscripcion_id,
            oa.id AS oferta_id,
            oa.periodo_academico_id,
            a.id AS asignatura_id,
            a.codigo AS asignatura_codigo,
            a.nombre AS asignatura_nombre,
            c.nombre AS carrera_nombre,
            COALESCE(t_oa.nombre, t_m.nombre, '') AS turno_nombre,
            COALESCE(g_oa.nombre, g_m.nombre, '') AS grupo_nombre,
            ei.nombre AS estado_inscripcion_nombre,
            hc.id AS horario_id,
            hc.dia_semana,
            hc.hora_inicio,
            hc.hora_fin,
            d.id AS docente_id,
            d.profesion AS docente_profesion,
            d.nombres AS docente_nombres,
            d.apellidos AS docente_apellidos
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
        LEFT JOIN sgetecba.turnos t_oa ON t_oa.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g_oa ON g_oa.id = oa.grupo_id
        LEFT JOIN sgetecba.matriculaciones m ON m.id = i.matriculacion_id
        LEFT JOIN sgetecba.turnos t_m ON t_m.id = m.turno_id
        LEFT JOIN sgetecba.grupos g_m ON g_m.id = m.grupo_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id
            AND hc.activo = TRUE AND hc.eliminado_en IS NULL
        LEFT JOIN sgetecba.asignaciones_docente ad ON (
            (hc.asignacion_docente_id IS NOT NULL AND ad.id = hc.asignacion_docente_id AND ad.activo = TRUE AND ad.eliminado_en IS NULL)
            OR
            (hc.asignacion_docente_id IS NULL AND ad.oferta_asignatura_id = oa.id AND ad.activo = TRUE AND ad.eliminado_en IS NULL)
        )
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id AND d.activo = TRUE AND d.eliminado_en IS NULL
        WHERE i.estudiante_id = :eid
          {periodo_filter}
          AND i.activo = TRUE
          AND i.eliminado_en IS NULL
        ORDER BY hc.dia_semana ASC, hc.hora_inicio ASC, a.nombre ASC
    """)
    rows = [
        dict(r)
        for r in db.execute(sql_rows, query_params).mappings().all()
    ]

    DIAS_MAP = {1: "Lunes", 2: "Martes", 3: "Miércoles", 4: "Jueves", 5: "Viernes", 6: "Sábado", 7: "Domingo"}

    horario_semanal = []
    materias_dict = {}
    vistos_horarios = set()
    total_horas_semana = 0.0
    dias_con_clases = set()

    for r in rows:
        of_id = r["oferta_id"]
        asig_id = r["asignatura_id"]

        doc_nombres = (r.get("docente_nombres") or "").strip()
        doc_apellidos = (r.get("docente_apellidos") or "").strip()
        doc_prof = (r.get("docente_profesion") or "").strip()

        if doc_nombres or doc_apellidos:
            doc_base = f"{doc_nombres} {doc_apellidos}".strip()
            doc_completo = f"{doc_prof} {doc_base}".strip() if doc_prof else doc_base
        else:
            doc_completo = "Docente por asignar"

        if of_id not in materias_dict:
            materias_dict[of_id] = {
                "oferta_id": of_id,
                "asignatura_id": asig_id,
                "codigo": r["asignatura_codigo"],
                "nombre": r["asignatura_nombre"],
                "carrera_nombre": r["carrera_nombre"],
                "docente_nombre": doc_completo,
                "turno": r["turno_nombre"] or estudiante.get("turno_nombre") or "Regular",
                "grupo": r["grupo_nombre"] or estudiante.get("grupo_nombre") or "A",
                "estado_inscripcion": r["estado_inscripcion_nombre"] or "Inscrito",
                "horarios": [],
                "horas_semanales": 0.0,
            }

        if r.get("horario_id") is not None:
            h_id = r["horario_id"]
            dia = r["dia_semana"]
            dias_con_clases.add(dia)

            h_ini = r["hora_inicio"]
            h_fin = r["hora_fin"]
            h_ini_str = h_ini.strftime("%H:%M") if hasattr(h_ini, "strftime") else str(h_ini)[:5]
            h_fin_str = h_fin.strftime("%H:%M") if hasattr(h_fin, "strftime") else str(h_fin)[:5]

            dur = 0.0
            if hasattr(h_ini, "hour") and hasattr(h_fin, "hour"):
                dur = ((h_fin.hour * 60 + h_fin.minute) - (h_ini.hour * 60 + h_ini.minute)) / 60.0
                if dur < 0:
                    dur += 24.0

            horario_label = f"{DIAS_MAP.get(dia, 'Día')} {h_ini_str} - {h_fin_str}"
            if horario_label not in materias_dict[of_id]["horarios"]:
                materias_dict[of_id]["horarios"].append(horario_label)
                materias_dict[of_id]["horas_semanales"] = round(materias_dict[of_id]["horas_semanales"] + dur, 1)

            if h_id not in vistos_horarios:
                vistos_horarios.add(h_id)
                total_horas_semana += dur
                horario_semanal.append({
                    "id": h_id,
                    "oferta_id": of_id,
                    "asignatura_id": asig_id,
                    "asignatura_codigo": r["asignatura_codigo"],
                    "asignatura_nombre": r["asignatura_nombre"],
                    "docente_id": r["docente_id"],
                    "docente_nombre": doc_completo,
                    "dia_semana": dia,
                    "dia_nombre": DIAS_MAP.get(dia, "Otro"),
                    "hora_inicio": h_ini_str,
                    "hora_fin": h_fin_str,
                    "duracion_horas": round(dur, 1),
                    "turno": r["turno_nombre"] or estudiante.get("turno_nombre") or "Regular",
                    "grupo": r["grupo_nombre"] or estudiante.get("grupo_nombre") or "A",
                })

    resumen = {
        "materias_inscritas": len(materias_dict),
        "horas_semanales": round(total_horas_semana, 1),
        "dias_clases": len(dias_con_clases),
    }

    return {
        "estudiante": estudiante,
        "resumen": resumen,
        "periodos_disponibles": periodos,
        "periodo_activo_id": active_periodo_id,
        "horario_semanal": horario_semanal,
        "materias": list(materias_dict.values()),
    }


@router.get("/mi-horario", response_model=dict)
def get_mi_horario(
    periodo_academico_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consulta el horario académico semanal completo del estudiante autenticado."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    return _build_estudiante_horario_dict(db, user_id, periodo_academico_id, student_identifier)


@router.get("/horario", response_model=dict)
def get_estudiante_horario(
    periodo_academico_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Ruta alternativa para consultar el horario académico del estudiante autenticado."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    return _build_estudiante_horario_dict(db, user_id, periodo_academico_id, student_identifier)


@router.get("/materias/{oferta_id}/detalle", response_model=dict)
def get_materia_detalle(
    oferta_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consulta el detalle de una asignatura ofertada correspondiente al estudiante."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    horario_data = _build_estudiante_horario_dict(db, user_id, student_identifier=student_identifier)
    materia = next((m for m in horario_data["materias"] if m["oferta_id"] == oferta_id), None)
    if not materia:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asignatura no encontrada en las inscripciones del estudiante.")
    return materia


def _build_estudiante_estado_cuenta_dict(
    db: Session,
    user_id: int,
    gestion: Optional[int] = None,
    student_identifier: Optional[str] = None,
) -> dict:
    """Construye la información completa de Mi Estado de Cuenta para el estudiante autenticado."""
    # 1. Identificar y cargar datos del estudiante
    if student_identifier:
        ident_clean = str(student_identifier).strip()
        est_sql = text("""
            SELECT e.id, e.cedula_identidad, e.emision_ci, e.extension_ci,
                   e.nombres, e.apellido_paterno, e.apellido_materno, e.nombre_completo,
                   e.codigo_estudiante,
                   c.id AS carrera_id, c.nombre AS carrera_nombre,
                   f.id AS facultad_id, f.nombre AS facultad_nombre,
                   m.id AS matricula_id, m.numero_matricula,
                   p.id AS periodo_id, p.nombre AS periodo_nombre,
                   COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion
            FROM sgetecba.estudiantes e
            LEFT JOIN LATERAL (
                SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id
                FROM sgetecba.matriculaciones m1
                WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
                ORDER BY m1.id DESC
                LIMIT 1
            ) m ON TRUE
            LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
            LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
            LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
            WHERE e.id = :eid
               OR LOWER(TRIM(COALESCE(e.correo_institucional, ''))) = LOWER(TRIM(:student_identifier))
               OR LOWER(TRIM(COALESCE(e.correo, ''))) = LOWER(TRIM(:student_identifier))
               OR LOWER(TRIM(COALESCE(e.codigo_estudiante, ''))) = LOWER(TRIM(:student_identifier))
               OR TRIM(COALESCE(e.cedula_identidad, '')) = TRIM(:student_identifier)
            ORDER BY CASE WHEN e.id = :eid THEN 0 ELSE 1 END
            LIMIT 1
        """)
        est_row = db.execute(est_sql, {"eid": user_id, "student_identifier": ident_clean}).mappings().first()
    else:
        est_sql = text("""
            SELECT e.id, e.cedula_identidad, e.emision_ci, e.extension_ci,
                   e.nombres, e.apellido_paterno, e.apellido_materno, e.nombre_completo,
                   e.codigo_estudiante,
                   c.id AS carrera_id, c.nombre AS carrera_nombre,
                   f.id AS facultad_id, f.nombre AS facultad_nombre,
                   m.id AS matricula_id, m.numero_matricula,
                   p.id AS periodo_id, p.nombre AS periodo_nombre,
                   COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion
            FROM sgetecba.estudiantes e
            LEFT JOIN LATERAL (
                SELECT m1.id, m1.numero_matricula, m1.carrera_id, m1.periodo_academico_id
                FROM sgetecba.matriculaciones m1
                WHERE m1.estudiante_id = e.id AND m1.activo = TRUE AND m1.eliminado_en IS NULL
                ORDER BY m1.id DESC
                LIMIT 1
            ) m ON TRUE
            LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
            LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
            LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
            WHERE e.id = :eid
            LIMIT 1
        """)
        est_row = db.execute(est_sql, {"eid": user_id}).mappings().first()

    if not est_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    estudiante = dict(est_row)
    estudiante_id = estudiante["id"]

    # Buscar fotografía de perfil
    student_dir = os.path.join(_UPLOADS_BASE, str(estudiante_id))
    foto_url = None
    if os.path.isdir(student_dir):
        for fname in os.listdir(student_dir):
            base, ext = os.path.splitext(fname)
            if base.lower() == "perfil" and ext.lower() in [".jpg", ".jpeg", ".png", ".webp"]:
                foto_url = f"/uploads/estudiantes/{estudiante_id}/{fname}"
                break
    estudiante["foto_url"] = foto_url

    # 2. Gestiones académicas disponibles para el estudiante
    gestiones_sql = text("""
        SELECT DISTINCT COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion
        FROM sgetecba.periodos_academicos p
        JOIN (
            SELECT ppe.periodo_academico_id FROM sgetecba.planes_pago_estudiante ppe WHERE ppe.estudiante_id = :eid AND ppe.eliminado_en IS NULL
            UNION
            SELECT m.periodo_academico_id FROM sgetecba.matriculaciones m WHERE m.estudiante_id = :eid AND m.activo = TRUE AND m.eliminado_en IS NULL
        ) sub ON sub.periodo_academico_id = p.id
        ORDER BY gestion DESC
    """)
    gestiones = [int(r[0]) for r in db.execute(gestiones_sql, {"eid": estudiante_id}).fetchall()]
    if not gestiones:
        gestiones = [int(estudiante.get("gestion") or 2026)]

    gestion_activa = int(gestion) if gestion else gestiones[0]
    estudiante["gestion"] = gestion_activa

    # 3. Plan de pagos para la gestión seleccionada
    plan_sql = text("""
        SELECT ppe.id, ppe.estudiante_id, ppe.matriculacion_id, ppe.periodo_academico_id,
               ppe.total_plan, ppe.total_inicial, ppe.total_colegiatura, ppe.anticipo_aplicado,
               ppe.total_pagado, ppe.saldo, ppe.estado, ppe.observacion, ppe.total_beca,
               ppe.total_descuento,
               ppe.fecha_generacion,
               p.nombre AS periodo_nombre,
               COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) AS gestion,
               c.nombre AS carrera_nombre
        FROM sgetecba.planes_pago_estudiante ppe
        JOIN sgetecba.periodos_academicos p ON p.id = ppe.periodo_academico_id
        LEFT JOIN sgetecba.carreras c ON c.id = ppe.carrera_id
        WHERE ppe.estudiante_id = :eid
          AND COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) = :gestion
          AND ppe.eliminado_en IS NULL
        ORDER BY ppe.id DESC
        LIMIT 1
    """)
    plan_row = db.execute(plan_sql, {"eid": estudiante_id, "gestion": gestion_activa}).mappings().first()

    tiene_plan = plan_row is not None
    cronograma_cuotas = []
    historial_pagos = []
    resumen_plan = {
        "total_plan": 0.0,
        "total_pagado": 0.0,
        "saldo_pendiente": 0.0,
        "descuento_aplicado": 0.0,
        "monto_original": 0.0,
        "monto_final": 0.0,
        "porcentaje_pagado": 0.0,
        "estado": "SIN_PLAN",
        "estado_display": "Sin plan registrado",
    }
    detalle_cuenta = {
        "plan_id": None,
        "nombre_plan": "Sin plan registrado",
        "carrera": estudiante.get("carrera_nombre") or "Carrera por asignar",
        "periodo": estudiante.get("periodo_nombre") or "Periodo actual",
        "total_colegiatura": 0.0,
        "total_inicial": 0.0,
        "anticipo_aplicado": 0.0,
        "monto_original": 0.0,
        "descuentos_aplicados": 0.0,
        "monto_final": 0.0,
        "total_pagado": 0.0,
        "saldo_pendiente": 0.0,
        "estado": "SIN_PLAN",
        "observacion": "No tienes un plan de pagos registrado para esta gestión.",
    }

    if plan_row:
        p_dict = dict(plan_row)
        total_plan = float(p_dict.get("total_plan") or 0)
        total_pagado = float(p_dict.get("total_pagado") or 0)
        saldo = float(p_dict.get("saldo") or 0)
        total_beca = float(p_dict.get("total_beca") or 0)
        total_descuento = float(p_dict.get("total_descuento") or 0)
        monto_original = round(total_plan, 2)
        monto_final = round(max(0.0, total_plan - total_beca - total_descuento), 2)
        if monto_final > 0.01:
            pct_pagado = round((total_pagado / monto_final * 100), 1)
        else:
            pct_pagado = 100.0 if saldo <= 0.01 else 0.0
        pct_pagado = min(100.0, max(0.0, pct_pagado))

        estado_db = str(p_dict.get("estado") or "PENDIENTE").upper()
        if saldo <= 0.01 and (total_pagado > 0 or total_descuento > 0 or total_beca > 0):
            estado_disp = "Al día (Plan completado)"
        elif total_pagado > 0:
            estado_disp = "Pago parcial"
        else:
            estado_disp = "Pendiente de pago"

        resumen_plan = {
            "total_plan": total_plan,
            "total_pagado": total_pagado,
            "saldo_pendiente": saldo,
            "descuento_aplicado": round(total_beca + total_descuento, 2),
            "monto_original": monto_original,
            "monto_final": monto_final,
            "porcentaje_pagado": pct_pagado,
            "estado": estado_db,
            "estado_display": estado_disp,
        }

        detalle_cuenta = {
            "plan_id": p_dict["id"],
            "nombre_plan": f"Plan de Pagos — {p_dict.get('periodo_nombre') or 'Académico'}",
            "carrera": p_dict.get("carrera_nombre") or estudiante.get("carrera_nombre") or "Carrera",
            "periodo": p_dict.get("periodo_nombre") or "Periodo actual",
            "total_colegiatura": float(p_dict.get("total_colegiatura") or 0),
            "total_inicial": float(p_dict.get("total_inicial") or 0),
            "anticipo_aplicado": float(p_dict.get("anticipo_aplicado") or 0),
            "monto_original": monto_original,
            "descuentos_aplicados": round(total_beca + total_descuento, 2),
            "monto_final": monto_final,
            "total_pagado": total_pagado,
            "saldo_pendiente": saldo,
            "estado": estado_db,
            "observacion": p_dict.get("observacion") or "Plan de pagos académico del estudiante.",
        }

        # 4. Cronograma de cuotas (plan_pago_items)
        items_sql = text("""
            SELECT ppi.id, ppi.plan_id, ppi.tipo, ppi.nro_cuota, ppi.descripcion,
                   ppi.fecha_vencimiento, ppi.monto, ppi.monto_pagado, ppi.monto_beca,
                   ppi.monto_descuento, ppi.estado, ppi.orden, ppi.beca_id,
                   tb.nombre AS tipo_beca_nombre,
                   (
                       SELECT json_agg(json_build_object(
                           'pago_id', pe.id,
                           'numero_recibo', pe.numero_recibo,
                           'monto', pe.monto,
                           'fecha_pago', pe.fecha_pago::text,
                           'metodo_pago', pe.metodo_pago,
                           'grupo_comprobante', pe.grupo_comprobante
                       ))
                       FROM sgetecba.pagos_estudiante pe
                       WHERE pe.plan_item_id = ppi.id AND pe.estado = 'REGISTRADO' AND pe.eliminado_en IS NULL
                   ) AS recibos_asociados
            FROM sgetecba.plan_pago_items ppi
            LEFT JOIN sgetecba.tipos_beca tb ON tb.id = ppi.beca_id
            WHERE ppi.plan_id = :plan_id
            ORDER BY ppi.orden ASC, ppi.nro_cuota ASC
        """)
        item_rows = [dict(r) for r in db.execute(items_sql, {"plan_id": p_dict["id"]}).mappings().all()]
        hoy = date.today()

        for it in item_rows:
            monto_cuota = float(it["monto"] or 0)
            monto_pag = float(it["monto_pagado"] or 0)
            monto_beca_item = float(it["monto_beca"] or 0)
            monto_descuento_item = float(it["monto_descuento"] or 0)
            monto_final_item = max(0.0, round(monto_cuota - monto_beca_item - monto_descuento_item, 2))
            saldo_item = max(0.0, round(monto_final_item - monto_pag, 2))
            monto_orig_item = round(monto_cuota, 2)

            f_venc = it.get("fecha_vencimiento")
            f_venc_str = f_venc.strftime("%d/%m/%Y") if f_venc else "Al matricularse"

            estado_item = str(it.get("estado") or "PENDIENTE").upper()
            if saldo_item <= 0.01 and (monto_pag > 0 or monto_beca_item > 0 or monto_descuento_item > 0):
                estado_item = "PAGADO"
            elif f_venc and f_venc < hoy and saldo_item > 0.01:
                estado_item = "VENCIDO"
            elif monto_pag > 0 and saldo_item > 0.01:
                estado_item = "PARCIAL"

            recibos_list = it.get("recibos_asociados") or []

            cronograma_cuotas.append({
                "id": it["id"],
                "nro_cuota": it["nro_cuota"],
                "tipo": it["tipo"],
                "concepto": it["descripcion"] or f"Cuota {it['nro_cuota']}",
                "fecha_vencimiento": f_venc_str,
                "monto_original": monto_orig_item,
                "descuento_aplicado": round(monto_beca_item + monto_descuento_item, 2),
                "monto_final": monto_final_item,
                "monto_pagado": monto_pag,
                "saldo_pendiente": saldo_item,
                "estado": estado_item,
                "recibos": recibos_list,
            })

    # 5. Historial de pagos del estudiante para la gestión
    pagos_sql = text("""
        SELECT pe.id, pe.numero_recibo, pe.fecha_pago, pe.concepto, pe.descripcion,
               pe.monto, pe.metodo_pago, pe.estado, pe.observacion, pe.grupo_comprobante,
               pe.plan_item_id,
               ppi.nro_cuota, ppi.tipo AS item_tipo
        FROM sgetecba.pagos_estudiante pe
        LEFT JOIN sgetecba.plan_pago_items ppi ON ppi.id = pe.plan_item_id
        LEFT JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = ppe.periodo_academico_id
        WHERE pe.estudiante_id = :eid
          AND pe.eliminado_en IS NULL
          AND (
              p.id IS NULL 
              OR COALESCE(p.anio_pensum, EXTRACT(YEAR FROM p.fecha_inicio)::int, 2026) = :gestion
          )
        ORDER BY pe.fecha_pago DESC, pe.id DESC
    """)
    pago_rows = [dict(r) for r in db.execute(pagos_sql, {"eid": estudiante_id, "gestion": gestion_activa}).mappings().all()]

    for p in pago_rows:
        fp = p.get("fecha_pago")
        fp_str = fp.strftime("%d/%m/%Y") if hasattr(fp, "strftime") else str(fp or "—")
        monto_p = float(p.get("monto") or 0)
        historial_pagos.append({
            "id": p["id"],
            "numero_recibo": p.get("numero_recibo") or f"REC-{p['id']}",
            "fecha_pago": fp_str,
            "concepto": p.get("concepto") or "PAGO",
            "descripcion": p.get("descripcion") or "Abono de cuota",
            "monto": monto_p,
            "metodo_pago": p.get("metodo_pago") or "EFECTIVO",
            "estado": p.get("estado") or "REGISTRADO",
            "grupo_comprobante": p.get("grupo_comprobante"),
            "plan_item_id": p.get("plan_item_id"),
            "nro_cuota": p.get("nro_cuota"),
        })

    # 6. Becas y descuentos reales
    becas_sql = text("""
        SELECT be.id, be.estudiante_id, be.porcentaje_real, be.condicion, be.activo,
               be.observacion,
               tb.codigo AS tipo_beca_codigo, tb.nombre AS tipo_beca_nombre, tb.descripcion AS tipo_beca_desc,
               tb.porcentaje_descuento AS porcentaje_catalogo
        FROM sgetecba.becas_estudiante be
        JOIN sgetecba.tipos_beca tb ON tb.id = be.tipo_beca_id
        WHERE be.estudiante_id = :eid AND be.activo = TRUE AND be.eliminado_en IS NULL
    """)
    becas_rows = [dict(r) for r in db.execute(becas_sql, {"eid": estudiante_id}).mappings().all()]

    total_descuento_beca = float(plan_row["total_beca"] or 0) if plan_row else 0.0
    total_descuento_plan = float(plan_row["total_descuento"] or 0) if plan_row else 0.0
    beneficios_list = []
    for b in becas_rows:
        pct = float(b["porcentaje_real"] or b["porcentaje_catalogo"] or 0)
        beneficios_list.append({
            "id": b["id"],
            "tipo_beca": b["tipo_beca_nombre"],
            "codigo": b["tipo_beca_codigo"],
            "descripcion": b["tipo_beca_desc"] or b["observacion"] or "Beneficio arancelario",
            "porcentaje_descuento": pct,
            "monto_descontado": total_descuento_beca,
            "estado": "Activo" if b.get("activo") else "Inactivo",
            "condicion": b.get("condicion") or "Regular",
        })

    becas_descuentos = {
        "tiene_beneficio": len(beneficios_list) > 0 or total_descuento_beca > 0 or total_descuento_plan > 0,
        "beneficios": beneficios_list,
        "monto_original": resumen_plan["monto_original"],
        "descuento_aplicado": round(total_descuento_beca + total_descuento_plan, 2),
        "monto_final": resumen_plan["monto_final"],
    }

    # 7. Otros ingresos (conceptos adicionales)
    otros_pagos_sql = text("""
        SELECT pe.id, pe.numero_recibo, pe.fecha_pago, pe.concepto, pe.descripcion,
               pe.monto, pe.metodo_pago, pe.estado, pe.observacion, pe.grupo_comprobante
        FROM sgetecba.pagos_estudiante pe
        WHERE pe.estudiante_id = :eid
          AND pe.concepto NOT IN ('CUOTA', 'INICIAL', 'MATRICULA')
          AND pe.eliminado_en IS NULL
    """)
    otros_rows = [dict(r) for r in db.execute(otros_pagos_sql, {"eid": estudiante_id}).mappings().all()]

    otros_transacciones = []
    for op in otros_rows:
        f_op = op.get("fecha_pago")
        f_op_str = f_op.strftime("%d/%m/%Y") if hasattr(f_op, "strftime") else str(f_op or "—")
        otros_transacciones.append({
            "id": op["id"],
            "numero_recibo": op.get("numero_recibo") or f"REC-{op['id']}",
            "fecha": f_op_str,
            "concepto": op.get("concepto"),
            "descripcion": op.get("descripcion") or op.get("concepto"),
            "monto": float(op.get("monto") or 0),
            "metodo_pago": op.get("metodo_pago") or "EFECTIVO",
            "estado": op.get("estado") or "REGISTRADO",
            "grupo_comprobante": op.get("grupo_comprobante"),
        })

    conceptos_cat_sql = text("""
        SELECT id, codigo, nombre, monto_default, descripcion, carreras_aplicables
        FROM sgetecba.conceptos_otros_ingresos
        WHERE activo = TRUE
        ORDER BY id ASC
    """)
    conceptos_cat = [
        {
            "id": r["id"],
            "codigo": r["codigo"],
            "nombre": r["nombre"],
            "monto_default": float(r["monto_default"] or 0),
            "descripcion": r["descripcion"],
            "carreras_aplicables": r["carreras_aplicables"],
        }
        for r in db.execute(conceptos_cat_sql).mappings().all()
    ]

    otros_ingresos = {
        "tiene_otros_ingresos": len(otros_transacciones) > 0,
        "transacciones": otros_transacciones,
        "conceptos_catalogo": conceptos_cat,
    }

    return {
        "estudiante": estudiante,
        "gestiones_disponibles": gestiones,
        "gestion_activa": gestion_activa,
        "tiene_plan": tiene_plan,
        "resumen_plan": resumen_plan,
        "detalle_cuenta": detalle_cuenta,
        "cronograma_cuotas": cronograma_cuotas,
        "historial_pagos": historial_pagos,
        "becas_descuentos": becas_descuentos,
        "otros_ingresos": otros_ingresos,
    }


@router.get("/estado-cuenta", response_model=dict)
def get_mi_estado_cuenta(
    gestion: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consulta el estado de cuenta financiero completo del estudiante autenticado."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    return _build_estudiante_estado_cuenta_dict(db, user_id, gestion, student_identifier)


@router.get("/mi-estado-cuenta", response_model=dict)
def get_mi_estado_cuenta_alias(
    gestion: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Alias para consultar el estado de cuenta financiero del estudiante autenticado."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    return _build_estudiante_estado_cuenta_dict(db, user_id, gestion, student_identifier)


def _resolve_estudiante_id_for_user(db: Session, user_id: int, student_identifier: Optional[str] = None) -> Optional[int]:
    if student_identifier:
        ident_clean = str(student_identifier).strip()
        row = db.execute(
            text("""
                SELECT id FROM sgetecba.estudiantes
                WHERE id = :eid
                   OR LOWER(TRIM(COALESCE(correo_institucional, ''))) = LOWER(TRIM(:ident))
                   OR LOWER(TRIM(COALESCE(correo, ''))) = LOWER(TRIM(:ident))
                   OR LOWER(TRIM(COALESCE(codigo_estudiante, ''))) = LOWER(TRIM(:ident))
                   OR TRIM(COALESCE(cedula_identidad, '')) = TRIM(:ident)
                ORDER BY CASE WHEN id = :eid THEN 0 ELSE 1 END
                LIMIT 1
            """),
            {"eid": user_id, "ident": ident_clean}
        ).scalar()
        if row:
            return int(row)
    res = db.execute(text("SELECT id FROM sgetecba.estudiantes WHERE id = :eid LIMIT 1"), {"eid": user_id}).scalar()
    return int(res) if res else None


@router.get("/recibos/{pago_id}/detalle", response_model=dict)
def get_recibo_detalle(
    pago_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consulta el detalle del recibo de un pago para el estudiante autenticado."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    resolved_est_id = _resolve_estudiante_id_for_user(db, user_id, student_identifier)

    pago_sql = text("""
        SELECT pe.id, pe.estudiante_id, pe.numero_recibo, pe.fecha_pago, pe.concepto,
               pe.descripcion, pe.monto, pe.metodo_pago, pe.estado, pe.observacion,
               pe.grupo_comprobante, pe.creado_en,
               e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
               c.nombre AS carrera_nombre
        FROM sgetecba.pagos_estudiante pe
        JOIN sgetecba.estudiantes e ON e.id = pe.estudiante_id
        LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
        WHERE pe.id = :pid AND pe.eliminado_en IS NULL
    """)
    row = db.execute(pago_sql, {"pid": pago_id}).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recibo de pago no encontrado.")

    if row["estudiante_id"] not in (user_id, resolved_est_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tienes permiso para ver este recibo.")

    fp = row.get("fecha_pago")
    fp_str = fp.strftime("%d/%m/%Y") if hasattr(fp, "strftime") else str(fp or "—")

    return {
        "pago_id": row["id"],
        "numero_recibo": row["numero_recibo"],
        "nombre_estudiante": row["nombre_completo"],
        "codigo_estudiante": row["codigo_estudiante"] or f"EST-{row['estudiante_id']}",
        "cedula_identidad": row["cedula_identidad"] or "—",
        "carrera": row["carrera_nombre"] or "TECBA",
        "fecha_pago": fp_str,
        "metodo_pago": row["metodo_pago"] or "EFECTIVO",
        "concepto": row["concepto"] or "PAGO",
        "descripcion": row["descripcion"] or "Abono de cuota",
        "monto": float(row["monto"] or 0),
        "estado": row["estado"] or "REGISTRADO",
        "grupo_comprobante": row["grupo_comprobante"],
        "observacion": row.get("observacion") or "Comprobante oficial emitido por Caja TECBA.",
    }


@router.get("/recibos/{pago_id}/pdf")
def descargar_recibo_pdf(
    pago_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Genera y descarga en formato PDF oficial el comprobante de pago del estudiante autenticado."""
    user_id = current_user.get("user_id")
    student_identifier = current_user.get("sub") if current_user.get("role_code") == ROLE_ESTUDIANTE else None
    resolved_est_id = _resolve_estudiante_id_for_user(db, user_id, student_identifier)

    pago = db.execute(
        text("SELECT id, estudiante_id, grupo_comprobante, plan_item_id, numero_recibo FROM sgetecba.pagos_estudiante WHERE id = :id AND eliminado_en IS NULL"),
        {"id": pago_id},
    ).mappings().first()
    if not pago:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comprobante no encontrado.")
    if pago["estudiante_id"] not in (user_id, resolved_est_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tienes permiso para descargar este comprobante.")

    from app.api.v1.routes.cajera import _pagos_de_grupo, _plan_detail, _datos_pdf_plan, _fmt_fecha, _fmt_hora, _PAGOS_PLAN_SELECT
    from app.services.comprobante_pago_pdf import generar_comprobante_pago_pdf

    grupo = pago["grupo_comprobante"]
    if grupo:
        rows = _pagos_de_grupo(db, grupo)
    else:
        rows = db.execute(text(_PAGOS_PLAN_SELECT + " WHERE p.id = :id"), {"id": pago_id}).mappings().all()

    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detalle del comprobante no encontrado.")

    plan_id = int(rows[0]["plan_id"]) if rows[0].get("plan_id") else None
    if not plan_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El pago no tiene un plan asociado.")

    plan = _plan_detail(db, plan_id)
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan de pagos no encontrado.")

    datos = _datos_pdf_plan(plan, rows)
    datos["grupo_comprobante"] = grupo or pago["numero_recibo"]
    datos["fecha_pago"] = _fmt_fecha(rows[0].get("fecha_pago"))
    datos["hora_pago"] = _fmt_hora(rows[0].get("creado_en"))

    contenido = generar_comprobante_pago_pdf(datos)
    filename = f"Recibo_{pago['numero_recibo'] or pago['id']}.pdf"

    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/estado-registros")
def listar_registros_estado_estudiante(
    estudiante_id: Optional[int] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[dict]:
    """Historial reciente de licencias temporales y cambios de estado académico."""
    sincronizar_licencias(db, commit=True)

    filtro_hist = " AND h.estudiante_id = :eid" if estudiante_id else ""
    filtro_lic = " AND l.estudiante_id = :eid" if estudiante_id else ""
    filtro_est = " AND e.id = :eid" if estudiante_id else ""
    params = {"eid": estudiante_id, "limit": limit}
    hoy = date.today()

    historial_rows = db.execute(
        text(f"""
            SELECT
                h.id,
                h.estudiante_id,
                e.nombre_completo,
                COALESCE(e.cedula_identidad, '') AS cedula_identidad,
                COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
                ea.codigo AS estado_anterior_codigo,
                ea.nombre AS estado_anterior_nombre,
                en.codigo AS estado_nuevo_codigo,
                en.nombre AS estado_nuevo_nombre,
                h.causa,
                h.observacion,
                h.documento_url,
                h.fecha_cambio,
                COALESCE(u.nombre_completo, 'Sistema') AS usuario_nombre,
                ed.codigo AS estado_actual_codigo,
                ed.nombre AS estado_actual_nombre
            FROM sgetecba.historial_estados_estudiante h
            JOIN sgetecba.estudiantes e ON e.id = h.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ea ON ea.id = h.estado_anterior_id
            LEFT JOIN sgetecba.estados_estudiante en ON en.id = h.estado_nuevo_id
            LEFT JOIN sgetecba.estados_estudiante ed ON ed.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.usuarios u ON u.id = h.registrado_por_id
            WHERE 1 = 1 {filtro_hist}
            ORDER BY h.fecha_cambio DESC
            LIMIT :limit
        """),
        params,
    ).mappings().all()

    licencias_rows = db.execute(
        text(f"""
            SELECT
                l.id,
                l.estudiante_id,
                e.nombre_completo,
                COALESCE(e.cedula_identidad, '') AS cedula_identidad,
                COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
                l.fecha_inicio,
                l.fecha_fin,
                l.motivo,
                l.documento_adjunto,
                l.activo,
                l.estado_anterior_id,
                l.creado_en,
                COALESCE(u.nombre_completo, 'Sistema') AS usuario_nombre,
                ed.codigo AS estado_actual_codigo,
                ed.nombre AS estado_actual_nombre
            FROM sgetecba.licencias_estudiantes l
            JOIN sgetecba.estudiantes e ON e.id = l.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ed ON ed.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.usuarios u ON u.id = l.registrado_por
            WHERE l.eliminado_en IS NULL {filtro_lic}
            ORDER BY l.creado_en DESC, l.id DESC
            LIMIT :limit
        """),
        params,
    ).mappings().all()

    sin_fechas_rows = db.execute(
        text(f"""
            SELECT
                e.id AS estudiante_id,
                e.nombre_completo,
                COALESCE(e.cedula_identidad, '') AS cedula_identidad,
                COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
                ed.codigo AS estado_actual_codigo,
                ed.nombre AS estado_actual_nombre,
                COALESCE(e.actualizado_en, e.creado_en, now()) AS fecha_referencia
            FROM sgetecba.estudiantes e
            JOIN sgetecba.estados_estudiante ed ON ed.id = e.estado_estudiante_id
            WHERE UPPER(COALESCE(ed.codigo, '')) = 'LICENCIA'
              AND e.eliminado_en IS NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM sgetecba.licencias_estudiantes l
                  WHERE l.estudiante_id = e.id
                    AND l.activo = TRUE
                    AND l.eliminado_en IS NULL
              )
              {filtro_est}
            ORDER BY e.nombre_completo
            LIMIT :limit
        """),
        params,
    ).mappings().all()

    registros: list[dict] = []

    for h in historial_rows:
        registros.append({
            "id": f"hist-{h['id']}",
            "tipo": "CAMBIO_ESTADO",
            "estudiante_id": int(h["estudiante_id"]),
            "estudiante_nombre": h["nombre_completo"],
            "cedula_identidad": h["cedula_identidad"],
            "codigo_estudiante": h["codigo_estudiante"],
            "fecha": h["fecha_cambio"].isoformat() if h["fecha_cambio"] else None,
            "estado_anterior_codigo": h["estado_anterior_codigo"],
            "estado_anterior_nombre": h["estado_anterior_nombre"],
            "estado_nuevo_codigo": h["estado_nuevo_codigo"],
            "estado_nuevo_nombre": h["estado_nuevo_nombre"],
            "estado_actual_codigo": h["estado_actual_codigo"],
            "estado_actual_nombre": h["estado_actual_nombre"],
            "causa": h["causa"],
            "observacion": h["observacion"],
            "documento_url": h["documento_url"],
            "usuario_nombre": h["usuario_nombre"],
            "licencia_id": None,
            "es_editable": False,
        })

    for l in licencias_rows:
        est_lic = estado_licencia(l["fecha_inicio"], l["fecha_fin"], hoy)
        retorno = fecha_retorno_licencia(l["fecha_fin"])
        editable = bool(l["activo"]) and est_lic in ("VIGENTE", "PROGRAMADA")
        registros.append({
            "id": f"lic-{l['id']}",
            "tipo": "LICENCIA",
            "estudiante_id": int(l["estudiante_id"]),
            "estudiante_nombre": l["nombre_completo"],
            "cedula_identidad": l["cedula_identidad"],
            "codigo_estudiante": l["codigo_estudiante"],
            "fecha": l["creado_en"].isoformat() if l["creado_en"] else None,
            "fecha_inicio": l["fecha_inicio"].isoformat() if l["fecha_inicio"] else None,
            "fecha_fin": l["fecha_fin"].isoformat() if l["fecha_fin"] else None,
            "retorno": retorno.isoformat() if retorno else None,
            "estado_licencia": est_lic,
            "motivo": l["motivo"],
            "activo": bool(l["activo"]),
            "documento_url": l["documento_adjunto"],
            "usuario_nombre": l["usuario_nombre"],
            "estado_actual_codigo": l["estado_actual_codigo"],
            "estado_actual_nombre": l["estado_actual_nombre"],
            "licencia_id": int(l["id"]),
            "es_editable": editable,
        })

    for s in sin_fechas_rows:
        registros.append({
            "id": f"sinfechas-{s['estudiante_id']}",
            "tipo": "LICENCIA_SIN_FECHAS",
            "estudiante_id": int(s["estudiante_id"]),
            "estudiante_nombre": s["nombre_completo"],
            "cedula_identidad": s["cedula_identidad"],
            "codigo_estudiante": s["codigo_estudiante"],
            "fecha": s["fecha_referencia"].isoformat() if s["fecha_referencia"] else None,
            "fecha_inicio": None,
            "fecha_fin": None,
            "retorno": None,
            "estado_licencia": "SIN_FECHAS",
            "motivo": None,
            "usuario_nombre": "—",
            "estado_actual_codigo": s["estado_actual_codigo"],
            "estado_actual_nombre": s["estado_actual_nombre"],
            "licencia_id": None,
            "es_editable": True,
        })

    registros.sort(key=lambda r: r.get("fecha") or "", reverse=True)
    return registros[:limit]


@router.get("/{estudiante_id}", response_model=EstudianteRead)
def get_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*STUDENT_READ_ROLES)),
) -> EstudianteRead:
    estudiante = get_estudiante_by_id(db=db, estudiante_id=estudiante_id)
    if not estudiante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    return estudiante


@router.get("/{estudiante_id}/ficha-pdf")
def descargar_ficha_inscripcion_pdf(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*STUDENT_READ_ROLES)),
) -> Response:
    """Genera y descarga el PDF oficial de la Ficha de Inscripción del Estudiante con el logo institucional y quién lo inscribió."""
    from app.services.ficha_inscripcion_pdf import generar_ficha_inscripcion_pdf

    estudiante = get_estudiante_by_id(db=db, estudiante_id=estudiante_id)
    if not estudiante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    pdf_bytes = generar_ficha_inscripcion_pdf(estudiante.model_dump())
    codigo = estudiante.codigo_estudiante or f"EST-{estudiante.id}"
    nombre_archivo = f"Ficha_Inscripcion_{codigo}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo}"',
        },
    )


@router.put("/{estudiante_id}", response_model=EstudianteRead)
def editar_estudiante(
    estudiante_id: int,
    data: EstudianteUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> EstudianteRead:
    try:
        estudiante = update_estudiante(db=db, estudiante_id=estudiante_id, data=data)
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El código de estudiante ya está en uso. Ingresá otro código.",
        ) from e
    if not estudiante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    emit_entity_event(
        entity="estudiante",
        action="updated",
        record_id=estudiante.id,
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={"nombre_completo": estudiante.nombre_completo},
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return estudiante


@router.delete("/{estudiante_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> None:
    eliminado = delete_estudiante(db=db, estudiante_id=estudiante_id)
    if not eliminado:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    emit_entity_event(
        entity="estudiante",
        action="deleted",
        record_id=estudiante_id,
        user_id=current_user["user_id"],
        module="estudiantes",
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )


@router.patch("/cambiar-estado-lote")
def cambiar_estado_estudiantes_lote(
    data: EstudiantesEstadoLoteIn,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    estado_dest = db.execute(
        text("SELECT id, nombre FROM sgetecba.estados_estudiante WHERE id = :id AND activo IS TRUE"),
        {"id": data.estado_estudiante_id},
    ).first()
    if not estado_dest:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El estado destino no es válido.")

    actualizados = 0
    if data.estudiante_ids:
        res = db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET estado_estudiante_id = :dest_id,
                    actualizado_en = now()
                WHERE id = ANY(:ids) AND eliminado_en IS NULL
            """),
            {"dest_id": data.estado_estudiante_id, "ids": data.estudiante_ids},
        )
        actualizados = res.rowcount or 0
    elif data.estado_origen_id:
        res = db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET estado_estudiante_id = :dest_id,
                    actualizado_en = now()
                WHERE estado_estudiante_id = :orig_id AND eliminado_en IS NULL
            """),
            {"dest_id": data.estado_estudiante_id, "orig_id": data.estado_origen_id},
        )
        actualizados = res.rowcount or 0
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes especificar una lista de estudiante_ids o un estado_origen_id.",
        )

    db.commit()

    emit_entity_event(
        entity="estudiante",
        action="status_bulk_changed",
        record_id=0,
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={"nuevo_estado_id": data.estado_estudiante_id, "total_actualizados": actualizados},
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )

    return {
        "ok": True,
        "total_actualizados": actualizados,
        "nuevo_estado": estado_dest[1],
        "mensaje": f"Se actualizaron {actualizados} estudiantes al estado '{estado_dest[1]}'.",
    }


@router.patch("/{estudiante_id}/estado", response_model=EstudianteRead)
def cambiar_estado_estudiante(
    estudiante_id: int,
    data: EstudianteEstadoUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> EstudianteRead:
    estudiante = update_estado_estudiante(
        db=db,
        estudiante_id=estudiante_id,
        data=data,
        user_id=current_user.get("user_id"),
    )
    if not estudiante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    emit_entity_event(
        entity="estudiante",
        action="status_changed",
        record_id=estudiante.id,
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={"estado_estudiante_id": data.estado_estudiante_id},
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return estudiante


@router.patch("/{estudiante_id}/activo", response_model=EstudianteRead)
def cambiar_activo_estudiante(
    estudiante_id: int,
    data: EstudianteActivoUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> EstudianteRead:
    estudiante = update_activo_estudiante(db=db, estudiante_id=estudiante_id, data=data)
    if not estudiante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    emit_entity_event(
        entity="estudiante",
        action="status_changed",
        record_id=estudiante.id,
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={"activo": data.activo},
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return estudiante


@router.patch("/{estudiante_id}/reinscripcion", response_model=EstudianteRead)
def reinscripcion_mkt(
    estudiante_id: int,
    data: EstudianteReinscripcionMKT,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> EstudianteRead:
    # Marketing solo puede corregir estudiantes que él mismo registró.
    info = db.execute(
        text("""
            SELECT
                e.registrado_por_id, e.nombres, e.apellido_paterno, e.apellido_materno,
                e.carrera_id, e.codigo_estudiante, e.correo_institucional,
                e.gestion_ingreso, e.fecha_inscripcion,
                ee.codigo AS estado_codigo
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            WHERE e.id = :id AND e.eliminado_en IS NULL
        """),
        {"id": estudiante_id},
    ).mappings().first()
    if not info:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    if current_user.get("role_code") == ROLE_MKT and info["registrado_por_id"] != current_user["user_id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tenés permisos para editar este estudiante.",
        )

    _COLS_RENOMBRADAS = {"telefono": "phone"}
    fields = {}
    for key, value in data.model_dump(exclude_unset=True).items():
        fields[_COLS_RENOMBRADAS.get(key, key)] = value
    if not fields:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No hay campos para actualizar.")
    if "nombres" in fields and not str(fields["nombres"] or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El nombre del estudiante es obligatorio.")

    # Mientras siga siendo preinscrito, la carrera seleccionada es también su
    # carrera de interés. Al matricularse, estudiantes.carrera_id cambia a la
    # carrera real y este campo conserva la preinscripción original.
    if "carrera_id" in fields and info["estado_codigo"] == "PREINSCRITO":
        fields["carrera_preinscripcion_id"] = fields["carrera_id"]

    if not info["codigo_estudiante"] or not info["correo_institucional"]:
        fecha_referencia = info["gestion_ingreso"] or info["fecha_inscripcion"]
        generado = generar_identificadores(
            db,
            carrera_id=fields.get("carrera_id") or info["carrera_id"],
            nombres=fields.get("nombres") or info["nombres"],
            apellido_paterno=fields.get("apellido_paterno") or info["apellido_paterno"],
            apellido_materno=fields.get("apellido_materno") or info["apellido_materno"],
            anio_ingreso=fecha_referencia.year if fecha_referencia else None,
            bloquear=True,
        )
        if not info["codigo_estudiante"]:
            fields["codigo_estudiante"] = generado["codigo_estudiante"]
        if not info["correo_institucional"]:
            fields["correo_institucional"] = generado["correo_institucional"]

    set_clauses = ", ".join(f"{col} = :{col}" for col in fields)
    fields["estudiante_id"] = estudiante_id
    try:
        db.execute(
            text(
                f"UPDATE sgetecba.estudiantes SET {set_clauses}, actualizado_en = NOW() "
                "WHERE id = :estudiante_id AND eliminado_en IS NULL"
            ),
            fields,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cédula o el código generado ya está registrado en otro estudiante. Reintentá guardar.",
        )
    estudiante = get_estudiante_by_id(db=db, estudiante_id=estudiante_id)
    if not estudiante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")
    emit_entity_event(
        entity="estudiante",
        action="updated",
        record_id=estudiante.id,
        user_id=current_user["user_id"],
        module="estudiantes",
        payload={"nombre_completo": estudiante.nombre_completo},
        related_modules=["dashboard", "matriculaciones"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return estudiante


@router.post("/{estudiante_id}/fotos")
def upload_foto_estudiante(
    estudiante_id: int,
    tipo: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES, ROLE_ADMIN_CAJERA, ROLE_DIRECCION)),
) -> dict:
    tipos_validos = {"ci", "diploma", "perfil", "beca"}
    if tipo not in tipos_validos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"tipo inválido. Opciones: {', '.join(tipos_validos)}")
    est = get_estudiante_by_id(db=db, estudiante_id=estudiante_id)
    if not est:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    content_type = file.content_type or ""
    if "jpeg" in content_type or "jpg" in content_type:
        ext = ".jpg"
    elif "png" in content_type:
        ext = ".png"
    elif "webp" in content_type:
        ext = ".webp"
    elif "pdf" in content_type:
        ext = ".pdf"
    else:
        _, dot_ext = os.path.splitext(file.filename or "")
        ext = dot_ext.lower() if dot_ext else ".jpg"

    student_dir = os.path.join(_UPLOADS_BASE, str(estudiante_id))
    os.makedirs(student_dir, exist_ok=True)

    # La carta de beca puede cambiar por una nueva resolución: se conserva
    # cada versión con un nombre distinto. Los otros documentos se reemplazan.
    if tipo == "beca":
        file_name = f"beca_{datetime.now():%Y%m%d%H%M%S%f}{ext}"
    else:
        for existing in os.listdir(student_dir):
            base, _ = os.path.splitext(existing)
            if base.lower() == tipo:
                try:
                    os.remove(os.path.join(student_dir, existing))
                except OSError:
                    pass
        file_name = f"{tipo}{ext}"

    file_path = os.path.join(student_dir, file_name)
    content = file.file.read()
    with open(file_path, "wb") as f:
        f.write(content)

    return {"url": f"/uploads/estudiantes/{estudiante_id}/{file_name}", "tipo": tipo}


@router.get("/{estudiante_id}/fotos")
def get_fotos_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES, ROLE_ADMIN_CAJERA, ROLE_DIRECCION)),
) -> dict:
    est = get_estudiante_by_id(db=db, estudiante_id=estudiante_id)
    if not est:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    student_dir = os.path.join(_UPLOADS_BASE, str(estudiante_id))
    fotos = {"ci": None, "diploma": None, "perfil": None, "beca": None}
    if os.path.isdir(student_dir):
        for fname in os.listdir(student_dir):
            base, _ = os.path.splitext(fname)
            base_lower = base.lower()
            if base_lower in fotos and fotos[base_lower] is None:
                fotos[base_lower] = f"/uploads/estudiantes/{estudiante_id}/{fname}"
    return fotos


# ── BECAS ──────────────────────────────────────────────────────────────────────

class BecaUpsertIn(BaseModel):
    tipo_beca_id: int
    porcentaje_real: Optional[float] = None


class BecaMKTIn(BaseModel):
    condicion: str
    carrera_id: Optional[int] = None
    periodo_academico_id: Optional[int] = None
    documento_url: Optional[str] = None
    documento_pendiente: bool = False
    observacion: Optional[str] = None


class BecaDocumentoIn(BaseModel):
    documento_url: Optional[str] = None
    documento_pendiente: Optional[bool] = None
    observacion: Optional[str] = None


@router.get("/{estudiante_id}/beca-activa")
def get_beca_activa(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> dict | None:
    row = db.execute(text("""
        SELECT be.id, be.estudiante_id, be.tipo_beca_id, tb.nombre AS tipo_beca_nombre,
               tb.codigo AS tipo_beca_codigo,
               COALESCE(
                   be.condicion,
                   CASE tb.codigo
                       WHEN 'SOCIAL_GOBIERNO' THEN 'BECADO'
                       WHEN 'INSTITUCIONAL' THEN 'BECADO_INSTITUCIONAL'
                       ELSE 'BECADO'
                   END
               ) AS condicion,
               COALESCE(be.porcentaje_real, tb.porcentaje_descuento, 0) AS porcentaje_real,
               be.carrera_id, c.nombre AS carrera_nombre,
               be.periodo_academico_id, pa.nombre AS periodo_nombre,
               be.documento_url, be.documento_pendiente, be.observacion,
               be.version, be.activo, be.creado_en
        FROM sgetecba.becas_estudiante be
        JOIN sgetecba.tipos_beca tb ON tb.id = be.tipo_beca_id
        LEFT JOIN sgetecba.carreras c ON c.id = be.carrera_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = be.periodo_academico_id
        WHERE be.estudiante_id = :eid AND be.activo = true AND be.eliminado_en IS NULL
        ORDER BY be.creado_en DESC LIMIT 1
    """), {"eid": estudiante_id}).mappings().first()
    if not row:
        return None
    return dict(row)


@router.post("/{estudiante_id}/beca", status_code=status.HTTP_201_CREATED)
def registrar_beca_marketing(
    estudiante_id: int,
    payload: BecaMKTIn,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> dict:
    """Marketing registra la condición de becado y adjunta el documento de respaldo."""
    est = get_estudiante_by_id(db=db, estudiante_id=estudiante_id)
    if not est:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    condicion = payload.condicion.strip().upper()
    if condicion not in {"BECADO", "BECADO_INSTITUCIONAL"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La condición debe ser BECADO o BECADO_INSTITUCIONAL.",
        )
    aplicada = db.execute(
        text("""
            SELECT 1
            FROM sgetecba.beca_aplicaciones ba
            JOIN sgetecba.becas_estudiante be ON be.id = ba.beca_id
            WHERE be.estudiante_id = :eid AND be.activo = true AND be.eliminado_en IS NULL
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).first()
    if aplicada:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La beca ya tiene cobertura aplicada en un plan. Para cambiarla, cargá una nueva carta desde Caja.",
        )
    codigo_tipo = "SOCIAL_GOBIERNO" if condicion == "BECADO" else "INSTITUCIONAL"
    tipo = db.execute(
        text("SELECT id, nombre FROM sgetecba.tipos_beca WHERE codigo = :codigo AND activo = true LIMIT 1"),
        {"codigo": codigo_tipo},
    ).first()
    if not tipo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No está configurado el tipo de beca. Ejecutá la actualización de la base de datos.",
        )

    # Una sola condición activa por estudiante. Las becas anteriores se conservan
    # como historial, pero dejan de estar activas.
    db.execute(
        text("""
            UPDATE sgetecba.becas_estudiante
            SET activo = false, actualizado_en = NOW()
            WHERE estudiante_id = :eid AND activo = true AND eliminado_en IS NULL
        """),
        {"eid": estudiante_id},
    )

    documento_pendiente = bool(payload.documento_pendiente or not payload.documento_url)
    beca_id = db.execute(
        text("""
            INSERT INTO sgetecba.becas_estudiante
                (estudiante_id, tipo_beca_id, porcentaje_real, activo, condicion,
                 carrera_id, periodo_academico_id, documento_url, documento_pendiente,
                 observacion, registrado_por_id, version, creado_en, actualizado_en)
            VALUES
                (:eid, :tipo_id, 0, true, :condicion,
                 :carrera_id, :periodo_id, :documento_url, :documento_pendiente,
                 :observacion, :registrado_por, 1, NOW(), NOW())
            RETURNING id
        """),
        {
            "eid": estudiante_id,
            "tipo_id": tipo[0],
            "condicion": condicion,
            "carrera_id": payload.carrera_id,
            "periodo_id": payload.periodo_academico_id,
            "documento_url": payload.documento_url,
            "documento_pendiente": documento_pendiente,
            "observacion": payload.observacion,
            "registrado_por": current_user["user_id"],
        },
    ).scalar_one()
    db.commit()
    return get_beca_activa(estudiante_id, db=db)


@router.patch("/{estudiante_id}/beca/{beca_id}")
def actualizar_beca_documento(
    estudiante_id: int,
    beca_id: int,
    payload: BecaDocumentoIn,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES, ROLE_ADMIN_CAJERA, ROLE_DIRECCION)),
) -> dict:
    """Adjunta o reemplaza el documento de una beca existente."""
    beca = db.execute(
        text("""
            SELECT id, documento_url
            FROM sgetecba.becas_estudiante
            WHERE id = :id AND estudiante_id = :eid AND eliminado_en IS NULL
        """),
        {"id": beca_id, "eid": estudiante_id},
    ).mappings().first()
    if not beca:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Beca no encontrada.")

    updates = []
    params: dict = {"id": beca_id, "eid": estudiante_id}
    if payload.documento_url is not None:
        updates.append("documento_url = :documento_url")
        params["documento_url"] = payload.documento_url
        updates.append("documento_pendiente = false")
        updates.append("version = version + 1")
    if payload.documento_pendiente is not None:
        updates.append("documento_pendiente = :documento_pendiente")
        params["documento_pendiente"] = payload.documento_pendiente
    if payload.observacion is not None:
        updates.append("observacion = :observacion")
        params["observacion"] = payload.observacion
    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    updates.append("actualizado_en = NOW()")
    db.execute(
        text(f"""
            UPDATE sgetecba.becas_estudiante
            SET {", ".join(updates)}
            WHERE id = :id AND estudiante_id = :eid AND eliminado_en IS NULL
        """),
        params,
    )
    db.commit()
    return get_beca_activa(estudiante_id, db=db)


@router.put("/{estudiante_id}/beca-activa", status_code=status.HTTP_200_OK)
def upsert_beca_activa(
    estudiante_id: int,
    payload: BecaUpsertIn,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> dict:
    # Verificar que el tipo_beca existe
    tb = db.execute(text("SELECT id, nombre, porcentaje_descuento, codigo FROM sgetecba.tipos_beca WHERE id = :id AND activo = true"), {"id": payload.tipo_beca_id}).first()
    if not tb:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de beca inválido.")

    aplicada = db.execute(
        text("""
            SELECT 1
            FROM sgetecba.beca_aplicaciones ba
            JOIN sgetecba.becas_estudiante be ON be.id = ba.beca_id
            WHERE be.estudiante_id = :eid AND be.activo = true AND be.eliminado_en IS NULL
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).first()
    if aplicada:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La beca ya tiene cobertura aplicada en un plan. Para cambiarla, cargá una nueva carta desde Caja.",
        )

    # Desactivar becas anteriores
    db.execute(text("UPDATE sgetecba.becas_estudiante SET activo = false, eliminado_en = NOW() WHERE estudiante_id = :eid AND activo = true AND eliminado_en IS NULL"), {"eid": estudiante_id})

    porcentaje = payload.porcentaje_real if payload.porcentaje_real is not None else float(tb[2])
    condicion = "BECADO_INSTITUCIONAL" if (tb[3] or "").upper() == "INSTITUCIONAL" else "BECADO"

    row = db.execute(text("""
        INSERT INTO sgetecba.becas_estudiante
            (estudiante_id, tipo_beca_id, porcentaje_real, activo, condicion, creado_en, actualizado_en)
        VALUES (:eid, :tipo_beca_id, :porcentaje, true, :condicion, NOW(), NOW())
        RETURNING id
    """), {
        "eid": estudiante_id,
        "tipo_beca_id": payload.tipo_beca_id,
        "porcentaje": porcentaje,
        "condicion": condicion,
    }).scalar_one()
    db.commit()
    return {"id": row, "tipo_beca_id": payload.tipo_beca_id, "tipo_beca_nombre": tb[1], "porcentaje_real": porcentaje, "condicion": condicion}


@router.post("/{estudiante_id}/beca-activa/documento", status_code=status.HTTP_200_OK)
async def upload_beca_activa_documento(
    estudiante_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES, ROLE_ADMIN_CAJERA, ROLE_DIRECCION)),
):
    """Sube la carta o documento de respaldo (PDF/imagen) para la beca activa del estudiante."""
    import os
    from pathlib import Path
    upload_dir = Path("uploads/becas")
    upload_dir.mkdir(parents=True, exist_ok=True)
    ext = os.path.splitext(file.filename or "")[1] or ".pdf"
    fname = f"beca_{estudiante_id}_{int(datetime.now().timestamp())}{ext}"
    fpath = upload_dir / fname
    content = await file.read()
    fpath.write_bytes(content)
    db.execute(text("ALTER TABLE sgetecba.becas_estudiante ADD COLUMN IF NOT EXISTS carta_respaldo_url TEXT"))

    db.execute(
        text("""
            UPDATE sgetecba.becas_estudiante
            SET carta_respaldo_url = :url,
                documento_url = :url,
                documento_pendiente = false,
                version = version + 1,
                actualizado_en = NOW()
            WHERE id = (
                SELECT id FROM sgetecba.becas_estudiante
                WHERE estudiante_id = :eid AND activo = TRUE AND eliminado_en IS NULL
                ORDER BY id DESC LIMIT 1
            )
        """),
        {"url": f"/uploads/becas/{fname}", "eid": estudiante_id},
    )
    db.commit()
    return {"ok": True, "url": f"/uploads/becas/{fname}"}


@router.delete("/{estudiante_id}/beca-activa", status_code=status.HTTP_204_NO_CONTENT)
def delete_beca_activa(
    estudiante_id: int,
    forzar: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> None:
    aplicada = db.execute(
        text("""
            SELECT 1
            FROM sgetecba.beca_aplicaciones ba
            JOIN sgetecba.becas_estudiante be ON be.id = ba.beca_id
            WHERE be.estudiante_id = :eid AND be.activo = true AND be.eliminado_en IS NULL
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).first()
    if aplicada and not forzar:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La beca ya tiene cobertura aplicada en un plan y no puede eliminarse. Cargá una nueva carta desde Caja.",
        )
    # Al finalizar/revocar la condición, los descuentos ya aplicados en planes
    # anteriores quedan respaldados en beca_aplicaciones y no se recalculan.
    db.execute(
        text("""
            UPDATE sgetecba.becas_estudiante
            SET activo = false, eliminado_en = NOW(), actualizado_en = NOW()
            WHERE estudiante_id = :eid AND activo = true AND eliminado_en IS NULL
        """),
        {"eid": estudiante_id},
    )
    db.commit()


@router.get("/{estudiante_id}/horario", response_model=list[dict])
def horario_estudiante(
    estudiante_id: int,
    periodo_academico_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[dict]:
    """Horario del alumno: materias inscriptas en el período + sus bloques horarios."""
    rows = db.execute(text("""
        SELECT
            a.nombre                                        AS asignatura_nombre,
            c.nombre                                        AS carrera_nombre,
            t.nombre                                        AS turno_nombre,
            g.nombre                                        AS grupo_nombre,
            COALESCE(d.nombres || ' ' || d.apellidos, '')   AS docente_nombre,
            hc.dia_semana,
            hc.hora_inicio,
            hc.hora_fin
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            AND oa.periodo_academico_id = :periodo_id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id
            AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id
            AND hc.activo = true AND hc.eliminado_en IS NULL
        WHERE i.estudiante_id = :eid
          AND i.activo = true
          AND i.eliminado_en IS NULL
        ORDER BY a.nombre, hc.dia_semana, hc.hora_inicio
    """), {"eid": estudiante_id, "periodo_id": periodo_academico_id}).mappings().all()

    # Agrupar por materia
    from collections import defaultdict
    materias: dict = defaultdict(lambda: {
        "asignatura_nombre": "", "carrera_nombre": "", "turno_nombre": "",
        "grupo_nombre": "", "docente_nombre": "", "horarios": []
    })
    for r in rows:
        key = r["asignatura_nombre"]
        m = materias[key]
        m["asignatura_nombre"] = r["asignatura_nombre"]
        m["carrera_nombre"] = r["carrera_nombre"]
        m["turno_nombre"] = r["turno_nombre"] or ""
        m["grupo_nombre"] = r["grupo_nombre"] or ""
        m["docente_nombre"] = r["docente_nombre"] or ""
        if r["dia_semana"] is not None:
            m["horarios"].append({
                "dia_semana": r["dia_semana"],
                "hora_inicio": str(r["hora_inicio"]),
                "hora_fin": str(r["hora_fin"]),
            })
    return list(materias.values())
