import { useState, type FormEvent } from "react";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, MessageSquare, Plus, ShieldCheck } from "lucide-react";

import { mensajeError } from "@/api/errores";
import { anadirConsulta, obtenerActaEvaluacion, pronunciar } from "@/api/oficina";
import { CeldaTexto } from "@/components/CeldaTexto";
import { Modal } from "@/components/Modal";
import { useAuth } from "@/hooks/useAuth";
import { fechaHoraCorta, idCorto } from "@/lib/fechas";
import { ROLES_ECONOMIA } from "@/lib/roles";
import type { EntradaConsulta, Pronunciamiento } from "@/types/oficina";

const DECISIONES: Pronunciamiento["decision"][] = [
  "GO",
  "GO CON AJUSTES",
  "NO-GO",
];

const ROLES_PRONUNCIAMIENTO = ROLES_ECONOMIA;

function numeroOpcional(valor: string): number | null {
  return valor.trim() === "" ? null : Number(valor);
}

export default function ActaEvaluacion() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const [abierto, setAbierto] = useState(false);
  const [pregunta, setPregunta] = useState("");
  const [respuesta, setRespuesta] = useState("");
  const [fuentes, setFuentes] = useState("");
  const [valoracion, setValoracion] = useState("");
  const [minutos, setMinutos] = useState("");

  const acta = useQuery({
    queryKey: ["acta-evaluacion"],
    queryFn: obtenerActaEvaluacion,
  });

  const consulta = useMutation({
    mutationFn: (item: EntradaConsulta) => anadirConsulta(item),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["acta-evaluacion"] });
      setPregunta("");
      setRespuesta("");
      setFuentes("");
      setValoracion("");
      setMinutos("");
      setAbierto(false);
    },
  });

  const decision = useMutation({
    mutationFn: (valor: Pronunciamiento["decision"]) => pronunciar(valor),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["acta-evaluacion"] });
    },
  });

  const puedePronunciarse = user
    ? ROLES_PRONUNCIAMIENTO.includes(user.role)
    : false;

  const enviar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    consulta.mutate({
      pregunta,
      respuesta,
      fuentes: fuentes
        .split("\n")
        .map((linea) => linea.trim())
        .filter(Boolean),
      valoracion: numeroOpcional(valoracion),
      minutosAhorrados: numeroOpcional(minutos),
    });
  };

  const consultas = acta.data?.consultas ?? [];
  const pronunciamiento = acta.data?.pronunciamiento ?? null;
  const valoradas = consultas.filter((item) => item.valoracion !== null);
  const valoracionMedia = valoradas.length
    ? valoradas.reduce((total, item) => total + (item.valoracion ?? 0), 0) /
      valoradas.length
    : null;
  const minutosAhorrados = consultas.reduce(
    (total, item) => total + (item.minutosAhorrados ?? 0),
    0,
  );

  const nuevaConsulta = () => {
    setPregunta("");
    setRespuesta("");
    setFuentes("");
    setValoracion("");
    setMinutos("");
    setAbierto(true);
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-500">Oficina</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">
            Acta de evaluación
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Registro de consultas de prueba y pronunciamiento único. Las
            consultas solo se añaden; el acta no se borra.
          </p>
        </div>
        <button
          type="button"
          onClick={nuevaConsulta}
          className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          <Plus className="h-4 w-4" />
          Nueva consulta
        </button>
      </header>

      {consulta.error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeError(consulta.error)}
        </p>
      ) : null}
      {decision.error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeError(decision.error)}
        </p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="rounded-lg border border-slate-200 bg-white p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-950">
            <MessageSquare className="h-4 w-4" />
            Resumen
          </h2>
          <dl className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-1">
            <div className="rounded-md bg-slate-50 px-3 py-2">
              <dt className="text-[11px] uppercase tracking-wide text-slate-500">
                Consultas
              </dt>
              <dd className="text-xl font-semibold text-slate-950">
                {consultas.length}
              </dd>
            </div>
            <div className="rounded-md bg-slate-50 px-3 py-2">
              <dt className="text-[11px] uppercase tracking-wide text-slate-500">
                Valoración media
              </dt>
              <dd className="text-xl font-semibold text-slate-950">
                {valoracionMedia === null
                  ? "—"
                  : `${Math.round(valoracionMedia * 10) / 10}/5`}
              </dd>
            </div>
            <div className="rounded-md bg-slate-50 px-3 py-2">
              <dt className="text-[11px] uppercase tracking-wide text-slate-500">
                Minutos ahorrados
              </dt>
              <dd className="text-xl font-semibold text-slate-950">
                {minutosAhorrados}
              </dd>
            </div>
          </dl>
        </section>

        <aside className="rounded-lg border border-slate-200 bg-white p-5 lg:col-span-2">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-950">
            <ShieldCheck className="h-4 w-4" />
            Pronunciamiento
          </h2>
          {pronunciamiento ? (
            <div
              role="status"
              aria-label="Pronunciamiento actual"
              className="mt-3 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2"
            >
              <p className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
                <CheckCircle2 className="h-4 w-4" />
                {pronunciamiento.decision}
              </p>
              <p
                className="mt-1 text-xs text-emerald-700"
                title={pronunciamiento.porId ?? undefined}
              >
                {pronunciamiento.por} · {fechaHoraCorta(pronunciamiento.fecha)}
              </p>
            </div>
          ) : (
            <p className="mt-3 text-sm text-slate-500">
              Todavía no hay pronunciamiento.
            </p>
          )}

          {puedePronunciarse ? (
            <div className="mt-4 flex flex-wrap gap-2">
              {DECISIONES.map((valor) => (
                <button
                  key={valor}
                  type="button"
                  disabled={decision.isPending}
                  onClick={() => decision.mutate(valor)}
                  className="rounded-md border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  {valor}
                </button>
              ))}
            </div>
          ) : (
            <p className="mt-4 text-xs text-slate-500">
              Solo un socio, estudio o gestor puede emitir el pronunciamiento.
            </p>
          )}
        </aside>
      </div>

      <section className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <h2 className="border-b border-slate-200 px-5 py-4 text-base font-semibold text-slate-950">
          Consultas ({consultas.length})
        </h2>
        {acta.isLoading ? (
          <p className="p-6 text-sm text-slate-500">Cargando...</p>
        ) : acta.isError ? (
          <p className="p-6 text-sm text-red-700">{mensajeError(acta.error)}</p>
        ) : consultas.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">
            Todavía no hay consultas registradas.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Fecha</th>
                  <th className="px-4 py-3 font-medium">Autor</th>
                  <th className="px-4 py-3 font-medium">Pregunta</th>
                  <th className="px-4 py-3 font-medium">Respuesta</th>
                  <th className="px-4 py-3 font-medium">Fuentes</th>
                  <th className="px-4 py-3 font-medium">Valoración</th>
                  <th className="px-4 py-3 font-medium">Minutos</th>
                  <th className="px-4 py-3 font-medium">ID</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {consultas.map((item) => (
                  <tr key={item.id} className="align-top">
                    <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                      {fechaHoraCorta(item.t)}
                    </td>
                    <td
                      className="px-4 py-3 text-slate-700"
                      title={item.usuarioId ?? undefined}
                    >
                      {item.usuario}
                    </td>
                    <td className="max-w-[320px] px-4 py-3 text-slate-800">
                      <CeldaTexto valor={item.pregunta || "(sin pregunta)"} />
                    </td>
                    <td className="max-w-[380px] px-4 py-3 text-slate-700">
                      <CeldaTexto valor={item.respuesta} />
                    </td>
                    <td
                      className="px-4 py-3 text-slate-600"
                      title={item.fuentes.map(String).join("\n")}
                    >
                      {item.fuentes.length
                        ? `${item.fuentes.length} fuente${item.fuentes.length === 1 ? "" : "s"}`
                        : "—"}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700">
                      {item.valoracion !== null
                        ? `Valoración: ${item.valoracion}/5`
                        : "—"}
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {item.minutosAhorrados ?? "—"}
                    </td>
                    <td className="px-4 py-3">
                      <code
                        title={item.id}
                        className="font-mono text-[11px] text-slate-400"
                      >
                        {idCorto(item.id)}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {abierto ? (
        <Modal
          titulo="Nueva consulta"
          descripcion="Queda registrada con tu nombre y la fecha del servidor. Las consultas no se editan ni se borran."
          onClose={() => setAbierto(false)}
          tamano="lg"
        >
          <form onSubmit={enviar} className="space-y-4">
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Pregunta <span className="text-red-600">*</span>
              </span>
              <textarea
                value={pregunta}
                required
                autoFocus
                onChange={(evento) => setPregunta(evento.target.value)}
                rows={2}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Respuesta
              </span>
              <textarea
                value={respuesta}
                onChange={(evento) => setRespuesta(evento.target.value)}
                rows={3}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Fuentes (una por línea)
              </span>
              <textarea
                value={fuentes}
                onChange={(evento) => setFuentes(evento.target.value)}
                rows={2}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
              />
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Valoración (1-5)
                </span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={valoracion}
                  onChange={(evento) => setValoracion(evento.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
                />
              </label>
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Minutos ahorrados
                </span>
                <input
                  type="number"
                  min={0}
                  step="0.5"
                  value={minutos}
                  onChange={(evento) => setMinutos(evento.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
                />
              </label>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="submit"
                disabled={consulta.isPending}
                className="rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {consulta.isPending ? "Añadiendo..." : "Añadir consulta"}
              </button>
              <button
                type="button"
                onClick={() => setAbierto(false)}
                className="rounded-md border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancelar
              </button>
            </div>
          </form>
        </Modal>
      ) : null}
    </div>
  );
}
