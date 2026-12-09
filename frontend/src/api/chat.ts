import axios from "axios";

import client from "@/api/client";
import type { MensajeChat, RespuestaChat } from "@/types/chat";

/**
 * Solo viajan `mensajes` y, si hay, `proyectoId`. El contexto del proyecto lo
 * construye el servidor: el navegador nunca envía `contexto`, `system` ni
 * datos de asiento.
 */
export async function enviarChat(
  mensajes: MensajeChat[],
  proyectoId: string | null,
): Promise<RespuestaChat> {
  const { data } = await client.post<RespuestaChat>("/chat", {
    mensajes: mensajes.map(({ role, content }) => ({ role, content })),
    ...(proyectoId ? { proyectoId } : {}),
  });
  return data;
}

const MENSAJES_ERROR: Record<string, string> = {
  LLM_NO_CONFIGURADO:
    "El asistente no está configurado en el servidor; el resto de la aplicación funciona.",
  CUOTA_LLM: "Demasiadas consultas en un minuto. Espera unos segundos y reintenta.",
  PROYECTO_NO_EXISTE: "El proyecto no existe o no pertenece a tu asiento.",
  LLM_TIMEOUT: "El asistente tardó demasiado en responder. Reintenta en un momento.",
  LLM_NO_DISPONIBLE:
    "El asistente no está disponible en este momento. Reintenta más tarde.",
  CHAT_DEMASIADO_GRANDE:
    "La conversación es demasiado grande. Recorta el texto y reintenta.",
  CHAT_INVALIDO: "La petición no es válida. Revisa los mensajes y reintenta.",
  MENSAJES_INVALIDOS: "Escribe un mensaje antes de enviar.",
};

export function mensajeChatError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as { error?: string } | undefined;
    const codigo = datos?.error;
    if (codigo && MENSAJES_ERROR[codigo]) {
      return MENSAJES_ERROR[codigo];
    }
    if (error.response?.status === 401) {
      return "Tu sesión ha caducado. Vuelve a iniciar sesión.";
    }
    if (codigo) {
      return codigo;
    }
  }
  return "No se pudo conectar con el asistente.";
}
