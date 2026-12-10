import json

import pytest

from app.api.v1.routes.estudiantes import _score_parts


def test_score_parts_promedia_elementos_de_competencia_sin_redondear() -> None:
    row = {
        "p1_json": json.dumps(
            {
                "ec_1": "100",
                "ec_2": "98",
                "ec_3": "100",
                "ec_4": "100",
                "cantidad_elementos_competencia": "4",
            }
        )
    }

    assert _score_parts(row, "p1", ()) == 99.5


def test_score_parts_mantiene_el_total_de_desgloses_anteriores() -> None:
    row = {"p1_json": json.dumps({"tekno": "30", "mitek": "10", "etek": "20"})}

    assert _score_parts(row, "p1", ()) == pytest.approx(60)
