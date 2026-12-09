import client from "@/api/client";
import type {
  CambiosUsuarioEstudio,
  NuevoUsuarioEstudio,
  UsuarioEstudio,
} from "@/types/usuarios";

const BASE = "/asientos/me/usuarios";

export async function listarUsuariosEstudio(): Promise<UsuarioEstudio[]> {
  const { data } = await client.get<UsuarioEstudio[]>(BASE);
  return data;
}

export async function crearUsuarioEstudio(
  datos: NuevoUsuarioEstudio,
): Promise<UsuarioEstudio> {
  const { data } = await client.post<UsuarioEstudio>(BASE, datos);
  return data;
}

export async function actualizarUsuarioEstudio(
  id: string,
  datos: CambiosUsuarioEstudio,
): Promise<UsuarioEstudio> {
  const { data } = await client.patch<UsuarioEstudio>(
    `${BASE}/${id}`,
    datos,
  );
  return data;
}

export async function resetearPasswordEstudio(
  id: string,
  password: string,
): Promise<void> {
  await client.post(`${BASE}/${id}/password`, { password });
}

export async function desactivarUsuarioEstudio(id: string): Promise<void> {
  await client.delete(`${BASE}/${id}`);
}
