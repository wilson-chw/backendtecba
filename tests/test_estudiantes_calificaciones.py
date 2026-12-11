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


@pytest.mark.parametrize(
    ("notas", "cantidad"),
    [
        ([75], 1),
        ([100, 99], 2),
        ([100, 98, 100], 3),
        ([100, 99, 98, 97, 96], 5),
        ([100, 99, 98, 97, 96, 95], 6),
    ],
)
def test_score_parts_respeta_cantidad_variable_y_decimales(
    notas: list[int],
    cantidad: int,
) -> None:
    row = {
        "p2_json": json.dumps(
            {
                **{f"ec_{index}": str(nota) for index, nota in enumerate(notas, 1)},
                "cantidad_elementos_competencia": str(cantidad),
            }
        )
    }

    assert _score_parts(row, "p2", ()) == pytest.approx(sum(notas) / cantidad)


def test_score_parts_mantiene_el_total_de_desgloses_anteriores() -> None:
    row = {"p1_json": json.dumps({"tekno": "30", "mitek": "10", "etek": "20"})}

    assert _score_parts(row, "p1", ()) == pytest.approx(60)


def test_score_parts_no_interpreta_configuracion_ec_invalida_como_nota() -> None:
    row = {
        "p1_json": json.dumps(
            {"ec_1": "90", "cantidad_elementos_competencia": "7"}
        )
    }

    assert _score_parts(row, "p1", ()) is None
