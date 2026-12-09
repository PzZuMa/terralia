import axios from "axios";

import client from "@/api/client";
import type {
  Cadencia,
  RespuestaCadencia,
  RespuestaCicloOrganizacion,
  RespuestaOrganizacion,
  RespuestaPropuesta,
} from "@/types/organizacion";

export async function listarOrganizacion(): Promise<RespuestaOrganizacion> {
  const { data } = await client.get<RespuestaOrganizacion>("/organizacion");
  return data;
}

export async function lanzarCiclo(
  departamento: string | null,
  forzar: boolean,
): Promise<{ ok: boolean; cicloId: string }> {
  const { data } = await client.post<{ ok: boolean; cicloId: string }>(
    "/organizacion/ciclo",
    { departamento, forzar },
  );
  return data;
}

export async function obtenerCiclo(
  cicloId: string,
): Promise<RespuestaCicloOrganizacion> {
  const { data } = await client.get<RespuestaCicloOrganizacion>(
    `/organizacion/ciclos/${encodeURIComponent(cicloId)}`,
  );
  return data;
}

export async function decidirPropuesta(
  propuestaId: string,
  accion: "aplicar" | "descartar",
): Promise<RespuestaPropuesta> {
  const { data } = await client.post<RespuestaPropuesta>(
    `/organizacion/bandeja/${encodeURIComponent(propuestaId)}`,
    { accion },
  );
  return data;
}

export async function ajustarCadencia(
  clave: string,
  direccion: "subir" | "bajar",
): Promise<RespuestaCadencia> {
  const { data } = await client.post<RespuestaCadencia>(
    "/organizacion/cadencia",
    { clave, direccion },
  );
  return data;
}

export async function descargarBoletin(
  fecha: string,
  texto: string,
  motor?: { modelo?: string } | null,
): Promise<Blob> {
  const { data } = await client.post<Blob>(
    "/pdf",
    {
      documento: "boletin",
      fecha,
      texto,
      ...(motor?.modelo ? { motor: { modelo: motor.modelo } } : {}),
      nombre: "boletin-direccion",
    },
    { responseType: "blob" },
  );
  return data;
}

const MENSAJES: Record<string, string> = {
  CICLO_EN_CURSO:
    "Ya hay un ciclo en curso. Espera a que termine para lanzar otro.",
  SOLO_ESTUDIO_TITULAR:
    "Solo el estudio titular puede lanzar ciclos y cambiar cadencias.",
  DEPARTAMENTO_INVALIDO: "El departamento indicado no existe.",
  DIRECCION_INVALIDA: "La dirección debe ser «subir» o «bajar».",
  ACCION_INVALIDA: "La acción debe ser «aplicar» o «descartar».",
  ID_INVALIDO: "El identificador no tiene un formato válido.",
  PROPUESTA_NO_EXISTE: "La propuesta no existe en tu asiento.",
  PROPUESTA_YA_DECIDIDA: "La propuesta ya estaba decidida.",
  PROPUESTA_YA_NO_VALIDA:
    "La propuesta ya no es válida: el expediente cambió o el registro ya existe.",
  CICLO_NO_EXISTE: "El ciclo no existe en tu asiento.",
  TAREA_NO_EXISTE: "La tarea de cadencia no existe.",
  RUTA_ORGANIZACION_INVALIDA: "Esta ruta de la organización no existe.",
  RUNNER_NO_DISPONIBLE:
    "No se pudo lanzar el ciclo en segundo plano. Reintenta en unos segundos.",
  ORGANIZACION_DEMASIADO_GRANDE: "El cuerpo supera el límite de 64 KB.",
  ORGANIZACION_INVALIDA: "El cuerpo no cumple el contrato de la organización.",
  CUOTA_LLM:
    "Se agotó la cuota de llamadas del minuto; el ciclo continúa con lo que quepa.",
  XAI_NO_DISPONIBLE: "El proveedor de investigación no está disponible.",
  XAI_TIMEOUT: "El proveedor de investigación no respondió a tiempo.",
  XAI_ERROR: "El proveedor de investigación devolvió una respuesta inválida.",
  PDF_NO_CONFIGURADO:
    "El PDF no está configurado en el servidor: se abre el diálogo de imprimir.",
  PDF_NO_DISPONIBLE:
    "El PDF no está disponible en este momento: se abre el diálogo de imprimir.",
};

export function mensajeOrganizacionError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as { error?: string } | undefined;
    if (datos?.error && MENSAJES[datos.error]) {
      return MENSAJES[datos.error];
    }
    if (datos?.error) {
      return `${datos.error}. Revisa el estado de la organización.`;
    }
    if (error.code === "ERR_NETWORK") {
      return "No se pudo contactar con el servidor. Reintenta cuando vuelva la conexión.";
    }
  }
  return "No se pudo completar la operación de la organización.";
}

export function etiquetaCadencia(cadencia: Cadencia): string {
  if (cadencia === "ciclo") {
    return "cada ciclo";
  }
  return cadencia;
}
