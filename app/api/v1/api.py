# C:\work mio\sgetecba\backend\app\api\v1\api.py
from fastapi import APIRouter
from app.api.v1.routes import (
    abandonos,
    asignaturas,
    asistencias,
    aulas,
    auth,
    calificaciones,
    carreras,
    clases_planificadas,
    convalidaciones,
    control_entregas,
    dashboard,
    docente,
    docentes,
    estudiantes,
    facultades,
    faltas,
    grupos,
    historial_academico,
    horario_clases,
    importacion,
    mallas,
    matriculaciones,
    matriculas,
    niveles_academicos,
    oferta_asignaturas,
    panel_alumnos,
    parametros_institucionales,
    pensum,
    periodos_academicos,
    periodos_clase,
    realtime,
    reglas_promocion,
    sesiones,
    turnos,
    usuarios,
    reportes,
    cajera,
    notas_finales,
)

api_router = APIRouter()
api_router.include_router(auth.router,                  prefix="/auth",                  tags=["Auth"])
api_router.include_router(estudiantes.router,           prefix="/estudiantes",           tags=["Estudiantes"])
api_router.include_router(carreras.router,              prefix="/carreras",              tags=["Carreras"])
api_router.include_router(asignaturas.router,           prefix="/asignaturas",           tags=["Asignaturas"])
api_router.include_router(matriculaciones.router,       prefix="/matriculaciones",       tags=["Matriculaciones"])
api_router.include_router(asistencias.router,           prefix="/asistencias",           tags=["Asistencias"])
api_router.include_router(faltas.router,                prefix="/faltas",                tags=["Faltas"])
api_router.include_router(abandonos.router,             prefix="/abandonos",             tags=["Abandonos"])
api_router.include_router(dashboard.router,             prefix="/dashboard",             tags=["Dashboard"])
api_router.include_router(importacion.router,           prefix="/importacion",           tags=["Importacion"])
api_router.include_router(docente.router,               prefix="/docente",               tags=["Docente"])
api_router.include_router(docentes.router,              prefix="/docentes",              tags=["Docentes"])
api_router.include_router(niveles_academicos.router,    prefix="/niveles-academicos",    tags=["NivelesAcademicos"])
api_router.include_router(oferta_asignaturas.router,    prefix="/oferta-asignaturas",    tags=["OfertaAsignaturas"])
api_router.include_router(periodos_academicos.router,   prefix="/periodos-academicos",   tags=["PeriodosAcademicos"])
api_router.include_router(periodos_clase.router,        prefix="/periodos-clase",        tags=["PeriodosClase"])
api_router.include_router(sesiones.router,              prefix="/sesiones",              tags=["Sesiones"])
api_router.include_router(usuarios.router,              prefix="/usuarios",              tags=["Usuarios"])
api_router.include_router(realtime.router,              prefix="/realtime",              tags=["Realtime"])
api_router.include_router(clases_planificadas.router,   prefix="/clases-planificadas",   tags=["ClasesPlanificadas"])
api_router.include_router(horario_clases.router,        prefix="/horario-clases",        tags=["HorarioClases"])
api_router.include_router(pensum.router,                prefix="/pensum",                tags=["Pensum"])
api_router.include_router(mallas.router,                prefix="/mallas",                tags=["Mallas"])
api_router.include_router(grupos.router,                prefix="/grupos",                tags=["Grupos"])
api_router.include_router(reportes.router,              prefix="/reportes",              tags=["Reportes"])
api_router.include_router(facultades.router,            prefix="/facultades",            tags=["Facultades"])
api_router.include_router(historial_academico.router,         prefix="/historial-academico",         tags=["HistorialAcademico"])
api_router.include_router(reglas_promocion.router,            prefix="/reglas-promocion",            tags=["ReglasPromocion"])
api_router.include_router(calificaciones.router,              prefix="/calificaciones",              tags=["Calificaciones"])
api_router.include_router(convalidaciones.router,             prefix="/convalidaciones",             tags=["Convalidaciones"])
api_router.include_router(matriculas.router,                  prefix="/matriculas",                  tags=["Matriculas"])
api_router.include_router(turnos.router,                      prefix="/turnos",                      tags=["Turnos"])
api_router.include_router(parametros_institucionales.router,  prefix="/parametros-institucionales",  tags=["ParametrosInstitucionales"])
api_router.include_router(cajera.router,                      prefix="/cajera",                      tags=["Cajera"])
api_router.include_router(notas_finales.router,               prefix="/notas-finales",               tags=["NotasFinales"])
api_router.include_router(control_entregas.router,            prefix="/control-entregas",            tags=["ControlEntregas"])
api_router.include_router(panel_alumnos.router,               prefix="/panel-alumnos",               tags=["PanelAlumnos"])
api_router.include_router(aulas.router)