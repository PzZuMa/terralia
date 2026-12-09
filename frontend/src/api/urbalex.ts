import axios from "axios";

import client from "@/api/client";
import type {
  CertificadoEmitido,
  EntradaEvidencia,
  EstadoSentinel,
  EstadoUrbaLex,
  EvidenciaNorm,
  NormaOficial,
  RespuestaConsultaNormativa,
  RespuestaEvidencias,
  ResultadoNormativo,
  VigenciaNorma,
} from "@/types/urbalex";

export async function estadoUrbaLex(): Promise<EstadoUrbaLex> {
  const { data } = await client.get<EstadoUrbaLex>("/urbalex/health");
  return data;
}

export async function estadoCorpus(): Promise<EstadoSentinel> {
  const { data } = await client.get<EstadoSentinel>("/urbalex/sentinel/status");
  return data;
}

export async function listarNormas(): Promise<NormaOficial[]> {
  const { data } = await client.get<{ ok: boolean; norms: NormaOficial[] }>(
    "/urbalex/official/norms",
  );
  return data.norms;
}

export async function consultarNormativa(
  q: string,
  limit = 5,
  historial: Array<{ q: string; a: string }> = [],
): Promise<RespuestaConsultaNormativa> {
  const { data } = await client.post<RespuestaConsultaNormativa>(
    "/urbalex/consulta",
    { q, limit, historial },
  );
  return data;
}

export async function buscarJurisprudencia(
  q: string,
): Promise<ResultadoNormativo> {
  const { data } = await client.get<ResultadoNormativo & { ok: boolean }>(
    "/urbalex/chat_decide",
    { params: { q: `sentencias ${q}`, limit: 5 } },
  );
  return data;
}

export async function verificarVigencia(
  norma: string,
  article?: string,
): Promise<VigenciaNorma> {
  const { data } = await client.get<VigenciaNorma>(
    `/urbalex/official/verify/${encodeURIComponent(norma)}`,
    { params: article ? { article } : undefined },
  );
  return data;
}

export async function emitirCertificado(
  normId: string,
  article?: string,
): Promise<CertificadoEmitido> {
  const { data } = await client.post<CertificadoEmitido>(
    "/urbalex/official/certificates",
    { norm_id: normId, ...(article ? { article } : {}) },
  );
  return data;
}

/** El token vive en localStorage: el HTML se pide con axios, nunca con un href. */
export async function obtenerCertificadoHtml(id: string): Promise<string> {
  const { data } = await client.get<string>(
    `/urbalex/certificates/${encodeURIComponent(id)}.html`,
    { responseType: "text", transformResponse: [(valor) => valor] },
  );
  return data;
}

export async function obtenerCertificadoJson(
  id: string,
): Promise<Record<string, unknown>> {
  const { data } = await client.get<Record<string, unknown>>(
    `/urbalex/certificates/${encodeURIComponent(id)}.json`,
  );
  return data;
}

export async function enlaceUrbaLex(): Promise<string> {
  const { data } = await client.get<{ ok: boolean; url: string }>(
    "/enlaces/urbalex",
  );
  return data.url;
}

export async function listarEvidencias(
  expedienteId?: string | null,
): Promise<RespuestaEvidencias> {
  const { data } = await client.get<RespuestaEvidencias>("/evidencias", {
    params: expedienteId ? { expedienteId } : undefined,
  });
  return data;
}

export async function crearEvidencia(
  entrada: EntradaEvidencia,
): Promise<EvidenciaNorm> {
  const { data } = await client.post<{ ok: boolean; evidencia: EvidenciaNorm }>(
    "/evidencias",
    entrada,
  );
  return data.evidencia;
}

export async function actualizarEvidencia(
  id: string,
  cambios: Partial<EntradaEvidencia> & {
    revision?: "vigente" | "revisada";
  },
): Promise<EvidenciaNorm> {
  const { data } = await client.put<{ ok: boolean; evidencia: EvidenciaNorm }>(
    `/evidencias/${id}`,
    cambios,
  );
  return data.evidencia;
}

export async function borrarEvidencia(id: string): Promise<void> {
  await client.delete(`/evidencias/${id}`, {
    headers: { "X-Confirmar": "SI" },
  });
}

export async function archivarEvidencia(
  id: string,
): Promise<EvidenciaNorm["archivo"]> {
  const { data } = await client.post<{
    ok: boolean;
    archivo: EvidenciaNorm["archivo"];
  }>(`/evidencias/${id}/archivo`);
  return data.archivo;
}

const MENSAJES: Record<string, string> = {
  URBALEX_NO_CONFIGURADO:
    "UrbaLex no está configurado en el servidor (falta URBALEX_BASE_URL). El módulo se muestra como no disponible; no se sustituye por otra fuente.",
  URBALEX_NO_DISPONIBLE:
    "El servicio de normativa no está disponible. Reintenta más tarde; no se genera respuesta alternativa.",
  URBALEX_ERROR:
    "El servicio de normativa devolvió un error. Se muestra este estado sin inventar contenido.",
  URBALEX_TIMEOUT:
    "El servicio de normativa no respondió a tiempo. Reintenta o consulta las fuentes más tarde.",
  URBALEX_SATURADO:
    "Hay demasiadas consultas en curso. Espera unos segundos y reintenta.",
  RESPUESTA_NO_CONFIGURADA:
    "El redactor no está configurado: se muestran solo las fuentes extractivas. Cada fragmento conserva su documento y localizador.",
  CUOTA_LLM:
    "Se agotó la cuota de consultas del minuto. Las fuentes extractivas siguen disponibles.",
  ENLACE_NO_CONFIGURADO:
    "El enlace al UrbaLex completo no está configurado en el servidor.",
  ARCHIVO_NO_CONFIGURADO:
    "El archivo histórico necesita Paperless y Gotenberg configurados. El certificado sigue accesible por el conector y en el dossier.",
  ARCHIVO_FALLIDO:
    "No se pudo archivar el certificado. El certificado sigue accesible por el conector y en el dossier.",
  CERTIFICADO_NO_EXISTE: "El certificado ya no existe en el conector.",
  EVIDENCIA_NO_EXISTE: "La evidencia no existe en tu asiento.",
  EXPEDIENTE_NO_EXISTE: "El expediente no existe en tu asiento.",
  SIN_CERTIFICADO: "La evidencia no tiene un certificado que archivar.",
  GEO_NO_CONFIGURADO: "El servicio geo (Terral) no está configurado.",
  GEO_NO_DISPONIBLE: "El servicio geo (Terral) no está disponible.",
  GEO_TIMEOUT: "El servicio geo (Terral) no respondió a tiempo.",
};

export function mensajeUrbaLexError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as { error?: string } | undefined;
    if (datos?.error && MENSAJES[datos.error]) {
      return MENSAJES[datos.error];
    }
    if (datos?.error) {
      return `${datos.error}. Comprueba el estado del servicio antes de reintentar.`;
    }
    if (error.code === "ERR_NETWORK") {
      return "No se pudo contactar con el servidor. Reintenta cuando vuelva la conexión.";
    }
  }
  return "No se pudo completar la operación de normativa.";
}
