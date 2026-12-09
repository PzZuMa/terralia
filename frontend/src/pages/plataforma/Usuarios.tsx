import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";

import { mensajeErrorPlataforma } from "@/api/errores";
import {
  crearUsuarioEstudio,
  listarEstudios,
  listarUsuarios,
} from "@/api/plataforma";
import { Modal } from "@/components/Modal";
import { DiferenciasRoles } from "@/components/DiferenciasRoles";
import type { UsuarioPlataforma } from "@/types/plataforma";
import { descripcionRol } from "@/lib/roles";
import { ROLES_USUARIO, etiquetaRol } from "@/lib/plataforma";

import { GestionUsuario } from "./GestionUsuario";

interface FormAlta {
  email: string;
  fullName: string;
  password: string;
  asientoId: string;
  role: string;
}

const FORM_ALTA: FormAlta = {
  email: "",
  fullName: "",
  password: "",
  asientoId: "",
  role: "operator",
};

export default function Usuarios() {
  const queryClient = useQueryClient();
  const [texto, setTexto] = useState("");
  const [q, setQ] = useState("");
  const [asientoId, setAsientoId] = useState("");
  const [activo, setActivo] = useState("");
  const [altaAbierta, setAltaAbierta] = useState(false);
  const [form, setForm] = useState<FormAlta>(FORM_ALTA);
  const [errorAlta, setErrorAlta] = useState<string | null>(null);
  const [seleccionado, setSeleccionado] = useState<UsuarioPlataforma | null>(
    null,
  );
  const [mensaje, setMensaje] = useState<string | null>(null);

  const estudios = useQuery({
    queryKey: ["plataforma", "estudios"],
    queryFn: listarEstudios,
  });

  const consulta = useQuery({
    queryKey: ["plataforma", "usuarios", q, asientoId, activo],
    queryFn: () =>
      listarUsuarios({
        q: q.trim() || undefined,
        asiento_id: asientoId || undefined,
        activo: activo === "" ? undefined : activo === "true",
      }),
  });

  const invalidar = async () => {
    await queryClient.invalidateQueries({ queryKey: ["plataforma", "usuarios"] });
    await queryClient.invalidateQueries({ queryKey: ["plataforma", "estudios"] });
  };

  const creacion = useMutation({
    mutationFn: () =>
      crearUsuarioEstudio(form.asientoId, {
        email: form.email,
        full_name: form.fullName,
        password: form.password,
        role: form.role,
      }),
    onSuccess: async (usuario) => {
      setForm(FORM_ALTA);
      setErrorAlta(null);
      setAltaAbierta(false);
      setMensaje(
        `Usuario creado y asignado al estudio ${usuario.asiento_codigo}.`,
      );
      await invalidar();
    },
    onError: (err) => setErrorAlta(mensajeErrorPlataforma(err)),
  });

  const buscar = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setQ(texto);
  };

  const abrirAlta = () => {
    setForm(FORM_ALTA);
    setErrorAlta(null);
    setMensaje(null);
    setAltaAbierta(true);
  };

  const enviarAlta = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form.asientoId) {
      setErrorAlta("Selecciona el estudio al que pertenece el usuario.");
      return;
    }
    setErrorAlta(null);
    creacion.mutate();
  };

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold text-slate-950">
            Usuarios de estudio
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            Todos los usuarios de los estudios. Las cuentas de administración de
            plataforma se gestionan en la sección Admins.
          </p>
        </div>
        <button
          type="button"
          onClick={abrirAlta}
          className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          <Plus className="h-4 w-4" />
          Nuevo usuario
        </button>
      </header>

      {mensaje ? (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {mensaje}
        </p>
      ) : null}

      <form
        onSubmit={buscar}
        className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      >
        <label className="block min-w-56 flex-1">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            Buscar por email o nombre
          </span>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              value={texto}
              onChange={(event) => setTexto(event.target.value)}
              placeholder="nombre o email"
              className="w-full rounded-md border border-slate-300 py-2 pl-9 pr-3 text-sm"
            />
          </div>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            Estudio
          </span>
          <select
            value={asientoId}
            onChange={(event) => setAsientoId(event.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Todos</option>
            {(estudios.data ?? []).map((estudio) => (
              <option key={estudio.id} value={estudio.id}>
                {estudio.codigo}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            Estado
          </span>
          <select
            value={activo}
            onChange={(event) => setActivo(event.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Todos</option>
            <option value="true">Activos</option>
            <option value="false">Inactivos</option>
          </select>
        </label>
        <button
          type="submit"
          className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Buscar
        </button>
      </form>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <h2 className="border-b border-slate-200 px-5 py-3 text-lg font-semibold text-slate-950">
          Usuarios
        </h2>
        {consulta.isLoading ? (
          <p className="px-5 py-4 text-sm text-slate-500">Cargando usuarios…</p>
        ) : null}
        {consulta.isError ? (
          <p className="px-5 py-4 text-sm text-red-700">
            {mensajeErrorPlataforma(consulta.error)}
          </p>
        ) : null}
        {consulta.data ? (
          <table
            className="min-w-full divide-y divide-slate-200 text-sm"
            data-testid="usuarios-tabla"
          >
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Email</th>
                <th className="px-5 py-3">Código</th>
                <th className="px-5 py-3">Nombre</th>
                <th className="px-5 py-3">Rol</th>
                <th className="px-5 py-3">Estudio</th>
                <th className="px-5 py-3">Estado</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {consulta.data.map((usuario) => (
                <tr key={usuario.id}>
                  <td className="px-5 py-3 font-medium text-slate-900">
                    {usuario.email}
                  </td>
                  <td className="px-5 py-3">
                    <code
                      data-testid="codigo-usuario"
                      className="select-all font-mono text-xs text-slate-600"
                    >
                      {usuario.codigo ?? "—"}
                    </code>
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {usuario.full_name}
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {etiquetaRol(usuario.role)}
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {usuario.asiento_codigo}
                  </td>
                  <td className="px-5 py-3">
                    <span
                      className={
                        usuario.is_active
                          ? "rounded-full bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700"
                          : "rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-600"
                      }
                    >
                      {usuario.is_active ? "Activo" : "Inactivo"}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => setSeleccionado(usuario)}
                      className="font-medium text-slate-900 underline-offset-2 hover:underline"
                    >
                      Gestionar
                    </button>
                  </td>
                </tr>
              ))}
              {consulta.data.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-4 text-sm text-slate-500">
                    No hay usuarios que coincidan con los filtros.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        ) : null}
      </section>

      {altaAbierta ? (
        <Modal
          titulo="Nuevo usuario de estudio"
          descripcion="El usuario pertenecerá al estudio que elijas y operará su oficina según el rol."
          onClose={() => setAltaAbierta(false)}
          tamano="lg"
        >
          <form
            onSubmit={enviarAlta}
            className="space-y-4"
            data-testid="form-nuevo-usuario"
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Email
                </span>
                <input
                  type="email"
                  required
                  value={form.email}
                  onChange={(event) =>
                    setForm({ ...form, email: event.target.value })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Nombre completo
                </span>
                <input
                  required
                  value={form.fullName}
                  onChange={(event) =>
                    setForm({ ...form, fullName: event.target.value })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <div className="sm:col-span-2">
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">
                    Contraseña inicial
                  </span>
                  <input
                    type="password"
                    required
                    minLength={12}
                    value={form.password}
                    onChange={(event) =>
                      setForm({ ...form, password: event.target.value })
                    }
                    aria-describedby="usuario-password-ayuda"
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </label>
                <span
                  id="usuario-password-ayuda"
                  className="mt-1 block text-xs text-slate-500"
                >
                  Mínimo 12 caracteres y máximo 72 bytes.
                </span>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Estudio
                </span>
                <select
                  required
                  data-testid="alta-usuario-estudio"
                  value={form.asientoId}
                  onChange={(event) =>
                    setForm({ ...form, asientoId: event.target.value })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="">Selecciona un estudio</option>
                  {(estudios.data ?? []).map((estudio) => (
                    <option key={estudio.id} value={estudio.id}>
                      {estudio.codigo} · {estudio.nombre}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Rol
                </span>
                <select
                  data-testid="alta-usuario-rol"
                  value={form.role}
                  onChange={(event) =>
                    setForm({ ...form, role: event.target.value })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  {ROLES_USUARIO.map((opcion) => (
                    <option key={opcion.valor} value={opcion.valor}>
                      {opcion.etiqueta}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block text-xs text-slate-500">
                  {descripcionRol(form.role)}
                </span>
              </label>
              <DiferenciasRoles
                rolActual={form.role}
                className="sm:col-span-2"
              />
            </div>

            {errorAlta ? (
              <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                {errorAlta}
              </p>
            ) : null}

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
              <button
                type="button"
                onClick={() => setAltaAbierta(false)}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={creacion.isPending}
                className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {creacion.isPending ? "Creando…" : "Crear usuario"}
              </button>
            </div>
          </form>
        </Modal>
      ) : null}

      {seleccionado ? (
        <GestionUsuario
          key={seleccionado.id}
          usuario={seleccionado}
          estudios={estudios.data ?? []}
          onChanged={invalidar}
          onClose={() => setSeleccionado(null)}
        />
      ) : null}
    </section>
  );
}
