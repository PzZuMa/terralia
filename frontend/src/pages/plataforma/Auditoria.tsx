import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  Filter,
  History,
  RotateCcw,
} from "lucide-react";

import { mensajeErrorPlataforma } from "@/api/errores";
import { listarAuditoria, listarEstudios } from "@/api/plataforma";
import type {
  EventoAuditoria,
  FiltrosAuditoria,
} from "@/types/plataforma";

const POR_PAGINA = 50;

interface FormFiltros {
  estudio: string;
  evento: string;
  metodo: string;
  resultado: string;
  modulo: string;
  q: string;
  desde: string;
  hasta: string;
}

const FILTROS_VACIOS: FormFiltros = {
  estudio: "",
  evento: "",
  metodo: "",
  resultado: "",
  modulo: "",
  q: "",
  desde: "",
  hasta: "",
};

function aParametros(form: FormFiltros, pagina: number): FiltrosAuditoria {
  const filtros: FiltrosAuditoria = {
    limite: POR_PAGINA,
    offset: pagina * POR_PAGINA,
  };
  if (form.estudio === "sin_asiento") {
    filtros.sin_asiento = true;
  } else if (form.estudio) {
    filtros.estudio_id = form.estudio;
  }
  if (form.evento) {
    filtros.evento = form.evento;
  }
  if (form.metodo) {
    filtros.metodo = form.metodo;
  }
  if (form.resultado === "ok" || form.resultado === "error") {
    filtros.resultado = form.resultado;
  }
  if (form.modulo) {
    filtros.modulo = form.modulo;
  }
  if (form.q.trim()) {
    filtros.q = form.q.trim();
  }
  if (form.desde) {
    filtros.desde = new Date(`${form.desde}T00:00:00`).toISOString();
  }
  if (form.hasta) {
    filtros.hasta = new Date(`${form.hasta}T23:59:59.999`).toISOString();
  }
  return filtros;
}

function fechaCanonica(valor: string): string {
  const fecha = new Date(valor);
  return Number.isNaN(fecha.getTime())
    ? valor
    : fecha.toLocaleString("es-ES", {
        dateStyle: "short",
        timeStyle: "medium",
      });
}

function actor(evento: EventoAuditoria): string {
  return (
    evento.actor_nombre ||
    evento.actor_email ||
    evento.actor_id ||
    "Sin identificar"
  );
}

function estadoClase(estado: number | null): string {
  if (estado === null) {
    return "text-tinta-3";
  }
  if (estado >= 200 && estado < 400) {
    return "text-emerald-700";
  }
  return "text-red-700";
}

/**
 * Trazas del ledger global para plataforma.
 *
 * El filtro de estudio permite ver un asiento o los eventos sin estudio
 * (plataforma y formularios públicos). Los filtros se aplican al enviar el
 * formulario, no en cada pulsación, y la paginación usa el total real.
 */
export default function Auditoria() {
  const [form, setForm] = useState<FormFiltros>(FILTROS_VACIOS);
  const [aplicados, setAplicados] = useState<FormFiltros>(FILTROS_VACIOS);
  const [pagina, setPagina] = useState(0);

  const estudios = useQuery({
    queryKey: ["plataforma", "estudios"],
    queryFn: listarEstudios,
  });

  const parametros = aParametros(aplicados, pagina);
  const consulta = useQuery({
    queryKey: ["plataforma", "auditoria", parametros],
    queryFn: () => listarAuditoria(parametros),
    staleTime: 0,
    refetchOnMount: "always",
  });

  const modulos = consulta.data?.modulos ?? [];
  const eventos = consulta.data?.eventos ?? [];
  const total = consulta.data?.total ?? 0;
  const totalPaginas = Math.max(1, Math.ceil(total / POR_PAGINA));

  const cambiar = (clave: keyof FormFiltros, valor: string) =>
    setForm((previo) => ({ ...previo, [clave]: valor }));

  const aplicar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setAplicados(form);
    setPagina(0);
  };

  const limpiar = () => {
    setForm(FILTROS_VACIOS);
    setAplicados(FILTROS_VACIOS);
    setPagina(0);
  };

  return (
    <section className="space-y-6">
      <header>
        <p className="text-xs font-medium uppercase tracking-[0.18em] text-slate-500">
          Backoffice
        </p>
        <h1 className="mt-1 flex items-center gap-2 text-3xl font-semibold text-slate-950">
          <History className="h-6 w-6 text-slate-400" />
          Trazas de auditoría
        </h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
          Ledger global append-only. Aquí se ven todas las mutaciones, por
          estudio o sin estudio, con filtros por actor, módulo, método, estado
          y fechas. Nunca se muestran cuerpos, contraseñas ni payloads.
        </p>
      </header>

      <form
        onSubmit={aplicar}
        className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Estudio
            </span>
            <select
              value={form.estudio}
              onChange={(evento) => cambiar("estudio", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Todos los estudios</option>
              <option value="sin_asiento">
                Sin estudio (plataforma / formularios)
              </option>
              {(estudios.data ?? []).map((estudio) => (
                <option key={estudio.id} value={estudio.id}>
                  {estudio.codigo} · {estudio.nombre}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Evento
            </span>
            <select
              value={form.evento}
              onChange={(evento) => cambiar("evento", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Intentos y resultados</option>
              <option value="intent">Solo intentos</option>
              <option value="result">Solo resultados</option>
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Método
            </span>
            <select
              value={form.metodo}
              onChange={(evento) => cambiar("metodo", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Todos</option>
              <option value="POST">POST</option>
              <option value="PUT">PUT</option>
              <option value="PATCH">PATCH</option>
              <option value="DELETE">DELETE</option>
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Resultado
            </span>
            <select
              value={form.resultado}
              onChange={(evento) => cambiar("resultado", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Todos</option>
              <option value="ok">Correcto (2xx/3xx)</option>
              <option value="error">Error (4xx/5xx)</option>
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Módulo
            </span>
            <select
              value={form.modulo}
              onChange={(evento) => cambiar("modulo", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Todos</option>
              {modulos.map((modulo) => (
                <option key={modulo} value={modulo}>
                  {modulo}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Desde
            </span>
            <input
              type="date"
              value={form.desde}
              onChange={(evento) => cambiar("desde", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Hasta
            </span>
            <input
              type="date"
              value={form.hasta}
              onChange={(evento) => cambiar("hasta", evento.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">
              Texto
            </span>
            <input
              type="search"
              value={form.q}
              onChange={(evento) => cambiar("q", evento.target.value)}
              placeholder="Ruta, módulo, estudio o actor"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button
            type="submit"
            className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            <Filter className="h-4 w-4" />
            Aplicar filtros
          </button>
          <button
            type="button"
            onClick={limpiar}
            className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RotateCcw className="h-4 w-4" />
            Limpiar
          </button>
          <span
            className="text-sm text-slate-600"
            data-testid="auditoria-total"
          >
            {consulta.isLoading
              ? "Cargando…"
              : `${total} evento${total === 1 ? "" : "s"} con estos filtros`}
          </span>
        </div>
      </form>

      {consulta.isError ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeErrorPlataforma(consulta.error)}
        </p>
      ) : null}

      <section className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {consulta.isLoading ? (
          <p className="px-5 py-4 text-sm text-slate-500">Cargando trazas…</p>
        ) : eventos.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-slate-500">
            No hay eventos con estos filtros.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table
              className="min-w-full divide-y divide-slate-200 text-sm"
              data-testid="auditoria-tabla"
            >
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Cuándo</th>
                  <th className="px-4 py-3 font-medium">Estudio</th>
                  <th className="px-4 py-3 font-medium">Actor</th>
                  <th className="px-4 py-3 font-medium">Evento</th>
                  <th className="px-4 py-3 font-medium">Módulo</th>
                  <th className="px-4 py-3 font-medium">Ruta</th>
                  <th className="px-4 py-3 font-medium">Estado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {eventos.map((evento) => (
                  <tr key={evento.seq} className="align-top hover:bg-slate-50">
                    <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                      {fechaCanonica(evento.t)}
                    </td>
                    <td className="px-4 py-3">
                      {evento.asiento_codigo ? (
                        <>
                          <p className="font-medium text-slate-900">
                            {evento.asiento_codigo}
                          </p>
                          <p className="text-xs text-slate-500">
                            {evento.asiento_nombre}
                          </p>
                        </>
                      ) : (
                        <span className="text-xs text-slate-500">
                          Sin estudio
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <p className="text-slate-900">{actor(evento)}</p>
                      <p className="text-xs text-slate-500">
                        {evento.actor_tipo === "plataforma"
                          ? "Plataforma"
                          : evento.actor_tipo === "estudio"
                            ? "Estudio"
                            : "—"}
                      </p>
                    </td>
                    <td className="px-4 py-3">
                      <p className="flex items-center gap-2">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-700">
                          {evento.metodo}
                        </span>
                        <span className="text-xs text-slate-500">
                          {evento.evento === "intent" ? "Intento" : "Resultado"}
                        </span>
                      </p>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {evento.modulo ?? "—"}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-600">
                      {evento.ruta}
                    </td>
                    <td
                      className={`px-4 py-3 font-semibold ${estadoClase(evento.estado)}`}
                    >
                      {evento.estado ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-4 py-3">
          <p className="text-xs text-slate-500">
            Página {pagina + 1} de {totalPaginas} · {POR_PAGINA} por página
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPagina((previo) => Math.max(0, previo - 1))}
              disabled={pagina === 0 || consulta.isFetching}
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <ChevronLeft className="h-4 w-4" />
              Anterior
            </button>
            <button
              type="button"
              onClick={() =>
                setPagina((previo) => Math.min(totalPaginas - 1, previo + 1))
              }
              disabled={pagina + 1 >= totalPaginas || consulta.isFetching}
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              Siguiente
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </section>
    </section>
  );
}
