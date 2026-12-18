import unicodedata
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session


def normalizar_texto(value: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", (value or "").upper())
        if unicodedata.category(ch) != "Mn"
    )


def calcular_aprobado(nota: float, carrera: str, asignatura: str) -> bool:
    """Regla de aprobación vigente: modular 61, inglés > 60, resto >= 51."""
    carrera_norm = normalizar_texto(carrera)
    asignatura_norm = normalizar_texto(asignatura)
    if any(k in carrera_norm for k in ("ENFERMERIA", "RAYOS X", "RADIOLOGIA")):
        return nota >= 61.0
    if "INGLES" in carrera_norm or "INGLES" in asignatura_norm:
        return nota > 60.0
    return nota >= 51.0


def _resumir(registros: list[dict[str, Any]]) -> dict[str, Any]:
    inscritos = len(registros)
    notas = [float(r["nota"]) for r in registros if r.get("nota") is not None]
    evaluados = len(notas)
    aprobados = sum(1 for r in registros if r.get("aprobado") is True)
    reprobados = sum(1 for r in registros if r.get("aprobado") is False)
    sin_nota = inscritos - evaluados
    tasa = round((aprobados / evaluados * 100.0), 1) if evaluados > 0 else 0.0
    promedio = round(sum(notas) / evaluados, 1) if evaluados > 0 else 0.0
    cobertura = round((evaluados / inscritos * 100.0), 1) if inscritos > 0 else 0.0
    if evaluados == 0:
        nivel = "Sin evaluar"
    elif tasa >= 85.0:
        nivel = "Excelente"
    elif tasa >= 70.0:
        nivel = "Bueno"
    elif tasa >= 50.0:
        nivel = "Regular"
    else:
        nivel = "Critico"
    return {
        "inscritos": inscritos,
        "evaluados": evaluados,
        "aprobados": aprobados,
        "reprobados": reprobados,
        "sin_nota": sin_nota,
        "tasa_aprobacion": tasa,
        "promedio": promedio,
        "cobertura": cobertura,
        "nivel": nivel,
    }


def _agrupar(registros: list[dict[str, Any]], key_fn, base_fields_fn) -> list[dict[str, Any]]:
    grupos: dict[Any, dict[str, Any]] = {}
    for reg in registros:
        key = key_fn(reg)
        if key not in grupos:
            item = dict(base_fields_fn(reg))
            item["_registros"] = []
            grupos[key] = item
        grupos[key]["_registros"].append(reg)

    resultado: list[dict[str, Any]] = []
    for item in grupos.values():
        regs = item.pop("_registros")
        item.update(_resumir(regs))
        resultado.append(item)
    return resultado


def obtener_datos_rendimiento_periodo(db: Session, periodo_id: int) -> dict[str, Any]:
    """Consolida las calificaciones del período por carrera, turno, grupo y materia."""
    periodo = db.execute(
        text("""
            SELECT id, codigo, nombre, activo, actual, fecha_inicio, fecha_fin
            FROM sgetecba.periodos_academicos
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": periodo_id},
    ).mappings().first()
    if not periodo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    tiene_desglose = bool(
        db.execute(text("SELECT to_regclass('sgetecba.desglose_notas') IS NOT NULL")).scalar()
    )
    if tiene_desglose:
        join_desglose = """
            LEFT JOIN sgetecba.desglose_notas dn
                ON dn.oferta_asignatura_id = oa.id
               AND dn.estudiante_id = i.estudiante_id
        """
        nota_desglose_sql = "dn.nota_final"
    else:
        join_desglose = ""
        nota_desglose_sql = "NULL::double precision"

    rows = db.execute(
        text(f"""
            SELECT
                i.id                                        AS inscripcion_id,
                i.estudiante_id                             AS estudiante_id,
                oa.id                                       AS oferta_id,
                oa.carrera_id                               AS carrera_id,
                COALESCE(c.nombre, 'Sin Carrera')           AS carrera_nombre,
                COALESCE(t.nombre, 'Sin Turno')             AS turno_nombre,
                COALESCE(g.codigo, g.nombre, 'Sin Grupo')   AS grupo_codigo,
                COALESCE(na.nombre, 'Sin Nivel')            AS nivel_nombre,
                COALESCE(a.codigo, '')                      AS asignatura_codigo,
                COALESCE(a.nombre, 'Sin Asignatura')        AS asignatura_nombre,
                {nota_desglose_sql}                         AS nota_desglose,
                cal.valor                                   AS nota_calificacion
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa
                ON oa.id = i.oferta_asignatura_id AND oa.eliminado_en IS NULL
            JOIN sgetecba.asignaturas a
                ON a.id = oa.asignatura_id AND a.eliminado_en IS NULL
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
            LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
            {join_desglose}
            LEFT JOIN LATERAL (
                SELECT c2.valor
                FROM sgetecba.calificaciones c2
                WHERE c2.inscripcion_id = i.id
                  AND c2.eliminado_en IS NULL
                  AND c2.activo = true
                  AND UPPER(c2.tipo_nota) IN ('FINAL', 'RECUPERATORIO', 'HABILITACION')
                ORDER BY
                    CASE WHEN c2.aprobado IS TRUE THEN 0 ELSE 1 END,
                    CASE UPPER(c2.tipo_nota)
                        WHEN 'HABILITACION' THEN 0
                        WHEN 'RECUPERATORIO' THEN 1
                        ELSE 2
                    END,
                    c2.id DESC
                LIMIT 1
            ) cal ON TRUE
            WHERE oa.periodo_academico_id = :pid
              AND i.eliminado_en IS NULL
              AND i.activo = true
        """),
        {"pid": periodo_id},
    ).mappings().all()

    registros: list[dict[str, Any]] = []
    for r in rows:
        carrera_nombre = r["carrera_nombre"] or "Sin Carrera"
        asignatura_nombre = r["asignatura_nombre"] or "Sin Asignatura"
        nota_raw = (
            r["nota_calificacion"]
            if r["nota_calificacion"] is not None
            else r["nota_desglose"]
        )
        nota = float(nota_raw) if nota_raw is not None else None
        aprobado = (
            calcular_aprobado(nota, carrera_nombre, asignatura_nombre)
            if nota is not None
            else None
        )
        registros.append({
            "estudiante_id": int(r["estudiante_id"]),
            "oferta_id": int(r["oferta_id"]),
            "carrera_id": r["carrera_id"],
            "carrera_nombre": carrera_nombre,
            "turno_nombre": r["turno_nombre"] or "Sin Turno",
            "grupo_codigo": (r["grupo_codigo"] or "Sin Grupo").strip() or "Sin Grupo",
            "nivel_nombre": r["nivel_nombre"] or "Sin Nivel",
            "asignatura_codigo": (r["asignatura_codigo"] or "").strip(),
            "asignatura_nombre": asignatura_nombre,
            "nota": nota,
            "aprobado": aprobado,
        })

    carreras = _agrupar(
        registros,
        key_fn=lambda r: r["carrera_id"] if r["carrera_id"] is not None else r["carrera_nombre"],
        base_fields_fn=lambda r: {
            "carrera_id": r["carrera_id"],
            "carrera_nombre": r["carrera_nombre"],
        },
    )
    carreras.sort(
        key=lambda x: (
            x["evaluados"] > 0,
            x["tasa_aprobacion"],
            x["promedio"],
            x["evaluados"],
            x["inscritos"],
        ),
        reverse=True,
    )

    turnos = _agrupar(
        registros,
        key_fn=lambda r: r["turno_nombre"],
        base_fields_fn=lambda r: {"turno_nombre": r["turno_nombre"]},
    )
    turnos.sort(
        key=lambda x: (
            x["evaluados"] > 0,
            x["tasa_aprobacion"],
            x["promedio"],
            x["inscritos"],
        ),
        reverse=True,
    )

    grupos = _agrupar(
        registros,
        key_fn=lambda r: (r["carrera_nombre"], r["turno_nombre"], r["grupo_codigo"]),
        base_fields_fn=lambda r: {
            "carrera_nombre": r["carrera_nombre"],
            "turno_nombre": r["turno_nombre"],
            "grupo_codigo": r["grupo_codigo"],
        },
    )
    grupos.sort(
        key=lambda x: (
            x["evaluados"] > 0,
            x["tasa_aprobacion"],
            x["promedio"],
            x["inscritos"],
            x["carrera_nombre"],
        ),
        reverse=True,
    )

    materias = _agrupar(
        registros,
        key_fn=lambda r: r["oferta_id"],
        base_fields_fn=lambda r: {
            "oferta_id": r["oferta_id"],
            "carrera_nombre": r["carrera_nombre"],
            "turno_nombre": r["turno_nombre"],
            "grupo_codigo": r["grupo_codigo"],
            "nivel_nombre": r["nivel_nombre"],
            "asignatura_codigo": r["asignatura_codigo"],
            "asignatura_nombre": r["asignatura_nombre"],
        },
    )
    materias.sort(
        key=lambda x: (
            x["reprobados"],
            -x["tasa_aprobacion"],
            x["inscritos"],
            x["asignatura_nombre"],
        ),
        reverse=True,
    )

    resumen = _resumir(registros)
    resumen["total_estudiantes"] = len({r["estudiante_id"] for r in registros})
    resumen["total_carreras"] = len(carreras)
    resumen["total_turnos"] = len(turnos)
    resumen["total_grupos"] = len(grupos)
    resumen["total_materias"] = len(materias)
    resumen["ofertas_evaluadas"] = sum(1 for m in materias if m["evaluados"] > 0)
    resumen["carreras_evaluadas"] = sum(1 for c in carreras if c["evaluados"] > 0)

    carreras_evaluadas = [c for c in carreras if c["evaluados"] > 0]
    mejor_carrera = carreras_evaluadas[0] if carreras_evaluadas else None
    con_reprobados = [c for c in carreras_evaluadas if c["reprobados"] > 0]
    carrera_mayor_reprobacion = (
        max(con_reprobados, key=lambda c: (c["reprobados"], c["inscritos"]))
        if con_reprobados
        else None
    )
    materias_evaluadas = [m for m in materias if m["evaluados"] > 0]
    materias_con_reprobados = [m for m in materias_evaluadas if m["reprobados"] > 0]
    materia_mayor_reprobacion = (
        max(materias_con_reprobados, key=lambda m: (m["reprobados"], m["inscritos"]))
        if materias_con_reprobados
        else None
    )
    mejor_materia = (
        sorted(
            materias_evaluadas,
            key=lambda m: (m["tasa_aprobacion"], m["promedio"], m["evaluados"]),
            reverse=True,
        )[0]
        if materias_evaluadas
        else None
    )

    return {
        "periodo": dict(periodo),
        "resumen": resumen,
        "destacados": {
            "mejor_carrera": mejor_carrera,
            "carrera_mayor_reprobacion": carrera_mayor_reprobacion,
            "materia_mayor_reprobacion": materia_mayor_reprobacion,
            "mejor_materia": mejor_materia,
        },
        "carreras": carreras,
        "turnos": turnos,
        "grupos": grupos,
        "materias": materias,
    }
