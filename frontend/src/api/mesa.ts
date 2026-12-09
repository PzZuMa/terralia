import client from "@/api/client";
import type {
  Medicion,
  Proyecto,
  ProyectoResumen,
  RespuestaGuardado,
  RespuestaPlanoSubido,
  Sugerencia,
} from "@/types/mesa";

const CONFIRMACION = { "X-Confirmar": "SI" };

export async function listarProyectos(): Promise<ProyectoResumen[]> {
  const { data } = await client.get<{ ok: boolean; proyectos: ProyectoResumen[] }>(
    "/proyectos",
  );
  return data.proyectos;
}

export async function crearProyecto(
  nombre: string,
  plano?: { archivo: string },
): Promise<Proyecto> {
  const { data } = await client.post<{ ok: boolean; proyecto: Proyecto }>(
    "/proyectos",
    { nombre, plano: plano ?? null },
  );
  return data.proyecto;
}

export async function abrirProyecto(id: string): Promise<Proyecto> {
  const { data } = await client.get<{ ok: boolean; proyecto: Proyecto }>(
    `/proyectos/${id}`,
  );
  return data.proyecto;
}

export interface DatosGuardado {
  nombre: string;
  escala: number | null;
  sistema: "m" | "ft";
  pagina: number;
  zona: string;
  comprobaciones: unknown[];
  conversacion: unknown[];
  coordinaciones: unknown[];
  items: Medicion[];
}

/**
 * El servidor calcula `valor`/`unidad`; el cliente solo envía la geometría y
 * los metadatos. Los ítems locales se mandan sin id y el servidor les asigna
 * uno estable.
 */
export async function guardarProyecto(
  id: string,
  datos: DatosGuardado,
): Promise<RespuestaGuardado> {
  const items = datos.items.map((item) => ({
    ...(item._local ? {} : { id: item.id }),
    tipo: item.tipo,
    etiqueta: item.etiqueta,
    puntos: item.puntos,
    precio: item.precio,
    desperdicio: item.desperdicio,
    origen: item.origen,
    ref: item.ref ?? null,
    confianza: item.confianza,
    creadoEn: item.creadoEn,
    pagina: item.pagina,
    capitulo: item.capitulo ?? null,
    ...(item.tipo === "ifc" || item.tipo === "bc3"
      ? { cantidad: item.cantidad ?? null, unidad: item.unidad || null }
      : {}),
  }));
  const { data } = await client.put<RespuestaGuardado>(`/proyectos/${id}`, {
    proyecto: { ...datos, items },
  });
  return data;
}

export async function borrarProyecto(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/proyectos/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

/** Subida binaria cruda; el nombre del fichero lo genera el servidor. */
export async function subirPlano(
  fichero: Blob,
  tipo: string,
  nombre: string,
): Promise<RespuestaPlanoSubido> {
  const { data } = await client.post<RespuestaPlanoSubido>("/planos", fichero, {
    headers: { "X-Tipo": tipo, "X-Nombre": nombre },
    transformRequest: [(datos) => datos],
  });
  return data;
}

/** Descarga autenticada: nunca se usa `<img src>` contra una ruta privada. */
export async function descargarPlano(archivo: string): Promise<Blob> {
  const { data } = await client.get<Blob>(
    `/planos/${encodeURIComponent(archivo)}`,
    { responseType: "blob" },
  );
  return data;
}

export async function calibrarEscala(
  px: number,
  valor: number,
  unidad: string,
): Promise<number> {
  const { data } = await client.post<{ ok: boolean; escala: number }>(
    "/proyectos/calibrar",
    { px, valor, unidad },
  );
  return data.escala;
}

export async function pedirSugerencia(
  escala: number | null,
  sistema: "m" | "ft",
  items: Medicion[],
): Promise<Sugerencia | null> {
  const { data } = await client.post<{ ok: boolean; sugerencia: Sugerencia | null }>(
    "/proyectos/sugerencias",
    {
      escala,
      sistema,
      items: items.map((item) => ({
        id: item.id,
        tipo: item.tipo,
        etiqueta: item.etiqueta,
        puntos: item.puntos,
        cantidad: item.cantidad ?? null,
        unidad: item.unidad || null,
      })),
    },
  );
  return data.sugerencia;
}
