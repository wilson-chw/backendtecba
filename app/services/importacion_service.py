from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.core.text import repair_mojibake


@dataclass
class ImportResult:
    tipo: str
    carreras:      int = 0
    asignaturas:   int = 0
    estudiantes:   int = 0
    inscripciones: int = 0
    asistencias:   int = 0
    usuarios:      int = 0
    advertencias:  list[str] = field(default_factory=list)
    errores:       list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errores) == 0


GENERO_MAP = {"F": "FEMENINO", "M": "MASCULINO"}

ESTADOS_ESTUDIANTE = [
    ("INSCRITO",   "Inscrito"),
    ("ABANDONO",   "Abandono"),
    ("INACTIVO",   "Inactivo"),
    ("PROGRAMADO", "Programado"),
]

ESTADOS_ASISTENCIA = [
    ("PRESENTE",  "Presente"),
    ("FALTA",     "Falta"),
    ("RETRASO",   "Retraso"),
    ("LICENCIA",  "Licencia"),
    ("ABANDONO",  "Abandono"),
    ("INACTIVO",  "Inactivo"),
    ("ACTIVO",    "Activo"),
]

TURNOS = [
    ("MAN", "Mañana"),
    ("TAR", "Tarde"),
    ("NOC", "Noche"),
]

# Valores sucios que vienen del sistema origen → valor normalizado en BD
ESTADO_ASISTENCIA_ALIAS: dict[str, str] = {
    "activo": "presente",
}

ROL_EXCEL_MAP = {
    "ADMIN": "ADMIN",
    "USER":  "ASISTENTE_ACADEMICO",
}

BATCH_SIZE = 500


def _str(val: Any) -> str | None:
    if val is None:
        return None
    s = repair_mojibake(str(val).strip())
    # Limpiar \n que vienen de algunas celdas del Excel origen
    s = s.replace("\n", " ").replace("\r", " ").strip()
    if s.endswith(".0") and s[:-2].lstrip("-").isdigit():
        s = s[:-2]
    return s or None


def _parse_fecha(val: Any) -> date | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()[:10]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _leer_hoja(wb: Any, nombre: str) -> list[dict]:
    if nombre not in wb.sheetnames:
        return []
    ws = wb[nombre]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [
        repair_mojibake(str(h).strip()) if h is not None else f"col_{i}"
        for i, h in enumerate(rows[0])
    ]
    return [
        dict(zip(headers, row))
        for row in rows[1:]
        if any(c is not None for c in row)
    ]


def _ensure_catalogos(
    db: Session,
) -> tuple[dict[str, int], dict[str, int], dict[str, int], dict[str, int]]:
    for codigo, nombre in [("F", "FEMENINO"), ("M", "MASCULINO")]:
        db.execute(text(
            "INSERT INTO sgetecba.generos (codigo, nombre) VALUES (:c, :n) ON CONFLICT (codigo) DO NOTHING"
        ), {"c": codigo, "n": nombre})

    for codigo, nombre in ESTADOS_ESTUDIANTE:
        db.execute(text(
            "INSERT INTO sgetecba.estados_estudiante (codigo, nombre) VALUES (:c, :n) ON CONFLICT (codigo) DO NOTHING"
        ), {"c": codigo, "n": nombre})

    for codigo, nombre in ESTADOS_ASISTENCIA:
        db.execute(text(
            "INSERT INTO sgetecba.estados_asistencia (codigo, nombre) VALUES (:c, :n) ON CONFLICT (codigo) DO NOTHING"
        ), {"c": codigo, "n": nombre})

    for codigo, nombre in TURNOS:
        db.execute(text(
            "INSERT INTO sgetecba.turnos (codigo, nombre) VALUES (:c, :n) ON CONFLICT (codigo) DO NOTHING"
        ), {"c": codigo, "n": nombre})

    db.flush()

    generos: dict[str, int] = {
        r[0]: r[1]
        for r in db.execute(text("SELECT nombre, id FROM sgetecba.generos")).all()
    }
    estados_est: dict[str, int] = {
        r[0].lower(): r[1]
        for r in db.execute(text("SELECT nombre, id FROM sgetecba.estados_estudiante")).all()
    }
    estados_asi: dict[str, int] = {
        r[0].lower(): r[1]
        for r in db.execute(text("SELECT nombre, id FROM sgetecba.estados_asistencia")).all()
    }
    turnos: dict[str, int] = {
        r[0].lower(): r[1]
        for r in db.execute(text("SELECT nombre, id FROM sgetecba.turnos")).all()
    }
    return generos, estados_est, estados_asi, turnos


def _get_or_create_modalidad(db: Session, tipo: str) -> int | None:
    codigo = tipo.upper()
    if codigo not in ("ANUAL", "SEMESTRAL", "MODULAR"):
        return None
    return db.execute(
        text("SELECT id FROM sgetecba.modalidades_academicas WHERE codigo = :c LIMIT 1"),
        {"c": codigo},
    ).scalar_one_or_none()


def _get_or_create_periodo(db: Session, modalidad_id: int | None, tipo: str) -> int | None:
    if not modalidad_id:
        return None
    codigo = f"IMP-{tipo[:3].upper()}"
    existing = db.execute(
        text("SELECT id FROM sgetecba.periodos_academicos WHERE codigo = :c AND eliminado_en IS NULL LIMIT 1"),
        {"c": codigo},
    ).scalar_one_or_none()
    if existing:
        return existing
    new_id = db.execute(text("""
        INSERT INTO sgetecba.periodos_academicos
            (codigo, nombre, modalidad_academica_id, actual, activo)
        VALUES (:codigo, :nombre, :mid, false, true)
        RETURNING id
    """), {
        "codigo": codigo,
        "nombre": f"Período importado {tipo}",
        "mid": modalidad_id,
    }).scalar_one()
    db.flush()
    return new_id


def _importar_carreras(
    db: Session,
    rows: list[dict],
    result: ImportResult,
) -> dict[str, int]:
    for row in rows:
        codigo = _str(row.get("Codigo"))
        nombre = _str(row.get("Nombre"))
        duracion = row.get("Duracion")
        if not codigo or not nombre:
            continue
        db.execute(text("""
            INSERT INTO sgetecba.carreras (codigo, nombre, duracion)
            VALUES (:codigo, :nombre, :duracion)
            ON CONFLICT (codigo) DO UPDATE
                SET nombre   = EXCLUDED.nombre,
                    duracion = EXCLUDED.duracion
        """), {
            "codigo": codigo,
            "nombre": nombre,
            "duracion": int(duracion) if duracion else None,
        })
        result.carreras += 1

    db.flush()

    return {
        r[0]: r[1]
        for r in db.execute(text("SELECT codigo, id FROM sgetecba.carreras")).all()
    }


def _importar_asignaturas(
    db: Session,
    rows: list[dict],
    carreras_map: dict[str, int],
    turnos_map: dict[str, int],
    modalidad_id: int | None,
    periodo_id: int | None,
    result: ImportResult,
) -> dict[str, int]:
    """
    Retorna oferta_map con dos claves por oferta:
      - upper(nombre)|lower(turno)   ← usado por _importar_asistencias (nombre exacto)
      - codigo|turno_raw             ← usado por _importar_inscripciones
    """
    if not modalidad_id or not periodo_id:
        result.advertencias.append(
            "Modalidad/período no encontrado: las ofertas se crearán sin período académico."
        )

    oferta_map: dict[str, int] = {}

    # Deduplicar filas del Excel antes de tocar la BD
    seen: set[tuple] = set()

    for row in rows:
        codigo = _str(row.get("Codigo"))
        nombre = _str(row.get("Nombre"))
        dia = _str(row.get("Dia"))
        cod_carrera = _str(row.get("Codigo_Carrera"))
        turno_raw = _str(row.get("Turno"))

        if not codigo or not nombre:
            continue

        dedup_key = (codigo, (cod_carrera or ""), (turno_raw or ""), (dia or ""))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        if not modalidad_id or not periodo_id:
            oferta_map[f"{codigo}|{turno_raw or ''}"] = -1
            oferta_map[f"{nombre.upper()}|{(turno_raw or '').lower()}"] = -1
            continue

        carrera_id = carreras_map.get(cod_carrera) if cod_carrera else None
        turno_id = turnos_map.get((turno_raw or "").lower()) if turno_raw else None

        db.execute(text("""
            INSERT INTO sgetecba.asignaturas (codigo, nombre, nombre_normalizado)
            VALUES (:codigo, :nombre, :nombre_norm)
            ON CONFLICT (codigo) DO UPDATE
                SET nombre            = EXCLUDED.nombre,
                    nombre_normalizado = EXCLUDED.nombre_normalizado
        """), {
            "codigo": codigo,
            "nombre": nombre,
            "nombre_norm": nombre.upper().strip(),
        })
        db.flush()

        asig_id = db.execute(
            text("SELECT id FROM sgetecba.asignaturas WHERE codigo = :c"),
            {"c": codigo},
        ).scalar_one()

        existing = db.execute(text("""
            SELECT id FROM sgetecba.ofertas_asignaturas
            WHERE asignatura_id = :aid
              AND carrera_id IS NOT DISTINCT FROM :cid
              AND turno_id IS NOT DISTINCT FROM :tid
              AND periodo_academico_id = :pid
              AND nombre_dia IS NOT DISTINCT FROM :dia
              AND eliminado_en IS NULL
        """), {
            "aid": asig_id, "cid": carrera_id, "tid": turno_id,
            "pid": periodo_id, "dia": dia,
        }).scalar_one_or_none()

        if existing:
            oferta_id = existing
        else:
            oferta_id = db.execute(text("""
                INSERT INTO sgetecba.ofertas_asignaturas
                    (asignatura_id, carrera_id, turno_id, nombre_dia,
                     modalidad_academica_id, periodo_academico_id)
                VALUES (:aid, :cid, :tid, :dia, :mid, :pid)
                RETURNING id
            """), {
                "aid": asig_id, "cid": carrera_id, "tid": turno_id,
                "dia": dia, "mid": modalidad_id, "pid": periodo_id,
            }).scalar_one()
            result.asignaturas += 1

        # Clave por código (para inscripciones)
        oferta_map[f"{codigo}|{turno_raw or ''}"] = oferta_id
        # Clave por nombre upper (para asistencias — match exacto, sin LIKE)
        oferta_map[f"{nombre.upper()}|{(turno_raw or '').lower()}"] = oferta_id

    db.flush()
    return oferta_map


def _importar_estudiantes(
    db: Session,
    rows: list[dict],
    generos: dict[str, int],
    estados_est: dict[str, int],
    result: ImportResult,
) -> dict[str, int]:
    """
    Retorna cod_map: COD_ESTUDIANTE → estudiante.id

    Manejo de conflicto COD duplicado entre archivos:
    Si un COD_ESTUDIANTE ya existe en cod_map (viene de un import anterior en la
    misma sesión) pero con distinta CI, ambos estudiantes se insertan por CI
    y se reporta advertencia. El cod_map conserva el primero registrado.
    """
    cod_map: dict[str, int] = {}

    for row in rows:
        cod = _str(row.get("COD_ESTUDIANTE"))
        cedula = _str(row.get("CEDULA"))
        nombres = _str(row.get("NOMBRES"))
        paterno = _str(row.get("PATERNO"))
        materno = _str(row.get("MATERNO"))
        genero_raw = _str(row.get("GENERO"))
        telefono = _str(row.get("TELEFONO"))
        correo = _str(row.get("CORREO"))
        estado_raw = _str(row.get("ESTADO"))

        if not cedula and not cod:
            result.advertencias.append(
                "Estudiante sin CI ni código ignorado: "
                f"{paterno} {materno} {nombres}"
            )
            continue

        genero_nombre = GENERO_MAP.get(genero_raw or "")
        genero_id = generos.get(genero_nombre) if genero_nombre else None
        estado_id = estados_est.get((estado_raw or "").lower())

        existing_id: int | None = None
        if cedula:
            existing_id = db.execute(
                text("""
                    SELECT id FROM sgetecba.estudiantes
                    WHERE cedula_identidad = :ci AND eliminado_en IS NULL
                    LIMIT 1
                """),
                {"ci": cedula},
            ).scalar_one_or_none()

        if existing_id:
            estudiante_id = existing_id
        else:
            estudiante_id = db.execute(text("""
                INSERT INTO sgetecba.estudiantes
                    (cedula_identidad, nombres, apellido_paterno, apellido_materno,
                     genero_id, phone, correo, estado_estudiante_id, activo)
                VALUES
                    (:ci, :nombres, :paterno, :materno,
                     :genero_id, :telefono, :correo, :estado_id, true)
                RETURNING id
            """), {
                "ci": cedula, "nombres": nombres, "paterno": paterno,
                "materno": materno, "genero_id": genero_id,
                "telefono": telefono, "correo": correo, "estado_id": estado_id,
            }).scalar_one()
            result.estudiantes += 1

        if cod:
            if cod in cod_map and cod_map[cod] != estudiante_id:
                result.advertencias.append(
                    f"COD_ESTUDIANTE '{cod}' duplicado entre archivos: "
                    f"se conserva el primer registro (id={cod_map[cod]}). "
                    f"El segundo (CI={cedula}) se insertó pero no hereda el código."
                )
            else:
                cod_map[cod] = estudiante_id

    db.flush()
    return cod_map


def _importar_inscripciones(
    db: Session,
    rows: list[dict],
    cod_est_map: dict[str, int],
    oferta_map: dict[str, int],
    result: ImportResult,
) -> None:
    batch: list[dict] = []

    def _flush_batch() -> None:
        if not batch:
            return
        db.execute(text("""
            INSERT INTO sgetecba.inscripciones
                (estudiante_id, oferta_asignatura_id, fecha_inscripcion,
                 codigo_estudiante_origen, cedula_identidad_origen, activo)
            SELECT
                v.eid, v.oid, v.fecha, v.cod, v.ci, true
            FROM (VALUES
                (:eid, :oid, :fecha, :cod, :ci)
            ) AS v(eid, oid, fecha, cod, ci)
            WHERE NOT EXISTS (
                SELECT 1 FROM sgetecba.inscripciones i
                WHERE i.estudiante_id          = v.eid
                  AND i.oferta_asignatura_id   = v.oid
                  AND i.eliminado_en IS NULL
            )
        """), batch)
        result.inscripciones += len(batch)
        batch.clear()

    for row in rows:
        cod_est = _str(row.get("COD_ESTUDIANTE"))
        cod_materia = _str(row.get("COD_MATERIA"))
        turno_materia = _str(row.get("TURNO_MATERIA"))
        fecha = _parse_fecha(row.get("FECHA_REGISTRO"))
        cedula = _str(row.get("CEDULA"))

        estudiante_id = cod_est_map.get(cod_est) if cod_est else None
        if not estudiante_id and cedula:
            estudiante_id = db.execute(
                text("""
                    SELECT id FROM sgetecba.estudiantes
                    WHERE cedula_identidad = :ci AND eliminado_en IS NULL
                    LIMIT 1
                """),
                {"ci": cedula},
            ).scalar_one_or_none()

        if not estudiante_id:
            result.advertencias.append(
                f"Inscripción sin estudiante: cod={cod_est}, materia={cod_materia}"
            )
            continue

        oferta_id = (
            oferta_map.get(f"{cod_materia}|{turno_materia or ''}")
            or oferta_map.get(f"{cod_materia}|")
        ) if cod_materia else None

        if not oferta_id or oferta_id == -1:
            result.advertencias.append(
                f"Inscripción sin oferta: cod={cod_est}, materia={cod_materia}, turno={turno_materia}"
            )
            continue

        batch.append({
            "eid": estudiante_id,
            "oid": oferta_id,
            "fecha": fecha,
            "cod": cod_est,
            "ci": cedula,
        })

        if len(batch) >= BATCH_SIZE:
            _flush_batch()
            db.flush()

    _flush_batch()
    db.flush()


def _build_oferta_cache_asistencias(
    db: Session,
    oferta_map: dict[str, int],
) -> dict[str, int]:
    """
    Construye un dict {upper(nombre_asig)|lower(turno): oferta_id} cargando
    TODA la tabla ofertas_asignaturas + asignaturas de una sola query.
    Esto elimina los 81K SELECTs con LIKE del loop de asistencias.
    Combina lo que ya importamos (oferta_map) con lo que ya existía en BD.
    """
    cache: dict[str, int] = {}

    rows = db.execute(text("""
        SELECT
            UPPER(a.nombre)          AS nombre_upper,
            LOWER(t.nombre)          AS turno_lower,
            oa.id                    AS oferta_id
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        WHERE oa.eliminado_en IS NULL
    """)).all()

    for nombre_upper, turno_lower, oferta_id in rows:
        key_con_turno = f"{nombre_upper}|{turno_lower or ''}"
        key_sin_turno = f"{nombre_upper}|"
        cache[key_con_turno] = oferta_id
        if key_sin_turno not in cache:
            cache[key_sin_turno] = oferta_id

    # Incorporar también las entradas del oferta_map del import actual
    # (clave nombre_upper|turno_lower ya vienen así desde _importar_asignaturas)
    for k, v in oferta_map.items():
        if v != -1 and k not in cache:
            cache[k] = v

    return cache


def _importar_asistencias(
    db: Session,
    rows: list[dict],
    cod_est_map: dict[str, int],
    estados_asi: dict[str, int],
    turnos_map: dict[str, int],
    oferta_map: dict[str, int],
    result: ImportResult,
) -> None:
    # Pre-cargar cache de ofertas: 1 sola query para toda la tabla
    oferta_cache = _build_oferta_cache_asistencias(db, oferta_map)

    # Pre-cargar sesiones ya existentes: evitar SELECTs repetidos en el loop
    sesion_cache: dict[tuple[int, date], int] = {}
    sesion_rows = db.execute(text("""
        SELECT oferta_asignatura_id, fecha_clase, id
        FROM sgetecba.sesiones_asistencia
        WHERE eliminado_en IS NULL
    """)).all()
    for oid, fec, sid in sesion_rows:
        sesion_cache[(oid, fec)] = sid

    # Pre-cargar detalles ya existentes: evitar duplicados sin SELECT por fila
    existentes: set[tuple[int, int]] = set()
    det_rows = db.execute(text("""
        SELECT sesion_asistencia_id, estudiante_id
        FROM sgetecba.detalle_asistencia
        WHERE eliminado_en IS NULL
    """)).all()
    for sid, eid in det_rows:
        existentes.add((sid, eid))

    # Pre-cargar inscripciones: (estudiante_id, oferta_id) → inscripcion_id
    insc_cache: dict[tuple[int, int], int | None] = {}
    insc_rows = db.execute(text("""
        SELECT estudiante_id, oferta_asignatura_id, id
        FROM sgetecba.inscripciones
        WHERE eliminado_en IS NULL
    """)).all()
    for eid, oid, iid in insc_rows:
        insc_cache[(eid, oid)] = iid

    nuevas_sesiones: list[dict] = []
    batch_detalle: list[dict] = []

    def _flush_detalle() -> None:
        if not batch_detalle:
            return
        db.execute(text("""
            INSERT INTO sgetecba.detalle_asistencia
                (sesion_asistencia_id, inscripcion_id, estudiante_id, estado_asistencia_id)
            VALUES (:sid, :iid, :eid, :eaid)
        """), batch_detalle)
        result.asistencias += len(batch_detalle)
        batch_detalle.clear()

    for row in rows:
        fecha = _parse_fecha(row.get("FECHA"))
        cod_est = _str(row.get("CODIGO"))
        nombre_asig = _str(row.get("ASIGNATURA"))
        estado_raw = _str(row.get("ESTADO_ASISTENCIA"))
        turno_raw = _str(row.get("TURNO_ASIGNATURA"))

        if not fecha or not cod_est or not nombre_asig:
            continue

        # Resolver estudiante
        estudiante_id = cod_est_map.get(cod_est)
        if not estudiante_id:
            cedula = _str(row.get("CI"))
            if cedula:
                estudiante_id = db.execute(
                    text("""
                        SELECT id FROM sgetecba.estudiantes
                        WHERE cedula_identidad = :ci AND eliminado_en IS NULL
                        LIMIT 1
                    """),
                    {"ci": cedula},
                ).scalar_one_or_none()
                if estudiante_id:
                    cod_est_map[cod_est] = estudiante_id

        if not estudiante_id:
            continue

        # Resolver oferta — lookup en cache por nombre exacto (UPPER) + turno
        turno_lower = (turno_raw or "").lower()
        nombre_upper = nombre_asig.upper()
        oferta_id = (
            oferta_cache.get(f"{nombre_upper}|{turno_lower}")
            or oferta_cache.get(f"{nombre_upper}|")
        )
        if not oferta_id:
            continue

        # Normalizar estado: alias de valores sucios del origen
        estado_normalizado = (estado_raw or "").strip().lower()
        estado_normalizado = ESTADO_ASISTENCIA_ALIAS.get(estado_normalizado, estado_normalizado)
        estado_id = estados_asi.get(estado_normalizado)

        # Resolver/crear sesión
        sesion_key = (oferta_id, fecha)
        if sesion_key not in sesion_cache:
            new_sesion = db.execute(text("""
                INSERT INTO sgetecba.sesiones_asistencia
                    (oferta_asignatura_id, fecha_clase, estado_sesion)
                VALUES (:oid, :fecha, 'CERRADA')
                RETURNING id
            """), {"oid": oferta_id, "fecha": fecha}).scalar_one()
            sesion_cache[sesion_key] = new_sesion
            nuevas_sesiones.append({"id": new_sesion})

        sesion_id = sesion_cache[sesion_key]

        # Verificar duplicado con set en memoria
        det_key = (sesion_id, estudiante_id)
        if det_key in existentes:
            continue
        existentes.add(det_key)

        # Resolver inscripción del cache
        insc_id = insc_cache.get((estudiante_id, oferta_id))

        batch_detalle.append({
            "sid":  sesion_id,
            "iid":  insc_id,
            "eid":  estudiante_id,
            "eaid": estado_id,
        })

        if len(batch_detalle) >= BATCH_SIZE:
            _flush_detalle()
            db.flush()

    _flush_detalle()
    db.flush()


def _importar_usuarios(
    db: Session,
    rows: list[dict],
    result: ImportResult,
) -> None:
    for row in rows:
        nombre_usuario = _str(row.get("USUARIO (ID)"))
        password_raw = row.get("PASSWORD")
        nombre_completo = _str(row.get("NOMBRE"))
        rol_excel = _str(row.get("ROL (ADMIN/USER)"))

        if not nombre_usuario or password_raw is None:
            continue

        password_str = _str(password_raw)
        if not password_str:
            continue

        rol_code = ROL_EXCEL_MAP.get((rol_excel or "").upper(), "ASISTENTE_ACADEMICO")

        rol_id = db.execute(
            text("SELECT id FROM sgetecba.roles WHERE codigo = :c LIMIT 1"),
            {"c": rol_code},
        ).scalar_one_or_none()

        if not rol_id:
            result.advertencias.append(
                f"Rol '{rol_code}' no encontrado para usuario {nombre_usuario}"
            )
            continue

        existing = db.execute(
            text("""
                SELECT id FROM sgetecba.usuarios
                WHERE UPPER(nombre_usuario) = UPPER(:u) AND eliminado_en IS NULL
                LIMIT 1
            """),
            {"u": nombre_usuario},
        ).scalar_one_or_none()

        if existing:
            continue

        nuevo_id = db.execute(text("""
            INSERT INTO sgetecba.usuarios
                (nombre_usuario, nombre_completo, hash_contrasena, activo)
            VALUES (:login, :nombre, :hash, true)
            RETURNING id
        """), {
            "login": nombre_usuario,
            "nombre": nombre_completo or nombre_usuario,
            "hash": get_password_hash(password_str),
        }).scalar_one()

        db.execute(text("""
            INSERT INTO sgetecba.usuario_roles (usuario_id, rol_id)
            VALUES (:uid, :rid)
        """), {"uid": nuevo_id, "rid": rol_id})

        result.usuarios += 1

    db.flush()


def importar_excel(db: Session, file_bytes: bytes, filename: str) -> ImportResult:
    import openpyxl

    nombre_upper = filename.upper()
    if "MODULAR" in nombre_upper:
        tipo = "MODULAR"
    elif "SEMESTRAL" in nombre_upper:
        tipo = "SEMESTRAL"
    elif "ANUAL" in nombre_upper:
        tipo = "ANUAL"
    else:
        tipo = "DESCONOCIDO"

    result = ImportResult(tipo=tipo)

    try:
        wb = openpyxl.load_workbook(
            io.BytesIO(file_bytes),
            read_only=True,
            data_only=True,
        )

        generos, estados_est, estados_asi, turnos_map = _ensure_catalogos(db)

        modalidad_id = _get_or_create_modalidad(db, tipo)
        periodo_id = _get_or_create_periodo(db, modalidad_id, tipo)

        carreras_rows = _leer_hoja(wb, "Carreras")
        carreras_map = _importar_carreras(db, carreras_rows, result)

        asig_rows = _leer_hoja(wb, "Asignaturas")
        oferta_map = _importar_asignaturas(
            db, asig_rows, carreras_map, turnos_map, modalidad_id, periodo_id, result
        )

        est_rows = _leer_hoja(wb, "Estudiantes")
        cod_est_map = _importar_estudiantes(db, est_rows, generos, estados_est, result)

        # Enriquecer cod_est_map con códigos ya insertados en imports previos
        for r in db.execute(text("""
            SELECT DISTINCT ON (codigo_estudiante_origen) codigo_estudiante_origen, estudiante_id
            FROM sgetecba.inscripciones
            WHERE codigo_estudiante_origen IS NOT NULL AND eliminado_en IS NULL
        """)).all():
            if r[0] not in cod_est_map:
                cod_est_map[r[0]] = r[1]

        mat_rows = _leer_hoja(wb, "Matriculaciones")
        _importar_inscripciones(db, mat_rows, cod_est_map, oferta_map, result)

        asi_rows = _leer_hoja(wb, "Asistencia")
        _importar_asistencias(
            db, asi_rows, cod_est_map, estados_asi, turnos_map, oferta_map, result
        )

        usr_rows = _leer_hoja(wb, "Usuarios")
        _importar_usuarios(db, usr_rows, result)

        db.commit()

    except Exception as e:
        db.rollback()
        result.errores.append(f"Error fatal: {str(e)}")

    return result
