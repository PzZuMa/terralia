import { FileText, Plus, Search, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import type { ProyectoResumen } from "@/types/mesa";

interface PanelProyectosProps {
  proyectos: ProyectoResumen[];
  cargando: boolean;
  proyectoAbierto: string | null;
  onNuevo: () => void;
  onAbrir: (id: string) => void;
  onBorrar: (proyecto: ProyectoResumen) => void;
}

/** Plegado sin acentos: «salon» encuentra «Salón». */
function plegar(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

function formatearFecha(iso: string): string {
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) {
    return iso.slice(0, 10);
  }
  return fecha.toLocaleString("es-ES", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * Lista de proyectos del asiento. El alta vive en `ModalProyecto`: aquí solo
 * se busca, se abre y se pide el borrado (que confirma `Mesa` en otro modal).
 */
export function PanelProyectos({
  proyectos,
  cargando,
  proyectoAbierto,
  onNuevo,
  onAbrir,
  onBorrar,
}: PanelProyectosProps) {
  const [busqueda, setBusqueda] = useState("");

  const filtrados = useMemo(() => {
    const texto = plegar(busqueda.trim());
    if (!texto) {
      return proyectos;
    }
    return proyectos.filter((proyecto) =>
      plegar(proyecto.nombre).includes(texto),
    );
  }, [busqueda, proyectos]);

  return (
    <aside className="space-y-3">
      <div className="sticky top-0 z-10 -mx-3 -mt-3 space-y-3 border-b border-borde bg-panel px-3 py-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-tinta">Proyectos</h2>
            <p className="text-[11px] text-tinta-3">
              {proyectos.length}{" "}
              {proyectos.length === 1 ? "proyecto" : "proyectos"} en tu asiento
            </p>
          </div>
          <button
            type="button"
            onClick={onNuevo}
            aria-label="Nuevo proyecto"
            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-borde bg-panel-2 px-2.5 py-1.5 text-[11px] font-medium text-tinta-2 hover:border-acento/60 hover:text-tinta"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Nuevo
          </button>
        </div>

        <div className="relative">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-tinta-3"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Buscar proyectos"
            placeholder="Buscar proyecto…"
            value={busqueda}
            onChange={(evento) => setBusqueda(evento.target.value)}
            className="w-full rounded-md border border-borde bg-panel-2/60 py-1.5 pl-8 pr-2.5 text-xs text-tinta outline-none placeholder:text-tinta-3 focus:border-acento focus:bg-panel"
          />
        </div>
      </div>

      {cargando && <p className="text-xs text-tinta-3">Cargando…</p>}

      {!cargando && proyectos.length === 0 && (
        <div className="rounded-lg border border-dashed border-borde bg-panel-2/60 p-4 text-center">
          <p className="text-xs text-tinta-3">
            Todavía no hay proyectos en tu asiento.
          </p>
          <button
            type="button"
            onClick={onNuevo}
            className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-borde bg-panel px-2.5 py-1.5 text-[11px] font-medium text-tinta-2 hover:border-acento/60"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Crear el primer proyecto
          </button>
        </div>
      )}

      {!cargando && proyectos.length > 0 && filtrados.length === 0 && (
        <p className="rounded-md bg-panel-2 px-2.5 py-2 text-xs text-tinta-3">
          Ningún proyecto coincide con «{busqueda.trim()}».
        </p>
      )}

      <ul className="space-y-2">
        {filtrados.map((proyecto) => {
          const activo = proyecto.id === proyectoAbierto;
          return (
            <li
              key={proyecto.id}
              className={`rounded-lg border ${
                activo
                  ? "border-acento/50 bg-acento/5"
                  : "border-borde bg-panel"
              }`}
            >
              <div className="flex items-start gap-1 p-1.5">
                <button
                  type="button"
                  aria-label={proyecto.nombre}
                  onClick={() => onAbrir(proyecto.id)}
                  className="min-w-0 flex-1 rounded-md px-1.5 py-1 text-left hover:bg-panel-2"
                >
                  <span className="flex items-center gap-1.5">
                    <span
                      className={`flex h-5 w-5 shrink-0 items-center justify-center rounded ${
                        activo
                          ? "bg-acento text-white"
                          : "bg-panel-2 text-tinta-3"
                      }`}
                      aria-hidden="true"
                    >
                      <FileText className="h-3 w-3" />
                    </span>
                    <span className="truncate text-[13px] font-medium text-tinta">
                      {proyecto.nombre}
                    </span>
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[10.5px] text-tinta-3">
                    <span>{proyecto.numItems} mediciones</span>
                    <span aria-hidden="true">·</span>
                    <span>{formatearFecha(proyecto.actualizadoEn)}</span>
                    <span
                      className={
                        proyecto.plano
                          ? "rounded bg-emerald-50 px-1 py-0.5 font-medium text-emerald-800"
                          : "rounded bg-panel-2 px-1 py-0.5 font-medium text-tinta-3"
                      }
                    >
                      {proyecto.plano ? "con plano" : "sin plano"}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`Borrar ${proyecto.nombre}`}
                  title={`Borrar ${proyecto.nombre}`}
                  onClick={() => onBorrar(proyecto)}
                  className="rounded-md p-1.5 text-tinta-3 hover:bg-red-50 hover:text-red-700"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
