/**
 * Intérprete puro de los comandos de voz del diario.
 *
 * El legacy escuchaba con Web Speech API y, sobre el texto reconocido,
 * cambiaba el tipo y disparaba el guardado. La prioridad es la del legacy:
 * «visita» gana a «incidencia» y «nota»; «y guardar» marca el guardado al
 * terminar de hablar. Sin servidor ni transcripción: todo ocurre en el
 * navegador.
 */

export type TipoDictado = "visita" | "incidencia" | "nota";

export interface ResultadoDictado {
  tipo: TipoDictado | null;
  guardar: boolean;
}

export function interpretarDictado(texto: string): ResultadoDictado {
  const t = String(texto ?? "").toLowerCase();

  let tipo: TipoDictado | null = null;
  if (/\bvisita\b/.test(t)) {
    tipo = "visita";
  } else if (/\bincidencia\b|problema|fallo/.test(t)) {
    tipo = "incidencia";
  } else if (/\bnota\b|recordatorio/.test(t)) {
    tipo = "nota";
  }

  return { tipo, guardar: /y\s+guardar\b/.test(t) };
}
