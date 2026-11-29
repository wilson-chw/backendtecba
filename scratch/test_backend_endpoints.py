from app.core.database import SessionLocal
from app.api.v1.routes.reportes import (
    dashboard_academico_filtros,
    dashboard_academico_resumen,
    dashboard_academico_estudiantes,
    dashboard_academico_exportar_pdf,
    dashboard_academico_exportar_excel,
)

db = SessionLocal()
dummy_user = {"user_id": 1, "role_code": "ADMIN"}

try:
    print("1. Probando filtros...")
    f = dashboard_academico_filtros(db, dummy_user)
    print("Modalidades:", len(f["modalidades"]), "Periodos:", len(f["periodos"]), "Carreras:", len(f["carreras"]))

    print("\n2. Probando resumen general...")
    r = dashboard_academico_resumen(None, None, db, dummy_user)
    print("KPIs:", r["kpis"])
    print("Carreras con estudiantes:", r["estudiantes_por_carrera"])
    print("Distribucion:", r["distribucion_estado"])
    print("Evolucion periodos:", len(r["evolucion"]))

    print("\n3. Probando resumen filtrado (Semestral)...")
    r_sem = dashboard_academico_resumen(1, 41, db, dummy_user)
    print("KPIs Semestral:", r_sem["kpis"])

    print("\n4. Probando estudiantes (inscritos)...")
    est_insc = dashboard_academico_estudiantes("inscritos", None, None, None, None, 1, 5, db, dummy_user)
    print("Total inscritos:", est_insc["total"], "Items retornados:", len(est_insc["items"]))

    print("\n5. Probando estudiantes (activos)...")
    est_act = dashboard_academico_estudiantes("activos", None, None, None, None, 1, 5, db, dummy_user)
    print("Total activos:", est_act["total"], "Items retornados:", len(est_act["items"]))

    print("\n6. Probando estudiantes (abandonos)...")
    est_aband = dashboard_academico_estudiantes("abandonos", None, None, None, None, 1, 5, db, dummy_user)
    print("Total abandonos:", est_aband["total"], "Items retornados:", len(est_aband["items"]))

    print("\n7. Probando generación de PDF...")
    pdf_resp = dashboard_academico_exportar_pdf("inscritos", None, None, None, None, db, dummy_user)
    print("PDF generado, bytes:", len(pdf_resp.body))

    print("\n8. Probando generación de Excel...")
    excel_resp = dashboard_academico_exportar_excel("inscritos", None, None, None, None, db, dummy_user)
    print("Excel generado, bytes:", len(excel_resp.body))

    print("\n¡TODAS LAS PRUEBAS DE BACKEND PASARON EXITOSAMENTE!")
finally:
    db.close()
