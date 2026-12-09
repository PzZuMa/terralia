import client from "@/api/client";
import type {
  BorradoEstudio,
  CambiosEstudio,
  CambiosUsuario,
  EstadoPlataforma,
  Estudio,
  FiltrosAuditoria,
  FiltrosUsuarios,
  NuevoEstudio,
  NuevoUsuario,
  RespuestaAuditoria,
  UsuarioPlataforma,
} from "@/types/plataforma";

const BASE = "/plataforma";

export async function listarEstudios(): Promise<Estudio[]> {
  const { data } = await client.get<Estudio[]>(`${BASE}/estudios`);
  return data;
}

export async function crearEstudio(datos: NuevoEstudio): Promise<Estudio> {
  const { data } = await client.post<Estudio>(`${BASE}/estudios`, datos);
  return data;
}

export async function obtenerEstudio(id: string): Promise<Estudio> {
  const { data } = await client.get<Estudio>(`${BASE}/estudios/${id}`);
  return data;
}

export async function actualizarEstudio(
  id: string,
  datos: CambiosEstudio,
): Promise<Estudio> {
  const { data } = await client.patch<Estudio>(`${BASE}/estudios/${id}`, datos);
  return data;
}

export async function obtenerResumenBorradoEstudio(
  id: string,
): Promise<BorradoEstudio> {
  const { data } = await client.get<BorradoEstudio>(
    `${BASE}/estudios/${id}/borrado`,
  );
  return data;
}

export async function borrarEstudio(
  id: string,
  confirmar: string,
): Promise<void> {
  await client.delete(`${BASE}/estudios/${id}`, { params: { confirmar } });
}

export async function listarUsuariosEstudio(
  id: string,
): Promise<UsuarioPlataforma[]> {
  const { data } = await client.get<UsuarioPlataforma[]>(
    `${BASE}/estudios/${id}/usuarios`,
  );
  return data;
}

export async function crearUsuarioEstudio(
  id: string,
  datos: NuevoUsuario,
): Promise<UsuarioPlataforma> {
  const { data } = await client.post<UsuarioPlataforma>(
    `${BASE}/estudios/${id}/usuarios`,
    datos,
  );
  return data;
}

export async function listarUsuarios(
  filtros: FiltrosUsuarios = {},
): Promise<UsuarioPlataforma[]> {
  const { data } = await client.get<UsuarioPlataforma[]>(`${BASE}/usuarios`, {
    params: filtros,
  });
  return data;
}

export async function actualizarUsuario(
  id: string,
  datos: CambiosUsuario,
): Promise<UsuarioPlataforma> {
  const { data } = await client.patch<UsuarioPlataforma>(
    `${BASE}/usuarios/${id}`,
    datos,
  );
  return data;
}

export async function resetearPassword(
  id: string,
  password: string,
): Promise<void> {
  await client.post(`${BASE}/usuarios/${id}/password`, { password });
}

export async function asignarUsuario(
  id: string,
  asientoId: string,
): Promise<UsuarioPlataforma> {
  const { data } = await client.post<UsuarioPlataforma>(
    `${BASE}/usuarios/${id}/asiento`,
    { asiento_id: asientoId },
  );
  return data;
}

export async function desactivarUsuario(id: string): Promise<void> {
  await client.delete(`${BASE}/usuarios/${id}`);
}

export async function borrarUsuarioDefinitivo(id: string): Promise<void> {
  await client.delete(`${BASE}/usuarios/${id}/definitivo`);
}

export async function obtenerEstado(): Promise<EstadoPlataforma> {
  const { data } = await client.get<EstadoPlataforma>(`${BASE}/estado`);
  return data;
}

export async function listarAuditoria(
  filtros: FiltrosAuditoria = {},
): Promise<RespuestaAuditoria> {
  const { data } = await client.get<RespuestaAuditoria>(
    `${BASE}/auditoria`,
    { params: filtros },
  );
  return data;
}
