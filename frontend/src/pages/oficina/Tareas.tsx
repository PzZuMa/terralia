import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  Columns3,
  List,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { mensajeError } from "@/api/errores";
import {
  actualizarTarea,
  borrarTarea,
  crearTarea,
  listarTareas,
} from "@/api/oficina";
import { CeldaTexto } from "@/components/CeldaTexto";
import { Modal } from "@/components/Modal";
import { fechaHoraCorta, idCorto } from "@/lib/fechas";
import { usePreferencias } from "@/lib/preferencias";
import type { EntradaTarea, Tarea } from "@/types/oficina";

import { useExpedientes } from "./useExpedientes";

const COLUMNAS = [
  { clave: "pendiente", etiqueta: "Pendiente" },
  { clave: "en_curso", etiqueta: "En curso" },
  { clave: "hecha", etiqueta: "Hecha" },
] as const;

const ESTADOS = COLUMNAS.map((columna) => columna.clave);

type Vista = "tablero" | "lista";

function valoresVacios(): Record<string, string> {
  return {
    titulo: "",
    vence: "",
    expedienteId: "",
    estado: "pendiente",
    notas: "",
  };
}

function itemDesde(valores: Record<string, string>): EntradaTarea {
  return {
    titulo: valores.titulo,
    vence: valores.vence || null,
    expedienteId: valores.expedienteId || null,
    estado: valores.estado || "pendiente",
    notas: valores.notas || null,
  };
}

/**
 * Tablero kanban de tareas con vista lista alternativa.
 *
 * El estado canónico viene del servidor (``estado`` y ``hecha`` ya
 * sincronizados); el cliente no recalcula nada. Un estado libre que no sea una
 * de las tres columnas se muestra en «Pendiente» para que ningún registro
 * desaparezca del tablero.
 */
export default function Tareas() {
  const queryClient = useQueryClient();
  const { opciones, etiqueta } = useExpedientes();
  const { preferencias, actualizar: actualizarPreferencias } = usePreferencias();
  const [searchParams, setSearchParams] = useSearchParams();
  const [vista, setVista] = useState<Vista>(preferencias.vistaTareas);
  const [abierto, setAbierto] = useState(
    () => searchParams.get("nuevo") === "1",
  );
  const [editando, setEditando] = useState<Tarea | null>(null);
  const [valores, setValores] = useState(valoresVacios);
  const nuevoPorUrl = searchParams.get("nuevo") === "1";
  const destacar = searchParams.get("destacar");
  const mostrarFormulario = abierto || nuevoPorUrl;

  const quitarNuevo = () => {
    if (!searchParams.has("nuevo")) {
      return;
    }
    const siguiente = new URLSearchParams(searchParams);
    siguiente.delete("nuevo");
    setSearchParams(siguiente, { replace: true });
  };

  const cambiarVista = () => {
    const siguiente: Vista = vista === "tablero" ? "lista" : "tablero";
    setVista(siguiente);
    actualizarPreferencias({ vistaTareas: siguiente });
  };

  const consulta = useQuery({
    queryKey: ["oficina", "tareas"],
    queryFn: listarTareas,
  });

  useEffect(() => {
    if (!destacar || !consulta.data) {
      return;
    }
    document
      .getElementById(`tarea-${destacar}`)
      ?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, [destacar, consulta.data]);

  const quitarDestacado = () => {
    if (!searchParams.has("destacar")) {
      return;
    }
    const siguiente = new URLSearchParams(searchParams);
    siguiente.delete("destacar");
    setSearchParams(siguiente, { replace: true });
  };

  const invalidar = () =>
    queryClient.invalidateQueries({ queryKey: ["oficina", "tareas"] });

  const cerrar = () => {
    setAbierto(false);
    setEditando(null);
    setValores(valoresVacios());
    quitarNuevo();
  };

  const guardar = useMutation({
    mutationFn: (item: EntradaTarea) =>
      editando ? actualizarTarea(editando.id, item) : crearTarea(item),
    onSuccess: async () => {
      await invalidar();
      cerrar();
    },
  });

  // Mover de columna: el legacy enviaba a la vez ``estado`` y el booleano
  // ``hecha``; el servidor los sincroniza y devuelve ambos coherentes.
  const mover = useMutation({
    mutationFn: ({ tarea, destino }: { tarea: Tarea; destino: string }) =>
      actualizarTarea(tarea.id, {
        estado: destino,
        hecha: destino === "hecha",
      }),
    onSuccess: invalidar,
  });

  const eliminar = useMutation({
    mutationFn: (tarea: Tarea) => borrarTarea(tarea.id, true),
    onSuccess: invalidar,
  });

  const nuevo = () => {
    setEditando(null);
    setValores(valoresVacios());
    setAbierto(true);
    quitarNuevo();
  };

  const editar = (tarea: Tarea) => {
    setEditando(tarea);
    setValores({
      titulo: tarea.titulo,
      vence: tarea.vence ?? "",
      expedienteId: tarea.expedienteId ?? "",
      estado: tarea.estado,
      notas: tarea.notas ?? "",
    });
    setAbierto(true);
  };

  const pedirBorrado = (tarea: Tarea) => {
    if (
      preferencias.confirmarBorrado &&
      !window.confirm(`¿Borrar "${tarea.titulo}"? No se puede deshacer.`)
    ) {
      return;
    }
    eliminar.mutate(tarea);
  };

  const enviar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    guardar.mutate(itemDesde(valores));
  };

  const cambiar = (clave: string, valor: string) =>
    setValores((previo) => ({ ...previo, [clave]: valor }));

  const tareas = consulta.data ?? [];
  const destacadaEncontrada =
    destacar !== null && tareas.some((tarea) => tarea.id === destacar);
  const error = guardar.error ?? mover.error ?? eliminar.error;
  const clase =
    "w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200";

  const columnaDe = (tarea: Tarea) =>
    ESTADOS.includes(tarea.estado as (typeof ESTADOS)[number])
      ? tarea.estado
      : "pendiente";

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-500">Oficina</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">
            Tareas
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Tablero de pendientes, en curso y hechas; vista lista alternativa.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={cambiarVista}
            className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            {vista === "tablero" ? (
              <>
                <List className="h-4 w-4" /> Ver lista
              </>
            ) : (
              <>
                <Columns3 className="h-4 w-4" /> Ver tablero
              </>
            )}
          </button>
          <button
            type="button"
            onClick={nuevo}
            className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            <Plus className="h-4 w-4" />
            Nueva tarea
          </button>
        </div>
      </header>

      {error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeError(error)}
        </p>
      ) : null}

      {destacar && destacadaEncontrada ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2">
          <p className="text-sm text-amber-900">
            Mostrando el resultado del buscador. La tarea está resaltada.
          </p>
          <button
            type="button"
            onClick={quitarDestacado}
            className="text-sm font-medium text-amber-900 hover:underline"
          >
            Quitar resaltado
          </button>
        </div>
      ) : null}

      {destacar && !destacadaEncontrada && !consulta.isLoading ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2">
          <p className="text-sm text-amber-900">
            La tarea buscada ya no existe o no pertenece a este estudio.
          </p>
          <button
            type="button"
            onClick={quitarDestacado}
            className="text-sm font-medium text-amber-900 hover:underline"
          >
            Cerrar
          </button>
        </div>
      ) : null}

      {mostrarFormulario ? (
        <Modal
          titulo={editando ? "Editar tarea" : "Nueva tarea"}
          descripcion="Las tareas se pueden enlazar a un expediente y mover de columna desde el tablero."
          onClose={cerrar}
          tamano="lg"
        >
          <form onSubmit={enviar} className="grid gap-4 sm:grid-cols-2">
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Tarea <span className="text-red-600">*</span>
              </span>
              <input
                type="text"
                value={valores.titulo}
                required
                onChange={(evento) => cambiar("titulo", evento.target.value)}
                className={clase}
              />
            </label>
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Vence
              </span>
              <input
                type="date"
                value={valores.vence}
                onChange={(evento) => cambiar("vence", evento.target.value)}
                className={clase}
              />
            </label>
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Expediente
              </span>
              <select
                value={valores.expedienteId}
                onChange={(evento) => cambiar("expedienteId", evento.target.value)}
                className={clase}
              >
                <option value="">—</option>
                {opciones.map((opcion) => (
                  <option key={opcion.valor} value={opcion.valor}>
                    {opcion.etiqueta}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Estado
              </span>
              <select
                value={valores.estado}
                onChange={(evento) => cambiar("estado", evento.target.value)}
                className={clase}
              >
                {COLUMNAS.map((columna) => (
                  <option key={columna.clave} value={columna.clave}>
                    {columna.etiqueta}
                  </option>
                ))}
              </select>
            </label>
            <label className="sm:col-span-2">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Notas
              </span>
              <textarea
                value={valores.notas}
                onChange={(evento) => cambiar("notas", evento.target.value)}
                rows={3}
                className={clase}
              />
            </label>

            <div className="flex items-center gap-3 sm:col-span-2">
              <button
                type="submit"
                disabled={guardar.isPending}
                className="rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {guardar.isPending ? "Guardando..." : "Guardar"}
              </button>
              <button
                type="button"
                onClick={cerrar}
                className="rounded-md border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancelar
              </button>
            </div>
          </form>
        </Modal>
      ) : null}

      {consulta.isLoading ? (
        <p className="text-sm text-slate-500">Cargando...</p>
      ) : consulta.isError ? (
        <p className="text-sm text-red-700">{mensajeError(consulta.error)}</p>
      ) : vista === "tablero" ? (
        <div className="grid gap-4 md:grid-cols-3">
          {COLUMNAS.map((columna) => {
            const propias = tareas.filter(
              (tarea) => columnaDe(tarea) === columna.clave,
            );
            return (
              <section
                key={columna.clave}
                aria-label={`Columna ${columna.etiqueta}`}
                className="rounded-lg border border-slate-200 bg-white p-3"
              >
                <h3 className="mb-2 text-sm font-semibold text-slate-950">
                  {columna.etiqueta}{" "}
                  <span className="font-normal text-slate-400">
                    ({propias.length})
                  </span>
                </h3>
                {propias.length === 0 ? (
                  <p className="text-xs text-slate-400">Sin tareas.</p>
                ) : (
                  <div className="space-y-2">
                    {propias.map((tarea) => {
                      const indice = ESTADOS.indexOf(
                        columnaDe(tarea) as (typeof ESTADOS)[number],
                      );
                      return (
                        <article
                          key={tarea.id}
                          id={`tarea-${tarea.id}`}
                          aria-label={tarea.titulo}
                          className={
                            destacar === tarea.id
                              ? "rounded-md border border-amber-300 bg-amber-50 p-2 ring-1 ring-amber-300"
                              : "rounded-md border border-slate-200 p-2"
                          }
                        >
                          <p className="text-sm font-medium text-slate-900">
                            {tarea.titulo}
                          </p>
                          {tarea.vence ? (
                            <p className="text-xs text-slate-500">
                              vence {tarea.vence}
                            </p>
                          ) : null}
                          {tarea.expedienteId ? (
                            <p className="text-xs text-slate-500">
                              {etiqueta(tarea.expedienteId)}
                            </p>
                          ) : null}
                          <p
                            className="mt-1 text-[10px] text-slate-400"
                            title={tarea.id}
                          >
                            {tarea.creadoPor ?? "—"} ·{" "}
                            {fechaHoraCorta(tarea.creadoEn)} ·{" "}
                            {idCorto(tarea.id)}
                          </p>
                          <div className="mt-2 flex items-center gap-1">
                            <button
                              type="button"
                              aria-label="Retroceder"
                              title="Retroceder"
                              disabled={indice <= 0 || mover.isPending}
                              onClick={() =>
                                mover.mutate({
                                  tarea,
                                  destino: ESTADOS[indice - 1],
                                })
                              }
                              className="rounded-md border border-slate-200 p-1 text-slate-600 hover:bg-slate-50 disabled:opacity-40"
                            >
                              <ChevronLeft className="h-4 w-4" />
                            </button>
                            <button
                              type="button"
                              aria-label="Avanzar"
                              title="Avanzar"
                              disabled={
                                indice >= ESTADOS.length - 1 || mover.isPending
                              }
                              onClick={() =>
                                mover.mutate({
                                  tarea,
                                  destino: ESTADOS[indice + 1],
                                })
                              }
                              className="rounded-md border border-slate-200 p-1 text-slate-600 hover:bg-slate-50 disabled:opacity-40"
                            >
                              <ChevronRight className="h-4 w-4" />
                            </button>
                            <button
                              type="button"
                              aria-label={`Editar ${tarea.titulo}`}
                              onClick={() => editar(tarea)}
                              className="rounded-md p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                            >
                              <Pencil className="h-4 w-4" />
                            </button>
                            <button
                              type="button"
                              aria-label={`Borrar ${tarea.titulo}`}
                              disabled={eliminar.isPending}
                              onClick={() => pedirBorrado(tarea)}
                              className="rounded-md p-1 text-slate-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      ) : (
        <section className="overflow-hidden rounded-lg border border-slate-200 bg-white">
          {tareas.length === 0 ? (
            <p className="p-6 text-sm text-slate-500">
              Todavía no hay tareas. Crea la primera con «Nueva tarea».
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-medium">Tarea</th>
                    <th className="px-4 py-3 font-medium">Vence</th>
                    <th className="px-4 py-3 font-medium">Estado</th>
                    <th className="px-4 py-3 font-medium">Expediente</th>
                    <th className="px-4 py-3 font-medium">Notas</th>
                    <th className="px-4 py-3 font-medium">Creado</th>
                    <th className="px-4 py-3 font-medium">Creado por</th>
                    <th className="px-4 py-3 font-medium">Actualizado</th>
                    <th className="px-4 py-3 font-medium">Actualizado por</th>
                    <th className="px-4 py-3 font-medium">ID</th>
                    <th className="px-4 py-3 text-right font-medium">Acciones</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {tareas.map((tarea) => (
                    <tr
                      key={tarea.id}
                      id={`tarea-${tarea.id}`}
                      className={
                        destacar === tarea.id
                          ? "bg-amber-50 align-top ring-1 ring-inset ring-amber-300"
                          : "align-top"
                      }
                    >
                      <td className="px-4 py-3 text-slate-700">{tarea.titulo}</td>
                      <td className="px-4 py-3 text-slate-700">
                        {tarea.vence ?? "—"}
                      </td>
                      <td className="px-4 py-3 text-slate-700">{tarea.estado}</td>
                      <td className="px-4 py-3 text-slate-700">
                        {etiqueta(tarea.expedienteId)}
                      </td>
                      <td className="max-w-[220px] px-4 py-3 text-slate-600">
                        <CeldaTexto valor={tarea.notas} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                        {fechaHoraCorta(tarea.creadoEn)}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        {tarea.creadoPor ?? "—"}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                        {fechaHoraCorta(tarea.actualizadoEn)}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        {tarea.actualizadoPor ?? "—"}
                      </td>
                      <td className="px-4 py-3">
                        <code
                          title={tarea.id}
                          className="font-mono text-[11px] text-slate-400"
                        >
                          {idCorto(tarea.id)}
                        </code>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end gap-1">
                          <button
                            type="button"
                            aria-label={`Editar ${tarea.titulo}`}
                            onClick={() => editar(tarea)}
                            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                          >
                            <Pencil className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            aria-label={`Borrar ${tarea.titulo}`}
                            disabled={eliminar.isPending}
                            onClick={() => pedirBorrado(tarea)}
                            className="rounded-md p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
