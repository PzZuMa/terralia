export interface Hora {
  id: string;
  t: string;
  usuarioId: string | null;
  usuario: string | null;
  expedienteId: string | null;
  fase: string;
  tipo: string;
  minutos: number;
  nota: string;
  puedeBorrar: boolean;
}

export interface RespuestaHoras {
  ok: boolean;
  horas: Hora[];
  porExpediente: Record<string, number>;
  totalMinutos: number;
  totalSemana: number;
}

export interface EntradaHora {
  expedienteId?: string | null;
  fase?: string | null;
  tipo?: string | null;
  minutos?: number;
  nota?: string | null;
}

export interface AdjuntoDiario {
  id: string;
  nombre: string | null;
  kb: number;
  url: string;
}

export interface EntradaDiario {
  id: string;
  fecha: string;
  tipo: string | null;
  texto: string;
  expedienteId: string | null;
  usuario: string | null;
  origen: string | null;
  creadoPorId: string | null;
  creadoPor: string | null;
  actualizadoPorId: string | null;
  actualizadoPor: string | null;
  fotos: AdjuntoDiario[];
  creadoEn: string;
  actualizadoEn: string;
}

export interface FotoEntrada {
  nombre?: string | null;
  datos: string;
  kb?: number;
}

export interface EntradaDiarioAlta {
  fecha?: string | null;
  tipo?: string | null;
  texto: string;
  expedienteId?: string | null;
  origen?: string | null;
  fotos?: FotoEntrada[] | null;
}
