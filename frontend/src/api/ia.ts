import axios from "axios";

import client from "@/api/client";
import type {
  CatalogoIA,
  EstadoAutomedir,
  PeticionSkill,
  ResultadoAutomedir,
  ResultadoSkill,
  RespuestaUsoIA,
} from "@/types/ia";

/**
 * El cliente solo envía vista/skill/entrada/refId/proyectoId. Nunca contexto,
 * datos, ítems ni identificadores de asiento: los lee el servidor con RLS.
 */
export async function listarSkills(vista?: string): Promise<CatalogoIA> {
  const { data } = await client.get<CatalogoIA>("/ia/skills", {
    params: vista ? { vista } : undefined,
  });
  return data;
}

export async function ejecutarSkill(
  peticion: PeticionSkill,
): Promise<ResultadoSkill> {
  const { data } = await client.post<ResultadoSkill>("/ia/skill", {
    vista: peticion.vista,
    skill: peticion.skill,
    ...(peticion.entrada ? { entrada: peticion.entrada } : {}),
    ...(peticion.refId ? { refId: peticion.refId } : {}),
    ...(peticion.proyectoId ? { proyectoId: peticion.proyectoId } : {}),
  });
  return data;
}

export async function obtenerUsoIA(): Promise<RespuestaUsoIA> {
  const { data } = await client.get<RespuestaUsoIA>("/ia-uso");
  return data;
}

/**
 * La automedición no envía imagen ni contexto: solo el proyecto abierto y una
 * búsqueda acotada. La imagen la lee el servidor de `PLANOS_DIR` tras el clic.
 */
export async function estadoAutomedir(): Promise<EstadoAutomedir> {
  const { data } = await client.get<EstadoAutomedir>("/ia/automedir");
  return data;
}

export async function automedir(
  proyectoId: string,
  buscar?: string,
): Promise<ResultadoAutomedir> {
  const { data } = await client.post<ResultadoAutomedir>("/ia/automedir", {
    proyectoId,
    ...(buscar ? { buscar } : {}),
  });
  return data;
}

const MENSAJES: Record<string, string> = {
  ROL_SIN_ACCESO: "No tienes acceso a esta vista (ROL_SIN_ACCESO).",
  SOLO_ESTUDIO_TITULAR:
    "Esta vista es solo para el estudio titular (SOLO_ESTUDIO_TITULAR).",
  VISTA_INVALIDA: "La vista no existe.",
  SKILL_INVALIDA: "La skill no existe en esta vista.",
  ENTRADA_REQUERIDA: "Completa el texto que pide esta skill.",
  REGISTRO_REQUERIDO: "Elige el registro al que se ancla la skill.",
  REGISTRO_NO_EXISTE: "El registro no existe o no pertenece a tu asiento.",
  PROYECTO_REQUERIDO: "Las skills de la mesa necesitan un proyecto abierto.",
  PROYECTO_NO_EXISTE: "El proyecto no existe o no pertenece a tu asiento.",
  CUOTA_LLM: "Demasiadas consultas en un minuto. Espera unos segundos.",
  LLM_NO_CONFIGURADO:
    "El modelo no está configurado en el servidor; se muestran solo los hechos.",
  LLM_NO_DISPONIBLE: "El proveedor del modelo no está disponible. Reintenta.",
  LLM_TIMEOUT: "El modelo tardó demasiado en responder. Reintenta.",
  IA_INVALIDA: "La petición no es válida.",
  IA_DEMASIADO_GRANDE: "La petición es demasiado grande.",
};

export function mensajeIAError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as { error?: string } | undefined;
    const codigo = datos?.error;
    if (codigo && MENSAJES[codigo]) {
      return MENSAJES[codigo];
    }
    if (codigo) {
      return `${codigo}: no se pudo ejecutar la skill.`;
    }
  }
  return "No se pudo ejecutar la skill.";
}

const MENSAJES_AUTOMEDIR: Record<string, string> = {
  PROYECTO_REQUERIDO: "PROYECTO_REQUERIDO: abre un proyecto de la mesa.",
  PROYECTO_SIN_PLANO:
    "PROYECTO_SIN_PLANO: el proyecto no tiene plano. Sube un PNG, JPG o WebP.",
  PROYECTO_NO_EXISTE:
    "PROYECTO_NO_EXISTE: el proyecto no existe o no es de tu asiento.",
  PLANO_NO_EXISTE: "PLANO_NO_EXISTE: el fichero del plano no está en el servidor.",
  PLANO_NO_AUTOMEDIBLE:
    "PLANO_NO_AUTOMEDIBLE: el plano es PDF o DXF y el servidor no lo convierte a imagen. Sube un PNG, JPG o WebP o mide a mano.",
  PLANO_DEMASIADO_GRANDE:
    "PLANO_DEMASIADO_GRANDE: el raster supera el límite de 8 MB para visión.",
  VISION_NO_CONFIGURADA:
    "VISION_NO_CONFIGURADA: la visión no está configurada en el servidor (falta VISION_API_KEY). La mesa sigue funcionando en manual.",
  VISION_NO_DISPONIBLE:
    "VISION_NO_DISPONIBLE: el proveedor de visión no está disponible o devolvió una respuesta ilegible. Reintenta.",
  VISION_TIMEOUT:
    "VISION_TIMEOUT: el proveedor de visión tardó demasiado. Reintenta.",
  CUOTA_LLM: "CUOTA_LLM: demasiadas consultas en un minuto. Espera unos segundos.",
  AUTOMEDIR_INVALIDO: "AUTOMEDIR_INVALIDO: la petición no es válida.",
  AUTOMEDIR_DEMASIADO_GRANDE:
    "AUTOMEDIR_DEMASIADO_GRANDE: la petición es demasiado grande.",
};

export function mensajeAutomedirError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as
      | { error?: string; detalle?: string }
      | undefined;
    const codigo = datos?.error;
    if (codigo && MENSAJES_AUTOMEDIR[codigo]) {
      return MENSAJES_AUTOMEDIR[codigo];
    }
    if (codigo) {
      return `${codigo}: no se pudo automedir el plano.`;
    }
    if (error.response?.status === 401) {
      return "La sesión ha caducado. Vuelve a entrar.";
    }
  }
  return "No se pudo automedir el plano.";
}
