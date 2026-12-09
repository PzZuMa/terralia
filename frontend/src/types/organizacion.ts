export type Cadencia = "ciclo" | "diaria" | "semanal";
export type EstadoPropuesta = "pendiente" | "aplicada" | "descartada";

export interface MotorOrganizacion {
  grok: boolean;
  modelo: string | null;
  respaldo: string | null;
}

export interface TareaOrganizacion {
  tipo: "skill" | "investigacion";
  cadencia: Cadencia;
  por: string | null;
  clave: string;
  etiqueta: string;
  ultima: string | null;
}

export interface DepartamentoOrganizacion {
  id: string;
  nombre: string;
  icono: string;
  mision: string;
  tareas: TareaOrganizacion[];
}

export interface PropuestaOrganizacion {
  id: string;
  departamento: string;
  origen: Record<string, unknown>;
  col: string;
  item: Record<string, unknown>;
  estado: EstadoPropuesta;
  registroId: string | null;
  creadoEn: string | null;
  decididoEn: string | null;
  decididoPor: string | null;
}

export interface AprendizajeOrganizacion {
  tipo: string;
  skill: string;
  texto: string;
  evidencia: Record<string, unknown>;
  accion?: {
    clave: string;
    cadencia: Cadencia;
    direccion: "subir" | "bajar";
  };
}

export interface FilaSkillOrganizacion {
  skill: string;
  generadas: number;
  aplicadas: number;
  descartadas: number;
  pendientes: number;
  diasMedios: number | null;
  tasaAplicacion: number | null;
}

export interface MetricasOrganizacion {
  skills: FilaSkillOrganizacion[];
  avisos: string[];
  aprendizajes: AprendizajeOrganizacion[];
  progreso: {
    decididas: number;
    objetivo: number;
    texto: string;
  } | null;
  delCopiloto: Record<string, number>;
}

export interface ResumenCiclo {
  id: string;
  inicio: string | null;
  fin: string | null;
  llamadas: number;
  propuestas: number;
  errores: number;
  motor: { proveedor?: string; modelo?: string } | null;
  ms: number | null;
}

export interface EstadoOrganizacion {
  ultimoCiclo: ResumenCiclo | null;
  enCurso: { id: string; inicio: string | null; latido: string | null } | null;
}

export interface BoletinOrganizacion {
  id: string;
  fin: string | null;
  motor: { proveedor?: string; modelo?: string } | null;
  texto: string | null;
}

export interface HistorialCadencia {
  t: string;
  clave: string;
  de: Cadencia;
  a: Cadencia;
  quien: string | null;
  usuarioId: string | null;
}

export interface RespuestaOrganizacion {
  ok: boolean;
  motor: MotorOrganizacion;
  departamentos: DepartamentoOrganizacion[];
  estado: EstadoOrganizacion;
  boletin: BoletinOrganizacion | null;
  bandeja: PropuestaOrganizacion[];
  ciclos: string[];
  metricas: MetricasOrganizacion;
  historialCadencia: HistorialCadencia[];
}

export interface FuenteOrganizacion {
  url: string;
  titulo: string | null;
  citada: boolean;
}

export interface TareaCiclo {
  clave: string;
  tipo: "skill" | "investigacion";
  etiqueta: string;
  vista: string | null;
  skill: string | null;
  refId: string | null;
  ok: boolean;
  hechos?: string[];
  texto?: string | null;
  llm?: boolean;
  fuentes?: FuenteOrganizacion[];
  sinFuentes?: boolean;
  propuestas?: number;
  aplazada?: boolean;
  omitida?: boolean;
  error?: string | null;
  aviso?: string | null;
}

export interface DepartamentoCiclo {
  id: string;
  nombre: string;
  icono: string;
  tareas: TareaCiclo[];
  propuestas: number;
  resumen: string;
}

export interface CicloInforme {
  id: string;
  inicio: string;
  fin?: string;
  estado?: string;
  motor: { proveedor?: string; modelo?: string } | null;
  investigacion?: boolean;
  // Un ciclo en curso aún no tiene informe: el servidor devuelve solo
  // ``{id, inicio, estado}`` y la vista debe mostrarlo sin romperse.
  departamentos?: DepartamentoCiclo[];
  texto?: string | null;
  llamadas?: number;
  propuestas?: number;
  errores?: number;
  bandejaPendiente?: number;
  error?: string;
}

export interface RespuestaCicloOrganizacion {
  ok: boolean;
  ciclo: CicloInforme;
}

export interface RespuestaCadencia {
  ok: boolean;
  clave: string;
  de?: Cadencia;
  a?: Cadencia;
  cadencia?: Cadencia;
  sinCambio?: boolean;
  motivo?: string;
}

export interface RespuestaPropuesta {
  ok: boolean;
  propuesta: PropuestaOrganizacion;
}
