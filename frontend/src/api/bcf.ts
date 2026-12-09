import client from "@/api/client";
import type {
  ComentarioBcf,
  EstadoBcf,
  GeometriaBcf,
  MedicionesIfc,
  ModeloBcf,
  TopicBcf,
} from "@/types/bcf";

/**
 * Cliente del proxy BCF. La clave del sidecar vive en el servidor: aquí solo
 * se llama a rutas mismo-origen con la sesión de Terralia. Sin sidecar, todas
 * estas funciones reciben 503 BCF_NO_CONFIGURADO.
 */

export async function estadoBcf(): Promise<EstadoBcf> {
  const { data } = await client.get<EstadoBcf>("/bcf/estado", { timeout: 8_000 });
  return data;
}

export async function listarModelosBcf(): Promise<ModeloBcf[]> {
  const { data } = await client.get<ModeloBcf[]>("/bcf/ifc/models");
  return data;
}

export async function subirModeloBcf(fichero: Blob, nombre: string): Promise<ModeloBcf> {
  const formulario = new FormData();
  formulario.append("file", fichero, nombre);
  const { data } = await client.post<ModeloBcf>("/bcf/ifc/models", formulario, {
    timeout: 180_000,
  });
  return data;
}

export async function medicionesBcf(modelo: string): Promise<MedicionesIfc> {
  const { data } = await client.get<MedicionesIfc>(
    `/bcf/ifc/models/${encodeURIComponent(modelo)}/mediciones`,
    { timeout: 180_000 },
  );
  return data;
}

export async function geometriaBcf(modelo: string): Promise<GeometriaBcf> {
  const { data } = await client.get<GeometriaBcf>(
    `/bcf/ifc/models/${encodeURIComponent(modelo)}/geometry`,
    { timeout: 180_000 },
  );
  return data;
}

export async function topicsBcf(proyecto: string): Promise<TopicBcf[]> {
  const { data } = await client.get<TopicBcf[]>(
    `/bcf/3.0/projects/${encodeURIComponent(proyecto)}/topics`,
  );
  return data;
}

export async function crearProyectoBcf(
  proyecto: string,
  nombre: string,
): Promise<unknown> {
  const { data } = await client.post(
    "/bcf/3.0/projects",
    { project_id: proyecto, name: nombre.slice(0, 60) || "Obra" },
  );
  return data;
}

export async function crearTopicBcf(
  proyecto: string,
  cuerpo: {
    title: string;
    ifc_model_id?: string;
    description?: string;
    creation_author?: string;
  },
): Promise<TopicBcf> {
  const { data } = await client.post<TopicBcf>(
    `/bcf/3.0/projects/${encodeURIComponent(proyecto)}/topics`,
    {
      topic_type: "Revision",
      topic_status: "Open",
      labels: ["visor3d"],
      ...cuerpo,
    },
  );
  return data;
}

export async function comentarBcf(
  proyecto: string,
  topic: string,
  autor: string,
  texto: string,
): Promise<ComentarioBcf> {
  const { data } = await client.post<ComentarioBcf>(
    `/bcf/3.0/projects/${encodeURIComponent(proyecto)}/topics/${encodeURIComponent(topic)}/comments`,
    { author: autor, comment: texto },
  );
  return data;
}

export async function crearViewpointBcf(
  proyecto: string,
  topic: string,
  cuerpo: unknown,
): Promise<unknown> {
  const { data } = await client.post(
    `/bcf/3.0/projects/${encodeURIComponent(proyecto)}/topics/${encodeURIComponent(topic)}/viewpoints`,
    cuerpo,
  );
  return data;
}
