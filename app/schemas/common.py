from datetime import date
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str


class DBTestResponse(BaseModel):
    status: str
    database: str
    message: str


class PageMeta(BaseModel):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    meta: PageMeta


class CarreraRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    nombre_oficial: str | None = None
    duracion: str | None = None
    activo: bool = True
    modalidad_academica_id: int | None = None
    modalidad_nombre: str | None = None
    facultad_id: int | None = None
    facultad_nombre: str | None = None


class CarreraCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=50)
    nombre: str = Field(min_length=1, max_length=180)
    nombre_oficial: str | None = None
    duracion: str | None = None
    modalidad_academica_id: int | None = None
    facultad_id: int | None = None


class CarreraUpdate(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=50)
    nombre: str | None = Field(default=None, min_length=1, max_length=180)
    nombre_oficial: str | None = None
    duracion: str | None = None
    activo: bool | None = None
    modalidad_academica_id: int | None = None
    facultad_id: int | None = None


class AsignaturaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    nombre_normalizado: str | None = None
    activo: bool = True
    carreras: list[str] = []


class AsignaturaCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=80)
    nombre: str = Field(min_length=1, max_length=220)
    nombre_normalizado: str | None = None


class AsignaturaUpdate(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=80)
    nombre: str | None = Field(default=None, min_length=1, max_length=220)
    nombre_normalizado: str | None = None
    activo: bool | None = None


class MateriaInscritaItem(BaseModel):
    id: int
    asignatura_id: int | None = None
    asignatura_nombre: str
    asignatura_codigo: str | None = None
    estado: str | None = None


class MatriculacionRead(BaseModel):
    id: int
    fecha_registro: date | None = None
    estado_inscripcion_id: int | None = None
    estado_inscripcion_nombre: str | None = None
    activo: bool = True
    estudiante_id: int
    estudiante_nombre: str
    codigo_estudiante: str
    asignatura_nombre: str = ""
    carrera_id: int | None = None
    carrera_nombre: str | None = None
    periodo_academico_id: int | None = None
    periodo: str = ""
    nivel_texto: str = ""
    oferta_asignatura_id: int | None = None
    matriculacion_id: int | None = None
    numero_matricula: str | None = None
    tipo_inscripcion: str | None = None
    estado_pago_nombre: str | None = None
    total_materias: int = 0
    materias: list[MateriaInscritaItem] = []


class EstadoInscripcionRead(BaseModel):
    id: int
    nombre: str


class GeneroRead(BaseModel):
    id: int
    codigo: str
    nombre: str


class PeriodoAcademicoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    modalidad_academica_id: int | None = None
    modalidad_nombre: str | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    actual: bool = False
    activo: bool = True
    anio_pensum: int | None = None
    malla_id: int | None = None
    malla_nombre: str | None = None
    malla_codigo: str | None = None


class PeriodoAcademicoCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=30)
    nombre: str = Field(min_length=1, max_length=200)
    modalidad_academica_id: int | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    actual: bool = False
    anio_pensum: int | None = None
    malla_id: int | None = None


class PeriodoAcademicoUpdate(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=30)
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    modalidad_academica_id: int | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    actual: bool | None = None
    activo: bool | None = None
    anio_pensum: int | None = None
    malla_id: int | None = None


class ModalidadAcademicaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class CatalogoItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class OfertaAsignaturaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asignatura_id: int
    asignatura_nombre: str
    carrera_id: int | None = None
    carrera_nombre: str | None = None
    modalidad_academica_id: int | None = None
    modalidad_nombre: str | None = None
    periodo_academico_id: int
    periodo_nombre: str
    nivel_academico_id: int | None = None
    nivel_nombre: str | None = None
    turno_id: int | None = None
    turno_nombre: str | None = None
    grupo_id: int | None = None
    grupo_nombre: str | None = None
    activo: bool = True
    codigo_en_carrera: str | None = None


class OfertaAsignaturaCreate(BaseModel):
    asignatura_id: int
    carrera_id: int | None = None
    modalidad_academica_id: int | None = None
    periodo_academico_id: int
    nivel_academico_id: int | None = None
    turno_id: int | None = None
    grupo_id: int | None = None
    cupo_maximo: int | None = Field(default=None, ge=1, le=999)


class OfertaAsignaturaUpdate(BaseModel):
    nivel_academico_id: int | None = None
    turno_id: int | None = None
    grupo_id: int | None = None
    activo: bool | None = None


class EstudianteDropdown(BaseModel):
    id: int
    nombre_completo: str
    cedula_identidad: str | None = None
    codigo_estudiante: str | None = None
    foto_perfil_url: str | None = None
    estado_estudiante: str | None = None
    carrera_nombre: str | None = None


class OfertaAsignaturaDropdown(BaseModel):
    id: int
    label: str


class MatriculacionCreate(BaseModel):
    estudiante_id: int
    oferta_asignatura_id: int
    estado_inscripcion_id: int | None = None
    fecha_inscripcion: date | None = None
    codigo_estudiante_origen: str | None = Field(default=None, max_length=50)
    cedula_identidad_origen: str | None = Field(default=None, max_length=50)
    observacion: str | None = None


class MatriculacionUpdate(BaseModel):
    estado_inscripcion_id: int | None = None
    fecha_inscripcion: date | None = None
    codigo_estudiante_origen: str | None = Field(default=None, max_length=50)
    cedula_identidad_origen: str | None = Field(default=None, max_length=50)
    observacion: str | None = None
    activo: bool | None = None


class SeleccionHorarioMatricula(BaseModel):
    asignatura_id: int
    horario_ids: list[int] = Field(default_factory=list)


class MatriculacionInscribir(BaseModel):
    estudiante_id: int
    carrera_id: int
    periodo_academico_id: int
    asignatura_ids: list[int] = Field(min_length=1)
    nivel_academico_id: int | None = None
    turno_id: int | None = None
    grupo_id: int | None = None
    fecha_matricula: date | None = None
    observacion: str | None = None
    # Horarios elegidos por materia. Si una materia no tiene horarios, se usa la oferta base.
    selecciones: list[SeleccionHorarioMatricula] = Field(default_factory=list)

class AsistenciaMateriaConAsistencia(BaseModel):
    oferta_asignatura_id: int
    asignatura_nombre: str


class AsistenciaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sesion_asistencia_id: int | None = None
    oferta_asignatura_id: int | None = None
    fecha: date | None = None
    estudiante_id: int
    estudiante_nombre: str
    codigo_estudiante: str | None = None
    asignatura_nombre: str
    estado_asistencia_id: int
    estado_asistencia: str | None = None
    observacion: str | None = None
    estado_estudiante: str | None = None
    materias_con_asistencia: list[AsistenciaMateriaConAsistencia] = Field(default_factory=list)

# ── Facultades ──────────────────────────────────────────────────────────────

class FacultadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    descripcion: str | None = None
    activo: bool = True


class FacultadCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=30)
    nombre: str = Field(min_length=1, max_length=180)
    descripcion: str | None = None


class FacultadUpdate(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=30)
    nombre: str | None = Field(default=None, min_length=1, max_length=180)
    descripcion: str | None = None
    activo: bool | None = None


# ── Historial Académico ──────────────────────────────────────────────────────

class HistorialAcademicoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    estudiante_id: int
    estudiante_nombre: str | None = None
    asignatura_id: int
    asignatura_nombre: str | None = None
    carrera_id: int
    carrera_nombre: str | None = None
    facultad_id: int | None = None
    facultad_nombre: str | None = None
    modalidad_academica_id: int
    modalidad_nombre: str | None = None
    periodo_academico_id: int
    periodo_nombre: str | None = None
    nivel_academico_id: int | None = None
    nivel_nombre: str | None = None
    anio_pensum: int | None = None
    nota_final: float | None = None
    resultado: str
    intento_numero: int
    fecha_cierre: date
    observacion: str | None = None


class HistorialAcademicoCreate(BaseModel):
    estudiante_id: int
    estudiante_carrera_id: int | None = None
    inscripcion_id: int | None = None
    asignatura_id: int
    carrera_id: int
    facultad_id: int | None = None
    modalidad_academica_id: int
    periodo_academico_id: int
    nivel_academico_id: int | None = None
    anio_pensum: int | None = None
    nota_final: float | None = Field(default=None, ge=0, le=100)
    resultado: str = Field(pattern=r'^(APROBADA|REPROBADA|CONVALIDADA|ABANDONADA|BAJA|PENDIENTE)$')
    intento_numero: int = Field(default=1, ge=1)
    fecha_cierre: date | None = None
    observacion: str | None = None


# ── Reglas de Promoción ──────────────────────────────────────────────────────

class ReglaPromocionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    modalidad_academica_id: int
    modalidad_nombre: str | None = None
    facultad_id: int | None = None
    carrera_id: int | None = None
    nivel_academico_id: int | None = None
    max_materias_reprobadas: int
    accion_academica: str
    vigencia_desde: date
    vigencia_hasta: date | None = None
    activo: bool
    descripcion: str | None = None


class ReglaPromocionCreate(BaseModel):
    modalidad_academica_id: int
    facultad_id: int | None = None
    carrera_id: int | None = None
    nivel_academico_id: int | None = None
    max_materias_reprobadas: int = Field(ge=1)
    accion_academica: str = Field(
        pattern=r'^(REPITE_ANIO|REPITE_SEMESTRE|REPITE_MODULO|BLOQUEA_AVANCE|OBSERVADO|REQUIERE_REVISION_ACADEMICA)$'
    )
    vigencia_desde: date | None = None
    vigencia_hasta: date | None = None
    descripcion: str | None = None


class ReglaPromocionUpdate(BaseModel):
    max_materias_reprobadas: int | None = Field(default=None, ge=1)
    accion_academica: str | None = Field(
        default=None,
        pattern=r'^(REPITE_ANIO|REPITE_SEMESTRE|REPITE_MODULO|BLOQUEA_AVANCE|OBSERVADO|REQUIERE_REVISION_ACADEMICA)$'
    )
    vigencia_hasta: date | None = None
    activo: bool | None = None
    descripcion: str | None = None
