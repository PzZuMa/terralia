import client from "@/api/client";
import type {
  EntradaDiario,
  EntradaDiarioAlta,
  EntradaHora,
  Hora,
  RespuestaHoras,
} from "@/types/ex07";

const CONFIRMACION = { "X-Confirmar": "SI" };

export async function listarHoras(): Promise<RespuestaHoras> {
  const { data } = await client.get<RespuestaHoras>("/horas");
  return data;
}

export async function crearHora(item: EntradaHora): Promise<Hora> {
  const { data } = await client.post<{ ok: boolean; hora: Hora }>(
    "/horas",
    item,
  );
  return data.hora;
}

export async function borrarHora(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/horas/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

export async function listarDiario(): Promise<EntradaDiario[]> {
  const { data } = await client.get<{ ok: boolean; items: EntradaDiario[] }>(
    "/oficina/diarioobra",
  );
  return data.items;
}

export async function crearEntradaDiario(
  item: EntradaDiarioAlta,
): Promise<EntradaDiario> {
  const { data } = await client.post<{ ok: boolean; item: EntradaDiario }>(
    "/oficina/diarioobra",
    { item },
  );
  return data.item;
}

export async function actualizarEntradaDiario(
  id: string,
  item: Partial<EntradaDiarioAlta>,
): Promise<EntradaDiario> {
  const { data } = await client.put<{ ok: boolean; item: EntradaDiario }>(
    `/oficina/diarioobra/${id}`,
    { item },
  );
  return data.item;
}

export async function borrarEntradaDiario(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/oficina/diarioobra/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

/**
 * Descarga autenticada de un adjunto. La URL que devuelve el servidor empieza
 * por `/api`; el cliente ya tiene ese prefijo como baseURL, así que se recorta
 * para no duplicarlo. La imagen se sirve como blob local: una etiqueta `<img>`
 * no puede llevar la cabecera Authorization.
 */
export async function descargarAdjunto(url: string): Promise<Blob> {
  const ruta = url.startsWith("/api/") ? url.slice("/api".length) : url;
  const { data } = await client.get<Blob>(ruta, { responseType: "blob" });
  return data;
}
