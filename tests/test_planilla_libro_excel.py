import io

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, PatternFill

from app.services import planilla_libro


def _create_source_workbook(materia: str, alignment: str, fill_color: str) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.merge_cells("A6:B6")
    worksheet["A6"] = materia
    worksheet["C6"] = materia
    worksheet["C6"].alignment = Alignment(horizontal=alignment, vertical="center")
    worksheet["C6"].fill = PatternFill(fill_type="solid", fgColor=fill_color)
    worksheet.merge_cells("D8:E9")
    worksheet["D8"] = "P (Pres.)"

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_combines_excel_workbooks_with_different_styles(monkeypatch) -> None:
    source_workbooks = {
        1: _create_source_workbook("Materia Uno", "center", "FFFF0000"),
        2: _create_source_workbook("Materia Dos", "right", "FF0000FF"),
    }

    def generate_source_workbook(db, oferta_asignatura_id: int) -> bytes:
        return source_workbooks[oferta_asignatura_id]

    monkeypatch.setattr(
        planilla_libro,
        "generar_historial_libro_excel",
        generate_source_workbook,
    )

    combined_bytes = planilla_libro.generar_historiales_libro_excel(
        db=None,
        oferta_asignatura_ids=[1, 2],
    )

    combined = load_workbook(io.BytesIO(combined_bytes))
    assert combined.sheetnames == ["Materia Uno", "Materia Dos"]
    assert combined["Materia Uno"]["A6"].value == "Materia Uno"
    assert "A6:B6" in {str(merged) for merged in combined["Materia Uno"].merged_cells.ranges}
    assert combined["Materia Uno"]["D8"].value == "P (Pres.)"
    assert combined["Materia Uno"]["C6"].alignment.horizontal == "center"
    assert combined["Materia Uno"]["C6"].fill.fgColor.rgb == "FFFF0000"
    assert combined["Materia Dos"]["C6"].alignment.horizontal == "right"
    assert combined["Materia Dos"]["C6"].fill.fgColor.rgb == "FF0000FF"
