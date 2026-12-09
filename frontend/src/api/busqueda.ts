import client from "@/api/client";
import type { ResultadoBusqueda } from "@/types/oficina";

interface RespuestaBusqueda {
  ok: boolean;
  resultados: ResultadoBusqueda[];
}

export async function buscarGlobal(q: string): Promise<ResultadoBusqueda[]> {
  const { data } = await client.get<RespuestaBusqueda>("/buscar", { params: { q } });
  return data.resultados;
}
