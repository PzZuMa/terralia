import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Plus, Users } from "lucide-react";
import { Link } from "react-router-dom";

import { mensajeErrorPlataforma } from "@/api/errores";
import { crearEstudio, listarEstudios } from "@/api/plataforma";
import { Modal } from "@/components/Modal";

const FORM_VACIO = { nombre: "", codigo: "" };

export default function Estudios() {
  const queryClient = useQueryClient();
  const [abierto, setAbierto] = useState(false);
  const [form, setForm] = useState(FORM_VACIO);
  const [error, setError] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);

  const consulta = useQuery({
    queryKey: ["plataforma", "estudios"],
    queryFn: listarEstudios,
  });

  const creacion = useMutation({
    mutationFn: () => {
      const codigo = form.codigo.trim();
      return crearEstudio({
        nombre: form.nombre.trim(),
        ...(codigo ? { codigo } : {}),
      });
    },
    onSuccess: async (estudio) => {
      setForm(FORM_VACIO);
      setError(null);
      setAbierto(false);
      setMensaje(
        `Estudio ${estudio.codigo} creado. Añade sus usuarios cuando quieras.`,
      );
      await queryClient.invalidateQueries({
        queryKey: ["plataforma", "estudios"],
      });
    },
    onError: (err) => setError(mensajeErrorPlataforma(err)),
  });

  const abrirAlta = () => {
    setForm(FORM_VACIO);
    setError(null);
    setMensaje(null);
    setAbierto(true);
  };

  const enviar = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    creacion.mutate();
  };

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold text-slate-950">Estudios</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            La información de cada estudio, de un vistazo. El código se genera
            automáticamente y puedes añadir gestores y usuarios después.
          </p>
        </div>
        <button
          type="button"
          onClick={abrirAlta}
          className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          <Plus className="h-4 w-4" />
          Nuevo estudio
        </button>
      </header>

      {mensaje ? (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {mensaje}
        </p>
      ) : null}

      {consulta.isLoading ? (
        <p className="text-sm text-slate-500">Cargando estudios…</p>
      ) : null}
      {consulta.isError ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeErrorPlataforma(consulta.error)}
        </p>
      ) : null}

      {consulta.data ? (
        consulta.data.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
            <Building2 className="mx-auto h-8 w-8 text-slate-400" />
            <h2 className="mt-3 text-lg font-semibold text-slate-950">
              Todavía no hay estudios
            </h2>
            <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
              Crea el primero con su nombre. El código se asigna solo y podrás
              añadir usuarios en cualquier momento.
            </p>
            <button
              type="button"
              onClick={abrirAlta}
              className="mt-4 inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              <Plus className="h-4 w-4" />
              Nuevo estudio
            </button>
          </div>
        ) : (
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {consulta.data.map((estudio) => (
              <li key={estudio.id}>
                <article className="flex h-full flex-col rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-xs font-medium uppercase tracking-wide text-slate-500">
                        {estudio.codigo}
                      </p>
                      <h2 className="mt-1 truncate text-lg font-semibold text-slate-950">
                        {estudio.nombre}
                      </h2>
                    </div>
                    <span
                      className={
                        estudio.activo
                          ? "shrink-0 rounded-full bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700"
                          : "shrink-0 rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-600"
                      }
                    >
                      {estudio.activo ? "Activo" : "Inactivo"}
                    </span>
                  </div>

                  <dl className="mt-5 grid grid-cols-2 gap-3 text-sm">
                    <div>
                      <dt className="text-xs text-slate-500">Usuarios</dt>
                      <dd className="mt-0.5 flex items-center gap-1 font-medium text-slate-900">
                        <Users className="h-3.5 w-3.5 text-slate-400" />
                        {estudio.usuarios_activos} / {estudio.usuarios}
                      </dd>
                      <p className="text-xs text-slate-500">activos / totales</p>
                    </div>
                    <div>
                      <dt className="text-xs text-slate-500">Creado</dt>
                      <dd className="mt-0.5 font-medium text-slate-900">
                        {new Date(estudio.created_at).toLocaleDateString(
                          "es-ES",
                        )}
                      </dd>
                    </div>
                  </dl>

                  {estudio.usuarios === 0 ? (
                    <p className="mt-4 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800">
                      Sin usuarios todavía. Añade un gestor para que el
                      estudio pueda operar.
                    </p>
                  ) : null}

                  <div className="mt-auto pt-5">
                    <Link
                      to={`/plataforma/estudios/${estudio.id}`}
                      className="inline-flex w-full items-center justify-center rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Abrir estudio
                    </Link>
                  </div>
                </article>
              </li>
            ))}
          </ul>
        )
      ) : null}

      {abierto ? (
        <Modal
          titulo="Nuevo estudio"
          descripcion="Solo necesitas el nombre. El código se genera automáticamente y el estudio se crea vacío: los usuarios se añaden después."
          onClose={() => setAbierto(false)}
        >
          <form onSubmit={enviar} className="space-y-4" data-testid="form-nuevo-estudio">
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Nombre del estudio
              </span>
              <input
                required
                autoFocus
                value={form.nombre}
                onChange={(event) =>
                  setForm({ ...form, nombre: event.target.value })
                }
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </label>

            <div>
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Código (opcional)
                </span>
                <input
                  minLength={4}
                  maxLength={24}
                  pattern={"[A-Za-z0-9_\\-]{4,24}"}
                  value={form.codigo}
                  onChange={(event) =>
                    setForm({ ...form, codigo: event.target.value })
                  }
                  placeholder="Se genera automáticamente"
                  aria-describedby="estudio-codigo-ayuda"
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm uppercase placeholder:normal-case"
                />
              </label>
              <span
                id="estudio-codigo-ayuda"
                className="mt-1 block text-xs text-slate-500"
              >
                Déjalo vacío para generarlo a partir del nombre. Solo hace falta
                indicarlo si necesitas un código concreto (por ejemplo, el de un
                estudio heredado).
              </span>
            </div>

            {error ? (
              <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </p>
            ) : null}

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
              <button
                type="button"
                onClick={() => setAbierto(false)}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={creacion.isPending}
                className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {creacion.isPending ? "Creando…" : "Crear estudio"}
              </button>
            </div>
          </form>
        </Modal>
      ) : null}
    </section>
  );
}
