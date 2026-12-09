export interface Estudio {
  nombre: string;
  cif: string;
  direccion: string;
  telefono: string;
  email: string;
  colegiado: string;
  polizaRc: string;
  iban: string;
}

export interface RespuestaEstudio {
  ok: boolean;
  estudio: Estudio;
}

export interface ArchivoDiagnostico {
  ronda: number;
  actualizadoEn: string;
  datos: Record<string, unknown>;
}

export interface EstudioDatos {
  ok: boolean;
  diagnostico: {
    archivo: ArchivoDiagnostico[];
    actual: Record<string, unknown> | null;
  };
  formulario2: Record<string, unknown> | null;
}

export interface Acceso {
  t: string;
  codigo: string;
  ok: boolean;
  empresa: string | null;
  origen: string;
}

export interface DetalleDiagnostico {
  nombre: string | null;
  personas: unknown;
  facturacion: unknown;
  gastoMensual: unknown;
  metodoHonorarios: unknown;
  actividadPrincipal: unknown;
  herramientas: unknown;
  queFalta: unknown;
  comentarioFinal: unknown;
}

export interface DiagnosticoVigilancia {
  codigo: string;
  empresa: string;
  seccionesCompletadas: number;
  totalSecciones: number;
  ultimaActividad: string | null;
  detalle: DetalleDiagnostico;
  camposPorSeccion: Record<string, number>;
  datosCompletos: Record<string, unknown>;
}

export interface VigilanciaDiagnostico {
  ok: boolean;
  diagnosticos: DiagnosticoVigilancia[];
  accesos: Acceso[];
}

export interface FormularioVigilancia {
  codigo: string;
  empresa: string;
  seccionesCompletadas: number;
  totalSecciones: number;
  ultimaActividad: string | null;
  retribucionObjetivo: unknown;
  pendienteCobro: unknown;
  valorHora: unknown;
}

export interface VigilanciaFormulario2 {
  ok: boolean;
  formularios: FormularioVigilancia[];
}
