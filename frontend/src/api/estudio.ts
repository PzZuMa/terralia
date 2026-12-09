import axios from "axios";

import client from "@/api/client";
import type {
  Estudio,
  EstudioDatos,
  RespuestaEstudio,
  VigilanciaDiagnostico,
  VigilanciaFormulario2,
} from "@/types/estudio";

export async function obtenerEstudio(): Promise<Estudio> {
  const { data } = await client.get<RespuestaEstudio>("/oficina/estudio");
  return data.estudio;
}

export async function guardarEstudio(estudio: Estudio): Promise<void> {
  await client.put("/oficina/estudio", { estudio });
}

export async function obtenerEstudioDatos(): Promise<EstudioDatos> {
  const { data } = await client.get<EstudioDatos>("/estudio-datos");
  return data;
}

export async function obtenerVigilanciaDiagnostico(): Promise<VigilanciaDiagnostico> {
  const { data } = await client.get<VigilanciaDiagnostico>(
    "/diagnostico/vigilancia",
  );
  return data;
}

export async function obtenerVigilanciaFormulario2(): Promise<VigilanciaFormulario2> {
  const { data } = await client.get<VigilanciaFormulario2>(
    "/formulario2/vigilancia",
  );
  return data;
}

export function esSinPermiso(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 403;
}

export const TEXTO_SIN_PERMISO =
  "Esta vista es solo para el estudio titular (roles estudio y gestor).";
