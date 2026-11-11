from app.core.text import looks_like_mojibake, repair_mojibake


def test_repair_mojibake_repairs_utf8_read_as_latin1() -> None:
    assert repair_mojibake("SecretarÃ­a AcadÃ©mica") == "Secretaría Académica"
    assert repair_mojibake("ProgramaciÃ³n I") == "Programación I"


def test_repair_mojibake_leaves_clean_text_unchanged() -> None:
    assert repair_mojibake("Dirección") == "Dirección"
    assert not looks_like_mojibake("Dirección")
