export interface ResultadoImportacionBc3 {
  ok: boolean;
  n: number;
  capitulos: number;
  omitidos: number;
  refs: string[];
}

export interface ResultadoExportacion {
  ok: boolean;
  id: string;
  tamanoKB: number;
  bc3: number;
}

export interface PaqueteExpediente {
  id: string;
  ref: string;
  titulo: string;
  obraId: string | null;
  [clave: string]: unknown;
}

export interface PaqueteProyecto {
  id: string;
  nombre: string;
  items: Array<Record<string, unknown>>;
  [clave: string]: unknown;
}

export interface EvidenciaPaquete {
  id: string;
  tipo: string;
  norm_id: string | null;
  article: string | null;
  certificado_id: string | null;
  ifc_model_id: string | null;
  ifc_guid: string | null;
  resumen: string;
  payload: Record<string, unknown>;
  revision: string;
  generacion: string | null;
  dossier: boolean;
  creadoEn: string | null;
}

export interface PaqueteObra {
  formato: string;
  generado: string;
  origen: {
    asiento: string;
    etiqueta: string;
    expedienteId: string;
  };
  expediente: PaqueteExpediente;
  proyecto: PaqueteProyecto | null;
  evidencias: EvidenciaPaquete[];
  bcf: {
    obraIdOriginal: string | null;
    topics: Array<Record<string, unknown>>;
  };
  manifiesto: {
    fuentes: string[];
    conteos: {
      evidencias: number;
      topics: number;
      proyecto: number;
    };
    limitaciones: string;
  };
}

export interface ResultadoImportacionPaquete {
  ok: boolean;
  importado: {
    expediente?: boolean;
    proyectoId?: string | null;
    evidencias: number;
    topics: number;
  };
  omitidos: {
    expediente: boolean;
    evidencias: number;
    topics: number;
  };
}
