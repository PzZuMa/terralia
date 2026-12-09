import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, UserPlus } from "lucide-react";

import { mensajeErrorPlataforma } from "@/api/errores";
import {
  crearUsuarioEstudio,
  listarUsuariosEstudio,
} from "@/api/usuariosEstudio";
import { Modal } from "@/components/Modal";
import { DiferenciasRoles } from "@/components/DiferenciasRoles";
import { descripcionRol, etiquetaRol } from "@/lib/roles";
import { ROLES_USUARIO } from "@/lib/plataforma";
import type { RolEquipo, UsuarioEstudio } from "@/types/usuarios";

import { GestionUsuarioEstudio } from "./GestionUsuarioEstudio";

const ROLES_ALTA = ROLES_USUARIO.filter(
  (opcion) => opcion.valor !== "gestor",
);

interface FormAlta {
  email: string;
  fullName: string;
  password: string;
  role: RolEquipo;
}

const FORM_ALTA: FormAlta = {
  email: "",
  fullName: "",
  password: "",
  role: "operator",
};

export default function UsuariosEstudio() {
  const queryClient = useQueryClient();
  const [altaAbierta, setAltaAbierta] = useState(false);
  const [form, setForm] = useState<FormAlta>(FORM_ALTA);
  const [errorAlta, setErrorAlta] = useState<string | null>(null);
  const [seleccionado, setSeleccionado] = useState<UsuarioEstudio | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);

  const consulta = useQuery({
    queryKey: ["usuarios-estudio"],
    queryFn: listarUsuariosEstudio,
  });

  const invalidar = async () => {
    await queryClient.invalidateQueries({ queryKey: ["usuarios-estudio"] });
  };

  const creacion = useMutation({
    mutationFn: () =>
      crearUsuarioEstudio({
        email: form.email,
        full_name: form.fullName,
        password: form.password,
        role: form.role,
      }),
    onSuccess: async (usuario) => {
      setForm(FORM_ALTA);
      setErrorAlta(null);
      setAltaAbierta(false);
      setMensaje(`Usuario creado: ${usuario.email}.`);
      await invalidar();
    },
    onError: (err) => setErrorAlta(mensajeErrorPlataforma(err)),
  });

  const abrirAlta = () => {
    setForm(FORM_ALTA);
    setErrorAlta(null);
    setMensaje(null);
    setAltaAbierta(true);
  };

  const enviarAlta = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorAlta(null);
    creacion.mutate();
  };

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold text-slate-950">
            Usuarios del estudio
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            Crea y gestiona a las personas que trabajan en tu estudio. Los
            usuarios con rol Gestor se gestionan desde plataforma.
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

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <h2 className="border-b border-slate-200 px-5 py-3 text-lg font-semibold text-slate-950">
          Personas del estudio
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
            data-testid="usuarios-estudio-tabla"
          >
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Email</th>
                <th className="px-5 py-3">Código</th>
                <th className="px-5 py-3">Nombre</th>
                <th className="px-5 py-3">Rol</th>
                <th className="px-5 py-3">Estado</th>
                <th className="px-5 py-3">Último acceso</th>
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
                    <code className="select-all font-mono text-xs text-slate-600">
                      {usuario.codigo ?? "—"}
                    </code>
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {usuario.full_name}
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {etiquetaRol(usuario.role)}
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
                  <td className="px-5 py-3 text-slate-500">
                    {usuario.last_login
                      ? new Date(usuario.last_login).toLocaleString("es-ES")
                      : "Nunca"}
                  </td>
                  <td className="px-5 py-3 text-right">
                    {usuario.es_gestionable ? (
                      <button
                        type="button"
                        onClick={() => setSeleccionado(usuario)}
                        className="font-medium text-slate-900 underline-offset-2 hover:underline"
                      >
                        Gestionar
                      </button>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                        <UserPlus className="h-3.5 w-3.5" />
                        Gestionado por plataforma
                      </span>
                    )}
                  </td>
                </tr>
              ))}
              {consulta.data.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-4 text-sm text-slate-500">
                    Todavía no hay usuarios en el estudio.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        ) : null}
      </section>

      {altaAbierta ? (
        <Modal
          titulo="Nuevo usuario del estudio"
          descripcion="El usuario pertenecerá a tu estudio y podrá operar su oficina según el rol."
          onClose={() => setAltaAbierta(false)}
          tamano="lg"
        >
          <form
            onSubmit={enviarAlta}
            className="space-y-4"
            data-testid="form-nuevo-usuario-equipo"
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
                    aria-describedby="equipo-password-ayuda"
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </label>
                <span
                  id="equipo-password-ayuda"
                  className="mt-1 block text-xs text-slate-500"
                >
                  Mínimo 12 caracteres y máximo 72 bytes.
                </span>
              </div>
              <label className="block sm:col-span-2">
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Rol
                </span>
                <select
                  data-testid="alta-usuario-equipo-rol"
                  value={form.role}
                  onChange={(event) =>
                    setForm({ ...form, role: event.target.value as RolEquipo })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  {ROLES_ALTA.map((opcion) => (
                    <option key={opcion.valor} value={opcion.valor}>
                      {opcion.etiqueta}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block text-xs text-slate-500">
                  {descripcionRol(form.role)}
                </span>
              </label>
            </div>

            <DiferenciasRoles rolActual={form.role} incluirGestor={false} />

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
        <GestionUsuarioEstudio
          key={seleccionado.id}
          usuario={seleccionado}
          onChanged={invalidar}
          onClose={() => setSeleccionado(null)}
        />
      ) : null}
    </section>
  );
}
