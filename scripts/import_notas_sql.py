import logging
import re
from pathlib import Path
from app.core.database import SessionLocal
from sqlalchemy import text

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("import_notas_sql")


def parse_tuples(sql_text: str, table_name: str) -> list[list[str]]:
    pattern = re.compile(rf"INSERT INTO\s+`?{table_name}`?\s+(?:\([^)]+\)\s+)?VALUES\s*(.*?);", re.I | re.S)
    rows: list[list[str]] = []
    for m in pattern.finditer(sql_text):
        block = m.group(1).strip()
        i = 0
        n = len(block)
        while i < n:
            if block[i] == "(":
                i += 1
                vals: list[str] = []
                cur = []
                in_str = False
                while i < n:
                    ch = block[i]
                    if in_str:
                        if ch == "\\" and i + 1 < n:
                            cur.append(block[i + 1])
                            i += 2
                            continue
                        if ch == "'" and i + 1 < n and block[i + 1] == "'":
                            cur.append("'")
                            i += 2
                            continue
                        if ch == "'":
                            in_str = False
                        else:
                            cur.append(ch)
                    else:
                        if ch == "'":
                            in_str = True
                        elif ch == ",":
                            vals.append("".join(cur).strip())
                            cur = []
                        elif ch == ")":
                            vals.append("".join(cur).strip())
                            rows.append(vals)
                            i += 1
                            break
                        else:
                            cur.append(ch)
                    i += 1
            else:
                i += 1
    return rows


def to_float(val: str) -> float | None:
    if not val or val.upper() == "NULL":
        return None
    try:
        return float(val)
    except ValueError:
        return None


def main() -> None:
    logger.info("Conectando a la base de datos...")
    db = SessionLocal()
    try:
        est_map = {
            (r[1] or "").strip(): int(r[0])
            for r in db.execute(text("SELECT id, cedula_identidad FROM sgetecba.estudiantes WHERE eliminado_en IS NULL AND cedula_identidad IS NOT NULL")).all()
        }
        asig_map = {
            (r[1] or "").strip().upper(): int(r[0])
            for r in db.execute(text("SELECT id, codigo FROM sgetecba.asignaturas WHERE eliminado_en IS NULL AND codigo IS NOT NULL")).all()
        }
        car_map = {
            (r[1] or "").strip().upper(): int(r[0])
            for r in db.execute(text("SELECT id, codigo FROM sgetecba.carreras WHERE eliminado_en IS NULL AND codigo IS NOT NULL")).all()
        }
        logger.info("Catálogos cargados: %d estudiantes, %d asignaturas, %d carreras", len(est_map), len(asig_map), len(car_map))

        inserted = 0
        matched_est = 0
        matched_asig = 0

        calif_path = Path("../NOTAS/tecba_califications.sql")
        if calif_path.exists():
            logger.info("Leyendo %s...", calif_path)
            rows = parse_tuples(calif_path.read_text(encoding="utf-8", errors="ignore"), "tecba_califications")
            logger.info("Filas encontradas en tecba_califications: %d", len(rows))
            for idx, r in enumerate(rows, 1):
                if len(r) < 36:
                    continue
                ci = r[1].strip()
                cod_car = r[3].strip().upper()
                cod_subj = r[4].strip().upper()
                instancia = to_float(r[30])
                final_note = to_float(r[31]) or to_float(r[29]) or 0.0
                estado_raw = r[32].strip().upper()
                estado = "APROBADO" if ("APROB" in estado_raw or final_note >= 51) else "REPROBADO"
                gestion = r[33].strip() if r[33].upper() != "NULL" else ""
                periodo = r[34].strip() if r[34].upper() != "NULL" else ""

                eid = est_map.get(ci)
                aid = asig_map.get(cod_subj)
                cid = car_map.get(cod_car)
                if eid:
                    matched_est += 1
                if aid:
                    matched_asig += 1

                res = db.execute(
                    text("""
                        INSERT INTO sgetecba.notas_finales
                            (estudiante_id, asignatura_id, carrera_id, ci_student, cod_subject, cod_career,
                             gestion, periodo, nota_final, instancia, estado, origen)
                        VALUES
                            (:eid, :aid, :cid, :ci, :cod_subj, :cod_car,
                             :gestion, :periodo, :nota, :inst, :estado, 'SQL_CALIF')
                        ON CONFLICT DO NOTHING
                    """),
                    {
                        "eid": eid,
                        "aid": aid,
                        "cid": cid,
                        "ci": ci,
                        "cod_subj": cod_subj,
                        "cod_car": cod_car or None,
                        "gestion": gestion or None,
                        "periodo": periodo or None,
                        "nota": final_note,
                        "inst": instancia,
                        "estado": estado,
                    },
                )
                inserted += res.rowcount or 0
                if idx % 500 == 0:
                    db.commit()
                    logger.info("Progreso califications: %d/%d (insertados=%d)", idx, len(rows), inserted)

        kin_path = Path("../NOTAS/tecba_kinterno.sql")
        if kin_path.exists():
            logger.info("Leyendo %s...", kin_path)
            rows = parse_tuples(kin_path.read_text(encoding="utf-8", errors="ignore"), "tecba_kinterno")
            logger.info("Filas encontradas en tecba_kinterno: %d", len(rows))
            for idx, r in enumerate(rows, 1):
                if len(r) < 6:
                    continue
                ci = r[1].strip()
                cod_subj = r[2].strip().upper()
                estado_raw = r[3].strip().upper()
                nota = to_float(r[4]) or 0.0
                gestion = r[5].strip() if r[5].upper() != "NULL" else ""
                estado = "APROBADO" if ("APROB" in estado_raw or nota >= 51) else "REPROBADO"

                eid = est_map.get(ci)
                aid = asig_map.get(cod_subj)
                if eid:
                    matched_est += 1
                if aid:
                    matched_asig += 1

                res = db.execute(
                    text("""
                        INSERT INTO sgetecba.notas_finales
                            (estudiante_id, asignatura_id, carrera_id, ci_student, cod_subject, cod_career,
                             gestion, periodo, nota_final, instancia, estado, origen)
                        VALUES
                            (:eid, :aid, NULL, :ci, :cod_subj, NULL,
                             :gestion, NULL, :nota, NULL, :estado, 'SQL_KINTERNO')
                        ON CONFLICT DO NOTHING
                    """),
                    {
                        "eid": eid,
                        "aid": aid,
                        "ci": ci,
                        "cod_subj": cod_subj,
                        "gestion": gestion or None,
                        "nota": nota,
                        "estado": estado,
                    },
                )
                inserted += res.rowcount or 0
                if idx % 500 == 0:
                    db.commit()
                    logger.info("Progreso kinterno: %d/%d (insertados=%d)", idx, len(rows), inserted)

        db.commit()
        total = db.execute(text("SELECT COUNT(*) FROM sgetecba.notas_finales WHERE eliminado_en IS NULL")).scalar()
        logger.info("IMPORTACIÓN FINALIZADA: insertados_ahora=%d, total_en_bd=%d, emparejados_est=%d, emparejados_asig=%d", inserted, total, matched_est, matched_asig)
    except Exception:
        db.rollback()
        logger.exception("Error durante la importación de notas")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
