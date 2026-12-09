import client from "@/api/client";
import type { InformeIfc } from "@/types/ifc";

/**
 * Inspección IFC de solo lectura: el binario se envía crudo y el servidor no
 * lo guarda. El nombre del fichero no viaja: el parser solo mira el contenido.
 */
export async function inspeccionarIfc(fichero: Blob): Promise<InformeIfc> {
  const { data } = await client.post<InformeIfc>("/ifc/informe", fichero, {
    headers: { "Content-Type": "application/octet-stream" },
    transformRequest: [(datos) => datos],
    timeout: 60_000,
  });
  return data;
}
