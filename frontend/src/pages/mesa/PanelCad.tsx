import { Layers, RefreshCw, Upload } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  EstadoCad,
  GeometriaDxf,
  SeleccionImportacion,
} from "@/types/mesa";

interface PanelCadProps {
  geometria: GeometriaDxf;
  ocultas: Set<number>;
  estado: EstadoCad | undefined;
  importadas: Set<string>;
  onToggleCapa: (indice: number) => void;
  onAplicarUnidades: (unidades: string) => Promise<void>;
  onImportar: (seleccion: SeleccionImportacion) => void;
}

const UNIDADES = ["mm", "cm", "m", "in", "ft"];

function formato(n: number | null, decimales = 2): string {
  if (n === null || Number.isNaN(n)) {
    return "—";
  }
  return n.toLocaleString("es-ES", { maximumFractionDigits: decimales });
}

export function PanelCad({
  geometria,
  ocultas,
  estado,
  importadas,
  onToggleCapa,
  onAplicarUnidades,
  onImportar,
}: PanelCadProps) {
  const [unidades, setUnidades] = useState(geometria.unidades.nombre ?? "");
  const [recintos, setRecintos] = useState<Set<number>>(new Set());
  const [longitudes, setLongitudes] = useState<Set<number>>(new Set());
  const [bloques, setBloques] = useState<Set<number>>(new Set());
  const [aplicando, setAplicando] = useState(false);

  const alternar = (
    conjunto: Set<number>,
    fijar: (valor: Set<number>) => void,
    indice: number,
  ) => {
    const nuevo = new Set(conjunto);
    if (nuevo.has(indice)) {
      nuevo.delete(indice);
    } else {
      nuevo.add(indice);
    }
    fijar(nuevo);
  };

  const seleccion = useMemo<SeleccionImportacion>(
    () => ({
      recintos: [...recintos],
      longitudes: [...longitudes],
      bloques: [...bloques],
    }),
    [recintos, longitudes, bloques],
  );
  const haySeleccion =
    seleccion.recintos.length > 0 ||
    seleccion.longitudes.length > 0 ||
    seleccion.bloques.length > 0;
  const puedeImportar = Boolean(geometria.unidades.metrosPorUnidad) && haySeleccion;
  const resumen = geometria.resumen;

  const aplicar = async () => {
    if (!unidades) {
      return;
    }
    setAplicando(true);
    try {
      await onAplicarUnidades(unidades);
    } finally {
      setAplicando(false);
    }
  };

  return (
    <section
      data-testid="panel-cad"
      className="rounded-lg border border-slate-200 bg-white p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="inline-flex items-center gap-2 text-sm font-semibold text-slate-950">
            <Layers className="h-4 w-4" />
            Plano DXF
          </h2>
          <p data-testid="cad-resumen" className="mt-1 text-xs text-slate-500">
            {geometria.motor} · {resumen.capas} capas · {resumen.trazos} trazos ·{" "}
            {resumen.recintos} recintos · {resumen.bloques} bloques ·{" "}
            {resumen.cotas} cotas
          </p>
          <p className="text-xs text-slate-500">
            Unidades: <b>{geometria.unidades.nombre ?? "desconocidas"}</b> (
            {geometria.unidades.origen})
            {geometria.unidades.metrosPorUnidad
              ? ` · 1 unidad = ${geometria.unidades.metrosPorUnidad} m`
              : ""}
          </p>
        </div>
        <div className="flex items-end gap-2">
          <div>
            <label
              htmlFor="cad-unidades"
              className="block text-xs font-medium text-slate-600"
            >
              Corregir unidades
            </label>
            <select
              id="cad-unidades"
              data-testid="cad-unidades"
              className="rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              value={unidades}
              onChange={(evento) => setUnidades(evento.target.value)}
            >
              <option value="">—</option>
              {UNIDADES.map((unidad) => (
                <option key={unidad} value={unidad}>
                  {unidad}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            data-testid="cad-aplicar-unidades"
            onClick={() => void aplicar()}
            disabled={!unidades || aplicando}
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            {aplicando ? "Aplicando…" : "Aplicar"}
          </button>
        </div>
      </div>

      {geometria.avisos.length > 0 && (
        <div
          data-testid="cad-avisos"
          className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          {geometria.avisos.map((aviso) => (
            <p key={aviso}>{aviso}</p>
          ))}
        </div>
      )}

      <div className="mt-4 overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-xs">
          <thead className="bg-slate-50 text-left uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-2 py-2">Visible</th>
              <th className="px-2 py-2">Capa</th>
              <th className="px-2 py-2">Recintos</th>
              <th className="px-2 py-2">Abierto</th>
              <th className="px-2 py-2">Bloques</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {geometria.capas.map((capa, indice) => {
              const totalBloques = geometria.bloques
                .filter((bloque) => bloque.capa === indice)
                .reduce((total, bloque) => total + bloque.n, 0);
              return (
                <tr key={`${capa.nombre}-${indice}`}>
                  <td className="px-2 py-1.5">
                    <input
                      type="checkbox"
                      data-testid={`cad-vis-${indice}`}
                      aria-label={`Visible ${capa.nombre}`}
                      checked={!ocultas.has(indice)}
                      onChange={() => onToggleCapa(indice)}
                    />
                  </td>
                  <td className="px-2 py-1.5">
                    <span
                      className="mr-1 inline-block h-2.5 w-2.5 rounded-sm"
                      style={{ background: capa.color }}
                    />
                    {capa.nombre}
                  </td>
                  <td className="px-2 py-1.5">
                    {capa.recintos > 0 ? (
                      <label className="inline-flex items-center gap-1">
                        <input
                          type="checkbox"
                          data-testid={`cad-rec-${indice}`}
                          checked={recintos.has(indice)}
                          onChange={() =>
                            alternar(recintos, setRecintos, indice)
                          }
                        />
                        {capa.recintos}
                      </label>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-1.5">
                    {capa.longitudAbierta > 0 &&
                    capa.longitudAbiertaM !== null ? (
                      <label className="inline-flex items-center gap-1">
                        <input
                          type="checkbox"
                          data-testid={`cad-lin-${indice}`}
                          checked={longitudes.has(indice)}
                          onChange={() =>
                            alternar(longitudes, setLongitudes, indice)
                          }
                        />
                        {formato(capa.longitudAbiertaM, 2)} m
                      </label>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-1.5">
                    {totalBloques > 0 ? (
                      <label className="inline-flex items-center gap-1">
                        <input
                          type="checkbox"
                          data-testid={`cad-blk-${indice}`}
                          checked={bloques.has(indice)}
                          onChange={() => alternar(bloques, setBloques, indice)}
                        />
                        {totalBloques}
                      </label>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="button"
          data-testid="cad-importar"
          onClick={() => onImportar(seleccion)}
          disabled={!puedeImportar}
          className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Upload className="h-4 w-4" />
          Importar a Mediciones
        </button>
        <span className="text-xs text-slate-500">
          {geometria.unidades.metrosPorUnidad
            ? "Recintos → áreas · trazos abiertos → longitud por capa (IFC) · bloques → recuentos."
            : "Indica las unidades antes de importar."}
          {importadas.size > 0 ? ` ${importadas.size} ya importadas.` : ""}
        </span>
      </div>

      <p data-testid="cad-estado" className="mt-3 text-xs text-slate-500">
        DXF:{" "}
        {estado?.dxf.ok ? (
          <b>activo</b>
        ) : (
          <span className="text-amber-700">no disponible</span>
        )}
        {estado?.dxf.ezdxf ? ` (ezdxf ${estado.dxf.ezdxf})` : ""} · DWG:{" "}
        {estado?.dxf.dwg ? "conversor activo" : "sin conversor (exporta a DXF)"} ·
        FreeCAD:{" "}
        {estado?.freecad.disponible ? (
          <b>disponible</b>
        ) : (
          <span className="text-amber-700">no instalado</span>
        )}
      </p>
    </section>
  );
}
