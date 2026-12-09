import client from "@/api/client";
import type {
  EstadoCad,
  EstadoFreecad,
  GeometriaDxf,
  ModeloFreecad,
  ParametrosFreecad,
  RespuestaDxf,
} from "@/types/mesa";

/** Subida binaria cruda; el nombre viaja codificado y el servidor lo sanea. */
export async function subirDxf(
  fichero: Blob,
  nombre: string,
  unidades?: string,
): Promise<RespuestaDxf> {
  const cabeceras: Record<string, string> = {
    "X-Nombre": encodeURIComponent(nombre),
    "Content-Type": "application/octet-stream",
  };
  if (unidades) {
    cabeceras["X-Unidades"] = unidades;
  }
  const { data } = await client.post<RespuestaDxf>("/cad/dxf", fichero, {
    headers: cabeceras,
    transformRequest: [(datos) => datos],
  });
  return data;
}

export async function geometriaDxf(archivo: string): Promise<GeometriaDxf> {
  const { data } = await client.get<GeometriaDxf>(
    `/cad/dxf/${encodeURIComponent(archivo)}`,
  );
  return data;
}

export async function aplicarUnidadesDxf(
  archivo: string,
  unidades: string,
): Promise<RespuestaDxf> {
  const { data } = await client.post<RespuestaDxf>(
    `/cad/dxf/${encodeURIComponent(archivo)}/unidades`,
    { unidades },
  );
  return data;
}

export async function estadoCad(): Promise<EstadoCad> {
  const { data } = await client.get<EstadoCad>("/cad/estado");
  return data;
}

export async function estadoFreecad(): Promise<EstadoFreecad> {
  const { data } = await client.get<EstadoFreecad>("/freecad/estado");
  return data;
}

export interface EntradaModelo {
  nombre: string;
  escala: number;
  items: {
    id: string;
    tipo: string;
    etiqueta: string;
    puntos: { x: number; y: number }[];
  }[];
  parametros: ParametrosFreecad;
}

export async function generarModeloFreecad(
  entrada: EntradaModelo,
): Promise<ModeloFreecad> {
  const { data } = await client.post<ModeloFreecad>(
    "/freecad/modelo",
    entrada,
    { timeout: 120_000 },
  );
  return data;
}

/** Descarga autenticada: nunca se usa un `<a href>` contra una ruta privada. */
export async function descargarModeloFreecad(
  id: string,
  fichero: string,
): Promise<Blob> {
  const { data } = await client.get<Blob>(
    `/freecad/descarga/${encodeURIComponent(id)}/${encodeURIComponent(fichero)}`,
    { responseType: "blob" },
  );
  return data;
}
