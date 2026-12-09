export interface AuditoriaUsuario {
  creadoPorId?: string | null;
  creadoPor?: string | null;
  actualizadoPorId?: string | null;
  actualizadoPor?: string | null;
}

export interface Cliente extends AuditoriaUsuario {
  id: string;
  nombre: string;
  nif: string | null;
  contacto: string | null;
  telefono: string | null;
  email: string | null;
  direccion: string | null;
  notas: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface Expediente extends AuditoriaUsuario {
  id: string;
  ref: string;
  titulo: string;
  clienteId: string | null;
  obraId: string | null;
  direccion: string | null;
  municipio: string | null;
  tipo: string | null;
  estado: string | null;
  honorarios: number | null;
  horasPrevistas: number | null;
  notas: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface Encargo extends AuditoriaUsuario {
  id: string;
  titulo: string;
  cliente: string | null;
  tipo: string | null;
  importe: number | null;
  probabilidad: number | null;
  fecha: string | null;
  estado: string | null;
  horasEstimadas: number | null;
  notas: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaCliente {
  nombre: string;
  nif?: string | null;
  contacto?: string | null;
  telefono?: string | null;
  email?: string | null;
  direccion?: string | null;
  notas?: string | null;
}

export interface EntradaExpediente {
  ref: string;
  titulo: string;
  clienteId?: string | null;
  obraId?: string | null;
  direccion?: string | null;
  municipio?: string | null;
  tipo?: string | null;
  estado?: string | null;
  honorarios?: number | null;
  horasPrevistas?: number | null;
  notas?: string | null;
}

export interface EntradaEncargo {
  titulo: string;
  cliente?: string | null;
  tipo?: string | null;
  importe?: number | null;
  probabilidad?: number | null;
  fecha?: string | null;
  estado?: string | null;
  horasEstimadas?: number | null;
  notas?: string | null;
}

export interface ResultadoBusqueda {
  vista: string;
  col: string;
  id: string;
  titulo: string;
  detalle: string;
}

// ---------------------------------------------------------------------------
// EX-05 · Órdenes, certificaciones, actas y licencias
// ---------------------------------------------------------------------------

export interface Orden extends AuditoriaUsuario {
  id: string;
  fecha: string;
  expedienteId: string;
  tipo: string | null;
  descripcion: string;
  creadoEn: string;
  actualizadoEn: string;
}

export interface Certificacion extends AuditoriaUsuario {
  id: string;
  numero: string;
  fecha: string;
  expedienteId: string;
  importe: number | null;
  estado: string | null;
  concepto: string | null;
  fechaEmision: string | null;
  fechaCobro: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface Acta extends AuditoriaUsuario {
  id: string;
  fecha: string;
  expedienteId: string;
  tipo: string | null;
  participantes: string | null;
  resumen: string;
  creadoEn: string;
  actualizadoEn: string;
}

export interface Licencia extends AuditoriaUsuario {
  id: string;
  expedienteId: string;
  tramite: string;
  organismo: string | null;
  fechaSolicitud: string | null;
  refExpediente: string | null;
  estado: string | null;
  notas: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaOrden {
  fecha: string;
  expedienteId: string;
  tipo?: string | null;
  descripcion: string;
}

export interface EntradaCertificacion {
  numero: string;
  fecha: string;
  expedienteId: string;
  importe?: number | null;
  estado?: string | null;
  concepto?: string | null;
  fechaEmision?: string | null;
  fechaCobro?: string | null;
}

export interface EntradaActa {
  fecha: string;
  expedienteId: string;
  tipo?: string | null;
  participantes?: string | null;
  resumen: string;
}

export interface EntradaLicencia {
  expedienteId: string;
  tramite: string;
  organismo?: string | null;
  fechaSolicitud?: string | null;
  refExpediente?: string | null;
  estado?: string | null;
  notas?: string | null;
}

// Hechos deterministas calculados en servidor: el cliente no los recalcula.
export interface TramiteHecho {
  id: string;
  tramite: string | null;
  organismo: string | null;
  estado: string;
  fechaSolicitud: string | null;
  diasDesdeSolicitud: number | null;
  refExpediente: string | null;
  expedienteId: string | null;
  atascada: boolean;
}

export interface HechosLicencias {
  tramites: TramiteHecho[];
  atascadas: TramiteHecho[];
  resumen: {
    total: number;
    enCurso: number;
    subsanacion: number;
    atascadas: number;
  };
}

export interface CertificacionPendienteHecho {
  id: string;
  numero: string | null;
  fecha: string | null;
  importe: number;
  diasEmitida: number | null;
  tramo: string;
  expedienteId: string | null;
}

export interface HechosCertificaciones {
  pendientes: CertificacionPendienteHecho[];
  antiguedad: Record<string, number>;
  importePorEstado: Record<string, number>;
  numeracionDuplicada: Array<{ numero: string | null; expedienteId: string | null }>;
  dso: number | null;
  dsoCobradas: number;
}

export interface HechosOficina {
  ok: boolean;
  licencias: HechosLicencias;
  certificaciones: HechosCertificaciones;
}

export interface ConsultaActa {
  id: string;
  t: string;
  usuario: string;
  usuarioId: string | null;
  pregunta: string;
  respuesta: string;
  fuentes: unknown[];
  valoracion: number | null;
  minutosAhorrados: number | null;
}

export interface Pronunciamiento {
  decision: "GO" | "GO CON AJUSTES" | "NO-GO";
  fecha: string;
  por: string;
  porId: string | null;
}

export interface ActaEvaluacion {
  consultas: ConsultaActa[];
  pronunciamiento: Pronunciamiento | null;
}

export interface EntradaConsulta {
  pregunta: string;
  respuesta: string;
  fuentes?: unknown[];
  valoracion?: number | null;
  minutosAhorrados?: number | null;
}

// ---------------------------------------------------------------------------
// EX-06 · Tareas, lecciones, peritaciones y apuntes
// ---------------------------------------------------------------------------

// ``estado`` es el campo canónico y ``hecha`` el booleano antiguo; el servidor
// los devuelve siempre coherentes, así que el cliente no los recalcula.
export interface Tarea extends AuditoriaUsuario {
  id: string;
  titulo: string;
  vence: string | null;
  expedienteId: string | null;
  estado: string;
  notas: string | null;
  hecha: boolean;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaTarea {
  titulo: string;
  vence?: string | null;
  expedienteId?: string | null;
  estado?: string | null;
  notas?: string | null;
  hecha?: boolean | null;
}

export interface Leccion extends AuditoriaUsuario {
  id: string;
  fecha: string;
  ambito: string | null;
  titulo: string;
  detalle: string;
  expedienteId: string | null;
  aplicada: boolean;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaLeccion {
  fecha: string;
  ambito?: string | null;
  titulo: string;
  detalle: string;
  expedienteId?: string | null;
  aplicada?: boolean | null;
}

export interface Peritacion extends AuditoriaUsuario {
  id: string;
  fecha: string;
  tipo: string | null;
  cliente: string | null;
  expedienteId: string | null;
  elemento: string | null;
  hipotesis: string | null;
  hallazgos: string | null;
  causa: string | null;
  estado: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaPeritacion {
  fecha: string;
  tipo?: string | null;
  cliente?: string | null;
  expedienteId?: string | null;
  elemento?: string | null;
  hipotesis?: string | null;
  hallazgos?: string | null;
  causa?: string | null;
  estado?: string | null;
}

export interface Apunte extends AuditoriaUsuario {
  id: string;
  fecha: string;
  tipo: string;
  categoria: string | null;
  concepto: string;
  importe: number;
  expedienteId: string | null;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaApunte {
  fecha: string;
  tipo: string;
  categoria?: string | null;
  concepto: string;
  importe: number;
  expedienteId?: string | null;
}

export interface ResultadoLeccionATarea {
  tarea: Tarea;
  leccion: Leccion;
}
