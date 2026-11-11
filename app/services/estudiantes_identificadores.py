import re
import unicodedata
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def _slug(texto: str | None) -> str:
    valor = (texto or "").strip().lower()
    valor = unicodedata.normalize("NFD", valor)
    valor = "".join(c for c in valor if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", valor)


def _clean_apellido(val: str | None) -> str:
    cleaned = _slug(val)
    if cleaned in {"", "no", "notiene", "sp", "sinpaterno", "null", "ninguno"}:
        return ""
    return cleaned.split()[0] if cleaned else ""


def _codigo_carrera(db: Session, carrera_id: int | None) -> str:
    if not carrera_id:
        return "GEN"
    codigo = db.execute(
        text("""
            SELECT codigo
            FROM sgetecba.carreras
            WHERE id = :carrera_id AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"carrera_id": carrera_id},
    ).scalar()
    return (str(codigo).strip().upper() if codigo else "GEN") or "GEN"


def _codigo_carrera_email(db: Session, carrera_id: int | None) -> str:
    """Devuelve el código corto en minúsculas para el correo institucional.

    Ejemplos: COM (comercio), SIS (sistemas), ADM (administración), ENF (enfermería),
    CON (contaduría), FIS (fisioterapia), RXR (rayos x), DGR (diseño), ING (inglés), etc.
    """
    if not carrera_id:
        return "gen"
    row = db.execute(
        text("""
            SELECT codigo, nombre
            FROM sgetecba.carreras
            WHERE id = :carrera_id AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"carrera_id": carrera_id},
    ).mappings().first()
    if not row:
        return "gen"

    nombre = _slug(row.get("nombre"))
    if "comercio" in nombre:
        return "com"
    if "sistema" in nombre:
        return "sis"
    if "empresa" in nombre or "administracion" in nombre:
        return "adm"
    if "contadur" in nombre:
        return "con"
    if "enfermer" in nombre:
        return "enf"
    if "fisioterap" in nombre:
        return "fis"
    if "rayos" in nombre or "radiolog" in nombre:
        return "rxr"
    if "disen" in nombre:
        return "dgr"
    if "ingles" in nombre:
        return "ing"
    if "electron" in nombre:
        return "ele"
    if "automat" in nombre:
        return "aut"
    if "construc" in nombre:
        return "civ"
    if "mercado" in nombre or "mkt" in nombre:
        return "mkt"
    if "telecom" in nombre:
        return "tel"
    if "petroleo" in nombre or "gas" in nombre:
        return "gpg"
    if "ambiente" in nombre:
        return "gma"

    cod = _slug(row.get("codigo"))
    return cod[:3] if cod else "gen"


def _siguiente_correlativo(db: Session, anio: int) -> int:
    sufijo = f"{anio % 100:02d}"
    codigos = db.execute(
        text("""
            SELECT codigo_estudiante
            FROM sgetecba.estudiantes
            WHERE eliminado_en IS NULL
              AND codigo_estudiante IS NOT NULL
              AND UPPER(codigo_estudiante) ~ ('^[A-Z]+-' || :sufijo || '[0-9]{3}$')
        """),
        {"sufijo": sufijo},
    ).scalars().all()

    maximo = 0
    for codigo in codigos:
        coincidencia = re.search(r"(\d{3})$", str(codigo).upper())
        if coincidencia:
            maximo = max(maximo, int(coincidencia.group(1)))
    return maximo + 1


def generar_identificadores(
    db: Session,
    *,
    carrera_id: int | None,
    nombres: str | None,
    apellido_paterno: str | None,
    apellido_materno: str | None,
    anio_ingreso: int | None = None,
    bloquear: bool = False,
) -> dict[str, Any]:
    """Genera código y correo institucional con el formato oficial solicitado por TECBA.

    Código: <código carrera>-<AA><NNN> (ej: COM-26001, SIS-26001)
    Correo: <apellido paterno o materno><nombres>.<código carrera><AA>@tecba.edu.bo
    Ejemplo: cayonataly.com25@tecba.edu.bo
    """
    anio = int(anio_ingreso or date.today().year)
    sufijo = f"{anio % 100:02d}"
    codigo_carrera = _codigo_carrera(db, carrera_id)

    if bloquear:
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:clave))"),
            {"clave": f"estudiante-codigo-{anio}"},
        )

    correlativo = _siguiente_correlativo(db, anio)
    codigo = f"{codigo_carrera}-{sufijo}{correlativo:03d}"

    ap = _clean_apellido(apellido_paterno)
    am = _clean_apellido(apellido_materno)
    apellido = ap or am

    nombres_clean = (nombres or "").strip().split()
    primer_nombre = _slug(nombres_clean[0]) if nombres_clean else ""
    segundo_nombre = _slug(nombres_clean[1]) if len(nombres_clean) > 1 else ""

    if apellido:
        identificador = f"{apellido}{primer_nombre}"
    else:
        identificador = f"{primer_nombre}{segundo_nombre}" or "contacto"

    cod_car_email = _codigo_carrera_email(db, carrera_id)
    correo_institucional = f"{identificador}.{cod_car_email}{sufijo}@tecba.edu.bo"

    return {
        "codigo_estudiante": codigo,
        "correo_institucional": correo_institucional,
        "anio_ingreso": anio,
    }
