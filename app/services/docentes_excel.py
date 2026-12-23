from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

COLUMNAS: list[tuple[str, str, int]] = [
    ("codigo_docente", "Código docente", 18),
    ("nombres", "Nombres", 26),
    ("apellidos", "Apellidos", 26),
    ("cedula_identidad", "Cédula de identidad", 18),
    ("emision_ci", "Expedido", 14),
    ("phone", "Teléfono", 16),
    ("correo", "Correo electrónico", 30),
    ("profesion", "Profesión", 26),
    ("activo", "Activo", 10),
]

_NARANJA = "DC661F"
_FILL_HEADER = PatternFill("solid", fgColor=_NARANJA)
_FONT_HEADER = Font(bold=True, color="FFFFFF", size=10)
_FONT_BODY = Font(size=10)
_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)

_HEADER_ALIASES = {
    "codigo": "codigo_docente",
    "carnet": "cedula_identidad",
    "ci": "cedula_identidad",
    "cedula": "cedula_identidad",
    "documento": "cedula_identidad",
    "expedido": "emision_ci",
    "expedicion": "emision_ci",
    "celular": "phone",
    "telefono celular": "phone",
    "email": "correo",
    "correo": "correo",
    "profesion": "profesion",
    "estado": "activo",
}


def _norm(value: Any) -> str:
    text_value = "" if value is None else str(value).strip()
    text_value = unicodedata.normalize("NFKD", text_value)
    text_value = "".join(ch for ch in text_value if not unicodedata.combining(ch))
    text_value = re.sub(r"[^a-z0-9]+", " ", text_value.lower())
    return re.sub(r"\s+", " ", text_value).strip()


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text_value = str(value).strip()
    return text_value or None


def _parse_bool(value: Any, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    text_value = _norm(value)
    if text_value in {"si", "sí", "1", "true", "verdadero", "x"}:
        return True
    if text_value in {"no", "0", "false", "falso"}:
        return False
    return default


def _header_values() -> list[str]:
    return [header for _, header, _ in COLUMNAS]


def _style_sheet(ws, headers: list[str], widths: list[int]) -> None:
    for index, (header, width) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=1, column=index, value=header)
        cell.fill = _FILL_HEADER
        cell.font = _FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def _save_workbook(wb: Workbook) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def generar_plantilla_docentes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Docentes"
    _style_sheet(ws, _header_values(), [width for _, _, width in COLUMNAS])

    ws_inst = wb.create_sheet("Instrucciones")
    ws_inst.column_dimensions["A"].width = 105
    instrucciones = [
        "INSTRUCCIONES PARA COMPLETAR EL FORMATO DE DOCENTES",
        "",
        "1. Complete una fila por docente en la hoja 'Docentes'.",
        "2. No modifique ni elimine los encabezados de la primera fila.",
        "3. Son obligatorios: Nombres, Apellidos, Cédula de identidad y Correo electrónico.",
        "4. 'Expedido' corresponde al lugar de emisión del carnet (ejemplo: CB, LP, OR).",
        "5. El campo Activo acepta SI o NO.",
        "6. El Código docente es opcional; si se completa, no debe repetirse.",
        "7. El docente ingresa con su correo institucional como usuario; la contraseña inicial es ese mismo correo y puede cambiarla en su panel Mi perfil.",
        "8. Las cédulas, códigos o correos duplicados serán rechazados y se informarán al finalizar.",
        "9. Guarde el archivo en formato .xlsx antes de importarlo.",
    ]
    for row_index, texto in enumerate(instrucciones, start=1):
        cell = ws_inst.cell(row=row_index, column=1, value=texto)
        cell.font = Font(bold=row_index == 1, size=11 if row_index == 1 else 10, color="0F172A")
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    return _save_workbook(wb)


def exportar_docentes_excel(db: Session) -> bytes:
    rows = db.execute(
        text("""
            SELECT
                d.codigo_docente,
                d.nombres,
                d.apellidos,
                d.cedula_identidad,
                d.emision_ci,
                d.phone,
                d.correo::text AS correo,
                d.profesion,
                d.activo
            FROM sgetecba.docentes d
            WHERE d.eliminado_en IS NULL
            ORDER BY d.apellidos, d.nombres, d.id
        """)
    ).mappings().all()

    wb = Workbook()
    ws = wb.active
    ws.title = "Docentes"
    _style_sheet(ws, _header_values(), [width for _, _, width in COLUMNAS])

    for row_index, row in enumerate(rows, start=2):
        values = [
            row.get("codigo_docente"),
            row.get("nombres"),
            row.get("apellidos"),
            row.get("cedula_identidad"),
            row.get("emision_ci"),
            row.get("phone"),
            row.get("correo"),
            row.get("profesion"),
            "SI" if row.get("activo") else "NO",
        ]
        for col_index, value in enumerate(values, start=1):
            cell = ws.cell(row=row_index, column=col_index, value=value)
            cell.font = _FONT_BODY
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS))}{ws.max_row}"
    return _save_workbook(wb)


def _header_lookup() -> dict[str, str]:
    lookup = {_norm(header): key for key, header, _ in COLUMNAS}
    lookup.update({_norm(alias): key for alias, key in _HEADER_ALIASES.items()})
    return lookup


def importar_docentes_excel(db: Session, file_bytes: bytes) -> dict[str, Any]:
    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError("No se pudo leer el archivo. Asegurate de que sea un Excel .xlsx válido.") from exc

    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    header_row = next(rows_iter, None)
    if not header_row:
        raise ValueError("El archivo está vacío o no tiene encabezados.")

    lookup = _header_lookup()
    column_map: dict[str, int] = {}
    for index, header in enumerate(header_row):
        key = lookup.get(_norm(header))
        if key and key not in column_map:
            column_map[key] = index

    obligatorias = ["nombres", "apellidos", "cedula_identidad"]
    etiquetas = {key: header for key, header, _ in COLUMNAS}
    faltantes = [key for key in obligatorias if key not in column_map]
    if faltantes:
        raise ValueError(
            "Faltan columnas obligatorias: "
            + ", ".join(etiquetas.get(key, key) for key in faltantes)
        )

    def valor(row: tuple[Any, ...], key: str) -> Any:
        index = column_map.get(key)
        if index is None or index >= len(row):
            return None
        return row[index]

    from app.core.security import get_password_hash

    rol_row = db.execute(
        text("SELECT id FROM sgetecba.roles WHERE codigo = 'DOCENTE' LIMIT 1")
    ).first()
    rol_docente_id = rol_row[0] if rol_row else None

    creados = 0
    errores: list[str] = []
    total = 0

    for row_index, row in enumerate(rows_iter, start=2):
        if not row or not any(cell not in (None, "") for cell in row):
            continue
        total += 1
        try:
            nombres = _text(valor(row, "nombres"))
            apellidos = _text(valor(row, "apellidos"))
            cedula = _text(valor(row, "cedula_identidad"))
            if not nombres:
                raise ValueError("Los nombres son obligatorios.")
            if not apellidos:
                raise ValueError("Los apellidos son obligatorios.")
            if not cedula:
                raise ValueError("La cédula de identidad es obligatoria.")

            cedula = cedula.strip()
            codigo = _text(valor(row, "codigo_docente"))
            codigo_doc = codigo.strip().upper() if codigo else None
            correo = _text(valor(row, "correo"))
            if not correo:
                raise ValueError("El correo electrónico es obligatorio para el acceso docente.")
            correo = correo.strip().lower().replace("\xa0", "").strip()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", correo):
                raise ValueError("El correo electrónico no tiene un formato válido.")

            # El acceso docente usa el correo institucional como usuario y
            # contraseña inicial (luego el docente puede cambiarla en Mi perfil).
            nombre_usuario = correo
            clave_acceso = correo
            nombre_completo = f"{nombres} {apellidos}".strip()

            # Buscar o crear usuario en sgetecba.usuarios (por usuario o por correo)
            u_row = db.execute(
                text("""
                    SELECT id, hash_contrasena FROM sgetecba.usuarios
                    WHERE eliminado_en IS NULL
                      AND (UPPER(nombre_usuario) = UPPER(:u) OR LOWER(correo) = LOWER(:correo))
                    ORDER BY CASE WHEN UPPER(nombre_usuario) = UPPER(:u) THEN 0 ELSE 1 END, id
                    LIMIT 1
                """),
                {"u": nombre_usuario, "correo": correo},
            ).first()

            # Evitar colisión de correo/usuario en sgetecba.usuarios
            correo_usuario = correo
            uid_existente = u_row[0] if u_row else 0
            if correo_usuario:
                colision_u = db.execute(
                    text("""
                        SELECT id FROM sgetecba.usuarios
                        WHERE (LOWER(correo) = :c OR UPPER(nombre_usuario) = UPPER(:u))
                          AND id != :uid AND eliminado_en IS NULL
                        LIMIT 1
                    """),
                    {"c": correo_usuario, "u": nombre_usuario, "uid": uid_existente},
                ).first()
                if colision_u:
                    raise ValueError("El correo ya está asociado a otra cuenta de usuario.")

            if u_row:
                usuario_id = u_row[0]
                password_hash = get_password_hash(clave_acceso, rounds=10)
                db.execute(
                    text("""
                        UPDATE sgetecba.usuarios
                        SET nombre_usuario = :nombre_usuario,
                            nombre_completo = :nom,
                            correo = COALESCE(:correo, correo),
                            hash_contrasena = :hp,
                            activo = TRUE,
                            eliminado_en = NULL,
                            actualizado_en = now()
                        WHERE id = :uid
                    """),
                    {
                        "nombre_usuario": nombre_usuario,
                        "nom": nombre_completo,
                        "correo": correo_usuario,
                        "hp": password_hash,
                        "uid": usuario_id,
                    },
                )
            else:
                password_hash = get_password_hash(clave_acceso, rounds=10)
                res_u = db.execute(
                    text("""
                        INSERT INTO sgetecba.usuarios
                            (nombre_usuario, nombre_completo, correo, hash_contrasena, activo, creado_en, actualizado_en)
                        VALUES
                            (:nombre_usuario, :nombre_completo, :correo, :hash_contrasena, TRUE, now(), now())
                        RETURNING id
                    """),
                    {
                        "nombre_usuario": nombre_usuario,
                        "nombre_completo": nombre_completo,
                        "correo": correo_usuario,
                        "hash_contrasena": password_hash,
                    },
                )
                usuario_id = res_u.scalar_one()

            # Asignar rol DOCENTE
            if rol_docente_id:
                db.execute(
                    text("""
                        INSERT INTO sgetecba.usuario_roles (usuario_id, rol_id, creado_en)
                        VALUES (:usuario_id, :rol_id, now())
                        ON CONFLICT DO NOTHING
                    """),
                    {"usuario_id": usuario_id, "rol_id": rol_docente_id},
                )

            # Buscar si ya existe la ficha docente (por cédula o por código)
            doc_existente = db.execute(
                text("""
                    SELECT id FROM sgetecba.docentes
                    WHERE cedula_identidad = :ci
                       OR (codigo_docente IS NOT NULL AND codigo_docente = :cod)
                    LIMIT 1
                """),
                {"ci": cedula, "cod": codigo_doc},
            ).first()

            # Evitar colisión de correo en sgetecba.docentes
            correo_docente = correo
            if correo_docente:
                colision_d = db.execute(
                    text("SELECT id FROM sgetecba.docentes WHERE LOWER(correo) = :c AND id != :did LIMIT 1"),
                    {"c": correo_docente, "did": doc_existente[0] if doc_existente else 0},
                ).first()
                if colision_d:
                    raise ValueError("El correo ya está asociado a otro docente.")

            if doc_existente:
                db.execute(
                    text("""
                        UPDATE sgetecba.docentes
                        SET codigo_docente = :codigo_docente,
                            nombres = :nombres,
                            apellidos = :apellidos,
                            cedula_identidad = :cedula_identidad,
                            emision_ci = :emision_ci,
                            phone = :phone,
                            correo = COALESCE(:correo, correo),
                            profesion = :profesion,
                            usuario_id = :usuario_id,
                            activo = :activo,
                            eliminado_en = NULL,
                            actualizado_en = now()
                        WHERE id = :id
                    """),
                    {
                        "id": doc_existente[0],
                        "codigo_docente": codigo_doc,
                        "nombres": nombres,
                        "apellidos": apellidos,
                        "cedula_identidad": cedula,
                        "emision_ci": _text(valor(row, "emision_ci")),
                        "phone": _text(valor(row, "phone")),
                        "correo": correo_docente,
                        "profesion": _text(valor(row, "profesion")),
                        "usuario_id": usuario_id,
                        "activo": _parse_bool(valor(row, "activo"), True),
                    },
                )
            else:
                db.execute(
                    text("""
                        INSERT INTO sgetecba.docentes
                            (codigo_docente, nombres, apellidos, cedula_identidad,
                             emision_ci, phone, correo, profesion, usuario_id, activo,
                             creado_en, actualizado_en)
                        VALUES
                            (:codigo_docente, :nombres, :apellidos, :cedula_identidad,
                             :emision_ci, :phone, :correo, :profesion, :usuario_id, :activo,
                             now(), now())
                    """),
                    {
                        "codigo_docente": codigo_doc,
                        "nombres": nombres,
                        "apellidos": apellidos,
                        "cedula_identidad": cedula,
                        "emision_ci": _text(valor(row, "emision_ci")),
                        "phone": _text(valor(row, "phone")),
                        "correo": correo_docente,
                        "profesion": _text(valor(row, "profesion")),
                        "usuario_id": usuario_id,
                        "activo": _parse_bool(valor(row, "activo"), True),
                    },
                )

            db.commit()
            creados += 1
        except ValueError as exc:
            db.rollback()
            errores.append(f"Fila {row_index}: {exc}")
        except IntegrityError as exc:
            db.rollback()
            errores.append(
                f"Fila {row_index}: error de restricción única ({exc.orig})."
            )
        except Exception as exc:
            db.rollback()
            errores.append(f"Fila {row_index}: no se pudo guardar ({exc}).")

    return {
        "ok": len(errores) == 0,
        "total": total,
        "creados": creados,
        "omitidos": total - creados,
        "errores": errores[:100],
    }
