import client from "@/api/client";
import type { PanelOficina } from "@/types/panel";

export async function obtenerPanel(): Promise<PanelOficina> {
  const { data } = await client.get<PanelOficina>("/panel");
  return data;
}
