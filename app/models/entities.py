from datetime import datetime
from sqlalchemy import (
    BOOLEAN, DATE, SMALLINT, TIME, BigInteger, Integer,
    ForeignKey, SmallInteger, Text, UniqueConstraint,
    DateTime, Numeric, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Genero(Base):
    __tablename__ = "generos"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    estudiantes: Mapped[list["Estudiante"]] = relationship(back_populates="genero")


class Turno(Base):
    __tablename__ = "turnos"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="turno")
    periodos_clase: Mapped[list["PeriodoClase"]] = relationship(back_populates="turno")


class PeriodoClase(Base):
    __tablename__ = "periodos_clase"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    turno_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("sgetecba.turnos.id", ondelete="RESTRICT"), nullable=False
    )
    es_modular: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    hora_inicio: Mapped[object] = mapped_column(TIME, nullable=False)
    hora_fin: Mapped[object] = mapped_column(TIME, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    turno: Mapped["Turno"] = relationship(back_populates="periodos_clase")


class Grupo(Base):
    __tablename__ = "grupos"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="grupo")


class ModalidadAcademica(Base):
    __tablename__ = "modalidades_academicas"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    periodos: Mapped[list["PeriodoAcademico"]] = relationship(back_populates="modalidad")
    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="modalidad")


class NivelAcademico(Base):
    __tablename__ = "niveles_academicos"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="nivel")


class EstadoEstudiante(Base):
    __tablename__ = "estados_estudiante"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    estudiantes: Mapped[list["Estudiante"]] = relationship(back_populates="estado_estudiante")


class EstadoAsistencia(Base):
    __tablename__ = "estados_asistencia"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    cuenta_como_falta: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    cuenta_como_abandono: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)


class EstadoInscripcion(Base):
    __tablename__ = "estados_inscripcion"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    inscripciones: Mapped[list["Inscripcion"]] = relationship(back_populates="estado_inscripcion")


class MotivoAbandono(Base):
    __tablename__ = "motivos_abandono"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    abandonos: Mapped[list["AbandonoEstudiante"]] = relationship(back_populates="motivo_abandono")


class Facultad(Base):
    __tablename__ = "facultades"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    carreras: Mapped[list["Carrera"]] = relationship(back_populates="facultad")
    estudiante_facultades: Mapped[list["EstudianteFacultad"]] = relationship(back_populates="facultad")


class Carrera(Base):
    __tablename__ = "carreras"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    nombre_oficial: Mapped[str | None] = mapped_column(Text)
    duracion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    facultad_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.facultades.id", ondelete="RESTRICT")
    )

    facultad: Mapped["Facultad | None"] = relationship(back_populates="carreras")
    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="carrera")


class PeriodoAcademico(Base):
    __tablename__ = "periodos_academicos"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    modalidad_academica_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.modalidades_academicas.id", ondelete="RESTRICT")
    )
    fecha_inicio: Mapped[str | None] = mapped_column(DATE)
    fecha_fin: Mapped[str | None] = mapped_column(DATE)
    actual: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    anio_pensum: Mapped[int | None] = mapped_column(Integer, nullable=True)
    malla_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    modalidad: Mapped["ModalidadAcademica | None"] = relationship(back_populates="periodos")
    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="periodo")


class Asignatura(Base):
    __tablename__ = "asignaturas"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    nombre_normalizado: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    ofertas_asignaturas: Mapped[list["OfertaAsignatura"]] = relationship(back_populates="asignatura")


class OfertaAsignatura(Base):
    __tablename__ = "ofertas_asignaturas"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    asignatura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.asignaturas.id", ondelete="RESTRICT"), nullable=False
    )
    carrera_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.carreras.id", ondelete="RESTRICT"), nullable=False
    )
    modalidad_academica_id: Mapped[int] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.modalidades_academicas.id", ondelete="RESTRICT"), nullable=False
    )
    periodo_academico_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.periodos_academicos.id", ondelete="RESTRICT"), nullable=False
    )
    nivel_academico_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.niveles_academicos.id", ondelete="RESTRICT")
    )
    turno_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.turnos.id", ondelete="RESTRICT")
    )
    grupo_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.grupos.id", ondelete="RESTRICT")
    )
    nombre_dia: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    asignatura: Mapped["Asignatura"] = relationship(back_populates="ofertas_asignaturas")
    carrera: Mapped["Carrera"] = relationship(back_populates="ofertas_asignaturas")
    modalidad: Mapped["ModalidadAcademica"] = relationship(back_populates="ofertas_asignaturas")
    periodo: Mapped["PeriodoAcademico"] = relationship(back_populates="ofertas_asignaturas")
    nivel: Mapped["NivelAcademico | None"] = relationship(back_populates="ofertas_asignaturas")
    turno: Mapped["Turno | None"] = relationship(back_populates="ofertas_asignaturas")
    grupo: Mapped["Grupo | None"] = relationship(back_populates="ofertas_asignaturas")
    inscripciones: Mapped[list["Inscripcion"]] = relationship(back_populates="oferta_asignatura")
    sesiones: Mapped[list["SesionAsistencia"]] = relationship(back_populates="oferta_asignatura")
    asignaciones_docente: Mapped[list["AsignacionDocente"]] = relationship(back_populates="oferta_asignatura")
    horarios: Mapped[list["HorarioClase"]] = relationship(back_populates="oferta_asignatura")
    clases_planificadas: Mapped[list["ClasePlanificada"]] = relationship(back_populates="oferta_asignatura")


class Docente(Base):
    __tablename__ = "docentes"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    codigo_docente: Mapped[str | None] = mapped_column(Text)
    nombres: Mapped[str] = mapped_column(Text, nullable=False)
    apellidos: Mapped[str] = mapped_column(Text, nullable=False)
    cedula_identidad: Mapped[str | None] = mapped_column(Text)
    emision_ci: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    correo: Mapped[str | None] = mapped_column(Text)
    profesion: Mapped[str | None] = mapped_column(Text)
    usuario_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id")
    )
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    usuario: Mapped["Usuario | None"] = relationship(back_populates="docente")
    asignaciones: Mapped[list["AsignacionDocente"]] = relationship(back_populates="docente")


class AsignacionDocente(Base):
    __tablename__ = "asignaciones_docente"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    docente_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.docentes.id"), nullable=False
    )
    oferta_asignatura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.ofertas_asignaturas.id"), nullable=False
    )
    fecha_inicio: Mapped[str | None] = mapped_column(DATE)
    fecha_fin: Mapped[str | None] = mapped_column(DATE)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    docente: Mapped["Docente"] = relationship(back_populates="asignaciones")
    oferta_asignatura: Mapped["OfertaAsignatura"] = relationship(back_populates="asignaciones_docente")
    sesiones: Mapped[list["SesionAsistencia"]] = relationship(back_populates="asignacion_docente")
    horarios: Mapped[list["HorarioClase"]] = relationship(back_populates="asignacion_docente")
    clases_planificadas: Mapped[list["ClasePlanificada"]] = relationship(back_populates="asignacion_docente")


class HorarioClase(Base):
    __tablename__ = "horario_clases"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    oferta_asignatura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.ofertas_asignaturas.id"), nullable=False
    )
    asignacion_docente_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.asignaciones_docente.id")
    )
    dia_semana: Mapped[int] = mapped_column(SMALLINT, nullable=False)
    hora_inicio: Mapped[str] = mapped_column(TIME, nullable=False)
    hora_fin: Mapped[str] = mapped_column(TIME, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    oferta_asignatura: Mapped["OfertaAsignatura"] = relationship(back_populates="horarios")
    asignacion_docente: Mapped["AsignacionDocente | None"] = relationship(back_populates="horarios")


class ClasePlanificada(Base):
    __tablename__ = "clases_planificadas"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    oferta_asignatura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.ofertas_asignaturas.id"), nullable=False
    )
    asignacion_docente_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.asignaciones_docente.id")
    )
    fecha_planificada: Mapped[str] = mapped_column(DATE, nullable=False)
    hora_inicio: Mapped[str] = mapped_column(TIME, nullable=False)
    hora_fin: Mapped[str] = mapped_column(TIME, nullable=False)
    estado: Mapped[str] = mapped_column(Text, nullable=False, default="PROGRAMADA")
    observacion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    oferta_asignatura: Mapped["OfertaAsignatura"] = relationship(back_populates="clases_planificadas")
    asignacion_docente: Mapped["AsignacionDocente | None"] = relationship(back_populates="clases_planificadas")


class Estudiante(Base):
    __tablename__ = "estudiantes"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cedula_identidad: Mapped[str | None] = mapped_column(Text)
    nombres: Mapped[str] = mapped_column(Text, nullable=False)
    apellido_paterno: Mapped[str | None] = mapped_column(Text)
    apellido_materno: Mapped[str | None] = mapped_column(Text)
    nombre_completo: Mapped[str | None] = mapped_column(Text)
    codigo_estudiante: Mapped[str | None] = mapped_column(Text)
    fecha_nacimiento: Mapped[str | None] = mapped_column(DATE)
    genero_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.generos.id", ondelete="RESTRICT")
    )
    estado_estudiante_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.estados_estudiante.id", ondelete="RESTRICT")
    )
    phone: Mapped[str | None] = mapped_column(Text)
    correo: Mapped[str | None] = mapped_column(Text)
    observacion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    genero: Mapped["Genero | None"] = relationship(back_populates="estudiantes")
    estado_estudiante: Mapped["EstadoEstudiante | None"] = relationship(back_populates="estudiantes")
    inscripciones: Mapped[list["Inscripcion"]] = relationship(back_populates="estudiante")
    detalles_asistencia: Mapped[list["DetalleAsistencia"]] = relationship(back_populates="estudiante")
    abandonos: Mapped[list["AbandonoEstudiante"]] = relationship(back_populates="estudiante")
    facultades: Mapped[list["EstudianteFacultad"]] = relationship(back_populates="estudiante")


class Inscripcion(Base):
    __tablename__ = "inscripciones"
    __table_args__ = (
        UniqueConstraint(
            "estudiante_id", "oferta_asignatura_id",
            name="ux_inscripcion_estudiante_oferta_activo",
        ),
        {"schema": "sgetecba", "extend_existing": True},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    oferta_asignatura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.ofertas_asignaturas.id", ondelete="RESTRICT"), nullable=False
    )
    estado_inscripcion_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.estados_inscripcion.id", ondelete="RESTRICT")
    )
    matriculacion_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.matriculaciones.id", ondelete="SET NULL"), nullable=True
    )
    fecha_inscripcion: Mapped[str | None] = mapped_column(DATE)
    fecha_baja: Mapped[str | None] = mapped_column(DATE)
    codigo_estudiante_origen: Mapped[str | None] = mapped_column(Text)
    cedula_identidad_origen: Mapped[str | None] = mapped_column(Text)
    observacion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    estudiante: Mapped["Estudiante"] = relationship(back_populates="inscripciones")
    oferta_asignatura: Mapped["OfertaAsignatura"] = relationship(back_populates="inscripciones")
    estado_inscripcion: Mapped["EstadoInscripcion | None"] = relationship(back_populates="inscripciones")
    detalles_asistencia: Mapped[list["DetalleAsistencia"]] = relationship(back_populates="inscripcion")
    abandonos: Mapped[list["AbandonoEstudiante"]] = relationship(back_populates="inscripcion")
    faltas: Mapped[list["Falta"]] = relationship(back_populates="inscripcion")


class SesionAsistencia(Base):
    __tablename__ = "sesiones_asistencia"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    oferta_asignatura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.ofertas_asignaturas.id", ondelete="RESTRICT"), nullable=False
    )
    asignacion_docente_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.asignaciones_docente.id", ondelete="SET NULL")
    )
    fecha_clase: Mapped[str] = mapped_column(DATE, nullable=False)
    estado_sesion: Mapped[str] = mapped_column(Text, nullable=False, default="PROGRAMADA")
    observacion_general: Mapped[str | None] = mapped_column(Text)
    hora_inicio: Mapped[str | None] = mapped_column(TIME)
    hora_fin: Mapped[str | None] = mapped_column(TIME)
    creado_por: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    clase_planificada_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.clases_planificadas.id", ondelete="SET NULL")
    )
    docente_asistio: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    verificado_por: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    verificado_en: Mapped[str | None] = mapped_column(DateTime(timezone=True))
    conteo_presentes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conteo_faltas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conteo_retrasos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conteo_licencias: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    oferta_asignatura: Mapped["OfertaAsignatura"] = relationship(back_populates="sesiones")
    asignacion_docente: Mapped["AsignacionDocente | None"] = relationship(back_populates="sesiones")
    detalles: Mapped[list["DetalleAsistencia"]] = relationship(back_populates="sesion")


class DetalleAsistencia(Base):
    __tablename__ = "detalle_asistencia"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    sesion_asistencia_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.sesiones_asistencia.id", ondelete="CASCADE"), nullable=False
    )
    inscripcion_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.inscripciones.id", ondelete="RESTRICT"), nullable=False
    )
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    estado_asistencia_id: Mapped[int] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.estados_asistencia.id", ondelete="RESTRICT"), nullable=False
    )
    observacion: Mapped[str | None] = mapped_column(Text)
    registrado_por: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    modificado_por_asistente: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    estado_original_docente_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.estados_asistencia.id", ondelete="SET NULL")
    )

    sesion: Mapped["SesionAsistencia"] = relationship(back_populates="detalles")
    inscripcion: Mapped["Inscripcion"] = relationship(back_populates="detalles_asistencia")
    estudiante: Mapped["Estudiante"] = relationship(back_populates="detalles_asistencia")
    faltas: Mapped[list["Falta"]] = relationship(back_populates="detalle_asistencia")


class LicenciaEstudiante(Base):
    __tablename__ = "licencias_estudiantes"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    fecha_inicio: Mapped[str] = mapped_column(DATE, nullable=False)
    fecha_fin: Mapped[str] = mapped_column(DATE, nullable=False)
    motivo: Mapped[str] = mapped_column(Text, nullable=False)
    documento_adjunto: Mapped[str | None] = mapped_column(Text)
    registrado_por: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    creado_en: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actualizado_en: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    eliminado_en: Mapped[str | None] = mapped_column(DateTime(timezone=True))

    estudiante: Mapped["Estudiante"] = relationship()


class Falta(Base):
    __tablename__ = "faltas"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    detalle_asistencia_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.detalle_asistencia.id", ondelete="CASCADE"), nullable=False
    )
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    inscripcion_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.inscripciones.id", ondelete="RESTRICT"), nullable=False
    )
    fecha_falta: Mapped[str] = mapped_column(DATE, nullable=False)
    justificado: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    detalle_justificacion: Mapped[str | None] = mapped_column(Text)

    detalle_asistencia: Mapped["DetalleAsistencia"] = relationship(back_populates="faltas")
    inscripcion: Mapped["Inscripcion"] = relationship(back_populates="faltas")


class AbandonoEstudiante(Base):
    __tablename__ = "abandonos_estudiantes"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    inscripcion_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.inscripciones.id", ondelete="SET NULL")
    )
    motivo_abandono_id: Mapped[int | None] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.motivos_abandono.id")
    )
    registrado_por: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    fecha_abandono: Mapped[str] = mapped_column(DATE, nullable=False)
    tipo_abandono: Mapped[str] = mapped_column(Text, nullable=False, default="MATERIA")
    observacion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    estudiante: Mapped["Estudiante"] = relationship(back_populates="abandonos")
    inscripcion: Mapped["Inscripcion | None"] = relationship(back_populates="abandonos")
    motivo_abandono: Mapped["MotivoAbandono | None"] = relationship(back_populates="abandonos")


class Rol(Base):
    __tablename__ = "roles"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    usuario_roles: Mapped[list["UsuarioRol"]] = relationship(back_populates="rol")


class Usuario(Base):
    __tablename__ = "usuarios"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    nombre_usuario: Mapped[str] = mapped_column(Text, nullable=False)
    nombre_completo: Mapped[str] = mapped_column(Text, nullable=False)
    correo: Mapped[str | None] = mapped_column(Text)
    hash_contrasena: Mapped[str] = mapped_column(Text, nullable=False)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    usuario_roles: Mapped[list["UsuarioRol"]] = relationship(back_populates="usuario")
    docente: Mapped["Docente | None"] = relationship(back_populates="usuario")


class UsuarioRol(Base):
    __tablename__ = "usuario_roles"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="CASCADE"), nullable=False
    )
    rol_id: Mapped[int] = mapped_column(
        SMALLINT, ForeignKey("sgetecba.roles.id", ondelete="RESTRICT"), nullable=False
    )

    usuario: Mapped["Usuario"] = relationship(back_populates="usuario_roles")
    rol: Mapped["Rol"] = relationship(back_populates="usuario_roles")


class EstudianteFacultad(Base):
    __tablename__ = "estudiante_facultades"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    facultad_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.facultades.id", ondelete="RESTRICT"), nullable=False
    )
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)

    estudiante: Mapped["Estudiante"] = relationship(back_populates="facultades")
    facultad: Mapped["Facultad"] = relationship(back_populates="estudiante_facultades")


class Matriculacion(Base):
    __tablename__ = "matriculaciones"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    numero_matricula: Mapped[str | None] = mapped_column(Text)
    estudiante_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.estudiantes.id", ondelete="RESTRICT"), nullable=False
    )
    carrera_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.carreras.id", ondelete="RESTRICT"), nullable=False
    )
    periodo_academico_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.periodos_academicos.id", ondelete="RESTRICT"), nullable=False
    )
    plan_pago_id: Mapped[int | None] = mapped_column(SMALLINT, nullable=True)
    estado_pago_id: Mapped[int | None] = mapped_column(SMALLINT, nullable=True)
    turno_id: Mapped[int | None] = mapped_column(SMALLINT, nullable=True)
    grupo_id: Mapped[int | None] = mapped_column(SMALLINT, nullable=True)
    tipo_inscripcion: Mapped[str | None] = mapped_column(Text, default="NUEVO")
    fecha_matricula: Mapped[str | None] = mapped_column(DATE)
    observacion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)


class ParametroInstitucional(Base):
    __tablename__ = "parametros_institucionales"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    clave: Mapped[str] = mapped_column(Text, nullable=False)
    valor: Mapped[str] = mapped_column(Text, nullable=False)
    tipo: Mapped[str] = mapped_column(Text, nullable=False, default="TEXT")
    descripcion: Mapped[str | None] = mapped_column(Text)
    modificable: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)


class Calificacion(Base):
    __tablename__ = "calificaciones"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    inscripcion_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.inscripciones.id", ondelete="RESTRICT"), nullable=False
    )
    tipo_nota: Mapped[str] = mapped_column(Text, nullable=False)
    valor: Mapped[float] = mapped_column(Numeric, nullable=False)
    aprobado: Mapped[bool | None] = mapped_column(BOOLEAN)
    registrado_por: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    fecha_registro: Mapped[str] = mapped_column(DATE, nullable=False)
    observacion: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)


class TurnoCaja(Base):
    __tablename__ = "turnos_caja"
    __table_args__ = {"schema": "sgetecba", "extend_existing": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="RESTRICT"), nullable=False
    )
    fecha_apertura: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    fecha_cierre: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    monto_inicial: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_efectivo_cobrado: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_qr_cobrado: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_transferencia_cobrado: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_otros_cobrado: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_recaudado: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_transacciones: Mapped[int] = mapped_column(nullable=False, default=0)
    saldo_esperado_efectivo: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00)
    total_efectivo_real: Mapped[float | None] = mapped_column(Numeric(12, 2))
    diferencia_efectivo: Mapped[float | None] = mapped_column(Numeric(12, 2))
    estado: Mapped[str] = mapped_column(Text, nullable=False, default="ABIERTO")
    cerrado_por_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sgetecba.usuarios.id", ondelete="SET NULL")
    )
    observacion_apertura: Mapped[str | None] = mapped_column(Text)
    observacion_cierre: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
