export type TipoEvidencia =
  | "consulta"
  | "vigencia"
  | "certificado"
  | "jurisprudencia";

export type RevisionEfectiva = "vigente" | "revisada" | "pendiente_revision";

export interface ArchivoEvidencia {
  papel?: string;
  t?: string;
  certificado_id?: string;
  pdf_kb?: number;
}

export interface EvidenciaNorm {
  id: string;
  tipo: TipoEvidencia;
  expedienteId: string | null;
  obraId: string | null;
  ifc_model_id: string | null;
  ifc_guid: string | null;
  norm_id: string | null;
  article: string | null;
  certificado_id: string | null;
  resumen: string;
  payload: Record<string, unknown>;
  revision: "vigente" | "revisada";
  revision_efectiva: RevisionEfectiva;
  generacion: string | null;
  dossier: boolean;
  archivo: ArchivoEvidencia[];
  creadoEn: string | null;
  actualizadoEn: string | null;
}

export interface EntradaEvidencia {
  tipo: TipoEvidencia;
  expedienteId?: string | null;
  obraId?: string | null;
  ifc_model_id?: string | null;
  ifc_guid?: string | null;
  norm_id?: string | null;
  article?: string | null;
  certificado_id?: string | null;
  resumen?: string | null;
  payload?: Record<string, unknown> | null;
  dossier?: boolean;
}

export interface FuenteNormativa {
  evidence_id: string;
  title?: string;
  document?: string;
  locator?: string;
  excerpt: string;
  source_url?: string;
  norm_id?: string;
  article?: string;
}

export interface ResultadoNormativo {
  status: string | null;
  result_type: string | null;
  confidence: number | null;
  answer: string | null;
  reason: string | null;
  warnings: string[];
  guardrails: string[];
  verification: Record<string, string> | null;
  primary_evidence: FuenteNormativa[];
  abstencion: boolean;
}

export interface RedaccionNormativa {
  citacion_valida: boolean;
  texto: string | null;
  citas: string[];
  urls: Record<string, string>;
  detalle?: string;
}

export interface RespuestaConsultaNormativa {
  ok: boolean;
  pregunta_original: string;
  pregunta_usada: string;
  normalizada: boolean;
  abstencion: boolean;
  resultado: ResultadoNormativo;
  respuesta: RedaccionNormativa | null;
  aviso: string | null;
}

export interface RespuestaRedactorNormativo {
  ok: boolean;
  citacion_valida: boolean;
  respuesta: string | null;
  citas?: string[];
  urls?: Record<string, string>;
  detalle?: string;
}

export interface NormaOficial {
  id: string;
  name?: string;
  title?: string;
  status?: string;
}

export interface CatalogoSentinel {
  id?: string | null;
  status?: string | null;
  checked_at?: string | null;
  draft_detected: boolean;
}

export interface EstadoSentinel {
  ok: boolean;
  generation: string | null;
  status: string | null;
  updated_at: string | null;
  active_nodes: number | null;
  catalogs: CatalogoSentinel[];
  changes: string[];
  errors: string[];
}

export interface EstadoUrbaLex {
  ok: boolean;
  estado: string;
  version: string | null;
  release: string | null;
}

export interface VigenciaNorma {
  ok: boolean;
  title: string | null;
  verification: string | null;
  status_: string | null;
  derogada: boolean;
  checked_at: string | null;
  metadata: Record<string, string>;
  affectations: string[];
  article_text: string | null;
  warnings: string[];
}

export interface CertificadoEmitido {
  ok: boolean;
  certificate_id: string;
  status: string | null;
  verification: string | null;
  checked_at: string | null;
  warnings: string[];
}

export interface RespuestaEvidencias {
  ok: boolean;
  evidencias: EvidenciaNorm[];
  generacion_actual: string | null;
}
