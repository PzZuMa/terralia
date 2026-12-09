import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Search, Trash2, X } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { mensajeError } from "@/api/errores";
import { Modal } from "@/components/Modal";
import { fechaHoraCorta, idCorto } from "@/lib/fechas";
import { usePreferencias } from "@/lib/preferencias";

export interface Opcion {
  valor: string;
  etiqueta: string;
}

export interface CampoFormulario {
  k: string;
  etiqueta: string;
  tipo?: "text" | "email" | "number" | "date" | "textarea" | "select" | "checkbox";
  obligatorio?: boolean;
  opciones?: Opcion[];
  paso?: string;
  minimo?: number;
  maximo?: number;
  placeholder?: string;
}

export interface Columna<T> {
  clave: string;
  etiqueta: string;
  render?: (item: T) => ReactNode;
}

interface Props<T extends { id: string }> {
  titulo: string;
  descripcion: string;
  clave: string;
  etiquetaNuevo: string;
  listar: () => Promise<T[]>;
  crear: (item: Record<string, unknown>) => Promise<T>;
  actualizar: (
    id: string,
    item: Record<string, unknown>,
  ) => Promise<T>;
  borrar: (id: string, confirmadoPorPersona: boolean) => Promise<void>;
  campos: CampoFormulario[];
  columnas: Array<Columna<T>>;
  aValores: (item: T) => Record<string, string>;
  etiquetaBorrado: (item: T) => string;
  accionesExtra?: (item: T) => ReactNode;
  children?: ReactNode;
}

function valoresVacios(campos: CampoFormulario[]): Record<string, string> {
  return Object.fromEntries(campos.map((campo) => [campo.k, ""]));
}

function itemDesdeValores(
  valores: Record<string, string>,
  campos: CampoFormulario[],
): Record<string, unknown> {
  const item: Record<string, unknown> = {};
  for (const campo of campos) {
    const valor = valores[campo.k] ?? "";
    const recortado = valor.trim();
    if (campo.tipo === "checkbox") {
      item[campo.k] = valor === "true";
    } else if (campo.tipo === "number") {
      item[campo.k] = recortado === "" ? null : Number(recortado);
    } else {
      item[campo.k] = valor === "" ? null : valor;
    }
  }
  return item;
}

function plegar(valor: unknown): string {
  return String(valor ?? "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
}

/**
 * Columnas de control comunes a todas las entidades: identificador y autoría
 * de alta y de la última edición. El servidor las rellena; el cliente solo las
 * pinta.
 */
function columnasAuditoria<T extends { id: string }>(): Array<Columna<T>> {
  const campo = (item: T, clave: string) =>
    (item as Record<string, unknown>)[clave] as string | null | undefined;
  const autor = (item: T, clave: string) => campo(item, clave) || "—";

  return [
    {
      clave: "id",
      etiqueta: "ID",
      render: (item) => (
        <code
          title={item.id}
          className="select-all font-mono text-[11px] text-tinta-3"
        >
          {idCorto(item.id)}
        </code>
      ),
    },
    {
      clave: "creadoEn",
      etiqueta: "Creado",
      render: (item) => (
        <span className="whitespace-nowrap text-xs text-tinta-2">
          {fechaHoraCorta(campo(item, "creadoEn"))}
        </span>
      ),
    },
    {
      clave: "creadoPor",
      etiqueta: "Creado por",
      render: (item) => (
        <span className="whitespace-nowrap text-xs" title={autor(item, "creadoPor")}>
          {autor(item, "creadoPor")}
        </span>
      ),
    },
    {
      clave: "actualizadoEn",
      etiqueta: "Actualizado",
      render: (item) => (
        <span className="whitespace-nowrap text-xs text-tinta-2">
          {fechaHoraCorta(campo(item, "actualizadoEn"))}
        </span>
      ),
    },
    {
      clave: "actualizadoPor",
      etiqueta: "Actualizado por",
      render: (item) => (
        <span
          className="whitespace-nowrap text-xs"
          title={autor(item, "actualizadoPor")}
        >
          {autor(item, "actualizadoPor")}
        </span>
      ),
    },
  ];
}

/**
 * Vista CRUD común de la oficina.
 *
 * El alta y la edición viven en un modal para no desplazar la tabla. Los
 * enlaces del buscador global llegan con ``?destacar=<id>``: la fila se
 * resalta y se lleva a la vista. ``?nuevo=1`` abre el alta directamente desde
 * los accesos rápidos del panel.
 */
export function VistaOficina<T extends { id: string }>({
  titulo,
  descripcion,
  clave,
  etiquetaNuevo,
  listar,
  crear,
  actualizar,
  borrar,
  campos,
  columnas,
  aValores,
  etiquetaBorrado,
  accionesExtra,
  children,
}: Props<T>) {
  const queryClient = useQueryClient();
  const { preferencias } = usePreferencias();
  const [searchParams, setSearchParams] = useSearchParams();
  const [abierto, setAbierto] = useState(
    () => searchParams.get("nuevo") === "1",
  );
  const [editando, setEditando] = useState<T | null>(null);
  const [valores, setValores] = useState<Record<string, string>>(() =>
    valoresVacios(campos),
  );
  const [filtro, setFiltro] = useState("");

  const nuevoPorUrl = searchParams.get("nuevo") === "1";
  const destacar = searchParams.get("destacar");
  const mostrarFormulario = abierto || nuevoPorUrl;

  const consulta = useQuery({
    queryKey: ["oficina", clave],
    queryFn: listar,
  });

  const cerrar = () => {
    setAbierto(false);
    setEditando(null);
    setValores(valoresVacios(campos));
    quitarNuevo();
  };

  const guardar = useMutation({
    mutationFn: (item: Record<string, unknown>) =>
      editando ? actualizar(editando.id, item) : crear(item),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["oficina", clave] }),
        // Los hechos de EX-05 (>60 días, tramos, DSO) dependen de estas filas.
        queryClient.invalidateQueries({ queryKey: ["oficina", "hechos"] }),
      ]);
      cerrar();
    },
  });

  const eliminar = useMutation({
    mutationFn: (item: T) => borrar(item.id, true),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["oficina", clave] }),
        queryClient.invalidateQueries({ queryKey: ["oficina", "hechos"] }),
      ]);
    },
  });

  const nuevo = () => {
    setEditando(null);
    setValores(valoresVacios(campos));
    setAbierto(true);
    quitarNuevo();
  };

  const editar = (item: T) => {
    setEditando(item);
    setValores(aValores(item));
    setAbierto(true);
  };

  const pedirBorrado = (item: T) => {
    // La confirmación humana ocurre aquí; solo después se envía la cabecera
    // X-Confirmar. Sin este paso el backend responde 428 y no borra.
    if (
      preferencias.confirmarBorrado &&
      !window.confirm(`¿Borrar ${etiquetaBorrado(item)}? No se puede deshacer.`)
    ) {
      return;
    }
    eliminar.mutate(item);
  };

  const enviar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    guardar.mutate(itemDesdeValores(valores, campos));
  };

  const quitarDestacado = () => {
    const siguiente = new URLSearchParams(searchParams);
    siguiente.delete("destacar");
    setSearchParams(siguiente, { replace: true });
  };

  const quitarNuevo = () => {
    if (!searchParams.has("nuevo")) {
      return;
    }
    const siguiente = new URLSearchParams(searchParams);
    siguiente.delete("nuevo");
    setSearchParams(siguiente, { replace: true });
  };

  useEffect(() => {
    if (!destacar || !consulta.data) {
      return;
    }
    const fila = document.getElementById(`oficina-${clave}-${destacar}`);
    fila?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, [destacar, consulta.data, clave]);

  const registros = useMemo(() => consulta.data ?? [], [consulta.data]);
  const columnasTabla = useMemo(
    () => [...columnas, ...columnasAuditoria<T>()],
    [columnas],
  );
  const visibles = useMemo(() => {
    const texto = plegar(filtro.trim());
    if (!texto) {
      return registros;
    }
    return registros.filter(
      (item) =>
        item.id === destacar ||
        Object.values(item as Record<string, unknown>).some((valor) =>
          plegar(valor).includes(texto),
        ),
    );
  }, [registros, filtro, destacar]);

  const destacadoEncontrado =
    destacar !== null && registros.some((item) => item.id === destacar);
  const tituloEdicion = etiquetaNuevo.replace(/^(Nuevo|Nueva)\s+/i, "Editar ");
  const error = guardar.error ?? eliminar.error;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-tinta-3">
            Oficina
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-tinta">
            {titulo}
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-tinta-2">{descripcion}</p>
        </div>
        <button
          type="button"
          onClick={nuevo}
          className="btn btn-primario"
        >
          <Plus className="h-4 w-4" />
          {etiquetaNuevo}
        </button>
      </header>

      {children}

      {error ? (
        <p className="aviso aviso-peligro">{mensajeError(error)}</p>
      ) : null}

      {destacar && destacadoEncontrado ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-acento/40 bg-acento/5 px-4 py-2">
          <p className="text-sm text-tinta-2">
            Mostrando el resultado del buscador. La fila está resaltada.
          </p>
          <button
            type="button"
            onClick={quitarDestacado}
            className="inline-flex items-center gap-1 text-sm font-medium text-acento-osc hover:underline"
          >
            <X className="h-3.5 w-3.5" />
            Quitar resaltado
          </button>
        </div>
      ) : null}

      {destacar && !destacadoEncontrado && !consulta.isLoading ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2">
          <p className="text-sm text-amber-800">
            El registro buscado ya no existe o no pertenece a este estudio.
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

      <section className="panel-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borde px-4 py-3">
          <label className="relative block w-full max-w-sm">
            <span className="sr-only">Filtrar {titulo.toLowerCase()}</span>
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-tinta-3" />
            <input
              type="search"
              value={filtro}
              onChange={(evento) => setFiltro(evento.target.value)}
              placeholder={`Filtrar ${titulo.toLowerCase()}…`}
              className="campo-input py-1.5 pl-9 text-[13px]"
            />
          </label>
          <p className="text-xs text-tinta-3">
            {visibles.length} de {registros.length} registros
          </p>
        </div>

        {consulta.isLoading ? (
          <p className="p-6 text-sm text-tinta-3">Cargando...</p>
        ) : consulta.isError ? (
          <p className="p-6 text-sm text-red-700">
            {mensajeError(consulta.error)}
          </p>
        ) : registros.length === 0 ? (
          <p className="vacio-panel">
            Todavía no hay registros. Crea el primero con «{etiquetaNuevo}».
          </p>
        ) : visibles.length === 0 ? (
          <p className="vacio-panel">
            Ningún registro coincide con «{filtro.trim()}».
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="of-tabla min-w-full">
              <thead>
                <tr>
                  {columnasTabla.map((columna) => (
                    <th key={columna.clave}>{columna.etiqueta}</th>
                  ))}
                  <th className="text-right">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {visibles.map((item) => {
                  const resaltada = destacar === item.id;
                  return (
                    <tr
                      key={item.id}
                      id={`oficina-${clave}-${item.id}`}
                      className={
                        resaltada
                          ? "bg-acento/10 align-top ring-1 ring-inset ring-acento/40"
                          : "align-top"
                      }
                    >
                      {columnasTabla.map((columna) => (
                        <td key={columna.clave}>
                          {columna.render
                            ? columna.render(item)
                            : String(
                                (item as Record<string, unknown>)[columna.clave] ?? "—",
                              )}
                        </td>
                      ))}
                      <td>
                        <div className="flex justify-end gap-1">
                          {accionesExtra?.(item)}
                          <button
                            type="button"
                            onClick={() => editar(item)}
                            aria-label={`Editar ${etiquetaBorrado(item)}`}
                            className="rounded-md p-1.5 text-tinta-3 hover:bg-panel-2 hover:text-tinta"
                          >
                            <Pencil className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => pedirBorrado(item)}
                            disabled={eliminar.isPending}
                            aria-label={`Borrar ${etiquetaBorrado(item)}`}
                            className="rounded-md p-1.5 text-tinta-3 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {mostrarFormulario ? (
        <Modal
          titulo={editando ? tituloEdicion : etiquetaNuevo}
          descripcion={
            editando
              ? "Cambia los campos necesarios y guarda. Los cambios quedan auditados."
              : "Rellena los datos. Los campos con * son obligatorios."
          }
          onClose={cerrar}
          tamano="lg"
        >
          <form onSubmit={enviar} className="grid gap-4 sm:grid-cols-2">
            {campos.map((campo) => {
              const clase = "campo-input";
              return (
                <label
                  key={campo.k}
                  className={campo.tipo === "textarea" ? "sm:col-span-2" : undefined}
                >
                  <span className="campo-label">
                    {campo.etiqueta}
                    {campo.obligatorio ? <span className="text-red-600"> *</span> : null}
                  </span>
                  {campo.tipo === "checkbox" ? (
                    <input
                      type="checkbox"
                      checked={(valores[campo.k] ?? "") === "true"}
                      onChange={(evento) =>
                        setValores((previo) => ({
                          ...previo,
                          [campo.k]: evento.target.checked ? "true" : "false",
                        }))
                      }
                      className="h-4 w-4 rounded border-slate-300"
                    />
                  ) : campo.tipo === "textarea" ? (
                    <textarea
                      value={valores[campo.k] ?? ""}
                      required={campo.obligatorio}
                      placeholder={campo.placeholder}
                      onChange={(evento) =>
                        setValores((previo) => ({
                          ...previo,
                          [campo.k]: evento.target.value,
                        }))
                      }
                      rows={3}
                      className={clase}
                    />
                  ) : campo.tipo === "select" ? (
                    <select
                      value={valores[campo.k] ?? ""}
                      required={campo.obligatorio}
                      onChange={(evento) =>
                        setValores((previo) => ({
                          ...previo,
                          [campo.k]: evento.target.value,
                        }))
                      }
                      className={clase}
                    >
                      <option value="">—</option>
                      {(campo.opciones ?? []).map((opcion) => (
                        <option key={opcion.valor} value={opcion.valor}>
                          {opcion.etiqueta}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type={campo.tipo ?? "text"}
                      value={valores[campo.k] ?? ""}
                      required={campo.obligatorio}
                      placeholder={campo.placeholder}
                      step={campo.paso}
                      min={campo.minimo}
                      max={campo.maximo}
                      onChange={(evento) =>
                        setValores((previo) => ({
                          ...previo,
                          [campo.k]: evento.target.value,
                        }))
                      }
                      className={clase}
                    />
                  )}
                </label>
              );
            })}

            <div className="flex items-center gap-3 sm:col-span-2">
              <button
                type="submit"
                disabled={guardar.isPending}
                className="btn btn-primario disabled:opacity-60"
              >
                {guardar.isPending ? "Guardando..." : "Guardar"}
              </button>
              <button type="button" onClick={cerrar} className="btn">
                Cancelar
              </button>
            </div>
          </form>
        </Modal>
      ) : null}
    </div>
  );
}
