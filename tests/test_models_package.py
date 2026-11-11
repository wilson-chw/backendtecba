from app import models


def test_models_package_exports_current_entities() -> None:
    # Alembic importa este paquete para resolver el metadata; si aquí falla,
    # el historial de migraciones deja de ser verificable.
    assert hasattr(models, "Asignatura")
    assert hasattr(models, "Inscripcion")
    assert hasattr(models, "SesionAsistencia")
