import client from "@/api/client";
import type {
  AdminPlataforma,
  CambiosAdmin,
  NuevoAdminPlataforma,
} from "@/types/plataforma";

const BASE = "/plataforma/admins";

export async function listarAdmins(): Promise<AdminPlataforma[]> {
  const { data } = await client.get<AdminPlataforma[]>(BASE);
  return data;
}

export async function crearAdmin(
  datos: NuevoAdminPlataforma,
): Promise<AdminPlataforma> {
  const { data } = await client.post<AdminPlataforma>(BASE, datos);
  return data;
}

export async function actualizarAdmin(
  id: string,
  datos: CambiosAdmin,
): Promise<AdminPlataforma> {
  const { data } = await client.patch<AdminPlataforma>(`${BASE}/${id}`, datos);
  return data;
}

export async function resetearPasswordAdmin(
  id: string,
  password: string,
): Promise<void> {
  await client.post(`${BASE}/${id}/password`, { password });
}

export async function desactivarAdmin(id: string): Promise<void> {
  await client.delete(`${BASE}/${id}`);
}

export async function borrarAdminDefinitivo(id: string): Promise<void> {
  await client.delete(`${BASE}/${id}/definitivo`);
}
