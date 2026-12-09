import { FileSearch, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { mensajeError } from "@/api/errores";
import { inspeccionarIfc } from "@/api/ifc";
import type { InformeIfc } from "@/types/ifc";

const MENSAJES: Record<string, string> = {
  IFC_DEMASIADO_GRANDE: "El IFC supera el límite de 8 MB.",
  IFC_NO_LEGIBLE:
    "El archivo no es un IFC legible: falta la cabecera ISO-10303-21 o la sección DATA.",
};

function formatearCantidad(valor: number | null): string {
  if (valor === null) {
    return "—";
  }
  return valor.toLocaleString("es-ES", { maximumFractionDigits: 3 });
}

/**
 * Panel IFC de solo lectura. No habla con el sidecar BCF ni con FreeCAD: envía
 * el binario a ``/api/ifc/informe`` y muestra el informe que calcula el
 * servidor. El fichero no se guarda en ninguna parte.
 */
export function PanelIfc() {
  const entrada = useRef<HTMLInputElement>(null);
  const [informe, setInforme] = useState<InformeIfc | null>(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const alElegir = async (evento: React.ChangeEvent<HTMLInputElement>) => {
    const fichero = evento.target.files?.[0];
    if (!fichero) {
      return;
    }
    setCargando(true);
    setError(null);
    setInforme(null);
    try {
      setInforme(await inspeccionarIfc(fichero));
    } catch (fallo) {
      const codigo = mensajeError(fallo);
      setError(MENSAJES[codigo] ?? `No se pudo inspeccionar el IFC (${codigo}).`);
    } finally {
      setCargando(false);
      if (entrada.current) {
        entrada.current.value = "";
      }
    }
  };

  return (
    <section
      data-testid="panel-ifc"
      className="rounded-lg border border-slate-200 bg-white p-4"
    >
      <h2 className="inline-flex items-center gap-2 text-sm font-semibold text-slate-950">
        <FileSearch className="h-4 w-4" />
        IFC de solo lectura
      </h2>
      <p className="mt-1 text-xs text-slate-500">
        Inspecciona un IFC con el parser SPF del servidor. No se sube al sidecar
        BIM, no se guarda y no se descarga en el cliente.
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label
          htmlFor="ifc-archivo"
          className="inline-flex cursor-pointer items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800"
        >
          <Upload className="h-3.5 w-3.5" />
          {cargando ? "Leyendo…" : "Subir IFC"}
          <input
            ref={entrada}
            id="ifc-archivo"
            data-testid="ifc-archivo"
            type="file"
            accept=".ifc,.IFC,application/x-step,text/plain"
            className="hidden"
            onChange={(evento) => void alElegir(evento)}
            disabled={cargando}
          />
        </label>
        <span className="text-xs text-slate-500">máximo 8 MB</span>
      </div>

      {error && (
        <p
          role="alert"
          data-testid="ifc-error"
          className="mt-2 text-xs text-red-800"
        >
          {error}
        </p>
      )}

      {informe && (
        <div className="mt-3 space-y-2">
          <p
            data-testid="ifc-resumen"
            className="text-xs font-medium text-slate-700"
          >
            {informe.resumen.total} elementos · {informe.resumen.conCantidad}{" "}
            con cantidad
          </p>
          {informe.aviso && (
            <p
              data-testid="ifc-aviso"
              className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
            >
              {informe.aviso}
            </p>
          )}
          <div className="overflow-x-auto">
            <table
              data-testid="ifc-tabla"
              className="min-w-full divide-y divide-slate-200 text-xs"
            >
              <thead className="bg-slate-50 text-left uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-2 py-1.5">Clase</th>
                  <th className="px-2 py-1.5">Nombre</th>
                  <th className="px-2 py-1.5">GUID</th>
                  <th className="px-2 py-1.5 text-right">Cantidad</th>
                  <th className="px-2 py-1.5">Unidad</th>
                  <th className="px-2 py-1.5">Medida</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {informe.elementos.map((elemento, indice) => (
                  <tr key={`${elemento.guid}-${indice}`}>
                    <td className="px-2 py-1.5 text-slate-600">{elemento.clase}</td>
                    <td className="px-2 py-1.5 font-medium text-slate-900">
                      {elemento.nombre}
                    </td>
                    <td className="px-2 py-1.5 font-mono text-[10px] text-slate-500">
                      {elemento.guid}
                    </td>
                    <td
                      data-testid={`ifc-cantidad-${indice}`}
                      className="px-2 py-1.5 text-right text-slate-700"
                    >
                      {formatearCantidad(elemento.cantidad)}
                    </td>
                    <td className="px-2 py-1.5 text-slate-600">
                      {elemento.unidad ?? "—"}
                    </td>
                    <td className="px-2 py-1.5 text-slate-500">
                      {elemento.medida ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
