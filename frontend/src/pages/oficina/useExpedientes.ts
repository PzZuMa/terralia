import { useQuery } from "@tanstack/react-query";

import { listarExpedientes } from "@/api/oficina";
import type { Opcion } from "@/pages/oficina/VistaOficina";

/**
 * Expedientes del asiento como opciones de `<select>` y etiqueta legible.
 * Compartido por las vistas de EX-05 para no duplicar la consulta.
 */
export function useExpedientes() {
  const consulta = useQuery({
    queryKey: ["oficina", "expedientes"],
    queryFn: listarExpedientes,
  });

  const expedientes = consulta.data ?? [];
  const opciones: Opcion[] = expedientes.map((expediente) => ({
    valor: expediente.id,
    etiqueta: `${expediente.ref} · ${expediente.titulo}`,
  }));
  const etiquetas = new Map(
    expedientes.map((expediente) => [
      expediente.id,
      `${expediente.ref} · ${expediente.titulo}`,
    ]),
  );

  return {
    opciones,
    etiqueta: (id: string | null) => (id ? (etiquetas.get(id) ?? "—") : "—"),
    cargando: consulta.isLoading,
  };
}
