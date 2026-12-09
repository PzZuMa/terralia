import client from "@/api/client";
import type {
  CalculoHonorariosEntrada,
  DocumentoEconomia,
  EntradaPropuesta,
  PanelPrecio,
  PropuestaHonorarios,
  RespuestaEconomia,
  RespuestaHonorarios,
  RespuestaPoliticaPrecio,
} from "@/types/economia";

const CONFIRMACION = { "X-Confirmar": "SI" };

export async function obtenerEconomia(): Promise<RespuestaEconomia> {
  const { data } = await client.get<RespuestaEconomia>("/economia");
  return data;
}

export async function guardarEconomia(
  economia: DocumentoEconomia,
): Promise<RespuestaEconomia> {
  const { data } = await client.put<RespuestaEconomia>("/economia", { economia });
  return data;
}

export async function calcularHonorarios(
  entrada: CalculoHonorariosEntrada,
): Promise<RespuestaHonorarios> {
  const { data } = await client.post<RespuestaHonorarios>(
    "/economia/honorarios",
    entrada,
  );
  return data;
}

export async function listarPropuestas(): Promise<PropuestaHonorarios[]> {
  const { data } = await client.get<{
    ok: boolean;
    propuestas: PropuestaHonorarios[];
  }>("/economia/honorarios/propuestas");
  return data.propuestas;
}

export async function crearPropuesta(
  item: EntradaPropuesta,
): Promise<PropuestaHonorarios> {
  const { data } = await client.post<{
    ok: boolean;
    propuesta: PropuestaHonorarios;
  }>("/economia/honorarios/propuestas", { item });
  return data.propuesta;
}

export async function actualizarPropuesta(
  id: string,
  item: Partial<EntradaPropuesta>,
): Promise<PropuestaHonorarios> {
  const { data } = await client.put<{
    ok: boolean;
    propuesta: PropuestaHonorarios;
  }>(`/economia/honorarios/propuestas/${id}`, { item });
  return data.propuesta;
}

export async function borrarPropuesta(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/economia/honorarios/propuestas/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

export async function obtenerPoliticaPrecio(): Promise<RespuestaPoliticaPrecio> {
  const { data } = await client.get<RespuestaPoliticaPrecio>(
    "/politica-precio",
  );
  return data;
}

export async function guardarPoliticaPrecio(entrada: {
  preset?: string | null;
  ssPct?: number;
  fraccionDGSocios?: number;
  ce?: number;
  bb?: number;
}): Promise<RespuestaPoliticaPrecio> {
  const { data } = await client.post<RespuestaPoliticaPrecio>(
    "/politica-precio",
    entrada,
  );
  return data;
}

export async function obtenerPanelPrecio(): Promise<PanelPrecio> {
  const { data } = await client.get<PanelPrecio>("/panel-precio");
  return data;
}
