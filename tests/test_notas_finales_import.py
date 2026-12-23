import json
from io import BytesIO

import pytest
from fastapi import HTTPException
from openpyxl import Workbook

from app.api.v1.routes.notas_finales import _parsear_notas_csv, _parsear_notas_xlsx


def _xlsx_kinterno(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append([
        "ci_student",
        "name_student",
        "first_student",
        "second_student",
        "id_kinterno",
        "cod_subject",
        "status_kinterno",
        "score_kinterno",
        "year_kinterno",
        "cod_student",
        "codprog_student",
    ])
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parsear_xlsx_kinterno_mapea_campos():
    raw = _xlsx_kinterno([
        [-13527292, "VIVIANA", "CASTILLO", "VILLCA", 44775, "rda-101", "APROBADO", 64, "2023", "CIA-23020", "P3523CIA020"],
        [-13527292, "VIVIANA", "CASTILLO", "VILLCA", 44776, "CAM-102", "ABANDONO", 10, "II-2024", "CIA-23020", "P3523CIA020"],
    ])

    filas = _parsear_notas_xlsx(raw)

    assert len(filas) == 2
    primera = filas[0]
    assert primera["ci"] == "-13527292"
    assert primera["cod"] == "RDA-101"
    assert primera["nota"] == 64
    assert primera["gestion"] == "2023"
    assert primera["estado"] == "APROBADO"
    assert primera["nombre_excel"] == "VIVIANA CASTILLO VILLCA"
    detalle = json.loads(primera["detalle"])
    assert detalle["id_kinterno"] == "44775"
    assert detalle["cod_student"] == "CIA-23020"
    assert detalle["codprog_student"] == "P3523CIA020"
    assert detalle["status_kinterno"] == "APROBADO"

    segunda = filas[1]
    assert segunda["gestion"] == "II-2024"
    assert segunda["estado"] == "ABANDONO"


def test_parsear_csv_clasico_deriva_estado_por_nota():
    filas = _parsear_notas_csv(
        b"ci_student,cod_subject,nota_final,gestion,periodo\n123,RDA-101,64,2023,\n124,RDA-101,40,2023,\n"
    )

    assert [f["estado"] for f in filas] == ["APROBADO", "REPROBADO"]
    assert filas[0]["detalle"] is None


def test_parsear_xlsx_rechaza_columnas_faltantes():
    wb = Workbook()
    wb.active.append(["ci_student", "cod_subject"])
    buf = BytesIO()
    wb.save(buf)

    with pytest.raises(HTTPException) as exc:
        _parsear_notas_xlsx(buf.getvalue())

    assert exc.value.status_code == 400
    assert "nota" in exc.value.detail.lower()
