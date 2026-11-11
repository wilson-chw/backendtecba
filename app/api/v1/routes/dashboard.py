from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, DOCENTE_ONLY_ROLES, INSCRIPTION_ROLES, ROLE_MKT
from app.schemas.dashboard import DashboardResumen, DashboardDocenteResumen, DashboardMKTResumen
from app.services.dashboard_service import get_dashboard_resumen, get_dashboard_docente_resumen, get_dashboard_mkt_resumen

router = APIRouter()


@router.get("/resumen", response_model=DashboardResumen)
def dashboard_resumen(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> DashboardResumen:
    return get_dashboard_resumen(db)


@router.get("/docente/resumen", response_model=DashboardDocenteResumen)
def dashboard_docente_resumen(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> DashboardDocenteResumen:
    return get_dashboard_docente_resumen(db)


@router.get("/mkt/resumen", response_model=DashboardMKTResumen)
def dashboard_mkt_resumen(
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> DashboardMKTResumen:
    filtro_registrador = (
        current_user["user_id"]
        if current_user.get("role_code") == ROLE_MKT
        else None
    )
    return get_dashboard_mkt_resumen(db, registrado_por_id=filtro_registrador)