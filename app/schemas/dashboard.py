from pydantic import BaseModel


class DistributionItem(BaseModel):
    label: str
    total: int


class MallaVigenteInfo(BaseModel):
    id: int
    codigo: str
    nombre: str
    resolucion: str | None = None
    gestion_inicio: str | None = None
    gestion_fin: str | None = None
    descripcion: str | None = None
    total_asignaturas: int = 0
    total_carreras: int = 0


class CarreraDashboardItem(BaseModel):
    id: int
    codigo: str
    nombre: str
    activo: bool
    modalidad: str | None = None
    total_asignaturas: int = 0
    total_estudiantes: int = 0


class CarreraMatriculaItem(BaseModel):
    carrera_id: int
    carrera_codigo: str
    carrera_nombre: str
    modalidad: str | None = None
    total_matriculas: int = 0
    total_estudiantes: int = 0
    total_materias: int = 0


class PeriodoActualInfo(BaseModel):
    id: int
    codigo: str
    nombre: str
    fecha_inicio: str | None = None
    fecha_fin: str | None = None


class EvolucionPeriodoItem(BaseModel):
    periodo_id: int
    codigo: str
    nombre: str
    total_matriculas: int = 0
    total_estudiantes: int = 0


class ModalidadDistribucionItem(BaseModel):
    modalidad: str
    total_estudiantes: int = 0
    total_matriculas: int = 0
    porcentaje: float = 0.0


class TopMateriaInscripcionItem(BaseModel):
    asignatura_id: int
    codigo: str
    nombre: str
    total_inscripciones: int = 0


class EstudianteCarreraGraficaItem(BaseModel):
    carrera_id: int
    codigo: str
    nombre: str
    total_estudiantes: int = 0


class DashboardResumen(BaseModel):
    total_estudiantes: int
    total_estudiantes_activos: int = 0
    total_carreras: int
    total_carreras_activas: int = 0
    total_asignaturas: int
    total_asignaturas_malla: int = 0
    total_matriculaciones: int
    total_matriculas: int = 0
    total_inscripciones: int = 0
    total_estudiantes_inscriptos: int = 0
    total_asistencias: int
    malla_vigente: MallaVigenteInfo | None = None
    periodo_actual: PeriodoActualInfo | None = None
    carreras_malla: list[CarreraDashboardItem] = []
    estudiantes_por_carrera: list[DistributionItem]
    matriculaciones_por_carrera: list[CarreraMatriculaItem] = []
    asistencias_por_estado: list[DistributionItem]
    evolucion_matriculas: list[EvolucionPeriodoItem] = []
    matriculas_por_modalidad: list[ModalidadDistribucionItem] = []
    top_materias_inscripciones: list[TopMateriaInscripcionItem] = []
    estudiantes_por_carrera_grafica: list[EstudianteCarreraGraficaItem] = []
    tendencias: dict[str, float] = {}


class DashboardDocenteResumen(BaseModel):
    total_asignaturas: int
    total_matriculaciones: int
    total_asistencias: int
    asignaturas_por_carrera: list[DistributionItem]
    asistencias_por_estado: list[DistributionItem]
    matriculados_por_carrera: list[DistributionItem]


class DashboardMKTCarreraItem(BaseModel):
    carrera_id: int | None = None
    label: str
    total: int


class DashboardMKTSeguimientoItem(BaseModel):
    estudiante_id: int
    nombre_completo: str
    cedula_identidad: str | None = None
    codigo_estudiante: str | None = None
    estado_codigo: str | None = None
    estado_nombre: str | None = None
    carrera_preinscripcion_id: int | None = None
    carrera_preinscripcion: str
    carrera_inscripcion_id: int | None = None
    carrera_inscripcion: str | None = None
    condicion_beca: str = "REGULAR"
    fecha_inscripcion: str | None = None


class DashboardMKTResumen(BaseModel):
    total_preinscritos: int
    total_inscritos: int
    total_pendientes: int
    total_regulares: int
    total_becados: int
    preinscritos_por_carrera: list[DashboardMKTCarreraItem]
    estudiantes: list[DashboardMKTSeguimientoItem]