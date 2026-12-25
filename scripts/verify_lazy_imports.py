"""Verificacion de importaciones diferidas (PDF, Excel, importaciones).

Debe ejecutarse en un proceso Python nuevo:
    python scripts/verify_lazy_imports.py
"""

from __future__ import annotations

import ast
import io
import os
import sys
import tracemalloc
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

os.environ["JWT_SECRET_KEY"] = "tests-only-jwt-secret-2026-with-32-bytes"
os.environ["APP_ENV"] = "test"
os.environ["REALTIME_MODE"] = "polling"
os.environ["REALTIME_EVENT_STORE"] = "memory"

HEAVY_TOP = {"reportlab", "openpyxl", "PIL", "numpy", "pandas"}
HEAVY_MODULE_PREFIXES = (
    "reportlab",
    "openpyxl",
    "app.services.asistencias_pdf",
    "app.services.planilla_libro",
    "app.services.planilla_pdf",
    "app.services.acta_arqueo_caja_pdf",
    "app.services.informe_ejecutivo_cierre_pdf",
    "app.services.padron_deudores_pdf",
    "app.services.reporte_cobros_cajera_pdf",
    "app.services.pdf_utils",
    "app.services.horario_clases_pdf",
    "app.services.horarios_excel",
    "app.services.docentes_excel",
    "app.services.estudiantes_excel",
    "app.services.estudiantes_kinterno",
    "app.services.importacion_service",
)

ROUTE_FILES = [
    "app/api/v1/routes/asistencias.py",
    "app/api/v1/routes/cajera.py",
    "app/api/v1/routes/control_entregas.py",
    "app/api/v1/routes/docente.py",
    "app/api/v1/routes/docentes.py",
    "app/api/v1/routes/estudiantes.py",
    "app/api/v1/routes/horario_clases.py",
    "app/api/v1/routes/importacion.py",
    "app/api/v1/routes/notas_finales.py",
    "app/api/v1/routes/panel_alumnos.py",
    "app/api/v1/routes/reportes.py",
    "app/api/v1/routes/sesiones.py",
]


def is_heavy(module: str) -> bool:
    return any(module == prefix or module.startswith(prefix + ".") for prefix in HEAVY_MODULE_PREFIXES)


def main() -> int:
    results: list[str] = []

    def record(message: str) -> None:
        results.append(message)
        print(f"OK  {message}")

    tracemalloc.start()
    from app.main import app  # noqa: F401

    current, _ = tracemalloc.get_traced_memory()
    loaded_heavy = sorted({name.split(".")[0] for name in sys.modules} & HEAVY_TOP)
    assert loaded_heavy == [], f"Librerias pesadas cargadas al importar la app: {loaded_heavy}"
    record(f"Import inicial de la app sin librerias pesadas (memoria Python trazada: {current / 1024 / 1024:.1f} MB)")

    # Verificar que todas las sentencias de importacion locales son importables y definen sus simbolos.
    import_count = 0
    symbol_count = 0
    for relative in ROUTE_FILES:
        source = (BACKEND_ROOT / relative).read_text(encoding="utf-8")
        tree = ast.parse(source)
        # No debe quedar ningun import pesado a nivel de modulo.
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module and is_heavy(node.module):
                raise AssertionError(f"{relative}: import pesado a nivel de modulo: {node.module}")
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.ImportFrom) and child.module and is_heavy(child.module):
                        namespace: dict[str, object] = {}
                        module = __import__(child.module, fromlist=[alias.name for alias in child.names])
                        for alias in child.names:
                            value = getattr(module, alias.name)
                            assert value is not None
                            namespace[alias.asname or alias.name] = value
                            symbol_count += 1
                        import_count += 1
    record(
        f"Importaciones locales pesadas resueltas correctamente: {import_count} sentencias, "
        f"{symbol_count} simbolos"
    )

    # PDF basico con pdf_utils (mismas librerias usadas por reportes.py).
    from reportlab.platypus import SimpleDocTemplate

    from app.services import acta_arqueo_caja_pdf, pdf_utils, reporte_cobros_cajera_pdf

    buffer = io.BytesIO()
    story = pdf_utils.encabezado_institucional(500, "Prueba de reporte")
    story += pdf_utils.caja_resumen([("Total", "1")], 500)
    SimpleDocTemplate(buffer, pagesize=(600, 800)).build(story)
    assert buffer.getvalue().startswith(b"%PDF")
    record("reportlab/pdf_utils: PDF basico generado correctamente")

    acta_pdf = acta_arqueo_caja_pdf.generar_acta_arqueo_caja_pdf({})
    assert acta_pdf.startswith(b"%PDF")
    record(f"acta_arqueo_caja_pdf con datos vacios: PDF valido ({len(acta_pdf)} bytes)")

    cobros_pdf = reporte_cobros_cajera_pdf.generar_reporte_cobros_cajera_pdf({})
    assert cobros_pdf.startswith(b"%PDF")
    record(f"reporte_cobros_cajera_pdf con datos vacios: PDF valido ({len(cobros_pdf)} bytes)")

    # Excel: plantilla de docentes via funcion de ruta (import local) y openpyxl diferido.
    from fastapi import Response

    from app.api.v1.routes import docentes, notas_finales, panel_alumnos

    response: Response = docentes.descargar_formato_docentes({})
    content = bytes(response.body)
    assert content.startswith(b"PK") and len(content) > 1000
    record(f"Plantilla Excel de docentes via ruta con import local ({len(content)} bytes)")

    panel_alumnos._ensure_xlsx()
    workbook = panel_alumnos.Workbook()
    worksheet = workbook.active
    worksheet.append(["Cabecera"])
    panel_alumnos._style_header_row(worksheet, 1, 1)
    saved = io.BytesIO()
    workbook.save(saved)
    assert saved.getvalue().startswith(b"PK")
    record("panel_alumnos: _ensure_xlsx inicializa openpyxl y estilos al primer Excel")

    # Importacion de notas xlsx (openpyxl diferido dentro de _parsear_notas_xlsx).
    from openpyxl import Workbook

    source_wb = Workbook()
    source_ws = source_wb.active
    source_ws.append([
        "ci_student", "name_student", "first_student", "second_student",
        "id_kinterno", "cod_subject", "status_kinterno", "score_kinterno",
        "year_kinterno", "cod_student", "codprog_student",
    ])
    source_ws.append([
        123456, "PRUEBA", "UNO", "DOS", 1, "MAT-101", "APROBADO", 75, "2025", "COD-1", "PROG-1",
    ])
    xlsx_buffer = io.BytesIO()
    source_wb.save(xlsx_buffer)
    rows = notas_finales._parsear_notas_xlsx(xlsx_buffer.getvalue())
    assert len(rows) == 1 and rows[0]["cod"] == "MAT-101" and rows[0]["nota"] == 75
    record("notas_finales._parsear_notas_xlsx con openpyxl diferido: fila parseada correctamente")

    print(f"\nRESUMEN: {len(results)} verificaciones de importaciones diferidas aprobadas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
