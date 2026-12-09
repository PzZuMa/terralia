export interface FilaTareaPanel {
  id: string | null;
  titulo: string;
  vence: string | null;
  estado: string;
  expedienteId: string | null;
  expediente: string | null;
  vencida: boolean;
  retrasoDias: number | null;
}

export interface FilaCertificacionPanel {
  id: string | null;
  numero: string;
  fecha: string | null;
  importe: number;
  diasEmitida: number | null;
  tramo: string;
  expedienteId: string | null;
  expediente: string | null;
}

export interface FilaTramitePanel {
  id: string | null;
  tramite: string;
  organismo: string | null;
  estado: string;
  fechaSolicitud: string | null;
  diasDesdeSolicitud: number | null;
  refExpediente: string | null;
  expedienteId: string | null;
  atascada: boolean;
  expediente: string | null;
}

export interface FilaEncargoPanel {
  id: string | null;
  titulo: string;
  cliente: string | null;
  tipo: string | null;
  estado: string;
  importe: number;
  probabilidad: number;
  ponderado: number;
  fecha: string | null;
  diasDesdeFecha: number | null;
}

export interface FilaExpedientePanel {
  id: string | null;
  ref: string | null;
  titulo: string | null;
  estado: string | null;
  diasDesdeUltimaActa: number | null;
}

export interface MesCertificaciones {
  mes: string;
  cobradas: number;
  emitidas: number;
}

export interface TarjetasPanel {
  expedientes: number;
  enObra: number;
  clientes: number;
  encargosEnJuego: number;
  ponderado: number;
}

export interface TareasPanel {
  abiertas: number;
  vencidas: number;
  proximas7dias: number;
  sinFecha: number;
  enCurso: number;
  lista: FilaTareaPanel[];
}

export interface CobrosPanel {
  emitidas: number;
  totalPendiente: number;
  antiguedad: Record<string, number>;
}

export interface EncargosPanel {
  enJuego: number;
  ganados: number;
  perdidos: number;
  tasaExito: number | null;
  ponderado: number;
  propuestasSinRespuesta30d: FilaEncargoPanel[];
}

export interface ConteosPanel {
  [clave: string]: number;
}

export interface ParteDelDia {
  hoy: string;
  conteos: ConteosPanel;
  tareasHoy: FilaTareaPanel[];
  tareasVencidas: FilaTareaPanel[];
  cobrosPendientes: FilaCertificacionPanel[];
  tramitesAtascados: FilaTramitePanel[];
  encargosTop: FilaEncargoPanel[];
}

export interface RiesgosPanel {
  conteos: ConteosPanel;
  tareasVencidas: FilaTareaPanel[];
  tareas7d: FilaTareaPanel[];
  cobrosPorTramo: Record<string, number>;
  tramitesAtascados: FilaTramitePanel[];
  expedientesEnObraSinActa30d: FilaExpedientePanel[];
  propuestasSinRespuesta30d: FilaEncargoPanel[];
}

export interface PlanSemanal {
  hoy: string;
  desde: string;
  hasta: string;
  conteos: ConteosPanel;
  tareasVencidas: FilaTareaPanel[];
  tareas7d: FilaTareaPanel[];
  cobrosPendientes: FilaCertificacionPanel[];
  tramitesAtascados: FilaTramitePanel[];
  expedientesEnObraSinActa30d: FilaExpedientePanel[];
}

export interface IndicadoresPanel {
  parteDelDia: ParteDelDia;
  riesgos: RiesgosPanel;
  planSemanal: PlanSemanal;
}

export interface PanelOficina {
  ok: boolean;
  hoy: string;
  generadoEn: string;
  tarjetas: TarjetasPanel;
  tareas: TareasPanel;
  cobros: CobrosPanel;
  certificacionesPorMes: MesCertificaciones[];
  encargos: EncargosPanel;
  tareasVencidas: FilaTareaPanel[];
  tareas7d: FilaTareaPanel[];
  cobrosPendientes: FilaCertificacionPanel[];
  tramitesAtascados: FilaTramitePanel[];
  encargosTop: FilaEncargoPanel[];
  enObraSinActa30d: FilaExpedientePanel[];
  indicadores: IndicadoresPanel;
}
