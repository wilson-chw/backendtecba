from io import BytesIO

import pytest
from openpyxl import Workbook

from app.services.estudiantes_kinterno import (
    _carrera_legacy,
    _email_valido,
    _estado_legacy,
    parsear_estudiantes_kinterno,
)


def _workbook(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append([
        "ci_student",
        "name_student",
        "first_student",
        "second_student",
        "cod_student",
        "codprog_student",
        "phone_student",
        "email_student",
        "email_tecba",
        "gender_student",
        "birthday_student",
        "placeci_student",
        "street_student",
        "school_student",
        "typeschool_student",
        "cityschool_student",
        "yearschool_student",
        "yearemition_student",
        "bth_student",
        "namefather_student",
        "relationfather_student",
        "streetfather_student",
        "phonefather_student",
        "cifather_student",
        "active_student",
        "titulacion_student",
        "convalidation_student",
        "cod_staff",
        "cod_subject",
    ])
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parsear_estudiantes_agrupa_por_ci_y_mapea_campos():
    raw = _workbook([
        [
            -13527292, "VIVIANA", "CASTILLO", "VILLCA", "CIA-23020", "P3523CIA020",
            64908964, "viviana@gmail.com", "viviana.tecba@tecba.edu.bo", "F", "2003-08-24",
            "CO", "VILLA ISRAEL", "VICTOR CABRERA LOZADA", "FISCAL", "COCHABAMBA", 2021, 2021,
            "NO", "LIDIA VILLCA", "MADRE", None, 72289147, 0, 3, 0, "NO", "TECBA-009", "RDA-101",
        ],
        [
            -13527292, "VIVIANA", "CASTILLO", "VILLCA", "CIA-23020", "P3523CIA020",
            64908964, "viviana@gmail.com", "viviana.tecba@tecba.edu.bo", "F", "2003-08-24",
            "CO", "VILLA ISRAEL", "VICTOR CABRERA LOZADA", "FISCAL", "COCHABAMBA", 2021, 2021,
            "NO", "LIDIA VILLCA", "MADRE", None, 72289147, 0, 3, 0, "NO", "TECBA-009", "CAM-102",
        ],
    ])

    estudiantes = parsear_estudiantes_kinterno(raw)

    assert len(estudiantes) == 1
    e = estudiantes[0]
    assert e["ci"] == "-13527292"
    assert e["nombres"] == "VIVIANA"
    assert e["apellido_paterno"] == "CASTILLO"
    assert e["apellido_materno"] == "VILLCA"
    assert e["codigo_estudiante"] == "CIA-23020"
    assert e["telefono"] == "64908964"
    assert e["fecha_nacimiento"].isoformat() == "2003-08-24"
    assert e["anio_bachiller"] == 2021
    assert e["active_legacy"] == "3"
    assert e["cod_staff"] == "TECBA-009"


def test_parsear_estudiantes_rechaza_archivo_de_solo_notas():
    wb = Workbook()
    wb.active.append(["ci_student", "cod_subject", "nota_final"])
    buf = BytesIO()
    wb.save(buf)

    with pytest.raises(ValueError) as exc:
        parsear_estudiantes_kinterno(buf.getvalue())

    assert "datos de estudiantes" in str(exc.value)


def test_mapa_carreras_legacy_y_estado():
    assert _carrera_legacy("COM-22021", "P35COM2022") == "CIA"
    assert _carrera_legacy("MCA-24008", "P3524MCA008") == "MKT"
    assert _carrera_legacy("RAX-23063", "P3523RAX063") == "RXR"
    assert _carrera_legacy("DESCONOCIDO-1", "X") is None
    assert _estado_legacy("2", "0") == "PENDIENTE_MATRICULA"
    assert _estado_legacy("3", "0") == "ABANDONO"
    assert _estado_legacy("4", "0") == "EGRESADO"
    assert _estado_legacy("3", "4") == "TITULADO"


def test_email_valido_toma_primero_de_varios():
    assert _email_valido("Ridalia196@gmail.com, Irojas@agenalyutronic.com") == "Ridalia196@gmail.com"
    assert _email_valido("no-es-correo") is None
    assert _email_valido("") is None
