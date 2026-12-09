import type { EvidenciaNorm } from "@/types/urbalex";

export interface ConsultaCitada {
  pregunta: string;
  creadoEn: string | null;
}

/**
 * Solo consultas (no vigencia/certificados), solo con expediente, la más
 * reciente. Sin registro no hay enlace: no se inventa la relación. Es el port
 * puro de `urbalex-enlace.js`; no toca la lógica de UrbaLex.
 */
export function ultimasConsultasPorExpediente(
  evidencias: EvidenciaNorm[] | null | undefined,
): Map<string, EvidenciaNorm> {
  const mapa = new Map<string, EvidenciaNorm>();
  for (const evidencia of evidencias ?? []) {
    if (
      evidencia.tipo !== "consulta" ||
      !evidencia.expedienteId
    ) {
      continue;
    }
    const previa = mapa.get(evidencia.expedienteId);
    if (
      !previa ||
      String(evidencia.creadoEn ?? "") > String(previa.creadoEn ?? "")
    ) {
      mapa.set(evidencia.expedienteId, evidencia);
    }
  }
  return mapa;
}

export function datosVisibles(
  evidencia: EvidenciaNorm | null | undefined,
): ConsultaCitada | null {
  if (!evidencia) {
    return null;
  }
  const payload = evidencia.payload ?? {};
  const pregunta =
    payload.pregunta_original ??
    payload.q ??
    payload.pregunta ??
    evidencia.resumen ??
    "(consulta sin texto guardado)";
  return {
    pregunta: String(pregunta),
    creadoEn: evidencia.creadoEn ?? null,
  };
}
