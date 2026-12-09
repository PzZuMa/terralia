import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Building2, Sparkles } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { CopilotoPanel } from "@/components/CopilotoPanel";
import { listarSkills, mensajeIAError } from "@/api/ia";
import { listarProyectos } from "@/api/mesa";
import { useAuth } from "@/hooks/useAuth";
import { ROLES_ECONOMIA } from "@/lib/roles";

const VISTAS_MESA = [
  "Mesa:Med",
  "Mesa:Escala",
  "Mesa:Comprobaciones",
  "Mesa:Terral",
  "Mesa:Predim",
  "Mesa:Asistente",
  "Mesa:IA",
  "Mesa:CAD",
  "Mesa:BCF",
  "Mesa:Ayuda",
];

const ROLES_FINANCIEROS = new Set(ROLES_ECONOMIA);

const ETIQUETA_MESA = (vista: string) => vista.replace("Mesa:", "");

export default function Copiloto() {
  const [searchParams] = useSearchParams();
  const inicial = searchParams.get("vista");
  const { user } = useAuth();
  const [modo, setModo] = useState<"oficina" | "mesa">(
    inicial?.startsWith("Mesa:") ? "mesa" : "oficina",
  );
  const [vistaSeleccionada, setVistaSeleccionada] = useState(inicial ?? "");
  const [proyectoSeleccionado, setProyectoSeleccionado] = useState("");

  const catalogoQuery = useQuery({
    queryKey: ["ia", "catalogo"],
    queryFn: () => listarSkills(),
  });
  const proyectosQuery = useQuery({
    queryKey: ["mesa", "proyectos"],
    queryFn: listarProyectos,
    enabled: modo === "mesa",
  });

  const vistasOficina = useMemo(() => {
    const disponibles = Object.keys(catalogoQuery.data?.skills ?? {});
    if (user && ROLES_FINANCIEROS.has(user.role)) {
      disponibles.push("PanelPrecio");
    }
    if (inicial && !inicial.startsWith("Mesa:") && !disponibles.includes(inicial)) {
      disponibles.unshift(inicial);
    }
    return disponibles;
  }, [catalogoQuery.data, inicial, user]);

  const vistaOficina = !catalogoQuery.isSuccess
    ? ""
    : vistaSeleccionada && !vistaSeleccionada.startsWith("Mesa:")
      ? vistaSeleccionada
      : (vistasOficina[0] ?? "");
  const vistaMesa = vistaSeleccionada.startsWith("Mesa:")
    ? vistaSeleccionada
    : VISTAS_MESA[0];
  const vistaActual = modo === "oficina" ? vistaOficina : vistaMesa;
  const proyectos = proyectosQuery.data ?? [];
  const proyectoActual =
    proyectoSeleccionado || proyectos[0]?.id || "";

  if (catalogoQuery.isError) {
    return (
      <div
        role="alert"
        className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
      >
        {mensajeIAError(catalogoQuery.error)}
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <header className="space-y-1">
        <h1 className="flex items-center gap-2 text-xl font-semibold text-slate-950">
          <Sparkles className="h-5 w-5 text-indigo-600" />
          Copiloto
        </h1>
        <p className="text-sm text-slate-600">
          Skills por vista con hechos calculados en el servidor. La IA redacta y
          propone; tú decides qué aplicar. Las propuestas no se guardan solas.
        </p>
      </header>

      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => {
              setModo("oficina");
              setVistaSeleccionada(vistasOficina[0] ?? "");
            }}
            className={
              modo === "oficina"
                ? "inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-semibold text-white"
                : "inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            }
          >
            <Sparkles className="h-4 w-4" />
            Oficina
          </button>
          <button
            type="button"
            onClick={() => {
              setModo("mesa");
              setVistaSeleccionada(VISTAS_MESA[0]);
            }}
            className={
              modo === "mesa"
                ? "inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-semibold text-white"
                : "inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            }
          >
            <Building2 className="h-4 w-4" />
            Mesa de obra
          </button>
        </div>

        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
          <span>Vista</span>
          {modo === "oficina" ? (
            <select
              aria-label="Vista"
              value={vistaActual}
              onChange={(evento) => setVistaSeleccionada(evento.target.value)}
              className="min-w-56 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {vistasOficina.map((nombre) => (
                <option key={nombre} value={nombre}>
                  {nombre}
                </option>
              ))}
            </select>
          ) : (
            <select
              aria-label="Vista"
              value={vistaActual}
              onChange={(evento) => setVistaSeleccionada(evento.target.value)}
              className="min-w-56 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {VISTAS_MESA.map((nombre) => (
                <option key={nombre} value={nombre}>
                  {ETIQUETA_MESA(nombre)}
                </option>
              ))}
            </select>
          )}
        </label>

        {modo === "mesa" ? (
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
            <span>Proyecto</span>
            <select
              aria-label="Proyecto"
              value={proyectoActual}
              onChange={(evento) => setProyectoSeleccionado(evento.target.value)}
              className="min-w-56 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {proyectos.length === 0 ? (
                <option value="">Sin proyectos</option>
              ) : null}
              {proyectos.map((proyecto) => (
                <option key={proyecto.id} value={proyecto.id}>
                  {proyecto.nombre}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      {modo === "mesa" && !proyectoActual ? (
        <p className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          Abre o crea un proyecto en la mesa para usar su copiloto.
        </p>
      ) : vistaActual ? (
        <CopilotoPanel
          key={`${vistaActual}:${proyectoActual}`}
          vista={vistaActual}
          proyectoId={modo === "mesa" ? proyectoActual : null}
        />
      ) : (
        <p className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">
          Cargando vistas…
        </p>
      )}
    </div>
  );
}
