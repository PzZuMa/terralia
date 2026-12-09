import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { borrarHora, crearHora, listarHoras } from "@/api/ex07";
import { mensajeError } from "@/api/errores";
import { Modal } from "@/components/Modal";
import { fechaHoraCorta, idCorto } from "@/lib/fechas";
import { usePreferencias } from "@/lib/preferencias";
import type { EntradaHora, Hora } from "@/types/ex07";

import { useExpedientes } from "./useExpedientes";

const clase =
  "w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200";

function horasDe(minutos: number): string {
  return `${Math.round((minutos / 60) * 10) / 10} h`;
}

function fechaCorta(iso: string): string {
  return iso.slice(0, 10);
}

/**
 * Vista Horas: imputación rápida, semana en curso, total y últimas
 * imputaciones. La regla de roles y los totales vienen calculados del servidor
 * (``puedeBorrar``, ``totalSemana``, ``totalMinutos``); el cliente solo pinta.
 */
export default function Horas() {
  const queryClient = useQueryClient();
  const { preferencias } = usePreferencias();
  const { opciones, etiqueta } = useExpedientes();
  const [abierto, setAbierto] = useState(false);
  const [expedienteId, setExpedienteId] = useState("");
  const [fase, setFase] = useState("");
  const [tipo, setTipo] = useState("directa");
  const [minutos, setMinutos] = useState("60");
  const [nota, setNota] = useState("");

  const consulta = useQuery({
    queryKey: ["oficina", "horas"],
    queryFn: listarHoras,
  });

  const invalidar = () =>
    queryClient.invalidateQueries({ queryKey: ["oficina", "horas"] });

  const guardar = useMutation({
    mutationFn: (item: EntradaHora) => crearHora(item),
    onSuccess: async () => {
      await invalidar();
      setFase("");
      setMinutos("60");
      setNota("");
      setAbierto(false);
    },
  });

  const eliminar = useMutation({
    mutationFn: (hora: Hora) => borrarHora(hora.id, true),
    onSuccess: invalidar,
  });

  const pedirBorrado = (hora: Hora) => {
    if (
      preferencias.confirmarBorrado &&
      !window.confirm(
        "¿Borrar esta imputación? Queda en la traza de auditoría.",
      )
    ) {
      return;
    }
    eliminar.mutate(hora);
  };

  const nuevaImputacion = () => {
    setExpedienteId("");
    setFase("");
    setTipo("directa");
    setMinutos("60");
    setNota("");
    setAbierto(true);
  };

  const enviar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    guardar.mutate({
      expedienteId: expedienteId || null,
      fase: fase || null,
      tipo,
      minutos: Number(minutos),
      nota: nota || null,
    });
  };

  const datos = consulta.data;
  const filas = (datos?.horas ?? []).slice(-20).reverse();
  const error = guardar.error ?? eliminar.error ?? consulta.error;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-500">Oficina</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">
            Horas
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Imputación por expediente y fase. Cada usuario ve las suyas; los
            jefes ven todo el asiento.
          </p>
        </div>
        <button
          type="button"
          onClick={nuevaImputacion}
          className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          <Plus className="h-4 w-4" />
          Imputar horas
        </button>
      </header>

      {error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeError(error)}
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-5">
          <p className="flex items-center gap-2 text-sm text-slate-500">
            <Clock className="h-4 w-4" /> semana en curso
          </p>
          <p className="mt-2 text-2xl font-semibold text-slate-950">
            {horasDe(datos?.totalSemana ?? 0)}
          </p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-5">
          <p className="text-sm text-slate-500">total registrado</p>
          <p className="mt-2 text-2xl font-semibold text-slate-950">
            {horasDe(datos?.totalMinutos ?? 0)}
          </p>
        </div>
      </div>

      <section className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <h2 className="border-b border-slate-100 px-4 py-3 text-base font-semibold text-slate-950">
          Últimas imputaciones
        </h2>
        {consulta.isLoading ? (
          <p className="p-6 text-sm text-slate-500">Cargando...</p>
        ) : filas.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">
            Todavía no hay horas imputadas.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Fecha</th>
                  <th className="px-4 py-3 font-medium">Registrado</th>
                  <th className="px-4 py-3 font-medium">Creado por</th>
                  <th className="px-4 py-3 font-medium">Expediente</th>
                  <th className="px-4 py-3 font-medium">Fase</th>
                  <th className="px-4 py-3 font-medium">Tipo</th>
                  <th className="px-4 py-3 font-medium">Min</th>
                  <th className="px-4 py-3 font-medium">Nota</th>
                  <th className="px-4 py-3 font-medium">ID</th>
                  <th className="px-4 py-3 text-right font-medium">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filas.map((hora) => (
                  <tr key={hora.id} className="align-top">
                    <td className="px-4 py-3 text-slate-700">
                      {fechaCorta(hora.t)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                      {fechaHoraCorta(hora.t)}
                    </td>
                    <td
                      className="px-4 py-3 text-slate-700"
                      title={hora.usuarioId ?? undefined}
                    >
                      {hora.usuario ?? "—"}
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {etiqueta(hora.expedienteId)}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{hora.fase}</td>
                    <td className="px-4 py-3 text-slate-700">{hora.tipo}</td>
                    <td className="px-4 py-3 text-slate-700">{hora.minutos}</td>
                    <td className="px-4 py-3 text-slate-700">{hora.nota}</td>
                    <td className="px-4 py-3">
                      <code
                        title={hora.id}
                        className="font-mono text-[11px] text-slate-400"
                      >
                        {idCorto(hora.id)}
                      </code>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end">
                        {hora.puedeBorrar ? (
                          <button
                            type="button"
                            aria-label={`Borrar imputación de ${hora.minutos} min del ${fechaCorta(hora.t)}`}
                            title="Borrar imputación (queda en auditoría)"
                            disabled={eliminar.isPending}
                            onClick={() => pedirBorrado(hora)}
                            className="rounded-md p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        ) : null}
                      </div>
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
          titulo="Imputar horas"
          descripcion="La imputación es inmutable: queda registrada con su autor y su fecha. Los totales se recalculan en el servidor."
          onClose={() => setAbierto(false)}
          tamano="lg"
        >
          <form onSubmit={enviar} className="grid gap-4 sm:grid-cols-2">
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Expediente
              </span>
              <select
                value={expedienteId}
                onChange={(evento) => {
                  const valor = evento.target.value;
                  setExpedienteId(valor);
                  setTipo(valor ? "directa" : "estructural");
                }}
                className={clase}
              >
                <option value="">— estructural —</option>
                {opciones.map((opcion) => (
                  <option key={opcion.valor} value={opcion.valor}>
                    {opcion.etiqueta}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Fase
              </span>
              <input
                type="text"
                value={fase}
                placeholder="p. ej. medición"
                onChange={(evento) => setFase(evento.target.value)}
                className={clase}
              />
            </label>
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Tipo
              </span>
              <select
                value={tipo}
                onChange={(evento) => setTipo(evento.target.value)}
                className={clase}
              >
                <option value="directa">Directa</option>
                <option value="estructural">Estructural</option>
              </select>
            </label>
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Minutos
              </span>
              <input
                type="number"
                min={1}
                max={1440}
                step={1}
                required
                value={minutos}
                onChange={(evento) => setMinutos(evento.target.value)}
                className={clase}
              />
            </label>
            <label className="sm:col-span-2">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Nota
              </span>
              <input
                type="text"
                value={nota}
                placeholder="opcional"
                onChange={(evento) => setNota(evento.target.value)}
                className={clase}
              />
            </label>
            <div className="flex items-center gap-3 sm:col-span-2">
              <button
                type="submit"
                disabled={guardar.isPending}
                className="rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {guardar.isPending ? "Guardando..." : "Imputar"}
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
