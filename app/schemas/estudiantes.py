from datetime import date

from pydantic import BaseModel, EmailStr


class EstudianteCreate(BaseModel):
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    extension_ci: str | None = None
    codigo_estudiante: str | None = None
    nombres: str
    apellido_paterno: str | None = None
    apellido_materno: str | None = None
    genero_id: int | None = None
    telefono: str | None = None
    correo: EmailStr | None = None
    correo_institucional: str | None = None
    estado_estudiante_id: int | None = 1
    observacion: str | None = None
    activo: bool = True
    carrera_id: int | None = None
    fecha_inscripcion: date | None = None
    trabaja: bool = False
    lugar_trabajo: str | None = None
    horario_trabajo: str | None = None
    plan_pago_id: int | None = None
    # Datos personales extendidos
    fecha_nacimiento: date | None = None
    gestion_ingreso: date | None = None
    direccion: str | None = None
    # Bachillerato
    nombre_colegio: str | None = None
    tipo_colegio: str | None = None
    ciudad_colegio: str | None = None
    anio_bachiller: int | None = None
    anio_diploma: int | None = None
    es_bth: bool = False
    # Apoderado
    apoderado_nombre: str | None = None
    apoderado_relacion: str | None = None
    apoderado_direccion: str | None = None
    apoderado_ci: str | None = None
    apoderado_telefono: str | None = None
    # Referencia
    referencia_nombre_completo: str | None = None
    referencia_parentesco: str | None = None
    referencia_telefono: str | None = None
    # Inscripción
    turno_id: int | None = None
    periodo_ingreso_id: int | None = None
    tipo_inscripcion: str | None = None
    # Registrador (marketing)
    registrado_por_id: int | None = None


class EstudianteUpdate(BaseModel):
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    extension_ci: str | None = None
    codigo_estudiante: str | None = None
    nombres: str | None = None
    apellido_paterno: str | None = None
    apellido_materno: str | None = None
    genero_id: int | None = None
    telefono: str | None = None
    correo: EmailStr | None = None
    correo_institucional: str | None = None
    estado_estudiante_id: int | None = None
    observacion: str | None = None
    activo: bool | None = None
    trabaja: bool | None = None
    lugar_trabajo: str | None = None
    horario_trabajo: str | None = None  # filtrado por _COLS_NO_EXISTEN, compatibilidad
    plan_pago_id: int | None = None     # filtrado por _COLS_NO_EXISTEN, compatibilidad
    carrera_id: int | None = None
    fecha_nacimiento: date | None = None
    fecha_inscripcion: date | None = None
    gestion_ingreso: date | None = None
    direccion: str | None = None
    nombre_colegio: str | None = None
    tipo_colegio: str | None = None
    ciudad_colegio: str | None = None
    anio_bachiller: int | None = None
    anio_diploma: int | None = None
    es_bth: bool | None = None
    apoderado_nombre: str | None = None
    apoderado_relacion: str | None = None
    apoderado_direccion: str | None = None
    apoderado_ci: str | None = None
    apoderado_telefono: str | None = None
    referencia_nombre_completo: str | None = None
    referencia_parentesco: str | None = None
    referencia_telefono: str | None = None
    turno_id: int | None = None
    periodo_ingreso_id: int | None = None
    tipo_inscripcion: str | None = None
    registrado_por_id: int | None = None


class EstudianteReinscripcionMKT(BaseModel):
    # Marketing puede corregir los datos que registró. El código y el correo
    # institucional se generan automáticamente si aún no existen.
    nombres: str | None = None
    apellido_paterno: str | None = None
    apellido_materno: str | None = None
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    extension_ci: str | None = None
    fecha_nacimiento: date | None = None
    telefono: str | None = None
    correo: EmailStr | None = None
    genero_id: int | None = None
    direccion: str | None = None
    trabaja: bool | None = None
    lugar_trabajo: str | None = None
    nombre_colegio: str | None = None
    tipo_colegio: str | None = None
    ciudad_colegio: str | None = None
    anio_bachiller: int | None = None
    anio_diploma: int | None = None
    es_bth: bool | None = None
    apoderado_nombre: str | None = None
    apoderado_relacion: str | None = None
    apoderado_direccion: str | None = None
    apoderado_ci: str | None = None
    apoderado_telefono: str | None = None
    referencia_nombre_completo: str | None = None
    referencia_parentesco: str | None = None
    referencia_telefono: str | None = None
    estado_estudiante_id: int | None = None
    carrera_id: int | None = None
    plan_pago_id: int | None = None
    observacion: str | None = None
    activo: bool | None = None
    turno_id: int | None = None
    periodo_ingreso_id: int | None = None
    tipo_inscripcion: str | None = None
    horario_trabajo: str | None = None


class EstudianteEstadoUpdate(BaseModel):
    estado_estudiante_id: int
    causa: str | None = None
    observacion: str | None = None
    documento_url: str | None = None


class EstudiantesEstadoLoteIn(BaseModel):
    estudiante_ids: list[int] = []
    estado_estudiante_id: int
    estado_origen_id: int | None = None


class EstudianteActivoUpdate(BaseModel):
    activo: bool


class EstadoEstudianteRead(BaseModel):
    id: int
    nombre: str


class EstudianteRead(BaseModel):
    id: int
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    extension_ci: str | None = None
    nombres: str
    apellido_paterno: str | None = None
    apellido_materno: str | None = None
    nombre_completo: str
    telefono: str | None = None
    correo: str | None = None
    correo_institucional: str | None = None
    genero_id: int | None = None
    genero_nombre: str | None = None
    estado_estudiante_id: int | None = None
    estado_estudiante_nombre: str | None = None
    observacion: str | None = None
    activo: bool
    codigo_estudiante: str | None = None
    trabaja: bool = False
    lugar_trabajo: str | None = None
    horario_trabajo: str | None = None
    plan_pago_id: int | None = None
    plan_pago_nombre: str | None = None
    carrera_id: int | None = None
    carrera_nombre: str | None = None
    carrera_preinscripcion_id: int | None = None
    facultad_nombre: str | None = None
    facultad_codigo: str | None = None
    # Datos personales extendidos
    fecha_nacimiento: date | None = None
    fecha_inscripcion: date | None = None
    gestion_ingreso: date | None = None
    direccion: str | None = None
    # Bachillerato
    nombre_colegio: str | None = None
    tipo_colegio: str | None = None
    ciudad_colegio: str | None = None
    anio_bachiller: int | None = None
    anio_diploma: int | None = None
    es_bth: bool = False
    # Apoderado
    apoderado_nombre: str | None = None
    apoderado_relacion: str | None = None
    apoderado_direccion: str | None = None
    apoderado_ci: str | None = None
    apoderado_telefono: str | None = None
    # Referencia
    referencia_nombre_completo: str | None = None
    referencia_parentesco: str | None = None
    referencia_telefono: str | None = None
    # Inscripción
    turno_id: int | None = None
    turno_nombre: str | None = None
    periodo_ingreso_id: int | None = None
    tipo_inscripcion: str | None = None
    # Registrador (marketing)
    registrado_por_id: int | None = None
    registrado_por_nombre: str | None = None
    # Documentos y Fotos
    foto_perfil_url: str | None = None
    foto_ci_url: str | None = None
    foto_diploma_url: str | None = None
    ci_duplicado: bool = False
