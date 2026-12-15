"""Utilidades para licencias temporales y su retorno automático al estado académico."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def _estado_id_por_codigo(db: Session, codigo: str) -> int | None:
    return db.execute(
        text("""
            SELECT id
            FROM sgetecba.estados_estudiante
            WHERE UPPER(codigo) = UPPER(:codigo)
            LIMIT 1
        """),
        {"codigo": codigo},
    ).scalar()


def estado_retorno_por_defecto(db: Session, estudiante_id: int) -> int | None:
    """Devuelve INSCRITO si tiene matrícula activa; en caso contrario ACTIVO."""
    inscrito_id = _estado_id_por_codigo(db, "INSCRITO")
    activo_id = _estado_id_por_codigo(db, "ACTIVO")
    tiene_matricula = db.execute(
        text("""
            SELECT 1
            FROM sgetecba.matriculaciones
            WHERE estudiante_id = :eid
              AND activo = TRUE
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).first()
    if tiene_matricula and inscrito_id:
        return int(inscrito_id)
    return int(activo_id or inscrito_id) if (activo_id or inscrito_id) else None


def estado_licencia(
    fecha_inicio: date | None,
    fecha_fin: date | None,
    hoy: date | None = None,
) -> str:
    if not fecha_inicio or not fecha_fin:
        return "SIN_FECHAS"
    hoy = hoy or date.today()
    if hoy < fecha_inicio:
        return "PROGRAMADA"
    if hoy > fecha_fin:
        return "VENCIDA"
    return "VIGENTE"


def fecha_retorno_licencia(fecha_fin: date | None) -> date | None:
    return fecha_fin + timedelta(days=1) if fecha_fin else None


def licencia_dict(
    fecha_inicio: date | None,
    fecha_fin: date | None,
    motivo: str | None = None,
    licencia_id: int | None = None,
    hoy: date | None = None,
) -> dict[str, Any]:
    estado = estado_licencia(fecha_inicio, fecha_fin, hoy)
    retorno = fecha_retorno_licencia(fecha_fin)
    return {
        "licencia_id": licencia_id,
        "licencia_fecha_inicio": fecha_inicio.isoformat() if fecha_inicio else None,
        "licencia_fecha_fin": fecha_fin.isoformat() if fecha_fin else None,
        "licencia_retorno": retorno.isoformat() if retorno else None,
        "licencia_motivo": motivo,
        "licencia_estado": estado,
        "es_licencia_vigente": estado == "VIGENTE",
    }


def sincronizar_licencias(db: Session, commit: bool = True) -> dict[str, int]:
    """Expira licencias vencidas y devuelve al estudiante a su estado anterior.

    - Solo actúa sobre licencias activas con fecha_fin anterior a hoy.
    - Solo cambia el estado del estudiante si sigue en estado LICENCIA.
    - Si el estudiante tiene otra licencia activa vigente, no le quita el estado.
    """
    licencia_estado_id = _estado_id_por_codigo(db, "LICENCIA")
    if not licencia_estado_id:
        return {"expiradas": 0}

    vencidas = db.execute(
        text("""
            SELECT
                l.id,
                l.estudiante_id,
                l.estado_anterior_id,
                e.estado_estudiante_id AS estado_actual
            FROM sgetecba.licencias_estudiantes l
            JOIN sgetecba.estudiantes e ON e.id = l.estudiante_id
            WHERE l.activo = TRUE
              AND l.eliminado_en IS NULL
              AND l.fecha_fin < CURRENT_DATE
            ORDER BY l.id
        """)
    ).mappings().all()

    expiradas = 0
    for lic in vencidas:
        eid = int(lic["estudiante_id"])
        otra_vigente = db.execute(
            text("""
                SELECT 1
                FROM sgetecba.licencias_estudiantes l2
                WHERE l2.estudiante_id = :eid
                  AND l2.id <> :lid
                  AND l2.activo = TRUE
                  AND l2.eliminado_en IS NULL
                  AND l2.fecha_fin >= CURRENT_DATE
                LIMIT 1
            """),
            {"eid": eid, "lid": int(lic["id"])},
        ).first()

        if int(lic["estado_actual"] or 0) == int(licencia_estado_id) and not otra_vigente:
            destino = lic["estado_anterior_id"]
            if destino:
                estado_destino = db.execute(
                    text("""SELECT codigo FROM sgetecba.estados_estudiante WHERE id = :id"""),
                    {"id": int(destino)},
                ).scalar()
                if str(estado_destino or "").upper() == "LICENCIA":
                    destino = None
            if not destino:
                destino = estado_retorno_por_defecto(db, eid)
            if destino:
                db.execute(
                    text("""
                        UPDATE sgetecba.estudiantes
                        SET estado_estudiante_id = :destino,
                            actualizado_en = now()
                        WHERE id = :eid
                          AND estado_estudiante_id = :licencia_id
                    """),
                    {"destino": int(destino), "eid": eid, "licencia_id": int(licencia_estado_id)},
                )

        db.execute(
            text("""
                UPDATE sgetecba.licencias_estudiantes
                SET activo = FALSE,
                    actualizado_en = now()
                WHERE id = :id
            """),
            {"id": int(lic["id"])},
        )
        expiradas += 1

    if commit:
        db.commit()
    return {"expiradas": expiradas}
