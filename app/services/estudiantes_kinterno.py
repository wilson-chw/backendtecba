"""Registro masivo de estudiantes desde el Excel histórico `kinterno`.

El mismo Excel que se usa para cargar notas contiene los datos personales de
cada estudiante (columnas `ci_student`, `name_student`, `first_student`,
`second_student`, etc.). Este servicio los extrae, informa cuántos no existen
en `sgetecba.estudiantes` y permite registrarlos en bloque, vinculando luego
las notas históricas que estaban sin `estudiante_id`.
"""

from __future__ import annotations

import io
import re
from collections import Counter
from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel
from sqlalchemy import text
from sqlalchemy.orm import Session

# Códigos de carrera del sistema legado -> códigos actuales de sgetecba.carreras
_MAPA_CARRERA_LEGACY: dict[str, str] = {
    "SIS": "SIS",
    "ELE": "ELE",
    "TEL": "TEL",
    "DIS": "DGR",
    "DIG": "DGR",
    "CPV": "CPV",
    "ING": "IDI",
    "FIS": "FIS",
    "RAX": "RXR",
    "ENF": "ENF",
    "ADM": "ADE",
    "COM": "CIA",
    "CIA": "CIA",
    "MCA": "MKT",
    "MKT": "MKT",
    "CON": "CGE",
    "COG": "CGE",
    "ECI": "EIN",
    "AUT": "AIN",
    "GMA": "GMA",
    "GPG": "GPG",
    "CCI": "CCI",
}

_ESTADO_POR_ACTIVE: dict[str, str] = {
    "0": "INACTIVO",
    "1": "ACTIVO",
    "2": "PENDIENTE_MATRICULA",
    "3": "ABANDONO",
    "4": "EGRESADO",
}
_ESTADOS_TITULACION = {"4", "5", "6"}
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def _texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _parsear_fecha(valor: object) -> date | None:
    if valor is None or _texto(valor) == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, (int, float)):
        try:
            convertido = from_excel(valor)
            return convertido.date() if isinstance(convertido, datetime) else convertido
        except Exception:  # noqa: BLE001
            return None
    txt = _texto(valor)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(txt[:10], fmt).date()
        except ValueError:
            continue
    return None


def _anio(valor: object) -> int | None:
    txt = _texto(valor).replace(",", ".")
    if not txt:
        return None
    try:
        numero = int(float(txt))
    except (TypeError, ValueError):
        return None
    return numero if 1900 <= numero <= 2200 else None


def _es_si(valor: object) -> bool:
    return _texto(valor).upper() in {"SI", "SÍ", "1", "TRUE", "VERDADERO"}


def _email_valido(valor: object) -> str | None:
    txt = _texto(valor)
    if not txt:
        return None
    for parte in re.split(r"[,;\s]+", txt):
        candidato = parte.strip().strip("<>")
        if candidato and len(candidato) <= 254 and _EMAIL_RE.match(candidato):
            return candidato
    return None


def _carrera_legacy(codigo_estudiante: str | None, codprog: str | None) -> str | None:
    codigo = (codigo_estudiante or "").strip().upper()
    prefijo = codigo.split("-", 1)[0].strip() if "-" in codigo else ""
    if prefijo in _MAPA_CARRERA_LEGACY:
        return _MAPA_CARRERA_LEGACY[prefijo]
    coincidencia = re.search(r"P35\d*([A-Z]+)", (codprog or "").strip().upper())
    if coincidencia:
        return _MAPA_CARRERA_LEGACY.get(coincidencia.group(1))
    return None


def _estado_legacy(active: object, titulacion: object) -> str:
    if _texto(titulacion) in _ESTADOS_TITULACION:
        return "TITULADO"
    return _ESTADO_POR_ACTIVE.get(_texto(active), "PENDIENTE_MATRICULA")


def parsear_estudiantes_kinterno(raw: bytes) -> list[dict[str, Any]]:
    """Extrae estudiantes únicos por CI desde el Excel kinterno."""
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            "No se pudo leer el archivo Excel. Verifica que sea un .xlsx válido."
        ) from exc

    try:
        ws = wb.active
        if ws is None:
            raise ValueError("El archivo Excel no tiene hojas.")
        rows = ws.iter_rows(values_only=True)
        try:
            cabecera = next(rows)
        except StopIteration as exc:
            raise ValueError("El archivo Excel está vacío.") from exc

        nombres = [_texto(celda).lower() for celda in cabecera]
        idx = {nombre: i for i, nombre in enumerate(nombres) if nombre}
        if "ci_student" not in idx and "ci" not in idx and "cedula" not in idx:
            raise ValueError(
                "El archivo no contiene la columna de cédula (ci_student) del Excel kinterno."
            )
        if "name_student" not in idx:
            raise ValueError(
                "El archivo no contiene datos de estudiantes (name_student, first_student, second_student). "
                "Usa el Excel kinterno completo para registrar estudiantes."
            )

        alumnos: dict[str, dict[str, Any]] = {}
        for row in rows:
            if not row or all(_texto(valor) == "" for valor in row):
                continue

            def valor_columna(nombre: str, _row: tuple = row) -> object:
                i = idx.get(nombre)
                if i is None or i >= len(_row):
                    return None
                return _row[i]

            ci = _texto(
                valor_columna("ci_student")
                or valor_columna("ci")
                or valor_columna("cedula")
                or valor_columna("cedula_identidad")
            )
            if not ci:
                continue

            nombre = _texto(valor_columna("name_student"))
            apellido_paterno = _texto(valor_columna("first_student"))
            apellido_materno = _texto(valor_columna("second_student"))

            registro: dict[str, Any] = {
                "ci": ci,
                "nombres": nombre,
                "apellido_paterno": apellido_paterno or None,
                "apellido_materno": apellido_materno or None,
                "nombre_mostrar": " ".join(
                    parte for parte in (nombre, apellido_paterno, apellido_materno) if parte
                ),
                "codigo_estudiante": _texto(valor_columna("cod_student")) or None,
                "codprog": _texto(valor_columna("codprog_student")) or None,
                "telefono": _texto(valor_columna("phone_student")) or None,
                "email": _texto(valor_columna("email_student")) or None,
                "email_tecba": _texto(valor_columna("email_tecba")) or None,
                "genero": _texto(valor_columna("gender_student")).upper() or None,
                "fecha_nacimiento": _parsear_fecha(valor_columna("birthday_student")),
                "emision_ci": (_texto(valor_columna("placeci_student")) or "")[:10] or None,
                "direccion": _texto(valor_columna("street_student")) or None,
                "nombre_colegio": _texto(valor_columna("school_student")) or None,
                "tipo_colegio": (_texto(valor_columna("typeschool_student")) or "")[:20] or None,
                "ciudad_colegio": _texto(valor_columna("cityschool_student")) or None,
                "anio_bachiller": _anio(valor_columna("yearschool_student")),
                "anio_diploma": _anio(valor_columna("yearemition_student")),
                "es_bth": _es_si(valor_columna("bth_student")),
                "apoderado_nombre": _texto(valor_columna("namefather_student")) or None,
                "apoderado_relacion": _texto(valor_columna("relationfather_student")) or None,
                "apoderado_direccion": _texto(valor_columna("streetfather_student")) or None,
                "apoderado_ci": _texto(valor_columna("cifather_student")) or None,
                "apoderado_telefono": _texto(valor_columna("phonefather_student")) or None,
                "active_legacy": _texto(valor_columna("active_student")),
                "titulacion": _texto(valor_columna("titulacion_student")),
                "convalidacion": _texto(valor_columna("convalidation_student")),
                "cod_staff": _texto(valor_columna("cod_staff")) or None,
            }

            existente = alumnos.get(ci)
            if existente is None:
                alumnos[ci] = registro
            else:
                for clave, valor in registro.items():
                    if not existente.get(clave) and valor:
                        existente[clave] = valor
    finally:
        wb.close()

    if not alumnos:
        raise ValueError("El Excel no contiene estudiantes válidos para registrar.")
    return list(alumnos.values())


def _catalogos(db: Session) -> tuple[dict[str, int], dict[str, int], dict[str, int], dict[str, str]]:
    carreras = {
        str(r[1]).strip().upper(): (int(r[0]), str(r[2]))
        for r in db.execute(
            text(
                "SELECT id, codigo, nombre FROM sgetecba.carreras "
                "WHERE eliminado_en IS NULL AND codigo IS NOT NULL"
            )
        ).all()
    }
    carreras_id = {codigo: datos[0] for codigo, datos in carreras.items()}
    carreras_nombre = {codigo: datos[1] for codigo, datos in carreras.items()}
    estados = {
        str(r[1]).strip().upper(): int(r[0])
        for r in db.execute(
            text("SELECT id, codigo FROM sgetecba.estados_estudiante")
        ).all()
    }
    generos = {
        str(r[1]).strip().upper(): int(r[0])
        for r in db.execute(
            text("SELECT id, codigo FROM sgetecba.generos WHERE activo = TRUE")
        ).all()
    }
    return carreras_id, estados, generos, carreras_nombre


def _cis_registrados(db: Session) -> set[str]:
    return {
        _texto(r[0])
        for r in db.execute(
            text(
                "SELECT cedula_identidad FROM sgetecba.estudiantes "
                "WHERE eliminado_en IS NULL AND cedula_identidad IS NOT NULL"
            )
        ).all()
        if _texto(r[0])
    }


def previsualizar_estudiantes_kinterno(db: Session, estudiantes: list[dict[str, Any]]) -> dict[str, Any]:
    existentes = _cis_registrados(db)
    faltantes = [e for e in estudiantes if e["ci"] not in existentes]
    carreras_id, _, _, carreras_nombre = _catalogos(db)

    notas_por_ci = {
        _texto(r[0]): int(r[1])
        for r in db.execute(
            text(
                "SELECT TRIM(ci_student), COUNT(*) FROM sgetecba.notas_finales "
                "WHERE eliminado_en IS NULL AND estudiante_id IS NULL "
                "GROUP BY TRIM(ci_student)"
            )
        ).all()
    }

    por_carrera: Counter[str] = Counter()
    por_estado: Counter[str] = Counter()
    for e in faltantes:
        cod_carrera = _carrera_legacy(e["codigo_estudiante"], e["codprog"])
        nombre_carrera = carreras_nombre.get(cod_carrera or "", "Sin carrera")
        e["carrera_codigo"] = cod_carrera
        e["carrera_nombre"] = nombre_carrera
        e["estado_codigo"] = _estado_legacy(e["active_legacy"], e["titulacion"])
        por_carrera[nombre_carrera] += 1
        por_estado[e["estado_codigo"]] += 1

    return {
        "total_estudiantes": len(estudiantes),
        "ya_registrados": len(estudiantes) - len(faltantes),
        "no_registrados": len(faltantes),
        "notas_sin_estudiante": sum(notas_por_ci.get(e["ci"], 0) for e in faltantes),
        "por_carrera": [{"carrera": k, "cantidad": v} for k, v in por_carrera.most_common()],
        "por_estado": [{"estado": k, "cantidad": v} for k, v in por_estado.most_common()],
        "muestra": [
            {
                "ci": e["ci"],
                "nombre": e["nombre_mostrar"],
                "codigo_estudiante": e["codigo_estudiante"],
                "carrera": e["carrera_nombre"],
                "estado": e["estado_codigo"],
            }
            for e in faltantes[:15]
        ],
    }


def registrar_estudiantes_kinterno(
    db: Session,
    estudiantes: list[dict[str, Any]],
    usuario_id: int | None = None,
) -> dict[str, Any]:
    existentes = _cis_registrados(db)
    faltantes = [e for e in estudiantes if e["ci"] not in existentes]
    carreras_id, estados_id, generos_id, _ = _catalogos(db)

    codigos_usados = {
        str(r[0]).strip().upper()
        for r in db.execute(
            text(
                "SELECT codigo_estudiante FROM sgetecba.estudiantes "
                "WHERE eliminado_en IS NULL AND codigo_estudiante IS NOT NULL"
            )
        ).all()
        if r[0]
    }

    genero_map = {"M": generos_id.get("M"), "F": generos_id.get("F")}
    genero_default = generos_id.get("NI")
    estado_default = estados_id.get("PENDIENTE_MATRICULA")

    codigos_omitidos = 0
    errores: list[str] = []
    filas: list[dict[str, Any]] = []

    for e in faltantes:
        if not e["nombres"]:
            errores.append(f"CI {e['ci']}: sin nombres, se omite.")
            continue

        cod_carrera = _carrera_legacy(e["codigo_estudiante"], e["codprog"])
        carrera_id = carreras_id.get(cod_carrera or "")
        estado_codigo = _estado_legacy(e["active_legacy"], e["titulacion"])
        estado_id = estados_id.get(estado_codigo) or estado_default

        codigo_original = (e["codigo_estudiante"] or "").strip().upper() or None
        codigo = codigo_original
        if codigo and codigo in codigos_usados:
            codigos_omitidos += 1
            codigo = None
        elif codigo:
            codigos_usados.add(codigo)

        email_personal = _email_valido(e["email"])
        email_inst = _email_valido(e["email_tecba"])

        observacion_partes = ["Importado desde Excel kinterno"]
        if e["codprog"]:
            observacion_partes.append(f"codprog: {e['codprog']}")
        if e["cod_staff"]:
            observacion_partes.append(f"asesor: {e['cod_staff']}")
        if (e["convalidacion"] or "").upper() == "SI":
            observacion_partes.append("convalidación: SI")
        if codigo_original and codigo is None:
            observacion_partes.append(f"código original duplicado: {codigo_original}")

        filas.append({
            "cedula_identidad": e["ci"],
            "emision_ci": e["emision_ci"],
            "codigo_estudiante": codigo,
            "nombres": e["nombres"],
            "apellido_paterno": e["apellido_paterno"],
            "apellido_materno": e["apellido_materno"],
            "genero_id": genero_map.get((e["genero"] or "").upper(), genero_default),
            "phone": e["telefono"],
            "correo": email_personal or email_inst,
            "correo_institucional": email_inst,
            "estado_estudiante_id": estado_id,
            "observacion": "; ".join(observacion_partes),
            "activo": True,
            "fecha_nacimiento": e["fecha_nacimiento"],
            "direccion": e["direccion"],
            "nombre_colegio": e["nombre_colegio"],
            "tipo_colegio": e["tipo_colegio"],
            "ciudad_colegio": e["ciudad_colegio"],
            "anio_bachiller": e["anio_bachiller"],
            "anio_diploma": e["anio_diploma"],
            "es_bth": e["es_bth"],
            "apoderado_nombre": e["apoderado_nombre"],
            "apoderado_relacion": e["apoderado_relacion"],
            "apoderado_direccion": e["apoderado_direccion"],
            "apoderado_ci": e["apoderado_ci"],
            "apoderado_telefono": e["apoderado_telefono"],
            "carrera_id": carrera_id,
            "carrera_preinscripcion_id": carrera_id,
            "tipo_inscripcion": "NUEVO",
            "registrado_por_id": usuario_id,
        })

    insertados = 0
    if filas:
        columnas = tuple(filas[0].keys())
        for inicio in range(0, len(filas), 200):
            lote = filas[inicio:inicio + 200]
            placeholders: list[str] = []
            params: dict[str, Any] = {}
            for j, fila in enumerate(lote):
                placeholders.append("(" + ", ".join(f":{col}{j}" for col in columnas) + ")")
                for col in columnas:
                    params[f"{col}{j}"] = fila[col]
            res = db.execute(
                text(
                    f"INSERT INTO sgetecba.estudiantes ({', '.join(columnas)}) "
                    f"VALUES {', '.join(placeholders)} ON CONFLICT DO NOTHING"
                ),
                params,
            )
            insertados += res.rowcount or 0

    res_notas = db.execute(text("""
        UPDATE sgetecba.notas_finales nf
        SET estudiante_id = e.id
        FROM (
            SELECT MIN(id) AS id, TRIM(cedula_identidad) AS ci
            FROM sgetecba.estudiantes
            WHERE eliminado_en IS NULL AND cedula_identidad IS NOT NULL
            GROUP BY TRIM(cedula_identidad)
        ) e
        WHERE nf.eliminado_en IS NULL
          AND nf.estudiante_id IS NULL
          AND TRIM(nf.ci_student) = e.ci
    """))
    notas_vinculadas = res_notas.rowcount or 0
    db.commit()

    return {
        "ok": True,
        "total_estudiantes": len(estudiantes),
        "ya_registrados": len(estudiantes) - len(faltantes),
        "creados": insertados,
        "codigos_omitidos": codigos_omitidos,
        "notas_vinculadas": notas_vinculadas,
        "errores": errores[:20],
    }
