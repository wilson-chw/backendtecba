from datetime import datetime, date
import json
import uuid
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, status, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text, bindparam
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN, ROLE_ADMIN_CAJERA, ROLE_CAJAS
from app.crud.estudiantes_crud import _resolve_fotos
from app.services.licencias_service import (
    estado_licencia,
    fecha_retorno_licencia,
    licencia_dict,
    sincronizar_licencias,
)

router = APIRouter()

CAJERA_ALLOWED_ROLES = (ROLE_ADMIN, ROLE_ADMIN_CAJERA, ROLE_CAJAS, "ASISTENTE_ACADEMICO", "DIRECCION")

class MateriaInscriptaRead(BaseModel):
    inscripcion_id: int
    oferta_asignatura_id: int
    asignatura_id: int
    asignatura_codigo: str
    asignatura_nombre: str
    nivel_academico_id: Optional[int] = None
    nivel_nombre: str
    turno_nombre: str
    grupo_codigo: str
    estado_inscripcion: str
    fecha_inscripcion: Optional[date] = None

class CarreraInscriptaRead(BaseModel):
    carrera_id: int
    carrera_nombre: str
    carrera_codigo: str
    modalidad_academica_codigo: Optional[str] = None
    modalidad_academica_nombre: Optional[str] = None
    matriculacion_id: Optional[int] = None
    total_materias: int
    materias: List[MateriaInscriptaRead]

class EstudianteInscriptoRead(BaseModel):
    estudiante_id: int
    nombre_completo: str
    cedula_identidad: str
    codigo_estudiante: str
    telefono: str
    correo: str
    estado_estudiante: str
    activo: bool
    foto_perfil_url: Optional[str] = None
    carrera_asignada_id: Optional[int] = None
    carrera_asignada_nombre: Optional[str] = None
    total_carreras: int
    total_materias: int
    carreras: List[CarreraInscriptaRead]
    tiene_plan_pago: bool = False
    plan_pago_id: Optional[int] = None
    plan_pago_estado: Optional[str] = None
    plan_pago_saldo: Optional[float] = None
    plan_pago_total: Optional[float] = None

class RegistrarCobroPayload(BaseModel):
    estudiante_id: int
    carrera_id: int
    inscripcion_ids: List[int]
    concepto: str
    metodo_pago: str  # EFECTIVO, QR, TRANSFERENCIA
    monto_total: float
    observacion: Optional[str] = None

class PagoEstudianteCreate(BaseModel):
    estudiante_id: int
    matriculacion_id: Optional[int] = None
    concepto: str
    descripcion: Optional[str] = None
    monto: float = Field(gt=0)
    metodo_pago: str
    observacion: Optional[str] = None
    total_plan: Optional[float] = Field(default=None, ge=0)


class PagoEstudianteRead(BaseModel):
    id: int
    estudiante_id: int
    matriculacion_id: Optional[int] = None
    concepto: str
    descripcion: Optional[str] = None
    monto: float
    metodo_pago: str
    numero_recibo: str
    fecha_pago: date
    estado: str
    observacion: Optional[str] = None
    total_plan: Optional[float] = None
    registrado_por_nombre: Optional[str] = None


class PlanPagoItemCreate(BaseModel):
    tipo: str
    nro_cuota: Optional[int] = None
    descripcion: str
    observacion: Optional[str] = None
    fecha_vencimiento: Optional[date] = None
    monto: float = Field(ge=0)
    monto_beca: float = Field(default=0, ge=0)
    deuda_historica_id: Optional[int] = None
    orden: int = 0


class PlanPagoCreate(BaseModel):
    estudiante_id: int
    matriculacion_id: Optional[int] = None
    periodo_academico_id: Optional[int] = None
    carrera_id: Optional[int] = None
    tipo_plan_pago: Optional[str] = None
    total_plan: float = Field(ge=0)
    total_inicial: float = Field(default=0, ge=0)
    total_colegiatura: float = Field(default=0, ge=0)
    anticipo_aplicado: float = Field(default=0, ge=0)
    observacion: Optional[str] = None
    beca_id: Optional[int] = None
    beca_documento_url: Optional[str] = None
    beca_observacion: Optional[str] = None
    items: List[PlanPagoItemCreate]


class PagoPlanItemInput(BaseModel):
    item_id: int
    monto: float = Field(ge=0)


class PagoPlanItemsPayload(BaseModel):
    items: List[PagoPlanItemInput] = Field(min_length=1)
    metodo_pago: str
    observacion: Optional[str] = None
    descuento_pct: float = Field(default=0, ge=0, le=100)
    descuento_documento_url: Optional[str] = None


class BecaAplicacionItem(BaseModel):
    item_id: int
    monto_beca: float = Field(ge=0)


class BecaAplicacionPayload(BaseModel):
    beca_id: int
    documento_url: Optional[str] = None
    observacion: Optional[str] = None
    items: List[BecaAplicacionItem] = Field(min_length=1)


class EstudiantePorCobrarRead(BaseModel):
    estudiante_id: int
    nombre_completo: str
    cedula_identidad: str
    codigo_estudiante: str
    estado_estudiante: str
    carrera_id: Optional[int] = None
    carrera_nombre: Optional[str] = None
    registrado_por_nombre: Optional[str] = None
    total_pagado: float = 0
    ultimo_pago: Optional[date] = None
    cantidad_pagos: int = 0


class ComprobanteCobroResponse(BaseModel):
    ok: bool
    numero_comprobante: str
    fecha_emision: str
    estudiante_nombre: str
    cedula_identidad: str
    carrera_nombre: str
    concepto: str
    metodo_pago: str
    monto_total: float
    total_materias_cobradas: int
    mensaje: str


class ConceptoOtroIngresoRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    monto_default: float
    carreras_aplicables: Optional[str] = "Todas las carreras"
    descripcion: Optional[str] = None
    activo: bool = True


class ConceptoOtroIngresoCreate(BaseModel):
    codigo: str
    nombre: str
    monto_default: float = Field(gt=0)
    carreras_aplicables: Optional[str] = "Todas las carreras"
    descripcion: Optional[str] = None


class AgregarCargoPlanPayload(BaseModel):
    concepto_id: Optional[int] = None
    descripcion: str = Field(min_length=2)
    monto: float = Field(gt=0)
    tipo: str = "OTRO_INGRESO"
    observacion: Optional[str] = None
    cobrar_inmediato: bool = False
    monto_a_cobrar: Optional[float] = None
    metodo_pago: Optional[str] = "EFECTIVO"


class AbrirTurnoCajaPayload(BaseModel):
    monto_inicial: float = Field(default=0.0, ge=0)
    observacion: Optional[str] = None


class CerrarTurnoCajaPayload(BaseModel):
    total_efectivo_real: float = Field(ge=0)
    observacion_cierre: Optional[str] = None
    turno_id: Optional[int] = None


def _obtener_turno_caja_activo(db: Session, usuario_id: int) -> int | None:
    """Retorna el ID del turno de caja actualmente ABIERTO para el usuario, o None si no hay turno abierto."""
    row = db.execute(
        text("SELECT id FROM sgetecba.turnos_caja WHERE usuario_id = :uid AND estado = 'ABIERTO' ORDER BY id DESC LIMIT 1"),
        {"uid": usuario_id}
    ).first()
    return int(row[0]) if row else None


def _require_turno_si_es_cajero(db: Session, current_user: dict) -> None:
    """Lanza HTTP 400 si el usuario tiene rol CAJAS y no tiene turno ABIERTO."""
    uid = current_user["user_id"]
    rol_cod = str(current_user.get("role_code") or "").strip().upper()
    if not rol_cod:
        rol_cod = (
            db.execute(
                text(
                    "SELECT r.codigo FROM sgetecba.usuario_roles ur "
                    "JOIN sgetecba.roles r ON r.id = ur.rol_id "
                    "WHERE ur.usuario_id = :uid LIMIT 1"
                ),
                {"uid": uid},
            ).scalar_one_or_none()
            or ""
        ).upper()
    if rol_cod == ROLE_CAJAS:
        turno_id = _obtener_turno_caja_activo(db, uid)
        if not turno_id:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Jornada no iniciada: Debes iniciar tu jornada de caja antes de "
                    "registrar pagos u operaciones. Presiona «Iniciar Jornada / Abrir Caja» para continuar."
                ),
            )


_PLAN_PAGO_SCHEMA_READY = False

_TIPO_PLAN_PAGO_LABELS = {
    "ANUAL": "Plan Anual",
    "SEMESTRAL": "Plan Semestral",
    "MODULAR": "Plan Modular",
}


def _normalizar_tipo_plan_pago(valor: Optional[str]) -> Optional[str]:
    texto = str(valor or "").strip().upper()
    if not texto:
        return None
    if "MODULAR" in texto or "MODULO" in texto or "MÓDULO" in texto:
        return "MODULAR"
    if "SEMESTRAL" in texto:
        return "SEMESTRAL"
    if "ANUAL" in texto:
        return "ANUAL"
    return None


def _label_tipo_plan_pago(valor: Optional[str]) -> str:
    codigo = _normalizar_tipo_plan_pago(valor)
    if codigo:
        return _TIPO_PLAN_PAGO_LABELS[codigo]
    return "Regular"


def _ensure_planes_pago_schema(db: Session) -> None:
    """Garantiza que planes_pago_estudiante tenga la columna tipo_plan_pago."""
    global _PLAN_PAGO_SCHEMA_READY
    if _PLAN_PAGO_SCHEMA_READY:
        return
    db.execute(
        text(
            "ALTER TABLE sgetecba.planes_pago_estudiante "
            "ADD COLUMN IF NOT EXISTS tipo_plan_pago VARCHAR(30)"
        )
    )
    _PLAN_PAGO_SCHEMA_READY = True


def _ensure_deudas_historicas_schema(db: Session) -> None:
    """Garantiza que las tablas de deudas históricas y plan_pago_items tengan las columnas necesarias."""
    dh_cols = [
        "nro VARCHAR(30)",
        "codigo_estudiante VARCHAR(60)",
        "genero VARCHAR(20)",
        "telefono VARCHAR(40)",
        "correo VARCHAR(150)",
        "turno VARCHAR(40)",
        "regimen VARCHAR(40)",
        "plan_pago VARCHAR(60)",
        "cantidad_materias INTEGER",
        "deuda_pasada_2025 NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "saldo_1_2026 NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "saldo_2_2026 NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "monto_pagado_directo NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "observacion TEXT",
    ]
    for col_def in dh_cols:
        db.execute(text(f"ALTER TABLE sgetecba.deudas_historicas ADD COLUMN IF NOT EXISTS {col_def}"))
    db.execute(
        text(
            "ALTER TABLE sgetecba.plan_pago_items "
            "ADD COLUMN IF NOT EXISTS deuda_historica_id INTEGER REFERENCES sgetecba.deudas_historicas(id) ON DELETE SET NULL"
        )
    )


def _sync_deudas_historicas(db: Session, deuda_ids: list[int] | None = None) -> None:
    """Recalcula monto_pagado, saldo y estado_deuda sumando pagos directos + pagos en planes activos."""
    _ensure_deudas_historicas_schema(db)
    filtro = ""
    params: dict[str, Any] = {}
    if deuda_ids is not None:
        clean_ids = sorted({int(x) for x in deuda_ids if x})
        if not clean_ids:
            return
        filtro = "WHERE dh.id = ANY(:ids)"
        params["ids"] = clean_ids

    db.execute(
        text(f"""
            WITH pagado_planes AS (
                SELECT
                    ppi.deuda_historica_id AS dh_id,
                    COALESCE(SUM(ppi.monto_pagado + COALESCE(ppi.monto_descuento, 0) + COALESCE(ppi.monto_beca, 0)), 0) AS total_en_planes
                FROM sgetecba.plan_pago_items ppi
                JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
                WHERE ppi.deuda_historica_id IS NOT NULL
                  AND ppe.eliminado_en IS NULL
                GROUP BY ppi.deuda_historica_id
            ),
            calc AS (
                SELECT
                    dh.id,
                    LEAST(
                        COALESCE(dh.monto_total, 0),
                        COALESCE(dh.monto_pagado_directo, 0) + COALESCE(pp.total_en_planes, 0)
                    ) AS nuevo_pagado,
                    GREATEST(
                        0.0,
                        COALESCE(dh.monto_total, 0) - (COALESCE(dh.monto_pagado_directo, 0) + COALESCE(pp.total_en_planes, 0))
                    ) AS nuevo_saldo,
                    COALESCE(dh.monto_total, 0) AS monto_tot
                FROM sgetecba.deudas_historicas dh
                LEFT JOIN pagado_planes pp ON pp.dh_id = dh.id
                {filtro}
            )
            UPDATE sgetecba.deudas_historicas dh
            SET monto_pagado = c.nuevo_pagado,
                saldo = c.nuevo_saldo,
                estado_deuda = CASE
                    WHEN c.monto_tot <= 0 THEN 'AL_DIA'
                    WHEN c.nuevo_saldo <= 0.01 THEN 'PAGADO'
                    ELSE 'PENDIENTE'
                END,
                actualizado_en = NOW()
            FROM calc c
            WHERE dh.id = c.id
        """),
        params,
    )


@router.get("/dashboard")
def dashboard_caja(
    periodos: Optional[str] = Query(default=None, description="IDs de periodos académicos separados por coma"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Indicadores de Caja: segmentación de estudiantes por período y balance financiero."""
    sincronizar_licencias(db, commit=True)

    # 1. Obtener todos los períodos académicos disponibles
    periodos_disponibles_rows = db.execute(
        text("""
            SELECT id, nombre, codigo, COALESCE(activo, false) AS activo, COALESCE(actual, false) AS actual
            FROM sgetecba.periodos_academicos
            WHERE eliminado_en IS NULL
            ORDER BY actual DESC, activo DESC, id DESC
        """)
    ).mappings().all()

    periodos_disponibles = [
        {
            "id": int(p["id"]),
            "nombre": p["nombre"],
            "codigo": p["codigo"],
            "activo": bool(p["activo"]),
            "actual": bool(p["actual"]),
            "tipo_periodo": "ANUAL" if "ANUAL" in (p["nombre"] or "").upper() else "SEMESTRAL",
        }
        for p in periodos_disponibles_rows
    ]

    # 2. Determinar períodos seleccionados
    p_ids = []
    if periodos:
        for val in periodos.split(","):
            val_s = val.strip()
            if val_s.isdigit():
                p_ids.append(int(val_s))

    if not p_ids:
        # Por defecto, seleccionar los que tengan actual=True o activo=True
        p_ids = [p["id"] for p in periodos_disponibles if p["actual"] or p["activo"]]
        # Si aún no hay ninguno, tomar el primer período disponible
        if not p_ids and periodos_disponibles:
            p_ids = [periodos_disponibles[0]["id"]]

    # Si no hay periodos en el sistema en absoluto
    if not p_ids:
        return {
            "periodos_disponibles": [],
            "periodos_seleccionados": [],
            "total_estudiantes": 0,
            "inscritos": 0,
            "inscritos_con_plan": 0,
            "becados": 0,
            "abandonos": 0,
            "congelados": 0,
            "licencias": 0,
            "licencias_vigentes": 0,
            "licencias_programadas": 0,
            "licencias_sin_fechas": 0,
            "saldo_licencias": 0.0,
            "preinscritos": 0,
            "planes": 0,
            "total_plan": 0.0,
            "total_pagado": 0.0,
            "saldo": 0.0,
            "total_beca": 0.0,
            "composicion": {
                "regulares": 0,
                "becados_social": 0,
                "becados_institucional": 0,
                "abandonos": 0,
                "congelados": 0,
                "licencias": 0,
                "total": 0,
            },
            "cajeros_resumen": [],
            "ultimos_cobros": [],
            "estudiantes_detalle": [],
            "carreras": [],
        }

    # 3. Consulta de estudiantes vinculados a los períodos seleccionados (por matrícula o plan de pago)
    detalle_stmt = text("""
        SELECT DISTINCT ON (e.id)
            e.id AS estudiante_id,
            e.nombre_completo,
            COALESCE(e.cedula_identidad, '') AS cedula_identidad,
            COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
            COALESCE(ee.codigo, 'INSCRITO') AS estado_codigo,
            COALESCE(ee.nombre, 'Inscripto') AS estado_nombre,
            COALESCE(c.id, 0) AS carrera_id,
            COALESCE(c.nombre, 'Sin Carrera') AS carrera_nombre,
            p.id AS plan_id,
            COALESCE(p.total_plan, 0) AS total_plan,
            COALESCE(p.total_pagado, 0) AS total_pagado,
            COALESCE(p.total_beca, 0) AS total_beca,
            COALESCE(p.saldo, 0) AS saldo,
            COALESCE(b.condicion, 'REGULAR') AS condicion,
            b.id AS beca_id,
            p.estado AS estado_plan,
            lic.id AS licencia_id,
            lic.fecha_inicio AS licencia_fecha_inicio,
            lic.fecha_fin AS licencia_fecha_fin,
            lic.motivo AS licencia_motivo
        FROM sgetecba.estudiantes e
        JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN sgetecba.matriculaciones m 
            ON m.estudiante_id = e.id 
            AND m.periodo_academico_id IN :pids 
            AND m.eliminado_en IS NULL
        LEFT JOIN sgetecba.planes_pago_estudiante p 
            ON p.estudiante_id = e.id 
            AND p.periodo_academico_id IN :pids 
            AND p.eliminado_en IS NULL
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(p.carrera_id, m.carrera_id, e.carrera_id)
        LEFT JOIN LATERAL (
            SELECT be.id,
                   COALESCE(
                       be.condicion,
                       CASE tb.codigo
                           WHEN 'SOCIAL_GOBIERNO' THEN 'BECADO'
                           WHEN 'INSTITUCIONAL' THEN 'BECADO_INSTITUCIONAL'
                           ELSE 'BECADO'
                       END
                   ) AS condicion
            FROM sgetecba.becas_estudiante be
            JOIN sgetecba.tipos_beca tb ON tb.id = be.tipo_beca_id
            WHERE be.estudiante_id = e.id AND be.activo = true AND be.eliminado_en IS NULL
            ORDER BY be.id DESC LIMIT 1
        ) b ON TRUE
        LEFT JOIN LATERAL (
            SELECT l.id, l.fecha_inicio, l.fecha_fin, l.motivo
            FROM sgetecba.licencias_estudiantes l
            WHERE l.estudiante_id = e.id
              AND l.activo = TRUE
              AND l.eliminado_en IS NULL
            ORDER BY
                CASE
                    WHEN CURRENT_DATE BETWEEN l.fecha_inicio AND l.fecha_fin THEN 0
                    WHEN l.fecha_inicio > CURRENT_DATE THEN 1
                    ELSE 2
                END,
                l.fecha_inicio DESC,
                l.id DESC
            LIMIT 1
        ) lic ON TRUE
        WHERE (m.id IS NOT NULL OR p.id IS NOT NULL)
          AND e.eliminado_en IS NULL
        ORDER BY e.id, p.id DESC
    """).bindparams(bindparam("pids", expanding=True))

    detalle_rows = db.execute(detalle_stmt, {"pids": p_ids}).mappings().all()

    # Procesar estudiantes y métricas
    estudiantes_detalle = []
    inscritos_count = 0
    abandonos_count = 0
    congelados_count = 0
    licencias_count = 0
    licencias_vigentes_count = 0
    licencias_programadas_count = 0
    licencias_sin_fechas_count = 0
    saldo_licencias_acum = 0.0
    preinscritos_count = 0
    inscritos_con_plan_count = 0
    becados_social_count = 0
    becados_institucional_count = 0
    regulares_count = 0

    total_plan_acum = 0.0
    total_pagado_acum = 0.0  # Recaudación real (incluye pagos de abandonos y congelados)
    saldo_real_acum = 0.0    # Deuda real activa (SOLO inscritos activos)
    total_becas_acum = 0.0
    planes_count = 0

    # Pagos cobrados durante las fechas de los períodos seleccionados correspondientes a planes de gestiones anteriores
    # Agrupados por estudiante para desglosar en tabla por carrera y modal de detalle
    extra_ant_stmt = text("""
        SELECT ppe.estudiante_id, COALESCE(SUM(pg.monto), 0) AS total_extra
        FROM sgetecba.pagos_estudiante pg
        JOIN sgetecba.plan_pago_items ppi ON ppi.id = pg.plan_item_id
        JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
        LEFT JOIN sgetecba.cierres_gestion_caja cgc ON cgc.periodo_academico_id = ppe.periodo_academico_id
        WHERE pg.eliminado_en IS NULL
          AND pg.estado = 'REGISTRADO'
          AND ppe.eliminado_en IS NULL
          AND (ppe.periodo_academico_id IS NULL OR ppe.periodo_academico_id NOT IN :pids)
          AND cgc.fecha_cierre IS NOT NULL
          AND pg.creado_en > cgc.fecha_cierre
          AND EXISTS (
              SELECT 1
              FROM sgetecba.matriculaciones m
              WHERE m.estudiante_id = ppe.estudiante_id
                AND m.periodo_academico_id IN :pids
                AND m.eliminado_en IS NULL
          )
        GROUP BY ppe.estudiante_id
    """).bindparams(bindparam("pids", expanding=True))
    extra_por_estudiante = {
        int(row["estudiante_id"]): float(row["total_extra"] or 0)
        for row in db.execute(extra_ant_stmt, {"pids": p_ids}).mappings().all()
    }

    # Pagos/montos de ítems DEUDA_HISTORICA incluidos en planes del período actual se separan a Ingreso Extra
    hist_plan_stmt = text("""
        SELECT
            ppe.id AS plan_id,
            ppe.estudiante_id,
            COALESCE(SUM(ppi.monto), 0) AS hist_plan,
            COALESCE(SUM(ppi.monto_pagado), 0) AS hist_pagado,
            COALESCE(SUM(GREATEST(0, ppi.monto - COALESCE(ppi.monto_beca, 0) - COALESCE(ppi.monto_pagado, 0) - COALESCE(ppi.monto_descuento, 0))), 0) AS hist_saldo
        FROM sgetecba.plan_pago_items ppi
        JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
        WHERE ppe.eliminado_en IS NULL
          AND ppe.periodo_academico_id IN :pids
          AND ppi.tipo = 'DEUDA_HISTORICA'
        GROUP BY ppe.id, ppe.estudiante_id
    """).bindparams(bindparam("pids", expanding=True))
    hist_por_plan: dict[int, dict[str, float]] = {}
    for hr in db.execute(hist_plan_stmt, {"pids": p_ids}).mappings().all():
        pid_h = int(hr["plan_id"])
        eid_h = int(hr["estudiante_id"])
        hp = float(hr["hist_plan"] or 0)
        hpag = float(hr["hist_pagado"] or 0)
        hsal = float(hr["hist_saldo"] or 0)
        hist_por_plan[pid_h] = {"plan": hp, "pagado": hpag, "saldo": hsal}
        if hpag > 0:
            extra_por_estudiante[eid_h] = extra_por_estudiante.get(eid_h, 0.0) + hpag

    carreras_map = {}

    for r in detalle_rows:
        eid = int(r["estudiante_id"])
        st_code = (r["estado_codigo"] or "INSCRITO").upper()
        cond = (r["condicion"] or "REGULAR").upper()
        plan_id = int(r["plan_id"]) if r["plan_id"] is not None else None
        h_adj = hist_por_plan.get(plan_id, {"plan": 0.0, "pagado": 0.0, "saldo": 0.0}) if plan_id else {"plan": 0.0, "pagado": 0.0, "saldo": 0.0}
        t_plan = max(0.0, float(r["total_plan"] or 0) - h_adj["plan"])
        t_pagado = max(0.0, float(r["total_pagado"] or 0) - h_adj["pagado"])
        t_beca = float(r["total_beca"] or 0)
        t_saldo = max(0.0, float(r["saldo"] or 0) - h_adj["saldo"])

        if plan_id:
            planes_count += 1
            total_plan_acum += t_plan

        total_pagado_acum += t_pagado
        total_becas_acum += t_beca

        lic_info = (
            licencia_dict(
                r["licencia_fecha_inicio"],
                r["licencia_fecha_fin"],
                r["licencia_motivo"],
                int(r["licencia_id"]) if r["licencia_id"] is not None else None,
            )
            if st_code == "LICENCIA"
            else None
        )

        # Clasificación por estado académico
        if st_code == "INSCRITO":
            inscritos_count += 1
            saldo_real_acum += t_saldo  # Solo los INSCRITOS generan deuda real activa
            if plan_id:
                inscritos_con_plan_count += 1
            # La segmentación regular/becado solo aplica a estudiantes activos (inscritos).
            if cond == "BECADO":
                becados_social_count += 1
            elif cond == "BECADO_INSTITUCIONAL":
                becados_institucional_count += 1
            else:
                regulares_count += 1
        elif st_code == "ABANDONO":
            abandonos_count += 1
        elif st_code == "CONGELADO":
            congelados_count += 1
        elif st_code == "LICENCIA":
            licencias_count += 1
            saldo_licencias_acum += t_saldo
            lic_estado = (lic_info or {}).get("licencia_estado") or "SIN_FECHAS"
            if lic_estado == "VIGENTE":
                licencias_vigentes_count += 1
            elif lic_estado == "PROGRAMADA":
                licencias_programadas_count += 1
            else:
                licencias_sin_fechas_count += 1
        elif st_code == "PREINSCRITO":
            preinscritos_count += 1

        # Acumulación por Carrera
        cid = int(r["carrera_id"]) if r["carrera_id"] else 0
        cname = r["carrera_nombre"] or "Sin Carrera"
        if cid not in carreras_map:
            carreras_map[cid] = {
                "carrera_id": cid,
                "carrera_nombre": cname,
                "total_estudiantes": 0,
                "inscritos": 0,
                "becados": 0,
                "abandonos": 0,
                "congelados": 0,
                "licencias": 0,
                "inscritos_con_plan": 0,
                "planes": 0,
                "total_plan": 0.0,
                "total_pagado": 0.0,
                "ingreso_extra": 0.0,
                "total_beca": 0.0,
                "saldo": 0.0,
            }
        c_entry = carreras_map[cid]
        c_entry["total_estudiantes"] += 1
        if st_code == "INSCRITO":
            c_entry["inscritos"] += 1
            c_entry["saldo"] += t_saldo
            if plan_id:
                c_entry["inscritos_con_plan"] += 1
        elif st_code == "ABANDONO":
            c_entry["abandonos"] += 1
        elif st_code == "CONGELADO":
            c_entry["congelados"] += 1
        elif st_code == "LICENCIA":
            c_entry["licencias"] += 1

        if st_code == "INSCRITO" and cond in ("BECADO", "BECADO_INSTITUCIONAL"):
            c_entry["becados"] += 1

        if plan_id:
            c_entry["planes"] += 1
            c_entry["total_plan"] += t_plan
        t_extra = extra_por_estudiante.get(eid, 0.0)
        c_entry["total_pagado"] += t_pagado
        c_entry["ingreso_extra"] += t_extra
        c_entry["total_beca"] += t_beca

        estudiantes_detalle.append({
            "estudiante_id": eid,
            "nombre_completo": r["nombre_completo"],
            "cedula_identidad": r["cedula_identidad"],
            "codigo_estudiante": r["codigo_estudiante"],
            "estado_estudiante": st_code,
            "ingreso_extra": t_extra,
            "estado_nombre": r["estado_nombre"],
            "carrera_id": cid if cid != 0 else None,
            "carrera_nombre": cname,
            "condicion": cond,
            "beca_id": int(r["beca_id"]) if r["beca_id"] is not None else None,
            "plan_id": plan_id,
            "total_plan": t_plan,
            "total_beca": t_beca,
            "total_pagado": t_pagado,
            "saldo": t_saldo,
            "estado_plan": r["estado_plan"],
            "licencia_id": (lic_info or {}).get("licencia_id"),
            "licencia_fecha_inicio": (lic_info or {}).get("licencia_fecha_inicio"),
            "licencia_fecha_fin": (lic_info or {}).get("licencia_fecha_fin"),
            "licencia_retorno": (lic_info or {}).get("licencia_retorno"),
            "licencia_motivo": (lic_info or {}).get("licencia_motivo"),
            "licencia_estado": (lic_info or {}).get("licencia_estado") or ("SIN_FECHAS" if st_code == "LICENCIA" else None),
            "es_licencia_vigente": bool((lic_info or {}).get("es_licencia_vigente")),
        })

    carreras_list = sorted(
        carreras_map.values(),
        key=lambda x: (x["inscritos"], x["total_estudiantes"], x["carrera_nombre"]),
        reverse=True
    )

    # 4. Estadísticas de cobros agrupados por usuario (Admin Cajera vs Cajas / Operadores)
    cajeros_resumen_rows = db.execute(
        text("""
            SELECT 
                COALESCE(u.id, 0) AS usuario_id,
                COALESCE(u.nombre_completo, u.nombre_usuario, 'Sin registrar') AS nombre_cajero,
                COALESCE(u.nombre_usuario, 'cajas') AS usuario_login,
                COALESCE(r.codigo, 'OTRO') AS rol_codigo,
                COALESCE(r.nombre, 'Sin rol') AS rol_nombre,
                COUNT(p.id) AS total_cobros,
                COALESCE(SUM(p.monto), 0) AS total_recaudado,
                MAX(p.fecha_pago) AS ultimo_cobro_fecha,
                MAX(p.creado_en) AS ultimo_cobro_hora
            FROM sgetecba.pagos_estudiante p
            LEFT JOIN sgetecba.usuarios u ON u.id = p.registrado_por_id
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE p.eliminado_en IS NULL
            GROUP BY u.id, u.nombre_completo, u.nombre_usuario, r.codigo, r.nombre
            ORDER BY total_recaudado DESC
        """),
    ).mappings().all()

    cajeros_resumen = [
        {
            "usuario_id": int(r["usuario_id"]),
            "nombre_cajero": r["nombre_cajero"],
            "usuario_login": r["usuario_login"],
            "rol_codigo": r["rol_codigo"],
            "rol_nombre": r["rol_nombre"],
            "total_cobros": int(r["total_cobros"] or 0),
            "total_recaudado": float(r["total_recaudado"] or 0),
            "ultimo_cobro": _fmt_fecha(r.get("ultimo_cobro_fecha")),
        }
        for r in cajeros_resumen_rows
    ]

    # Últimos cobros con el usuario que lo registró
    ultimos_cobros_rows = db.execute(
        text("""
            SELECT 
                p.id,
                p.fecha_pago,
                p.creado_en,
                p.descripcion,
                p.concepto,
                p.monto,
                p.metodo_pago,
                p.numero_recibo,
                p.grupo_comprobante,
                e.nombre_completo AS estudiante_nombre,
                e.cedula_identidad AS estudiante_ci,
                COALESCE(u.nombre_completo, u.nombre_usuario, 'Sin registrar') AS registrado_por,
                COALESCE(r.codigo, 'OTRO') AS rol_codigo,
                COALESCE(r.nombre, 'Sin rol') AS rol_nombre
            FROM sgetecba.pagos_estudiante p
            LEFT JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            LEFT JOIN sgetecba.usuarios u ON u.id = p.registrado_por_id
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE p.eliminado_en IS NULL
            ORDER BY p.creado_en DESC, p.id DESC
            LIMIT 15
        """),
    ).mappings().all()

    ultimos_cobros = [
        {
            "id": int(r["id"]),
            "fecha": _fmt_fecha(r.get("fecha_pago")),
            "hora": _fmt_hora(r.get("creado_en")),
            "descripcion": r["descripcion"] or "Cobro",
            "concepto": r["concepto"] or "CUOTA",
            "monto": float(r["monto"] or 0),
            "metodo_pago": r["metodo_pago"] or "EFECTIVO",
            "numero_recibo": r["numero_recibo"] or "—",
            "grupo_comprobante": r["grupo_comprobante"] or "—",
            "estudiante_nombre": r["estudiante_nombre"] or "Estudiante",
            "estudiante_ci": r["estudiante_ci"] or "—",
            "registrado_por": r["registrado_por"],
            "rol_codigo": r["rol_codigo"],
            "rol_nombre": r["rol_nombre"],
        }
        for r in ultimos_cobros_rows
    ]

    recaudado_gestiones_anteriores = sum(extra_por_estudiante.values())
    total_pagado_acum += recaudado_gestiones_anteriores

    total_becados = becados_social_count + becados_institucional_count

    return {
        "periodos_disponibles": periodos_disponibles,
        "periodos_seleccionados": p_ids,
        "total_estudiantes": len(estudiantes_detalle),
        "preinscritos": preinscritos_count,
        "inscritos": inscritos_count,
        "inscritos_con_plan": inscritos_con_plan_count,
        "abandonos": abandonos_count,
        "congelados": congelados_count,
        "licencias": licencias_count,
        "licencias_vigentes": licencias_vigentes_count,
        "licencias_programadas": licencias_programadas_count,
        "licencias_sin_fechas": licencias_sin_fechas_count,
        "saldo_licencias": round(saldo_licencias_acum, 2),
        "becados": total_becados,
        "planes": planes_count,
        "total_plan": total_plan_acum,
        "total_pagado": total_pagado_acum,
        "recaudado_gestiones_anteriores": recaudado_gestiones_anteriores,
        "saldo": saldo_real_acum,  # Deuda Real Activa
        "total_beca": total_becas_acum,
        "composicion": {
            "regulares": regulares_count,
            "becados_social": becados_social_count,
            "becados_institucional": becados_institucional_count,
            "abandonos": abandonos_count,
            "congelados": congelados_count,
            "licencias": licencias_count,
            "total": len(estudiantes_detalle),
        },
        "cajeros_resumen": cajeros_resumen,
        "ultimos_cobros": ultimos_cobros,
        "estudiantes_detalle": estudiantes_detalle,
        "carreras": carreras_list,
    }


@router.get("/estudiantes-inscriptos", response_model=List[EstudianteInscriptoRead])
def get_estudiantes_inscriptos(
    search: Optional[str] = Query(default=None, description="Búsqueda por nombre o CI"),
    carrera_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> List[EstudianteInscriptoRead]:
    where_conditions = ["e.eliminado_en IS NULL", "i.eliminado_en IS NULL", "i.matriculacion_id = mat_actual.id"]
    params: dict[str, Any] = {}

    if search and search.strip():
        term = f"%{search.strip()}%"
        where_conditions.append("""(
            LOWER(e.nombre_completo) LIKE LOWER(:term)
            OR LOWER(e.nombres) LIKE LOWER(:term)
            OR LOWER(COALESCE(e.apellido_paterno, '')) LIKE LOWER(:term)
            OR LOWER(COALESCE(e.apellido_materno, '')) LIKE LOWER(:term)
            OR e.cedula_identidad LIKE :term
            OR LOWER(COALESCE(e.codigo_estudiante, '')) LIKE LOWER(:term)
        )""")
        params["term"] = term

    if carrera_id is not None:
        where_conditions.append("oa.carrera_id = :carrera_id")
        params["carrera_id"] = carrera_id

    where_sql = " AND ".join(where_conditions)

    sql = text(f"""
        SELECT 
            e.id AS estudiante_id,
            e.nombre_completo,
            COALESCE(e.cedula_identidad, '') AS cedula_identidad,
            COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
            COALESCE(e.phone, '') AS telefono,
            COALESCE(e.correo::text, '') AS correo,
            e.activo,
            COALESCE(ee.nombre, 'Regular') AS estado_estudiante,
            e.carrera_id AS carrera_asignada_id,
            ca.nombre AS carrera_asignada_nombre,
            COALESCE(c.id, 0) AS carrera_id,
            COALESCE(c.nombre, 'Carrera General') AS carrera_nombre,
            COALESCE(c.codigo, 'GEN') AS carrera_codigo,
            ma_c.codigo AS carrera_modalidad_codigo,
            ma_c.nombre AS carrera_modalidad_nombre,
            i.id AS inscripcion_id,
            i.matriculacion_id,
            oa.id AS oferta_asignatura_id,
            asig.id AS asignatura_id,
            COALESCE(asig.codigo, '') AS asignatura_codigo,
            asig.nombre AS asignatura_nombre,
            oa.nivel_academico_id,
            COALESCE(na.nombre, 'Nivel ' || CAST(oa.nivel_academico_id AS TEXT)) AS nivel_nombre,
            COALESCE(t.nombre, 'Sin turno') AS turno_nombre,
            COALESCE(g.codigo, 'A') AS grupo_codigo,
            COALESCE(ei.nombre, 'Activa') AS estado_inscripcion,
            i.fecha_inscripcion,
            ppe.id AS plan_pago_id,
            ppe.estado AS plan_pago_estado,
            ppe.saldo AS plan_pago_saldo,
            ppe.total_plan AS plan_pago_total
        FROM sgetecba.estudiantes e
        JOIN sgetecba.inscripciones i ON i.estudiante_id = e.id
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN LATERAL (
            SELECT m2.id
            FROM sgetecba.matriculaciones m2
            WHERE m2.estudiante_id = e.id
              AND m2.carrera_id = oa.carrera_id
              AND m2.eliminado_en IS NULL
            ORDER BY m2.id DESC
            LIMIT 1
        ) mat_actual ON TRUE
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.modalidades_academicas ma_c ON ma_c.id = c.modalidad_academica_id
        LEFT JOIN sgetecba.carreras ca ON ca.id = e.carrera_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN LATERAL (
            SELECT p.id, p.estado, p.saldo, p.total_plan
            FROM sgetecba.matriculaciones m_actual
            LEFT JOIN sgetecba.planes_pago_estudiante p
              ON p.estudiante_id = e.id
             AND p.eliminado_en IS NULL
             AND (
                  p.matriculacion_id = m_actual.id
                  OR (p.matriculacion_id IS NULL AND p.periodo_academico_id = m_actual.periodo_academico_id)
             )
            WHERE m_actual.estudiante_id = e.id
              AND m_actual.eliminado_en IS NULL
            ORDER BY m_actual.id DESC, p.id DESC NULLS LAST
            LIMIT 1
        ) ppe ON TRUE
        WHERE {where_sql}
        ORDER BY e.nombre_completo, c.nombre, asig.nombre
    """)

    rows = db.execute(sql, params).mappings().all()

    # Agrupar jerárquicamente: Estudiante -> Carreras -> Materias
    students_map: dict[int, dict[str, Any]] = {}
    for r in rows:
        eid = r["estudiante_id"]
        if eid not in students_map:
            students_map[eid] = {
                "estudiante_id": eid,
                "nombre_completo": r["nombre_completo"],
                "cedula_identidad": r["cedula_identidad"],
                "codigo_estudiante": r["codigo_estudiante"],
                "telefono": r["telefono"],
                "correo": r["correo"],
                "estado_estudiante": r["estado_estudiante"],
                "activo": bool(r["activo"]),
                "foto_perfil_url": _resolve_fotos(eid)[0],
                "carrera_asignada_id": r["carrera_asignada_id"],
                "carrera_asignada_nombre": r["carrera_asignada_nombre"],
                "tiene_plan_pago": r["plan_pago_id"] is not None,
                "plan_pago_id": r["plan_pago_id"],
                "plan_pago_estado": r["plan_pago_estado"],
                "plan_pago_saldo": float(r["plan_pago_saldo"] or 0) if r["plan_pago_id"] is not None else None,
                "plan_pago_total": float(r["plan_pago_total"] or 0) if r["plan_pago_id"] is not None else None,
                "carreras_dict": {},
            }

        cid = r["carrera_id"]
        if cid not in students_map[eid]["carreras_dict"]:
            students_map[eid]["carreras_dict"][cid] = {
                "carrera_id": cid,
                "carrera_nombre": r["carrera_nombre"],
                "carrera_codigo": r["carrera_codigo"],
                "modalidad_academica_codigo": r["carrera_modalidad_codigo"],
                "modalidad_academica_nombre": r["carrera_modalidad_nombre"],
                "matriculacion_id": r["matriculacion_id"],
                "materias": [],
            }

        students_map[eid]["carreras_dict"][cid]["materias"].append(
            MateriaInscriptaRead(
                inscripcion_id=r["inscripcion_id"],
                oferta_asignatura_id=r["oferta_asignatura_id"],
                asignatura_id=r["asignatura_id"],
                asignatura_codigo=r["asignatura_codigo"],
                asignatura_nombre=r["asignatura_nombre"],
                nivel_academico_id=r["nivel_academico_id"],
                nivel_nombre=r["nivel_nombre"],
                turno_nombre=r["turno_nombre"],
                grupo_codigo=r["grupo_codigo"],
                estado_inscripcion=r["estado_inscripcion"],
                fecha_inscripcion=r["fecha_inscripcion"],
            )
        )

    result: List[EstudianteInscriptoRead] = []
    for s in students_map.values():
        carreras_list: List[CarreraInscriptaRead] = []
        total_mat = 0
        for c in s["carreras_dict"].values():
            count = len(c["materias"])
            total_mat += count
            carreras_list.append(
                CarreraInscriptaRead(
                    carrera_id=c["carrera_id"],
                    carrera_nombre=c["carrera_nombre"],
                    carrera_codigo=c["carrera_codigo"],
                    modalidad_academica_codigo=c.get("modalidad_academica_codigo"),
                    modalidad_academica_nombre=c.get("modalidad_academica_nombre"),
                    matriculacion_id=c.get("matriculacion_id"),
                    total_materias=count,
                    materias=c["materias"],
                )
            )

        result.append(
            EstudianteInscriptoRead(
                estudiante_id=s["estudiante_id"],
                nombre_completo=s["nombre_completo"],
                cedula_identidad=s["cedula_identidad"],
                codigo_estudiante=s["codigo_estudiante"],
                telefono=s["telefono"],
                correo=s["correo"],
                estado_estudiante=s["estado_estudiante"],
                activo=s["activo"],
                foto_perfil_url=s["foto_perfil_url"],
                carrera_asignada_id=s["carrera_asignada_id"],
                carrera_asignada_nombre=s["carrera_asignada_nombre"],
                total_carreras=len(carreras_list),
                total_materias=total_mat,
                carreras=carreras_list,
                tiene_plan_pago=s["tiene_plan_pago"],
                plan_pago_id=s["plan_pago_id"],
                plan_pago_estado=s["plan_pago_estado"],
                plan_pago_saldo=s["plan_pago_saldo"],
                plan_pago_total=s["plan_pago_total"],
            )
        )

    return result


@router.get("/estudiantes-por-cobrar", response_model=List[EstudiantePorCobrarRead])
def get_estudiantes_por_cobrar(
    search: Optional[str] = Query(default=None, description="Búsqueda por nombre, CI o código"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> List[EstudiantePorCobrarRead]:
    """
    Estudiantes registrados por marketing que todavía no tienen materias.
    Es la bandeja para cobrar la garantía/anticipo antes de la matrícula.
    """
    where = [
        "e.eliminado_en IS NULL",
        "COALESCE(ee.codigo, '') IN ('INTERESADO', 'PREINSCRITO')",
        """NOT EXISTS (
            SELECT 1 FROM sgetecba.inscripciones i
            WHERE i.estudiante_id = e.id AND i.eliminado_en IS NULL
        )""",
    ]
    params: dict[str, Any] = {}
    if search and search.strip():
        term = f"%{search.strip()}%"
        where.append("""(
            LOWER(e.nombre_completo) LIKE LOWER(:term)
            OR COALESCE(e.cedula_identidad, '') LIKE :term
            OR LOWER(COALESCE(e.codigo_estudiante, '')) LIKE LOWER(:term)
        )""")
        params["term"] = term

    rows = db.execute(
        text(f"""
            SELECT
                e.id                          AS estudiante_id,
                e.nombre_completo,
                COALESCE(e.cedula_identidad, '') AS cedula_identidad,
                COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
                COALESCE(ee.nombre, 'Interesado') AS estado_estudiante,
                e.carrera_id,
                c.nombre                      AS carrera_nombre,
                u.nombre_completo             AS registrado_por_nombre,
                COALESCE(SUM(p.monto) FILTER (WHERE p.eliminado_en IS NULL), 0) AS total_pagado,
                MAX(p.fecha_pago) FILTER (WHERE p.eliminado_en IS NULL) AS ultimo_pago,
                COUNT(p.id) FILTER (WHERE p.eliminado_en IS NULL) AS cantidad_pagos
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
            LEFT JOIN sgetecba.usuarios u ON u.id = e.registrado_por_id
            LEFT JOIN sgetecba.pagos_estudiante p ON p.estudiante_id = e.id
            WHERE {' AND '.join(where)}
            GROUP BY e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                     ee.nombre, e.carrera_id, c.nombre, u.nombre_completo
            ORDER BY e.nombre_completo
        """),
        params,
    ).mappings().all()

    return [
        EstudiantePorCobrarRead(
            estudiante_id=r["estudiante_id"],
            nombre_completo=r["nombre_completo"],
            cedula_identidad=r["cedula_identidad"],
            codigo_estudiante=r["codigo_estudiante"],
            estado_estudiante=r["estado_estudiante"],
            carrera_id=r["carrera_id"],
            carrera_nombre=r["carrera_nombre"],
            registrado_por_nombre=r["registrado_por_nombre"],
            total_pagado=float(r["total_pagado"] or 0),
            ultimo_pago=r["ultimo_pago"],
            cantidad_pagos=int(r["cantidad_pagos"] or 0),
        )
        for r in rows
    ]


@router.post("/pagos", status_code=status.HTTP_201_CREATED)
def registrar_pago_estudiante(
    payload: PagoEstudianteCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Registra una garantía, anticipo, pago de matrícula o pago del plan."""
    concepto = payload.concepto.strip().upper()
    conceptos_validos = {
        "GARANTIA", "ADMISION", "MATRICULA", "PRACTICA",
        "GRADUACION", "CUOTA", "PAGO_PLAN", "OTRO", "OTRO_INGRESO", "ARANCEL",
    }
    if concepto not in conceptos_validos:
        raise HTTPException(status_code=400, detail="Concepto de pago no válido.")

    estudiante = db.execute(
        text("""
            SELECT e.id, e.nombre_completo, e.cedula_identidad, e.activo,
                   COALESCE(ee.codigo, 'ACTIVO') AS estado_estudiante_codigo,
                   COALESCE(ee.nombre, 'Activo') AS estado_estudiante_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            WHERE e.id = :id AND e.eliminado_en IS NULL
        """),
        {"id": payload.estudiante_id},
    ).mappings().first()
    if not estudiante:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado.")

    est_codigo = (estudiante.get("estado_estudiante_codigo") or "").upper()
    est_activo = estudiante.get("activo")
    if est_activo is False or est_codigo in ("ABANDONO", "RETIRADO", "INACTIVO", "SUSPENDIDO"):
        nom_estado = estudiante.get("estado_estudiante_nombre") or est_codigo
        raise HTTPException(
            status_code=400,
            detail=f"Cobro no permitido: El estudiante se encuentra dado de baja (Estado: {nom_estado}). No cuenta con servicio académico activo.",
        )

    # Validar jornada de caja para cajeros
    _require_turno_si_es_cajero(db, current_user)

    if payload.matriculacion_id is not None:
        matricula = db.execute(
            text("""
                SELECT id FROM sgetecba.matriculaciones
                WHERE id = :id AND estudiante_id = :eid AND eliminado_en IS NULL
            """),
            {"id": payload.matriculacion_id, "eid": payload.estudiante_id},
        ).first()
        if not matricula:
            raise HTTPException(status_code=404, detail="Matrícula no encontrada para este estudiante.")

    pago_id = db.execute(text("SELECT nextval('sgetecba.pagos_estudiante_id_seq')")).scalar_one()
    numero_recibo = f"REC-{date.today():%Y%m%d}-{pago_id:06d}"
    turno_caja_id = _obtener_turno_caja_activo(db, current_user["user_id"])

    db.execute(
        text("""
            INSERT INTO sgetecba.pagos_estudiante
                (id, estudiante_id, matriculacion_id, turno_caja_id, concepto, descripcion,
                 monto, metodo_pago, numero_recibo, fecha_pago, estado,
                 observacion, total_plan, registrado_por_id)
            VALUES
                (:id, :estudiante_id, :matriculacion_id, :turno_caja_id, :concepto, :descripcion,
                 :monto, :metodo_pago, :numero_recibo, :fecha_pago, 'REGISTRADO',
                 :observacion, :total_plan, :registrado_por_id)
        """),
        {
            "id": pago_id,
            "estudiante_id": payload.estudiante_id,
            "matriculacion_id": payload.matriculacion_id,
            "turno_caja_id": turno_caja_id,
            "concepto": concepto,
            "descripcion": payload.descripcion,
            "monto": payload.monto,
            "metodo_pago": payload.metodo_pago.strip().upper(),
            "numero_recibo": numero_recibo,
            "fecha_pago": date.today(),
            "observacion": payload.observacion,
            "total_plan": payload.total_plan,
            "registrado_por_id": current_user["user_id"],
        },
    )

    # Antes de la matrícula, una garantía/anticipo deja al estudiante como preinscrito.
    if payload.matriculacion_id is None and concepto in {"GARANTIA", "ADMISION", "MATRICULA"}:
        db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET estado_estudiante_id = (
                        SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'PREINSCRITO' LIMIT 1
                    ),
                    actualizado_en = now()
                WHERE id = :eid
                  AND estado_estudiante_id = (
                      SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'INTERESADO' LIMIT 1
                  )
            """),
            {"eid": payload.estudiante_id},
        )

    total_pagado = db.execute(
        text("""
            SELECT COALESCE(SUM(monto), 0)
            FROM sgetecba.pagos_estudiante
            WHERE estudiante_id = :eid
              AND eliminado_en IS NULL
        """),
        {"eid": payload.estudiante_id},
    ).scalar() or 0
    total_pagado = float(total_pagado)

    estado_pago = None
    if payload.matriculacion_id is not None and payload.total_plan is not None and payload.total_plan > 0:
        estado_codigo = "PAGADO" if total_pagado + 0.005 >= float(payload.total_plan) else "PARCIAL"
        estado_pago_id = db.execute(
            text("SELECT id FROM sgetecba.estados_pago WHERE codigo = :codigo LIMIT 1"),
            {"codigo": estado_codigo},
        ).scalar()
        if estado_pago_id:
            db.execute(
                text("""
                    UPDATE sgetecba.matriculaciones
                    SET estado_pago_id = :estado_id, actualizado_en = now()
                    WHERE id = :id
                """),
                {"estado_id": estado_pago_id, "id": payload.matriculacion_id},
            )
            estado_pago = estado_codigo

    db.commit()

    saldo = None
    if payload.total_plan is not None:
        saldo = max(0.0, float(payload.total_plan) - total_pagado)

    return {
        "ok": True,
        "pago": {
            "id": pago_id,
            "estudiante_id": payload.estudiante_id,
            "matriculacion_id": payload.matriculacion_id,
            "concepto": concepto,
            "descripcion": payload.descripcion,
            "monto": float(payload.monto),
            "metodo_pago": payload.metodo_pago.strip().upper(),
            "numero_recibo": numero_recibo,
            "fecha_pago": str(date.today()),
            "estado": "REGISTRADO",
            "observacion": payload.observacion,
            "total_plan": payload.total_plan,
            "registrado_por_nombre": None,
        },
        "total_pagado": total_pagado,
        "saldo": saldo,
        "estado_pago": estado_pago,
    }


@router.get("/pagos", response_model=List[PagoEstudianteRead])
def listar_pagos_estudiante(
    estudiante_id: int = Query(...),
    solo_disponibles: bool = Query(default=False, description="Solo anticipos libres posteriores al último plan"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> List[PagoEstudianteRead]:
    extra_filter = ""
    if solo_disponibles:
        extra_filter = """
              AND p.plan_item_id IS NULL
              AND p.estado = 'REGISTRADO'
              AND p.creado_en > COALESCE(
                  (
                      SELECT MAX(ppe.fecha_generacion)
                      FROM sgetecba.planes_pago_estudiante ppe
                      WHERE ppe.estudiante_id = :eid AND ppe.eliminado_en IS NULL
                  ),
                  '1900-01-01'::timestamp
              )
        """
    rows = db.execute(
        text(f"""
            SELECT
                p.id, p.estudiante_id, p.matriculacion_id, p.concepto, p.descripcion,
                p.monto, p.metodo_pago, p.numero_recibo, p.fecha_pago, p.estado,
                p.observacion, p.total_plan, u.nombre_completo AS registrado_por_nombre
            FROM sgetecba.pagos_estudiante p
            LEFT JOIN sgetecba.usuarios u ON u.id = p.registrado_por_id
            WHERE p.estudiante_id = :eid AND p.eliminado_en IS NULL
            {extra_filter}
            ORDER BY p.fecha_pago DESC, p.id DESC
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    return [
        PagoEstudianteRead(
            id=r["id"],
            estudiante_id=r["estudiante_id"],
            matriculacion_id=r["matriculacion_id"],
            concepto=r["concepto"],
            descripcion=r["descripcion"],
            monto=float(r["monto"]),
            metodo_pago=r["metodo_pago"],
            numero_recibo=r["numero_recibo"],
            fecha_pago=r["fecha_pago"],
            estado=r["estado"],
            observacion=r["observacion"],
            total_plan=float(r["total_plan"]) if r["total_plan"] is not None else None,
            registrado_por_nombre=r["registrado_por_nombre"],
        )
        for r in rows
    ]


def _plan_detail(db: Session, plan_id: int) -> dict | None:
    _ensure_planes_pago_schema(db)
    header = db.execute(
        text("""
            SELECT
                p.id, p.estudiante_id, p.matriculacion_id, p.periodo_academico_id,
                p.carrera_id, p.tipo_plan_pago, p.total_plan, p.total_inicial, p.total_colegiatura,
                p.anticipo_aplicado, p.total_pagado, p.total_beca, p.total_descuento, p.saldo, p.estado,
                p.observacion, p.fecha_generacion,
                e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                e.phone AS telefono, e.correo::text AS correo,
                e.activo AS estudiante_activo,
                COALESCE(ee.codigo, 'ACTIVO') AS estado_estudiante_codigo,
                COALESCE(ee.nombre, 'Activo') AS estado_estudiante_nombre,
                c.nombre AS carrera_nombre,
                ma_c.codigo AS carrera_modalidad_codigo,
                pa.nombre AS periodo_nombre
            FROM sgetecba.planes_pago_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = p.carrera_id
            LEFT JOIN sgetecba.modalidades_academicas ma_c ON ma_c.id = c.modalidad_academica_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = p.periodo_academico_id
            WHERE p.id = :id AND p.eliminado_en IS NULL
        """),
        {"id": plan_id},
    ).mappings().first()
    if not header:
        return None
    items = db.execute(
        text("""
            SELECT id, tipo, nro_cuota, descripcion, observacion, fecha_vencimiento,
                   monto, monto_pagado, monto_beca, monto_descuento, beca_id, deuda_historica_id, estado, orden
            FROM sgetecba.plan_pago_items
            WHERE plan_id = :id
            ORDER BY orden, id
        """),
        {"id": plan_id},
    ).mappings().all()
    data = dict(header)
    data["tipo_plan_pago"] = (
        _normalizar_tipo_plan_pago(data.get("tipo_plan_pago"))
        or _normalizar_tipo_plan_pago(data.get("carrera_modalidad_codigo"))
    )
    for key in ("total_plan", "total_inicial", "total_colegiatura", "anticipo_aplicado", "total_pagado", "total_beca", "total_descuento", "saldo"):
        data[key] = float(data[key] or 0)
    data["foto_perfil_url"] = _resolve_fotos(int(data["estudiante_id"]))[0]
    data["items"] = [
        {
            **dict(item),
            "monto": float(item["monto"] or 0),
            "monto_pagado": float(item["monto_pagado"] or 0),
            "monto_beca": float(item["monto_beca"] or 0),
            "monto_descuento": float(item["monto_descuento"] or 0),
        }
        for item in items
    ]
    otros_planes = db.execute(
        text("""
            SELECT p.id, p.periodo_academico_id,
                   COALESCE(pa.nombre, 'Sin período') AS periodo_nombre,
                   COALESCE(pa.actual, false) AS periodo_actual,
                   (cgc.id IS NOT NULL OR NOT COALESCE(pa.activo, true)) AS periodo_cerrado,
                   COALESCE(c.nombre, 'Sin carrera') AS carrera_nombre,
                   COALESCE(p.total_plan, 0) AS total_plan,
                   COALESCE(p.total_pagado, 0) AS total_pagado,
                   COALESCE(p.total_descuento, 0) AS total_descuento,
                   COALESCE(p.saldo, 0) AS saldo,
                   COALESCE(p.estado, 'PENDIENTE') AS estado
            FROM sgetecba.planes_pago_estudiante p
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = p.periodo_academico_id
            LEFT JOIN sgetecba.cierres_gestion_caja cgc ON cgc.periodo_academico_id = pa.id
            LEFT JOIN sgetecba.carreras c ON c.id = p.carrera_id
            WHERE p.estudiante_id = :eid AND p.eliminado_en IS NULL
            ORDER BY COALESCE(pa.actual, false) DESC, p.id DESC
        """),
        {"eid": data["estudiante_id"]},
    ).mappings().all()
    data["planes_estudiante"] = [
        {
            "id": int(op["id"]),
            "periodo_academico_id": op["periodo_academico_id"],
            "periodo_nombre": op["periodo_nombre"],
            "periodo_actual": bool(op["periodo_actual"]),
            "periodo_cerrado": bool(op["periodo_cerrado"]),
            "carrera_nombre": op["carrera_nombre"],
            "total_plan": float(op["total_plan"] or 0),
            "total_pagado": float(op["total_pagado"] or 0),
            "total_descuento": float(op["total_descuento"] or 0),
            "saldo": float(op["saldo"] or 0),
            "estado": op["estado"],
        }
        for op in otros_planes
    ]
    descuentos = db.execute(
        text("""
            SELECT d.id, d.grupo_comprobante, d.tipo, d.porcentaje, d.subtotal,
                   d.monto_descuento, d.total_pagado, d.motivo, d.documento_url,
                   d.creado_en, COALESCE(u.nombre_completo, 'Caja TECBA') AS aplicado_por_nombre
            FROM sgetecba.descuentos_plan d
            LEFT JOIN sgetecba.usuarios u ON u.id = d.aplicado_por_id
            WHERE d.plan_id = :id
            ORDER BY d.creado_en DESC, d.id DESC
        """),
        {"id": plan_id},
    ).mappings().all()
    data["descuentos"] = [
        {
            "id": int(d["id"]),
            "grupo_comprobante": d["grupo_comprobante"],
            "tipo": d["tipo"],
            "porcentaje": float(d["porcentaje"] or 0),
            "subtotal": float(d["subtotal"] or 0),
            "monto_descuento": float(d["monto_descuento"] or 0),
            "total_pagado": float(d["total_pagado"] or 0),
            "motivo": d["motivo"],
            "documento_url": d["documento_url"],
            "creado_en": d["creado_en"].isoformat() if d["creado_en"] else None,
            "aplicado_por_nombre": d["aplicado_por_nombre"],
        }
        for d in descuentos
    ]
    return data


def _fmt_fecha(valor: Any) -> str:
    if hasattr(valor, "strftime"):
        return valor.strftime("%d/%m/%Y")
    return str(valor) if valor else "-"


def _fmt_hora(valor: Any) -> str:
    if hasattr(valor, "strftime"):
        return valor.strftime("%H:%M")
    return ""


def _pagos_pdf(rows: list, incluir_grupo: bool = True) -> list[dict]:
    pagos: list[dict] = []
    for row in rows:
        pago = {
            "id": row["id"],
            "fecha": _fmt_fecha(row.get("fecha_pago")),
            "hora": _fmt_hora(row.get("creado_en")),
            "tipo": row.get("concepto") or "PAGO",
            "descripcion": row.get("descripcion") or "Pago",
            "monto": float(row.get("monto") or 0),
            "descuento_aplicado": float(row.get("descuento_aplicado") or 0),
            "metodo_pago": row.get("metodo_pago") or "-",
            "numero_recibo": row.get("numero_recibo") or "-",
            "registrado_por": row.get("registrado_por_nombre") or "-",
            "observacion": row.get("observacion"),
        }
        if incluir_grupo:
            pago["grupo_comprobante"] = row.get("grupo_comprobante")
        pagos.append(pago)
    return pagos


def _datos_pdf_plan(plan: dict, rows: list, generado_por: str | None = None) -> dict:
    pagos = _pagos_pdf(rows)
    metodos = sorted({p["metodo_pago"] for p in pagos if p["metodo_pago"] and p["metodo_pago"] != "-"})
    registradores = sorted({p["registrado_por"] for p in pagos if p["registrado_por"] and p["registrado_por"] != "-"})
    observaciones = []
    for p in pagos:
        obs = (p.get("observacion") or "").strip()
        if obs and obs not in observaciones:
            observaciones.append(obs)

    return {
        "estudiante": {
            "nombre_completo": plan.get("nombre_completo"),
            "cedula_identidad": plan.get("cedula_identidad"),
            "codigo_estudiante": plan.get("codigo_estudiante"),
            "telefono": plan.get("telefono"),
            "correo": plan.get("correo"),
        },
        "carrera": {"nombre": plan.get("carrera_nombre") or "Carrera por asignar"},
        "periodo": {"nombre": plan.get("periodo_nombre") or "Sin período"},
        "plan": {
            "id": plan.get("id"),
            "total_plan": float(plan.get("total_plan") or 0),
            "total_pagado": float(plan.get("total_pagado") or 0),
            "total_beca": float(plan.get("total_beca") or 0),
            "total_descuento": float(plan.get("total_descuento") or 0),
            "saldo": float(plan.get("saldo") or 0),
            "estado": plan.get("estado") or "PENDIENTE",
            "anticipo_aplicado": float(plan.get("anticipo_aplicado") or 0),
        },
        "pagos": pagos,
        "metodo_pago": " / ".join(metodos) if metodos else "-",
        "registrado_por": " / ".join(registradores) if registradores else "-",
        "observacion": " | ".join(observaciones) if observaciones else plan.get("observacion"),
        "generado_por": generado_por,
    }


_PAGOS_PLAN_SELECT = """
    SELECT
        p.id, p.fecha_pago, p.creado_en, p.concepto, p.descripcion, p.monto,
        p.descuento_aplicado, p.metodo_pago, p.numero_recibo, p.observacion, p.grupo_comprobante,
        i.plan_id, u.nombre_completo AS registrado_por_nombre
    FROM sgetecba.pagos_estudiante p
    JOIN sgetecba.plan_pago_items i ON i.id = p.plan_item_id
    LEFT JOIN sgetecba.usuarios u ON u.id = p.registrado_por_id
"""


def _pagos_de_plan(db: Session, plan_id: int) -> list:
    return db.execute(
        text(_PAGOS_PLAN_SELECT + """
            WHERE i.plan_id = :id AND p.eliminado_en IS NULL
            ORDER BY p.fecha_pago, p.id
        """),
        {"id": plan_id},
    ).mappings().all()


def _pagos_de_grupo(db: Session, grupo: str) -> list:
    return db.execute(
        text(_PAGOS_PLAN_SELECT + """
            WHERE p.grupo_comprobante = :grupo AND p.eliminado_en IS NULL
            ORDER BY p.id
        """),
        {"grupo": grupo},
    ).mappings().all()


def _parse_detalle_descuento(detalle: Any) -> list:
    if isinstance(detalle, str):
        try:
            detalle = json.loads(detalle)
        except Exception:  # noqa: BLE001
            detalle = []
    return detalle if isinstance(detalle, list) else []


def _descuento_info_dict(d: Any) -> dict:
    return {
        "porcentaje": float(d.get("porcentaje") or 0),
        "subtotal": float(d.get("subtotal") or 0),
        "monto_descuento": float(d.get("monto_descuento") or 0),
        "total_pagado": float(d.get("total_pagado") or 0),
        "motivo": d.get("motivo"),
        "documento_url": d.get("documento_url"),
        "aplicado_por": d.get("aplicado_por") or "Caja TECBA",
        "fecha": _fmt_fecha(d.get("creado_en")),
        "detalle": _parse_detalle_descuento(d.get("detalle")),
    }


def _descripcion_descuento_historial(d: Any) -> str:
    pct = float(d.get("porcentaje") or 0)
    detalle = _parse_detalle_descuento(d.get("detalle"))
    nombres: list[str] = []
    for item in detalle:
        if isinstance(item, dict):
            nombre = str(item.get("descripcion") or "").strip()
            if nombre and nombre not in nombres:
                nombres.append(nombre)
    etiqueta = f"Descuento {pct:g}%"
    if nombres:
        return f"{etiqueta} — " + ", ".join(nombres)
    return f"{etiqueta} (sin cobro en efectivo)"


def _descuento_de_grupo(db: Session, grupo: str) -> Any:
    return db.execute(
        text("""
            SELECT d.plan_id, d.porcentaje, d.subtotal, d.monto_descuento, d.total_pagado,
                   d.motivo, d.documento_url, d.creado_en, d.detalle,
                   COALESCE(u.nombre_completo, 'Caja TECBA') AS aplicado_por
            FROM sgetecba.descuentos_plan d
            LEFT JOIN sgetecba.usuarios u ON u.id = d.aplicado_por_id
            WHERE d.grupo_comprobante = :grupo
            ORDER BY d.id DESC
            LIMIT 1
        """),
        {"grupo": grupo},
    ).mappings().first()


def _historial_movimientos_plan(db: Session, plan_id: int) -> list[dict]:
    """Pagos reales + registros de descuentos al 100% que no generaron cobro."""
    pagos_rows = db.execute(
        text("""
            SELECT
                p.id, p.fecha_pago, p.concepto, p.descripcion, p.monto,
                COALESCE(p.descuento_aplicado, 0) AS descuento_aplicado,
                p.metodo_pago, p.numero_recibo, p.observacion, p.creado_en,
                p.grupo_comprobante,
                u.nombre_completo AS registrado_por_nombre,
                dd.documento_url AS descuento_documento_url
            FROM sgetecba.pagos_estudiante p
            JOIN sgetecba.plan_pago_items i ON i.id = p.plan_item_id
            LEFT JOIN sgetecba.usuarios u ON u.id = p.registrado_por_id
            LEFT JOIN LATERAL (
                SELECT d.documento_url
                FROM sgetecba.descuentos_plan d
                WHERE d.grupo_comprobante = p.grupo_comprobante
                ORDER BY d.id DESC
                LIMIT 1
            ) dd ON TRUE
            WHERE i.plan_id = :id AND p.eliminado_en IS NULL
            ORDER BY p.fecha_pago DESC, p.id DESC
        """),
        {"id": plan_id},
    ).mappings().all()

    movimientos: list[dict] = []
    for r in pagos_rows:
        item = dict(r)
        item["monto"] = float(item.get("monto") or 0)
        item["descuento_aplicado"] = float(item.get("descuento_aplicado") or 0)
        item["es_descuento"] = False
        movimientos.append(item)

    descuentos_rows = db.execute(
        text("""
            SELECT
                d.id, d.porcentaje, d.subtotal, d.monto_descuento, d.total_pagado,
                d.motivo, d.documento_url, d.creado_en, d.detalle, d.grupo_comprobante,
                COALESCE(u.nombre_completo, 'Caja TECBA') AS aplicado_por
            FROM sgetecba.descuentos_plan d
            LEFT JOIN sgetecba.usuarios u ON u.id = d.aplicado_por_id
            WHERE d.plan_id = :id
              AND COALESCE(d.total_pagado, 0) <= 0.005
              AND NOT EXISTS (
                  SELECT 1
                  FROM sgetecba.pagos_estudiante p
                  JOIN sgetecba.plan_pago_items i ON i.id = p.plan_item_id
                  WHERE i.plan_id = :id
                    AND p.eliminado_en IS NULL
                    AND p.grupo_comprobante = d.grupo_comprobante
              )
            ORDER BY d.creado_en DESC, d.id DESC
        """),
        {"id": plan_id},
    ).mappings().all()

    for d in descuentos_rows:
        info = _descuento_info_dict(d)
        creado = d.get("creado_en")
        fecha_pago = creado.date() if hasattr(creado, "date") else creado
        movimientos.append({
            "id": -int(d["id"]),
            "fecha_pago": fecha_pago,
            "concepto": "DESCUENTO",
            "descripcion": _descripcion_descuento_historial(d),
            "monto": 0.0,
            "descuento_aplicado": info["monto_descuento"],
            "metodo_pago": "DESCUENTO",
            "numero_recibo": f"{d.get('grupo_comprobante') or 'DESCUENTO'}-DESC",
            "observacion": d.get("motivo"),
            "creado_en": creado,
            "grupo_comprobante": d.get("grupo_comprobante"),
            "registrado_por_nombre": info["aplicado_por"],
            "es_descuento": True,
            "descuento_documento_url": d.get("documento_url"),
        })

    def _clave(m: dict) -> tuple[str, str, int]:
        fecha = m.get("fecha_pago")
        creado = m.get("creado_en")
        return (
            fecha.isoformat() if hasattr(fecha, "isoformat") else str(fecha or ""),
            creado.isoformat() if hasattr(creado, "isoformat") else str(creado or ""),
            int(m.get("id") or 0),
        )

    movimientos.sort(key=_clave, reverse=True)
    return movimientos


def _nombre_usuario(db: Session, user_id: int | None) -> str:
    if not user_id:
        return "Caja TECBA"
    nombre = db.execute(
        text("SELECT nombre_completo FROM sgetecba.usuarios WHERE id = :id"),
        {"id": user_id},
    ).scalar()
    return nombre or "Caja TECBA"


def _beca_aplicada_en_otra_carrera(db: Session, beca_id: int, carrera_id: int | None) -> bool:
    if not carrera_id:
        return False
    return bool(
        db.execute(
            text("""
                SELECT 1
                FROM sgetecba.beca_aplicaciones ba
                JOIN sgetecba.planes_pago_estudiante p ON p.id = ba.plan_id
                WHERE ba.beca_id = :beca_id
                  AND p.eliminado_en IS NULL
                  AND p.carrera_id IS NOT NULL
                  AND p.carrera_id <> :carrera_id
                LIMIT 1
            """),
            {"beca_id": beca_id, "carrera_id": carrera_id},
        ).first()
    )


@router.get("/estudiantes/{estudiante_id}/beca")
def obtener_beca_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict | None:
    row = db.execute(
        text("""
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
                   COALESCE(NULLIF(be.porcentaje_real, 0), tb.porcentaje_descuento, 0) AS porcentaje_real,
                   COALESCE(tb.porcentaje_descuento, 0) AS porcentaje_descuento,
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
        """),
        {"eid": estudiante_id},
    ).mappings().first()
    return dict(row) if row else None


@router.post("/planes/{plan_id}/beca")
def aplicar_beca_plan(
    plan_id: int,
    payload: BecaAplicacionPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Aplica o actualiza la cobertura de beca sobre las cuotas/cargos del plan."""
    _require_turno_si_es_cajero(db, current_user)
    plan = db.execute(
        text("""
            SELECT id, estudiante_id, matriculacion_id, carrera_id, total_plan, total_beca
            FROM sgetecba.planes_pago_estudiante
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": plan_id},
    ).mappings().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    beca = db.execute(
        text("""
            SELECT id, estudiante_id, carrera_id, documento_url, documento_pendiente,
                   observacion, version
            FROM sgetecba.becas_estudiante
            WHERE id = :id AND activo = true AND eliminado_en IS NULL
        """),
        {"id": payload.beca_id},
    ).mappings().first()
    if not beca:
        raise HTTPException(status_code=404, detail="Beca activa no encontrada.")
    if int(beca["estudiante_id"]) != int(plan["estudiante_id"]):
        raise HTTPException(status_code=400, detail="La beca no pertenece al estudiante del plan.")
    if _beca_aplicada_en_otra_carrera(db, int(beca["id"]), plan.get("carrera_id")):
        raise HTTPException(
            status_code=400,
            detail="La beca ya fue aplicada a un plan de otra carrera. Una beca solo puede cubrir una carrera.",
        )

    items = db.execute(
        text("""
            SELECT id, tipo, descripcion, monto, monto_pagado, monto_beca, monto_descuento, estado
            FROM sgetecba.plan_pago_items
            WHERE plan_id = :pid
            ORDER BY orden, id
        """),
        {"pid": plan_id},
    ).mappings().all()
    items_por_id = {int(i["id"]): i for i in items}
    montos = {int(p.item_id): float(p.monto_beca) for p in payload.items}

    if set(montos.keys()) != set(items_por_id.keys()):
        raise HTTPException(
            status_code=400,
            detail="La cobertura debe incluir todos los conceptos y cuotas del plan.",
        )

    detalle = []
    hay_pagos = False
    hay_cambios = False
    for item_id, item in items_por_id.items():
        nuevo_beca = float(montos[item_id])
        if (item.get("tipo") or "").upper() == "DEUDA_HISTORICA" and nuevo_beca > 0:
            raise HTTPException(
                status_code=400,
                detail="Las becas de la gestión actual no pueden aplicarse sobre ítems de deuda histórica.",
            )
        monto = float(item["monto"] or 0)
        pagado = float(item["monto_pagado"] or 0)
        descuento = float(item["monto_descuento"] or 0)
        beca_actual = float(item["monto_beca"] or 0)
        if pagado > 0:
            hay_pagos = True
        if abs(nuevo_beca - beca_actual) > 0.005:
            hay_cambios = True
        if nuevo_beca > monto - descuento - pagado + 0.005:
            raise HTTPException(
                status_code=400,
                detail=f"La beca de '{item['descripcion']}' no puede superar el saldo disponible (Bs {max(0.0, monto - descuento - pagado):.2f}).",
            )
        if pagado > 0 and abs(nuevo_beca - beca_actual) > 0.005:
            raise HTTPException(
                status_code=400,
                detail=f"'{item['descripcion']}' ya tiene pagos registrados y no se puede modificar. "
                       "Emití una nueva carta solo para las cuotas pendientes.",
            )
        detalle.append({
            "item_id": item_id,
            "descripcion": item["descripcion"],
            "monto": monto,
            "monto_beca": nuevo_beca,
        })

    if hay_pagos and hay_cambios and (
        not payload.documento_url or payload.documento_url == beca["documento_url"]
    ):
        raise HTTPException(
            status_code=400,
            detail="Hay pagos registrados. Para modificar la cobertura de las cuotas pendientes, "
                   "cargá una nueva carta o adenda firmada.",
        )

    for item_id, nuevo_beca in montos.items():
        db.execute(
            text("""
                UPDATE sgetecba.plan_pago_items
                SET monto_beca = :beca,
                    beca_id = :beca_id,
                    estado = CASE
                        WHEN :beca >= monto - monto_descuento - 0.005 THEN 'CUBIERTO_BECA'
                        WHEN monto_pagado + :beca + monto_descuento >= monto - 0.005 THEN 'PAGADO'
                        WHEN monto_pagado > 0 OR :beca > 0 OR monto_descuento > 0 THEN 'PARCIAL'
                        ELSE 'PENDIENTE'
                    END,
                    actualizado_en = now()
                WHERE id = :id AND plan_id = :pid
            """),
            {"beca": nuevo_beca, "beca_id": payload.beca_id, "id": item_id, "pid": plan_id},
        )

    total_beca = db.execute(
        text("SELECT COALESCE(SUM(monto_beca), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
        {"id": plan_id},
    ).scalar() or 0
    total_pagado = db.execute(
        text("SELECT COALESCE(SUM(monto_pagado), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
        {"id": plan_id},
    ).scalar() or 0
    total_descuento = db.execute(
        text("SELECT COALESCE(SUM(monto_descuento), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
        {"id": plan_id},
    ).scalar() or 0
    total_beca = float(total_beca)
    total_pagado = float(total_pagado)
    total_descuento = float(total_descuento)
    saldo = max(0.0, float(plan["total_plan"] or 0) - total_beca - total_pagado - total_descuento)
    if saldo <= 0.005:
        estado = "PAGADO" if (total_pagado > 0 or total_descuento > 0) else "CUBIERTO_BECA"
    elif total_pagado > 0 or total_beca > 0 or total_descuento > 0:
        estado = "PARCIAL"
    else:
        estado = "PENDIENTE"

    db.execute(
        text("""
            UPDATE sgetecba.planes_pago_estudiante
            SET total_beca = :beca, total_pagado = :pagado, total_descuento = :descuento,
                saldo = :saldo, estado = :estado, actualizado_en = now()
            WHERE id = :id
        """),
        {
            "beca": total_beca,
            "pagado": total_pagado,
            "descuento": total_descuento,
            "saldo": saldo,
            "estado": estado,
            "id": plan_id,
        },
    )

    if payload.documento_url:
        db.execute(
            text("""
                UPDATE sgetecba.becas_estudiante
                SET documento_url = :documento_url,
                    documento_pendiente = false,
                    version = version + 1,
                    observacion = COALESCE(:observacion, observacion),
                    actualizado_en = now()
                WHERE id = :id
            """),
            {"documento_url": payload.documento_url, "observacion": payload.observacion, "id": payload.beca_id},
        )
    elif payload.observacion is not None:
        db.execute(
            text("""
                UPDATE sgetecba.becas_estudiante
                SET observacion = :observacion, actualizado_en = now()
                WHERE id = :id
            """),
            {"observacion": payload.observacion, "id": payload.beca_id},
        )

    db.execute(
        text("""
            INSERT INTO sgetecba.beca_aplicaciones
                (plan_id, beca_id, documento_url, observacion, detalle, creado_por_id)
            VALUES
                (:plan_id, :beca_id, :documento_url, :observacion, CAST(:detalle AS jsonb), :creado_por)
        """),
        {
            "plan_id": plan_id,
            "beca_id": payload.beca_id,
            "documento_url": payload.documento_url or beca["documento_url"],
            "observacion": payload.observacion,
            "detalle": json.dumps(detalle, ensure_ascii=False),
            "creado_por": current_user["user_id"],
        },
    )

    if plan["matriculacion_id"]:
        estado_pago_id = db.execute(
            text("SELECT id FROM sgetecba.estados_pago WHERE codigo = :codigo LIMIT 1"),
            {"codigo": "PAGADO" if saldo <= 0.005 else "PARCIAL"},
        ).scalar()
        if estado_pago_id:
            db.execute(
                text("""
                    UPDATE sgetecba.matriculaciones
                    SET estado_pago_id = :estado_id, actualizado_en = now()
                    WHERE id = :id
                """),
                {"estado_id": estado_pago_id, "id": plan["matriculacion_id"]},
            )

    db.commit()
    return _plan_detail(db, plan_id) or {}


@router.post("/planes", status_code=status.HTTP_201_CREATED)
def guardar_plan_pago(
    payload: PlanPagoCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    _require_turno_si_es_cajero(db, current_user)
    estudiante = db.execute(
        text("SELECT id FROM sgetecba.estudiantes WHERE id = :id AND eliminado_en IS NULL"),
        {"id": payload.estudiante_id},
    ).first()
    if not estudiante:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado.")
    if payload.matriculacion_id is not None:
        matricula = db.execute(
            text("""
                SELECT id FROM sgetecba.matriculaciones
                WHERE id = :id AND estudiante_id = :eid AND eliminado_en IS NULL
            """),
            {"id": payload.matriculacion_id, "eid": payload.estudiante_id},
        ).first()
        if not matricula:
            raise HTTPException(status_code=404, detail="Matrícula no encontrada para este estudiante.")

    total_beca = sum(float(item.monto_beca or 0) for item in payload.items)
    for item in payload.items:
        if float(item.monto_beca or 0) > float(item.monto or 0) + 0.005:
            raise HTTPException(
                status_code=400,
                detail=f"La beca de '{item.descripcion}' no puede superar el monto del concepto.",
            )
    if total_beca > float(payload.total_plan or 0) + 0.005:
        raise HTTPException(status_code=400, detail="La beca no puede superar el total del plan.")
    if total_beca > 0 and not payload.beca_id:
        raise HTTPException(
            status_code=400,
            detail="Debe indicar la beca del estudiante para aplicar una cobertura.",
        )

    beca = None
    if payload.beca_id:
        beca = db.execute(
            text("""
                SELECT id, estudiante_id, carrera_id, documento_url
                FROM sgetecba.becas_estudiante
                WHERE id = :id AND activo = true AND eliminado_en IS NULL
            """),
            {"id": payload.beca_id},
        ).mappings().first()
        if not beca:
            raise HTTPException(status_code=404, detail="Beca activa no encontrada.")
        if int(beca["estudiante_id"]) != int(payload.estudiante_id):
            raise HTTPException(status_code=400, detail="La beca no pertenece al estudiante.")
        if _beca_aplicada_en_otra_carrera(db, int(beca["id"]), payload.carrera_id):
            raise HTTPException(
                status_code=400,
                detail="La beca ya fue aplicada a un plan de otra carrera. Una beca solo puede cubrir una carrera.",
            )

    existente = db.execute(
        text("""
            SELECT id FROM sgetecba.planes_pago_estudiante
            WHERE estudiante_id = :eid
              AND COALESCE(matriculacion_id, 0) = COALESCE(:mid, 0)
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"eid": payload.estudiante_id, "mid": payload.matriculacion_id},
    ).scalar()
    if existente:
        raise HTTPException(
            status_code=409,
            detail=f"Esta carrera ya tiene un plan de pagos registrado para esta matrícula/período (Plan N° {existente}). Eliminá el plan existente si deseás volver a generarlo.",
        )

    periodo_id_final = payload.periodo_academico_id
    if payload.matriculacion_id is not None:
        mat_periodo = db.execute(
            text("SELECT periodo_academico_id FROM sgetecba.matriculaciones WHERE id = :mid AND eliminado_en IS NULL"),
            {"mid": payload.matriculacion_id},
        ).scalar()
        if mat_periodo is not None:
            periodo_id_final = int(mat_periodo)

    _ensure_planes_pago_schema(db)
    _ensure_deudas_historicas_schema(db)
    tipo_plan_pago_final = _normalizar_tipo_plan_pago(payload.tipo_plan_pago)
    if not tipo_plan_pago_final and payload.carrera_id is not None:
        mod_carrera = db.execute(
            text("""
                SELECT ma.codigo
                FROM sgetecba.carreras c
                LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
                WHERE c.id = :cid
            """),
            {"cid": payload.carrera_id},
        ).scalar()
        tipo_plan_pago_final = _normalizar_tipo_plan_pago(mod_carrera)
    deudas_hist_validar: dict[int, float] = {}
    for item in payload.items:
        tipo_chk = item.tipo.strip().upper()
        if tipo_chk == "DEUDA_HISTORICA" or item.deuda_historica_id is not None:
            if not item.deuda_historica_id:
                raise HTTPException(
                    status_code=400,
                    detail="El ítem DEUDA_HISTORICA debe especificar deuda_historica_id.",
                )
            dh_id = int(item.deuda_historica_id)
            if dh_id in deudas_hist_validar:
                raise HTTPException(status_code=400, detail="No podés incluir la misma deuda histórica dos veces en el plan.")
            dh_row = db.execute(
                text("SELECT id, saldo FROM sgetecba.deudas_historicas WHERE id = :id"),
                {"id": dh_id},
            ).mappings().first()
            if not dh_row:
                raise HTTPException(status_code=404, detail=f"Deuda histórica #{dh_id} no encontrada.")
            dh_saldo = float(dh_row["saldo"] or 0)
            if dh_saldo <= 0.005:
                raise HTTPException(status_code=400, detail=f"La deuda histórica #{dh_id} ya se encuentra pagada.")
            if float(item.monto or 0) > dh_saldo + 0.01:
                raise HTTPException(
                    status_code=400,
                    detail=f"El monto de deuda histórica (Bs {float(item.monto):.2f}) supera su saldo pendiente (Bs {dh_saldo:.2f}).",
                )
            plan_existente_dh = db.execute(
                text("""
                    SELECT ppe.id
                    FROM sgetecba.plan_pago_items ppi
                    JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
                    WHERE ppi.deuda_historica_id = :dhid AND ppe.eliminado_en IS NULL
                    LIMIT 1
                """),
                {"dhid": dh_id},
            ).scalar()
            if plan_existente_dh:
                raise HTTPException(
                    status_code=409,
                    detail=f"La deuda histórica #{dh_id} ya está incluida en el Plan N° {plan_existente_dh}.",
                )
            if float(item.monto_beca or 0) > 0:
                raise HTTPException(
                    status_code=400,
                    detail="Las becas de la gestión actual no pueden cubrir deudas históricas.",
                )
            deudas_hist_validar[dh_id] = dh_saldo

    plan_id = db.execute(
        text("""
            INSERT INTO sgetecba.planes_pago_estudiante
                (estudiante_id, matriculacion_id, periodo_academico_id, carrera_id, tipo_plan_pago,
                 total_plan, total_inicial, total_colegiatura, anticipo_aplicado,
                 total_pagado, total_beca, saldo, estado, observacion, generado_por_id)
            VALUES
                (:estudiante_id, :matriculacion_id, :periodo_id, :carrera_id, :tipo_plan_pago,
                 :total_plan, :total_inicial, :total_colegiatura, :anticipo,
                 0, :total_beca, :saldo, :estado, :observacion, :generado_por)
            RETURNING id
        """),
        {
            "estudiante_id": payload.estudiante_id,
            "matriculacion_id": payload.matriculacion_id,
            "periodo_id": periodo_id_final,
            "carrera_id": payload.carrera_id,
            "tipo_plan_pago": tipo_plan_pago_final,
            "total_plan": payload.total_plan,
            "total_inicial": payload.total_inicial,
            "total_colegiatura": payload.total_colegiatura,
            "anticipo": payload.anticipo_aplicado,
            "total_beca": total_beca,
            "saldo": max(0.0, float(payload.total_plan or 0) - total_beca),
            "estado": (
                "CUBIERTO_BECA" if total_beca > 0 and total_beca >= float(payload.total_plan or 0) - 0.005
                else "PARCIAL" if total_beca > 0
                else "PENDIENTE"
            ),
            "observacion": payload.observacion,
            "generado_por": current_user["user_id"],
        },
    ).scalar_one()

    for index, item in enumerate(payload.items):
        tipo = item.tipo.strip().upper()
        if tipo not in {"ADMISION", "MATRICULA", "PRACTICA", "GRADUACION", "CUOTA", "OTRO", "OTRO_INGRESO", "ARANCEL", "DEUDA_HISTORICA"}:
            raise HTTPException(status_code=400, detail=f"Tipo de ítem no válido: {item.tipo}.")
        db.execute(
            text("""
                INSERT INTO sgetecba.plan_pago_items
                    (plan_id, tipo, nro_cuota, descripcion, observacion, fecha_vencimiento,
                     monto, monto_beca, beca_id, deuda_historica_id, monto_pagado, estado, orden)
                VALUES
                    (:plan_id, :tipo, :nro_cuota, :descripcion, :observacion, :fecha,
                     :monto, :monto_beca, :beca_id, :deuda_historica_id, 0, :estado, :orden)
            """),
            {
                "plan_id": plan_id,
                "tipo": tipo,
                "nro_cuota": item.nro_cuota,
                "descripcion": item.descripcion,
                "observacion": item.observacion,
                "fecha": item.fecha_vencimiento,
                "monto": item.monto,
                "monto_beca": float(item.monto_beca or 0),
                "beca_id": payload.beca_id if float(item.monto_beca or 0) > 0 else None,
                "deuda_historica_id": int(item.deuda_historica_id) if item.deuda_historica_id else None,
                "estado": (
                    "PAGADO" if item.monto <= 0
                    else "CUBIERTO_BECA" if float(item.monto_beca or 0) >= item.monto - 0.005
                    else "PENDIENTE"
                ),
                "orden": item.orden or index,
            },
        )

    if total_beca > 0 and beca:
        documento = payload.beca_documento_url or beca["documento_url"]
        if payload.beca_documento_url:
            db.execute(
                text("""
                    UPDATE sgetecba.becas_estudiante
                    SET documento_url = :documento_url,
                        documento_pendiente = false,
                        version = version + 1,
                        observacion = COALESCE(:observacion, observacion),
                        actualizado_en = now()
                    WHERE id = :id
                """),
                {
                    "documento_url": payload.beca_documento_url,
                    "observacion": payload.beca_observacion,
                    "id": payload.beca_id,
                },
            )
        elif payload.beca_observacion:
            db.execute(
                text("""
                    UPDATE sgetecba.becas_estudiante
                    SET observacion = :observacion, actualizado_en = now()
                    WHERE id = :id
                """),
                {"observacion": payload.beca_observacion, "id": payload.beca_id},
            )

        db.execute(
            text("""
                INSERT INTO sgetecba.beca_aplicaciones
                    (plan_id, beca_id, documento_url, observacion, detalle, creado_por_id)
                VALUES
                    (:plan_id, :beca_id, :documento_url, :observacion, CAST(:detalle AS jsonb), :creado_por)
            """),
            {
                "plan_id": plan_id,
                "beca_id": payload.beca_id,
                "documento_url": documento,
                "observacion": payload.beca_observacion,
                "detalle": json.dumps(
                    [
                        {
                            "item_id": None,
                            "descripcion": item.descripcion,
                            "monto": float(item.monto or 0),
                            "monto_beca": float(item.monto_beca or 0),
                        }
                        for item in payload.items
                    ],
                    ensure_ascii=False,
                ),
                "creado_por": current_user["user_id"],
            },
        )

    db.commit()
    return _plan_detail(db, plan_id) or {}


@router.get("/planes")
def listar_planes_pago(
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> list[dict]:
    _ensure_planes_pago_schema(db)
    where = ["p.eliminado_en IS NULL"]
    params: dict[str, Any] = {}
    if search and search.strip():
        term = f"%{search.strip()}%"
        where.append("""(
            LOWER(e.nombre_completo) LIKE LOWER(:term)
            OR COALESCE(e.cedula_identidad, '') LIKE :term
            OR LOWER(COALESCE(e.codigo_estudiante, '')) LIKE LOWER(:term)
        )""")
        params["term"] = term
    rows = db.execute(
        text(f"""
            SELECT
                p.id, p.estudiante_id, p.matriculacion_id, p.tipo_plan_pago, p.total_plan,
                p.total_pagado, p.total_beca, p.total_descuento, p.saldo, p.estado, p.fecha_generacion,
                e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                e.activo AS estudiante_activo,
                COALESCE(ee.codigo, 'ACTIVO') AS estado_estudiante_codigo,
                COALESCE(ee.nombre, 'Activo') AS estado_estudiante_nombre,
                c.nombre AS carrera_nombre,
                ma_c.codigo AS carrera_modalidad_codigo,
                pa.nombre AS periodo_nombre,
                COUNT(i.id) AS total_items,
                COUNT(i.id) FILTER (WHERE i.estado = 'PENDIENTE' OR i.estado = 'PARCIAL') AS items_pendientes
            FROM sgetecba.planes_pago_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = p.carrera_id
            LEFT JOIN sgetecba.modalidades_academicas ma_c ON ma_c.id = c.modalidad_academica_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = p.periodo_academico_id
            LEFT JOIN sgetecba.plan_pago_items i ON i.plan_id = p.id
            WHERE {' AND '.join(where)}
            GROUP BY p.id, e.id, ee.codigo, ee.nombre, c.nombre, ma_c.codigo, pa.nombre
            ORDER BY p.fecha_generacion DESC, p.id DESC
        """),
        params,
    ).mappings().all()
    return [
        {
            **dict(r),
            "tipo_plan_pago": (
                _normalizar_tipo_plan_pago(r.get("tipo_plan_pago"))
                or _normalizar_tipo_plan_pago(r.get("carrera_modalidad_codigo"))
            ),
            "total_plan": float(r["total_plan"] or 0),
            "total_pagado": float(r["total_pagado"] or 0),
            "total_beca": float(r["total_beca"] or 0),
            "total_descuento": float(r["total_descuento"] or 0),
            "saldo": float(r["saldo"] or 0),
        }
        for r in rows
    ]


@router.get("/planes/{plan_id}")
def obtener_plan_pago(
    plan_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    plan = _plan_detail(db, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")
    return plan


@router.post("/planes/{plan_id}/pagos")
def pagar_items_plan(
    plan_id: int,
    payload: PagoPlanItemsPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    plan = db.execute(
        text("""
            SELECT p.id, p.estudiante_id, p.matriculacion_id, p.total_plan, p.total_beca,
                   e.activo AS estudiante_activo,
                   COALESCE(ee.codigo, 'ACTIVO') AS estado_estudiante_codigo,
                   COALESCE(ee.nombre, 'Activo') AS estado_estudiante_nombre
            FROM sgetecba.planes_pago_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            WHERE p.id = :id AND p.eliminado_en IS NULL
        """),
        {"id": plan_id},
    ).mappings().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    # Validar si el estudiante está en estado de abandono / inactivo / retirado
    est_codigo = (plan.get("estado_estudiante_codigo") or "").upper()
    est_activo = plan.get("estudiante_activo")
    if est_activo is False or est_codigo in ("ABANDONO", "RETIRADO", "INACTIVO", "SUSPENDIDO"):
        nom_estado = plan.get("estado_estudiante_nombre") or est_codigo
        raise HTTPException(
            status_code=400,
            detail=f"Cobro no permitido: El estudiante se encuentra dado de baja (Estado: {nom_estado}). No cuenta con servicio académico activo.",
        )

    # Validar jornada de caja para cajeros
    _require_turno_si_es_cajero(db, current_user)

    pct = float(payload.descuento_pct or 0)
    if pct < 0 or pct > 100:
        raise HTTPException(status_code=400, detail="El porcentaje de descuento debe estar entre 0 y 100.")
    observacion = (payload.observacion or "").strip()
    if pct > 0 and not observacion:
        raise HTTPException(status_code=400, detail="Ingresá el motivo u observación del descuento.")

    montos = {int(p.item_id): float(p.monto) for p in payload.items}
    item_ids = list(montos.keys())
    items = db.execute(
        text("""
            SELECT id, tipo, descripcion, monto, monto_pagado, monto_beca, monto_descuento, deuda_historica_id
            FROM sgetecba.plan_pago_items
            WHERE plan_id = :pid AND id = ANY(:ids)
            ORDER BY orden, id
        """),
        {"pid": plan_id, "ids": item_ids},
    ).mappings().all()
    if len(items) != len(item_ids):
        raise HTTPException(status_code=400, detail="Uno o más ítems no pertenecen al plan.")

    pendientes: dict[int, float] = {}
    for item in items:
        restante = (
            float(item["monto"] or 0)
            - float(item["monto_beca"] or 0)
            - float(item["monto_pagado"] or 0)
            - float(item["monto_descuento"] or 0)
        )
        if restante > 0.005:
            pendientes[int(item["id"])] = round(restante, 2)

    if pct > 0:
        # El descuento se aplica sobre las cuotas/ítems seleccionados en el cobro
        # (puede ser una sola cuota, varias o todas las pendientes del plan).
        subtotal = round(sum(pendientes.values()), 2)
        monto_descuento_total = round(subtotal * pct / 100.0, 2)
        if monto_descuento_total > subtotal + 0.005:
            raise HTTPException(status_code=400, detail="El descuento no puede superar el total pendiente.")
        shares: dict[int, float] = {}
        acumulado = 0.0
        ids_pendientes = sorted(pendientes.keys())
        for idx, iid in enumerate(ids_pendientes):
            if idx == len(ids_pendientes) - 1:
                share = round(monto_descuento_total - acumulado, 2)
            else:
                share = round(pendientes[iid] / subtotal * monto_descuento_total, 2) if subtotal > 0 else 0.0
            share = max(0.0, min(share, pendientes[iid]))
            shares[iid] = share
            acumulado += share
        diferencia = round(monto_descuento_total - sum(shares.values()), 2)
        if abs(diferencia) >= 0.005:
            for iid in reversed(ids_pendientes):
                disponible = round(pendientes[iid] - shares[iid], 2)
                if diferencia > 0 and disponible > 0:
                    ajuste = min(diferencia, disponible)
                    shares[iid] = round(shares[iid] + ajuste, 2)
                    diferencia = round(diferencia - ajuste, 2)
                elif diferencia < 0 and shares[iid] > 0:
                    ajuste = min(-diferencia, shares[iid])
                    shares[iid] = round(shares[iid] - ajuste, 2)
                    diferencia = round(diferencia + ajuste, 2)
                if abs(diferencia) < 0.005:
                    break
        for iid in ids_pendientes:
            montos[iid] = round(max(0.0, pendientes[iid] - shares[iid]), 2)
    else:
        monto_descuento_total = 0.0
        subtotal = round(sum(pendientes.values()), 2)
        shares = {iid: 0.0 for iid in item_ids}
        for iid in item_ids:
            if montos[iid] <= 0:
                raise HTTPException(status_code=400, detail="El monto a pagar debe ser mayor a 0 para cada cuota seleccionada.")

    grupo = f"REC-{date.today():%Y%m%d}-{plan_id:06d}-{uuid.uuid4().hex[:4].upper()}"
    pagos = []
    descuento_detalle = []
    turno_caja_id = _obtener_turno_caja_activo(db, current_user["user_id"])
    for index, item in enumerate(items, start=1):
        iid = int(item["id"])
        restante = (
            float(item["monto"] or 0)
            - float(item["monto_beca"] or 0)
            - float(item["monto_pagado"] or 0)
            - float(item["monto_descuento"] or 0)
        )
        monto_pagar = float(montos[iid])
        descuento_item = float(shares.get(iid, 0.0))
        if restante <= 0:
            raise HTTPException(status_code=400, detail=f"El concepto '{item['descripcion']}' ya está cubierto o pagado.")
        if descuento_item < -0.005 or descuento_item > restante + 0.005:
            raise HTTPException(status_code=400, detail=f"El descuento de '{item['descripcion']}' no puede superar su saldo pendiente.")
        if monto_pagar < -0.005 or monto_pagar + descuento_item > restante + 0.005:
            raise HTTPException(
                status_code=400,
                detail=f"El monto para '{item['descripcion']}' supera el saldo pendiente (Bs {restante:.2f}).",
            )
        if monto_pagar > 0:
            pago_id = db.execute(text("SELECT nextval('sgetecba.pagos_estudiante_id_seq')")).scalar_one()
            numero = f"{grupo}-{index}"
            db.execute(
                text("""
                    INSERT INTO sgetecba.pagos_estudiante
                        (id, estudiante_id, matriculacion_id, plan_item_id, turno_caja_id, grupo_comprobante,
                         concepto, descripcion, monto, descuento_aplicado, metodo_pago, numero_recibo,
                         fecha_pago, estado, observacion, total_plan, registrado_por_id)
                    VALUES
                        (:id, :estudiante_id, :matriculacion_id, :plan_item_id, :turno_caja_id, :grupo,
                         :concepto, :descripcion, :monto, :descuento, :metodo, :numero,
                         :fecha, 'REGISTRADO', :observacion, :total_plan, :registrado_por)
                """),
                {
                    "id": pago_id,
                    "estudiante_id": plan["estudiante_id"],
                    "matriculacion_id": plan["matriculacion_id"],
                    "plan_item_id": iid,
                    "turno_caja_id": turno_caja_id,
                    "grupo": grupo,
                    "concepto": item["tipo"],
                    "descripcion": item["descripcion"],
                    "monto": monto_pagar,
                    "descuento": descuento_item,
                    "metodo": payload.metodo_pago.strip().upper(),
                    "numero": numero,
                    "fecha": date.today(),
                    "observacion": observacion or payload.observacion,
                    "total_plan": plan["total_plan"],
                    "registrado_por": current_user["user_id"],
                },
            )
            pagos.append({
                "item_id": iid,
                "concepto": item["tipo"],
                "descripcion": item["descripcion"],
                "monto": monto_pagar,
                "descuento_aplicado": descuento_item,
                "numero_recibo": numero,
            })
        db.execute(
            text("""
                UPDATE sgetecba.plan_pago_items
                SET monto_pagado = monto_pagado + :monto,
                    monto_descuento = monto_descuento + :descuento,
                    estado = CASE
                        WHEN monto_beca >= monto - 0.005 THEN 'CUBIERTO_BECA'
                        WHEN monto_pagado + :monto + monto_beca + monto_descuento + :descuento >= monto - 0.005 THEN 'PAGADO'
                        WHEN monto_pagado + :monto + monto_beca + monto_descuento + :descuento > 0 THEN 'PARCIAL'
                        ELSE 'PENDIENTE'
                    END,
                    actualizado_en = now()
                WHERE id = :id
            """),
            {"monto": monto_pagar, "descuento": descuento_item, "id": iid},
        )
        if descuento_item > 0:
            descuento_detalle.append({
                "item_id": iid,
                "descripcion": item["descripcion"],
                "monto_pendiente": restante,
                "descuento": descuento_item,
                "monto_pagado": monto_pagar,
            })

    descuento_id = None
    if pct > 0 and monto_descuento_total > 0:
        descuento_id = db.execute(
            text("""
                INSERT INTO sgetecba.descuentos_plan
                    (plan_id, grupo_comprobante, tipo, porcentaje, subtotal, monto_descuento,
                     total_pagado, motivo, documento_url, detalle, aplicado_por_id)
                VALUES
                    (:plan_id, :grupo, 'PCT', :pct, :subtotal, :descuento,
                     :pagado, :motivo, :documento_url, CAST(:detalle AS jsonb), :uid)
                RETURNING id
            """),
            {
                "plan_id": plan_id,
                "grupo": grupo,
                "pct": pct,
                "subtotal": subtotal,
                "descuento": monto_descuento_total,
                "pagado": round(sum(p["monto"] for p in pagos), 2),
                "motivo": observacion or None,
                "documento_url": payload.descuento_documento_url,
                "detalle": json.dumps(descuento_detalle),
                "uid": current_user["user_id"],
            },
        ).scalar_one()

    total_pagado = float(
        db.execute(
            text("SELECT COALESCE(SUM(monto_pagado), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
            {"id": plan_id},
        ).scalar() or 0
    )
    total_beca = float(
        db.execute(
            text("SELECT COALESCE(SUM(monto_beca), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
            {"id": plan_id},
        ).scalar() or 0
    )
    total_descuento = float(
        db.execute(
            text("SELECT COALESCE(SUM(monto_descuento), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
            {"id": plan_id},
        ).scalar() or 0
    )
    saldo = max(0.0, float(plan["total_plan"] or 0) - total_beca - total_pagado - total_descuento)
    if saldo <= 0.005:
        if total_pagado <= 0.005 and total_descuento <= 0.005 and total_beca > 0:
            estado = "CUBIERTO_BECA"
        else:
            estado = "PAGADO"
    elif total_pagado > 0 or total_beca > 0 or total_descuento > 0:
        estado = "PARCIAL"
    else:
        estado = "PENDIENTE"
    db.execute(
        text("""
            UPDATE sgetecba.planes_pago_estudiante
            SET total_pagado = :pagado, total_beca = :beca, total_descuento = :descuento,
                saldo = :saldo, estado = :estado, actualizado_en = now()
            WHERE id = :id
        """),
        {
            "pagado": total_pagado,
            "beca": total_beca,
            "descuento": total_descuento,
            "saldo": saldo,
            "estado": estado,
            "id": plan_id,
        },
    )
    if plan["matriculacion_id"]:
        estado_pago_id = db.execute(
            text("SELECT id FROM sgetecba.estados_pago WHERE codigo = :codigo LIMIT 1"),
            {"codigo": "PAGADO" if estado in {"PAGADO", "CUBIERTO_BECA"} else "PARCIAL"},
        ).scalar()
        if estado_pago_id:
            db.execute(
                text("""
                    UPDATE sgetecba.matriculaciones
                    SET estado_pago_id = :estado_id, actualizado_en = now()
                    WHERE id = :id
                """),
                {"estado_id": estado_pago_id, "id": plan["matriculacion_id"]},
            )
    dh_ids_pagadas = [int(it["deuda_historica_id"]) for it in items if it.get("deuda_historica_id")]
    if dh_ids_pagadas:
        _sync_deudas_historicas(db, dh_ids_pagadas)
    db.commit()
    return {
        "ok": True,
        "grupo_comprobante": grupo,
        "pagos": pagos,
        "total_pagado": total_pagado,
        "total_beca": total_beca,
        "total_descuento": total_descuento,
        "saldo": saldo,
        "estado": estado,
        "metodo_pago": payload.metodo_pago.strip().upper(),
        "fecha_pago": date.today().isoformat(),
        "registrado_por": _nombre_usuario(db, current_user.get("user_id")),
        "observacion": payload.observacion,
        "descuento_id": descuento_id,
        "descuento_pct": pct,
        "descuento_monto": monto_descuento_total,
        "descuento_motivo": observacion if pct > 0 else None,
        "descuento_documento_url": payload.descuento_documento_url,
        "plan": _plan_detail(db, plan_id),
    }


@router.post("/planes/{plan_id}/descuento/documento")
def subir_documento_descuento_plan(
    plan_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Adjunta la carta o autorización del descuento (opcional)."""
    plan = db.execute(
        text("SELECT id FROM sgetecba.planes_pago_estudiante WHERE id = :id AND eliminado_en IS NULL"),
        {"id": plan_id},
    ).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    from pathlib import Path

    content_type = (file.content_type or "").lower()
    if "jpeg" in content_type or "jpg" in content_type:
        ext = ".jpg"
    elif "png" in content_type:
        ext = ".png"
    elif "webp" in content_type:
        ext = ".webp"
    elif "pdf" in content_type:
        ext = ".pdf"
    else:
        raise HTTPException(
            status_code=400,
            detail="La autorización debe ser una imagen (JPG, PNG, WEBP) o un PDF.",
        )

    content = file.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo de autorización está vacío.")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La autorización no puede superar los 10 MB.")

    upload_dir = Path("uploads") / "descuentos" / str(plan_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"autorizacion_{datetime.now():%Y%m%d%H%M%S%f}{ext}"
    (upload_dir / file_name).write_bytes(content)
    return {"url": f"/uploads/descuentos/{plan_id}/{file_name}"}


# ---------------------------------------------------------------------------
# OTROS INGRESOS / ARANCELES / CARGOS EXTRA
# ---------------------------------------------------------------------------

@router.get("/conceptos-otros-ingresos", response_model=List[ConceptoOtroIngresoRead])
def listar_conceptos_otros_ingresos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> list[dict]:
    """Lista todos los conceptos de cobro adicionales (Otros Ingresos) disponibles."""
    rows = db.execute(text("""
        SELECT id, codigo, nombre, monto_default, carreras_aplicables, descripcion, activo
        FROM sgetecba.conceptos_otros_ingresos
        WHERE activo = true
        ORDER BY id ASC
    """)).mappings().all()
    return [
        {
            **dict(r),
            "monto_default": float(r["monto_default"] or 0),
        }
        for r in rows
    ]


@router.post("/conceptos-otros-ingresos", status_code=status.HTTP_201_CREATED)
def crear_concepto_otro_ingreso(
    payload: ConceptoOtroIngresoCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Registra un nuevo concepto de cobro adicional en el catálogo institucional."""
    cod = payload.codigo.strip().upper().replace(" ", "_")
    existente = db.execute(
        text("SELECT id FROM sgetecba.conceptos_otros_ingresos WHERE codigo = :cod"),
        {"cod": cod}
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail=f"Ya existe un concepto con el código '{cod}'.")

    nuevo_id = db.execute(
        text("""
            INSERT INTO sgetecba.conceptos_otros_ingresos
                (codigo, nombre, monto_default, carreras_aplicables, descripcion, activo)
            VALUES
                (:codigo, :nombre, :monto, :carreras, :descripcion, true)
            RETURNING id
        """),
        {
            "codigo": cod,
            "nombre": payload.nombre.strip().upper(),
            "monto": payload.monto_default,
            "carreras": payload.carreras_aplicables or "Todas las carreras",
            "descripcion": payload.descripcion,
        }
    ).scalar_one()
    db.commit()
    return {"ok": True, "id": nuevo_id, "mensaje": "Concepto de Otro Ingreso creado exitosamente."}


@router.post("/planes/{plan_id}/agregar-cargo", status_code=status.HTTP_201_CREATED)
def agregar_cargo_a_plan(
    plan_id: int,
    payload: AgregarCargoPlanPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """
    Agrega un nuevo cargo (ej. Kardex, Certificado, 2da/3ra Instancia) a las cuotas y cargos del estudiante.
    Permite opcionalmente cobrar de inmediato (total o parcial).
    """
    plan = db.execute(
        text("""
            SELECT id, estudiante_id, matriculacion_id, total_plan, total_pagado, total_beca, saldo
            FROM sgetecba.planes_pago_estudiante
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": plan_id},
    ).mappings().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    # Validar jornada de caja para cajeros
    _require_turno_si_es_cajero(db, current_user)

    max_orden = db.execute(
        text("SELECT COALESCE(MAX(orden), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
        {"pid": plan_id}
    ).scalar() or 0
    next_orden = int(max_orden) + 1

    tipo = (payload.tipo or "OTRO_INGRESO").strip().upper()
    descripcion = payload.descripcion.strip().upper()
    monto_cargo = float(payload.monto)

    item_id = db.execute(
        text("""
            INSERT INTO sgetecba.plan_pago_items
                (plan_id, tipo, descripcion, monto, monto_pagado, monto_beca, estado, orden, observacion, creado_en, actualizado_en)
            VALUES
                (:plan_id, :tipo, :descripcion, :monto, 0, 0, 'PENDIENTE', :orden, :observacion, now(), now())
            RETURNING id
        """),
        {
            "plan_id": plan_id,
            "tipo": tipo,
            "descripcion": descripcion,
            "monto": monto_cargo,
            "orden": next_orden,
            "observacion": payload.observacion,
        }
    ).scalar_one()

    tot_plan = float(db.execute(
        text("SELECT COALESCE(SUM(monto), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
        {"pid": plan_id}
    ).scalar() or 0)
    tot_pagado = float(db.execute(
        text("SELECT COALESCE(SUM(monto_pagado), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
        {"pid": plan_id}
    ).scalar() or 0)
    tot_beca = float(db.execute(
        text("SELECT COALESCE(SUM(monto_beca), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
        {"pid": plan_id}
    ).scalar() or 0)
    tot_descuento = float(db.execute(
        text("SELECT COALESCE(SUM(monto_descuento), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
        {"pid": plan_id}
    ).scalar() or 0)

    saldo = max(0.0, tot_plan - tot_beca - tot_pagado - tot_descuento)
    estado_plan = "PAGADO" if saldo <= 0.005 else ("PARCIAL" if tot_pagado > 0 or tot_beca > 0 or tot_descuento > 0 else "PENDIENTE")

    db.execute(
        text("""
            UPDATE sgetecba.planes_pago_estudiante
            SET total_plan = :tot_plan, total_pagado = :tot_pagado, total_beca = :tot_beca,
                total_descuento = :tot_descuento, saldo = :saldo, estado = :estado, actualizado_en = now()
            WHERE id = :pid
        """),
        {
            "tot_plan": tot_plan,
            "tot_pagado": tot_pagado,
            "tot_beca": tot_beca,
            "tot_descuento": tot_descuento,
            "saldo": saldo,
            "estado": estado_plan,
            "pid": plan_id
        }
    )

    resultado_pago = None

    # Cobro inmediato opcional
    if payload.cobrar_inmediato and payload.monto_a_cobrar and payload.monto_a_cobrar > 0:
        turno_caja_id = _obtener_turno_caja_activo(db, current_user["user_id"])
        monto_pagar = min(float(payload.monto_a_cobrar), monto_cargo)
        grupo = f"REC-{date.today():%Y%m%d}-{plan_id:06d}-{uuid.uuid4().hex[:4].upper()}"
        numero = f"{grupo}-1"
        pago_id = db.execute(text("SELECT nextval('sgetecba.pagos_estudiante_id_seq')")).scalar_one()

        db.execute(
            text("""
                INSERT INTO sgetecba.pagos_estudiante
                    (id, estudiante_id, matriculacion_id, plan_item_id, turno_caja_id, grupo_comprobante,
                     concepto, descripcion, monto, metodo_pago, numero_recibo,
                     fecha_pago, estado, observacion, total_plan, registrado_por_id)
                VALUES
                    (:id, :estudiante_id, :matriculacion_id, :plan_item_id, :turno_caja_id, :grupo,
                     :concepto, :descripcion, :monto, :metodo, :numero,
                     :fecha, 'REGISTRADO', :observacion, :total_plan, :registrado_por)
            """),
            {
                "id": pago_id,
                "estudiante_id": plan["estudiante_id"],
                "matriculacion_id": plan["matriculacion_id"],
                "plan_item_id": item_id,
                "turno_caja_id": turno_caja_id,
                "grupo": grupo,
                "concepto": tipo,
                "descripcion": descripcion,
                "monto": monto_pagar,
                "metodo": (payload.metodo_pago or "EFECTIVO").strip().upper(),
                "numero": numero,
                "fecha": date.today(),
                "observacion": payload.observacion or f"Cobro de {descripcion}",
                "total_plan": tot_plan,
                "registrado_por": current_user["user_id"],
            }
        )

        estado_item = "PAGADO" if monto_pagar >= monto_cargo - 0.005 else "PARCIAL"
        db.execute(
            text("""
                UPDATE sgetecba.plan_pago_items
                SET monto_pagado = :pagado, estado = :estado, actualizado_en = now()
                WHERE id = :id
            """),
            {"pagado": monto_pagar, "estado": estado_item, "id": item_id}
        )

        tot_pagado += monto_pagar
        saldo = max(0.0, tot_plan - tot_beca - tot_pagado - tot_descuento)
        estado_plan = "PAGADO" if saldo <= 0.005 else "PARCIAL"

        db.execute(
            text("""
                UPDATE sgetecba.planes_pago_estudiante
                SET total_pagado = :tot_pagado, total_descuento = :tot_descuento,
                    saldo = :saldo, estado = :estado, actualizado_en = now()
                WHERE id = :pid
            """),
            {
                "tot_pagado": tot_pagado,
                "tot_descuento": tot_descuento,
                "saldo": saldo,
                "estado": estado_plan,
                "pid": plan_id,
            }
        )

        resultado_pago = {
            "pago_id": pago_id,
            "numero_recibo": numero,
            "grupo_comprobante": grupo,
            "monto_pagado": monto_pagar,
            "saldo_pendiente": max(0.0, monto_cargo - monto_pagar),
        }

    db.commit()

    return {
        "ok": True,
        "item_id": item_id,
        "descripcion": descripcion,
        "monto": monto_cargo,
        "total_plan": tot_plan,
        "total_pagado": tot_pagado,
        "saldo": saldo,
        "pago": resultado_pago,
        "mensaje": f"Se agregó '{descripcion}' al estado de cuenta con éxito."
    }


@router.post("/estudiantes/{estudiante_id}/obtener-o-crear-plan")
def obtener_o_crear_plan_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Busca el plan activo del estudiante o crea uno base si aún no tenía para permitir registrar cargos."""
    plan = db.execute(
        text("SELECT id FROM sgetecba.planes_pago_estudiante WHERE estudiante_id = :eid AND eliminado_en IS NULL ORDER BY id DESC LIMIT 1"),
        {"eid": estudiante_id}
    ).mappings().first()
    if plan:
        return {"plan_id": plan["id"], "creado": False}

    _require_turno_si_es_cajero(db, current_user)

    mat = db.execute(
        text("""
            SELECT m.id AS matriculacion_id, m.carrera_id, m.periodo_academico_id
            FROM sgetecba.matriculaciones m
            WHERE m.estudiante_id = :eid AND m.eliminado_en IS NULL
            ORDER BY m.id DESC LIMIT 1
        """),
        {"eid": estudiante_id}
    ).mappings().first()

    plan_id = db.execute(
        text("""
            INSERT INTO sgetecba.planes_pago_estudiante
                (estudiante_id, matriculacion_id, periodo_academico_id, carrera_id,
                 total_plan, total_inicial, total_colegiatura, anticipo_aplicado,
                 total_pagado, total_beca, saldo, estado, observacion, generado_por_id)
            VALUES
                (:eid, :mat_id, :per_id, :car_id, 0, 0, 0, 0, 0, 0, 0, 'PENDIENTE',
                 'Plan creado automáticamente para Otros Ingresos / Cobros', :gen_id)
            RETURNING id
        """),
        {
            "eid": estudiante_id,
            "mat_id": mat["matriculacion_id"] if mat else None,
            "per_id": mat["periodo_academico_id"] if mat else None,
            "car_id": mat["carrera_id"] if mat else None,
            "gen_id": current_user["user_id"],
        }
    ).scalar_one()
    db.commit()
    return {"plan_id": plan_id, "creado": True}


@router.get("/planes/{plan_id}/pagos")
def historial_pagos_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> list[dict]:
    return _historial_movimientos_plan(db, plan_id)


@router.delete("/estudiantes/{estudiante_id}/pagos-anticipos")
def eliminar_pagos_anticipos_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Elimina todos los pagos previos / anticipos de un estudiante para evitar que alteren el plan de pagos."""
    _require_turno_si_es_cajero(db, current_user)
    # 1. Soft-delete all active payments for this student
    updated = db.execute(
        text("""
            UPDATE sgetecba.pagos_estudiante
            SET eliminado_en = now()
            WHERE estudiante_id = :eid AND eliminado_en IS NULL
            RETURNING id
        """),
        {"eid": estudiante_id},
    ).fetchall()

    # 2. Reset any plans of this student to clean state
    planes = db.execute(
        text("""
            SELECT id, total_plan, total_beca, total_descuento FROM sgetecba.planes_pago_estudiante
            WHERE estudiante_id = :eid AND eliminado_en IS NULL
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    for p in planes:
        db.execute(
            text("""
                UPDATE sgetecba.plan_pago_items
                SET monto_pagado = 0,
                    estado = CASE
                        WHEN monto_beca >= monto - monto_descuento - 0.005 THEN 'CUBIERTO_BECA'
                        WHEN monto_descuento >= monto - 0.005 THEN 'PAGADO'
                        WHEN monto_beca > 0 OR monto_descuento > 0 THEN 'PARCIAL'
                        ELSE 'PENDIENTE'
                    END,
                    actualizado_en = now()
                WHERE plan_id = :pid
            """),
            {"pid": p["id"]},
        )
        saldo_plan = max(0.0, float(p["total_plan"] or 0) - float(p["total_beca"] or 0) - float(p["total_descuento"] or 0))
        if saldo_plan <= 0.005:
            estado_plan = "PAGADO" if float(p["total_descuento"] or 0) > 0 else "CUBIERTO_BECA"
        elif float(p["total_beca"] or 0) > 0 or float(p["total_descuento"] or 0) > 0:
            estado_plan = "PARCIAL"
        else:
            estado_plan = "PENDIENTE"
        db.execute(
            text("""
                UPDATE sgetecba.planes_pago_estudiante
                SET anticipo_aplicado = 0, total_pagado = 0, saldo = :saldo, estado = :estado,
                    actualizado_en = now()
                WHERE id = :pid
            """),
            {"saldo": saldo_plan, "estado": estado_plan, "pid": p["id"]},
        )

    # 3. Reset matriculacion estado_pago if applicable
    db.execute(
        text("""
            UPDATE sgetecba.matriculaciones
            SET estado_pago_id = (SELECT id FROM sgetecba.estados_pago WHERE codigo = 'PENDIENTE' LIMIT 1),
                actualizado_en = now()
            WHERE estudiante_id = :eid AND eliminado_en IS NULL
        """),
        {"eid": estudiante_id},
    )

    dh_ids_hist = [
        int(r)
        for r in db.execute(
            text("""
                SELECT DISTINCT ppi.deuda_historica_id
                FROM sgetecba.plan_pago_items ppi
                JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
                WHERE ppe.estudiante_id = :eid
                  AND ppe.eliminado_en IS NULL
                  AND ppi.deuda_historica_id IS NOT NULL
            """),
            {"eid": estudiante_id},
        ).scalars().all()
    ]
    if dh_ids_hist:
        _sync_deudas_historicas(db, dh_ids_hist)

    db.commit()
    return {
        "ok": True,
        "mensaje": f"Se eliminaron {len(updated)} pago(s)/anticipo(s) del estudiante.",
        "eliminados": len(updated),
    }


@router.delete("/planes/{plan_id}/anticipo")
def eliminar_anticipo_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Elimina el anticipo aplicado a un plan de pagos y restablece el saldo limpio."""
    _require_turno_si_es_cajero(db, current_user)
    plan = db.execute(
        text("""
            SELECT id, estudiante_id, anticipo_aplicado, total_plan, total_pagado, total_beca
            FROM sgetecba.planes_pago_estudiante
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": plan_id},
    ).mappings().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    anticipo = float(plan["anticipo_aplicado"] or 0)

    # Soft-delete unlinked anticipos for this student
    db.execute(
        text("""
            UPDATE sgetecba.pagos_estudiante
            SET eliminado_en = now()
            WHERE estudiante_id = :eid 
              AND plan_item_id IS NULL 
              AND eliminado_en IS NULL
        """),
        {"eid": plan["estudiante_id"]},
    )

    # Recalculate plan totals from remaining items
    total_pagado = db.execute(
        text("SELECT COALESCE(SUM(monto_pagado), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
        {"id": plan_id},
    ).scalar() or 0
    total_pagado = float(total_pagado)
    total_beca = db.execute(
        text("SELECT COALESCE(SUM(monto_beca), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
        {"id": plan_id},
    ).scalar() or 0
    total_descuento = db.execute(
        text("SELECT COALESCE(SUM(monto_descuento), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :id"),
        {"id": plan_id},
    ).scalar() or 0
    total_beca = float(total_beca)
    total_descuento = float(total_descuento)
    saldo = max(0.0, float(plan["total_plan"] or 0) - total_beca - total_pagado - total_descuento)
    if saldo <= 0.005:
        estado = "PAGADO" if (total_pagado > 0 or total_descuento > 0) else "CUBIERTO_BECA"
    elif total_pagado > 0 or total_beca > 0 or total_descuento > 0:
        estado = "PARCIAL"
    else:
        estado = "PENDIENTE"

    db.execute(
        text("""
            UPDATE sgetecba.planes_pago_estudiante
            SET anticipo_aplicado = 0,
                total_pagado = :pagado,
                total_beca = :beca,
                total_descuento = :descuento,
                saldo = :saldo,
                estado = :estado,
                actualizado_en = now()
            WHERE id = :id
        """),
        {
            "pagado": total_pagado,
            "beca": total_beca,
            "descuento": total_descuento,
            "saldo": saldo,
            "estado": estado,
            "id": plan_id,
        },
    )
    db.commit()
    return {
        "ok": True,
        "mensaje": f"Se eliminó el anticipo aplicado de Bs {anticipo:.2f} y se restableció el plan.",
    }


@router.delete("/pagos/{pago_id}")
def eliminar_pago_individual(
    pago_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Elimina un pago o anticipo específico y recalcula el plan correspondiente si correspondía a un ítem."""
    _require_turno_si_es_cajero(db, current_user)
    pago = db.execute(
        text("""
            SELECT id, estudiante_id, plan_item_id, monto, numero_recibo
            FROM sgetecba.pagos_estudiante
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": pago_id},
    ).mappings().first()
    if not pago:
        raise HTTPException(status_code=404, detail="Pago no encontrado.")

    db.execute(
        text("UPDATE sgetecba.pagos_estudiante SET eliminado_en = now() WHERE id = :id"),
        {"id": pago_id},
    )

    if pago["plan_item_id"]:
        item = db.execute(
            text("SELECT id, plan_id, monto, monto_pagado, monto_beca, monto_descuento, deuda_historica_id FROM sgetecba.plan_pago_items WHERE id = :id"),
            {"id": pago["plan_item_id"]},
        ).mappings().first()
        if item:
            nuevo_pagado = max(0.0, float(item["monto_pagado"] or 0) - float(pago["monto"]))
            monto_item = float(item["monto"] or 0)
            monto_beca = float(item["monto_beca"] or 0)
            monto_descuento = float(item["monto_descuento"] or 0)
            if monto_beca >= monto_item - monto_descuento - 0.005:
                nuevo_estado = "CUBIERTO_BECA"
            elif nuevo_pagado + monto_beca + monto_descuento >= monto_item - 0.005:
                nuevo_estado = "PAGADO"
            elif nuevo_pagado > 0 or monto_beca > 0 or monto_descuento > 0:
                nuevo_estado = "PARCIAL"
            else:
                nuevo_estado = "PENDIENTE"
            db.execute(
                text("""
                    UPDATE sgetecba.plan_pago_items
                    SET monto_pagado = :pagado, estado = :estado, actualizado_en = now()
                    WHERE id = :id
                """),
                {"pagado": nuevo_pagado, "estado": nuevo_estado, "id": item["id"]},
            )
            plan_id = item["plan_id"]
            tot_pagado = db.execute(
                text("SELECT COALESCE(SUM(monto_pagado), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
                {"pid": plan_id},
            ).scalar() or 0
            tot_pagado = float(tot_pagado)
            tot_beca = db.execute(
                text("SELECT COALESCE(SUM(monto_beca), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
                {"pid": plan_id},
            ).scalar() or 0
            tot_beca = float(tot_beca)
            tot_descuento = db.execute(
                text("SELECT COALESCE(SUM(monto_descuento), 0) FROM sgetecba.plan_pago_items WHERE plan_id = :pid"),
                {"pid": plan_id},
            ).scalar() or 0
            tot_descuento = float(tot_descuento)
            plan_row = db.execute(
                text("SELECT total_plan FROM sgetecba.planes_pago_estudiante WHERE id = :pid"),
                {"pid": plan_id},
            ).mappings().first()
            if plan_row:
                tot_plan = float(plan_row["total_plan"] or 0)
                saldo = max(0.0, tot_plan - tot_beca - tot_pagado - tot_descuento)
                if saldo <= 0.005:
                    plan_estado = "PAGADO" if (tot_pagado > 0 or tot_descuento > 0) else "CUBIERTO_BECA"
                elif tot_pagado > 0 or tot_beca > 0 or tot_descuento > 0:
                    plan_estado = "PARCIAL"
                else:
                    plan_estado = "PENDIENTE"
                db.execute(
                    text("""
                        UPDATE sgetecba.planes_pago_estudiante
                        SET total_pagado = :pagado, total_beca = :beca, total_descuento = :descuento,
                            saldo = :saldo, estado = :estado, actualizado_en = now()
                        WHERE id = :pid
                    """),
                    {
                        "pagado": tot_pagado,
                        "beca": tot_beca,
                        "descuento": tot_descuento,
                        "saldo": saldo,
                        "estado": plan_estado,
                        "pid": plan_id,
                    },
                )
            if item.get("deuda_historica_id"):
                _sync_deudas_historicas(db, [int(item["deuda_historica_id"])])

    db.commit()
    return {"ok": True, "mensaje": f"Pago {pago['numero_recibo']} eliminado correctamente."}


@router.delete("/planes/{plan_id}")
def eliminar_plan_pago(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Elimina completamente un plan de pagos y sus pagos asociados."""
    _require_turno_si_es_cajero(db, current_user)
    plan = db.execute(
        text("SELECT id, estudiante_id FROM sgetecba.planes_pago_estudiante WHERE id = :id AND eliminado_en IS NULL"),
        {"id": plan_id},
    ).mappings().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    dh_ids_plan = [
        int(r)
        for r in db.execute(
            text("""
                SELECT DISTINCT deuda_historica_id
                FROM sgetecba.plan_pago_items
                WHERE plan_id = :id AND deuda_historica_id IS NOT NULL
            """),
            {"id": plan_id},
        ).scalars().all()
    ]

    # Soft-delete payments linked to items of this plan
    db.execute(
        text("""
            UPDATE sgetecba.pagos_estudiante
            SET eliminado_en = now()
            WHERE plan_item_id IN (SELECT id FROM sgetecba.plan_pago_items WHERE plan_id = :id)
        """),
        {"id": plan_id},
    )

    # Soft delete plan
    db.execute(text("UPDATE sgetecba.planes_pago_estudiante SET eliminado_en = now() WHERE id = :id"), {"id": plan_id})

    if dh_ids_plan:
        _sync_deudas_historicas(db, dh_ids_plan)

    db.commit()
    return {"ok": True, "mensaje": f"Plan #{plan_id} eliminado exitosamente."}


def _url_publica(request: Request, url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    valor = str(url).strip()
    if valor.startswith(("http://", "https://")):
        return valor
    base = str(request.base_url).rstrip("/")
    return f"{base}/{valor.lstrip('/')}"


@router.get("/comprobantes/{grupo_comprobante}/pdf")
def descargar_comprobante_pago(
    request: Request,
    grupo_comprobante: str,
    incluir_descuento: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> Response:
    rows = _pagos_de_grupo(db, grupo_comprobante)
    descuento = None
    if rows:
        plan = _plan_detail(db, int(rows[0]["plan_id"]))
        if not plan:
            raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")
        datos = _datos_pdf_plan(plan, rows)
        datos["grupo_comprobante"] = grupo_comprobante
        datos["fecha_pago"] = _fmt_fecha(rows[0].get("fecha_pago"))
        datos["hora_pago"] = _fmt_hora(rows[0].get("creado_en"))
        if incluir_descuento:
            descuento = _descuento_de_grupo(db, grupo_comprobante)
    else:
        descuento = _descuento_de_grupo(db, grupo_comprobante)
        if not descuento:
            raise HTTPException(status_code=404, detail="Comprobante de pago no encontrado.")
        plan = _plan_detail(db, int(descuento["plan_id"]))
        if not plan:
            raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")
        datos = _datos_pdf_plan(plan, [])
        datos["grupo_comprobante"] = grupo_comprobante
        datos["fecha_pago"] = _fmt_fecha(descuento.get("creado_en"))
        datos["hora_pago"] = _fmt_hora(descuento.get("creado_en"))
        incluir_descuento = True

    if descuento:
        info_descuento = _descuento_info_dict(descuento)
        info_descuento["documento_url"] = _url_publica(request, info_descuento.get("documento_url"))
        datos["descuento_info"] = info_descuento

    from app.services.comprobante_pago_pdf import generar_comprobante_pago_pdf
    contenido = generar_comprobante_pago_pdf(datos)
    suffix = "_con_descuento" if incluir_descuento and datos.get("descuento_info") else ""
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="Comprobante_{grupo_comprobante}{suffix}.pdf"'},
    )


@router.get("/planes/{plan_id}/pagos/pdf")
def descargar_historial_pagos_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> Response:
    plan = _plan_detail(db, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")
    rows = _historial_movimientos_plan(db, plan_id)
    if not rows:
        raise HTTPException(status_code=404, detail="No hay pagos registrados para este plan.")

    datos = _datos_pdf_plan(
        plan,
        rows,
        generado_por=_nombre_usuario(db, current_user.get("user_id")),
    )
    from app.services.comprobante_pago_pdf import generar_reporte_pagos_pdf
    contenido = generar_reporte_pagos_pdf(datos)
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="Historial_Pagos_Plan_{plan_id}.pdf"'},
    )


@router.get("/planes/{plan_id}/pdf")
def descargar_plan_pago_pdf(
    plan_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> Response:
    plan = _plan_detail(db, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de pagos no encontrado.")

    estudiante = db.execute(
        text("""
            SELECT e.*, ee.nombre AS estado_estudiante
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            WHERE e.id = :id
        """),
        {"id": plan["estudiante_id"]},
    ).mappings().first()

    cargo_items = [i for i in plan["items"] if i["tipo"] != "CUOTA"]
    cuotas_items = [i for i in plan["items"] if i["tipo"] == "CUOTA"]

    def cargo_monto(tipo: str) -> float:
        for item in cargo_items:
            if item["tipo"] == tipo:
                return float(item.get("monto") or 0)
        return 0.0

    cargos_pdf = [
        {
            "concepto": item.get("descripcion") or item["tipo"],
            "base": float(item.get("monto") or 0),
            "descuento": 0,
            "monto": float(item.get("monto") or 0),
            "monto_beca": float(item.get("monto_beca") or 0),
            "monto_descuento": float(item.get("monto_descuento") or 0),
            "monto_pagado": float(item.get("monto_pagado") or 0),
            "estado": item.get("estado") or "PENDIENTE",
        }
        for item in cargo_items
    ]

    materias_pdf: list[dict[str, Any]] = []
    if plan.get("matriculacion_id"):
        materias_rows = db.execute(
            text("""
                SELECT
                    a.codigo,
                    a.nombre,
                    na.nombre AS nivel_nombre,
                    t.nombre  AS turno_nombre,
                    g.nombre  AS grupo_nombre
                FROM sgetecba.inscripciones i
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
                JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
                LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
                LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
                LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
                WHERE i.matriculacion_id = :mid AND i.eliminado_en IS NULL
                ORDER BY na.id NULLS LAST, a.nombre
            """),
            {"mid": plan["matriculacion_id"]},
        ).mappings().all()
        materias_pdf = [
            {
                "codigo": r["codigo"],
                "nombre": r["nombre"],
                "nivel": r["nivel_nombre"] or "",
                "turno": r["turno_nombre"] or "",
                "paralelo": r["grupo_nombre"] or "",
            }
            for r in materias_rows
        ]

    tipo_plan_label = _label_tipo_plan_pago(
        plan.get("tipo_plan_pago") or plan.get("carrera_modalidad_codigo")
    )

    plan_pdf = {
        "tipo_plan_pago": tipo_plan_label,
        "cant_materias": len(materias_pdf),
        "total_pensum": len(materias_pdf),
        "condicion": (
            "ENFERMERÍA — TARIFA FIJA"
            if "ENFERMER" in str(plan.get("carrera_nombre") or "").upper()
            else "PLAN REGISTRADO"
        ),
        "cobrar_admision": any(i["tipo"] == "ADMISION" for i in cargo_items),
        "admision_base": cargo_monto("ADMISION"),
        "admision_descuento": 0,
        "admision_neto": cargo_monto("ADMISION"),
        "cobrar_matricula": any(i["tipo"] == "MATRICULA" for i in cargo_items),
        "matricula_base": cargo_monto("MATRICULA"),
        "matricula_descuento": 0,
        "matricula_neto": cargo_monto("MATRICULA"),
        "cobrar_practica": any(i["tipo"] == "PRACTICA" for i in cargo_items),
        "practica_base": cargo_monto("PRACTICA"),
        "practica_descuento": 0,
        "practica_neto": cargo_monto("PRACTICA"),
        "cobrar_graduacion": any(i["tipo"] == "GRADUACION" for i in cargo_items),
        "graduacion_base": cargo_monto("GRADUACION"),
        "graduacion_descuento": 0,
        "graduacion_neto": cargo_monto("GRADUACION"),
        "total_inicial": float(plan["total_inicial"] or 0),
        "total_colegiatura": float(plan["total_colegiatura"] or 0),
        "gran_total": float(plan["total_plan"] or 0),
        "total_pagado": float(plan["total_pagado"] or 0),
        "total_beca": float(plan.get("total_beca") or 0),
        "total_descuento": float(plan.get("total_descuento") or 0),
        "anticipo_aplicado": float(plan["anticipo_aplicado"] or 0),
        "saldo": float(plan["saldo"] or 0),
        "estado": plan.get("estado") or "PENDIENTE",
        "cuota_mensual": 0,
        "observacion": plan.get("observacion"),
    }
    cuotas = []
    for item in cuotas_items:
        fecha = item.get("fecha_vencimiento")
        if hasattr(fecha, "strftime"):
            fecha_txt = fecha.strftime("%d/%m/%Y")
            mes_txt = fecha.strftime("%d/%m/%Y")
        else:
            fecha_txt = str(fecha or "")
            mes_txt = fecha_txt
        monto = float(item.get("monto") or 0)
        pagado = float(item.get("monto_pagado") or 0)
        beca = float(item.get("monto_beca") or 0)
        descuento = float(item.get("monto_descuento") or 0)
        cuotas.append({
            "nro": item.get("nro_cuota") or item["id"],
            "concepto": item.get("descripcion") or "Cuota",
            "fecha_vencimiento": fecha_txt,
            "mes": mes_txt,
            "monto": monto,
            "monto_beca": beca,
            "monto_descuento": descuento,
            "monto_pagado": pagado,
            "saldo": max(0.0, monto - beca - pagado - descuento),
            "estado": item.get("estado") or "PENDIENTE",
        })
    if cuotas:
        plan_pdf["cuota_mensual"] = round(
            sum(float(c["monto"]) for c in cuotas) / len(cuotas), 2
        )

    data = {
        "estudiante": {
            "nombre_completo": plan.get("nombre_completo"),
            "cedula_identidad": plan.get("cedula_identidad"),
            "codigo_estudiante": plan.get("codigo_estudiante"),
            "telefono": (estudiante or {}).get("phone") if estudiante else None,
            "correo": (estudiante or {}).get("correo") if estudiante else None,
        },
        "carrera": {
            "carrera_nombre": plan.get("carrera_nombre"),
            "regimen": tipo_plan_label,
            "tipo_plan_pago": tipo_plan_label,
        },
        "periodo": {"nombre": plan.get("periodo_nombre"), "fecha_inicio": None, "fecha_fin": None},
        "plan": plan_pdf,
        "cargos": cargos_pdf,
        "materias": materias_pdf,
        "cuotas": cuotas,
    }

    from app.services.plan_pago_pdf import generar_plan_pago_pdf
    contenido = generar_plan_pago_pdf(data)
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="Plan_Pago_{plan_id}.pdf"'},
    )


@router.post("/registrar-cobro", response_model=ComprobanteCobroResponse, status_code=status.HTTP_201_CREATED)
def registrar_cobro(
    payload: RegistrarCobroPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> ComprobanteCobroResponse:
    _require_turno_si_es_cajero(db, current_user)
    # 1. Obtener datos del estudiante y carrera
    estudiante = db.execute(
        text("SELECT nombre_completo, cedula_identidad FROM sgetecba.estudiantes WHERE id = :id"),
        {"id": payload.estudiante_id}
    ).mappings().first()

    carrera = db.execute(
        text("SELECT nombre FROM sgetecba.carreras WHERE id = :id"),
        {"id": payload.carrera_id}
    ).mappings().first()

    now = datetime.now()
    numero_recibo = f"REC-{now.strftime('%Y%m%d')}-{payload.estudiante_id:04d}"

    return ComprobanteCobroResponse(
        ok=True,
        numero_comprobante=numero_recibo,
        fecha_emision=now.strftime("%d/%m/%Y %H:%M"),
        estudiante_nombre=estudiante["nombre_completo"] if estudiante else "Estudiante",
        cedula_identidad=estudiante["cedula_identidad"] if estudiante and estudiante["cedula_identidad"] else "S/CI",
        carrera_nombre=carrera["nombre"] if carrera else "Carrera General",
        concepto=payload.concepto,
        metodo_pago=payload.metodo_pago,
        monto_total=payload.monto_total,
        total_materias_cobradas=len(payload.inscripcion_ids),
        mensaje="Cobro registrado exitosamente en caja.",
    )


# ==========================================
# MODALIDADES DE PAGO (OTRAS CARRERAS Y ARANCELES)
# ==========================================

class ModalidadPagoItem(BaseModel):
    id: int
    carrera: str
    regimen: Optional[str] = None
    modalidad_pago: Optional[str] = None
    nro_cuotas: Optional[int] = None
    costo_credito: Optional[float] = None
    pago: float
    observacion: Optional[str] = None
    tomar_en_cuenta: Optional[str] = None
    activo: bool

class ModalidadPagoCreateUpdate(BaseModel):
    carrera: str
    regimen: Optional[str] = None
    modalidad_pago: Optional[str] = None
    nro_cuotas: Optional[int] = None
    costo_credito: Optional[float] = None
    pago: float
    observacion: Optional[str] = None
    tomar_en_cuenta: Optional[str] = None
    activo: Optional[bool] = True

@router.get("/modalidades-pago", response_model=List[ModalidadPagoItem])
def listar_modalidades_pago(
    search: Optional[str] = None,
    regimen: Optional[str] = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> List[ModalidadPagoItem]:
    """Lista todas las modalidades de pago y aranceles configurados."""
    query_str = """
        SELECT id, carrera, regimen, modalidad_pago, nro_cuotas, 
               costo_credito, pago, observacion, tomar_en_cuenta, activo
        FROM sgetecba.modalidades_pago
        WHERE 1=1
    """
    params: dict[str, Any] = {}

    if search:
        query_str += " AND (carrera ILIKE :search OR observacion ILIKE :search)"
        params["search"] = f"%{search}%"

    if regimen:
        query_str += " AND regimen = :regimen"
        params["regimen"] = regimen

    query_str += " ORDER BY id ASC"

    rows = db.execute(text(query_str), params).mappings().fetchall()

    return [
        ModalidadPagoItem(
            id=r["id"],
            carrera=r["carrera"],
            regimen=r["regimen"],
            modalidad_pago=r["modalidad_pago"],
            nro_cuotas=r["nro_cuotas"],
            costo_credito=float(r["costo_credito"]) if r["costo_credito"] is not None else None,
            pago=float(r["pago"]) if r["pago"] is not None else 0.0,
            observacion=r["observacion"],
            tomar_en_cuenta=r["tomar_en_cuenta"],
            activo=r["activo"],
        )
        for r in rows
    ]

@router.post("/modalidades-pago", response_model=ModalidadPagoItem, status_code=status.HTTP_201_CREATED)
def crear_modalidad_pago(
    payload: ModalidadPagoCreateUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> ModalidadPagoItem:
    """Crea una nueva modalidad de pago o concepto arancelario."""
    row = db.execute(
        text("""
            INSERT INTO sgetecba.modalidades_pago
            (carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo)
            VALUES (:carrera, :regimen, :modalidad_pago, :nro_cuotas, :costo_credito, :pago, :observacion, :tomar_en_cuenta, :activo)
            RETURNING id, carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo
        """),
        {
            "carrera": payload.carrera,
            "regimen": payload.regimen,
            "modalidad_pago": payload.modalidad_pago,
            "nro_cuotas": payload.nro_cuotas,
            "costo_credito": payload.costo_credito,
            "pago": payload.pago,
            "observacion": payload.observacion,
            "tomar_en_cuenta": payload.tomar_en_cuenta,
            "activo": payload.activo if payload.activo is not None else True,
        }
    ).mappings().first()
    db.commit()

    return ModalidadPagoItem(
        id=row["id"],
        carrera=row["carrera"],
        regimen=row["regimen"],
        modalidad_pago=row["modalidad_pago"],
        nro_cuotas=row["nro_cuotas"],
        costo_credito=float(row["costo_credito"]) if row["costo_credito"] is not None else None,
        pago=float(row["pago"]),
        observacion=row["observacion"],
        tomar_en_cuenta=row["tomar_en_cuenta"],
        activo=row["activo"],
    )

@router.put("/modalidades-pago/{id}", response_model=ModalidadPagoItem)
def actualizar_modalidad_pago(
    id: int,
    payload: ModalidadPagoCreateUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> ModalidadPagoItem:
    """Actualiza una modalidad de pago existente."""
    row = db.execute(
        text("""
            UPDATE sgetecba.modalidades_pago
            SET carrera = :carrera,
                regimen = :regimen,
                modalidad_pago = :modalidad_pago,
                nro_cuotas = :nro_cuotas,
                costo_credito = :costo_credito,
                pago = :pago,
                observacion = :observacion,
                tomar_en_cuenta = :tomar_en_cuenta,
                activo = :activo,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = :id
            RETURNING id, carrera, regimen, modalidad_pago, nro_cuotas, costo_credito, pago, observacion, tomar_en_cuenta, activo
        """),
        {
            "id": id,
            "carrera": payload.carrera,
            "regimen": payload.regimen,
            "modalidad_pago": payload.modalidad_pago,
            "nro_cuotas": payload.nro_cuotas,
            "costo_credito": payload.costo_credito,
            "pago": payload.pago,
            "observacion": payload.observacion,
            "tomar_en_cuenta": payload.tomar_en_cuenta,
            "activo": payload.activo if payload.activo is not None else True,
        }
    ).mappings().first()

    if not row:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Modalidad de pago no encontrada")

    db.commit()

    return ModalidadPagoItem(
        id=row["id"],
        carrera=row["carrera"],
        regimen=row["regimen"],
        modalidad_pago=row["modalidad_pago"],
        nro_cuotas=row["nro_cuotas"],
        costo_credito=float(row["costo_credito"]) if row["costo_credito"] is not None else None,
        pago=float(row["pago"]),
        observacion=row["observacion"],
        tomar_en_cuenta=row["tomar_en_cuenta"],
        activo=row["activo"],
    )


@router.post("/plan-pago/pdf")
def descargar_plan_pago_pdf(
    payload: dict,
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> Response:
    """Genera y descarga el PDF oficial del Plan de Pagos / Kardex con el logo de TECBA."""
    from app.services.plan_pago_pdf import generar_plan_pago_pdf

    pdf_bytes = generar_plan_pago_pdf(payload)
    est = payload.get("estudiante", {})
    codigo = est.get("codigo_estudiante", "EST")
    nombre_archivo = f"Plan_Pago_{codigo}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo}"',
        },
    )


@router.get("/reporte-morosidad")
def reporte_morosidad(
    carrera_id: Optional[int] = Query(default=None),
    turno_id: Optional[int] = Query(default=None),
    grupo_id: Optional[int] = Query(default=None),
    nivel_id: Optional[int] = Query(default=None),
    periodo_id: Optional[int] = Query(default=None),
    periodo_ids: Optional[str] = Query(default=None, description="IDs de períodos separados por coma"),
    modalidad: Optional[str] = Query(default=None, description="SEMESTRAL, ANUAL, MODULAR"),
    mes: Optional[int] = Query(default=None, ge=1, le=12),
    mes_desde: Optional[int] = Query(default=None, ge=1, le=12),
    mes_hasta: Optional[int] = Query(default=None, ge=1, le=12),
    anio: Optional[int] = Query(default=None),
    nivel_atraso: Optional[str] = Query(default=None, description="LEVE (1), MEDIA (2), SEVERA (3+), ABANDONO, CONGELADO"),
    estado_pago: Optional[str] = Query(default=None, description="MOROSO, AL_DIA, PENDIENTE, ABANDONO, CONGELADO, TODOS"),
    estado_academico: Optional[str] = Query(default=None, description="TODOS, REGULARES, ABANDONO, CONGELADO"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Reporte avanzado de morosidad/estado de pagos con filtros múltiples:
    carrera, turno, grupo, período, modalidad, mes/año, nivel de atraso, estado de pago."""
    sincronizar_licencias(db, commit=True)

    # ── 1) Consulta base: todos los estudiantes inscriptos con plan de pago ──
    sql = """
        SELECT 
            e.id AS estudiante_id,
            e.nombre_completo,
            e.cedula_identidad,
            COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
            COALESCE(e.apoderado_telefono, e.referencia_telefono, '—') AS telefono,
            c.id AS carrera_id,
            c.nombre AS carrera_nombre,
            t.id AS turno_id,
            t.nombre AS turno_nombre,
            g.id AS grupo_id,
            g.nombre AS grupo_nombre,
            pa.id AS periodo_id,
            pa.nombre AS periodo_nombre,
            pa.codigo AS periodo_codigo,
            ma.nombre AS modalidad_nombre,
            p.id AS plan_id,
            p.total_plan,
            p.total_pagado,
            p.saldo,
            p.estado AS estado_plan,
            e.activo AS estudiante_activo,
            COALESCE(ee.codigo, 'ACTIVO') AS estado_estudiante_codigo,
            COALESCE(ee.nombre, 'Activo') AS estado_estudiante,
            lic.id AS licencia_id,
            lic.fecha_inicio AS licencia_fecha_inicio,
            lic.fecha_fin AS licencia_fecha_fin,
            lic.motivo AS licencia_motivo,
            COUNT(i.id) FILTER (
                WHERE i.estado IN ('PENDIENTE', 'PARCIAL')
                  AND (i.fecha_vencimiento IS NULL OR i.fecha_vencimiento <= CURRENT_DATE)
            ) AS cuotas_vencidas,
            COUNT(i.id) AS total_items,
            COUNT(i.id) FILTER (WHERE i.estado = 'PAGADO') AS items_pagados,
            COALESCE(SUM(i.monto - COALESCE(i.monto_pagado, 0) - COALESCE(i.monto_beca, 0) - COALESCE(i.monto_descuento, 0)) 
                     FILTER (WHERE i.estado IN ('PENDIENTE', 'PARCIAL')
                       AND (i.fecha_vencimiento IS NULL OR i.fecha_vencimiento <= CURRENT_DATE)
                     ), 0) AS monto_mora,
            json_agg(
                json_build_object(
                    'item_id', i.id,
                    'descripcion', i.descripcion,
                    'nro_cuota', i.nro_cuota,
                    'fecha_vencimiento', i.fecha_vencimiento,
                    'monto', i.monto,
                    'monto_pagado', COALESCE(i.monto_pagado, 0),
                    'monto_beca', COALESCE(i.monto_beca, 0),
                    'saldo_item', (i.monto - COALESCE(i.monto_pagado, 0) - COALESCE(i.monto_beca, 0) - COALESCE(i.monto_descuento, 0)),
                    'estado', i.estado
                ) ORDER BY i.orden, i.id
            ) FILTER (WHERE i.estado IN ('PENDIENTE', 'PARCIAL')
              AND (i.fecha_vencimiento IS NULL OR i.fecha_vencimiento <= CURRENT_DATE)
            ) AS items_mora
        FROM sgetecba.planes_pago_estudiante p
        JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN sgetecba.matriculaciones m ON m.id = p.matriculacion_id
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(p.carrera_id, m.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = m.grupo_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = COALESCE(p.periodo_academico_id, m.periodo_academico_id)
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = pa.modalidad_academica_id
        LEFT JOIN LATERAL (
            SELECT l.id, l.fecha_inicio, l.fecha_fin, l.motivo
            FROM sgetecba.licencias_estudiantes l
            WHERE l.estudiante_id = e.id
              AND l.activo = TRUE
              AND l.eliminado_en IS NULL
            ORDER BY
                CASE
                    WHEN CURRENT_DATE BETWEEN l.fecha_inicio AND l.fecha_fin THEN 0
                    WHEN l.fecha_inicio > CURRENT_DATE THEN 1
                    ELSE 2
                END,
                l.fecha_inicio DESC,
                l.id DESC
            LIMIT 1
        ) lic ON TRUE
        JOIN sgetecba.plan_pago_items i ON i.plan_id = p.id
        WHERE p.eliminado_en IS NULL AND e.eliminado_en IS NULL
    """
    params: dict[str, Any] = {}

    if carrera_id is not None:
        sql += " AND COALESCE(p.carrera_id, m.carrera_id, e.carrera_id) = :carrera_id"
        params["carrera_id"] = int(carrera_id)

    if turno_id is not None:
        sql += " AND m.turno_id = :turno_id"
        params["turno_id"] = int(turno_id)

    if grupo_id is not None:
        sql += " AND m.grupo_id = :grupo_id"
        params["grupo_id"] = int(grupo_id)

    if nivel_id is not None:
        sql += """
            AND EXISTS (
                SELECT 1
                FROM sgetecba.inscripciones ins
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ins.oferta_asignatura_id
                WHERE ins.estudiante_id = e.id
                  AND ins.activo = TRUE
                  AND oa.nivel_academico_id = :nivel_id
            )
        """
        params["nivel_id"] = int(nivel_id)

    if periodo_id is not None:
        sql += " AND COALESCE(p.periodo_academico_id, m.periodo_academico_id) = :periodo_id"
        params["periodo_id"] = int(periodo_id)
    elif periodo_ids:
        p_ids = [int(x.strip()) for x in periodo_ids.split(",") if x.strip().isdigit()]
        if p_ids:
            sql += " AND COALESCE(p.periodo_academico_id, m.periodo_academico_id) = ANY(:periodo_ids)"
            params["periodo_ids"] = p_ids

    if modalidad:
        sql += " AND UPPER(COALESCE(ma.nombre, '')) LIKE :modalidad_pat"
        params["modalidad_pat"] = f"%{modalidad.upper()}%"

    if mes_desde is not None:
        sql += " AND i.fecha_vencimiento IS NOT NULL AND EXTRACT(MONTH FROM i.fecha_vencimiento) >= :mes_desde"
        params["mes_desde"] = int(mes_desde)

    if mes_hasta is not None:
        sql += " AND i.fecha_vencimiento IS NOT NULL AND EXTRACT(MONTH FROM i.fecha_vencimiento) <= :mes_hasta"
        params["mes_hasta"] = int(mes_hasta)

    sql += """
        GROUP BY e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                 e.apoderado_telefono, e.referencia_telefono, e.activo,
                 c.id, c.nombre, t.id, t.nombre, g.id, g.nombre,
                 pa.id, pa.nombre, pa.codigo, ma.nombre,
                 p.id, p.total_plan, p.total_pagado, p.saldo, p.estado,
                 ee.codigo, ee.nombre,
                 lic.id, lic.fecha_inicio, lic.fecha_fin, lic.motivo
    """

    # Filtrar solo morosos si se solicita explícitamente
    if estado_pago and estado_pago.upper() == "MOROSO":
        sql += """
            HAVING COUNT(i.id) FILTER (
                WHERE i.estado IN ('PENDIENTE', 'PARCIAL')
                  AND (i.fecha_vencimiento IS NULL OR i.fecha_vencimiento <= CURRENT_DATE)
            ) > 0
        """
    elif estado_pago and estado_pago.upper() == "AL_DIA":
        sql += """
            HAVING COUNT(i.id) FILTER (
                WHERE i.estado IN ('PENDIENTE', 'PARCIAL')
                  AND (i.fecha_vencimiento IS NULL OR i.fecha_vencimiento <= CURRENT_DATE)
            ) = 0
        """

    rows = db.execute(text(sql), params).mappings().all()

    items = []
    items_al_dia = []
    total_deuda_general = 0.0
    total_plan_global = 0.0
    total_pagado_global = 0.0

    for r in rows:
        vencidas = int(r["cuotas_vencidas"] or 0)
        monto_mora = float(r["monto_mora"] or 0)
        items_mora = r["items_mora"] or []
        total_items = int(r["total_items"] or 0)
        items_pagados_count = int(r["items_pagados"] or 0)

        total_plan_val = float(r["total_plan"] or 0)
        total_pagado_val = float(r["total_pagado"] or 0)
        saldo_val = float(r["saldo"] or 0)

        # Filtro opcional por mes o año en las cuotas vencidas
        if (mes or anio) and vencidas > 0:
            cumple_fecha = False
            for it in items_mora:
                fv = it.get("fecha_vencimiento")
                if fv:
                    try:
                        f_str = str(fv)
                        f_year = int(f_str[:4])
                        f_month = int(f_str[5:7])
                        if mes and anio and f_month == mes and f_year == anio:
                            cumple_fecha = True
                            break
                        elif mes and not anio and f_month == mes:
                            cumple_fecha = True
                            break
                        elif anio and not mes and f_year == anio:
                            cumple_fecha = True
                            break
                    except Exception:
                        pass
            if not cumple_fecha:
                continue

        # Clasificación del estado académico y de pago
        est_cod = (r["estado_estudiante_codigo"] or "").upper()
        est_nom = r["estado_estudiante"] or "Activo"
        est_act = r["estudiante_activo"]

        es_abandono = (est_act is False) or (est_cod in ("ABANDONO", "RETIRADO", "INACTIVO", "SUSPENDIDO"))
        es_congelado = (est_cod == "CONGELADO")
        es_licencia = (est_cod == "LICENCIA")
        lic_info = (
            licencia_dict(
                r.get("licencia_fecha_inicio"),
                r.get("licencia_fecha_fin"),
                r.get("licencia_motivo"),
                int(r["licencia_id"]) if r.get("licencia_id") is not None else None,
            )
            if es_licencia
            else None
        )

        if es_abandono:
            estado_calc = "ABANDONO"
            cat = "ABANDONO"
            cat_label = f"Retirado / Abandono ({est_nom})"
            condicion_academica = "ABANDONO"
        elif es_congelado:
            estado_calc = "CONGELADO"
            cat = "CONGELADO"
            cat_label = "Matrícula Congelada"
            condicion_academica = "CONGELADO"
        elif es_licencia:
            estado_calc = "LICENCIA"
            cat = "LICENCIA"
            lic_estado = (lic_info or {}).get("licencia_estado") or "SIN_FECHAS"
            lic_retorno = (lic_info or {}).get("licencia_retorno")
            if lic_estado == "PROGRAMADA":
                inicio = (lic_info or {}).get("licencia_fecha_inicio")
                cat_label = f"Licencia programada (inicia {inicio})"
            elif lic_estado == "SIN_FECHAS":
                cat_label = "Licencia temporal (sin fechas registradas)"
            else:
                cat_label = f"Licencia temporal (retorna {lic_retorno})"
            condicion_academica = "LICENCIA"
        elif vencidas == 0 and saldo_val <= 0:
            estado_calc = "AL_DIA"
            cat = "AL_DIA"
            cat_label = "Al día (Concluido)"
            condicion_academica = "REGULAR"
        elif vencidas == 0 and saldo_val > 0:
            estado_calc = "PENDIENTE"
            cat = "PENDIENTE"
            cat_label = "Pendiente (sin mora)"
            condicion_academica = "REGULAR"
        elif vencidas == 1:
            estado_calc = "MOROSO"
            cat = "LEVE"
            cat_label = "1 Mes (Leve)"
            condicion_academica = "REGULAR"
        elif vencidas == 2:
            estado_calc = "MOROSO"
            cat = "MEDIA"
            cat_label = "2 Meses (Media)"
            condicion_academica = "REGULAR"
        else:
            estado_calc = "MOROSO"
            cat = "SEVERA"
            cat_label = "3+ Meses (Crítica)"
            condicion_academica = "REGULAR"

        # Filtro por estado_academico
        if estado_academico:
            ea = estado_academico.upper()
            if ea == "REGULARES" and (es_abandono or es_congelado or es_licencia):
                continue
            elif ea == "ABANDONO" and not es_abandono:
                continue
            elif ea == "CONGELADO" and not es_congelado:
                continue
            elif ea == "LICENCIA" and not es_licencia:
                continue

        if nivel_atraso and nivel_atraso.upper() != cat:
            continue

        # Filtro por estado_pago
        if estado_pago:
            ep = estado_pago.upper()
            if ep == "MOROSO" and estado_calc != "MOROSO":
                continue
            elif ep == "AL_DIA" and estado_calc != "AL_DIA":
                continue
            elif ep == "PENDIENTE" and estado_calc != "PENDIENTE":
                continue
            elif ep == "ABANDONO" and estado_calc != "ABANDONO":
                continue
            elif ep == "CONGELADO" and estado_calc != "CONGELADO":
                continue
            elif ep == "LICENCIA" and estado_calc != "LICENCIA":
                continue

        # Solo computar en mora activa exigible si NO es abandono ni congelado
        if estado_calc == "MOROSO":
            total_deuda_general += monto_mora

        # Los totales se acumulan solo con los estudiantes que pasaron todos los filtros,
        # para que las tarjetas coincidan con la nómina mostrada.
        total_plan_global += total_plan_val
        total_pagado_global += total_pagado_val

        item_data = {
            "estudiante_id": r["estudiante_id"],
            "nombre_completo": r["nombre_completo"],
            "cedula_identidad": r["cedula_identidad"],
            "codigo_estudiante": r["codigo_estudiante"],
            "telefono": r["telefono"],
            "carrera_id": r["carrera_id"],
            "carrera_nombre": r["carrera_nombre"] or "Sin carrera",
            "turno_id": r["turno_id"],
            "turno_nombre": r["turno_nombre"] or "Sin turno",
            "grupo_id": r["grupo_id"],
            "grupo_nombre": r["grupo_nombre"] or "Sin grupo",
            "periodo_id": r["periodo_id"],
            "periodo_nombre": r["periodo_nombre"] or "Sin período",
            "periodo_codigo": r["periodo_codigo"] or "",
            "modalidad_nombre": r["modalidad_nombre"] or "Sin modalidad",
            "plan_id": r["plan_id"],
            "total_plan": total_plan_val,
            "total_pagado": total_pagado_val,
            "saldo_plan": saldo_val,
            "cuotas_vencidas": vencidas,
            "total_items": total_items,
            "items_pagados": items_pagados_count,
            "monto_mora": monto_mora,
            "nivel_atraso": cat,
            "nivel_atraso_label": cat_label,
            "estado_pago": estado_calc,
            "estado_estudiante": est_nom,
            "estado_estudiante_codigo": est_cod,
            "estudiante_activo": est_act,
            "condicion_academica": condicion_academica,
            "es_baja": es_abandono,
            "es_congelado": es_congelado,
            "es_licencia": es_licencia,
            "licencia_id": (lic_info or {}).get("licencia_id"),
            "licencia_fecha_inicio": (lic_info or {}).get("licencia_fecha_inicio"),
            "licencia_fecha_fin": (lic_info or {}).get("licencia_fecha_fin"),
            "licencia_retorno": (lic_info or {}).get("licencia_retorno"),
            "licencia_motivo": (lic_info or {}).get("licencia_motivo"),
            "licencia_estado": (lic_info or {}).get("licencia_estado") or ("SIN_FECHAS" if es_licencia else None),
            "es_licencia_vigente": bool((lic_info or {}).get("es_licencia_vigente")),
            "cuotas_detalle": items_mora if vencidas > 0 else [],
        }

        items.append(item_data)
        if estado_calc == "AL_DIA":
            items_al_dia.append(item_data)

    # ── Resúmenes agrupados enriquecidos para análisis institucional ──
    carreras_map: dict[str, dict] = {}
    turnos_map: dict[str, dict] = {}
    grupos_map: dict[str, dict] = {}
    periodos_map: dict[str, dict] = {}
    niveles_mora = {"LEVE": 0, "MEDIA": 0, "SEVERA": 0, "AL_DIA": 0, "PENDIENTE": 0, "ABANDONO": 0, "CONGELADO": 0, "LICENCIA": 0}

    for it in items:
        # Por Carrera
        car = it["carrera_nombre"]
        if car not in carreras_map:
            carreras_map[car] = {
                "carrera": car,
                "carrera_id": it["carrera_id"],
                "total_estudiantes": 0,
                "morosos": 0,
                "al_dia": 0,
                "pendientes": 0,
                "licencias": 0,
                "total_plan": 0.0,
                "total_pagado": 0.0,
                "monto_mora": 0.0,
                "saldo": 0.0,
            }
        carreras_map[car]["total_estudiantes"] += 1
        carreras_map[car]["total_plan"] += it["total_plan"]
        carreras_map[car]["total_pagado"] += it["total_pagado"]
        carreras_map[car]["saldo"] += it["saldo_plan"]
        carreras_map[car]["monto_mora"] += it["monto_mora"]
        if it["estado_pago"] == "MOROSO":
            carreras_map[car]["morosos"] += 1
        elif it["estado_pago"] == "AL_DIA":
            carreras_map[car]["al_dia"] += 1
        elif it["estado_pago"] == "LICENCIA":
            carreras_map[car]["licencias"] += 1
        else:
            carreras_map[car]["pendientes"] += 1

        # Por Turno
        tur = it["turno_nombre"]
        if tur not in turnos_map:
            turnos_map[tur] = {
                "turno": tur,
                "turno_id": it["turno_id"],
                "total_estudiantes": 0,
                "morosos": 0,
                "al_dia": 0,
                "licencias": 0,
                "monto_mora": 0.0,
            }
        turnos_map[tur]["total_estudiantes"] += 1
        turnos_map[tur]["monto_mora"] += it["monto_mora"]
        if it["estado_pago"] == "MOROSO":
            turnos_map[tur]["morosos"] += 1
        elif it["estado_pago"] == "AL_DIA":
            turnos_map[tur]["al_dia"] += 1
        elif it["estado_pago"] == "LICENCIA":
            turnos_map[tur]["licencias"] += 1

        # Por Grupo
        grp = it["grupo_nombre"]
        if grp not in grupos_map:
            grupos_map[grp] = {
                "grupo": grp,
                "grupo_id": it["grupo_id"],
                "total_estudiantes": 0,
                "morosos": 0,
                "licencias": 0,
                "monto_mora": 0.0,
            }
        grupos_map[grp]["total_estudiantes"] += 1
        grupos_map[grp]["monto_mora"] += it["monto_mora"]
        if it["estado_pago"] == "MOROSO":
            grupos_map[grp]["morosos"] += 1
        elif it["estado_pago"] == "LICENCIA":
            grupos_map[grp]["licencias"] += 1

        # Por Período Académico (Semestral vs Anual vs Modular)
        per = it["periodo_nombre"]
        if per not in periodos_map:
            periodos_map[per] = {
                "periodo_id": it["periodo_id"],
                "periodo_nombre": per,
                "periodo_codigo": it["periodo_codigo"],
                "modalidad": it["modalidad_nombre"],
                "total_estudiantes": 0,
                "morosos": 0,
                "al_dia": 0,
                "pendientes": 0,
                "licencias": 0,
                "total_plan": 0.0,
                "total_pagado": 0.0,
                "monto_mora": 0.0,
                "saldo": 0.0,
            }
        periodos_map[per]["total_estudiantes"] += 1
        periodos_map[per]["total_plan"] += it["total_plan"]
        periodos_map[per]["total_pagado"] += it["total_pagado"]
        periodos_map[per]["saldo"] += it["saldo_plan"]
        periodos_map[per]["monto_mora"] += it["monto_mora"]
        if it["estado_pago"] == "MOROSO":
            periodos_map[per]["morosos"] += 1
        elif it["estado_pago"] == "AL_DIA":
            periodos_map[per]["al_dia"] += 1
        elif it["estado_pago"] == "LICENCIA":
            periodos_map[per]["licencias"] += 1
        else:
            periodos_map[per]["pendientes"] += 1

        niveles_mora[it["nivel_atraso"]] = niveles_mora.get(it["nivel_atraso"], 0) + 1

    morosos_count = niveles_mora["LEVE"] + niveles_mora["MEDIA"] + niveles_mora["SEVERA"]
    abandonos_count = niveles_mora["ABANDONO"]
    congelados_count = niveles_mora["CONGELADO"]
    licencias_count = niveles_mora["LICENCIA"]
    licencias_vigentes_count = sum(
        1 for it in items
        if it["estado_pago"] == "LICENCIA" and it.get("licencia_estado") == "VIGENTE"
    )
    licencias_programadas_count = sum(
        1 for it in items
        if it["estado_pago"] == "LICENCIA" and it.get("licencia_estado") == "PROGRAMADA"
    )
    licencias_sin_fechas_count = sum(
        1 for it in items
        if it["estado_pago"] == "LICENCIA" and it.get("licencia_estado") == "SIN_FECHAS"
    )

    return {
        "total_estudiantes": len(items),
        "total_estudiantes_mora": morosos_count,
        "total_estudiantes_al_dia": niveles_mora["AL_DIA"],
        "total_estudiantes_pendientes": niveles_mora["PENDIENTE"],
        "total_estudiantes_abandonos": abandonos_count,
        "total_estudiantes_congelados": congelados_count,
        "total_estudiantes_licencias": licencias_count,
        "total_estudiantes_licencias_vigentes": licencias_vigentes_count,
        "total_estudiantes_licencias_programadas": licencias_programadas_count,
        "total_estudiantes_licencias_sin_fechas": licencias_sin_fechas_count,
        "total_monto_mora": total_deuda_general,
        "total_plan_global": total_plan_global,
        "total_pagado_global": total_pagado_global,
        "total_saldo_global": sum(it["saldo_plan"] for it in items),
        "porcentaje_cobranza": round((total_pagado_global / total_plan_global * 100) if total_plan_global > 0 else 0, 1),
        "distribucion_niveles": niveles_mora,
        "por_carrera": sorted(list(carreras_map.values()), key=lambda x: x["total_estudiantes"], reverse=True),
        "por_turno": sorted(list(turnos_map.values()), key=lambda x: x["total_estudiantes"], reverse=True),
        "por_grupo": sorted(list(grupos_map.values()), key=lambda x: x["total_estudiantes"], reverse=True),
        "por_periodo": sorted(list(periodos_map.values()), key=lambda x: x["total_estudiantes"], reverse=True),
        "estudiantes": sorted(items, key=lambda x: x["monto_mora"], reverse=True),
    }


# =====================================================================
# APERTURA, CIERRE Y ARQUEO DE CAJA (TURNOS DE CAJA)
# =====================================================================

@router.get("/turnos/estado-actual")
def estado_actual_turno(
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Verifica si el usuario actual tiene un turno de caja ABIERTO y computa sus métricas en tiempo real."""
    uid = current_user["user_id"]
    turno = db.execute(
        text("""
            SELECT
                t.id, t.usuario_id, t.fecha_apertura, t.fecha_cierre,
                t.monto_inicial, t.total_efectivo_cobrado, t.total_qr_cobrado,
                t.total_transferencia_cobrado, t.total_otros_cobrado,
                t.total_recaudado, t.total_transacciones, t.saldo_esperado_efectivo,
                t.total_efectivo_real, t.diferencia_efectivo, t.estado,
                t.observacion_apertura, t.observacion_cierre,
                u.nombre_completo AS cajero_nombre,
                u.nombre_usuario AS cajero_usuario
            FROM sgetecba.turnos_caja t
            JOIN sgetecba.usuarios u ON u.id = t.usuario_id
            WHERE t.usuario_id = :uid AND t.estado = 'ABIERTO'
            ORDER BY t.id DESC
            LIMIT 1
        """),
        {"uid": uid}
    ).mappings().first()

    if not turno:
        return {"tiene_turno_abierto": False, "turno": None}

    # Auto-asociar pagos huérfanos registrados por el cajero durante el turno abierto
    db.execute(
        text("""
            UPDATE sgetecba.pagos_estudiante
            SET turno_caja_id = :tid
            WHERE turno_caja_id IS NULL
              AND registrado_por_id = :uid
              AND creado_en >= :fa
        """),
        {"tid": turno["id"], "uid": uid, "fa": turno["fecha_apertura"]}
    )
    db.commit()

    # Métricas en vivo del turno
    stats = db.execute(
        text("""
            SELECT
                COUNT(DISTINCT COALESCE(grupo_comprobante, numero_recibo)) AS cantidad_transacciones,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('EFECTIVO', 'EFECTIVO_BS') THEN monto ELSE 0 END), 0) AS total_efectivo,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) = 'QR' THEN monto ELSE 0 END), 0) AS total_qr,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('TRANSFERENCIA', 'BANCO') THEN monto ELSE 0 END), 0) AS total_transferencia,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) NOT IN ('EFECTIVO', 'EFECTIVO_BS', 'QR', 'TRANSFERENCIA', 'BANCO') THEN monto ELSE 0 END), 0) AS total_otros,
                COALESCE(SUM(monto), 0) AS total_recaudado
            FROM sgetecba.pagos_estudiante
            WHERE turno_caja_id = :tid AND estado = 'REGISTRADO'
        """),
        {"tid": turno["id"]}
    ).mappings().first()

    monto_inicial = float(turno["monto_inicial"] or 0)
    total_efectivo = float(stats["total_efectivo"] or 0)
    total_qr = float(stats["total_qr"] or 0)
    total_transferencia = float(stats["total_transferencia"] or 0)
    total_otros = float(stats["total_otros"] or 0)
    total_recaudado = float(stats["total_recaudado"] or 0)
    cantidad_tx = int(stats["cantidad_transacciones"] or 0)
    saldo_esperado_efectivo = round(monto_inicial + total_efectivo, 2)

    return {
        "tiene_turno_abierto": True,
        "turno": {
            "id": turno["id"],
            "usuario_id": turno["usuario_id"],
            "cajero_nombre": turno["cajero_nombre"],
            "cajero_usuario": turno["cajero_usuario"],
            "fecha_apertura": turno["fecha_apertura"].isoformat() if turno["fecha_apertura"] else None,
            "monto_inicial": monto_inicial,
            "total_efectivo": total_efectivo,
            "total_qr": total_qr,
            "total_transferencia": total_transferencia,
            "total_otros": total_otros,
            "total_recaudado": total_recaudado,
            "cantidad_transacciones": cantidad_tx,
            "saldo_esperado_efectivo": saldo_esperado_efectivo,
            "estado": turno["estado"],
            "observacion_apertura": turno["observacion_apertura"],
        }
    }


@router.post("/turnos/abrir")
def abrir_turno_caja(
    payload: AbrirTurnoCajaPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Abre un nuevo turno de caja con saldo inicial para el cajero autenticado."""
    uid = current_user["user_id"]
    existente = db.execute(
        text("SELECT id FROM sgetecba.turnos_caja WHERE usuario_id = :uid AND estado = 'ABIERTO' LIMIT 1"),
        {"uid": uid}
    ).first()
    if existente:
        raise HTTPException(
            status_code=400,
            detail=f"Ya tienes un turno de caja abierto (N° #{existente[0]}). Debes cerrarlo antes de iniciar una nueva jornada."
        )

    res = db.execute(
        text("""
            INSERT INTO sgetecba.turnos_caja
                (usuario_id, fecha, fecha_apertura, hora_apertura, monto_inicial, observacion_apertura, estado)
            VALUES
                (:uid, CURRENT_DATE, NOW(), NOW(), :monto, :obs, 'ABIERTO')
            RETURNING id, usuario_id, fecha_apertura, monto_inicial, observacion_apertura, estado
        """),
        {
            "uid": uid,
            "monto": payload.monto_inicial or 0.0,
            "obs": payload.observacion.strip() if payload.observacion else None
        }
    ).mappings().first()
    db.commit()

    return {
        "ok": True,
        "mensaje": f"Turno de caja N° #{res['id']} abierto correctamente.",
        "turno": {
            "id": res["id"],
            "usuario_id": res["usuario_id"],
            "fecha_apertura": res["fecha_apertura"].isoformat() if res["fecha_apertura"] else None,
            "monto_inicial": float(res["monto_inicial"] or 0),
            "observacion_apertura": res["observacion_apertura"],
            "estado": res["estado"],
        }
    }


@router.get("/turnos/resumen-actual")
def resumen_actual_turno(
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Obtiene el desglose detallado de cobros y recibos del turno abierto para la pantalla de arqueo."""
    uid = current_user["user_id"]
    turno = db.execute(
        text("""
            SELECT t.*, u.nombre_completo AS cajero_nombre, u.nombre_usuario AS cajero_usuario
            FROM sgetecba.turnos_caja t
            JOIN sgetecba.usuarios u ON u.id = t.usuario_id
            WHERE t.usuario_id = :uid AND t.estado = 'ABIERTO'
            ORDER BY t.id DESC LIMIT 1
        """),
        {"uid": uid}
    ).mappings().first()

    if not turno:
        raise HTTPException(status_code=404, detail="No tienes ningún turno de caja abierto actualmente.")

    tid = turno["id"]
    # Auto-asociar pagos pendientes
    db.execute(
        text("""
            UPDATE sgetecba.pagos_estudiante
            SET turno_caja_id = :tid
            WHERE turno_caja_id IS NULL
              AND registrado_por_id = :uid
              AND creado_en >= :fa
        """),
        {"tid": tid, "uid": uid, "fa": turno["fecha_apertura"]}
    )
    db.commit()

    # Recibos/Comprobantes del turno
    recibos = db.execute(
        text("""
            SELECT
                p.id,
                p.numero_recibo,
                p.grupo_comprobante,
                p.concepto,
                p.descripcion,
                p.monto,
                p.metodo_pago,
                p.fecha_pago,
                p.creado_en,
                e.id AS estudiante_id,
                e.nombre_completo AS estudiante_nombre,
                e.cedula_identidad AS estudiante_ci
            FROM sgetecba.pagos_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            WHERE p.turno_caja_id = :tid AND p.estado = 'REGISTRADO'
            ORDER BY p.id DESC
        """),
        {"tid": tid}
    ).mappings().all()

    # Desglose por concepto
    por_concepto_map = {}
    for r in recibos:
        c = r["concepto"] or "VARIOS"
        por_concepto_map[c] = por_concepto_map.get(c, 0.0) + float(r["monto"] or 0)

    # Totales por método
    total_efectivo = sum(float(r["monto"] or 0) for r in recibos if str(r["metodo_pago"]).upper() in ("EFECTIVO", "EFECTIVO_BS"))
    total_qr = sum(float(r["monto"] or 0) for r in recibos if str(r["metodo_pago"]).upper() == "QR")
    total_transferencia = sum(float(r["monto"] or 0) for r in recibos if str(r["metodo_pago"]).upper() in ("TRANSFERENCIA", "BANCO"))
    total_otros = sum(float(r["monto"] or 0) for r in recibos if str(r["metodo_pago"]).upper() not in ("EFECTIVO", "EFECTIVO_BS", "QR", "TRANSFERENCIA", "BANCO"))
    total_recaudado = sum(float(r["monto"] or 0) for r in recibos)
    monto_inicial = float(turno["monto_inicial"] or 0)
    saldo_esperado_efectivo = round(monto_inicial + total_efectivo, 2)

    return {
        "turno_id": tid,
        "usuario_id": turno["usuario_id"],
        "cajero_nombre": turno["cajero_nombre"],
        "cajero_usuario": turno["cajero_usuario"],
        "fecha_apertura": turno["fecha_apertura"].isoformat() if turno["fecha_apertura"] else None,
        "monto_inicial": monto_inicial,
        "total_efectivo": total_efectivo,
        "total_qr": total_qr,
        "total_transferencia": total_transferencia,
        "total_otros": total_otros,
        "total_recaudado": total_recaudado,
        "saldo_esperado_efectivo": saldo_esperado_efectivo,
        "cantidad_transacciones": len(recibos),
        "por_concepto": [{"concepto": k, "monto": round(v, 2)} for k, v in por_concepto_map.items()],
        "recibos": [
            {
                "id": r["id"],
                "numero_recibo": r["numero_recibo"],
                "grupo_comprobante": r["grupo_comprobante"],
                "concepto": r["concepto"],
                "descripcion": r["descripcion"],
                "monto": float(r["monto"] or 0),
                "metodo_pago": r["metodo_pago"],
                "fecha_pago": r["fecha_pago"].isoformat() if r["fecha_pago"] else None,
                "hora": r["creado_en"].strftime("%H:%M:%S") if r["creado_en"] else None,
                "estudiante_nombre": r["estudiante_nombre"],
                "estudiante_ci": r["estudiante_ci"],
            }
            for r in recibos
        ],
    }


@router.post("/turnos/cerrar")
def cerrar_turno_caja(
    payload: CerrarTurnoCajaPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Cierra el turno de caja, concilia el efectivo físico contado con el esperado y emite el arqueo."""
    uid = current_user["user_id"]

    if payload.turno_id:
        turno = db.execute(
            text("SELECT * FROM sgetecba.turnos_caja WHERE id = :id"),
            {"id": payload.turno_id}
        ).mappings().first()
        if not turno:
            raise HTTPException(status_code=404, detail="Turno no encontrado.")
        user_role = (current_user.get("role_code") or current_user.get("rol") or "").upper()
        if turno["usuario_id"] != uid and user_role not in (ROLE_ADMIN, ROLE_ADMIN_CAJERA, "DIRECCION"):
            raise HTTPException(status_code=403, detail="No tienes autorización para cerrar el turno de otro cajero.")
    else:
        turno = db.execute(
            text("SELECT * FROM sgetecba.turnos_caja WHERE usuario_id = :uid AND estado = 'ABIERTO' ORDER BY id DESC LIMIT 1"),
            {"uid": uid}
        ).mappings().first()

    if not turno:
        raise HTTPException(status_code=404, detail="No se encontró ningún turno de caja abierto para cerrar.")
    if turno["estado"] == "CERRADO":
        raise HTTPException(status_code=400, detail="Este turno de caja ya se encuentra cerrado.")

    tid = turno["id"]
    cajero_id = turno["usuario_id"]

    # Auto-asociar pagos pendientes
    db.execute(
        text("""
            UPDATE sgetecba.pagos_estudiante
            SET turno_caja_id = :tid
            WHERE turno_caja_id IS NULL
              AND registrado_por_id = :cid
              AND creado_en >= :fa
        """),
        {"tid": tid, "cid": cajero_id, "fa": turno["fecha_apertura"]}
    )

    # Computar totales
    stats = db.execute(
        text("""
            SELECT
                COUNT(DISTINCT COALESCE(grupo_comprobante, numero_recibo)) AS cantidad_transacciones,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('EFECTIVO', 'EFECTIVO_BS') THEN monto ELSE 0 END), 0) AS total_efectivo,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) = 'QR' THEN monto ELSE 0 END), 0) AS total_qr,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('TRANSFERENCIA', 'BANCO') THEN monto ELSE 0 END), 0) AS total_transferencia,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) NOT IN ('EFECTIVO', 'EFECTIVO_BS', 'QR', 'TRANSFERENCIA', 'BANCO') THEN monto ELSE 0 END), 0) AS total_otros,
                COALESCE(SUM(monto), 0) AS total_recaudado
            FROM sgetecba.pagos_estudiante
            WHERE turno_caja_id = :tid AND estado = 'REGISTRADO'
        """),
        {"tid": tid}
    ).mappings().first()

    monto_inicial = float(turno["monto_inicial"] or 0)
    total_efectivo = float(stats["total_efectivo"] or 0)
    total_qr = float(stats["total_qr"] or 0)
    total_transferencia = float(stats["total_transferencia"] or 0)
    total_otros = float(stats["total_otros"] or 0)
    total_recaudado = float(stats["total_recaudado"] or 0)
    total_tx = int(stats["cantidad_transacciones"] or 0)

    saldo_esperado = round(monto_inicial + total_efectivo, 2)
    efectivo_real = round(float(payload.total_efectivo_real), 2)
    diferencia = round(efectivo_real - saldo_esperado, 2)

    db.execute(
        text("""
            UPDATE sgetecba.turnos_caja
            SET fecha_cierre = NOW(),
                hora_cierre = NOW(),
                total_efectivo_cobrado = :total_efectivo,
                total_qr = :total_qr,
                total_qr_cobrado = :total_qr,
                total_transferencia = :total_transferencia,
                total_transferencia_cobrado = :total_transferencia,
                total_otros_cobrado = :total_otros,
                total_recaudado = :total_recaudado,
                total_transacciones = :total_tx,
                cantidad_transacciones = :total_tx,
                saldo_esperado_efectivo = :saldo_esperado,
                total_efectivo_esperado = :saldo_esperado,
                total_efectivo_real = :efectivo_real,
                diferencia = :diferencia,
                diferencia_efectivo = :diferencia,
                estado = 'CERRADO',
                cerrado_por_id = :cerrado_por_id,
                observacion_cierre = :obs,
                actualizado_en = NOW()
            WHERE id = :tid
        """),
        {
            "tid": tid,
            "total_efectivo": total_efectivo,
            "total_qr": total_qr,
            "total_transferencia": total_transferencia,
            "total_otros": total_otros,
            "total_recaudado": total_recaudado,
            "total_tx": total_tx,
            "saldo_esperado": saldo_esperado,
            "efectivo_real": efectivo_real,
            "diferencia": diferencia,
            "cerrado_por_id": uid,
            "obs": payload.observacion_cierre.strip() if payload.observacion_cierre else None,
        }
    )
    db.commit()

    return {
        "ok": True,
        "mensaje": f"Turno N° #{tid} cerrado satisfactoriamente.",
        "turno_id": tid,
        "monto_inicial": monto_inicial,
        "total_efectivo_cobrado": total_efectivo,
        "saldo_esperado_efectivo": saldo_esperado,
        "total_efectivo_real": efectivo_real,
        "diferencia_efectivo": diferencia,
        "cuadre": "CUADRADO" if diferencia == 0 else ("FALTANTE" if diferencia < 0 else "SOBRANTE"),
        "total_qr_cobrado": total_qr,
        "total_transferencia_cobrado": total_transferencia,
        "total_recaudado": total_recaudado,
        "total_transacciones": total_tx,
    }


@router.get("/turnos")
def listar_turnos_caja(
    fecha_inicio: Optional[date] = None,
    fecha_fin: Optional[date] = None,
    usuario_id: Optional[int] = None,
    estado: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Listado histórico y de auditoría de turnos de caja con filtros y métricas globales."""
    user_role = (current_user.get("role_code") or current_user.get("rol") or "").upper()
    is_admin = user_role in (ROLE_ADMIN, ROLE_ADMIN_CAJERA, "DIRECCION")

    clauses = ["1=1"]
    params: dict = {"limit": page_size, "offset": (page - 1) * page_size}

    if not is_admin:
        clauses.append("t.usuario_id = :uid")
        params["uid"] = current_user["user_id"]
    elif usuario_id:
        clauses.append("t.usuario_id = :filtro_uid")
        params["filtro_uid"] = usuario_id

    if fecha_inicio:
        clauses.append("t.fecha_apertura::date >= :f_ini")
        params["f_ini"] = fecha_inicio
    if fecha_fin:
        clauses.append("t.fecha_apertura::date <= :f_fin")
        params["f_fin"] = fecha_fin
    if estado:
        clauses.append("t.estado = :estado")
        params["estado"] = estado.upper().strip()

    where_sql = " AND ".join(clauses)

    total_count = db.execute(
        text(f"SELECT COUNT(*) FROM sgetecba.turnos_caja t WHERE {where_sql}"),
        params
    ).scalar_one()

    totales_globales = db.execute(
        text(f"""
            SELECT
                COALESCE(SUM(t.total_recaudado), 0) AS suma_recaudado,
                COALESCE(SUM(t.total_efectivo_cobrado), 0) AS suma_efectivo,
                COALESCE(SUM(t.total_qr_cobrado), 0) AS suma_qr,
                COALESCE(SUM(t.total_transferencia_cobrado), 0) AS suma_transferencia,
                COALESCE(SUM(t.diferencia_efectivo), 0) AS suma_diferencias,
                COUNT(*) FILTER (WHERE t.estado = 'ABIERTO') AS abiertos_count,
                COUNT(*) FILTER (WHERE t.estado = 'CERRADO') AS cerrados_count
            FROM sgetecba.turnos_caja t
            WHERE {where_sql}
        """),
        params
    ).mappings().first()

    rows = db.execute(
        text(f"""
            SELECT
                t.id,
                t.usuario_id,
                t.fecha_apertura,
                t.fecha_cierre,
                t.monto_inicial,
                t.total_efectivo_cobrado,
                t.total_qr_cobrado,
                t.total_transferencia_cobrado,
                t.total_otros_cobrado,
                t.total_recaudado,
                t.total_transacciones,
                t.saldo_esperado_efectivo,
                t.total_efectivo_real,
                t.diferencia_efectivo,
                t.estado,
                t.cerrado_por_id,
                t.observacion_apertura,
                t.observacion_cierre,
                u.nombre_completo AS cajero_nombre,
                u.nombre_usuario AS cajero_usuario,
                uc.nombre_completo AS cerrado_por_nombre
            FROM sgetecba.turnos_caja t
            JOIN sgetecba.usuarios u ON u.id = t.usuario_id
            LEFT JOIN sgetecba.usuarios uc ON uc.id = t.cerrado_por_id
            WHERE {where_sql}
            ORDER BY t.fecha_apertura DESC, t.id DESC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    items = []
    for r in rows:
        items.append({
            "id": r["id"],
            "usuario_id": r["usuario_id"],
            "cajero_nombre": r["cajero_nombre"],
            "cajero_usuario": r["cajero_usuario"],
            "fecha_apertura": r["fecha_apertura"].isoformat() if r["fecha_apertura"] else None,
            "fecha_cierre": r["fecha_cierre"].isoformat() if r["fecha_cierre"] else None,
            "monto_inicial": float(r["monto_inicial"] or 0),
            "total_efectivo_cobrado": float(r["total_efectivo_cobrado"] or 0),
            "total_qr_cobrado": float(r["total_qr_cobrado"] or 0),
            "total_transferencia_cobrado": float(r["total_transferencia_cobrado"] or 0),
            "total_otros_cobrado": float(r["total_otros_cobrado"] or 0),
            "total_recaudado": float(r["total_recaudado"] or 0),
            "total_transacciones": int(r["total_transacciones"] or 0),
            "saldo_esperado_efectivo": float(r["saldo_esperado_efectivo"] or 0),
            "total_efectivo_real": float(r["total_efectivo_real"]) if r["total_efectivo_real"] is not None else None,
            "diferencia_efectivo": float(r["diferencia_efectivo"]) if r["diferencia_efectivo"] is not None else None,
            "estado": r["estado"],
            "cerrado_por_nombre": r["cerrado_por_nombre"],
            "observacion_apertura": r["observacion_apertura"],
            "observacion_cierre": r["observacion_cierre"],
        })

    return {
        "items": items,
        "total": total_count,
        "page": page,
        "page_size": page_size,
        "totales": {
            "suma_recaudado": float(totales_globales["suma_recaudado"] or 0),
            "suma_efectivo": float(totales_globales["suma_efectivo"] or 0),
            "suma_qr": float(totales_globales["suma_qr"] or 0),
            "suma_transferencia": float(totales_globales["suma_transferencia"] or 0),
            "suma_diferencias": float(totales_globales["suma_diferencias"] or 0),
            "abiertos_count": int(totales_globales["abiertos_count"] or 0),
            "cerrados_count": int(totales_globales["cerrados_count"] or 0),
        }
    }


@router.get("/turnos/{turno_id}")
def obtener_detalle_turno_caja(
    turno_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Detalle completo de un turno de caja incluyendo recibos asociados."""
    turno = db.execute(
        text("""
            SELECT
                t.*,
                u.nombre_completo AS cajero_nombre,
                u.nombre_usuario AS cajero_usuario,
                uc.nombre_completo AS cerrado_por_nombre
            FROM sgetecba.turnos_caja t
            JOIN sgetecba.usuarios u ON u.id = t.usuario_id
            LEFT JOIN sgetecba.usuarios uc ON uc.id = t.cerrado_por_id
            WHERE t.id = :id
        """),
        {"id": turno_id}
    ).mappings().first()

    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado.")

    recibos = db.execute(
        text("""
            SELECT
                p.id,
                p.numero_recibo,
                p.grupo_comprobante,
                p.concepto,
                p.descripcion,
                p.monto,
                p.metodo_pago,
                p.fecha_pago,
                p.creado_en,
                e.id AS estudiante_id,
                e.nombre_completo AS estudiante_nombre,
                e.cedula_identidad AS estudiante_ci
            FROM sgetecba.pagos_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            WHERE p.turno_caja_id = :tid AND p.estado = 'REGISTRADO'
            ORDER BY p.id ASC
        """),
        {"tid": turno_id}
    ).mappings().all()

    return {
        "id": turno["id"],
        "usuario_id": turno["usuario_id"],
        "cajero_nombre": turno["cajero_nombre"],
        "cajero_usuario": turno["cajero_usuario"],
        "fecha_apertura": turno["fecha_apertura"].isoformat() if turno["fecha_apertura"] else None,
        "fecha_cierre": turno["fecha_cierre"].isoformat() if turno["fecha_cierre"] else None,
        "monto_inicial": float(turno["monto_inicial"] or 0),
        "total_efectivo_cobrado": float(turno["total_efectivo_cobrado"] or 0),
        "total_qr_cobrado": float(turno["total_qr_cobrado"] or 0),
        "total_transferencia_cobrado": float(turno["total_transferencia_cobrado"] or 0),
        "total_otros_cobrado": float(turno["total_otros_cobrado"] or 0),
        "total_recaudado": float(turno["total_recaudado"] or 0),
        "total_transacciones": int(turno["total_transacciones"] or 0),
        "saldo_esperado_efectivo": float(turno["saldo_esperado_efectivo"] or 0),
        "total_efectivo_real": float(turno["total_efectivo_real"]) if turno["total_efectivo_real"] is not None else None,
        "diferencia_efectivo": float(turno["diferencia_efectivo"]) if turno["diferencia_efectivo"] is not None else None,
        "estado": turno["estado"],
        "cerrado_por_nombre": turno["cerrado_por_nombre"],
        "observacion_apertura": turno["observacion_apertura"],
        "observacion_cierre": turno["observacion_cierre"],
        "recibos": [
            {
                "id": r["id"],
                "numero_recibo": r["numero_recibo"],
                "grupo_comprobante": r["grupo_comprobante"],
                "concepto": r["concepto"],
                "descripcion": r["descripcion"],
                "monto": float(r["monto"] or 0),
                "metodo_pago": r["metodo_pago"],
                "fecha_pago": r["fecha_pago"].isoformat() if r["fecha_pago"] else None,
                "hora": r["creado_en"].strftime("%H:%M:%S") if r["creado_en"] else None,
                "estudiante_nombre": r["estudiante_nombre"],
                "estudiante_ci": r["estudiante_ci"],
            }
            for r in recibos
        ]
    }


@router.get("/turnos/{turno_id}/acta-pdf")
def descargar_acta_arqueo_pdf(
    turno_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    """Genera y descarga el PDF oficial de Acta de Cierre y Arqueo de Caja."""
    from app.services.acta_arqueo_caja_pdf import generar_acta_arqueo_caja_pdf
    turno = db.execute(
        text("""
            SELECT
                t.*,
                u.nombre_completo AS cajero_nombre,
                u.nombre_usuario AS cajero_usuario,
                uc.nombre_completo AS cerrado_por_nombre
            FROM sgetecba.turnos_caja t
            JOIN sgetecba.usuarios u ON u.id = t.usuario_id
            LEFT JOIN sgetecba.usuarios uc ON uc.id = t.cerrado_por_id
            WHERE t.id = :id
        """),
        {"id": turno_id}
    ).mappings().first()

    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado.")

    recibos = db.execute(
        text("""
            SELECT
                p.numero_recibo,
                p.concepto,
                p.monto,
                p.metodo_pago,
                p.creado_en,
                e.nombre_completo AS estudiante_nombre
            FROM sgetecba.pagos_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            WHERE p.turno_caja_id = :tid AND p.estado = 'REGISTRADO'
            ORDER BY p.id ASC
        """),
        {"tid": turno_id}
    ).mappings().all()

    datos = {
        "id": turno["id"],
        "cajero_nombre": turno["cajero_nombre"],
        "fecha": turno["fecha_apertura"].strftime("%d/%m/%Y") if turno["fecha_apertura"] else "—",
        "hora_apertura": turno["fecha_apertura"].strftime("%H:%M:%S") if turno["fecha_apertura"] else "—",
        "hora_cierre": turno["fecha_cierre"].strftime("%H:%M:%S") if turno["fecha_cierre"] else "En curso",
        "estado": turno["estado"],
        "cerrado_por_nombre": turno["cerrado_por_nombre"] or turno["cajero_nombre"],
        "monto_inicial": float(turno["monto_inicial"] or 0),
        "total_efectivo": float(turno["total_efectivo_cobrado"] or 0),
        "total_efectivo_esperado": float(turno["saldo_esperado_efectivo"] or 0),
        "total_efectivo_real": float(turno["total_efectivo_real"] or 0) if turno["total_efectivo_real"] is not None else float(turno["saldo_esperado_efectivo"] or 0),
        "diferencia": float(turno["diferencia_efectivo"] or 0) if turno["diferencia_efectivo"] is not None else 0.0,
        "total_qr": float(turno["total_qr_cobrado"] or 0),
        "total_transferencia": float(turno["total_transferencia_cobrado"] or 0),
        "total_recaudado": float(turno["total_recaudado"] or 0),
        "cantidad_transacciones": int(turno["total_transacciones"] or len(recibos)),
        "observacion_apertura": turno["observacion_apertura"],
        "observacion_cierre": turno["observacion_cierre"],
        "recibos": [
            {
                "numero_recibo": r["numero_recibo"],
                "hora": r["creado_en"].strftime("%H:%M") if r["creado_en"] else "—",
                "concepto": r["concepto"],
                "estudiante_nombre": r["estudiante_nombre"],
                "metodo_pago": r["metodo_pago"],
                "monto": float(r["monto"] or 0),
            }
            for r in recibos
        ]
    }

    pdf_bytes = generar_acta_arqueo_caja_pdf(datos)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=Acta_Arqueo_Turno_{turno_id}.pdf"
        }
    )


# =====================================================================
# CONTROL DE CAJAS EN VIVO Y AUDITORÍA INTEGRAL DE COBROS
# =====================================================================

@router.get("/control-cajas/estado")
def obtener_estado_control_cajas(
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Retorna el estado en tiempo real de cada caja/cajero institucional (EN FUNCIÓN vs SIN INICIAR),
    junto con sus métricas acumuladas y el balance global de la jornada."""
    # 1. Obtener todos los operadores de caja / admins de caja activos o que hayan operado turnos
    cajeros = db.execute(
        text("""
            SELECT DISTINCT ON (u.id)
                u.id,
                u.nombre_usuario,
                u.nombre_completo,
                COALESCE(r.nombre, 'Cajero') AS rol_nombre,
                u.activo
            FROM sgetecba.usuarios u
            LEFT JOIN sgetecba.usuario_roles ur ON ur.usuario_id = u.id
            LEFT JOIN sgetecba.roles r ON r.id = ur.rol_id
            WHERE (
                UPPER(COALESCE(r.codigo, '')) IN ('CAJAS', 'ADMIN_CAJERA')
                OR u.id IN (SELECT DISTINCT usuario_id FROM sgetecba.turnos_caja WHERE usuario_id IS NOT NULL)
            )
              AND u.activo = true
              AND u.eliminado_en IS NULL
            ORDER BY u.id ASC, r.codigo ASC NULLS LAST
        """)
    ).mappings().all()

    cajas_res = []
    cajas_activas_count = 0

    for idx, c in enumerate(cajeros, start=1):
        uid = c["id"]
        # Buscar turno abierto actualmente
        turno = db.execute(
            text("""
                SELECT
                    t.id, t.fecha_apertura, t.hora_apertura, t.monto_inicial,
                    t.observacion_apertura, t.estado
                FROM sgetecba.turnos_caja t
                WHERE t.usuario_id = :uid AND t.estado = 'ABIERTO'
                ORDER BY t.id DESC
                LIMIT 1
            """),
            {"uid": uid}
        ).mappings().first()

        if turno:
            cajas_activas_count += 1
            tid = turno["id"]
            # Calcular estadísticas en tiempo real del turno abierto
            stats = db.execute(
                text("""
                    SELECT
                        COUNT(DISTINCT COALESCE(grupo_comprobante, numero_recibo)) AS cantidad_transacciones,
                        COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('EFECTIVO', 'EFECTIVO_BS') THEN monto ELSE 0 END), 0) AS total_efectivo,
                        COALESCE(SUM(CASE WHEN UPPER(metodo_pago) = 'QR' THEN monto ELSE 0 END), 0) AS total_qr,
                        COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('TRANSFERENCIA', 'BANCO') THEN monto ELSE 0 END), 0) AS total_transferencia,
                        COALESCE(SUM(monto), 0) AS total_recaudado
                    FROM sgetecba.pagos_estudiante
                    WHERE turno_caja_id = :tid AND estado = 'REGISTRADO' AND eliminado_en IS NULL
                """),
                {"tid": tid}
            ).mappings().first()

            monto_ini = float(turno["monto_inicial"] or 0)
            tot_efectivo = float(stats["total_efectivo"] or 0)
            tot_qr = float(stats["total_qr"] or 0)
            tot_transferencia = float(stats["total_transferencia"] or 0)
            tot_recaudado = float(stats["total_recaudado"] or 0)
            saldo_esperado = round(monto_ini + tot_efectivo, 2)

            cajas_res.append({
                "caja_numero": idx,
                "caja_codigo": f"Caja {idx}",
                "usuario_id": uid,
                "nombre_usuario": c["nombre_usuario"],
                "nombre_completo": c["nombre_completo"],
                "rol": c["rol_nombre"],
                "en_funcion": True,
                "estado": "EN_FUNCION",
                "turno_id": tid,
                "fecha_apertura": turno["fecha_apertura"].isoformat() if turno["fecha_apertura"] else None,
                "hora_apertura": (
                    turno["fecha_apertura"].strftime("%H:%M:%S")
                    if turno["fecha_apertura"]
                    else (str(turno["hora_apertura"]) if turno["hora_apertura"] else None)
                ),
                "monto_inicial": monto_ini,
                "total_efectivo": tot_efectivo,
                "total_qr": tot_qr,
                "total_transferencia": tot_transferencia,
                "total_recaudado": tot_recaudado,
                "saldo_esperado_efectivo": saldo_esperado,
                "cantidad_transacciones": int(stats["cantidad_transacciones"] or 0),
                "observacion_apertura": turno["observacion_apertura"],
                "ultimo_cierre": None,
            })
        else:
            # Buscar último turno cerrado para mostrar referencia
            ultimo_cierre = db.execute(
                text("""
                    SELECT fecha_cierre, total_recaudado, estado
                    FROM sgetecba.turnos_caja
                    WHERE usuario_id = :uid AND estado = 'CERRADO'
                    ORDER BY id DESC
                    LIMIT 1
                """),
                {"uid": uid}
            ).mappings().first()

            cajas_res.append({
                "caja_numero": idx,
                "caja_codigo": f"Caja {idx}",
                "usuario_id": uid,
                "nombre_usuario": c["nombre_usuario"],
                "nombre_completo": c["nombre_completo"],
                "rol": c["rol_nombre"],
                "en_funcion": False,
                "estado": "SIN_INICIAR",
                "turno_id": None,
                "fecha_apertura": None,
                "hora_apertura": None,
                "monto_inicial": 0.0,
                "total_efectivo": 0.0,
                "total_qr": 0.0,
                "total_transferencia": 0.0,
                "total_recaudado": 0.0,
                "saldo_esperado_efectivo": 0.0,
                "cantidad_transacciones": 0,
                "observacion_apertura": None,
                "ultimo_cierre": ultimo_cierre["fecha_cierre"].isoformat() if ultimo_cierre and ultimo_cierre["fecha_cierre"] else None,
                "ultimo_recaudado": float(ultimo_cierre["total_recaudado"] or 0) if ultimo_cierre else None,
            })

    # Métricas consolidadas del día en curso (todas las cajas)
    totales_dia = db.execute(
        text("""
            SELECT
                COUNT(DISTINCT COALESCE(grupo_comprobante, numero_recibo)) AS operaciones_hoy,
                COALESCE(SUM(monto), 0) AS total_recaudado_hoy,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('EFECTIVO', 'EFECTIVO_BS') THEN monto ELSE 0 END), 0) AS total_efectivo_hoy,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) = 'QR' THEN monto ELSE 0 END), 0) AS total_qr_hoy,
                COALESCE(SUM(CASE WHEN UPPER(metodo_pago) IN ('TRANSFERENCIA', 'BANCO') THEN monto ELSE 0 END), 0) AS total_transferencia_hoy
            FROM sgetecba.pagos_estudiante
            WHERE (fecha_pago = CURRENT_DATE OR creado_en::date = CURRENT_DATE)
              AND estado = 'REGISTRADO'
              AND eliminado_en IS NULL
        """)
    ).mappings().first()

    return {
        "cajas": cajas_res,
        "resumen_global": {
            "total_cajas": len(cajas_res),
            "cajas_activas": cajas_activas_count,
            "cajas_sin_iniciar": len(cajas_res) - cajas_activas_count,
            "operaciones_hoy": int(totales_dia["operaciones_hoy"] or 0),
            "total_recaudado_hoy": float(totales_dia["total_recaudado_hoy"] or 0),
            "total_efectivo_hoy": float(totales_dia["total_efectivo_hoy"] or 0),
            "total_qr_hoy": float(totales_dia["total_qr_hoy"] or 0),
            "total_transferencia_hoy": float(totales_dia["total_transferencia_hoy"] or 0),
        }
    }


@router.get("/auditoria-cobros")
def auditoria_cobros_pagos(
    cajero_id: Optional[int] = Query(default=None),
    fecha_inicio: Optional[date] = Query(default=None),
    fecha_fin: Optional[date] = Query(default=None),
    filtro_temporal: Optional[str] = Query(default=None),  # 'hoy', 'semana', 'mes', 'personalizado', 'todos'
    concepto: Optional[str] = Query(default=None),
    metodo_pago: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> dict:
    """Auditoría exhaustiva de cobros y descuentos aplicados (incluye descuentos al 100% sin cobro)."""
    cajero_id = cajero_id if isinstance(cajero_id, int) else None
    fecha_inicio = fecha_inicio if isinstance(fecha_inicio, date) else None
    fecha_fin = fecha_fin if isinstance(fecha_fin, date) else None
    filtro_temporal = str(filtro_temporal) if isinstance(filtro_temporal, str) else None
    concepto = str(concepto) if isinstance(concepto, str) else None
    metodo_pago = str(metodo_pago) if isinstance(metodo_pago, str) else None
    search = str(search) if isinstance(search, str) else None
    page = int(page) if isinstance(page, int) else 1
    page_size = int(page_size) if isinstance(page_size, int) else 50

    clauses_p = ["p.eliminado_en IS NULL", "p.estado = 'REGISTRADO'"]
    clauses_d = [
        "ppe.eliminado_en IS NULL",
        "COALESCE(d.total_pagado, 0) <= 0.005",
        """NOT EXISTS (
            SELECT 1
            FROM sgetecba.pagos_estudiante p2
            JOIN sgetecba.plan_pago_items i2 ON i2.id = p2.plan_item_id
            WHERE i2.plan_id = d.plan_id
              AND p2.grupo_comprobante = d.grupo_comprobante
              AND p2.eliminado_en IS NULL
              AND p2.estado = 'REGISTRADO'
        )""",
    ]
    params: dict = {
        "limit": page_size,
        "offset": (page - 1) * page_size,
    }

    # 1. Filtro por Cajero / Caja
    if cajero_id:
        clauses_p.append("(p.registrado_por_id = :cid OR tc.usuario_id = :cid)")
        clauses_d.append("d.aplicado_por_id = :cid")
        params["cid"] = cajero_id

    # 2. Filtro Temporal
    if filtro_temporal == "hoy":
        clauses_p.append("(p.fecha_pago = CURRENT_DATE OR p.creado_en::date = CURRENT_DATE)")
        clauses_d.append("d.creado_en::date = CURRENT_DATE")
    elif filtro_temporal == "semana":
        clauses_p.append("(p.fecha_pago >= date_trunc('week', CURRENT_DATE)::date OR p.creado_en >= date_trunc('week', CURRENT_DATE))")
        clauses_d.append("d.creado_en >= date_trunc('week', CURRENT_DATE)")
    elif filtro_temporal == "mes":
        clauses_p.append("(p.fecha_pago >= date_trunc('month', CURRENT_DATE)::date OR p.creado_en >= date_trunc('month', CURRENT_DATE))")
        clauses_d.append("d.creado_en >= date_trunc('month', CURRENT_DATE)")
    elif filtro_temporal == "personalizado" or (fecha_inicio or fecha_fin):
        if fecha_inicio:
            clauses_p.append("(p.fecha_pago >= :f_ini OR p.creado_en::date >= :f_ini)")
            clauses_d.append("d.creado_en::date >= :f_ini")
            params["f_ini"] = fecha_inicio
        if fecha_fin:
            clauses_p.append("(p.fecha_pago <= :f_fin OR p.creado_en::date <= :f_fin)")
            clauses_d.append("d.creado_en::date <= :f_fin")
            params["f_fin"] = fecha_fin

    # 3. Filtro por Concepto
    if concepto and concepto.upper() != "TODOS":
        concepto_norm = concepto.upper().strip()
        params["concepto"] = concepto_norm
        if concepto_norm == "DESCUENTO":
            clauses_p.append("FALSE")
        elif concepto_norm == "OTRO":
            clauses_p.append("UPPER(p.concepto) IN ('OTRO', 'OTRO_INGRESO', 'OTROS_INGRESOS')")
        else:
            clauses_p.append("UPPER(p.concepto) = :concepto")
        clauses_d.append("'DESCUENTO' = :concepto")

    # 4. Filtro por Método de Pago
    if metodo_pago and metodo_pago.upper() != "TODOS":
        mp = metodo_pago.upper().strip()
        if mp == "EFECTIVO":
            clauses_p.append("UPPER(p.metodo_pago) IN ('EFECTIVO', 'EFECTIVO_BS')")
            clauses_d.append("FALSE")
        elif mp == "QR":
            clauses_p.append("UPPER(p.metodo_pago) = 'QR'")
            clauses_d.append("FALSE")
        elif mp in ("TRANSFERENCIA", "BANCO"):
            clauses_p.append("UPPER(p.metodo_pago) IN ('TRANSFERENCIA', 'BANCO')")
            clauses_d.append("FALSE")
        elif mp == "DESCUENTO":
            clauses_p.append("FALSE")
            clauses_d.append("'DESCUENTO' = :mp")
            params["mp"] = mp
        else:
            clauses_p.append("UPPER(p.metodo_pago) = :mp")
            clauses_d.append("FALSE")
            params["mp"] = mp

    # 5. Búsqueda por texto
    if search and search.strip():
        term = f"%{search.strip()}%"
        params["search"] = term
        clauses_p.append("""(
            e.nombre_completo ILIKE :search
            OR e.cedula_identidad ILIKE :search
            OR p.numero_recibo ILIKE :search
            OR p.grupo_comprobante ILIKE :search
            OR (
                p.grupo_comprobante IS NOT NULL
                AND p.grupo_comprobante IN (
                    SELECT p2.grupo_comprobante
                    FROM sgetecba.pagos_estudiante p2
                    WHERE p2.numero_recibo ILIKE :search
                      AND p2.grupo_comprobante IS NOT NULL
                      AND p2.estado = 'REGISTRADO'
                      AND p2.eliminado_en IS NULL
                )
            )
        )""")
        clauses_d.append("""(
            e.nombre_completo ILIKE :search
            OR e.cedula_identidad ILIKE :search
            OR d.grupo_comprobante ILIKE :search
            OR COALESCE(d.motivo, '') ILIKE :search
            OR COALESCE(d.detalle::text, '') ILIKE :search
        )""")

    where_p = " AND ".join(clauses_p)
    where_d = " AND ".join(clauses_d)

    pagos_cte = f"""
        SELECT
            COALESCE(NULLIF(p.grupo_comprobante, ''), 'REC-' || p.id) AS op_key,
            MIN(p.id) AS id,
            COALESCE(MAX(p.grupo_comprobante), MAX(p.numero_recibo)) AS numero_recibo,
            MAX(p.grupo_comprobante) AS grupo_comprobante,
            COUNT(*) AS cantidad_cuotas,
            STRING_AGG(DISTINCT p.concepto, ', ') AS concepto,
            CASE
                WHEN COUNT(*) > 1 THEN
                    COUNT(*)::text || ' cuotas · ' || MIN(p.descripcion) || ' → ' || MAX(p.descripcion)
                ELSE MAX(p.descripcion)
            END AS descripcion,
            SUM(p.monto) AS monto,
            SUM(COALESCE(p.descuento_aplicado, 0)) AS descuento_aplicado,
            MAX(p.metodo_pago) AS metodo_pago,
            MIN(p.fecha_pago) AS fecha_pago,
            MIN(p.creado_en) AS creado_en,
            MAX(p.creado_en) AS max_creado_en,
            MAX(p.turno_caja_id) AS turno_caja_id,
            MAX(p.observacion) AS observacion,
            MAX(p.estado) AS estado,
            MAX(e.id) AS estudiante_id,
            MAX(e.nombre_completo) AS estudiante_nombre,
            MAX(e.cedula_identidad) AS estudiante_ci,
            MAX(COALESCE(c.nombre, 'Sin Carrera')) AS carrera_nombre,
            MAX(COALESCE(u.id, p.registrado_por_id)) AS cajero_id,
            MAX(COALESCE(u.nombre_completo, 'Operador de Cajas')) AS cajero_nombre,
            MAX(COALESCE(u.nombre_usuario, 'cajas')) AS cajero_usuario,
            MAX(d.porcentaje) AS descuento_pct,
            MAX(d.subtotal) AS descuento_subtotal,
            MAX(d.monto_descuento) AS descuento_monto,
            MAX(d.motivo) AS descuento_motivo,
            MAX(d.documento_url) AS descuento_documento_url,
            MAX(du.nombre_completo) AS descuento_aplicado_por,
            MAX(d.creado_en) AS descuento_creado_en,
            json_agg(
                json_build_object(
                    'numero_recibo', p.numero_recibo,
                    'descripcion', p.descripcion,
                    'nro_cuota', i.nro_cuota,
                    'monto', p.monto,
                    'descuento_aplicado', COALESCE(p.descuento_aplicado, 0)
                )
                ORDER BY COALESCE(i.nro_cuota, 999999), p.id
            ) AS cuotas_detalle,
            COUNT(*) AS filas_origen
        FROM sgetecba.pagos_estudiante p
        JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
        LEFT JOIN sgetecba.matriculaciones m ON m.id = p.matriculacion_id
        LEFT JOIN sgetecba.carreras c ON c.id = m.carrera_id
        LEFT JOIN sgetecba.turnos_caja tc ON tc.id = p.turno_caja_id
        LEFT JOIN sgetecba.usuarios u ON u.id = COALESCE(p.registrado_por_id, tc.usuario_id)
        LEFT JOIN sgetecba.plan_pago_items i ON i.id = p.plan_item_id
        LEFT JOIN LATERAL (
            SELECT d.porcentaje, d.subtotal, d.monto_descuento, d.motivo,
                   d.documento_url, d.creado_en, d.aplicado_por_id
            FROM sgetecba.descuentos_plan d
            WHERE d.grupo_comprobante = p.grupo_comprobante
            ORDER BY d.id DESC
            LIMIT 1
        ) d ON TRUE
        LEFT JOIN sgetecba.usuarios du ON du.id = d.aplicado_por_id
        WHERE {where_p}
        GROUP BY COALESCE(NULLIF(p.grupo_comprobante, ''), 'REC-' || p.id)
    """

    descuentos_cte = f"""
        SELECT
            'DESC-' || d.id AS op_key,
            -d.id AS id,
            d.grupo_comprobante AS numero_recibo,
            d.grupo_comprobante AS grupo_comprobante,
            1 AS cantidad_cuotas,
            'DESCUENTO' AS concepto,
            'Descuento ' || d.porcentaje::text || '% — ' ||
                COALESCE(NULLIF(TRIM(d.motivo), ''), 'Sin detalle') AS descripcion,
            0::numeric AS monto,
            COALESCE(d.monto_descuento, 0) AS descuento_aplicado,
            'DESCUENTO' AS metodo_pago,
            d.creado_en::date AS fecha_pago,
            d.creado_en AS creado_en,
            d.creado_en AS max_creado_en,
            NULL::bigint AS turno_caja_id,
            d.motivo AS observacion,
            'REGISTRADO' AS estado,
            e.id AS estudiante_id,
            e.nombre_completo AS estudiante_nombre,
            e.cedula_identidad AS estudiante_ci,
            COALESCE(c.nombre, 'Sin Carrera') AS carrera_nombre,
            d.aplicado_por_id AS cajero_id,
            COALESCE(du.nombre_completo, 'Caja TECBA') AS cajero_nombre,
            COALESCE(du.nombre_usuario, 'caja') AS cajero_usuario,
            d.porcentaje AS descuento_pct,
            d.subtotal AS descuento_subtotal,
            d.monto_descuento AS descuento_monto,
            d.motivo AS descuento_motivo,
            d.documento_url AS descuento_documento_url,
            du.nombre_completo AS descuento_aplicado_por,
            d.creado_en AS descuento_creado_en,
            json_build_array(
                json_build_object(
                    'numero_recibo', d.grupo_comprobante,
                    'descripcion', 'Descuento ' || d.porcentaje::text || '%',
                    'nro_cuota', NULL,
                    'monto', 0,
                    'descuento_aplicado', COALESCE(d.monto_descuento, 0)
                )
            ) AS cuotas_detalle,
            1 AS filas_origen
        FROM sgetecba.descuentos_plan d
        JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = d.plan_id
        JOIN sgetecba.estudiantes e ON e.id = ppe.estudiante_id
        LEFT JOIN sgetecba.carreras c ON c.id = ppe.carrera_id
        LEFT JOIN sgetecba.usuarios du ON du.id = d.aplicado_por_id
        WHERE {where_d}
    """

    cte_sql = f"""
        WITH pagos_ops AS ({pagos_cte}),
        desc_ops AS ({descuentos_cte}),
        ops AS (
            SELECT * FROM pagos_ops
            UNION ALL
            SELECT * FROM desc_ops
        )
    """

    totales_row = db.execute(
        text(cte_sql + """
            SELECT
                COALESCE(SUM(op.filas_origen), 0) AS total_filas,
                COUNT(*) AS cantidad_operaciones,
                COALESCE(SUM(op.monto), 0) AS suma_recaudado,
                COALESCE(SUM(CASE WHEN UPPER(op.metodo_pago) IN ('EFECTIVO', 'EFECTIVO_BS') THEN op.monto ELSE 0 END), 0) AS suma_efectivo,
                COALESCE(SUM(CASE WHEN UPPER(op.metodo_pago) = 'QR' THEN op.monto ELSE 0 END), 0) AS suma_qr,
                COALESCE(SUM(CASE WHEN UPPER(op.metodo_pago) IN ('TRANSFERENCIA', 'BANCO') THEN op.monto ELSE 0 END), 0) AS suma_transferencia,
                COALESCE(SUM(op.descuento_monto), 0) AS suma_descuento
            FROM ops op
        """),
        params,
    ).mappings().first()

    rows = db.execute(
        text(cte_sql + """
            SELECT * FROM ops op
            ORDER BY op.creado_en DESC, op.id DESC
            LIMIT :limit OFFSET :offset
        """),
        params,
    ).mappings().all()

    items = []
    for r in rows:
        items.append({
            "id": r["id"],
            "numero_recibo": r["numero_recibo"],
            "grupo_comprobante": r["grupo_comprobante"],
            "cantidad_cuotas": int(r["cantidad_cuotas"] or 1),
            "concepto": r["concepto"],
            "descripcion": r["descripcion"],
            "monto": float(r["monto"] or 0),
            "descuento_aplicado": float(r["descuento_aplicado"] or 0),
            "metodo_pago": r["metodo_pago"],
            "fecha_pago": r["fecha_pago"].isoformat() if r["fecha_pago"] else None,
            "hora": r["creado_en"].strftime("%H:%M:%S") if r["creado_en"] else None,
            "creado_en": r["creado_en"].isoformat() if r["creado_en"] else None,
            "turno_caja_id": r["turno_caja_id"],
            "observacion": r["observacion"],
            "estado": r["estado"],
            "estudiante_id": r["estudiante_id"],
            "estudiante_nombre": r["estudiante_nombre"],
            "estudiante_ci": r["estudiante_ci"],
            "carrera_nombre": r["carrera_nombre"],
            "cajero_id": r["cajero_id"],
            "cajero_nombre": r["cajero_nombre"],
            "cajero_usuario": r["cajero_usuario"],
            "descuento_pct": float(r["descuento_pct"] or 0),
            "descuento_subtotal": float(r["descuento_subtotal"] or 0),
            "descuento_monto": float(r["descuento_monto"] or 0),
            "descuento_motivo": r["descuento_motivo"],
            "descuento_documento_url": r["descuento_documento_url"],
            "descuento_aplicado_por": r["descuento_aplicado_por"],
            "descuento_creado_en": r["descuento_creado_en"].isoformat() if r["descuento_creado_en"] else None,
            "cuotas_detalle": r["cuotas_detalle"] or [],
        })

    return {
        "items": items,
        "total": int(totales_row["cantidad_operaciones"] or 0),
        "total_registros": int(totales_row["total_filas"] or 0),
        "page": page,
        "page_size": page_size,
        "totales": {
            "suma_recaudado": float(totales_row["suma_recaudado"] or 0),
            "suma_efectivo": float(totales_row["suma_efectivo"] or 0),
            "suma_qr": float(totales_row["suma_qr"] or 0),
            "suma_transferencia": float(totales_row["suma_transferencia"] or 0),
            "suma_descuento": float(totales_row["suma_descuento"] or 0),
            "cantidad_operaciones": int(totales_row["cantidad_operaciones"] or 0),
        }
    }


# ============================================================================
# FINALIZACIÓN Y CIERRE DE GESTIÓN FINANCIERA (ADMIN CAJAS)
# ============================================================================

CIERRE_GESTION_ROLES = (ROLE_ADMIN, ROLE_ADMIN_CAJERA, ROLE_CAJAS, "DIRECCION")
VERIFICAR_DEUDA_ROLES = (ROLE_ADMIN, ROLE_ADMIN_CAJERA, ROLE_CAJAS, "SECRETARIA", "DIRECCION", "ASISTENTE_ACADEMICO")

class CierreGestionPayload(BaseModel):
    observacion: Optional[str] = None


def _calcular_resumen_gestion_periodo(db: Session, periodo_id: int) -> dict:
    """Calcula las métricas consolidadas en tiempo real para un período académico."""
    periodo = db.execute(
        text("SELECT id, nombre, codigo, activo, actual FROM sgetecba.periodos_academicos WHERE id = :id"),
        {"id": periodo_id}
    ).mappings().first()

    if not periodo:
        raise HTTPException(status_code=404, detail="Período académico no encontrado.")

    # 1. Obtener todos los planes del período con detalles de estudiante, carrera, nivel, turno y grupo
    planes_raw = db.execute(
        text("""
            SELECT DISTINCT ON (ppe.id)
                ppe.id as plan_id,
                ppe.estudiante_id,
                e.nombre_completo,
                e.codigo_estudiante,
                e.cedula_identidad,
                COALESCE(ee.codigo, 'ACTIVO') as estado_estudiante_codigo,
                COALESCE(ee.nombre, 'Activo') as estado_estudiante_nombre,
                COALESCE(c.id, 0) as carrera_id,
                COALESCE(c.nombre, 'Sin Carrera') as carrera_nombre,
                COALESCE(niv.nivel_id, 0) as nivel_id,
                COALESCE(niv.nivel_nombre, 'Sin Nivel') as nivel_nombre,
                COALESCE(t_m.id, t_e.id, 0) as turno_id,
                COALESCE(t_m.nombre, t_e.nombre, 'Sin Turno') as turno_nombre,
                COALESCE(g_m.id, g_e.id, 0) as grupo_id,
                COALESCE(g_m.codigo, g_e.codigo, 'Sin Grupo') as grupo_codigo,
                COALESCE(ppe.total_plan, 0) as total_plan,
                COALESCE(ppe.total_pagado, 0) as total_pagado,
                COALESCE(ppe.total_beca, 0) as total_beca,
                COALESCE(ppe.saldo, 0) as saldo,
                COALESCE(ppe.estado, 'ACTIVO') as plan_estado,
                lic.id AS licencia_id,
                lic.fecha_inicio AS licencia_fecha_inicio,
                lic.fecha_fin AS licencia_fecha_fin,
                lic.motivo AS licencia_motivo
            FROM sgetecba.planes_pago_estudiante ppe
            JOIN sgetecba.estudiantes e ON e.id = ppe.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.matriculaciones m
                ON m.estudiante_id = ppe.estudiante_id
                AND m.periodo_academico_id = ppe.periodo_academico_id
                AND m.eliminado_en IS NULL
            LEFT JOIN sgetecba.carreras c
                ON c.id = COALESCE(ppe.carrera_id, m.carrera_id, e.carrera_id)
            LEFT JOIN sgetecba.turnos t_m ON t_m.id = m.turno_id
            LEFT JOIN sgetecba.turnos t_e ON t_e.id = e.turno_id
            LEFT JOIN sgetecba.grupos g_m ON g_m.id = m.grupo_id
            LEFT JOIN sgetecba.grupos g_e ON g_e.id = e.grupo_id
            LEFT JOIN LATERAL (
                SELECT n.id AS nivel_id, n.nombre AS nivel_nombre
                FROM sgetecba.inscripciones ins
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ins.oferta_asignatura_id
                JOIN sgetecba.niveles_academicos n ON n.id = oa.nivel_academico_id
                WHERE ins.estudiante_id = ppe.estudiante_id
                  AND oa.periodo_academico_id = ppe.periodo_academico_id
                  AND ins.eliminado_en IS NULL
                  AND ins.activo = TRUE
                ORDER BY ins.id DESC
                LIMIT 1
            ) niv ON TRUE
            LEFT JOIN LATERAL (
                SELECT l.id, l.fecha_inicio, l.fecha_fin, l.motivo
                FROM sgetecba.licencias_estudiantes l
                WHERE l.estudiante_id = ppe.estudiante_id
                  AND l.activo = TRUE
                  AND l.eliminado_en IS NULL
                ORDER BY
                    CASE
                        WHEN CURRENT_DATE BETWEEN l.fecha_inicio AND l.fecha_fin THEN 0
                        WHEN l.fecha_inicio > CURRENT_DATE THEN 1
                        ELSE 2
                    END,
                    l.fecha_inicio DESC,
                    l.id DESC
                LIMIT 1
            ) lic ON TRUE
            WHERE ppe.periodo_academico_id = :pid
            ORDER BY ppe.id, m.id DESC
        """),
        {"pid": periodo_id}
    ).mappings().all()

    # 2. Para planes con saldo > 0, contar cuotas vencidas/adeudadas
    plan_ids_con_saldo = [r["plan_id"] for r in planes_raw if float(r["saldo"] or 0) > 0]
    cuotas_adeudadas_map = {}
    if plan_ids_con_saldo:
        cuotas_res = db.execute(
            text("""
                SELECT plan_id, COUNT(*) as cuotas_count
                FROM sgetecba.plan_pago_items
                WHERE plan_id = ANY(:pids)
                  AND (monto - COALESCE(monto_beca, 0) - COALESCE(monto_descuento, 0) - COALESCE(monto_pagado, 0)) > 0.005
                GROUP BY plan_id
            """),
            {"pids": plan_ids_con_saldo}
        ).mappings().all()
        for cr in cuotas_res:
            cuotas_adeudadas_map[cr["plan_id"]] = int(cr["cuotas_count"])

    # 2b. Detalle de meses pagados / faltantes por plan (cuotas del cronograma).
    plan_ids_todos = [r["plan_id"] for r in planes_raw]
    meses_por_plan: dict[int, dict[str, list[str]]] = {}
    if plan_ids_todos:
        meses_cortos = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
        cuotas_meses = db.execute(
            text("""
                SELECT
                    plan_id,
                    nro_cuota,
                    fecha_vencimiento,
                    monto,
                    COALESCE(monto_pagado, 0) AS monto_pagado,
                    COALESCE(monto_beca, 0) AS monto_beca,
                    COALESCE(monto_descuento, 0) AS monto_descuento,
                    estado
                FROM sgetecba.plan_pago_items
                WHERE plan_id = ANY(:pids)
                  AND tipo = 'CUOTA'
                ORDER BY plan_id, fecha_vencimiento NULLS LAST, nro_cuota NULLS LAST, orden, id
            """),
            {"pids": plan_ids_todos},
        ).mappings().all()

        def _etiqueta_mes_cuota(item: dict) -> str:
            fv = item.get("fecha_vencimiento")
            if fv is not None:
                try:
                    if isinstance(fv, str):
                        partes = fv[:10].split("-")
                        if len(partes) == 3 and partes[1].isdigit():
                            mes = int(partes[1])
                            if 1 <= mes <= 12:
                                return f"{meses_cortos[mes - 1]}/{partes[0][2:]}"
                    else:
                        return f"{meses_cortos[int(fv.month) - 1]}/{str(fv.year)[2:]}"
                except Exception:
                    pass
            nro = item.get("nro_cuota")
            return f"C{nro}" if nro is not None else "—"

        for item in cuotas_meses:
            plan_id = int(item["plan_id"])
            monto = float(item["monto"] or 0)
            pagado = float(item["monto_pagado"] or 0)
            beca = float(item["monto_beca"] or 0)
            descuento = float(item["monto_descuento"] or 0)
            saldo_cuota = monto - pagado - beca - descuento
            etiqueta = _etiqueta_mes_cuota(item)
            bucket = meses_por_plan.setdefault(plan_id, {"pagados": [], "pendientes": []})
            if saldo_cuota <= 0.005:
                if etiqueta not in bucket["pagados"]:
                    bucket["pagados"].append(etiqueta)
            else:
                etiqueta_pendiente = f"{etiqueta}*" if pagado > 0.005 else etiqueta
                if etiqueta_pendiente not in bucket["pendientes"]:
                    bucket["pendientes"].append(etiqueta_pendiente)

    total_ingresos = 0.0
    total_proyectado = 0.0
    total_deuda = 0.0
    total_becas_acum = 0.0
    becados_count = 0

    becados_activos_set = {
        int(r[0])
        for r in db.execute(
            text("SELECT DISTINCT estudiante_id FROM sgetecba.becas_estudiante WHERE activo = true AND eliminado_en IS NULL")
        ).all()
    }

    concluidos_count = 0
    con_deuda_count = 0
    abandono_count = 0
    congelados_count = 0
    licencias_count = 0
    licencias_vigentes_count = 0
    licencias_programadas_count = 0
    licencias_sin_fechas_count = 0
    saldo_licencias_acum = 0.0

    deudores_list = []
    estudiantes_padron: list[dict] = []
    filtros_carreras: dict[int, str] = {}
    filtros_niveles: dict[int, str] = {}
    filtros_turnos: dict[int, str] = {}
    filtros_grupos: dict[int, str] = {}
    # Pagos cobrados durante las fechas de los períodos seleccionados correspondientes a planes de gestiones anteriores
    # Agrupados por estudiante para desglosar en tabla por carrera y modal de detalle
    extra_ant_stmt = text("""
        SELECT ppe.estudiante_id, COALESCE(SUM(pg.monto), 0) AS total_extra
        FROM sgetecba.pagos_estudiante pg
        JOIN sgetecba.plan_pago_items ppi ON ppi.id = pg.plan_item_id
        JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
        LEFT JOIN sgetecba.cierres_gestion_caja cgc ON cgc.periodo_academico_id = ppe.periodo_academico_id
        WHERE pg.eliminado_en IS NULL
          AND pg.estado = 'REGISTRADO'
          AND ppe.eliminado_en IS NULL
          AND (ppe.periodo_academico_id IS NULL OR ppe.periodo_academico_id NOT IN :pids)
          AND cgc.fecha_cierre IS NOT NULL
          AND pg.creado_en > cgc.fecha_cierre
          AND EXISTS (
              SELECT 1
              FROM sgetecba.matriculaciones m
              WHERE m.estudiante_id = ppe.estudiante_id
                AND m.periodo_academico_id IN :pids
                AND m.eliminado_en IS NULL
          )
        GROUP BY ppe.estudiante_id
    """).bindparams(bindparam("pids", expanding=True))
    extra_por_estudiante = {
        int(row["estudiante_id"]): float(row["total_extra"] or 0)
        for row in db.execute(extra_ant_stmt, {"pids": [periodo_id]}).mappings().all()
    }

    carreras_map = {}
    turnos_map = {}
    grupos_map = {}
    distribucion_detallada_map = {}

    for row in planes_raw:
        m_plan = float(row["total_plan"] or 0)
        m_pagado = float(row["total_pagado"] or 0)
        m_saldo = float(row["saldo"] or 0)
        m_beca = float(row.get("total_beca") or 0)
        es_becado = m_beca > 0 or int(row["estudiante_id"]) in becados_activos_set

        total_ingresos += m_pagado
        total_proyectado += m_plan
        total_deuda += m_saldo
        total_becas_acum += m_beca
        if es_becado:
            becados_count += 1

        estado_est = str(row["estado_estudiante_codigo"] or "").upper()
        plan_est = str(row["plan_estado"] or "").upper()

        es_concluido = (m_saldo <= 0.01) or (plan_est == "COMPLETADO") or (plan_est == "PAGADO")
        es_abandono = estado_est == "ABANDONO" or "ABANDON" in estado_est
        es_congelado = estado_est == "CONGELADO" or "CONGEL" in estado_est
        es_licencia = estado_est == "LICENCIA" or "LICENC" in estado_est
        lic_info = (
            licencia_dict(
                row.get("licencia_fecha_inicio"),
                row.get("licencia_fecha_fin"),
                row.get("licencia_motivo"),
                int(row["licencia_id"]) if row.get("licencia_id") is not None else None,
            )
            if es_licencia
            else None
        )
        cuotas_count = cuotas_adeudadas_map.get(row["plan_id"], 1)

        if es_licencia:
            licencias_count += 1
            saldo_licencias_acum += m_saldo
            lic_estado = (lic_info or {}).get("licencia_estado") or "SIN_FECHAS"
            if lic_estado == "VIGENTE":
                licencias_vigentes_count += 1
            elif lic_estado == "PROGRAMADA":
                licencias_programadas_count += 1
            else:
                licencias_sin_fechas_count += 1
        elif es_concluido:
            concluidos_count += 1
        elif es_abandono:
            abandono_count += 1
        elif es_congelado:
            congelados_count += 1
        else:
            con_deuda_count += 1

        if not es_concluido and not es_abandono and not es_congelado and m_saldo > 0.01:
            deudores_list.append({
                "plan_id": row["plan_id"],
                "estudiante_id": row["estudiante_id"],
                "nombre_completo": row["nombre_completo"],
                "codigo_estudiante": row["codigo_estudiante"] or "—",
                "cedula_identidad": row["cedula_identidad"] or "—",
                "carrera_id": row["carrera_id"],
                "carrera_nombre": row["carrera_nombre"],
                "nivel_id": int(row["nivel_id"] or 0),
                "nivel_nombre": row["nivel_nombre"] or "Sin Nivel",
                "turno_id": int(row["turno_id"] or 0),
                "turno_nombre": row["turno_nombre"],
                "grupo_id": int(row["grupo_id"] or 0),
                "grupo_codigo": row["grupo_codigo"],
                "total_plan": m_plan,
                "total_pagado": m_pagado,
                "total_beca": m_beca,
                "saldo": m_saldo,
                "cuotas_adeudadas": cuotas_count,
                "estado_academico": row["estado_estudiante_nombre"],
                "estado": "LICENCIA" if es_licencia else "CON_DEUDA",
                "es_licencia": es_licencia,
                "licencia_fecha_inicio": (lic_info or {}).get("licencia_fecha_inicio"),
                "licencia_fecha_fin": (lic_info or {}).get("licencia_fecha_fin"),
                "licencia_retorno": (lic_info or {}).get("licencia_retorno"),
                "licencia_motivo": (lic_info or {}).get("licencia_motivo"),
                "licencia_estado": (lic_info or {}).get("licencia_estado") or ("SIN_FECHAS" if es_licencia else None),
            })

        # Snapshot completo (concluidos, con deuda, abandonos, congelados y licencias) para el padrón PDF.
        estado_padron = (
            "LICENCIA" if es_licencia
            else "CONCLUIDO" if es_concluido
            else "ABANDONO" if es_abandono
            else "CONGELADO" if es_congelado
            else "CON_DEUDA"
        )
        estudiantes_padron.append({
            "plan_id": row["plan_id"],
            "estudiante_id": row["estudiante_id"],
            "nombre_completo": row["nombre_completo"],
            "codigo_estudiante": row["codigo_estudiante"] or "—",
            "cedula_identidad": row["cedula_identidad"] or "—",
            "carrera_id": int(row["carrera_id"] or 0),
            "carrera_nombre": row["carrera_nombre"] or "Sin Carrera",
            "nivel_id": int(row["nivel_id"] or 0),
            "nivel_nombre": row["nivel_nombre"] or "Sin Nivel",
            "turno_id": int(row["turno_id"] or 0),
            "turno_nombre": row["turno_nombre"] or "Sin Turno",
            "grupo_id": int(row["grupo_id"] or 0),
            "grupo_codigo": row["grupo_codigo"] or "Sin Grupo",
            "total_plan": m_plan,
            "total_pagado": m_pagado,
            "total_beca": m_beca,
            "saldo": m_saldo,
            "estado": estado_padron,
            "estado_academico": row["estado_estudiante_nombre"],
            "cuotas_adeudadas": cuotas_adeudadas_map.get(row["plan_id"], 0),
            "meses_pagados": meses_por_plan.get(row["plan_id"], {}).get("pagados", []),
            "meses_pendientes": meses_por_plan.get(row["plan_id"], {}).get("pendientes", []),
            "es_licencia": es_licencia,
            "licencia_fecha_inicio": (lic_info or {}).get("licencia_fecha_inicio"),
            "licencia_fecha_fin": (lic_info or {}).get("licencia_fecha_fin"),
            "licencia_retorno": (lic_info or {}).get("licencia_retorno"),
            "licencia_motivo": (lic_info or {}).get("licencia_motivo"),
            "licencia_estado": (lic_info or {}).get("licencia_estado") or ("SIN_FECHAS" if es_licencia else None),
        })

        # Catálogos de filtros disponibles para la nómina y el padrón.
        filtros_carreras[int(row["carrera_id"] or 0)] = row["carrera_nombre"] or "Sin Carrera"
        filtros_niveles[int(row["nivel_id"] or 0)] = row["nivel_nombre"] or "Sin Nivel"
        filtros_turnos[int(row["turno_id"] or 0)] = row["turno_nombre"] or "Sin Turno"
        filtros_grupos[int(row["grupo_id"] or 0)] = (
            f"{row['grupo_codigo'] or 'Sin Grupo'} — {row['carrera_nombre'] or 'Sin Carrera'}"
        )

        # Agrupación por Carrera
        c_id = row["carrera_id"]
        c_nombre = row["carrera_nombre"]
        if c_id not in carreras_map:
            carreras_map[c_id] = {
                "carrera_id": c_id,
                "carrera_nombre": c_nombre,
                "total_estudiantes": 0,
                "total_recaudado": 0.0,
                "total_proyectado": 0.0,
                "total_deuda": 0.0,
                "al_dia_count": 0,
                "deudores_count": 0,
                "abandono_count": 0,
                "congelado_count": 0,
                "licencia_count": 0,
                "porcentaje_cobranza": 0.0,
            }
        carreras_map[c_id]["total_estudiantes"] += 1
        carreras_map[c_id]["total_recaudado"] += m_pagado
        carreras_map[c_id]["total_proyectado"] += m_plan
        carreras_map[c_id]["total_deuda"] += m_saldo
        if es_licencia:
            carreras_map[c_id]["licencia_count"] += 1
        elif es_concluido:
            carreras_map[c_id]["al_dia_count"] += 1
        elif es_abandono:
            carreras_map[c_id]["abandono_count"] += 1
        elif es_congelado:
            carreras_map[c_id]["congelado_count"] += 1
        else:
            carreras_map[c_id]["deudores_count"] += 1

        # Agrupación por Turno
        t_nombre = row["turno_nombre"] or "Sin Turno"
        if t_nombre not in turnos_map:
            turnos_map[t_nombre] = {
                "turno_nombre": t_nombre,
                "total_estudiantes": 0,
                "total_recaudado": 0.0,
                "total_proyectado": 0.0,
                "total_deuda": 0.0,
                "porcentaje_cobranza": 0.0,
            }
        turnos_map[t_nombre]["total_estudiantes"] += 1
        turnos_map[t_nombre]["total_recaudado"] += m_pagado
        turnos_map[t_nombre]["total_proyectado"] += m_plan
        turnos_map[t_nombre]["total_deuda"] += m_saldo

        # Agrupación por Grupo
        g_codigo = row["grupo_codigo"] or "Sin Grupo"
        if g_codigo not in grupos_map:
            grupos_map[g_codigo] = {
                "grupo_codigo": g_codigo,
                "total_estudiantes": 0,
                "total_recaudado": 0.0,
                "total_deuda": 0.0,
            }
        grupos_map[g_codigo]["total_estudiantes"] += 1
        grupos_map[g_codigo]["total_recaudado"] += m_pagado
        grupos_map[g_codigo]["total_deuda"] += m_saldo

        # Distribución detallada para informes PDF (Carrera + Turno + Grupo)
        key_ctg = (c_nombre, t_nombre, g_codigo)
        if key_ctg not in distribucion_detallada_map:
            distribucion_detallada_map[key_ctg] = {
                "carrera_nombre": c_nombre,
                "turno_nombre": t_nombre,
                "grupo_codigo": g_codigo,
                "total": 0,
                "inscritos": 0,
                "abandonos": 0,
                "congelados": 0,
                "licencias": 0,
            }
        distribucion_detallada_map[key_ctg]["total"] += 1
        if es_licencia:
            distribucion_detallada_map[key_ctg]["licencias"] += 1
        elif es_abandono:
            distribucion_detallada_map[key_ctg]["abandonos"] += 1
        elif es_congelado:
            distribucion_detallada_map[key_ctg]["congelados"] += 1
        else:
            distribucion_detallada_map[key_ctg]["inscritos"] += 1

    # Formatear y calcular porcentajes
    for c in carreras_map.values():
        c["total_recaudado"] = round(c["total_recaudado"], 2)
        c["total_proyectado"] = round(c["total_proyectado"], 2)
        c["total_deuda"] = round(c["total_deuda"], 2)
        c["porcentaje_cobranza"] = round((c["total_recaudado"] / c["total_proyectado"] * 100), 2) if c["total_proyectado"] > 0 else 0.0

    resumen_carreras = sorted(carreras_map.values(), key=lambda x: x["total_recaudado"], reverse=True)

    for t in turnos_map.values():
        t["total_recaudado"] = round(t["total_recaudado"], 2)
        t["total_proyectado"] = round(t["total_proyectado"], 2)
        t["total_deuda"] = round(t["total_deuda"], 2)
        t["porcentaje_cobranza"] = round((t["total_recaudado"] / t["total_proyectado"] * 100), 2) if t["total_proyectado"] > 0 else 0.0

    resumen_turnos = sorted(turnos_map.values(), key=lambda x: x["total_recaudado"], reverse=True)

    for g in grupos_map.values():
        g["total_recaudado"] = round(g["total_recaudado"], 2)
        g["total_deuda"] = round(g["total_deuda"], 2)

    resumen_grupos = sorted(grupos_map.values(), key=lambda x: x["total_recaudado"], reverse=True)

    carrera_mayor = resumen_carreras[0]["carrera_nombre"] if resumen_carreras else "Ninguna"
    carrera_menor = resumen_carreras[-1]["carrera_nombre"] if resumen_carreras else "Ninguna"

    pct_cobranza_global = round((total_ingresos / total_proyectado * 100), 2) if total_proyectado > 0 else 0.0

    # Sort deudores by saldo DESC
    deudores_list = sorted(deudores_list, key=lambda x: x["saldo"], reverse=True)

    academico_cerrado = not (bool(periodo["activo"]) and bool(periodo["actual"]))

    return {
        "periodo": {
            "id": periodo["id"],
            "nombre": periodo["nombre"],
            "codigo": periodo["codigo"],
            "activo": periodo["activo"],
            "actual": periodo["actual"],
            "academico_cerrado": academico_cerrado,
        },
        "resumen_general": {
            "total_ingresos_recaudados": round(total_ingresos, 2),
            "total_proyectado": round(total_proyectado, 2),
            "total_deuda_pendiente": round(total_deuda, 2),
            "total_becados": becados_count,
            "total_becas_otorgadas": round(total_becas_acum, 2),
            "porcentaje_cobranza": pct_cobranza_global,
            "total_estudiantes_evaluados": len(planes_raw),
            "total_estudiantes_concluidos": concluidos_count,
            "total_estudiantes_con_deuda": con_deuda_count,
            "total_estudiantes_abandono": abandono_count,
            "total_estudiantes_congelados": congelados_count,
            "total_estudiantes_licencia": licencias_count,
            "total_estudiantes_licencia_vigentes": licencias_vigentes_count,
            "total_estudiantes_licencia_programadas": licencias_programadas_count,
            "total_estudiantes_licencia_sin_fechas": licencias_sin_fechas_count,
            "saldo_licencias": round(saldo_licencias_acum, 2),
            "carrera_mayor_ingreso": carrera_mayor,
            "carrera_menor_ingreso": carrera_menor,
        },
        "resumen_carreras": resumen_carreras,
        "resumen_turnos": resumen_turnos,
        "resumen_grupos": resumen_grupos,
        "resumen_distribucion_detallada": list(distribucion_detallada_map.values()),
        "deudores_snapshot": deudores_list,
        "estudiantes_snapshot": estudiantes_padron,
        "filtros_disponibles": {
            "carreras": [
                {"id": k, "nombre": v} for k, v in sorted(filtros_carreras.items(), key=lambda kv: kv[1])
            ],
            "niveles": [
                {"id": k, "nombre": v} for k, v in sorted(filtros_niveles.items(), key=lambda kv: kv[1])
            ],
            "turnos": [
                {"id": k, "nombre": v} for k, v in sorted(filtros_turnos.items(), key=lambda kv: kv[1])
            ],
            "grupos": [
                {"id": k, "nombre": v} for k, v in sorted(filtros_grupos.items(), key=lambda kv: kv[1])
            ],
        },
    }


@router.get("/cierres-gestion/periodos")
def listar_periodos_para_cierre(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CIERRE_GESTION_ROLES)),
) -> list[dict]:
    """Lista todos los períodos académicos indicando si están cerrados por académico y si tienen cierre de caja."""
    periodos = db.execute(
        text("""
            SELECT p.id, p.nombre, p.codigo, p.activo, p.actual, p.fecha_inicio, p.fecha_fin,
                   c.id as cierre_id, c.fecha_cierre, c.cerrado_por_id,
                   u.nombre_completo as cerrado_por_nombre,
                   c.total_ingresos_recaudados, c.porcentaje_cobranza
            FROM sgetecba.periodos_academicos p
            LEFT JOIN sgetecba.cierres_gestion_caja c ON c.periodo_academico_id = p.id
            LEFT JOIN sgetecba.usuarios u ON u.id = c.cerrado_por_id
            WHERE p.eliminado_en IS NULL
            ORDER BY p.id DESC
        """)
    ).mappings().all()

    resultado = []
    for p in periodos:
        # Un período se considera académicamente concluido si ya no es 'actual' o está inactivo
        academico_cerrado = not (bool(p["activo"]) and bool(p["actual"]))
        tiene_cierre_caja = p["cierre_id"] is not None
        requiere_cierre_caja = academico_cerrado and not tiene_cierre_caja

        cierre_financiero = None
        if tiene_cierre_caja:
            cierre_financiero = {
                "id": p["cierre_id"],
                "fecha_cierre": p["fecha_cierre"].isoformat() if p["fecha_cierre"] else None,
                "cerrado_por_id": p["cerrado_por_id"],
                "cerrado_por_nombre": p["cerrado_por_nombre"] or "Admin Cajas",
                "total_ingresos_recaudados": float(p["total_ingresos_recaudados"] or 0),
                "porcentaje_cobranza": float(p["porcentaje_cobranza"] or 0),
            }

        resultado.append({
            "periodo_id": p["id"],
            "nombre": p["nombre"],
            "codigo": p["codigo"],
            "activo": bool(p["activo"]),
            "actual": bool(p["actual"]),
            "academico_cerrado": academico_cerrado,
            "cierre_financiero": cierre_financiero,
            "requiere_cierre_caja": requiere_cierre_caja,
        })

    return resultado


@router.get("/cierres-gestion/{periodo_id}/reporte")
def obtener_reporte_cierre_gestion(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CIERRE_GESTION_ROLES)),
) -> dict:
    """Obtiene el reporte consolidado de cierre de gestión: si ya se cerró retorna el snapshot fijo, sino el cálculo en vivo."""
    sincronizar_licencias(db, commit=True)
    cierre_guardado = db.execute(
        text("""
            SELECT c.*, u.nombre_completo as cerrado_por_nombre
            FROM sgetecba.cierres_gestion_caja c
            LEFT JOIN sgetecba.usuarios u ON u.id = c.cerrado_por_id
            WHERE c.periodo_academico_id = :pid
        """),
        {"pid": periodo_id}
    ).mappings().first()

    if cierre_guardado:
        periodo = db.execute(
            text("SELECT id, nombre, codigo, activo, actual FROM sgetecba.periodos_academicos WHERE id = :id"),
            {"id": periodo_id}
        ).mappings().first()

        academico_cerrado = not (bool(periodo["activo"]) and bool(periodo["actual"])) if periodo else True

        return {
            "periodo": {
                "id": periodo["id"] if periodo else periodo_id,
                "nombre": periodo["nombre"] if periodo else f"Gestión {periodo_id}",
                "codigo": periodo["codigo"] if periodo else f"G-{periodo_id}",
                "activo": periodo["activo"] if periodo else False,
                "actual": periodo["actual"] if periodo else False,
                "academico_cerrado": academico_cerrado,
            },
            "es_historico_fijo": True,
            "cierre_info": {
                "id": cierre_guardado["id"],
                "fecha_cierre": cierre_guardado["fecha_cierre"].isoformat() if cierre_guardado["fecha_cierre"] else None,
                "cerrado_por_id": cierre_guardado["cerrado_por_id"],
                "cerrado_por_nombre": cierre_guardado["cerrado_por_nombre"] or "Admin Cajas",
                "observacion": cierre_guardado["observacion"],
            },
            "resumen_general": {
                "total_ingresos_recaudados": float(cierre_guardado["total_ingresos_recaudados"] or 0),
                "total_proyectado": float(cierre_guardado["total_proyectado"] or 0),
                "total_deuda_pendiente": float(cierre_guardado["total_deuda_pendiente"] or 0),
                "porcentaje_cobranza": float(cierre_guardado["porcentaje_cobranza"] or 0),
                "total_estudiantes_concluidos": int(cierre_guardado["total_estudiantes_concluidos"] or 0),
                "total_estudiantes_con_deuda": int(cierre_guardado["total_estudiantes_con_deuda"] or 0),
                "total_estudiantes_abandono": int(cierre_guardado["total_estudiantes_abandono"] or 0),
                "total_estudiantes_congelados": int(cierre_guardado["total_estudiantes_congelados"] or 0),
                "total_estudiantes_licencia": int(cierre_guardado.get("total_estudiantes_licencia") or 0),
                "carrera_mayor_ingreso": cierre_guardado["carrera_mayor_ingreso"] or "Ninguna",
                "carrera_menor_ingreso": cierre_guardado["carrera_menor_ingreso"] or "Ninguna",
            },
            "resumen_carreras": cierre_guardado["resumen_carreras"] or [],
            "resumen_turnos": cierre_guardado["resumen_turnos"] or [],
            "resumen_grupos": cierre_guardado["resumen_grupos"] or [],
            "deudores_snapshot": cierre_guardado["deudores_snapshot"] or [],
        }

    # Si aún no se cerró, calculamos la vista previa en tiempo real
    resumen_calculado = _calcular_resumen_gestion_periodo(db, periodo_id)
    resumen_calculado["es_historico_fijo"] = False
    resumen_calculado["cierre_info"] = None
    return resumen_calculado


@router.post("/cierres-gestion/{periodo_id}/cerrar")
def ejecutar_cierre_gestion(
    periodo_id: int,
    payload: CierreGestionPayload = CierreGestionPayload(),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*CIERRE_GESTION_ROLES)),
) -> dict:
    """Ejecuta el cierre definitivo de gestión de pagos de un período académico. Acción irreversible."""
    sincronizar_licencias(db, commit=False)
    # Verificar si ya existe cierre
    existe = db.execute(
        text("SELECT id FROM sgetecba.cierres_gestion_caja WHERE periodo_academico_id = :pid"),
        {"pid": periodo_id}
    ).scalar()
    if existe:
        raise HTTPException(
            status_code=400,
            detail="La gestión ya ha sido finalizada y cerrada previamente. El cierre financiero es permanente e irreversible."
        )

    # Calcular snapshot
    resumen = _calcular_resumen_gestion_periodo(db, periodo_id)
    rg = resumen["resumen_general"]
    user_id = current_user.get("user_id")

    cierre_id = db.execute(
        text("""
            INSERT INTO sgetecba.cierres_gestion_caja (
                periodo_academico_id, fecha_cierre, cerrado_por_id,
                total_ingresos_recaudados, total_proyectado, total_deuda_pendiente,
                porcentaje_cobranza, total_estudiantes_concluidos, total_estudiantes_con_deuda,
                total_estudiantes_abandono, total_estudiantes_congelados,
                total_estudiantes_licencia,
                carrera_mayor_ingreso, carrera_menor_ingreso,
                resumen_carreras, resumen_turnos, resumen_grupos, deudores_snapshot,
                observacion, creado_en, actualizado_en
            ) VALUES (
                :pid, NOW(), :uid,
                :ingresos, :proyectado, :deuda,
                :pct, :concluidos, :con_deuda,
                :abandono, :congelados,
                :licencias,
                :c_mayor, :c_menor,
                CAST(:r_carreras AS jsonb), CAST(:r_turnos AS jsonb), CAST(:r_grupos AS jsonb), CAST(:deudores AS jsonb),
                :obs, NOW(), NOW()
            ) RETURNING id
        """),
        {
            "pid": periodo_id,
            "uid": user_id,
            "ingresos": rg["total_ingresos_recaudados"],
            "proyectado": rg["total_proyectado"],
            "deuda": rg["total_deuda_pendiente"],
            "pct": rg["porcentaje_cobranza"],
            "concluidos": rg["total_estudiantes_concluidos"],
            "con_deuda": rg["total_estudiantes_con_deuda"],
            "abandono": rg["total_estudiantes_abandono"],
            "congelados": rg["total_estudiantes_congelados"],
            "licencias": rg.get("total_estudiantes_licencia", 0),
            "c_mayor": rg["carrera_mayor_ingreso"],
            "c_menor": rg["carrera_menor_ingreso"],
            "r_carreras": json.dumps(resumen["resumen_carreras"], ensure_ascii=False),
            "r_turnos": json.dumps(resumen["resumen_turnos"], ensure_ascii=False),
            "r_grupos": json.dumps(resumen["resumen_grupos"], ensure_ascii=False),
            "deudores": json.dumps(resumen["deudores_snapshot"], ensure_ascii=False),
            "obs": payload.observacion,
        }
    ).scalar()

    db.commit()

    # Emitir evento realtime
    try:
        from app.realtime.service import emit_entity_event
        emit_entity_event(
            entity="cierre_gestion",
            action="cerrar",
            record_id=periodo_id,
            user_id=user_id,
            module="cajera",
            payload={
                "periodo_id": periodo_id,
                "nombre": resumen["periodo"]["nombre"],
                "total_recaudado": rg["total_ingresos_recaudados"],
                "total_deuda": rg["total_deuda_pendiente"],
            },
            allowed_role_codes=[ROLE_ADMIN, ROLE_ADMIN_CAJERA, ROLE_CAJAS, "DIRECCION", "ASISTENTE_ACADEMICO"],
        )
    except Exception:
        pass

    return obtener_reporte_cierre_gestion(periodo_id, db, current_user)


@router.get("/estudiantes/{estudiante_id}/verificar-deuda")
def verificar_deuda_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*VERIFICAR_DEUDA_ROLES)),
) -> dict:
    """Verifica si el estudiante tiene deudas pendientes en períodos anteriores o actuales."""
    deudas_raw = db.execute(
        text("""
            SELECT ppe.id as plan_id,
                   ppe.periodo_academico_id as periodo_id,
                   p.nombre as periodo_nombre,
                   p.codigo as periodo_codigo,
                   p.activo as periodo_activo,
                   p.actual as periodo_actual,
                   COALESCE(c.nombre, 'Sin Carrera') as carrera_nombre,
                   COALESCE(ppe.total_plan, 0) as total_plan,
                   COALESCE(ppe.total_pagado, 0) as total_pagado,
                   COALESCE(ppe.saldo, 0) as saldo,
                   COALESCE(ppe.estado, 'ACTIVO') as plan_estado,
                   COUNT(ppi.id) FILTER (WHERE ppi.estado != 'PAGADO' OR ppi.monto_pagado < ppi.monto) as cuotas_adeudadas
            FROM sgetecba.planes_pago_estudiante ppe
            JOIN sgetecba.periodos_academicos p ON p.id = ppe.periodo_academico_id
            LEFT JOIN sgetecba.carreras c ON c.id = ppe.carrera_id
            LEFT JOIN sgetecba.plan_pago_items ppi ON ppi.plan_id = ppe.id
            WHERE ppe.estudiante_id = :eid
              AND COALESCE(ppe.saldo, 0) > 0.01
            GROUP BY ppe.id, p.id, p.nombre, p.codigo, p.activo, p.actual, c.nombre, ppe.total_plan, ppe.total_pagado, ppe.saldo, ppe.estado
            ORDER BY p.id DESC
        """),
        {"eid": estudiante_id}
    ).mappings().all()

    detalles = []
    total_deuda = 0.0
    total_deuda_anterior = 0.0
    tiene_deuda_anterior = False

    for d in deudas_raw:
        saldo_num = round(float(d["saldo"] or 0), 2)
        total_deuda += saldo_num
        es_anterior = not bool(d["periodo_actual"])
        if es_anterior:
            tiene_deuda_anterior = True
            total_deuda_anterior += saldo_num

        detalles.append({
            "plan_id": d["plan_id"],
            "periodo_id": d["periodo_id"],
            "periodo_nombre": d["periodo_nombre"],
            "periodo_codigo": d["periodo_codigo"],
            "periodo_actual": bool(d["periodo_actual"]),
            "carrera_nombre": d["carrera_nombre"],
            "total_plan": float(d["total_plan"] or 0),
            "total_pagado": float(d["total_pagado"] or 0),
            "saldo": saldo_num,
            "cuotas_adeudadas": int(d["cuotas_adeudadas"] or 0),
            "plan_estado": d["plan_estado"],
        })

    # Consulta separada a sgetecba.deudas_historicas (no altera tiene_deuda ni flujo actual)
    deudas_historicas_list: list[dict] = []
    total_deuda_historica = 0.0
    tiene_tabla_hist = db.execute(text("SELECT to_regclass('sgetecba.deudas_historicas')")).scalar()
    if tiene_tabla_hist:
        est_row = db.execute(
            text("SELECT TRIM(COALESCE(cedula_identidad, '')) AS ci FROM sgetecba.estudiantes WHERE id = :eid"),
            {"eid": estudiante_id},
        ).mappings().first()
        est_ci = str(est_row["ci"] or "").strip() if est_row else ""
        est_digits = "".join(ch for ch in est_ci if ch.isdigit())

        hist_rows = db.execute(
            text("""
                SELECT dh.id, dh.ci, dh.nombre_completo, dh.carrera, dh.turno, dh.gestion, dh.regimen, dh.plan_pago,
                       dh.cantidad_materias, dh.estado_academico,
                       COALESCE(dh.deuda_pasada_2025, 0) AS deuda_pasada_2025,
                       COALESCE(dh.saldo_1_2026, 0) AS saldo_1_2026,
                       COALESCE(dh.saldo_2_2026, 0) AS saldo_2_2026,
                       COALESCE(dh.saldo, 0) AS saldo,
                       COALESCE(dh.monto_total, 0) AS monto_total,
                       dh.observacion,
                       (
                           SELECT ppe.id
                           FROM sgetecba.plan_pago_items ppi
                           JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
                           WHERE ppi.deuda_historica_id = dh.id AND ppe.eliminado_en IS NULL
                           ORDER BY ppe.id DESC LIMIT 1
                       ) AS plan_asignado_id
                FROM sgetecba.deudas_historicas dh
                WHERE COALESCE(dh.saldo, 0) > 0.01
                  AND (
                    dh.estudiante_id = :eid
                    OR (:est_ci != '' AND UPPER(TRIM(dh.ci)) = UPPER(:est_ci))
                    OR (:est_digits != '' AND regexp_replace(dh.ci, '[^0-9]', '', 'g') = :est_digits)
                  )
                ORDER BY dh.saldo DESC, dh.id DESC
            """),
            {"eid": estudiante_id, "est_ci": est_ci, "est_digits": est_digits},
        ).mappings().all()
        for hr in hist_rows:
            s_hist = round(float(hr["saldo"] or 0), 2)
            total_deuda_historica += s_hist
            deudas_historicas_list.append({
                "id": hr["id"],
                "ci": hr["ci"],
                "nombre_completo": hr["nombre_completo"],
                "carrera": hr["carrera"] or "—",
                "turno": hr["turno"] or "—",
                "estado_academico": hr["estado_academico"] or "INSCRITO",
                "gestion": hr["gestion"] or "—",
                "regimen": hr["regimen"] or "—",
                "plan_pago": hr["plan_pago"] or "—",
                "cantidad_materias": hr["cantidad_materias"],
                "deuda_pasada_2025": round(float(hr["deuda_pasada_2025"] or 0), 2),
                "saldo_1_2026": round(float(hr["saldo_1_2026"] or 0), 2),
                "saldo_2_2026": round(float(hr["saldo_2_2026"] or 0), 2),
                "monto_total": round(float(hr["monto_total"] or 0), 2),
                "saldo": s_hist,
                "observacion": hr["observacion"] or "",
                "plan_asignado_id": int(hr["plan_asignado_id"]) if hr["plan_asignado_id"] is not None else None,
            })

    return {
        "estudiante_id": estudiante_id,
        "tiene_deuda": len(detalles) > 0,
        "total_deuda": round(total_deuda, 2),
        "tiene_deuda_anterior": tiene_deuda_anterior,
        "total_deuda_anterior": round(total_deuda_anterior, 2),
        "detalles": detalles,
        "tiene_deuda_historica": len(deudas_historicas_list) > 0,
        "total_deuda_historica": round(total_deuda_historica, 2),
        "deudas_historicas": deudas_historicas_list,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# PDF EXPORTS — Cierre de Gestión
# ═══════════════════════════════════════════════════════════════════════════════


@router.get("/cierres-gestion/informe-consolidado-pdf")
def descargar_informe_consolidado_cierre_pdf(
    periodo_ids: str = Query(..., description="IDs de períodos separados por coma"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    """Genera un único PDF consolidado con gráfica y desglose por período y por carrera."""
    sincronizar_licencias(db, commit=True)
    ids = [int(x.strip()) for x in periodo_ids.split(",") if x.strip().isdigit()]
    if not ids:
        raise HTTPException(status_code=400, detail="Debe seleccionar al menos un período.")

    rows = db.execute(
        text("""
            SELECT
                pa.id AS periodo_id,
                pa.nombre AS periodo_nombre,
                pa.codigo AS periodo_codigo,
                COUNT(DISTINCT p.id) AS total_planes,
                COALESCE(SUM(p.total_plan), 0) AS total_esperado,
                COALESCE(SUM(p.total_pagado), 0) AS total_recaudado,
                COALESCE(SUM(p.saldo), 0) AS total_saldo,
                COALESCE(SUM(COALESCE(becas.total_beca, 0)), 0) AS total_beca
            FROM sgetecba.periodos_academicos pa
            LEFT JOIN sgetecba.planes_pago_estudiante p
                ON p.periodo_academico_id = pa.id AND p.eliminado_en IS NULL
            LEFT JOIN LATERAL (
                SELECT COALESCE(SUM(i.monto_beca), 0) AS total_beca
                FROM sgetecba.plan_pago_items i
                WHERE i.plan_id = p.id
            ) becas ON TRUE
            WHERE pa.id = ANY(:ids)
            GROUP BY pa.id, pa.nombre, pa.codigo
            ORDER BY pa.id DESC
        """),
        {"ids": ids},
    ).mappings().all()

    carrera_rows = db.execute(
        text("""
            SELECT
                pa.id AS periodo_id,
                COALESCE(c.nombre, 'Sin carrera') AS carrera_nombre,
                COUNT(DISTINCT p.id) AS total_planes,
                COALESCE(SUM(p.total_plan), 0) AS total_esperado,
                COALESCE(SUM(p.total_pagado), 0) AS total_recaudado,
                COALESCE(SUM(p.saldo), 0) AS total_saldo,
                COALESCE(SUM(COALESCE(becas.total_beca, 0)), 0) AS total_beca
            FROM sgetecba.periodos_academicos pa
            JOIN sgetecba.planes_pago_estudiante p
                ON p.periodo_academico_id = pa.id AND p.eliminado_en IS NULL
            LEFT JOIN sgetecba.matriculaciones m ON m.id = p.matriculacion_id
            LEFT JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(p.carrera_id, m.carrera_id, e.carrera_id)
            LEFT JOIN LATERAL (
                SELECT COALESCE(SUM(i.monto_beca), 0) AS total_beca
                FROM sgetecba.plan_pago_items i
                WHERE i.plan_id = p.id
            ) becas ON TRUE
            WHERE pa.id = ANY(:ids)
            GROUP BY pa.id, c.nombre
            ORDER BY pa.id DESC, total_recaudado DESC, carrera_nombre ASC
        """),
        {"ids": ids},
    ).mappings().all()

    carreras_por_periodo: dict[int, list[dict]] = {}
    for cr in carrera_rows:
        carreras_por_periodo.setdefault(int(cr["periodo_id"]), []).append(dict(cr))

    import io
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=28, rightMargin=28, topMargin=26, bottomMargin=26)
    styles = getSampleStyleSheet()
    sub_style = ParagraphStyle("Sub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"))
    sec_style = ParagraphStyle("Sec", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#0f172a"), spaceBefore=10, spaceAfter=4)

    elements = []
    elements.append(Paragraph("<b>TECBA — INFORME EJECUTIVO CONSOLIDADO DE GESTIONES</b>", styles["Title"]))
    elements.append(Paragraph(f"Resumen financiero consolidado y desglose por carrera de {len(rows)} período(s) seleccionado(s).", sub_style))
    elements.append(Spacer(1, 10))

    sum_planes = sum(int(r["total_planes"] or 0) for r in rows)
    sum_esp = sum(float(r["total_esperado"] or 0) for r in rows)
    sum_rec = sum(float(r["total_recaudado"] or 0) for r in rows)
    sum_sal = sum(float(r["total_saldo"] or 0) for r in rows)
    sum_beca = sum(float(r["total_beca"] or 0) for r in rows)
    pct_global = round((sum_rec * 100.0 / sum_esp), 1) if sum_esp > 0 else 0.0

    # Tabla resumen consolidado
    table_data = [["Período / Gestión", "Código", "Planes", "Esperado (Bs)", "Recaudado (Bs)", "Becas (Bs)", "Deuda / Saldo (Bs)", "% Cobranza"]]
    for r in rows:
        esp = float(r["total_esperado"] or 0)
        rec = float(r["total_recaudado"] or 0)
        pct = round((rec * 100.0 / esp), 1) if esp > 0 else 0.0
        table_data.append([
            str(r["periodo_nombre"]),
            str(r["periodo_codigo"]),
            str(int(r["total_planes"] or 0)),
            f"{esp:,.2f}",
            f"{rec:,.2f}",
            f"{float(r['total_beca'] or 0):,.2f}",
            f"{float(r['total_saldo'] or 0):,.2f}",
            f"{pct}%",
        ])

    table_data.append([
        "TOTAL CONSOLIDADO",
        "—",
        str(sum_planes),
        f"{sum_esp:,.2f}",
        f"{sum_rec:,.2f}",
        f"{sum_beca:,.2f}",
        f"{sum_sal:,.2f}",
        f"{pct_global}%",
    ])

    t = Table(table_data, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#ffedd5")),
        ("TEXTCOLOR", (0, -1), (-1, -1), colors.HexColor("#9a3412")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 12))

    # Gráfica comparativa por período (Recaudado vs Deuda)
    if rows:
        drawing = Drawing(680, 165)
        bc = VerticalBarChart()
        bc.x = 55
        bc.y = 25
        bc.height = 120
        bc.width = 590
        bc.data = [
            [float(r["total_recaudado"] or 0) for r in rows],
            [float(r["total_saldo"] or 0) for r in rows],
        ]
        bc.categoryAxis.categoryNames = [str(r["periodo_nombre"])[:18] for r in rows]
        bc.categoryAxis.labels.fontSize = 7.5
        bc.valueAxis.labels.fontSize = 7.5
        bc.valueAxis.valueMin = 0
        bc.bars[0].fillColor = colors.HexColor("#0d9488")
        bc.bars[1].fillColor = colors.HexColor("#e11d48")
        drawing.add(bc)
        elements.append(Paragraph("<b>Comparativa Gráfica por Período (Verde: Recaudado Bs | Rojo: Deuda/Saldo Bs)</b>", sub_style))
        elements.append(drawing)
        elements.append(Spacer(1, 10))

    # Desglose por período y sus carreras
    for r in rows:
        pid = int(r["periodo_id"])
        esp = float(r["total_esperado"] or 0)
        rec = float(r["total_recaudado"] or 0)
        sal = float(r["total_saldo"] or 0)
        pct = round((rec * 100.0 / esp), 1) if esp > 0 else 0.0
        elements.append(Paragraph(
            f"Período: {r['periodo_nombre']} ({r['periodo_codigo']}) — Esperado: Bs {esp:,.2f} | Recaudado: Bs {rec:,.2f} | Deuda: Bs {sal:,.2f} ({pct}%)",
            sec_style,
        ))
        c_list = carreras_por_periodo.get(pid, [])
        if not c_list:
            elements.append(Paragraph("Sin planes registrados en este período.", sub_style))
            continue

        c_data = [["Carrera", "Planes", "Esperado (Bs)", "Recaudado (Bs)", "Becas (Bs)", "Deuda / Saldo (Bs)", "% Cobranza"]]
        for cr in c_list:
            c_esp = float(cr["total_esperado"] or 0)
            c_rec = float(cr["total_recaudado"] or 0)
            c_pct = round((c_rec * 100.0 / c_esp), 1) if c_esp > 0 else 0.0
            c_data.append([
                str(cr["carrera_nombre"]),
                str(int(cr["total_planes"] or 0)),
                f"{c_esp:,.2f}",
                f"{c_rec:,.2f}",
                f"{float(cr['total_beca'] or 0):,.2f}",
                f"{float(cr['total_saldo'] or 0):,.2f}",
                f"{c_pct}%",
            ])

        ct = Table(c_data, repeatRows=1)
        ct.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("PADDING", (0, 0), (-1, -1), 4.5),
        ]))
        elements.append(ct)
        elements.append(Spacer(1, 8))

    doc.build(elements)

    pdf_bytes = buf.getvalue()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="informe_consolidado_gestiones.pdf"'},
    )


@router.get("/cierres-gestion/padron-estudiantes-pdf")
def exportar_padron_estudiantes_consolidado_pdf(
    periodo_ids: str = Query(..., description="IDs de períodos separados por coma"),
    carrera_id: Optional[int] = Query(default=None),
    nivel_id: Optional[int] = Query(default=None),
    turno_id: Optional[int] = Query(default=None),
    grupo_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CIERRE_GESTION_ROLES)),
) -> Response:
    """Padrón consolidado de todos los estudiantes (todos los estados) de uno o varios períodos,
    con filtros por carrera, año/semestre, turno y grupo, y totales por sección."""
    from app.services.padron_deudores_pdf import generar_padron_estudiantes_pdf
    sincronizar_licencias(db, commit=True)
    ids = [int(x.strip()) for x in periodo_ids.split(",") if x.strip().isdigit()]
    if not ids:
        raise HTTPException(status_code=400, detail="Debe seleccionar al menos un período.")

    estudiantes: list[dict] = []
    periodos_labels: list[str] = []
    for pid in ids:
        datos = _calcular_resumen_gestion_periodo(db, pid)
        periodos_labels.append(f"{datos['periodo']['nombre']} ({datos['periodo']['codigo']})")
        for item in datos.get("estudiantes_snapshot", []):
            registro = dict(item)
            registro["periodo_id"] = pid
            registro["periodo_nombre"] = datos["periodo"]["nombre"]
            estudiantes.append(registro)

    if carrera_id is not None:
        estudiantes = [e for e in estudiantes if int(e.get("carrera_id") or 0) == int(carrera_id)]
    if nivel_id is not None:
        estudiantes = [e for e in estudiantes if int(e.get("nivel_id") or 0) == int(nivel_id)]
    if turno_id is not None:
        estudiantes = [e for e in estudiantes if int(e.get("turno_id") or 0) == int(turno_id)]
    if grupo_id is not None:
        estudiantes = [e for e in estudiantes if int(e.get("grupo_id") or 0) == int(grupo_id)]

    filtros: list[str] = []
    if carrera_id is not None:
        nombre = db.execute(
            text("SELECT nombre FROM sgetecba.carreras WHERE id = :id"),
            {"id": int(carrera_id)},
        ).scalar()
        filtros.append(f"Carrera: {nombre or carrera_id}")
    if nivel_id is not None:
        nombre = db.execute(
            text("SELECT nombre FROM sgetecba.niveles_academicos WHERE id = :id"),
            {"id": int(nivel_id)},
        ).scalar()
        filtros.append(f"Año / Semestre: {nombre or nivel_id}")
    if turno_id is not None:
        nombre = db.execute(
            text("SELECT nombre FROM sgetecba.turnos WHERE id = :id"),
            {"id": int(turno_id)},
        ).scalar()
        filtros.append(f"Turno: {nombre or turno_id}")
    if grupo_id is not None:
        codigo = db.execute(
            text("SELECT codigo FROM sgetecba.grupos WHERE id = :id"),
            {"id": int(grupo_id)},
        ).scalar()
        filtros.append(f"Grupo: {codigo or grupo_id}")

    if not estudiantes:
        raise HTTPException(
            status_code=404,
            detail="No se encontraron estudiantes con los filtros seleccionados.",
        )

    pdf_bytes = generar_padron_estudiantes_pdf({
        "periodos": periodos_labels,
        "filtros": filtros,
        "estudiantes": estudiantes,
    })
    filename = f"padron_estudiantes_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )

@router.get("/cierres-gestion/{periodo_id}/informe-ejecutivo-pdf")
def exportar_informe_ejecutivo_cierre_pdf(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CIERRE_GESTION_ROLES)),
) -> Response:
    """PDF Nº 1 — Informe Ejecutivo de Cierre con gráficos por carrera."""
    from app.services.informe_ejecutivo_cierre_pdf import generar_informe_ejecutivo_cierre_pdf
    sincronizar_licencias(db, commit=True)
    datos = _calcular_resumen_gestion_periodo(db, periodo_id)
    rg = datos["resumen_general"]

    # Mapa de carreras
    carreras_pdf = []
    for c in datos.get("resumen_carreras", []):
        inscritos = int(c.get("al_dia_count", 0)) + int(c.get("deudores_count", 0))
        carreras_pdf.append({
            "carrera_nombre": c.get("carrera_nombre", "—"),
            "total": int(c.get("total_estudiantes", inscritos)),
            "inscritos": inscritos,
            "becados": 0,
            "abandonos": int(c.get("abandono_count", 0)),
            "congelados": int(c.get("congelado_count", 0)),
            "licencias": int(c.get("licencia_count", 0)),
            "total_plan": float(c.get("total_proyectado", 0)),
            "total_pagado": float(c.get("total_recaudado", 0)),
            "total_beca": 0.0,
            "deuda_real": float(c.get("total_deuda", 0)),
            "saldo": float(c.get("total_deuda", 0)),
        })

    # Distribución turno/grupo real por carrera
    turnos_pdf = datos.get("resumen_distribucion_detallada", [])

    total_inscriptos = int(rg.get("total_estudiantes_concluidos", 0)) + int(rg.get("total_estudiantes_con_deuda", 0))

    adapted = {
        "periodo": datos["periodo"],
        "resumen_general": {
            "total_estudiantes": int(rg.get("total_estudiantes_evaluados", 0)),
            "total_inscriptos": total_inscriptos,
            "total_abandonos": int(rg.get("total_estudiantes_abandono", 0)),
            "total_congelados": int(rg.get("total_estudiantes_congelados", 0)),
            "total_licencias": int(rg.get("total_estudiantes_licencia", 0)),
            "total_becados": int(rg.get("total_becados", 0)),
            "total_proyectado": float(rg.get("total_proyectado", 0)),
            "total_ingresos_recaudados": float(rg.get("total_ingresos_recaudados", 0)),
            "total_deuda_pendiente": float(rg.get("total_deuda_pendiente", 0)),
            "total_becas_otorgadas": float(rg.get("total_becas_otorgadas", 0)),
            "porcentaje_cobranza": float(rg.get("porcentaje_cobranza", 0)),
        },
        "carreras": carreras_pdf,
        "turnos_grupos": turnos_pdf,
    }

    pdf_bytes = generar_informe_ejecutivo_cierre_pdf(adapted)
    filename = f"informe_cierre_{periodo_id}_{datetime.now().strftime('%Y%m%d')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@router.get("/cierres-gestion/{periodo_id}/padron-deudores-pdf")
def exportar_padron_deudores_pdf(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CIERRE_GESTION_ROLES)),
) -> Response:
    """PDF Nº 2 — Padrón de deudores agrupado por carrera / turno / grupo."""
    from app.services.padron_deudores_pdf import generar_padron_deudores_pdf
    sincronizar_licencias(db, commit=True)
    datos = _calcular_resumen_gestion_periodo(db, periodo_id)
    rg = datos["resumen_general"]

    deudores_raw = datos.get("deudores_snapshot", [])
    deudores_pdf = []
    for d in deudores_raw:
        deudores_pdf.append({
            "nombre_completo": d.get("nombre_completo", "—"),
            "cedula_identidad": d.get("cedula_identidad", "—"),
            "codigo_estudiante": d.get("codigo_estudiante", "—"),
            "carrera_nombre": d.get("carrera_nombre", "—"),
            "turno_nombre": d.get("turno_nombre", "—"),
            "grupo_nombre": d.get("grupo_codigo") or "Sin Grupo",
            "condicion": d.get("estado_academico", "REGULAR"),
            "es_licencia": bool(d.get("es_licencia")),
            "licencia_fecha_inicio": d.get("licencia_fecha_inicio"),
            "licencia_fecha_fin": d.get("licencia_fecha_fin"),
            "licencia_retorno": d.get("licencia_retorno"),
            "licencia_estado": d.get("licencia_estado"),
            "licencia_motivo": d.get("licencia_motivo"),
            "total_plan": float(d.get("total_plan", 0)),
            "total_pagado": float(d.get("total_pagado", 0)),
            "total_beca": float(d.get("total_beca", 0)),
            "saldo": float(d.get("saldo", 0)),
            "cuotas_pagadas": 0,
            "cuotas_total": int(d.get("cuotas_adeudadas", 0)),
            "ultimo_pago": d.get("ultimo_pago"),
        })

    total_inscriptos = int(rg.get("total_estudiantes_concluidos", 0)) + int(rg.get("total_estudiantes_con_deuda", 0))

    datos_pdf = {
        "periodo": datos["periodo"],
        "resumen_general": {
            "total_estudiantes": int(rg.get("total_estudiantes_evaluados", 0)),
            "total_inscriptos": total_inscriptos,
            "total_abandonos": int(rg.get("total_estudiantes_abandono", 0)),
            "total_congelados": int(rg.get("total_estudiantes_congelados", 0)),
            "total_licencias": int(rg.get("total_estudiantes_licencia", 0)),
        },
        "deudores": deudores_pdf,
    }

    pdf_bytes = generar_padron_deudores_pdf(datos_pdf)
    filename = f"padron_deudores_{periodo_id}_{datetime.now().strftime('%Y%m%d')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

# ═══════════════════════════════════════════════════════════════════════════════
# PANEL DE CONTROL CAJERA — solo los cobros del operador logueado
# ═══════════════════════════════════════════════════════════════════════════════

_CAJERA_PANEL_ROLES = (ROLE_ADMIN, ROLE_ADMIN_CAJERA, ROLE_CAJAS)


def _query_cobros_cajera(db: Session, uid: int, fecha_inicio: date, fecha_fin: date) -> list:
    """Devuelve la lista de pagos registrados por el operador en el rango de fechas dado."""
    rows = db.execute(
        text("""
            SELECT
                p.id,
                p.numero_recibo,
                p.fecha_pago,
                p.monto,
                p.metodo_pago,
                p.concepto,
                p.estado,
                p.creado_en AT TIME ZONE 'UTC' AS creado_en,
                e.nombre_completo,
                e.cedula_identidad,
                COALESCE(c1.nombre, c2.nombre, 'General') AS carrera_nombre
            FROM sgetecba.pagos_estudiante p
            JOIN sgetecba.estudiantes e ON e.id = p.estudiante_id
            LEFT JOIN sgetecba.matriculaciones m  ON m.id = p.matriculacion_id
            LEFT JOIN sgetecba.carreras c1         ON c1.id = m.carrera_id
            LEFT JOIN sgetecba.plan_pago_items ppi ON ppi.id = p.plan_item_id
            LEFT JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
            LEFT JOIN sgetecba.carreras c2         ON c2.id = ppe.carrera_id
            WHERE p.registrado_por_id = :uid
              AND p.eliminado_en IS NULL
              AND p.estado != 'ANULADO'
              AND (
                    p.fecha_pago BETWEEN :fi AND :ff
                    OR DATE(p.creado_en AT TIME ZONE 'UTC') BETWEEN :fi AND :ff
              )
            ORDER BY p.creado_en DESC
        """),
        {"uid": uid, "fi": fecha_inicio, "ff": fecha_fin},
    ).fetchall()
    return [dict(r._mapping) for r in rows]


def _resumen_cobros(pagos: list) -> dict:
    total = sum(float(p["monto"]) for p in pagos)
    efectivo = sum(float(p["monto"]) for p in pagos if (p["metodo_pago"] or "").upper() == "EFECTIVO")
    qr = sum(float(p["monto"]) for p in pagos if (p["metodo_pago"] or "").upper() in ("QR", "QR CODE"))
    transferencia = sum(float(p["monto"]) for p in pagos if (p["metodo_pago"] or "").upper() == "TRANSFERENCIA")
    otros = total - efectivo - qr - transferencia
    return {
        "total_cobrado": total,
        "efectivo": efectivo,
        "qr": qr,
        "transferencia": transferencia,
        "otros": max(otros, 0),
        "cantidad_recibos": len(pagos),
    }


@router.get("/mi-panel")
def get_mi_panel_cajera(
    fecha: Optional[str] = Query(default=None, description="Fecha en formato YYYY-MM-DD (default: hoy)"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_CAJERA_PANEL_ROLES)),
):
    """Panel de Control del Cajero — cobros del operador para la fecha indicada (default: hoy)."""
    uid = current_user["user_id"]
    hoy = date.today()
    try:
        fecha_sel = date.fromisoformat(fecha) if fecha else hoy
    except ValueError:
        fecha_sel = hoy

    pagos_raw = _query_cobros_cajera(db, uid, fecha_sel, fecha_sel)

    # Serializar datetimes
    pagos = []
    for p in pagos_raw:
        pagos.append({
            "id": p["id"],
            "numero_recibo": p["numero_recibo"],
            "fecha_pago": p["fecha_pago"].isoformat() if p["fecha_pago"] else None,
            "creado_en": p["creado_en"].isoformat() if p["creado_en"] else None,
            "monto": float(p["monto"]),
            "metodo_pago": p["metodo_pago"] or "—",
            "concepto": p["concepto"] or "—",
            "estado": p["estado"] or "—",
            "nombre_completo": p["nombre_completo"],
            "cedula_identidad": p["cedula_identidad"] or "—",
            "carrera_nombre": p["carrera_nombre"],
        })

    resumen = _resumen_cobros(pagos_raw)
    nombre_cajera = _nombre_usuario(db, uid)

    return {
        "fecha": fecha_sel.isoformat(),
        "es_hoy": fecha_sel == hoy,
        "cajera": nombre_cajera,
        "resumen": resumen,
        "pagos": pagos,
    }


@router.get("/mis-reportes")
def get_mis_reportes_cajera(
    tipo_filtro: str = Query(default="diario", description="diario | semanal | personalizado"),
    fecha_inicio: Optional[str] = Query(default=None),
    fecha_fin: Optional[str] = Query(default=None),
    metodo_pago: Optional[str] = Query(default=None, description="EFECTIVO | QR | TRANSFERENCIA"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_CAJERA_PANEL_ROLES)),
):
    """Reporte de cobros del cajero por período (diario, semanal, personalizado)."""
    from datetime import timedelta
    uid = current_user["user_id"]
    hoy = date.today()

    if tipo_filtro == "semanal":
        fi = hoy - timedelta(days=hoy.weekday())   # lunes de esta semana
        ff = hoy
    elif tipo_filtro == "personalizado" and fecha_inicio and fecha_fin:
        try:
            fi = date.fromisoformat(fecha_inicio)
            ff = date.fromisoformat(fecha_fin)
        except ValueError:
            fi = ff = hoy
    else:
        # diario
        try:
            fi = ff = date.fromisoformat(fecha_inicio) if fecha_inicio else hoy
        except ValueError:
            fi = ff = hoy

    pagos_raw = _query_cobros_cajera(db, uid, fi, ff)

    # Filtrar por método de pago si se indicó
    if metodo_pago:
        mp_upper = metodo_pago.upper()
        pagos_raw = [p for p in pagos_raw if (p["metodo_pago"] or "").upper() == mp_upper]

    pagos = []
    for p in pagos_raw:
        pagos.append({
            "id": p["id"],
            "numero_recibo": p["numero_recibo"],
            "fecha_pago": p["fecha_pago"].isoformat() if p["fecha_pago"] else None,
            "creado_en": p["creado_en"].isoformat() if p["creado_en"] else None,
            "monto": float(p["monto"]),
            "metodo_pago": p["metodo_pago"] or "—",
            "concepto": p["concepto"] or "—",
            "estado": p["estado"] or "—",
            "nombre_completo": p["nombre_completo"],
            "cedula_identidad": p["cedula_identidad"] or "—",
            "carrera_nombre": p["carrera_nombre"],
        })

    resumen = _resumen_cobros(pagos_raw)
    nombre_cajera = _nombre_usuario(db, uid)

    return {
        "tipo_filtro": tipo_filtro,
        "fecha_inicio": fi.isoformat(),
        "fecha_fin": ff.isoformat(),
        "cajera": nombre_cajera,
        "resumen": resumen,
        "pagos": pagos,
    }


@router.get("/mis-reportes/exportar-pdf")
def exportar_mis_reportes_cajera_pdf(
    tipo_filtro: str = Query(default="diario"),
    fecha_inicio: Optional[str] = Query(default=None),
    fecha_fin: Optional[str] = Query(default=None),
    metodo_pago: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_CAJERA_PANEL_ROLES)),
) -> Response:
    """Genera y descarga el reporte de cobros de caja en PDF."""
    from app.services.reporte_cobros_cajera_pdf import generar_reporte_cobros_cajera_pdf
    from datetime import timedelta
    uid = current_user["user_id"]
    hoy = date.today()

    if tipo_filtro == "semanal":
        fi = hoy - timedelta(days=hoy.weekday())
        ff = hoy
    elif tipo_filtro == "personalizado" and fecha_inicio and fecha_fin:
        try:
            fi = date.fromisoformat(fecha_inicio)
            ff = date.fromisoformat(fecha_fin)
        except ValueError:
            fi = ff = hoy
    else:
        try:
            fi = ff = date.fromisoformat(fecha_inicio) if fecha_inicio else hoy
        except ValueError:
            fi = ff = hoy

    pagos_raw = _query_cobros_cajera(db, uid, fi, ff)
    if metodo_pago:
        mp_upper = metodo_pago.upper()
        pagos_raw = [p for p in pagos_raw if (p["metodo_pago"] or "").upper() == mp_upper]

    nombre_cajera = _nombre_usuario(db, uid)
    resumen = _resumen_cobros(pagos_raw)

    pagos_pdf = []
    for p in pagos_raw:
        pagos_pdf.append({
            "id": p["id"],
            "numero_recibo": p["numero_recibo"],
            "fecha_pago": p["fecha_pago"].isoformat() if p["fecha_pago"] else None,
            "creado_en": p["creado_en"].isoformat() if p["creado_en"] else None,
            "monto": float(p["monto"]),
            "metodo_pago": p["metodo_pago"] or "—",
            "concepto": p["concepto"] or "—",
            "estado": p["estado"] or "—",
            "nombre_completo": p["nombre_completo"],
            "cedula_identidad": p["cedula_identidad"] or "—",
            "carrera_nombre": p["carrera_nombre"],
        })

    datos_pdf = {
        "cajera": nombre_cajera,
        "tipo_filtro": tipo_filtro,
        "fecha_inicio": fi.isoformat(),
        "fecha_fin": ff.isoformat(),
        "generado_en": datetime.now().isoformat(),
        "resumen": resumen,
        "pagos": pagos_pdf,
    }

    pdf_bytes = generar_reporte_cobros_cajera_pdf(datos_pdf)
    filename = f"reporte_cobros_{fi.strftime('%Y%m%d')}_{ff.strftime('%Y%m%d')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class DeudaHistoricaItemIn(BaseModel):
    ci: str
    nombre_completo: Optional[str] = "—"
    carrera: Optional[str] = "—"
    gestion: Optional[str] = "—"
    estado_academico: Optional[str] = "INSCRITO"
    observacion: Optional[str] = ""
    monto_total: float


class DeudaHistoricaImportIn(BaseModel):
    items: list[DeudaHistoricaItemIn]


class DeudaHistoricaPagoIn(BaseModel):
    monto: float = Field(..., gt=0)


def _ensure_deudas_historicas_schema(db: Session) -> None:
    """Garantiza que la tabla sgetecba.deudas_historicas tenga todas las columnas requeridas."""
    cols = [
        "nro VARCHAR(30)",
        "codigo_estudiante VARCHAR(60)",
        "genero VARCHAR(20)",
        "telefono VARCHAR(40)",
        "correo VARCHAR(150)",
        "turno VARCHAR(40)",
        "regimen VARCHAR(40)",
        "plan_pago VARCHAR(60)",
        "cantidad_materias INTEGER",
        "deuda_pasada_2025 NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "saldo_1_2026 NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "saldo_2_2026 NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "observacion TEXT",
    ]
    for col_def in cols:
        db.execute(text(f"ALTER TABLE sgetecba.deudas_historicas ADD COLUMN IF NOT EXISTS {col_def}"))


@router.get("/deudas-historicas")
def listar_deudas_historicas(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    _ensure_deudas_historicas_schema(db)
    rows = db.execute(
        text("""
            SELECT dh.id, dh.estudiante_id, dh.nro, dh.codigo_estudiante, dh.ci, dh.nombre_completo,
                   dh.genero, dh.telefono, dh.correo, dh.carrera, dh.turno, dh.estado_academico,
                   dh.gestion, dh.regimen, dh.plan_pago, dh.cantidad_materias,
                   dh.deuda_pasada_2025, dh.saldo_1_2026, dh.saldo_2_2026,
                   dh.observacion, dh.monto_total, dh.monto_pagado, dh.saldo, dh.estado_deuda, dh.creado_en,
                   (
                       SELECT ppe.id
                       FROM sgetecba.plan_pago_items ppi
                       JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
                       WHERE ppi.deuda_historica_id = dh.id AND ppe.eliminado_en IS NULL
                       ORDER BY ppe.id DESC LIMIT 1
                   ) AS plan_asignado_id
            FROM sgetecba.deudas_historicas dh
            ORDER BY dh.saldo DESC, dh.nombre_completo ASC, dh.id DESC
        """)
    ).mappings().all()
    items = []
    for r in rows:
        d = dict(r)
        d["deuda_pasada_2025"] = float(d.get("deuda_pasada_2025") or 0)
        d["saldo_1_2026"] = float(d.get("saldo_1_2026") or 0)
        d["saldo_2_2026"] = float(d.get("saldo_2_2026") or 0)
        d["monto_total"] = float(d.get("monto_total") or 0)
        d["monto_pagado"] = float(d.get("monto_pagado") or 0)
        d["saldo"] = float(d.get("saldo") or 0)
        d["plan_asignado_id"] = int(d["plan_asignado_id"]) if d.get("plan_asignado_id") is not None else None
        items.append(d)
    return {"items": items}


@router.delete("/deudas-historicas")
def limpiar_deudas_historicas(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    res = db.execute(text("DELETE FROM sgetecba.deudas_historicas"))
    db.commit()
    return {"ok": True, "eliminados": res.rowcount or 0}


def _to_num_excel(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("Bs", "").replace(",", "").strip()
    try:
        return float(s)
    except Exception:
        return 0.0


def _to_str_excel(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _norm_header(val: Any) -> str:
    if val is None:
        return ""
    import unicodedata
    s = str(val).strip().upper()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return " ".join(s.split())


def _norm_name(val: Any) -> str:
    if val is None:
        return ""
    import unicodedata
    s = str(val).strip().upper()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return " ".join(s.split())


def _procesar_deudas_historicas_stream(
    db: Session,
    content: bytes,
    solo_con_deuda: bool = False,
    reemplazar: bool = True,
):
    """Genera eventos NDJSON con el progreso real de importación desde Excel."""
    import io
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        yield {"tipo": "error", "error": f"No se pudo leer el archivo .xlsx: {exc}"}
        return

    ws = wb.active
    all_rows = list(ws.iter_rows(values_only=True))
    if not all_rows:
        yield {"tipo": "error", "error": "La hoja de Excel no tiene filas."}
        return

    alias_map = {
        "nro": ("N°", "Nº", "NRO", "NO", "NUM", "NUMERO"),
        "codigo": ("CODIGO ESTUDIANTE", "CODIGO"),
        "nombre": ("NOMBRE COMPLETO", "ESTUDIANTE", "NOMBRE"),
        "ci": ("CI", "CEDULA DE IDENTIDAD", "CEDULA", "C.I."),
        "genero": ("GENERO", "SEXO"),
        "telefono": ("TELEFONO", "CELULAR", "TEL"),
        "correo": ("CORREO", "EMAIL", "CORREO ELECTRONICO"),
        "carrera": ("CARRERA",),
        "turno": ("TURNO",),
        "estado": ("ESTADO ACTUAL", "ESTADO ACADEMICO", "ESTADO"),
        "gestion": ("GESTION",),
        "regimen": ("REGIMEN",),
        "plan_pago": ("PLAN DE PAGO",),
        "materias": ("CANTIDAD DE MATERIAS", "CATIDAD DE MATERIAS", "MATERIAS"),
        "deuda_2025": ("DEUDA PASADA 2025", "DEUDA PASADA", "DEUDA ANTERIOR"),
        "saldo_1": ("SALDO POR COBRAR 1/2026", "SALDO 1/2026"),
        "saldo_2": ("SALDO POR COBRAR 2/2026", "SALDO 2/2026"),
        "total": ("TOTAL POR COBRAR GESTION 2026", "TOTAL POR COBRAR", "MONTO TOTAL", "MONTO TOTAL DEUDA"),
        "obs": ("OBSERVACION", "OBSERVACIONES"),
    }

    col_map: dict[str, int] = {}
    last_header_idx = -1
    for r_idx in range(min(15, len(all_rows))):
        row_vals = all_rows[r_idx]
        found_in_row = False
        for c_idx, cell_val in enumerate(row_vals):
            h = _norm_header(cell_val)
            if not h:
                continue
            for key, aliases in alias_map.items():
                if h in aliases:
                    col_map[key] = c_idx
                    found_in_row = True
        if found_in_row and ("ci" in col_map or "nombre" in col_map):
            last_header_idx = r_idx

    if last_header_idx < 0 or ("ci" not in col_map and "nombre" not in col_map):
        yield {
            "tipo": "error",
            "error": "No se detectaron columnas válidas (CEDULA DE IDENTIDAD / CI y NOMBRE COMPLETO) en las primeras 15 filas.",
        }
        return

    def _get(row: tuple, key: str) -> Any:
        idx = col_map.get(key)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    # Filtrar filas válidas de estudiantes antes de procesar para saber el total exacto
    candidate_rows: list[tuple[int, tuple]] = []
    for r_idx in range(last_header_idx + 1, len(all_rows)):
        row = all_rows[r_idx]
        if not row or not any(v is not None for v in row):
            continue
        ci_val = _to_str_excel(_get(row, "ci"))
        nom_val = _to_str_excel(_get(row, "nombre"))
        reg_val = _to_str_excel(_get(row, "regimen")).upper()
        if reg_val == "TOTAL" or nom_val.upper() == "TOTAL" or (not ci_val and not nom_val):
            continue
        candidate_rows.append((r_idx, row))

    total_filas = len(candidate_rows)
    yield {
        "tipo": "inicio",
        "total": total_filas,
        "procesados": 0,
        "porcentaje": 0,
        "mensaje": f"Emparejando estudiantes contra base de datos ({total_filas} registros)...",
    }

    est_rows = db.execute(
        text("SELECT id, TRIM(cedula_identidad) AS ci, nombre_completo FROM sgetecba.estudiantes WHERE eliminado_en IS NULL")
    ).mappings().all()
    est_by_ci: dict[str, tuple[int, str]] = {}
    est_by_ci_digits: dict[str, tuple[int, str]] = {}
    est_by_name: dict[str, tuple[int, str]] = {}
    for er in est_rows:
        eid = int(er["id"])
        enom = str(er["nombre_completo"] or "").strip()
        eci = _to_str_excel(er["ci"])
        if eci:
            est_by_ci[eci.upper()] = (eid, enom)
            digits = "".join(ch for ch in eci if ch.isdigit())
            if digits:
                est_by_ci_digits[digits] = (eid, enom)
        if enom:
            est_by_name[_norm_name(enom)] = (eid, enom)

    _ensure_deudas_historicas_schema(db)
    if reemplazar:
        db.execute(text("DELETE FROM sgetecba.deudas_historicas WHERE monto_pagado = 0"))

    insertados = 0
    emparejados = 0
    sin_vincular = 0
    con_deuda_count = 0
    sin_deuda_count = 0
    omitidos_sin_deuda = 0
    total_monto = 0.0

    insert_stmt = text("""
        INSERT INTO sgetecba.deudas_historicas (
            estudiante_id, nro, codigo_estudiante, ci, nombre_completo,
            genero, telefono, correo, carrera, turno, estado_academico,
            gestion, regimen, plan_pago, cantidad_materias,
            deuda_pasada_2025, saldo_1_2026, saldo_2_2026,
            observacion, monto_total, monto_pagado, saldo, estado_deuda
        )
        VALUES (
            :eid, :nro, :cod, :ci, :nombre,
            :genero, :tel, :correo, :carrera, :turno, :estado_acad,
            :gestion, :regimen, :plan_pago, :cant_mat,
            :d25, :s1, :s2,
            :obs, :monto, 0, :monto, :estado_deuda
        )
    """)
    batch: list[dict[str, Any]] = []

    for idx_pos, (r_idx, row) in enumerate(candidate_rows, start=1):
        ci_val = _to_str_excel(_get(row, "ci"))
        nom_val = _to_str_excel(_get(row, "nombre"))
        d25 = _to_num_excel(_get(row, "deuda_2025"))
        s1 = _to_num_excel(_get(row, "saldo_1"))
        s2 = _to_num_excel(_get(row, "saldo_2"))
        tot_raw = _get(row, "total")
        tot_val = _to_num_excel(tot_raw)
        if (tot_raw is None or tot_val == 0.0) and (d25 != 0.0 or s1 != 0.0 or s2 != 0.0):
            tot_val = round(d25 + s1 + s2, 2)

        if solo_con_deuda and tot_val <= 0:
            omitidos_sin_deuda += 1
            if idx_pos % 25 == 0 or idx_pos == total_filas:
                pct = round(idx_pos * 100 / total_filas) if total_filas > 0 else 100
                yield {
                    "tipo": "progreso",
                    "procesados": idx_pos,
                    "total": total_filas,
                    "porcentaje": pct,
                    "actual": nom_val or ci_val,
                    "ci": ci_val,
                }
            continue

        est_match = None
        if ci_val:
            est_match = est_by_ci.get(ci_val.upper())
            if not est_match:
                digits = "".join(ch for ch in ci_val if ch.isdigit())
                if digits:
                    est_match = est_by_ci_digits.get(digits)
        if not est_match and nom_val:
            est_match = est_by_name.get(_norm_name(nom_val))

        est_id = est_match[0] if est_match else None
        if est_id:
            emparejados += 1
        else:
            sin_vincular += 1

        if not nom_val and est_match:
            nom_val = est_match[1]

        obs_val = _to_str_excel(_get(row, "obs"))
        mat_num = _to_num_excel(_get(row, "materias"))
        mat_int = int(mat_num) if mat_num > 0 else None

        if tot_val > 0:
            con_deuda_count += 1
            estado_deuda = "PENDIENTE"
        else:
            sin_deuda_count += 1
            estado_deuda = "AL_DIA"

        batch.append({
            "eid": est_id,
            "nro": (_to_str_excel(_get(row, "nro")) or str(idx_pos))[:30],
            "cod": _to_str_excel(_get(row, "codigo"))[:60] or None,
            "ci": (ci_val or f"SIN-CI-{r_idx + 1}")[:40],
            "nombre": (nom_val or "—")[:200],
            "genero": _to_str_excel(_get(row, "genero"))[:20] or None,
            "tel": _to_str_excel(_get(row, "telefono"))[:40] or None,
            "correo": _to_str_excel(_get(row, "correo"))[:150] or None,
            "carrera": (_to_str_excel(_get(row, "carrera")) or "—")[:150],
            "turno": _to_str_excel(_get(row, "turno"))[:40] or None,
            "estado_acad": (_to_str_excel(_get(row, "estado")) or "INSCRITO").upper()[:40],
            "gestion": (_to_str_excel(_get(row, "gestion")) or "—")[:40],
            "regimen": _to_str_excel(_get(row, "regimen"))[:40] or None,
            "plan_pago": _to_str_excel(_get(row, "plan_pago"))[:60] or None,
            "cant_mat": mat_int,
            "d25": d25,
            "s1": s1,
            "s2": s2,
            "obs": obs_val,
            "monto": tot_val,
            "estado_deuda": estado_deuda,
        })
        insertados += 1
        total_monto += tot_val

        if len(batch) >= 25 or idx_pos == total_filas:
            if batch:
                db.execute(insert_stmt, batch)
                batch.clear()
            pct = round(idx_pos * 100 / total_filas) if total_filas > 0 else 100
            yield {
                "tipo": "progreso",
                "procesados": idx_pos,
                "total": total_filas,
                "porcentaje": pct,
                "actual": nom_val or ci_val,
                "ci": ci_val,
            }

    if batch:
        db.execute(insert_stmt, batch)
        batch.clear()

    db.commit()
    yield {
        "tipo": "fin",
        "resultado": {
            "ok": True,
            "insertados": insertados,
            "emparejados": emparejados,
            "sin_vincular": sin_vincular,
            "con_deuda": con_deuda_count,
            "sin_deuda": sin_deuda_count,
            "omitidos_sin_deuda": omitidos_sin_deuda,
            "total_monto": round(total_monto, 2),
        },
    }


@router.post("/deudas-historicas/importar-excel", status_code=status.HTTP_201_CREATED)
async def importar_deudas_historicas_excel(
    file: UploadFile = File(...),
    solo_con_deuda: bool = Query(default=False),
    reemplazar: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    """Importa el archivo .xlsx de deudas históricas."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo Excel está vacío.")

    resultado_final = None
    for ev in _procesar_deudas_historicas_stream(db, content, solo_con_deuda=solo_con_deuda, reemplazar=reemplazar):
        if ev.get("tipo") == "error":
            raise HTTPException(status_code=400, detail=ev.get("error", "Error al procesar Excel."))
        if ev.get("tipo") == "fin":
            resultado_final = ev.get("resultado")
    return resultado_final or {"ok": False}


@router.post("/deudas-historicas/importar-excel-progreso")
async def importar_deudas_historicas_excel_progreso(
    file: UploadFile = File(...),
    solo_con_deuda: bool = Query(default=False),
    reemplazar: bool = Query(default=True),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
) -> StreamingResponse:
    """Importa deudas históricas transmitiendo progreso en tiempo real (NDJSON)."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo Excel está vacío.")

    def generador():
        db = SessionLocal()
        try:
            for ev in _procesar_deudas_historicas_stream(
                db, content, solo_con_deuda=solo_con_deuda, reemplazar=reemplazar
            ):
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except Exception as exc:
            db.rollback()
            yield json.dumps({"tipo": "error", "error": f"Error general al importar: {exc}"}, ensure_ascii=False) + "\n"
        finally:
            db.close()

    return StreamingResponse(
        generador(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/deudas-historicas/importar", status_code=status.HTTP_201_CREATED)
def importar_deudas_historicas(
    payload: DeudaHistoricaImportIn,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    insertados = 0
    for it in payload.items:
        ci_clean = str(it.ci or "").strip()
        if not ci_clean:
            continue
        est = db.execute(
            text("SELECT id, nombre_completo FROM sgetecba.estudiantes WHERE TRIM(cedula_identidad) = :ci AND eliminado_en IS NULL LIMIT 1"),
            {"ci": ci_clean},
        ).mappings().first()
        est_id = est["id"] if est else None
        nombre = (it.nombre_completo or "").strip()
        if (not nombre or nombre == "—") and est:
            nombre = est["nombre_completo"]
        monto = float(it.monto_total or 0)
        db.execute(
            text("""
                INSERT INTO sgetecba.deudas_historicas
                    (estudiante_id, ci, nombre_completo, carrera, gestion, estado_academico, observacion, monto_total, monto_pagado, saldo, estado_deuda)
                VALUES
                    (:eid, :ci, :nombre, :carrera, :gestion, :estado_acad, :obs, :monto, 0, :monto, 'PENDIENTE')
            """),
            {
                "eid": est_id,
                "ci": ci_clean,
                "nombre": nombre or "—",
                "carrera": (it.carrera or "—").strip(),
                "gestion": (it.gestion or "—").strip(),
                "estado_acad": (it.estado_academico or "INSCRITO").strip().upper(),
                "obs": (it.observacion or "").strip(),
                "monto": monto,
            },
        )
        insertados += 1
    db.commit()
    return {"ok": True, "insertados": insertados}


@router.post("/deudas-historicas/{deuda_id}/pagar")
def pagar_deuda_historica(
    deuda_id: int,
    payload: DeudaHistoricaPagoIn,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CAJERA_ALLOWED_ROLES)),
):
    _ensure_deudas_historicas_schema(db)
    row = db.execute(
        text("""
            SELECT id, monto_total, monto_pagado, COALESCE(monto_pagado_directo, 0) AS monto_pagado_directo, saldo
            FROM sgetecba.deudas_historicas WHERE id = :id
        """),
        {"id": deuda_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Deuda histórica no encontrada.")
    plan_vinculado = db.execute(
        text("""
            SELECT ppe.id
            FROM sgetecba.plan_pago_items ppi
            JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
            WHERE ppi.deuda_historica_id = :id AND ppe.eliminado_en IS NULL
            ORDER BY ppe.id DESC LIMIT 1
        """),
        {"id": deuda_id},
    ).scalar()
    if plan_vinculado:
        raise HTTPException(
            status_code=409,
            detail=f"Esta deuda ya está incluida en el Plan de Pagos N° {plan_vinculado}. Registrá el cobro desde ese plan.",
        )
    saldo_actual = float(row["saldo"] or 0)
    if saldo_actual <= 0.01:
        raise HTTPException(status_code=400, detail="Esta deuda histórica ya está completamente pagada.")
    pago = min(float(payload.monto), saldo_actual)
    base_directo = max(float(row["monto_pagado_directo"] or 0), float(row["monto_pagado"] or 0))
    db.execute(
        text("""
            UPDATE sgetecba.deudas_historicas
            SET monto_pagado_directo = :directo, actualizado_en = NOW()
            WHERE id = :id
        """),
        {"directo": base_directo + pago, "id": deuda_id},
    )
    _sync_deudas_historicas(db, [deuda_id])
    upd = db.execute(
        text("SELECT saldo, estado_deuda, monto_pagado FROM sgetecba.deudas_historicas WHERE id = :id"),
        {"id": deuda_id},
    ).mappings().first()
    db.commit()
    return {
        "ok": True,
        "saldo": float(upd["saldo"] or 0) if upd else 0.0,
        "monto_pagado": float(upd["monto_pagado"] or 0) if upd else 0.0,
        "estado_deuda": upd["estado_deuda"] if upd else "PENDIENTE",
    }

